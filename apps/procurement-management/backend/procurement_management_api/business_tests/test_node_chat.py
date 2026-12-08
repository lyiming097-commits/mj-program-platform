from tempfile import TemporaryDirectory
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import resolve
from django.utils import timezone

from .base import PREFIX, ProcurementTests
from ..attachments.models import Attachment, AttachmentLink
from ..tasks.flow_nodes import NODE_IDS
from ..tasks.models import ProcurementTask, TaskArchive, TaskNodeRecord
from ..tasks.node_records import records_by_node


class NodeChatTests(ProcurementTests):
    def send(self, task, node, *, user="buyer", status=201, **overrides):
        body = {
            "expectedVersion": self.task(task["id"])["version"],
            "operationId": str(uuid4()), "nodeId": node, "kind": "chat", "note": f"{node}留言",
            **overrides,
        }
        return self.api("post", f"tasks/{task['id']}/node-records", body, user=user, status=status)

    def flow(self, task, user="manager"):
        return self.api("get", f"tasks/{task['id']}/execution-detail", user=user)["item"]["taskFlow"]

    def upload(self, record, user="buyer", status=201):
        request = self.factory.post(PREFIX + "attachments", {
            "objectType": "task-node-record", "objectId": record["id"],
            "expectedVersion": record["version"],
            "file": SimpleUploadedFile("节点说明.txt", b"node attachment", content_type="text/plain"),
        }, format="multipart")
        request.auth_user_id = request.auth_actor_user_id = request.auth_user_name = user
        request.auth_is_proxy = request.auth_can_use_system_admin = False
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, status, response.data)
        return response.data

    def test_all_nodes_have_isolated_persistent_conversations(self):
        task = self.received_task()
        before = self.flow(task)
        messages = {node: self.send(task, node)["item"] for node in NODE_IDS}
        after = self.flow(task, "buyer")
        self.assertEqual(set(after["records"]), set(NODE_IDS))
        for node in NODE_IDS:
            with self.subTest(node=node):
                rows = after["records"][node]
                self.assertEqual([row["id"] for row in rows], [messages[node]["id"]])
                self.assertEqual(rows[0]["note"], f"{node}留言")
                self.assertEqual(rows[0]["createdByName"], "buyer")
                self.assertTrue(rows[0]["createdAt"])
        self.assertEqual([node["percent"] for node in before["nodes"]], [node["percent"] for node in after["nodes"]])
        other_task = self.received_task()
        self.assertTrue(all(not rows for rows in self.flow(other_task)["records"].values()))
        self.send(task, "unknown-node", status=400)

    def test_approval_and_receipt_can_be_discussed_before_receiving(self):
        demand = self.demand()
        task = self.task(demand["taskIds"][0])
        self.assertFalse(task["receivedAt"])
        self.send(task, "intake_approval", user="manager")
        self.send(task, "pending", user="manager")
        self.assertEqual(len(self.flow(task)["records"]["intake_approval"]), 1)
        self.assertEqual(self.task(task["id"])["status"], "pending_review")

    def test_business_records_stay_available_but_only_user_messages_enter_chat(self):
        task = self.received_task()
        note = "多功能电子讲台 · 零部件采购 1.0000 套；"
        business = [TaskNodeRecord.objects.create(
            ledger=self.ledger, task_id=task["id"], node_id=node, kind=kind,
            note=note, created_by_user_id="buyer",
        ) for node, kind in [
            ("purchase", "preparation"), ("purchase", "preparation-update"),
            ("assembly", "assembly-plan"), ("assembly", "assembly-delivery"),
            ("assembly", "assembly-inspection"),
        ]]
        attachment = Attachment.objects.create(
            ledger=self.ledger, storage_key="test-only", filename="执行登记.txt",
            size=1, sha256="0" * 64, created_by_user_id="buyer",
        )
        messages = {}
        for node in ["purchase", "assembly"]:
            messages[node] = [self.send(task, node, kind=kind, note=note)["item"]
                              for kind in ["note", "chat"]]
        for record_id in [business[0].pk, messages["purchase"][1]["id"]]:
            AttachmentLink.objects.create(
                ledger=self.ledger, object_type="task-node-record", object_id=record_id,
                attachment=attachment, created_by_user_id="buyer",
            )

        flow = self.flow(task)
        for node, expected in messages.items():
            with self.subTest(node=node):
                self.assertEqual([row["id"] for row in flow["records"][node]],
                                 [row["id"] for row in reversed(expected)])
                self.assertTrue(all(row["note"] == note for row in flow["records"][node]))
        self.assertEqual(flow["records"]["purchase"][0]["attachments"][0]["filename"], "执行登记.txt")

        # Business records and their attachments still serve the operation details.
        grouped = records_by_node(ProcurementTask.objects.get(pk=task["id"]), {"buyer": "采购员"})
        business_ids = {str(row.pk) for row in business}
        self.assertTrue(business_ids.issubset({row["id"] for rows in grouped.values() for row in rows}))
        original = next(row for row in grouped["purchase"] if row["id"] == str(business[0].pk))
        self.assertEqual(original["attachments"][0]["filename"], "执行登记.txt")
        self.assertEqual(TaskNodeRecord.objects.filter(pk__in=business_ids).count(), len(business))

    def test_readonly_warehouse_facts_can_be_discussed_without_editing_them(self):
        task = self.received_task()
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            for node in ["quality", "warehouse", "shipping"]:
                record = self.send(task, node)["item"]
                self.upload(record)
                projected = self.flow(task, "buyer")
                capability = next(row for row in projected["nodes"] if row["id"] == node)["capabilities"]
                self.assertFalse(capability["canEdit"])
                self.assertTrue(capability["canComment"])
                self.assertEqual(len(projected["records"][node][0]["attachments"]), 1)
            self.api("put", f"tasks/{task['id']}/execution-operations/inspection:1", {
                "expectedVersion": 1, "status": "completed",
            }, status=403)

    def test_structured_business_notes_and_empty_results_do_not_enter_chat(self):
        task = self.received_task()
        business = [TaskNodeRecord.objects.create(
            ledger=self.ledger, task_id=task["id"], node_id="purchase", kind=kind,
            note=note, result_object=result, created_by_user_id="buyer",
        ) for kind, note, result in [
            ("note", "业务办理备注", {"result": "合同已生成"}),
            ("note", "", {"result": "合同已生成"}),
            ("chat", "", {"result": "业务结果不能充当聊天正文"}),
            ("chat", "   ", {}),
        ]]
        message = self.send(task, "purchase", note="用户主动说明：合同已生成")["item"]
        rows = self.flow(task)["records"]["purchase"]
        self.assertEqual([row["id"] for row in rows], [message["id"]])
        self.assertNotIn("resultObject", rows[0])
        self.assertEqual(TaskNodeRecord.objects.filter(pk__in=[row.pk for row in business]).count(), len(business))

    def test_attachment_only_chat_appears_after_upload_and_preserves_download_reference(self):
        task = self.received_task()
        message = self.send(task, "purchase", note="")["item"]
        self.assertEqual(self.flow(task)["records"]["purchase"], [])
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            self.upload(message)
            rows = self.flow(task)["records"]["purchase"]
            self.assertEqual([row["id"] for row in rows], [message["id"]])
            self.assertEqual(rows[0]["note"], "")
            self.assertEqual(rows[0]["attachments"][0]["filename"], "节点说明.txt")

    def test_plain_business_notes_keep_edit_permissions_and_stay_outside_chat(self):
        task = self.received_task()
        note = self.send(task, "invoice", kind="operation-note", note="发票办理备注")["item"]
        detail = self.api("get", f"tasks/{task['id']}/execution-detail", user="buyer")["item"]
        invoice = next(node for node in detail["nodes"] if node["id"] == "invoice")
        self.assertEqual(invoice["relatedRecords"][0]["id"], note["id"])
        self.assertEqual(detail["taskFlow"]["records"]["invoice"], [])
        self.send(task, "warehouse", kind="operation-note", status=403)

    def test_both_levels_can_comment_and_proxy_uses_target_permissions(self):
        task = self.received_task()
        for user in ["buyer2", "sales"]:
            self.send(task, "quality", user=user)
            self.assertTrue(next(row for row in self.flow(task, user)["nodes"] if row["id"] == "quality")["capabilities"]["canComment"])
        self.send(task, "purchase", user="outsider", status=404)
        self.send(task, "purchase", user="finance")
        self.api("post", f"tasks/{task['id']}/node-records", {
            "expectedVersion": self.task(task["id"])["version"], "nodeId": "quality", "note": "代理不能继承主管权限",
        }, user="outsider", actor="manager", status=404)
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())
        for node in ["expense", "invoice", "payment"]:
            self.send(task, node, user="finance")
        self.send(task, "archive", user="finance")

    def test_node_attachments_allow_purchasers_and_keep_archival_restrictions(self):
        task = self.received_task()
        record = self.send(task, "shipping")["item"]
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            self.upload(record, "buyer2")
            TaskArchive.objects.create(ledger=self.ledger, task_id=task["id"], status="completed",
                                       archived_at=timezone.now(), created_by_user_id="manager")
            self.upload(record, status=409)
            self.send(task, "archive", user="manager", status=409)
            self.assertEqual(Attachment.objects.count(), 1)
            archived = self.flow(task)
            self.assertTrue(all(not row["capabilities"]["canComment"] for row in archived["nodes"]))
            self.assertEqual(archived["records"]["shipping"][0]["id"], record["id"])

    def test_all_node_messages_are_read_in_two_queries_with_attachments(self):
        task = self.received_task()
        records = [TaskNodeRecord.objects.create(ledger=self.ledger, task_id=task["id"],
                   node_id=node, note=node, created_by_user_id="buyer") for node in NODE_IDS]
        attachment = Attachment.objects.create(ledger=self.ledger, storage_key="test-only", filename="说明.txt",
                                                size=1, sha256="0" * 64, created_by_user_id="buyer")
        AttachmentLink.objects.create(ledger=self.ledger, object_type="task-node-record", object_id=records[0].pk,
                                      attachment=attachment, created_by_user_id="buyer")
        model = ProcurementTask.objects.get(pk=task["id"])
        with CaptureQueriesContext(connection) as queries:
            grouped = records_by_node(model, {"buyer": "采购员"})
        self.assertEqual(len(queries), 2)
        self.assertEqual(len(grouped), len(NODE_IDS))
        self.assertEqual(grouped[NODE_IDS[0]][0]["attachments"][0]["filename"], "说明.txt")
        self.assertEqual(grouped[NODE_IDS[0]][0]["createdByName"], "采购员")
