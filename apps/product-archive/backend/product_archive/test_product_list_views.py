import json
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import SimpleTestCase, TestCase
from django.urls import resolve

from . import product_list_views, views
from .domains import DOMAIN_MODULES
from .domains.context import storage_scope
from .domains.middleware import DomainCompatibilityMiddleware
from .models import (
    ProductArchiveFieldDefinition as Field,
    ProductArchiveFieldPermissionGroup as Group,
    ProductArchiveHistory as History,
    ProductArchiveProduct as Product,
    ProductArchiveProductListView as View,
)
from .test_support import AdminRequestFactory, set_business_identity


SLUG = "self-equipment"
DOMAIN = "自制设备"
RESOURCE = "product-list-views/"
MANAGE = views.PRODUCT_VIEW_MANAGEMENT_PERMISSION_KEY
CUSTOM_COLUMN = "customFields.内部字段"
COMMODITY_COLUMN = "commodity.field.%E5%B1%9E%E6%80%A7"


def send_request(method="GET", data=None, *, slug=SLUG, user=None, resource=RESOURCE, include_hidden=False):
    prefix = f"domains/{slug}/" if slug is not None else ""
    request = AdminRequestFactory().generic(
        method,
        f"/api/product-archive/{prefix}{resource}" + ("?includeHidden=1" if include_hidden else ""),
        data=json.dumps(data or {}),
        content_type="application/json",
    )
    if user is not None:
        set_business_identity(request, user)

    def handler(req):
        match = resolve(req.path)
        return match.func(req, *match.args, **match.kwargs)

    return DomainCompatibilityMiddleware(handler)(request)


def permission_group(user, permissions, *, slug=SLUG):
    with storage_scope(slug):
        return Group.objects.create(
            name=user,
            scopes={"employees": [{"id": user}]},
            field_permissions=permissions,
        )


@skipUnless(connection.vendor == "postgresql", "Uses physically isolated domain schemas")
class ProductListViewTests(TestCase):
    def setUp(self):
        people = [{"id": user, "name": user} for user in ("reader", "editor", "operation-only", "limited-manager")]
        patcher = patch.object(views, "get_auth_organization_snapshot", return_value=([], people, 7))
        patcher.start()
        self.addCleanup(patcher.stop)

    def api(self, *args, status=200, **kwargs):
        response = send_request(*args, **kwargs)
        self.assertEqual(response.status_code, status, response.content[:1500])
        return json.loads(response.content)

    def test_fixed_views_revision_and_explicit_empty_columns(self):
        data = self.api()
        self.assertTrue(data["canManage"])
        self.assertEqual([(item["id"], item["name"]) for item in data["items"]], [
            ("list", "综合视图"),
            ("archives", "产品资料"),
            ("optionals", "选配信息"),
            ("developmentVersions", "生产资料"),
            ("developmentMaterials", "开发资料"),
        ])
        self.assertEqual([(row["columnKeys"], row["hiddenColumnKeys"], row["revision"]) for row in data["items"]], [(None, [], 0)] * 5)
        self.assertTrue(all(not row["columnFieldsExplicitlyEmpty"] for row in data["items"]))
        self.assertEqual([
            (row["detailFieldKeys"], row["hiddenDetailFieldKeys"], row["detailFieldsExplicitlyEmpty"]) for row in data["items"]
        ], [(None, [], False)] * 5)
        payload = {"id": "list", "revision": 0, "columnKeys": ["model", "name"], "hiddenColumnKeys": ["category"]}
        self.api("PATCH", {**payload, "hiddenColumnKeys": ["name"]}, status=400)
        first = self.api("PATCH", payload)["item"]
        self.assertEqual(first["name"], "综合视图")
        self.assertEqual(first["columnKeys"], ["model", "name"])
        self.assertEqual(first["hiddenColumnKeys"], ["category"])
        self.assertEqual(first["revision"], 1)
        self.assertEqual(self.api("PATCH", payload, status=409)["code"], "REVISION_CONFLICT")
        self.assertEqual(self.api("PATCH", {"id": "list", "columnKeys": []}, status=409)["code"], "REVISION_CONFLICT")
        second = self.api("PATCH", {"id": "list", "revision": 1, "columnKeys": ["name"]})["item"]
        self.assertEqual(second["hiddenColumnKeys"], ["category"])
        third = self.api("PATCH", {**payload, "revision": 2, "columnKeys": [], "hiddenColumnKeys": []})["item"]
        self.assertEqual((third["columnKeys"], third["hiddenColumnKeys"], third["revision"]), ([], [], 3))
        self.assertTrue(third["columnFieldsExplicitlyEmpty"])
        self.assertEqual(self.api()["items"][0], third)

    def test_built_in_view_renames_keep_identity_order_and_existing_settings(self):
        permission_group("limited-manager", {"name": "readonly", "model": "readonly", MANAGE: "edit"})
        permission_group("reader", {"name": "readonly", "model": "readonly"})
        initial = {"id": "list", "revision": 0, "columnKeys": ["model", "name"], "hiddenColumnKeys": []}
        renamed = self.api("PATCH", {**initial, "name": " 产品一览 "}, user="limited-manager")["item"]
        self.assertEqual(renamed, {
            **initial, "name": "产品一览", "revision": 1, "hidden": False,
            "columnFieldsExplicitlyEmpty": False,
            "detailFieldKeys": None, "hiddenDetailFieldKeys": [], "detailFieldsExplicitlyEmpty": False,
        })
        self.assertEqual(self.api(user="reader")["items"][0], renamed)
        self.assertEqual(self.api(slug="partner-equipment")["items"][0]["name"], "综合视图")
        self.assertEqual(
            self.api("PATCH", {**initial, "name": "旧版本改名"}, status=409)["code"],
            "REVISION_CONFLICT",
        )
        saved = self.api("PATCH", {**initial, "revision": 1, "columnKeys": ["name", "model"]})["item"]
        self.assertEqual((saved["id"], saved["name"], saved["columnKeys"]), ("list", "产品一览", ["name", "model"]))
        with storage_scope(SLUG):
            audit = History.objects.filter(target_type="productListView", target_id="list").order_by("id").first()
            self.assertEqual((audit.action, audit.payload["targetName"]), ("修改产品视图", "产品一览"))

    def test_name_conflicts_follow_current_domain_display_names(self):
        initial = {"id": "list", "revision": 0, "columnKeys": ["name"]}
        custom = self.api("POST", {"name": "Team", "columnKeys": ["name"]}, status=201)["item"]
        for name in ("选配信息", "tEaM"):
            self.assertEqual(self.api("PATCH", {**initial, "name": name}, status=409)["code"], "VIEW_NAME_CONFLICT")
        renamed = self.api("PATCH", {**initial, "name": "Shared"})["item"]
        second_builtin = {**initial, "id": "archives"}
        for method, payload in (
            ("PATCH", {**second_builtin, "name": "shared"}),
            ("PATCH", {**custom, "name": "shared"}),
            ("POST", {"name": "shared", "columnKeys": ["name"]}),
        ):
            self.assertEqual(self.api(method, payload, status=409)["code"], "VIEW_NAME_CONFLICT")

        self.api("POST", {"name": "综合视图", "columnKeys": []}, status=201)
        self.assertEqual(self.api("PATCH", {**renamed, "name": "综合视图"}, status=409)["code"], "VIEW_NAME_CONFLICT")
        self.assertEqual(self.api("PATCH", {**renamed, "name": "SHARED"})["item"]["name"], "SHARED")
        self.api("PATCH", {**initial, "name": "Shared"}, slug="partner-equipment")

    def test_custom_names_and_audits_are_domain_local(self):
        payload = {"name": "  Team    ", "columnKeys": ["name"], "hiddenColumnKeys": []}
        first = self.api("POST", payload, status=201)["item"]
        self.assertRegex(first["id"], r"^custom-[0-9a-f]{32}$")
        self.assertEqual(first["name"], "Team")
        self.assertEqual(self.api("POST", {**payload, "name": "team"}, status=409)["code"], "VIEW_NAME_CONFLICT")
        self.assertEqual(self.api("POST", {**payload, "name": "选配信息"}, status=409)["code"], "VIEW_NAME_CONFLICT")
        self.api("POST", {**payload, "name": "字" * 41}, status=400)
        self.api("POST", {**payload, "columnKeys": ["name", "name"]}, status=400)
        second = self.api("PATCH", {**first, "name": "新视图", "columnKeys": ["model"]})["item"]
        self.assertEqual((second["id"], second["name"], second["revision"]), (first["id"], "新视图", 2))
        self.assertEqual(self.api()["items"][-1], second)
        self.assertEqual(len(self.api(slug="partner-equipment")["items"]), 5)
        self.api("PATCH", first, slug="partner-equipment", status=404)
        self.api("POST", payload, slug="partner-equipment", status=201)
        self.api("GET", slug=None, resource=RESOURCE + "?productDomain=自制设备", status=404)
        self.api("PATCH", {"id": "list", "revision": 0, "columnKeys": ["name"]}, slug=None, status=404)
        self.assertFalse(View.objects.exists())
        with storage_scope(SLUG):
            audit = list(History.objects.filter(target_id=first["id"]).order_by("id"))
            self.assertEqual([row.action for row in audit], ["新增产品视图", "修改产品视图"])
            self.assertEqual([row.payload["targetName"] for row in audit], ["Team", "新视图"])

    def test_new_public_view_can_save_all_columns_hidden_and_be_read_by_another_user(self):
        permission_group("reader", {"name": "readonly", "model": "readonly", "kingdeeCode": "readonly"})
        hidden = ["model", "kingdeeCode", "name"]
        created = self.api("POST", {
            "name": "空白公有视图", "columnKeys": [], "hiddenColumnKeys": hidden, "hidden": False,
        }, status=201)["item"]
        self.assertEqual((created["columnKeys"], created["hiddenColumnKeys"]), ([], hidden))
        with storage_scope(SLUG):
            view = View.objects.get(key=created["id"])
            self.assertEqual((view.column_keys, view.hidden_column_keys), ([], hidden))

        public = self.api(user="reader")
        self.assertFalse(public["canManage"])
        self.assertEqual(public["items"][-1], created)
        self.api("POST", {"name": "普通用户视图", "columnKeys": []}, user="reader", status=403)
        self.api("PATCH", {**created, "columnKeys": ["name"], "hiddenColumnKeys": hidden[:-1]}, user="reader", status=403)

    def test_explicitly_empty_columns_are_distinct_from_acl_projection(self):
        permission_group("reader", {"name": "readonly"})
        blank = self.api("PATCH", {"id": "list", "revision": 0, "columnKeys": [], "hiddenColumnKeys": []})["item"]
        self.assertTrue(blank["columnFieldsExplicitlyEmpty"])
        restricted = self.api("PATCH", {
            "id": "archives", "revision": 0, "columnKeys": ["imageData"], "hiddenColumnKeys": ["priceInfo.bomPrice"],
        })["item"]
        items = self.api(user="reader")["items"]
        self.assertEqual(items[0], blank)
        self.assertEqual(items[1], {**restricted, "columnKeys": [], "hiddenColumnKeys": []})
        self.assertFalse(items[1]["columnFieldsExplicitlyEmpty"])

    def test_restricted_editor_can_hide_named_fields_but_cannot_clear_builtin_defaults(self):
        permission_group("limited-manager", {"name": "readonly", MANAGE: "edit"})
        lists = {"columnKeys": [], "hiddenColumnKeys": []}
        details = {"detailFieldKeys": [], "hiddenDetailFieldKeys": []}
        patch = {"id": "list", "revision": 0}
        self.api("PATCH", {**patch, **lists}, user="limited-manager", status=403)
        self.api("PATCH", {**patch, **details}, user="limited-manager", status=403)
        self.assertEqual(self.api()["items"][0]["revision"], 0)
        hidden = self.api("PATCH", {
            **patch, **lists, **details, "hiddenColumnKeys": ["name"], "hiddenDetailFieldKeys": ["name"],
        }, user="limited-manager")["item"]
        self.assertEqual((hidden["hiddenColumnKeys"], hidden["hiddenDetailFieldKeys"]), (["name"], ["name"]))
        self.assertFalse(hidden["columnFieldsExplicitlyEmpty"])
        self.assertFalse(hidden["detailFieldsExplicitlyEmpty"])
        custom = self.api("POST", {
            "name": "自定义空视图", **lists, **details,
        }, user="limited-manager", status=201)["item"]
        self.assertTrue(custom["columnFieldsExplicitlyEmpty"])
        self.assertTrue(custom["detailFieldsExplicitlyEmpty"])

    def test_manager_with_all_field_permissions_can_clear_builtin_defaults(self):
        global_module_keys = views.PRODUCT_GLOBAL_MODULE_PERMISSION_KEYS
        local_fields = views.SYSTEM_PRODUCT_FIELD_KEYS - views.PRODUCT_MODULE_PERMISSION_KEYS
        permission_group("limited-manager", {**dict.fromkeys(local_fields, "readonly"), MANAGE: "edit"})
        permission_group("limited-manager", dict.fromkeys(global_module_keys, "readonly"), slug=None)
        permission_group("editor", {"name": "readonly", MANAGE: "edit"})
        blank = self.api("PATCH", {
            "id": "list", "revision": 0, "columnKeys": [], "hiddenColumnKeys": [],
            "detailFieldKeys": [], "hiddenDetailFieldKeys": [],
        }, user="limited-manager")["item"]
        self.assertTrue(blank["columnFieldsExplicitlyEmpty"])
        self.assertTrue(blank["detailFieldsExplicitlyEmpty"])
        renamed = self.api("PATCH", {
            "id": "list", "revision": blank["revision"], "name": "仅改名",
        }, user="editor")["item"]
        self.assertEqual(renamed["name"], "仅改名")
        self.assertTrue(renamed["columnFieldsExplicitlyEmpty"])
        self.assertTrue(renamed["detailFieldsExplicitlyEmpty"])

    def test_save_preserves_both_group_orders_after_moving_columns(self):
        permission_group("limited-manager", {
            "name": "readonly", "model": "readonly", "brand": "readonly", "status": "readonly",
            "categoryInfo": "readonly", MANAGE: "edit",
        })
        with storage_scope(SLUG):
            Field.objects.create(key=CUSTOM_COLUMN, label="内部字段")
        created = self.api("POST", {
            "name": "按显示分组排序",
            "columnKeys": ["name", COMMODITY_COLUMN, "model", "priceInfo.bomPrice", "brand"],
            "hiddenColumnKeys": [CUSTOM_COLUMN, "category", "priceInfo.a1Approved", "status"],
        }, status=201)["item"]
        payload = {
            "id": created["id"],
            "revision": created["revision"],
            "columnKeys": ["status", "category", "model"],
            "hiddenColumnKeys": ["brand", "name"],
        }
        saved = self.api("PATCH", payload, user="limited-manager")["item"]
        self.assertEqual(saved["columnKeys"], payload["columnKeys"])
        self.assertEqual(saved["hiddenColumnKeys"], payload["hiddenColumnKeys"])
        self.assertEqual(self.api(user="limited-manager")["items"][-1], saved)

        full = self.api()["items"][-1]
        self.assertEqual(full["columnKeys"], ["status", COMMODITY_COLUMN, "category", "priceInfo.bomPrice", "model"])
        self.assertEqual(full["hiddenColumnKeys"], [CUSTOM_COLUMN, "brand", "priceInfo.a1Approved", "name"])

    def test_detail_configuration_stays_independent_of_list_and_domain(self):
        for slug, _, schema in DOMAIN_MODULES:
            with self.subTest(slug=slug), storage_scope(slug), connection.cursor() as cursor:
                cursor.execute("""
                    SELECT column_name, is_nullable
                    FROM information_schema.columns
                    WHERE table_schema = %s AND table_name = %s
                      AND column_name IN ('column_keys', 'detail_field_keys', 'hidden_detail_field_keys')
                """, [schema, View._meta.db_table])
                self.assertEqual(dict(cursor.fetchall()), {
                    "column_keys": "YES", "detail_field_keys": "YES", "hidden_detail_field_keys": "NO",
                })
        initial = {"id": "list", "revision": 0}
        details = {"detailFieldKeys": ["shortName", "categoryInfo", "imageData"], "hiddenDetailFieldKeys": ["productSize"]}
        saved = self.api("PATCH", {**initial, **details})["item"]
        self.assertEqual((saved["columnKeys"], saved["hiddenColumnKeys"]), (None, []))
        self.assertEqual((saved["detailFieldKeys"], saved["hiddenDetailFieldKeys"]), tuple(details.values()))
        self.assertFalse(saved["detailFieldsExplicitlyEmpty"])
        self.assertEqual(self.api()["items"][0], saved)
        self.assertIsNone(self.api(slug="partner-equipment")["items"][0]["detailFieldKeys"])

        # A client that only updates columns must leave both detail groups alone.
        legacy = self.api("PATCH", {"id": "list", "revision": 1, "columnKeys": ["model", "name"]})["item"]
        for key, value in details.items():
            self.assertEqual(legacy[key], value)
        stale = self.api("PATCH", {**initial, "detailFieldKeys": []}, status=409)
        self.assertEqual(stale["code"], "REVISION_CONFLICT")
        reset = self.api("PATCH", {"id": "list", "revision": 2, "detailFieldKeys": None})["item"]
        self.assertEqual((reset["detailFieldKeys"], reset["hiddenDetailFieldKeys"]), (None, ["productSize"]))
        self.assertEqual(reset["columnKeys"], ["model", "name"])

    def test_explicitly_empty_details_are_distinct_from_acl_projection(self):
        permission_group("reader", {"name": "readonly"})
        payload = {"columnKeys": [], "detailFieldKeys": [], "hiddenDetailFieldKeys": [], "hidden": False}
        blank = self.api("POST", {**payload, "name": "空详情"}, status=201)["item"]
        self.assertTrue(blank["detailFieldsExplicitlyEmpty"])
        restricted = self.api("POST", {**payload, "name": "仅图片", "detailFieldKeys": ["imageData"]}, status=201)["item"]
        reader_items = self.api(user="reader")["items"]
        self.assertEqual(reader_items[-2], blank)
        self.assertEqual(reader_items[-1], {**restricted, "detailFieldKeys": []})
        self.assertFalse(reader_items[-1]["detailFieldsExplicitlyEmpty"])
        self.api("PATCH", {"id": blank["id"], "revision": 1, "detailFieldKeys": ["name"]}, user="reader", status=403)

    def test_detail_parameter_columns_inherit_parameter_permission(self):
        permission_group("limited-manager", {"name": "readonly", MANAGE: "edit"})
        permission_group("limited-manager", {"parameterInfo": "readonly"}, slug=None)
        permission_group("reader", {"name": "readonly"})
        settings = {"detailFieldKeys": ["parameter.bid", "parameter.scheme"], "hiddenDetailFieldKeys": ["parameter.tender"]}
        payload = {"id": "list", "revision": 0, **settings}
        item = self.api("PATCH", payload, user="limited-manager")["item"]
        self.assertEqual({key: item[key] for key in settings}, settings)
        visible_to_reader = self.api(user="reader")["items"][0]
        self.assertEqual({key: visible_to_reader[key] for key in settings}, {key: [] for key in settings})
        self.assertFalse(visible_to_reader["detailFieldsExplicitlyEmpty"])

    def test_restricted_detail_editor_preserves_both_groups_and_cannot_reset_other_fields(self):
        permission_group("limited-manager", {"name": "readonly", "shortName": "readonly", MANAGE: "edit"})
        payload = {
            "name": "共享详情", "columnKeys": ["name"],
            "detailFieldKeys": ["name", "imageData", "shortName"],
            "hiddenDetailFieldKeys": ["categoryInfo", "parameterInfo"],
        }
        item = self.api("POST", payload, status=201)["item"]
        patch = {"id": item["id"], "revision": 1}
        self.api("PATCH", {**patch, "detailFieldKeys": None}, user="limited-manager", status=403)
        self.api("PATCH", {**patch, "detailFieldKeys": ["productSize"]}, user="limited-manager", status=403)
        self.api("PATCH", {**patch, "detailFieldKeys": ["name"], "hiddenDetailFieldKeys": ["name"]}, status=400)
        self.api("PATCH", {**patch, "detailFieldKeys": "name"}, status=400)
        self.api("PATCH", {**patch, "hiddenDetailFieldKeys": None}, status=400)

        saved = self.api("PATCH", {
            **patch, "detailFieldKeys": ["shortName"], "hiddenDetailFieldKeys": ["name"],
        }, user="limited-manager")["item"]
        self.assertEqual((saved["detailFieldKeys"], saved["hiddenDetailFieldKeys"]), (["shortName"], ["name"]))
        full = self.api()["items"][-1]
        self.assertEqual(full["detailFieldKeys"], ["shortName", "imageData"])
        self.assertEqual(full["hiddenDetailFieldKeys"], ["categoryInfo", "parameterInfo", "name"])
        self.assertEqual(full["columnKeys"], ["name"])

    def test_read_permissions_filter_metadata_and_preserve_restricted_columns_on_save(self):
        permission_group("reader", {"name": "readonly", MANAGE: "readonly"})
        permission_group("editor", {"name": "edit"})
        permission_group("operation-only", {MANAGE: "edit"})
        permission_group("limited-manager", {"name": "readonly", "model": "readonly", "categoryInfo": "readonly", MANAGE: "edit"})
        with storage_scope(SLUG):
            Field.objects.create(key=CUSTOM_COLUMN, label="内部字段")
            Product.objects.create(
                name="受权限保护的产品",
                product_domain=DOMAIN,
                payload={"priceInfo": {"bomPrice": 100, "a1Approved": 200}},
            )
        payload = {
            "id": "list",
            "revision": 0,
            "columnKeys": ["name", COMMODITY_COLUMN, "model", "priceInfo.bomPrice"],
            "hiddenColumnKeys": [CUSTOM_COLUMN, "levelTwo", "priceInfo.a1Approved"],
        }
        self.assertEqual(self.api("PATCH", payload)["item"]["columnKeys"], payload["columnKeys"])
        self.api("GET", user="operation-only", status=403)
        for user in ("reader", "editor"):
            read = self.api(user=user)
            self.assertFalse(read["canManage"])
            self.assertEqual(read["items"][0]["columnKeys"], ["name"])
            self.assertEqual(read["items"][0]["hiddenColumnKeys"], [])
            self.api("PATCH", {**payload, "revision": 1}, user=user, status=403)

        restricted = self.api(user="limited-manager")
        self.assertTrue(restricted["canManage"])
        self.api(user="limited-manager", slug="partner-equipment", status=403)
        self.assertEqual(restricted["items"][0]["columnKeys"], ["name", "model"])
        self.assertEqual(restricted["items"][0]["hiddenColumnKeys"], ["levelTwo"])
        edit = {"id": "list", "revision": 1, "columnKeys": ["model", "levelTwo", "name"], "hiddenColumnKeys": []}
        self.api("PATCH", {**edit, "hiddenColumnKeys": [COMMODITY_COLUMN]}, user="limited-manager", status=403)
        saved = self.api("PATCH", edit, user="limited-manager")["item"]
        self.assertEqual((saved["columnKeys"], saved["hiddenColumnKeys"]), (edit["columnKeys"], []))
        full = self.api()["items"][0]
        self.assertEqual(full["columnKeys"], ["model", COMMODITY_COLUMN, "levelTwo", "priceInfo.bomPrice", "name"])
        self.assertEqual(full["hiddenColumnKeys"], [CUSTOM_COLUMN, "priceInfo.a1Approved"])
        product = self.api(user="limited-manager", resource="products/")["items"][0]
        self.assertEqual(product["name"], "受权限保护的产品")
        self.assertNotIn("bomPrice", product.get("priceInfo", {}))
        self.assertNotIn("a1Approved", product.get("priceInfo", {}))

    def test_configurable_columns_follow_their_underlying_permissions(self):
        permission_group("limited-manager", {
            MANAGE: "edit",
            "model": "readonly",
            "kingdeeCode": "readonly",
            "optionalProducts": "readonly",
            "documentUrls.spec": "readonly",
            "developmentVersions.circuit": "readonly",
        })
        permission_group("limited-manager", {"parameterInfo": "readonly", "commodityInfo": "readonly"}, slug=None)
        keys = [
            "kingdeeCode", "model", "parameter.scheme", "parameter.tender", "parameter.bid",
            "commodity.summary", COMMODITY_COLUMN, "optionalGroup2", "productDocuments", "developmentVersions.circuit",
        ]
        created = self.api("POST", {"name": "字段映射", "columnKeys": keys}, user="limited-manager", status=201)["item"]
        self.assertEqual(created["columnKeys"], keys)
        self.assertEqual(self.api(user="limited-manager")["items"][-1]["columnKeys"], keys)

    def test_permission_editor_preserves_legacy_omissions_and_honors_explicit_revocation(self):
        with storage_scope(SLUG):
            Group.objects.get_or_create(name=views.PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME)
        settings = self.api(resource="product-field-permissions/")
        settings["groups"].append({
            "name": "视图管理员",
            "scopes": {"employees": [{"id": "limited-manager"}]},
            "domainFieldPermissions": {DOMAIN: {"name": "readonly", MANAGE: "edit"}},
        })
        settings["orgRevision"] = 7
        settings = self.api("PUT", settings, resource="product-field-permissions/")
        self.assertTrue(self.api(user="limited-manager")["canManage"])

        group = next(group for group in settings["groups"] if group["name"] == "视图管理员")
        del group["domainFieldPermissions"][DOMAIN][MANAGE]
        group["fieldPermissions"].pop(MANAGE, None)
        settings["orgRevision"] = 7
        settings = self.api("PUT", settings, resource="product-field-permissions/")
        self.assertTrue(self.api(user="limited-manager")["canManage"])

        group = next(group for group in settings["groups"] if group["name"] == "视图管理员")
        group["domainFieldPermissions"][DOMAIN][MANAGE] = "hidden"
        settings["orgRevision"] = 7
        self.api("PUT", settings, resource="product-field-permissions/")
        self.assertFalse(self.api(user="limited-manager")["canManage"])
        self.api("POST", {"name": "没有权限", "columnKeys": ["name"]}, user="limited-manager", status=403)


@skipUnless(connection.vendor == "postgresql", "Uses PostgreSQL row locks")
class ProductListViewConcurrencyTests(SimpleTestCase):
    # The public compatibility views do not support Django's table-only flush.
    # Commit the fixture for both connections and remove just the test rows.
    databases = {"default"}

    def test_concurrent_list_and_detail_edits_require_revision_refresh(self):
        with storage_scope(SLUG):
            view = View.objects.create(key="custom-" + "c" * 32, name="并发视图验收", column_keys=["name"])

        def cleanup():
            with storage_scope(SLUG):
                History.objects.filter(target_type="productListView", target_id=view.key).delete()
                View.objects.filter(pk=view.pk).delete()

        self.addCleanup(cleanup)
        starting = Barrier(2, timeout=5)

        def save(changes):
            try:
                starting.wait()
                return send_request("PATCH", {"id": view.key, "revision": 1, **changes})
            finally:
                connections.close_all()

        changes = ({"columnKeys": ["model"]}, {"detailFieldKeys": ["shortName", "name"]})
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, changes))
        self.assertEqual(sorted(response.status_code for response in results), [200, 409])
        first = next(json.loads(response.content)["item"] for response in results if response.status_code == 200)
        retry_changes = next(change for change, response in zip(changes, results) if response.status_code == 409)
        retry = send_request("PATCH", {"id": view.key, "revision": first["revision"], **retry_changes})
        self.assertEqual(retry.status_code, 200)
        final = json.loads(retry.content)["item"]
        self.assertEqual((final["columnKeys"], final["detailFieldKeys"], final["revision"]), (
            ["model"], ["shortName", "name"], 3,
        ))
        with storage_scope(SLUG):
            self.assertEqual(History.objects.filter(target_type="productListView", target_id=view.key).count(), 2)

    def test_write_waiting_for_permission_lock_checks_revocation(self):
        user = "waiting-view-manager"
        group = permission_group(user, {"name": "readonly", MANAGE: "edit"})

        def cleanup():
            with storage_scope(SLUG):
                Group.objects.filter(pk=group.pk).delete()
                created = View.objects.filter(name="等待授权检查")
                History.objects.filter(target_type="productListView", target_id__in=created.values("key")).delete()
                created.delete()

        self.addCleanup(cleanup)
        checked = Event()
        writer_pid = []
        decisions = []
        real_check = product_list_views.edit_capability

        def observe_check(*args):
            decision = real_check(*args)
            decisions.append(decision)
            checked.set()
            return decision

        def write():
            try:
                with storage_scope(SLUG), connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '8s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    writer_pid.append(cursor.fetchone()[0])
                    return send_request("POST", {"name": "等待授权检查", "columnKeys": ["name"]}, user=user)
            finally:
                connections.close_all()

        with patch.object(views, "get_auth_organization_snapshot", return_value=([], [], 1)), patch.object(
            product_list_views, "edit_capability", side_effect=observe_check,
        ), ThreadPoolExecutor(max_workers=1) as pool:
            with storage_scope(SLUG):
                views.lock_configuration_state(views.PRODUCT_PERMISSION_CONFIGURATION_KEY)
                pending = pool.submit(write)
                self.assertTrue(checked.wait(5))
                self.assertEqual(decisions, [True])
                deadline = time.monotonic() + 5
                blocked = False
                while time.monotonic() < deadline and not pending.done():
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_locks WHERE pid = %s AND NOT granted)", writer_pid)
                        blocked = cursor.fetchone()[0]
                    if blocked:
                        break
                    time.sleep(.02)
                self.assertTrue(blocked)
                group.field_permissions = {"name": "readonly"}
                group.save(update_fields=["field_permissions"])
            self.assertEqual(pending.result(timeout=10).status_code, 403)
        self.assertEqual(decisions, [True, False])
        with storage_scope(SLUG):
            self.assertFalse(View.objects.filter(name="等待授权检查").exists())
