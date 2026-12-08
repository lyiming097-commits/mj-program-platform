import json
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection
from django.test import TestCase

from . import views
from .domains.context import storage_scope
from .models import ProductArchiveHistory as History
from .test_product_list_views import send_request, permission_group, MANAGE, SLUG


@skipUnless(connection.vendor == "postgresql", "Physical product domains require PostgreSQL")
class ProductViewLifecycleTests(TestCase):
    def setUp(self):
        patcher = patch.object(views, "get_auth_organization_snapshot", return_value=([], [
            {"id": user, "name": user} for user in ("reader", "manager")
        ], 7))
        patcher.start()
        self.addCleanup(patcher.stop)
        permission_group("reader", {"name": "readonly"})
        permission_group("manager", {"name": "readonly", MANAGE: "edit"})

    def api(self, method="GET", data=None, status=200, *, include_hidden=True, **kwargs):
        response = send_request(method, data, include_hidden=include_hidden, **kwargs)
        self.assertEqual(response.status_code, status, response.content[:1500])
        return json.loads(response.content)

    def create(self, **values):
        return self.api("POST", {"autoName": True, "columnKeys": [], **values}, status=201)["item"]

    def test_auto_create_defaults_hidden_and_empty_and_uses_unique_names(self):
        first = self.api("POST", {"autoName": True}, status=201)["item"]
        second = self.create()
        self.assertEqual((first["name"], second["name"]), ("新视图", "新视图2"))
        self.assertTrue(first["hidden"])
        self.assertEqual((first["columnKeys"], first["detailFieldKeys"]), ([], []))
        self.assertEqual(len(self.api(user="reader")["items"]), 5)
        self.assertEqual(len(self.api(user="manager")["items"]), 7)
        legacy = self.api(user="manager", include_hidden=False)
        self.assertTrue(legacy["canManage"])
        self.assertTrue(all(not row["hidden"] for row in legacy["items"]))
        self.assertEqual(len(legacy["items"]), 5)
        self.assertEqual(len(self.api(slug="partner-equipment")["items"]), 5)
        self.api("PATCH", {**first, "hidden": False}, user="reader", status=403)
        self.api("DELETE", first, user="reader", status=403)
        shown = self.api("PATCH", {**first, "hidden": False}, user="manager")["item"]
        self.assertEqual(self.api(user="reader")["items"][-1]["id"], shown["id"])
        self.api("DELETE", first, status=409)

    def test_old_named_create_is_visible_until_explicitly_hidden(self):
        item = self.api("POST", {"name": "兼容旧页面", "columnKeys": ["name"]}, status=201)["item"]
        self.assertFalse(item["hidden"])
        self.assertIn(item["id"], [row["id"] for row in self.api(user="reader", include_hidden=False)["items"]])

    def test_delete_builtins_stays_deleted_and_does_not_touch_products(self):
        self.api("DELETE", {"id": "archives", "revision": 0})
        self.assertNotIn("archives", [row["id"] for row in self.api()["items"]])
        self.api("PATCH", {"id": "archives", "revision": 1, "name": "复活"}, status=404)
        self.create(autoName=False, name="产品资料")
        self.assertIn("archives", [row["id"] for row in self.api(slug="partner-equipment")["items"]])
        with storage_scope(SLUG):
            self.assertEqual(History.objects.filter(target_id="archives", action="删除产品视图").count(), 1)

    def test_last_visible_guard_counts_hidden_custom_views_correctly(self):
        hidden = self.create()
        for key in ("archives", "optionals", "developmentVersions", "developmentMaterials"):
            self.api("PATCH", {"id": key, "revision": 0, "hidden": True})
        self.api("DELETE", {"id": "list", "revision": 0}, status=409)
        self.api("PATCH", {"id": "list", "revision": 0, "hidden": True}, status=409)
        self.api("PATCH", {**hidden, "hidden": "false"}, status=400)
        self.api("PATCH", {**hidden, "hidden": False})
        self.api("DELETE", {"id": "list", "revision": 0})
        self.assertEqual([row["id"] for row in self.api(user="reader")["items"]], [hidden["id"]])

    def test_reorder_is_atomic_and_does_not_invalidate_field_revision(self):
        original = self.api()
        ids = [row["id"] for row in original["items"]]
        payload = {"action": "reorder", "viewIds": ids[::-1], "collectionRevision": original["collectionRevision"]}
        self.api("PATCH", payload, user="reader", status=403)
        self.api("PATCH", {**payload, "viewIds": ids[:-1]}, status=400)
        self.api("PATCH", {**payload, "viewIds": [ids[0]] * 5}, status=400)
        self.assertEqual([row["id"] for row in self.api()["items"]], ids)
        result = self.api("PATCH", payload)
        self.assertEqual([row["id"] for row in result["items"]], ids[::-1])
        self.assertTrue(all(row["revision"] == 0 for row in result["items"]))
        self.api("PATCH", payload, status=409)
        saved = self.api("PATCH", {"id": "list", "revision": 0, "name": "改名", "columnKeys": ["name"]})["item"]
        self.assertEqual(saved["revision"], 1)
        self.assertEqual([row["id"] for row in self.api()["items"]], ids[::-1])
        self.assertEqual([row["id"] for row in self.api(slug="partner-equipment")["items"]], ids)
        self.create()
        self.api("PATCH", {**payload, "collectionRevision": result["collectionRevision"]}, status=409)
