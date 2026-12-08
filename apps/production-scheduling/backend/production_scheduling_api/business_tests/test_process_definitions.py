"""Database directory, fresh-install preparation and immutable execution contracts."""
from copy import deepcopy
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from django.apps import apps
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIRequestFactory
from .base import ProcurementMixin, organization
from .test_task_handoff import ReceivedSheetFixture
from ..catalogs.models import Item, Ledger
from ..workshops.models import Workshop, WorkshopResource, WorkshopTask
from ..workshops.process_models import ProcessDefinition, MaterialProcessRoute, MaterialProcessStep, WorkshopExecutionStep
from ..task_handoff.models import ReceivedProductionLine

PATH='settings/process-definitions'

class FreshDirectoryTests(ReceivedSheetFixture, TestCase):
    # Deliberately bypass ProcurementMixin.setUp: no sample directory or groups.
    def setUp(self):
        self.factory=APIRequestFactory()
        mock=patch('production_scheduling_api.access.queries.get_auth_organization_snapshot',return_value=organization())
        mock.start();self.addCleanup(mock.stop)
        self.ledger=Ledger.objects.get(code='__production_workspace__')
        self.item=Item.objects.create(code='FRESH',name='新安装物料',unit='件',created_by_user_id='manager')
        self.setup_received_sheet()

    def create(self, name='自定义工序', workshop='wood', **extra):
        return self.api('post',PATH,{'operationId':str(uuid4()),'name':name,'workshopCode':workshop,**extra})['item']

    def prepare(self, **values):
        line=ReceivedProductionLine.objects.get(active=True)
        return self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',{
            'operationId':str(uuid4()),'expectedVersion':line.row_version,'steps':[],'materials':[],**values})['item']

    def test_new_install_has_only_four_empty_workshops_and_readonly_config(self):
        self.assertEqual(set(Workshop.objects.values_list('code',flat=True)),{'sheet','wood','assembly','electronics'})
        self.assertFalse(Workshop.objects.exclude(staff=0,daily_hours=0,continuation_days=0,short_process_name='').exists())
        self.assertFalse(ProcessDefinition.objects.exists());self.assertFalse(WorkshopResource.objects.exists())
        self.assertFalse(WorkshopTask.objects.exists())
        rows=self.api('get','workshops/configurations')['items']
        self.assertTrue(all(x['operations']==[] for x in rows))
        self.api('post','workshops/configurations',{'operationId':str(uuid4())},status=405)

    def test_empty_catalog_generates_deferred_task_without_initialization(self):
        self.receive();first=self.prepare(deferConfiguration=True)
        self.assertTrue(first['preparationPending']);self.assertEqual(WorkshopTask.objects.count(),1)
        self.assertFalse(WorkshopExecutionStep.objects.exists());self.assertFalse(ProcessDefinition.objects.exists())
        task=WorkshopTask.objects.get()
        self.api('post',f'workshops/tasks/{task.pk}/reports',{'operationId':str(uuid4()),'expectedVersion':task.row_version,
            'operationIndex':0,'quantity':'1','workerUserId':'production'},status=409)

    def test_assembly_deferred_needs_neither_implicit_route_nor_group(self):
        self.data['kind']='assembly';self.data['header']['workshop']='assembly';self.data['lines'][0]['kind']='assembly'
        self.data['lines'][0]['sourceKey']='assembly:'+str(uuid4())
        self.receive();self.prepare(deferConfiguration=True)
        task=WorkshopTask.objects.get()
        self.assertIsNone(task.assembly_line.sheet.group_id)
        self.assertEqual(task.operations,[]);self.assertFalse(WorkshopResource.objects.exists())

    def test_missing_workshop_returns_readonly_503_and_prepare_rolls_back(self):
        Workshop.objects.get(code='wood').delete();self.receive()
        result=self.api('get','workshops/configurations',status=503)
        self.assertEqual(result['code'],'BASE_WORKSHOPS_NOT_READY')
        line=ReceivedProductionLine.objects.get()
        self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',{'operationId':str(uuid4()),'expectedVersion':1,
            'steps':[],'materials':[],'deferConfiguration':True},status=503)
        self.assertEqual(Workshop.objects.count(),3);self.assertFalse(WorkshopTask.objects.exists())

    def test_create_rename_disable_idempotency_versions_and_permissions(self):
        body={'operationId':str(uuid4()),'name':'精加工','workshopCode':'wood'}
        row=self.api('post',PATH,body)['item']
        self.assertEqual(self.api('post',PATH,body)['item'],row)
        self.api('post',PATH,{**body,'name':'另一工序'},status=409)
        self.api('post',PATH,{**body,'operationId':str(uuid4())},status=409)
        same_name=self.create('精加工','sheet');self.assertNotEqual(same_name['code'],row['code'])
        self.api('post',PATH,{'operationId':str(uuid4()),'name':'不允许','workshopCode':'wood'},user='outsider',status=403)
        change={'operationId':str(uuid4()),'expectedVersion':row['version'],'name':'精加工二','enabled':False}
        updated=self.api('put',PATH+'/'+row['code'],change)['item']
        self.assertEqual(updated['workshopCode'],'wood');self.assertFalse(updated['enabled'])
        self.assertEqual(self.api('put',PATH+'/'+row['code'],change)['item'],updated)
        self.api('put',PATH+'/'+row['code'],{**change,'operationId':str(uuid4())},status=409)
        self.api('put',PATH+'/'+row['code'],{**change,'operationId':str(uuid4()),'expectedVersion':updated['version'],'workshopCode':'sheet'},status=400)
        self.assertEqual(self.api('get',PATH+'/'+row['code'])['item'],updated)
        self.api('delete',PATH+'/'+row['code'],status=405)

    def test_filters_pagination_and_constant_query_count(self):
        for n in range(23):self.create('工序'+str(n),'wood',enabled=n%2==0)
        data=self.api('get',PATH,{'workshop':'wood','enabled':'false','pageSize':20})
        self.assertEqual(data['total'],11)
        self.assertTrue(all(not row['enabled'] for row in data['items']))
        self.assertEqual(self.api('get',PATH,{'page':2,'pageSize':20})['items'].__len__(),3)
        with CaptureQueriesContext(connection) as queries:self.api('get',PATH,{'pageSize':100})
        self.assertLess(len(queries),7)
        self.assertEqual(self.api('get',PATH,{'q':'工序22'})['total'],1)

    def test_disabled_route_needs_maintenance_and_cannot_prepare_but_frozen_unchanged(self):
        row=self.create('精加工')
        route=self.api('put','settings/process-routes/'+str(self.item.pk),{'expectedVersion':0,'unit':'件',
            'steps':[{'processCode':row['code'],'pieceWorkHours':'0.123456'}]})['item']
        self.receive();self.prepare(steps=[{'processCode':row['code']}])
        task=WorkshopTask.objects.get();snapshot=deepcopy(task.route_snapshot)
        self.api('put',PATH+'/'+row['code'],{'operationId':str(uuid4()),'expectedVersion':row['version'],'name':'改名并停用','enabled':False})
        task.refresh_from_db();self.assertEqual(task.route_snapshot,snapshot)
        self.assertEqual(task.execution_steps.get().name,'精加工')
        self.assertEqual(self.api('get','settings/process-materials',{'q':'FRESH'})['items'][0]['status'],'route')
        self.api('put','settings/process-routes/'+str(self.item.pk),{'expectedVersion':route['version'],'unit':'件',
            'steps':[{'processCode':row['code']}]},status=409)

    def test_multi_step_assembly_and_wrong_workshop_rejected(self):
        a=self.create('装配前段','assembly');b=self.create('装配后段','assembly');wood=self.create('木工')
        self.data['kind']='assembly';self.data['header']['workshop']='assembly';self.data['lines'][0]['kind']='assembly'
        self.data['lines'][0]['sourceKey']='assembly:'+str(uuid4());self.receive()
        group=WorkshopResource.objects.create(ledger=self.ledger,workshop=Workshop.objects.get(code='assembly'),name='小组',staff=1,created_by_user_id='manager')
        line=ReceivedProductionLine.objects.get()
        self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',{'operationId':str(uuid4()),'expectedVersion':1,
            'steps':[{'processCode':wood['code']}],'materials':[],'groupId':str(group.pk)},status=409)
        self.prepare(steps=[{'processCode':a['code']},{'processCode':b['code']}],groupId=str(group.pk))
        task=WorkshopTask.objects.get();self.assertEqual(task.operations,['装配前段','装配后段'])
        self.assertEqual(task.execution_steps.count(),2)
        self.assertEqual(task.feeding_lines.count(),0)

    def test_read_submit_directory_rename_conflicts(self):
        row=self.create();self.receive();line=ReceivedProductionLine.objects.get()
        data=self.api('get',f'received-task-sheets/lines/{line.pk}/prepare')['item']
        # Explicit route provides the changed catalog identity even if no material route exists.
        self.api('put','settings/process-routes/'+str(self.item.pk),{'expectedVersion':0,'unit':'件','steps':[{'processCode':row['code']}]})
        result=self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',{'operationId':str(uuid4()),'expectedVersion':1,
            'routeSignature':data['routeSignature'],'steps':[{'processCode':row['code']}],'materials':[]},status=409)
        self.assertEqual(result['code'],'PROCESS_SOURCE_CHANGED');self.assertFalse(WorkshopTask.objects.exists())

    def test_foundation_repair_is_idempotent_preserves_config_and_no_unused_processes(self):
        migration=import_module('production_scheduling_api.migrations.0015_auto_workshops_process_definitions')
        sheet=Workshop.objects.get(code='sheet');sheet.staff=7;sheet.short_process_name='自定';sheet.save()
        Workshop.objects.get(code='wood').delete()
        for _ in range(2):migration.initialize_foundation(apps,SimpleNamespace(connection=connection))
        sheet.refresh_from_db();self.assertEqual((sheet.staff,sheet.short_process_name),(7,'自定'))
        self.assertEqual(Workshop.objects.count(),4);self.assertFalse(ProcessDefinition.objects.exists())

    def test_migration_only_recovers_used_codes_and_refuses_unverifiable(self):
        migration=import_module('production_scheduling_api.migrations.0015_auto_workshops_process_definitions')
        route=MaterialProcessRoute.objects.create(item=self.item,unit='件',created_by_user_id='manager')
        step=MaterialProcessStep.objects.create(route=route,position=0,process_code='sheet_cut',created_by_user_id='manager')
        migration.initialize_foundation(apps,SimpleNamespace(connection=connection))
        self.assertEqual(list(ProcessDefinition.objects.values_list('code',flat=True)),['sheet_cut'])
        step.process_code='unverifiable';step.save()
        with self.assertRaisesMessage(RuntimeError,'工序历史关联待核验'):migration.initialize_foundation(apps,SimpleNamespace(connection=connection))

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import close_old_connections
from django.test import TransactionTestCase, skipUnlessDBFeature

@skipUnlessDBFeature('has_select_for_update')
class DefinitionConcurrencyTests(ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        from ..workshops.aps.models import APSMutex
        APSMutex.objects.get_or_create(key='shared')

    def race(self, call):
        gate=Barrier(2)
        def run(index):
            close_old_connections();gate.wait()
            try:return call(index)
            finally:connection.close()
        with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(run,range(2)))

    def test_two_directory_writers_cannot_overwrite_same_version(self):
        row=ProcessDefinition.objects.get(code='wood')
        from ..workshops.process_definition_views import Definition
        def update(index):
            request=self.factory.put('/',{'operationId':str(uuid4()),'expectedVersion':row.row_version,'name':'并发改名'+str(index),'enabled':True},format='json')
            request.auth_user_id='manager';request.auth_can_use_system_admin=True
            return Definition.as_view()(request,code=row.code).status_code
        self.assertEqual(sorted(self.race(update)),[200,409])

    def test_disable_serializes_with_new_route_save(self):
        row=ProcessDefinition.objects.get(code='wood')
        from ..workshops.process_definition_views import Definition
        from ..workshops.process_views import ProcessRoute
        def write(index):
            if index==0:
                request=self.factory.put('/',{'operationId':str(uuid4()),'expectedVersion':row.row_version,'name':row.name,'enabled':False},format='json')
                view=lambda:Definition.as_view()(request,code=row.code)
            else:
                request=self.factory.put('/',{'expectedVersion':0,'unit':self.item.unit,'steps':[{'processCode':row.code}]},format='json')
                view=lambda:ProcessRoute.as_view()(request,item_id=self.item.pk)
            request.auth_user_id='manager';request.auth_can_use_system_admin=True
            return view().status_code
        result=self.race(write)
        self.assertEqual(result[0],200);self.assertIn(result[1],[200,409])
        row.refresh_from_db();self.assertFalse(row.enabled)
        if result[1]==200:
            from ..process_materials.queries import listing
            self.assertEqual(listing({'q':self.item.code}).get()['ui_status'],'route')
