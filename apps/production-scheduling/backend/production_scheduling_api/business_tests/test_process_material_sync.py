from datetime import timedelta
from hashlib import sha256
from unittest.mock import patch
from uuid import uuid4
from django.db import connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from .base import ProcurementMixin
from ..catalogs.models import Item
from ..shared.errors import DomainError
from ..process_materials.models import ProcessMaterial, ProcessMaterialSyncState as State, ProcessMaterialSyncRun as Run
from ..process_materials.sync import enqueue,tick
from ..workshops.process_models import MaterialProcessRoute,MaterialProcessStep
from ..workshops.process_routes import resolve_route


def raw(ident,unit='件',**kw):
    return dict(id=ident,updatedAt=(timezone.now()-timedelta(days=2)).isoformat(),materialCode=f'M-{ident:05}',
                materialName=f'自制物料{ident}',materialSpec='',unit=unit,materialCategory='',supplyType='自制',deleted=False,**kw)


class Feed:
    def __init__(self,rows,until=None,fail_at=None):
        self.rows=sorted(rows,key=lambda r:(r['updatedAt'],r['id']))
        self.until=until or timezone.now()-timedelta(hours=1)
        self.fail_at=fail_at;self.calls=[]

    def page(self,**params):
        self.calls.append(params)
        start=int(params.get('cursor') or 0)
        if start==self.fail_at:
            raise DomainError('隔离网络失败',code='MATERIAL_FEED_UNAVAILABLE',status=503)
        rows=[r for r in self.rows if not params.get('updatedSince') or r['updatedAt']>=params['updatedSince']]
        rows=[r for r in rows if r['updatedAt']<=(params.get('syncUntil') or self.until.isoformat())]
        return {'ok':True,'items':rows[start:start+500],
                'syncUntil':params.get('syncUntil') or self.until.isoformat(),
                'catalogVersion':sha256(str(self.rows).encode()).hexdigest(),'catalogCount':len(self.rows),
                'nextCursor':str(start+500) if start+500<len(rows) else None}


class MaterialSyncTests(ProcurementMixin,TestCase):
    def sync(self,rows,**kw):
        State.objects.update(next_attempt_at=None)
        run=tick(Feed(rows,**kw))
        self.assertEqual(run.status,'succeeded',run.error)
        return run

    def test_full_11778_missing_units_and_database_pagination(self):
        rows=[raw(i,unit='' if i<=10805 else '件') for i in range(1,11779)]
        run=self.sync(rows)
        self.assertEqual(ProcessMaterial.objects.filter(active=True).count(),11778)
        self.assertEqual(ProcessMaterial.objects.filter(item__isnull=True).count(),10805)
        self.assertEqual(run.result['needsUnitCount'],10805)
        self.assertEqual(MaterialProcessRoute.objects.count(),0)
        with CaptureQueriesContext(connection) as captured:
            first=self.api('get','settings/process-materials',{'pageSize':20,'source':'archive'})
        self.assertEqual(first['total'],11778);self.assertEqual(len(first['items']),20)
        self.assertLess(len(captured),12)
        second=self.api('get','settings/process-materials',{'page':2,'pageSize':20,'source':'archive'})
        self.assertFalse(set(r['key'] for r in first['items']) & set(r['key'] for r in second['items']))

    def test_reuses_existing_44_and_does_not_modify_route_or_hours(self):
        items=Item.objects.bulk_create([Item(code=f'M-{i:05}',name='原名称',unit='件',kind='material',
            default_supply='make',created_by_user_id='manager') for i in range(1,45)])
        route=MaterialProcessRoute.objects.create(item=items[0],unit='件',created_by_user_id='manager')
        step=MaterialProcessStep.objects.create(route=route,position=0,process_code='wood',piece_work_hours='0.123456',created_by_user_id='manager')
        rows=[raw(i,unit='') for i in range(1,45)]
        self.sync(rows)
        self.assertEqual(Item.objects.count(),45)
        self.assertEqual(set(ProcessMaterial.objects.values_list('item_id',flat=True)),set(x.pk for x in items))
        again=enqueue('manager',uuid4(),'full');State.objects.update(next_attempt_at=None)
        result=tick(Feed(rows));self.assertEqual(result.result['unchangedCount'],44)
        route.refresh_from_db();step.refresh_from_db()
        self.assertEqual(route.row_version,1);self.assertEqual(str(step.piece_work_hours),'0.123456')

    def test_failed_window_is_invisible_and_resumes_without_losing_cursor(self):
        rows=[raw(i) for i in range(1,702)]
        failed=tick(Feed(rows,fail_at=500))
        self.assertEqual(failed.status,'retry');self.assertEqual(failed.read_count,500)
        self.assertEqual(ProcessMaterial.objects.count(),0)
        State.objects.update(next_attempt_at=None)
        feed=Feed(rows);finished=tick(feed)
        self.assertEqual(finished.pk,failed.pk);self.assertEqual(finished.status,'succeeded')
        self.assertEqual(feed.calls[0]['cursor'],'500');self.assertEqual(ProcessMaterial.objects.count(),701)
        self.assertFalse(finished.pages.exists())

    def test_source_changes_retirement_restore_and_watermark(self):
        start=timezone.now()-timedelta(hours=2)
        a=raw(1);b=raw(2)
        self.sync([a,b],until=start)
        before=State.objects.get().watermark
        changed={**a,'supplyType':'外购','updatedAt':(start+timedelta(minutes=1)).isoformat()}
        run=self.sync([changed,b],until=start+timedelta(minutes=2))
        self.assertFalse(ProcessMaterial.objects.get(source_id=1).active)
        self.assertEqual(run.result['selfMadeCount'],1)
        restored={**changed,'supplyType':'自制','updatedAt':(start+timedelta(minutes=3)).isoformat()}
        self.sync([restored,b],until=start+timedelta(minutes=4))
        self.assertTrue(ProcessMaterial.objects.get(source_id=1).active)
        self.assertGreater(State.objects.get().watermark,before)

    def test_confirm_local_unit_conflict_rebind_and_optimistic_version(self):
        start=timezone.now()-timedelta(hours=2)
        a=raw(1,unit='');self.sync([a],until=start)
        key='archive:1';row=ProcessMaterial.objects.get()
        result=self.api('put',f'settings/process-materials/{key}/unit',{'expectedVersion':row.row_version,'unit':'套'})['item']
        self.assertEqual(result['localUnit'],'套');self.assertEqual(result['sourceUnit'],'')
        old_id=result['itemId']
        self.api('put',f'settings/process-materials/{key}/unit',{'expectedVersion':1,'unit':'件'},status=409)
        a.update(unit='件',updatedAt=(start+timedelta(minutes=1)).isoformat())
        self.sync([a],until=start+timedelta(minutes=2))
        row.refresh_from_db();self.assertTrue(row.needs_review)
        obj=Item.objects.get(pk=old_id)
        route=MaterialProcessRoute.objects.create(item=obj,unit='套',created_by_user_id='manager')
        MaterialProcessStep.objects.create(route=route,position=0,process_code='wood',created_by_user_id='manager')
        self.assertFalse(resolve_route(obj,'套',{})['canIssue'])
        confirmed=self.api('put',f'settings/process-materials/{key}/unit',{'expectedVersion':row.row_version,'unit':'件'})['item']
        self.assertNotEqual(confirmed['itemId'],old_id)
        self.assertEqual(Item.objects.get(pk=old_id).unit,'套');self.assertTrue(MaterialProcessRoute.objects.filter(pk=route.pk).exists())
        self.assertEqual(confirmed['steps'],[])

    def test_statuses_search_and_guard_does_not_create_duplicate_item(self):
        self.sync([raw(1,unit=''),raw(2),raw(3),raw(4)])
        p3=ProcessMaterial.objects.get(source_id=3);p4=ProcessMaterial.objects.get(source_id=4)
        for p,hours in [(p3,None),(p4,'0.000001')]:
            route=MaterialProcessRoute.objects.create(item=p.item,unit='件',created_by_user_id='manager')
            MaterialProcessStep.objects.create(route=route,position=0,process_code='wood',piece_work_hours=hours,created_by_user_id='manager')
        for status,ident in [('unit',1),('route',2),('hours',3),('ready',4)]:
            result=self.api('get','settings/process-materials',{'status':status,'source':'archive'})
            self.assertEqual([r['key'] for r in result['items']],[f'archive:{ident}'])
        self.assertEqual(self.api('get','settings/process-materials',{'q':'M-00002'})['total'],1)
        self.api('get','settings/process-materials/archive:99999999999999999999999999999',status=404)
        from ..production_bridge.ingress import item
        with transaction.atomic(),self.assertRaises(DomainError):
            item({'code':'M-00001','name':'采购来单','unit':'件'})
        self.assertFalse(Item.objects.filter(code='M-00001').exists())

    def test_enqueue_coalesces_and_access_is_current_identity(self):
        first=self.api('post','settings/process-material-sync',{'operationId':str(uuid4())},status=202)['item']
        second=self.api('post','settings/process-material-sync',{'operationId':str(uuid4())},status=202)['item']
        self.assertEqual(first['id'],second['id']);self.assertEqual(Run.objects.count(),1)
        self.api('get','settings/process-materials',user='outsider',status=403)
        self.api('get','settings/process-material-sync',user='outsider',actor='manager',status=403)
        self.api('post','settings/process-material-sync',{'operationId':str(uuid4())},user='outsider',status=403)

    def test_catalog_change_restarts_and_invalid_count_never_advances_watermark(self):
        class Changing(Feed):
            def page(self,**params):
                if params.get('cursor') and len(self.calls)==1:
                    self.calls.append(params)
                    raise DomainError('变化',code='MATERIAL_FEED_RESTART',status=409)
                return super().page(**params)
        run=tick(Changing([raw(i) for i in range(1,502)]))
        self.assertEqual(run.status,'succeeded');self.assertEqual(run.restarts,1)
        watermark=State.objects.get().watermark
        class Invalid(Feed):
            def page(self,**params):
                data=super().page(**params);data['catalogCount']+=1;return data
        enqueue('manager',uuid4(),'full')
        failed=tick(Invalid([raw(888)]))
        self.assertEqual(failed.status,'failed');self.assertEqual(State.objects.get().watermark,watermark)
        self.assertFalse(ProcessMaterial.objects.filter(source_id=888).exists())

    def test_matching_source_unit_clears_review_without_replacing_local_process(self):
        start=timezone.now()-timedelta(hours=2)
        a=raw(1,unit='');self.sync([a],until=start)
        row=ProcessMaterial.objects.get()
        linked=self.api('put','settings/process-materials/archive:1/unit',{'expectedVersion':row.row_version,'unit':'件'})['item']
        a.update(unit='件',updatedAt=(start+timedelta(minutes=1)).isoformat())
        self.sync([a],until=start+timedelta(minutes=2))
        row.refresh_from_db()
        self.assertFalse(row.needs_review);self.assertEqual(str(row.item_id),linked['itemId'])
        from ..process_materials.sync import claim
        self.assertIsNone(claim(),'Automatic synchronization must wait ten minutes after success')

    def test_missing_unit_with_multiple_local_units_requires_explicit_confirmation(self):
        for unit in ['件','套']:
            Item.objects.create(code='M-00001',name='同编码不同单位',unit=unit,kind='material',default_supply='make',created_by_user_id='manager')
        self.sync([raw(1,unit='')])
        row=ProcessMaterial.objects.get()
        self.assertIsNone(row.item_id);self.assertTrue(row.needs_review)
        selected=self.api('put','settings/process-materials/archive:1/unit',{'expectedVersion':row.row_version,'unit':'套'})['item']
        self.assertEqual(selected['localUnit'],'套')
        self.assertEqual(Item.objects.filter(code=row.code).count(),2)
