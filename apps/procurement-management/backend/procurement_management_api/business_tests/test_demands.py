from ..demands.models import DemandDocument
from ..tasks.models import ProcurementTask, IntakeReview
from ..audit.models import BusinessAction
from .base import ProcurementTests


class DemandFlowTests(ProcurementTests):
    def test_create_automatically_creates_task_pending_round_and_source_allocation(
        self,
    ):
        doc = self.demand()
        task = ProcurementTask.objects.get(pk=doc["taskIds"][0])
        self.assertEqual(task.status, "pending_review")
        self.assertEqual(task.reviews.count(), 1)
        self.assertEqual(task.products.get().source_allocations.get().quantity, 10)

    def test_approve_then_designated_buyer_receives(self):
        task = self.received_task()
        self.assertEqual(task["status"], "running")
        self.assertEqual(task["receivedByUserId"], "buyer")
        self.assertEqual(DemandDocument.objects.get().status, "accepted")

    def test_return_then_correction_creates_new_review_and_preserves_opinion(self):
        doc = self.demand()
        task = self.task(doc["taskIds"][0])
        self.api(
            "post",
            f"tasks/{task['id']}/review",
            {
                "expectedVersion": task["version"],
                "sourceSignature": task["sourceSignature"],
                "decision": "return",
                "note": "补规格",
            },
        )
        payload = self.demand_payload(
            expectedVersion=doc["version"], correctionNote="已补充"
        )
        updated = self.api("put", f"demands/{doc['id']}", payload)["item"]
        self.assertEqual(updated["status"], "submitted")
        self.assertEqual(IntakeReview.objects.count(), 2)
        self.assertEqual(
            IntakeReview.objects.order_by("round_no").first().reason, "补规格"
        )

    def test_source_change_request_reopens_and_resubmit_answers_history(self):
        task = self.approved_task()
        self.api(
            "post",
            f"tasks/{task['id']}/source-change",
            {
                "expectedVersion": task["version"],
                "sourceSignature": task["sourceSignature"],
                "note": "请核对型号",
            },
            user="buyer",
        )
        doc = DemandDocument.objects.get()
        self.api(
            "put",
            f"demands/{doc.pk}",
            self.demand_payload(
                expectedVersion=str(doc.row_version), correctionNote="已核实"
            ),
        )
        self.assertEqual(
            ProcurementTask.objects.get().source_changes.get().status, "resubmitted"
        )
        self.assertEqual(
            IntakeReview.objects.order_by("round_no").first().status, "invalidated"
        )

    def test_assignment_changes_invalidate_approval(self):
        task = self.approved_task()
        task = self.api(
            "post",
            f"tasks/{task['id']}/assignments",
            {
                "expectedVersion": task["version"],
                "ownerUserId": "buyer2",
                "assignments": [
                    {"productId": p["id"], "purchaserUserId": "buyer2"}
                    for p in task["products"]
                ],
            },
        )["item"]
        self.api(
            "post",
            f"tasks/{task['id']}/receive",
            {
                "expectedVersion": task["version"],
                "sourceSignature": task["sourceSignature"],
                "confirmedDeliveryDate": self.due,
            },
            user="buyer2",
            status=400,
        )
        self.assertEqual(task["reviews"][0]["status"], "invalidated")

    def test_stale_version_and_forged_status_are_rejected(self):
        doc = self.demand()
        self.api(
            "put",
            f"demands/{doc['id']}",
            self.demand_payload(expectedVersion=999),
            status=409,
        )
        self.api(
            "put",
            f"demands/{doc['id']}",
            self.demand_payload(expectedVersion=doc["version"], status="accepted"),
            status=400,
        )

    def test_failed_demand_rolls_back_aggregate_and_audit(self):
        self.api(
            "post",
            "demands",
            self.demand_payload(requestedBuyerUserId="outsider"),
            status=400,
        )
        self.assertEqual(DemandDocument.objects.count(), 0)
        self.assertEqual(ProcurementTask.objects.count(), 0)
        self.assertEqual(BusinessAction.objects.count(), 0)

    def test_received_source_cannot_be_edited(self):
        self.received_task()
        doc = DemandDocument.objects.get()
        self.api(
            "put",
            f"demands/{doc.pk}",
            self.demand_payload(expectedVersion=doc.row_version),
            status=400,
        )

    def test_remark_demand_does_not_require_products_but_cannot_be_approved(self):
        doc = self.demand(
            kind="purchase",
            departmentId="2",
            materialType="原材料",
            demandType="车间辅材采购",
            detailMode="remark",
            detailRemark="按后附图采购",
            lines=[],
        )
        task = self.task(doc["taskIds"][0])
        self.api(
            "post",
            f"tasks/{task['id']}/review",
            {
                "expectedVersion": task["version"],
                "sourceSignature": task["sourceSignature"],
                "decision": "approve",
                "ownerUserId": "buyer",
                "assignments": [],
            },
            status=400,
        )

    def test_failure_after_aggregate_creation_rolls_back_all_rows(self):
        import uuid

        payload = self.demand_payload()
        payload["lines"].append({**payload["lines"][0], "itemId": str(uuid.uuid4())})
        self.api("post", "demands", payload, status=404)
        self.assertFalse(DemandDocument.objects.exists())
        self.assertFalse(ProcurementTask.objects.exists())
        self.assertFalse(BusinessAction.objects.exists())

    def test_oversized_amount_is_validation_error_and_rollback(self):
        payload = self.demand_payload()
        payload["lines"][0].update(
            quantity="9999999999999999", unitPrice="9999999999999999"
        )
        self.api("post", "demands", payload, status=400)
        self.assertFalse(DemandDocument.objects.exists())

    def test_custom_requirements_are_source_facts_and_projected_for_technical_reads(
        self,
    ):
        payload = self.demand_payload()
        payload["lines"][0].update(
            isCustom=True, customRequirements={"尺寸": "按图", "包装": "独立包装"}
        )
        self.api("post", "demands", payload, status=201)
        technical = self.api("get", "workbench/technical")["items"][0]
        self.assertEqual(technical["products"][0]["requirements"]["包装"], "独立包装")
        self.assertIsNone(technical["assessment"])
