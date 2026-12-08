from uuid import uuid4
from unittest.mock import patch
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..production.models import ProductionLine
from ..workshops.models import WorkshopTask
from ..task_handoff.models import ProductionSheetClaim,ProductionSheetFreeze
from ..production_bridge.delivery import deliver


class TaskSheetDispatchTests(WorkshopFixtures,ProcurementTests):
    def setUp(self):
        super().setUp();self.setup_workshops()
        self.production,self.product=self.source();self.order=self.product.task;self.line=self.production.lines.get()

    def sheet(self,extra=False):
        lines=[{'productionLineId':str(self.line.pk),'dueDate':self.due}]
        if extra:
            second=ProductionLine.objects.create(ledger=self.ledger,order=self.production,line_no=2,item=self.item,
                item_code=self.item.code,item_name=self.item.name,unit='件',quantity=3,created_by_user_id='manager')
            lines.append({'productionLineId':str(second.pk),'dueDate':self.due})
        self.order.refresh_from_db()
        body={**self.cmd(self.order),'ledgerId':str(self.ledger.pk),'taskId':str(self.order.pk),'workshop':'wood',
            'documentDate':self.due,'contractName':'测试合同','orderNumber':self.order.number,'leaderUserId':'production',
            'compilerUserId':'manager','taskType':'standard','purposes':['发货生产'],'notes':'','lines':lines}
        return self.api('post','workshops/production-sheets',body)['item']

    def send(self,sheet,ids=None,**kw):
        body={'operationId':str(uuid4()),'expectedVersion':sheet['version'],'lineIds':ids or []}
        return self.api('post',f"production-task-sheets/production/{sheet['id']}/dispatch",body,**kw)

    def test_group_exact_then_whole_and_duplicate_guard(self):
        sheet=self.sheet(extra=True)
        first=self.send(sheet,[sheet['lines'][0]['id']])['item']
        self.assertEqual(ProductionSheetClaim.objects.count(),1)
        self.assertFalse(WorkshopTask.objects.exists())
        self.assertEqual(len(ProductionSheetFreeze.objects.get().snapshot['lines']),2)
        sheet['version']=first['version']
        second=self.send(sheet)['item']
        self.assertEqual(ProductionSheetClaim.objects.count(),2)
        sheet['version']=second['version'];self.send(sheet,status=409)

    def test_pending_ack_keeps_claim_and_bad_ack_retries(self):
        sheet=self.sheet();first=self.send(sheet)['item']
        self.assertIsNone(deliver(first['id'],sender=lambda *_:{}))
        claim=ProductionSheetClaim.objects.get();self.assertTrue(claim.active)
        self.assertFalse(claim.dispatch.delivery.lease_until)
        result={'dispatchId':first['id'],'sheetId':str(uuid4()),'status':'received'}
        self.assertEqual(deliver(first['id'],sender=lambda *_:result),result)
        claim.dispatch.refresh_from_db();self.assertEqual(claim.dispatch.status,'received')

    def test_frozen_sources_and_permissions(self):
        sheet=self.sheet();self.send(sheet,user='outsider',status=403)
        result=self.send(sheet)['item']
        from ..task_handoff.guards import require_run_editable
        from ..shared.errors import DomainError
        with self.assertRaises(DomainError):require_run_editable(ProductionSheetFreeze.objects.get().runs.get())
        sheet['version']=result['version']
        self.send(sheet,[sheet['lines'][0]['id']],status=409)

    def test_old_group_issue_route_closed(self):
        sheet=self.sheet()
        result=self.api('post',f"workshops/production-sheets/{sheet['id']}/issue",{},status=410)
        self.assertEqual(result['code'],'LOCAL_PRODUCTION_ISSUE_CLOSED')
        self.assertFalse(WorkshopTask.objects.exists())

    def assembly(self,quantity='10'):
        self.order.refresh_from_db()
        return self.api('post','assembly/sheets',{**self.cmd(self.order),'taskId':str(self.order.pk),
            'documentDate':self.due,'taskType':'standard','purposes':['发货生产'],'contractName':'合同','orderNumber':self.order.number,
            'leaderUserId':'production','compilerUserId':'manager','lines':[{'taskProductId':str(self.product.pk),
            'splitKey':'','quantity':quantity,'dueDate':self.due}]})['item']

    def test_assembly_compiles_without_local_team_and_pending_quota_counts(self):
        first,second=self.assembly(),self.assembly()
        path=lambda sheet:f"production-task-sheets/assembly/{sheet['id']}/dispatch"
        result=self.api('post',path(first),{'operationId':str(uuid4()),'expectedVersion':first['version']})['item']
        self.assertEqual(result['status'],'pending')
        self.api('post',path(second),{'operationId':str(uuid4()),'expectedVersion':second['version']},status=409)
        self.assertEqual(ProductionSheetClaim.objects.count(),1)
        self.assertFalse(WorkshopTask.objects.exists())

    def register_payload(self,outgoing):
        from ..task_handoff.models import ProductionSheetDispatch
        dispatch=ProductionSheetDispatch.objects.get(pk=outgoing['id']);raw=dispatch.freeze.snapshot['lines'][0]
        ident=str(uuid4());task=str(uuid4())
        route={'routeVersion':None,'steps':[{'name':'木作','processCode':'wood','routePosition':0,'workshopCode':'wood','unitHours':None}]}
        return {'operationId':str(uuid4()),'dispatchId':str(dispatch.pk),'sheetLineId':raw['sheetLineId'],
                'sourceSignature':dispatch.freeze.signature,'batchId':ident,
                'payload':{'batchId':ident,'lines':[{'sourceLineId':raw['sourceId'],'kind':raw['kind'],
                    'productionNumber':raw['productionNumber'],'quantity':raw['quantity'],'materials':[],
                    'route':route,'executions':[{'id':task,'workshop':'wood','segment':0,'positions':[0]}]}]},'actor':{'userId':'production'}}

    def test_registration_preserves_pending_siblings_and_stock_neutrality(self):
        sheet=self.sheet(extra=True);outgoing=self.send(sheet,[sheet['lines'][0]['id']])['item']
        from ..task_handoff.registration import register
        body=self.register_payload(outgoing);self.assertEqual(register(body),register(body))
        self.assertEqual(WorkshopTask.objects.count(),1)
        self.assertFalse(WorkshopTask.objects.get().completed_quantity)
        sheet['version']=outgoing['version'];self.send(sheet)
        self.assertEqual(ProductionSheetClaim.objects.count(),2)

    def test_registration_wrong_quantity_rolls_back(self):
        sheet=self.sheet();outgoing=self.send(sheet)['item']
        from ..task_handoff.registration import register
        from ..shared.errors import DomainError
        body=self.register_payload(outgoing);body['payload']['lines'][0]['quantity']='11'
        with self.assertRaises(DomainError):register(body)
        self.assertFalse(WorkshopTask.objects.exists())
        self.assertIsNone(ProductionSheetClaim.objects.get().batch_id)

    def test_new_ledger_compiles_with_production_directory_reference_only(self):
        from ..workshops.models import Workshop, WorkshopResource, WorkshopOperation
        WorkshopResource.objects.filter(ledger=self.ledger).delete()
        WorkshopOperation.objects.filter(ledger=self.ledger).delete()
        Workshop.objects.filter(ledger=self.ledger).delete()
        with patch('procurement_management_api.production_bridge.transport.call',
                   return_value={'items': [{'code': 'wood', 'name': '生产端木工车间'}]}) as directory:
            sheet = self.sheet()
        directory.assert_called_once()
        self.assertEqual(sheet['workshopName'], '生产端木工车间')
        self.assertFalse(WorkshopResource.objects.exists())
        self.assertFalse(WorkshopOperation.objects.exists())
        self.assertFalse(WorkshopTask.objects.exists())

    def test_execution_register_creates_missing_reference_without_local_configuration(self):
        from ..workshops.models import Workshop
        from ..task_handoff.registration import register
        outgoing = self.send(self.sheet())['item']
        body = self.register_payload(outgoing)
        body['payload']['lines'][0]['route']['steps'][0]['workshopCode'] = 'electronics'
        body['payload']['lines'][0]['executions'][0]['workshop'] = 'electronics'
        self.assertFalse(Workshop.objects.filter(code='electronics').exists())
        register(body)
        workshop = Workshop.objects.get(code='electronics')
        self.assertFalse(workshop.resources.exists())
        self.assertFalse(workshop.operations.exists())
        self.assertEqual(WorkshopTask.objects.get().workshop, workshop)

    def test_history_manifest_is_readonly_repeatable_and_detects_changes(self):
        from ..task_handoff.takeover import inventory,apply
        from ..shared.errors import DomainError
        manifest=inventory();self.assertEqual(manifest['counts']['localExecutions'],0)
        self.assertEqual(apply(self.ctx(),manifest)['status'],'applied')
        self.assertEqual(apply(self.ctx(),manifest)['status'],'already-applied')
        self.assertFalse(ProductionSheetClaim.objects.exists())
        changed={**manifest,'counts':{**manifest['counts'],'drafts':100}}
        with self.assertRaises(DomainError):apply(self.ctx(),changed)

    def test_fixed_history_takeover_does_not_send_sibling_drafts(self):
        from ..task_handoff.takeover import inventory,apply
        from .legacy_workshops import historical_order
        sheet=self.sheet(extra=True)
        historical_order(self.production,self.product,['wood'])
        tasks=list(WorkshopTask.objects.order_by('production_line__line_no'))
        # Only the first line was historically sent; the sibling is still a draft.
        from ..task_handoff.models import LegacyProductionGrant
        LegacyProductionGrant.objects.filter(task=tasks[1]).delete()
        tasks[1].allocations.all().delete();tasks[1].delete()
        LegacyProductionGrant.objects.filter(task=tasks[0]).delete()
        manifest=inventory();self.assertEqual(len(manifest['tasks']),1)
        self.assertEqual(manifest['tasks'][0]['action'],'takeover')
        result=apply(self.ctx(),manifest);self.assertEqual(len(result['dispatchedSheets']),1)
        claims=ProductionSheetClaim.objects.all()
        self.assertEqual(claims.count(),1)
        self.assertEqual(str(claims.get().sheet_line_id),sheet['lines'][0]['id'])

    def test_history_with_execution_remains_fixed_and_readonly_outside_allowlist(self):
        from ..task_handoff.takeover import inventory,apply
        from ..task_handoff.models import LegacyProductionGrant
        from .legacy_workshops import historical_order
        self.sheet();historical_order(self.production,self.product,['wood'])
        task=WorkshopTask.objects.get();LegacyProductionGrant.objects.all().delete()
        task.completed_quantity=1;task.save()
        manifest=inventory();self.assertEqual(manifest['tasks'][0]['action'],'legacy')
        self.assertEqual(apply(self.ctx(),manifest)['legacyTasks'],1)
        self.assertEqual(LegacyProductionGrant.objects.count(),1)
        self.assertFalse(ProductionSheetClaim.objects.exists())
