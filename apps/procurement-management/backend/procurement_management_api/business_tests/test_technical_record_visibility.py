from uuid import uuid4

from .base import ProcurementTests
from ..audit.models import BusinessAction
from ..tasks.models import TaskNodeRecord


class TechnicalRecordVisibilityTests(ProcurementTests):
    def test_technical_updates_do_not_create_chat_records_or_display_history(self):
        task = self.received_task()
        note = "图纸标识改为已完成（用户主动说明）"
        message = self.api("post", f"tasks/{task['id']}/node-records", {
            "expectedVersion": task["version"], "operationId": str(uuid4()),
            "nodeId": "purchase", "kind": "note", "note": note,
        }, user="buyer", status=201)["item"]
        historical = TaskNodeRecord.objects.create(
            ledger=self.ledger, task_id=task["id"], node_id="purchase", kind="technical",
            note="历史技术标识记录", created_by_user_id="buyer",
        )

        for field in ["drawing", "bom"]:
            for value in [True, False]:
                with self.subTest(field=field, value=value):
                    current = self.task(task["id"])
                    self.api("post", f"tasks/{task['id']}/flow/technical", {
                        "expectedVersion": current["version"], "operationId": str(uuid4()),
                        "productId": task["products"][0]["id"], "splitKey": "",
                        "field": field, "value": value,
                    }, user="buyer")
                    flow = self.api("get", f"tasks/{task['id']}/execution-detail", user="buyer")["item"]["taskFlow"]
                    self.assertEqual(flow["products"][0][field], value)
                    self.assertEqual([row["id"] for row in flow["records"]["purchase"]], [message["id"]])
                    self.assertEqual(flow["records"]["purchase"][0]["note"], note)
                    self.assertNotIn("task_flow_technical", [row["action"] for row in flow["activity"]])
                    self.assertNotIn("execution_node_record", [row["action"] for row in flow["activity"]])

        self.assertEqual(list(TaskNodeRecord.objects.filter(task_id=task["id"], kind="technical").values_list("pk", flat=True)), [historical.pk])
        self.assertEqual(BusinessAction.objects.filter(object_id=task["id"], action="task_flow_technical").count(), 4)
