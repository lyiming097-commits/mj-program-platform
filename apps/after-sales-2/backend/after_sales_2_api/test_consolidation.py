import copy
import json
from decimal import Decimal
from unittest.mock import patch
from django.apps import apps
from django.test import TestCase, RequestFactory
from .consolidation import Conflict, EXTRA_TABLES, digest, plan, rewrite_live
from .management.commands.consolidate_legacy import current_snapshot
from .models import ServiceProject, ProjectNode, PresalesTask, PresalesTaskReview, PrivateAttachment
from .consolidation_models import ConsolidationRun, ConsolidationMapping
from .consolidation_projection import projected_snapshot
from . import legacy_links


class ConsolidationTests(TestCase):
    def snapshots(self):
        models = {m._meta.db_table:m for m in apps.get_app_config('after_sales_2_api').get_models() if not m._meta.db_table.startswith('consolidation_')}
        target = current_snapshot(models)
        for table in target['tables'].values():
            table['rows'] = []
        source = copy.deepcopy(target); source['source'] = 'after_sales_api'; source['files'] = {}
        for name in EXTRA_TABLES:
            del source['tables'][name]
        return source, target

    def rows(self, snapshot, model, instances):
        fields = model._meta.concrete_fields
        from .management.commands.consolidate_legacy import Encoder
        snapshot['tables'][model._meta.db_table]['rows'] = json.loads(json.dumps([
            {f.attname:getattr(r,f.attname) for f in fields} for r in instances],cls=Encoder))

    def test_crm_source_wins_and_retains_target_id(self):
        s,t = self.snapshots()
        old = ServiceProject(id=100, code='OLD', service_type='presales',source_crm_id='crm-1',status='in_progress',current_node_key='scheme')
        new = ServiceProject(id=200, code='NEW', service_type='presales',source_crm_id='crm-1',status='pending')
        self.rows(s,ServiceProject,[old]);self.rows(t,ServiceProject,[new])
        writes,archive,maps,report = plan(s,t,{})
        self.assertEqual(writes['service_projects'][0]['id'],200)
        self.assertEqual(writes['service_projects'][0]['current_node_key'],'scheme')
        self.assertEqual(report['target_after']['service_projects'],1)

    def test_same_name_local_projects_do_not_deduplicate(self):
        s,t=self.snapshots()
        self.rows(s,ServiceProject,[ServiceProject(id=5,code='OLD',name='同名',service_type='presales')])
        self.rows(t,ServiceProject,[ServiceProject(id=5,code='NEW',name='同名',service_type='presales')])
        _,_,_,report=plan(s,t,{})
        self.assertEqual(report['target_after']['service_projects'],2)

    def test_ambiguous_source_crm_projects_block_instead_of_overwriting(self):
        s,t = self.snapshots()
        self.rows(s,ServiceProject,[ServiceProject(id=i,code=str(i),service_type='presales',source_crm_id='same-crm') for i in [1,2]])
        self.rows(t,ServiceProject,[ServiceProject(id=20,code='TARGET',service_type='presales',source_crm_id='same-crm')])
        with self.assertRaisesRegex(Conflict,'Ambiguous source natural key'):
            plan(s,t,{})

    def test_typed_json_and_external_identity(self):
        m={'private_attachments':{6:90},'project_assignments':{5:70},'service_providers':{6:80},'presales_approval_steps':{5:60}}
        raw={'fieldSubmissions':{'5':{'providerId':6,'updatedActorId':'6'}},'schemeRounds':[{'attachmentIds':[6]}], 'approvalSteps':[{'id':5}], 'relatedProducts':[{'productId':6,'productThumb':'/api/after-sales/product-catalog/6/image?variant=thumbnail'}]}
        out=rewrite_live(raw,m)
        self.assertEqual(out['fieldSubmissions']['70'],{'providerId':80,'updatedActorId':'6'})
        self.assertEqual(out['schemeRounds'][0]['attachmentIds'],[90])
        self.assertEqual(out['approvalSteps'][0]['id'],60)
        self.assertEqual(out['relatedProducts'][0]['productId'],6)
        self.assertIn('/api/after-sales-2/',out['relatedProducts'][0]['productThumb'])
        self.assertIn('5',raw['fieldSubmissions'])

    def test_missing_and_unknown_refs_block(self):
        for value in [{'attachmentIds':[999]}, {'unexpectedId':9}, {'url':'/api/after-sales/unknown/3'}]:
            with self.assertRaises(Conflict):rewrite_live(value,{'private_attachments':{}})

    def test_unknown_tables_block(self):
        s,t=self.snapshots();s['tables']['unknown']={'fields':{},'rows':[]}
        with self.assertRaises(Conflict):plan(s,t,{})

    def test_retained_target_foreign_key_to_removed_record_blocks(self):
        s,t=self.snapshots()
        self.rows(t,ProjectNode,[ProjectNode(id=1,project_id=999,node_key='a',sequence=1)])
        with self.assertRaises(Conflict):plan(s,t,{})

    def test_idempotency_and_post_import_changes_block(self):
        s,t=self.snapshots();self.rows(s,ServiceProject,[ServiceProject(id=2,code='A',service_type='presales')])
        writes,_,maps,_=plan(s,t,{})
        t['tables']['service_projects']['rows']=writes['service_projects']
        again,_,_,_=plan(s,t,{},maps)
        self.assertEqual(again['service_projects'],[])
        t['tables']['service_projects']['rows'][0]['name']='后来修改'
        with self.assertRaises(Conflict):plan(s,t,{},maps)

    def test_target_deleted_id_high_water_is_never_reused(self):
        s,t=self.snapshots();t['tables']['service_projects']['high_water_id']=5000
        self.rows(s,ServiceProject,[ServiceProject(id=2,code='A',service_type='presales')])
        writes,_,_,_=plan(s,t,{})
        self.assertEqual(writes['service_projects'][0]['id'],5001)

    def test_seed_fingerprint_change_and_real_adoption_block(self):
        s,t=self.snapshots()
        seed=ServiceProject(id=1,code='PS-2026-001',service_type='presales',created_by='system-seed',updated_by='system-seed',business_data={'source':'迈杰售后技术服务软件原型'})
        self.rows(t,ServiceProject,[seed]);row=t['tables']['service_projects']['rows'][0]
        baseline={'service_projects':{'1':digest(row)}}
        row['name']='后来改变'
        with self.assertRaises(Conflict):plan(s,t,baseline)
        row['name']=''
        self.rows(t,ProjectNode,[ProjectNode(id=4,project_id=1,node_key='a',sequence=1,created_by='real-user')])
        with self.assertRaises(Conflict):plan(s,t,baseline)

    def test_review_snapshot_is_immutable(self):
        s,t=self.snapshots()
        self.rows(s,ServiceProject,[ServiceProject(id=99,code='A',service_type='presales')])
        self.rows(s,PresalesTask,[PresalesTask(id=8,code='T',project_id=99,assignee_user_id='u',assignee_name='U',current_review_id=4)])
        snapshot={'id':8,'projectId':99,'archiveIds':[88],'description':'99不可改'}
        self.rows(s,PresalesTaskReview,[PresalesTaskReview(id=4,task_id=8,attempt=1,submitted_revision=1,snapshot=snapshot)])
        writes,_,maps,_=plan(s,t,{})
        self.assertEqual(writes['presales_task_reviews'][0]['snapshot'],snapshot)
        self.assertEqual(writes['presales_tasks'][0]['current_review_id'],writes['presales_task_reviews'][0]['id'])
        self.assertEqual(next(m['source_row']['snapshot'] for m in maps if m['source_table']=='presales_task_reviews'),snapshot)

    def test_legacy_resolver_calls_destination_scope(self):
        run=ConsolidationRun.objects.create(source_digest='a'*64)
        ConsolidationMapping.objects.create(source_table='service_projects',source_id=23,target_id=99,source_hash='b'*64,target_hash='c'*64,source_row={},run=run)
        request=RequestFactory().get('/api/after-sales-2/legacy/resolve',{'kind':'project','id':'23'})
        request.auth_user_id='ordinary-proxy-target'
        denied=legacy_links.views._error('无权',status=404,code='PROJECT_NOT_FOUND')
        with patch.object(legacy_links.views,'_ensure_app_admin',return_value=None), patch.object(legacy_links.views,'_project_access',return_value=(None,None,False,denied)) as guard:
            response=legacy_links.resolve(request)
        self.assertEqual(response.status_code,404);guard.assert_called_once_with(request,99,include_deleted=True)

    def test_snapshot_projection_does_not_modify_source_or_remap_new_snapshot(self):
        run=ConsolidationRun.objects.create(source_digest='d'*64)
        snapshot={'id':8,'projectId':99,'archiveIds':[88]}
        for table,old,new,row in [('presales_tasks',8,18,{'completion_snapshot':snapshot}),('service_projects',99,199,{}),('private_attachments',88,188,{})]:
            ConsolidationMapping.objects.create(source_table=table,source_id=old,target_id=new,source_hash='b'*64,target_hash='c'*64,source_row=row,run=run)
        projected=projected_snapshot('presales_tasks',18,snapshot)
        self.assertEqual(projected['archiveIds'],[188]);self.assertEqual(snapshot['archiveIds'],[88])
        newer={'id':18,'projectId':199,'archiveIds':[188]}
        self.assertEqual(projected_snapshot('presales_tasks',18,newer),newer)
