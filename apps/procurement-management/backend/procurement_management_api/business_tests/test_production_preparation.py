"""Production dialogs use local routing instructions and retain execution facts."""
from django.utils import timezone

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..bom.queries import run_detail
from ..material_sync.models import MaterialSyncBinding
from ..tasks.flow_materials import material_executions


class ProductionPreparationTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def test_bom_identity_does_not_import_production_configuration(self):
        order, product = self.source()
        run = order.disposition.bom_run_line.run
        MaterialSyncBinding.objects.create(source_material_id=101, item=self.item,
            observed_revision=timezone.now(), status="ready",
            source_snapshot={"workshopProcess": ["钣金下料", "喷塑", "", None]})
        self.assertEqual(run_detail(run, self.ctx())["lines"][0]["workshopProcess"], [])
        response = self.api("get", f"bom-runs/{run.pk}", user="buyer")["item"]
        self.assertEqual(response["lines"][0]["workshopProcess"], [])

    def test_production_projection_keeps_workshop_operation_worker_and_handoff_history(self):
        workshop, product = self.issue(["sheet"])
        self.plan(workshop)
        self.finish(workshop)
        self.task_command(workshop, "handoffs", decision="rework", recipientUserId="production",
                          reworkFrom=5, note="喷塑不合格，重新加工")
        row = material_executions(product.task)[0]
        self.assertEqual(row["completedQuantity"], "0.000000")
        self.assertEqual(row["taskProductId"], str(product.pk))
        self.assertEqual(row["splitKey"], "")
        self.assertEqual(row["productionOrderIds"], [str(workshop.production_line.order_id)])
        self.assertEqual(row["workshops"][0]["workshopName"], workshop.workshop.name)
        self.assertEqual(row["workshops"][0]["cycle"], 2)
        reports = [record for record in row["records"] if record["kind"] == "report"]
        self.assertEqual(len(reports), len(workshop.operations))
        self.assertEqual(reports[0]["operationName"], workshop.operations[0])
        self.assertTrue(reports[0]["workerName"])
        self.assertEqual(row["records"][-1]["operationName"], "不合格返工")
        self.assertEqual(row["records"][-1]["note"], "喷塑不合格，重新加工")

    def test_multiple_workshops_do_not_double_count_completed_quantity(self):
        workshop, product = self.issue(["sheet", "wood"])
        self.plan(workshop)
        self.finish(workshop)
        row = material_executions(product.task)[0]
        self.assertEqual(row["completedQuantity"], "0.000000")
        self.assertEqual(len(row["workshops"]), 2)
        self.assertEqual(len(row["productionOrderIds"]), 1)

    def test_registration_files_remain_visible_when_operations_are_excluded_from_chat(self):
        from ..attachments.models import Attachment, AttachmentLink
        from ..tasks.models import TaskNodeRecord, TaskPreparationRegistration

        order, product = self.source()
        registration = TaskPreparationRegistration.objects.create(ledger=self.ledger,
            task=product.task, task_product=product, action="production", quantity=10,
            registered_date=self.due, handler_user_id="buyer", created_by_user_id="buyer")
        for index, kind in enumerate(["preparation", "preparation-update"]):
            node = TaskNodeRecord.objects.create(ledger=self.ledger, task=product.task,
                node_id="purchase", kind=kind, note="执行登记附件",
                result_object={"registrationId": str(registration.pk)}, created_by_user_id="buyer")
            attachment = Attachment.objects.create(ledger=self.ledger, storage_key=f"test-{index}",
                filename=f"production-{index}.txt", size=1, sha256="0" * 64, created_by_user_id="buyer")
            AttachmentLink.objects.create(ledger=self.ledger, attachment=attachment,
                object_type="task-node-record", object_id=node.pk, created_by_user_id="buyer")
        result = self.api("get", f"tasks/{product.task_id}/execution-detail", user="buyer")["item"]["taskFlow"]
        self.assertEqual({row["filename"] for row in result["preparations"][0]["attachments"]},
                         {"production-0.txt", "production-1.txt"})
        self.assertEqual(result["records"]["purchase"], [])
