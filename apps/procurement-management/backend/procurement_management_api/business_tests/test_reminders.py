import json
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import resolve
from django.utils import timezone
from .base import ProcurementTests, PREFIX, organization
from ..access.models import BusinessRoleRule
from ..attachments.models import Attachment, AttachmentLink
from ..audit.models import BusinessAction
from ..reminders.models import ReminderTask, ReminderCommand
from ..reminders import services
from ..tasks.models import ProcurementTask


class ReminderTests(ProcurementTests):
    def setUp(self):
        super().setUp()
        self.source = self.received_task()
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        settings = override_settings(MEDIA_ROOT=self.media.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def payload(self, **changes):
        result = {"ledgerId": str(self.ledger.pk), "operationId": str(uuid.uuid4()),
                  "taskId": self.source["id"], "nodeKey": "purchase",
                  "recipientUserId": "handler", "content": "请跟进备料"}
        result.update(changes)
        return result

    def create(self, **changes):
        return self.api("post", "reminders", self.payload(**changes), user="buyer", status=201)["item"]

    def complete(self, row, **changes):
        data = {"ledgerId": str(self.ledger.pk), "operationId": str(uuid.uuid4()),
                "expectedVersion": row["version"], "note": "已核对"}
        data.update(changes)
        return self.api("post", f"reminders/{row['id']}/complete", data, user="handler")["item"]

    def raw(self, method, path, data=None, user="buyer", multipart=False):
        url = PREFIX + path
        request = getattr(self.factory, method)(url, data=data or {}, format="multipart" if multipart else "json")
        request.auth_user_id = user
        request.auth_user_name = user
        request.auth_actor_user_id = user
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        match = resolve(request.path)
        return match.func(request, **match.kwargs)

    def test_task_lifecycle_preserves_business_progress_and_audits(self):
        before = self.task(self.source["id"])
        row = self.create()
        self.assertIsNone(row["dueDate"])
        self.assertEqual(row["senderUserId"], "buyer")
        self.assertEqual(row["nodeLabel"], "备料")
        self.assertTrue(row["capabilities"]["complete"])
        detail = self.api("get", f"reminders/{row['id']}", user="handler")["item"]
        self.assertTrue(detail["capabilities"]["complete"])
        done = self.complete(row)
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["completedByUserId"], "handler")
        self.assertEqual(self.task(self.source["id"]), before)
        self.assertEqual(BusinessAction.objects.filter(object_id=row["id"]).count(), 2)
        self.assertEqual(BusinessAction.objects.filter(object_id=self.source["id"], action__in=["create_reminder", "complete_reminder"]).count(), 2)

    def test_contract_uses_header_uuid_and_own_node_names(self):
        order = self.purchase()
        payload = self.payload()
        payload.pop("taskId")
        payload.update(purchaseOrderId=order["id"], nodeKey="warehouse", recipientUserId="buyer2")
        row = self.api("post", "reminders", payload, user="buyer", status=201)["item"]
        self.assertEqual(row["targetId"], order["id"])
        self.assertEqual(row["nodeLabel"], "采购入库")
        payload.update(operationId=str(uuid.uuid4()), purchaseOrderId=order["lines"][0]["id"])
        self.api("post", "reminders", payload, user="buyer", status=404)

    def test_target_validation_and_same_ledger(self):
        self.api("post", "reminders", self.payload(purchaseOrderId=self.purchase()["id"]), status=400)
        self.api("post", "reminders", self.payload(taskId=None), status=400)
        self.api("post", "reminders", self.payload(ledgerId=str(self.other.pk)), status=400)
        self.assertFalse(ReminderTask.objects.exists())

    def test_content_and_deadline(self):
        self.api("post", "reminders", self.payload(content=" "), status=400)
        tomorrow = (timezone.localdate() + timedelta(days=8)).isoformat()
        self.api("post", "reminders", self.payload(dueDate=tomorrow), status=400)
        row = self.create(dueDate=self.due)
        self.assertEqual(row["dueDate"], self.due)
        self.api("post", "reminders", self.payload(nodeKey="made-up"), status=400)

    def test_candidates_require_active_role_and_existing_visibility(self):
        result = self.api("get", "reminders/options", {"taskId": self.source["id"]}, user="buyer")["item"]
        ids = {row["userId"] for row in result["recipients"]}
        self.assertIn("handler", ids)
        self.assertIn("buyer2", ids)
        self.assertNotIn("admin", ids)
        self.assertIn("finance", ids)
        self.assertNotIn("outsider", ids)
        self.api("post", "reminders", self.payload(recipientUserId="outsider"), status=400)
        BusinessRoleRule.objects.filter(target_id="handler").delete()
        self.api("post", "reminders", self.payload(), status=400)
        deps, employees, revision = organization()
        employees[0]["status"] = "inactive"
        with patch("procurement_management_api.access.queries.get_auth_organization_snapshot", return_value=(deps, employees, revision + 1)):
            self.api("post", "reminders", self.payload(recipientUserId="manager"), user="buyer", status=400)

    def test_both_app_levels_have_business_rights_and_unassigned_users_are_denied(self):
        row = self.create()
        self.api("get", f"reminders/{row['id']}", user="finance")
        for user in ["outsider", "admin"]:
            status = 403
            self.api("get", f"reminders/{row['id']}", user=user, status=status)
        self.api("post", f"reminders/{row['id']}/complete", {
            "ledgerId": str(self.ledger.pk), "operationId": str(uuid.uuid4()), "expectedVersion": row["version"]
        }, user="buyer")

    def test_manager_can_complete_and_proxy_is_audited(self):
        row = self.create()
        done = self.api("post", f"reminders/{row['id']}/complete", {
            "ledgerId": str(self.ledger.pk), "operationId": str(uuid.uuid4()), "expectedVersion": row["version"]
        }, user="manager2", actor="platform-admin")["item"]
        self.assertEqual(done["completedByUserId"], "manager2")
        action = BusinessAction.objects.get(object_id=row["id"], action="complete_reminder")
        self.assertEqual((action.effective_user_id, action.actor_user_id, action.is_proxy), ("manager2", "platform-admin", True))

    def test_versions_and_idempotency(self):
        payload = self.payload()
        first = self.api("post", "reminders", payload, user="buyer", status=201)["item"]
        again = self.api("post", "reminders", payload, user="buyer", status=201)["item"]
        self.assertEqual(first, again)
        self.assertEqual(ReminderTask.objects.count(), 1)
        self.api("post", "reminders", {**payload, "content": "changed"}, user="buyer", status=409)
        command = {"ledgerId": str(self.ledger.pk), "operationId": str(uuid.uuid4()), "expectedVersion": 999}
        self.api("post", f"reminders/{first['id']}/complete", command, user="handler", status=409)
        command["expectedVersion"] = first["version"]
        done = self.api("post", f"reminders/{first['id']}/complete", command, user="handler")["item"]
        self.assertEqual(self.api("post", f"reminders/{first['id']}/complete", command, user="handler")["item"], done)
        command["operationId"] = str(uuid.uuid4())
        self.api("post", f"reminders/{first['id']}/complete", command, user="handler", status=409)
        self.assertEqual(ReminderCommand.objects.count(), 2)

    def test_scopes_summary_and_filtered_export(self):
        a = self.create()
        b = self.create(recipientUserId="buyer")
        c = self.create(recipientUserId="buyer2")
        self.complete(a)
        for scope, expected in [("received", 1), ("sent", 3), ("mine", 3), ("all", 3)]:
            result = self.api("get", "reminders", {"scope": scope, "status": "all", "pageSize": 1}, user="buyer")
            self.assertEqual(result["total"], expected)
            self.assertEqual(len(result["items"]), 1)
            self.assertEqual(result["scopeCounts"], {"received": 1, "sent": 3, "mine": 3, "all": 3})
        result = self.api("get", "reminders/summary", {"status": "done", "q": "never"}, user="buyer")["item"]
        self.assertEqual(result, {"open": 2, "sent": 2, "received": 1, "done": 1, "dueSoon": 0, "grace": 0, "overdue": 0})
        response = self.raw("get", "reminders/export", {"scope": "all", "status": "all", "person": "buyer2", "pageSize": 1})
        self.assertEqual(response.status_code, 200)
        csv = response.content.decode("utf-8-sig")
        self.assertIn(c["number"], csv)
        self.assertNotIn(a["number"], csv)
        self.assertNotIn(b["number"], csv)
        self.assertEqual(self.api("get", "reminders", {"ledgerId": str(self.other.pk)})["total"], 0)

    def test_scope_counts_follow_filters_and_visibility_without_double_counting_self(self):
        self.create(content="范围徽标-发出")
        self.create(recipientUserId="buyer", content="范围徽标-本人")
        self.api("post", "reminders", self.payload(recipientUserId="buyer", content="范围徽标-收到"), user="buyer2", status=201)
        self.api("post", "reminders", self.payload(recipientUserId="buyer2", content="范围徽标-其他"), user="handler", status=201)
        self.complete(self.create(nodeKey="assembly", content="范围徽标-已完成"))

        cases = [
            ({}, {"received": 2, "sent": 2, "mine": 3, "all": 4}),
            ({"status": "all"}, {"received": 2, "sent": 3, "mine": 4, "all": 5}),
            ({"status": "done"}, {"received": 0, "sent": 1, "mine": 1, "all": 1}),
            ({"q": "本人"}, {"received": 1, "sent": 1, "mine": 1, "all": 1}),
            ({"q": "其他"}, {"received": 0, "sent": 0, "mine": 0, "all": 1}),
            ({"person": "handler"}, {"received": 0, "sent": 1, "mine": 1, "all": 2}),
            ({"status": "all", "node": "task:assembly"}, {"received": 0, "sent": 1, "mine": 1, "all": 1}),
            ({"taskId": self.source["id"]}, {"received": 2, "sent": 2, "mine": 3, "all": 4}),
            ({"purchaseOrderId": self.purchase()["id"]}, {"received": 0, "sent": 0, "mine": 0, "all": 0}),
            ({"ledgerId": str(self.other.pk)}, {"received": 0, "sent": 0, "mine": 0, "all": 0}),
        ]
        for filters, counts in cases:
            for scope, total in counts.items():
                with self.subTest(filters=filters, scope=scope):
                    result = self.api("get", "reminders", {**filters, "scope": scope, "pageSize": 1}, user="buyer")
                    self.assertEqual(result["scopeCounts"], counts)
                    self.assertEqual(result["total"], total)

        manager = self.api("get", "reminders", {"scope": "all"}, user="manager")
        self.assertEqual(manager["scopeCounts"], {"received": 0, "sent": 0, "mine": 0, "all": 4})
        finance = self.api("get", "reminders", {"scope": "all", "status": "all"}, user="finance")
        self.assertEqual(finance["scopeCounts"], {"received": 0, "sent": 0, "mine": 0, "all": 5})

    def test_attachment_only_upload_download_replay_and_permission(self):
        payload = self.payload(content="")
        def upload():
            return self.raw("post", "reminders", {"payload": json.dumps(payload), "files": [SimpleUploadedFile("催办.txt", b"evidence")]}, multipart=True)
        response = upload()
        self.assertEqual(response.status_code, 201, response.data)
        row = response.data["item"]
        self.assertEqual(row["content"], "见附件")
        self.assertEqual(upload().data["item"]["id"], row["id"])
        self.assertEqual(Attachment.objects.count(), 1)
        file_id = row["attachments"][0]["id"]
        response = self.raw("get", f"attachments/{file_id}", user="handler")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"evidence")
        # RequestFactory has no request lifecycle: closing a streamed response must
        # not close TestCase's surrounding PostgreSQL transaction connection.
        with patch("django.http.response.signals.request_finished.send"):
            response.close()
        self.assertEqual(self.raw("get", f"attachments/{file_id}", user="finance").status_code, 200)
        # A user outside the source scope must not learn whether this file exists.
        self.assertEqual(self.raw("get", f"attachments/{file_id}", user="outsider").status_code, 404)

    def test_batch_failure_rolls_back_rows_audit_and_files(self):
        from ..reminders.serializers import CreateInput
        serializer = CreateInput(data=self.payload())
        serializer.is_valid(raise_exception=True)
        original = services.store_file
        calls = []
        def fail_second(*args):
            calls.append(1)
            if len(calls) == 2:
                raise OSError("disk error")
            return original(*args)
        with patch.object(services, "store_file", side_effect=fail_second), self.assertRaises(OSError):
            services.create(self.ctx("buyer"), serializer.validated_data, [SimpleUploadedFile("one.txt", b"a"), SimpleUploadedFile("two.txt", b"b")])
        self.assertFalse(ReminderTask.objects.exists())
        self.assertFalse(ReminderCommand.objects.exists())
        self.assertFalse(Attachment.objects.exists())
        self.assertFalse(AttachmentLink.objects.exists())
        self.assertFalse(list(Path(self.media.name).rglob("content")))
        self.assertFalse(BusinessAction.objects.filter(action="create_reminder").exists())

    def test_continue_is_new_record_and_completed_source_cannot_create(self):
        row = self.create()
        self.complete(row)
        newer = self.create()
        self.assertNotEqual(row["id"], newer["id"])
        for status in ["completed", "archived", "cancelled"]:
            ProcurementTask.objects.filter(pk=self.source["id"]).update(status=status)
            self.api("post", "reminders", self.payload(), user="buyer", status=400)
        self.assertFalse(self.api("get", f"reminders/{row['id']}")["item"]["capabilities"]["continue"])

    def test_node_catalog_filters_and_read_endpoints_share_authorization(self):
        task_reminder = self.create(nodeKey="warehouse")
        order = self.purchase()
        payload = self.payload()
        payload.pop("taskId")
        payload.update(purchaseOrderId=order["id"], nodeKey="warehouse", recipientUserId="buyer2")
        contract_reminder = self.api("post", "reminders", payload, status=201)["item"]
        for node, expected in [("task:warehouse", task_reminder), ("purchase:warehouse", contract_reminder)]:
            rows = self.api("get", "reminders", {"scope":"all", "node":node})["items"]
            self.assertEqual([row["id"] for row in rows], [expected["id"]])
        self.assertEqual(self.api("get", "reminders", {"scope":"all"}, user="finance")["total"], 2)
        self.assertEqual(self.api("get", "reminders/summary", user="finance")["item"]["open"], 0)
        csv = self.raw("get", "reminders/export", {"scope":"all"}, user="finance").content.decode("utf-8-sig")
        self.assertIn(task_reminder["number"], csv)
        self.assertIn(contract_reminder["number"], csv)
        self.api("get", "reminders/options", {"taskId":self.source["id"]}, user="finance")

    def test_idempotency_is_bound_to_effective_user_and_actual_operator(self):
        payload = self.payload()
        first = self.api("post", "reminders", payload, user="buyer", actor="admin", status=201)["item"]
        self.api("post", "reminders", payload, user="buyer", actor="another-admin", status=409)
        self.api("post", "reminders", payload, user="manager", actor="admin", status=409)
        action = BusinessAction.objects.get(object_id=first["id"], action="create_reminder")
        self.assertEqual((action.effective_user_id, action.actor_user_id, action.is_proxy), ("buyer", "admin", True))

    def test_database_rejects_two_sources(self):
        order = self.purchase()
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReminderTask.objects.create(ledger=self.ledger, task_id=self.source["id"], purchase_order_id=order["id"],
                                        number="invalid", node_key="purchase", sender_user_id="buyer", recipient_user_id="handler", created_by_user_id="buyer")
