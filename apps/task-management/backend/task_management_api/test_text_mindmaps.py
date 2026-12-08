import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import Client, RequestFactory, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext

from .models import TaskItem, TaskTreeNode, TextMindMapDocument, TextMindMapWriteReceipt
from .text_mindmaps import document_item, documents


def payload(revision=0, **extra):
    return {"operationId": str(uuid.uuid4()), "revision": revision, "title": "会议记录", "sortOrder": 1024,
        "document": {"schemaVersion": 1, "rootId": "root", "nodes": [
            {"id": "root", "parentId": "", "text": "讨论"},
            {"id": "first", "parentId": "root", "text": "原样保留 <script> 文本"},
        ]}, **extra}


def request(method, body=None, owner="me", actor="", path="/api/task-management/text-mindmaps"):
    req = getattr(RequestFactory(), method)(path, data=json.dumps(body), content_type="application/json") if body else getattr(RequestFactory(), method)(path)
    req.auth_user_id, req.auth_actor_user_id = owner, actor or owner
    return req


class TextMindMapTests(TestCase):
    def setUp(self):
        self.id = uuid.uuid4()

    def write(self, data, **identity):
        response = document_item(request("put", data, **identity), self.id)
        return response.status_code, json.loads(response.content)

    def test_one_document_round_trip_does_not_create_tasks(self):
        data = payload()
        self.assertEqual(self.write(data)[0], 200)
        row = TextMindMapDocument.objects.get()
        self.assertEqual(row.document, data["document"])
        self.assertFalse(TaskItem.objects.exists())
        self.assertFalse(TaskTreeNode.objects.exists())
        with CaptureQueriesContext(connection) as queries:
            result = document_item(request("get"), self.id)
        self.assertEqual(len(queries), 1)
        self.assertEqual(json.loads(result.content)["item"]["document"], data["document"])
        self.assertIn("no-store", result["Cache-Control"])

    def test_metadata_list_does_not_select_document_body(self):
        self.write(payload())
        with CaptureQueriesContext(connection) as queries:
            result = documents(request("get"))
        self.assertEqual(len(queries), 1)
        self.assertNotIn('"document"', queries[0]["sql"])
        self.assertNotIn("document", json.loads(result.content)["items"][0])
        self.assertTrue(json.loads(result.content)["capabilities"]["branchSides"])

    def test_branch_sides_round_trip_replay_and_reject_old_client_downgrades(self):
        data = payload(documentSchemaVersion=2)
        data["document"]["schemaVersion"] = 2
        data["document"]["nodes"][1]["side"] = "left"
        self.assertEqual(self.write(data)[0], 200)
        self.assertEqual(self.write(data)[0], 200)
        result = json.loads(document_item(request("get"), self.id).content)
        self.assertEqual(result["item"]["document"], data["document"])
        self.assertTrue(result["capabilities"]["branchSides"])
        self.assertEqual(self.write(payload(1))[0], 409, "schema 1 cannot erase a saved layout")
        old_client = {**data, "revision": 1, "operationId": str(uuid.uuid4())}
        old_client.pop("documentSchemaVersion")
        self.assertEqual(self.write(old_client)[0], 409, "old pages cannot edit a schema 2 document")
        self.assertEqual(TextMindMapDocument.objects.get().revision, 1)
        self.assertEqual(TextMindMapWriteReceipt.objects.count(), 1)
        changed = {**data, "revision": 1, "operationId": str(uuid.uuid4())}
        changed["document"]["nodes"][1]["side"] = "right"
        self.assertEqual(self.write(changed)[0], 200)
        self.assertEqual(TextMindMapDocument.objects.get().document["nodes"][1]["side"], "right")
        self.assertEqual(self.write(payload(2, action="delete"))[0], 200)
        self.assertEqual(self.write(payload(3, action="restore"))[0], 200)
        self.assertEqual(TextMindMapDocument.objects.get().document["nodes"][1]["side"], "right")

    def test_invalid_side_values_and_unversioned_side_data_are_rejected(self):
        for schema, side in [(1, "left"), (2, "up"), (2, None), (2, True), (2, {}), (2, [])]:
            with self.subTest(schema=schema, side=side):
                data = payload(documentSchemaVersion=2)
                data["document"]["schemaVersion"] = schema
                data["document"]["nodes"][1]["side"] = side
                self.assertEqual(self.write(data)[0], 400)
        self.assertFalse(TextMindMapDocument.objects.exists())

    def test_private_owner_even_for_system_admin_and_proxy_operator(self):
        self.write(payload(), owner="target", actor="operator")
        for owner in ["other", "operator", ""]:
            req = request("get", owner=owner)
            req.auth_can_use_system_admin = True
            result = document_item(req, self.id)
            self.assertEqual(result.status_code, 404 if owner else 401)
            self.assertEqual(self.write(payload(), owner=owner)[0], 404 if owner else 401)
        self.assertEqual(TextMindMapDocument.objects.get().owner_user_id, "target")
        self.assertEqual(TextMindMapWriteReceipt.objects.get().actor_user_id, "operator")

    def test_lost_response_replay_and_stale_versions(self):
        first = payload()
        self.assertEqual(self.write(first)[0], 200)
        second = payload(1, title="下一次修改")
        self.assertEqual(self.write(second)[0], 200)
        status, data = self.write(first)
        self.assertEqual(status, 200)
        self.assertEqual(data["revision"], 1)
        self.assertTrue(data["replayed"])
        self.assertEqual(TextMindMapDocument.objects.get().title, "下一次修改")
        self.assertEqual(self.write(payload(1))[0], 409)
        self.assertEqual(self.write({**first, "title": "不能替换同一编号内容"})[0], 409)
        self.assertEqual(TextMindMapWriteReceipt.objects.count(), 2)

    def test_deleted_documents_cannot_be_saved_until_explicitly_restored(self):
        self.write(payload())
        self.assertEqual(self.write(payload(1, action="delete"))[0], 200)
        self.assertEqual(json.loads(documents(request("get")).content)["items"], [])
        self.assertEqual(document_item(request("get"), self.id).status_code, 404)
        self.assertEqual(self.write(payload(2))[0], 409)
        self.assertEqual(len(json.loads(documents(request("get", path="/api/task-management/text-mindmaps?deleted=1")).content)["items"]), 1)
        self.assertEqual(self.write(payload(2, action="restore"))[0], 200)
        self.assertEqual(document_item(request("get"), self.id).status_code, 200)

    def test_reject_cycles_missing_parents_duplicate_ids_and_foreign_fields(self):
        for nodes in [
            [{"id": "root", "parentId": "", "text": ""}, {"id": "root", "parentId": "root", "text": ""}],
            [{"id": "root", "parentId": "", "text": ""}, {"id": "x", "parentId": "missing", "text": ""}],
            [{"id": "root", "parentId": "", "text": ""}, {"id": "x", "parentId": "y", "text": ""}, {"id": "y", "parentId": "x", "text": ""}],
        ]:
            self.assertEqual(self.write(payload(document={"schemaVersion": 1, "rootId": "root", "nodes": nodes}))[0], 400)
        self.assertFalse(TextMindMapDocument.objects.exists())
        data = payload(ownerUserId="victim", assigneeUserId="victim")
        data["document"]["nodes"][0]["taskId"] = "999"
        self.assertEqual(self.write(data)[0], 200)
        row = TextMindMapDocument.objects.get()
        self.assertEqual(row.owner_user_id, "me")
        self.assertNotIn("taskId", row.document["nodes"][0])

    def test_long_text_and_duplicate_titles_are_supported(self):
        data = payload()
        data["document"]["nodes"][0]["text"] = "记录" * 20000
        data["document"]["nodes"][1]["text"] = data["document"]["nodes"][0]["text"]
        self.assertEqual(self.write(data)[0], 200)
        self.assertEqual(TextMindMapDocument.objects.get().document, data["document"])

    def test_transaction_rolls_back_document_if_receipt_write_fails(self):
        with patch.object(TextMindMapWriteReceipt.objects, "create", side_effect=RuntimeError("failure")):
            with self.assertRaises(RuntimeError):
                self.write(payload())
        self.assertFalse(TextMindMapDocument.objects.exists())

    def test_http_auth_and_same_origin_are_still_required(self):
        client = Client()
        self.assertEqual(client.get("/api/task-management/text-mindmaps").status_code, 401)
        response = client.put(f"/api/task-management/text-mindmaps/{self.id}", data=json.dumps(payload()),
            content_type="application/json", HTTP_SEC_FETCH_SITE="cross-site", HTTP_ORIGIN="https://untrusted.example")
        self.assertEqual(response.status_code, 403)


@skipUnless(connection.vendor == "postgresql", "requires PostgreSQL row and unique locks")
class TextMindMapConcurrencyTests(TransactionTestCase):
    def test_two_concurrent_first_saves_and_retries_commit_only_once(self):
        identifier, data, barrier = uuid.uuid4(), payload(), Barrier(2)
        def send():
            connections.close_all()
            try:
                barrier.wait()
                response = document_item(request("put", data), identifier)
                return response.status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(lambda _: send(), range(2)))
        self.assertEqual(result, [200, 200])
        self.assertEqual(TextMindMapDocument.objects.get().revision, 1)
        self.assertEqual(TextMindMapWriteReceipt.objects.count(), 1)

    def test_concurrent_distinct_edits_do_not_overwrite(self):
        identifier = uuid.uuid4()
        document_item(request("put", payload()), identifier)
        barrier = Barrier(2)
        def send(index):
            connections.close_all()
            try:
                barrier.wait()
                return document_item(request("put", payload(1, title=f"编辑{index}")), identifier).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(send, range(2)))
        self.assertEqual(sorted(result), [200, 409])
        self.assertEqual(TextMindMapDocument.objects.get().revision, 2)
