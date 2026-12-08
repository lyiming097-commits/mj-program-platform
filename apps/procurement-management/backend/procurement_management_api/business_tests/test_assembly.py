from uuid import uuid4
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..assembly.models import AssemblySheet
from ..workshops.models import WorkshopTask, Workshop


class AssemblyTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def draft(self, product, quantity="10", user="manager"):
        task = product.task
        task.refresh_from_db()
        group = Workshop.objects.get(ledger=self.ledger, code="assembly").resources.first()
        return self.api("post", "assembly/sheets", {**self.cmd(task), "taskId": str(task.pk), "documentDate": self.due, "taskType": "standard", "purposes": ["订单生产"], "contractName": task.title, "orderNumber": task.number, "groupId": str(group.pk), "leaderUserId": "production", "compilerUserId": user, "lines": [{"taskProductId": str(product.pk), "quantity": quantity, "dueDate": self.due}]}, user=user)["item"]

    def dispatch(self, sheet, status=200, user="manager"):
        return self.api("post", f"assembly/sheets/{sheet['id']}/dispatch", {"operationId": str(uuid4()), "expectedVersion": sheet["version"], 'routeSignature':sheet['routeSignature']}, user=user, status=status)

    def test_save_dispatch_does_not_finish_and_batch_piece_wage(self):
        part, product = self.issue(["wood"])
        self.plan(part)
        self.finish(part)
        self.task_command(part, "handoffs", decision="accept", recipientUserId="production")
        sheet = self.draft(product)
        self.assertFalse(WorkshopTask.objects.filter(assembly_line__isnull=False).exists())
        issued = self.dispatch(sheet)["item"]
        self.assertEqual(issued["status"], "issued")
        assembly = WorkshopTask.objects.get(assembly_line__sheet_id=sheet["id"])
        self.assertEqual(assembly.completed_quantity, 0)
        self.plan(assembly)
        self.task_command(assembly, "reports", operationIndex=0, quantity="4", workerUserId="production", wageMode="piece", rate="2.125")
        self.assertEqual(str(assembly.reports.first().wage_amount), "8.50")
        self.task_command(assembly, "reports", operationIndex=0, quantity="6", workerUserId="production", wageMode="time", hours="2.5", rate="20")
        self.assertEqual(str(assembly.reports.last().wage_amount), "50.00")
        self.assertEqual(assembly.status, "done")
        target = self.api("get", f"assembly/targets?taskId={product.task_id}")["items"][0]["targets"][0]
        self.assertEqual(target["available"], "0")
        self.assertEqual(target["assembled"], "10.000000")

    def test_kit_unknown_blocks_report_and_draft_stays_on_quota_conflict(self):
        part, product = self.issue(["wood"])
        one, two = self.draft(product, "8"), self.draft(product, "8")
        self.assertEqual(self.dispatch(one, status=409)['code'], 'ASSEMBLY_MATERIALS_NOT_READY')
        self.finish(part)
        self.task_command(part, 'handoffs', decision='accept', recipientUserId='production')
        self.dispatch(one)
        self.dispatch(two, status=409)
        self.assertEqual(AssemblySheet.objects.get(pk=two["id"]).status, "draft")
        assembly = WorkshopTask.objects.get(assembly_line__sheet_id=one["id"])
        self.plan(assembly)
        self.api("post", f"workshops/tasks/{assembly.pk}/reports", self.cmd(assembly, operationIndex=0, quantity="1", workerUserId="production", wageMode="piece"))
        self.assertEqual(assembly.reports.count(), 1)

    def test_purchaser_can_dispatch_another_persons_sheet(self):
        part, product = self.issue(["wood"])
        self.finish(part)
        self.task_command(part, 'handoffs', decision='accept', recipientUserId='production')
        sheet = self.draft(product, user="handler")
        self.dispatch(sheet, user="production")
        self.api("get", f"assembly/sheets/{sheet['id']}", user="outsider", status=404)
        self.api("post", f"assembly/sheets/{sheet['id']}/dispatch", {"expectedVersion": sheet["version"], "operationId": str(uuid4()), 'routeSignature':sheet['routeSignature']}, user="handler", status=409)

    def test_empty_automatic_intent_does_not_block_manual_assembly_but_real_batch_does(self):
        from ..production_bridge.models import ProductionReleaseIntent,ProductionReleaseBatch
        order,product=self.source()
        intent=ProductionReleaseIntent.objects.create(ledger=self.ledger,product=product,
            run=order.disposition.bom_run_line.run,config={'confirmed':True},status='blocked',created_by_user_id='buyer')
        sheet=self.draft(product)
        target=AssemblySheet.objects.get(pk=sheet['id']).lines.get().target
        ProductionReleaseBatch.objects.create(ledger=self.ledger,intent=intent,assembly_target=target,
            quantity=1,payload={},status='accepted',created_by_user_id='buyer')
        task=product.task;task.refresh_from_db()
        body={**self.cmd(task),'taskId':str(task.pk),'documentDate':self.due,'taskType':'standard',
            'purposes':['订单生产'],'contractName':task.title,'orderNumber':task.number,
            'groupId':str(target.sheet_lines.first().sheet.group_id),'leaderUserId':'production','compilerUserId':'manager',
            'lines':[{'taskProductId':str(product.pk),'quantity':'1','dueDate':self.due}]}
        result=self.api('post','assembly/sheets',body,status=409)
        self.assertEqual(result['code'],'EXTERNAL_EXECUTION_READ_ONLY')
