"""Exercise every registered API boundary through the real HTTP middleware.

Business success/permission scenarios live in the individual module tests.
This matrix prevents a new route from silently missing authentication,
same-origin protection, safe JSON handling, or stable error responses.
"""
import inspect
import json
import re
import sys
from types import SimpleNamespace
from unittest.mock import patch

from django.db import transaction
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings

from . import tests as helpers
from .models import TaskTreeNode
from .request_json import read_object
from .urls import urlpatterns


def routes(identifiers=None):
    identifiers = identifiers or {}
    for pattern in urlpatterns:
        route = str(pattern.pattern)
        path = re.sub(r"<int:([^>]+)>", lambda match: str(identifiers.get(match.group(1), 1)), route)
        path = re.sub(r"<uuid:[^>]+>", "11111111-1111-4111-8111-111111111111", path)
        path = re.sub(r"<slug:[^>]+>", "audit-provider", path)
        path = path.replace("<str:target_type>", "task").replace("<str:target_id>", "1")
        source = inspect.getsource(pattern.callback)
        match = re.search(r"@(?:require_http_methods|endpoint)\(\[([^]]+)\]\)", source)
        if match:
            methods = re.findall(r'[\'"]([A-Z]+)[\'"]', match.group(1))
        elif "@require_GET" in source:
            methods = ["GET"]
        elif "@require_POST" in source:
            methods = ["POST"]
        elif "@require_safe" in source:
            methods = ["GET", "HEAD"]
        else:
            # Retired category aliases intentionally answer 410 for all verbs.
            methods = ["GET", "POST", "PATCH", "DELETE"]
        yield pattern.name, "/api/task-management/" + path, methods


class JsonNumberBoundaryTests(SimpleTestCase):
    def test_relaxed_version_checks_reject_unconvertible_numeric_strings(self):
        from .task_views import _lock_org_revision, _lock_revision
        from .task_permissions import TaskDomainError
        for value in ("9" * 5000, "²", "١"):
            with self.subTest(value=value[:12]):
                with self.assertRaises(TaskDomainError) as caught:
                    _lock_revision({"revision": value}, SimpleNamespace(revision=17), task_content_only=True)
                self.assertEqual(caught.exception.code, "REVISION_CONFLICT")
                with self.assertRaises(TaskDomainError) as caught:
                    _lock_org_revision({"orgRevision": value}, 17, node_transfer=True)
                self.assertEqual(caught.exception.code, "ORG_REVISION_CONFLICT")

    def test_nonfinite_numbers_are_rejected_even_in_ignored_nested_fields(self):
        factory = RequestFactory()
        for value in ("NaN", "Infinity", "-Infinity", "1e999", "-1e999"):
            with self.subTest(value=value):
                request = factory.post("/api/task-management/tasks", data='{"unknown":[{"value":' + value + '}]}',
                    content_type="application/json")
                with self.assertRaises(ValueError):
                    read_object(request)

    def test_finite_json_numbers_and_text_remain_valid(self):
        payload = {"count": 42, "ratio": -0.25, "large": 1e200, "text": "中文🚀\n下一行"}
        request = RequestFactory().post("/", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(read_object(request), payload)


@override_settings(ALLOWED_HOSTS=["testserver"], CSRF_TRUSTED_ORIGINS=[], TASK_EXTERNAL_PROVIDERS={})
class ApiRouteBoundaryTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.task = self.fixture.make_task("接口检查任务", origin_scope="person", origin_user_id="admin-1",
            assignee_user_id="admin-1")
        self.node = TaskTreeNode.objects.create(task=self.task, tree_scope="person", tree_user_id="admin-1")
        self.identity = {"ok": True, "userId": "admin-1", "name": "接口检查员", "canUseSystemAdmin": True}
        self.auth = self.enterContext(patch("platform_auth.middleware.introspect_auth_token",
            side_effect=lambda *args, **kwargs: self.identity))
        # Mock only the external organization dependency, never domain permissions.
        for name, module in tuple(sys.modules.items()):
            if name.startswith("task_management_api.") and module is not None:
                if hasattr(module, "get_auth_organization_snapshot"):
                    self.enterContext(patch.object(module, "get_auth_organization_snapshot",
                        side_effect=lambda *args, **kwargs: self.fixture.auth_organization_snapshot()))
                if hasattr(module, "get_auth_organization_revision"):
                    self.enterContext(patch.object(module, "get_auth_organization_revision", return_value=17))
        self.enterContext(patch("task_management_api.views.search_auth_employees",
            return_value=(self.fixture.employees, 17)))
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["mj_auth_token"] = "isolated-api-matrix-token"

    def api_routes(self):
        return routes({"task_id": self.task.pk, "node_id": self.node.pk,
            "department_id": self.fixture.department.pk})

    def send(self, method, path, body="{}", *, cross_site=False, client=None):
        return (client or self.client).generic(method, path, data=body, content_type="application/json",
            secure=True, HTTP_ORIGIN="https://untrusted.example" if cross_site else "https://testserver",
            HTTP_SEC_FETCH_SITE="cross-site" if cross_site else "same-origin")

    def test_every_private_route_requires_trusted_identity(self):
        anonymous = Client(enforce_csrf_checks=True)
        count = 0
        for name, path, methods in self.api_routes():
            if "/health" in path:
                continue
            for method in methods:
                with self.subTest(route=name, method=method):
                    response = self.send(method, path, client=anonymous)
                    self.assertEqual(response.status_code, 401, response.content[:300])
                    if method != "HEAD":
                        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")
                    count += 1
        self.auth.assert_not_called()
        print(f"API matrix authentication: {count} route/method combinations")

    def test_every_write_route_rejects_cross_origin_before_auth_or_mutation(self):
        count = 0
        for name, path, methods in self.api_routes():
            for method in set(methods) & {"POST", "PATCH", "PUT", "DELETE"}:
                with self.subTest(route=name, method=method):
                    response = self.send(method, path, cross_site=True)
                    self.assertEqual(response.status_code, 403, response.content[:300])
                    self.assertEqual(response.json()["code"], "CROSS_ORIGIN_WRITE_BLOCKED")
                    count += 1
        self.auth.assert_not_called()
        print(f"API matrix same-origin: {count} write combinations")

    def test_invalid_json_is_rejected_in_legacy_and_document_modes(self):
        malformed = ("[]", "null", '"text"', "{", '{"bad":"\\u0000"}',
            '{"bad":"\\ud800"}', '{"deep":' + '[' * 140 + '0' + ']' * 140 + '}',
            '{"number":NaN}', '{"number":1e999}')
        count = 0
        for mode in (0, 1):
            self.fixture.workspace.document_storage_version = mode
            self.fixture.workspace.save(update_fields=["document_storage_version"])
            for name, path, methods in self.api_routes():
                for method in set(methods) & {"POST", "PATCH", "PUT", "DELETE"}:
                    for body in malformed:
                        with self.subTest(mode=mode, route=name, method=method, body=body[:25]), transaction.atomic():
                            response = self.send(method, path, body)
                            self.assertTrue(400 <= response.status_code < 500,
                                f"{response.status_code}: {response.content[:250]!r}")
                            transaction.set_rollback(True)
                            count += 1
        print(f"API matrix invalid JSON: {count} requests, both storage modes")

    def test_get_and_unsupported_methods_return_controlled_responses(self):
        count = 0
        for mode in (0, 1):
            self.fixture.workspace.document_storage_version = mode
            self.fixture.workspace.save(update_fields=["document_storage_version"])
            for name, path, methods in self.api_routes():
                with self.subTest(mode=mode, route=name, method="TRACE"):
                    response = self.send("TRACE", path)
                    self.assertIn(response.status_code, (405, 409, 410), response.content[:300])
                    count += 1
                if "GET" in methods:
                    with self.subTest(mode=mode, route=name, method="GET"), transaction.atomic():
                        response = self.send("GET", path)
                        self.assertLess(response.status_code, 500, response.content[:300])
                        transaction.set_rollback(True)
                        count += 1
        print(f"API matrix read/method: {count} requests across {len(urlpatterns)} registered routes")

    def test_nested_wrong_types_never_escape_as_server_errors(self):
        variants = (
            {"action": []}, {"action": {}}, {"mode": []}, {"type": {}}, {"items": [None]},
            {"sources": [None]}, {"sources": [{"id": [], "kind": {}}]}, {"target": []},
            {"parentId": {}}, {"sortOrder": []}, {"taskIds": [None]}, {"participants": {}},
            {"action": "copy", "sources": [{"id": 1, "kind": {}}]},
            {"action": "copy", "sources": [{"id": 1, "kind": "task"}], "target": {"kind": []}},
        )
        count = 0
        for mode in (0, 1):
            self.fixture.workspace.document_storage_version = mode
            self.fixture.workspace.save(update_fields=["document_storage_version"])
            for name, path, methods in self.api_routes():
                for method in set(methods) & {"POST", "PATCH", "PUT", "DELETE"}:
                    for fields in variants:
                        with self.subTest(mode=mode, route=name, method=method, fields=fields), transaction.atomic():
                            body = json.dumps({"revision": self.fixture.workspace.revision, "orgRevision": 17,
                                "version": self.task.version, "content": "隔离字段校验", "name": "隔离字段校验",
                                "operationId": "22222222-2222-4222-8222-222222222222", **fields})
                            response = self.send(method, path, body)
                            self.assertLess(response.status_code, 500, response.content[:300])
                            transaction.set_rollback(True)
                            count += 1
        print(f"API matrix nested field types: {count} requests, every write rolled back")

    def test_bad_query_parameters_never_escape_as_server_errors(self):
        queries = ("?view=invalid&departmentId=bad&userId=missing", "?limit=bad&offset=bad&page=bad",
            "?date=2026-99-99&effectiveDate=2026-99-99&after=bad",
            "?departmentIds=" + "9" * 5000, "?before=" + "9" * 5000,
            "?dateYear=" + "9" * 5000, "?dateYear=%C2%B2", "?dateYear=10000",
            "?dateYear=2026&dateMonth=13", "?dateYear=2026&dateMonth=1&dateDay=32")
        count = 0
        for mode in (0, 1):
            self.fixture.workspace.document_storage_version = mode
            self.fixture.workspace.save(update_fields=["document_storage_version"])
            for name, path, methods in self.api_routes():
                if "GET" not in methods:
                    continue
                for query in queries:
                    with self.subTest(mode=mode, route=name, query=query[:80]), transaction.atomic():
                        response = self.send("GET", path + query)
                        self.assertLess(response.status_code, 500, response.content[:300])
                        transaction.set_rollback(True)
                        count += 1
        print(f"API matrix query fields: {count} requests")

    def test_queue_transport_validates_inner_action_before_dispatch(self):
        for mode in (0, 1):
            self.fixture.workspace.document_storage_version = mode
            self.fixture.workspace.save(update_fields=["document_storage_version"])
            for action in ([], {}, None, 3):
                with self.subTest(mode=mode, action=action), transaction.atomic():
                    response = self.send("POST", "/api/task-management/tree-operations", json.dumps({
                        "operationId": "22222222-2222-4222-8222-222222222222",
                        "route": "task-pool", "payload": {"action": action},
                    }))
                    self.assertIn(response.status_code, (400, 409), response.content[:300])
                    transaction.set_rollback(True)
