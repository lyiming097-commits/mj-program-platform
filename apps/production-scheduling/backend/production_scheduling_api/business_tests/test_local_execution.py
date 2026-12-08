"""Real local dispatch paths with admitted facts supplied only by test fixtures."""
from decimal import Decimal
from uuid import uuid4
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from .assembly_fixtures import AssemblyFixtures
from ..assembly.models import AssemblyTarget,AssemblySheet
from ..workshops.models import WorkshopTask,WarehouseCollaboration
from ..workshops.process_models import WorkshopExecutionStep


class FrozenRouteTests(WorkshopFixtures,ProcurementTests):
    def setUp(self):
        super().setUp();self.setup_workshops()

    def test_dispatch_freezes_local_route_and_rejects_stale_configuration(self):
        order,product=self.source()
        path='settings/process-routes/'+str(self.item.pk)
        route={'expectedVersion':0,'unit':'件','enabled':True,'steps':[
            {'processCode':'sheet_cut','pieceWorkHours':'0.123456'},
            {'processCode':'wood','timedWorkHours':'0.500001'}]}
        self.api('put',path,route)
        context=self.api('get','workshops/sources/'+str(order.pk)+'/issue-context')['item']
        route.update(expectedVersion=2,steps=[{'processCode':'sheet_cut','pieceWorkHours':'0.500001'}])
        saved=self.api('get',path)['item']
        route['expectedVersion']=int(saved['version'])
        self.api('put',path,route)
        command={**self.cmd(order),'routeSignature':context['routeSignature']}
        self.assertEqual(self.api('post','workshops/sources/'+str(order.pk)+'/issue',command,status=409)['code'],'PROCESS_SOURCE_CHANGED')
        self.assertFalse(WorkshopTask.objects.exists())
        context=self.api('get','workshops/sources/'+str(order.pk)+'/issue-context')['item']
        command.update(operationId=str(uuid4()),routeSignature=context['routeSignature'])
        result=self.api('post','workshops/sources/'+str(order.pk)+'/issue',command)
        self.assertEqual(result,self.api('post','workshops/sources/'+str(order.pk)+'/issue',command))
        self.assertEqual(WorkshopTask.objects.count(),1)
        step=WorkshopExecutionStep.objects.get()
        self.assertEqual(step.unit_hours,Decimal('0.500001'))
        route['expectedVersion']=int(self.api('get',path)['item']['version'])
        route['steps'][0]['pieceWorkHours']='1'
        self.api('put',path,route)
        step.refresh_from_db();self.assertEqual(step.unit_hours,Decimal('0.500001'))


class AssemblyExecutionTests(AssemblyFixtures,ProcurementTests):
    def test_missing_kit_rejects_dispatch_without_advancing_execution(self):
        _,product=self.source();sheet=self.draft(product)
        response=self.dispatch(sheet,status=409)
        self.assertEqual(response['code'],'ASSEMBLY_MATERIALS_NOT_READY')
        self.assertFalse(WorkshopTask.objects.exists())
        self.assertEqual(AssemblySheet.objects.get().status,'draft')

    def test_explicit_local_kit_dispatch_report_handoff_and_unconnected_receipt(self):
        _,product=self.source()
        product.quantity=Decimal('10.000001');product.save()
        sheet=self.draft(product,quantity='10.000001')
        target=AssemblyTarget.objects.get()
        target.source_snapshot={'kit':{'sourceSignature':product.source_signature,'readyQuantity':'10.000001'}}
        target.save()
        self.dispatch(sheet)
        task=WorkshopTask.objects.get()
        self.plan(task)
        self.task_command(task,'reports',operationIndex=0,quantity='10.000001',workerUserId='production',wageMode='time',hours='1.0001',rate='10')
        self.assertEqual(task.completed_quantity,Decimal('10.000001'))
        self.task_command(task,'handoffs',decision='accept',recipientUserId='production')
        self.assertEqual(task.status,'handed_off')
        path='workshops/tasks/'+str(task.pk)+'/warehouse-requests'
        self.assertEqual(self.api('post',path,self.cmd(task),status=409)['code'],'INTEGRATION_NOT_CONFIGURED')
        self.assertFalse(WarehouseCollaboration.objects.exists())

    def test_custom_multi_step_assembly_report_and_handoff_preserve_limits(self):
        from ..workshops.process_models import ProcessDefinition,MaterialProcessRoute,MaterialProcessStep
        from ..workshops.models import Workshop
        _,product=self.source()
        workshop=Workshop.objects.get(code='assembly',ledger=self.ledger)
        steps=[ProcessDefinition.objects.create(name=name,workshop=workshop,created_by_user_id='manager') for name in ('组装','检测')]
        route=MaterialProcessRoute.objects.create(item=product.item,unit=product.unit,created_by_user_id='manager')
        for index,step in enumerate(steps):MaterialProcessStep.objects.create(route=route,position=index,process_code=step.code,piece_work_hours='0.123456',created_by_user_id='manager')
        sheet=self.draft(product)
        target=AssemblyTarget.objects.get()
        target.source_snapshot={'kit':{'sourceSignature':product.source_signature,'readyQuantity':'10'}};target.save()
        self.dispatch(sheet);task=WorkshopTask.objects.get()
        self.assertEqual(task.operations,['组装','检测'])
        self.assertEqual(WorkshopTask.objects.count(),1)
        self.api('post',f'workshops/tasks/{task.pk}/reports',self.cmd(task,operationIndex=1,quantity='1',workerUserId='production'),status=409)
        self.task_command(task,'reports',operationIndex=0,quantity='10',workerUserId='production',wageMode='time',hours='1',rate='10')
        self.assertEqual(task.completed_quantity,0)
        self.task_command(task,'reports',operationIndex=1,quantity='10',workerUserId='production',wageMode='time',hours='1',rate='10')
        self.assertEqual(task.completed_quantity,Decimal(10))
        self.task_command(task,'handoffs',decision='accept',recipientUserId='production')
        self.assertEqual(task.status,'handed_off')
