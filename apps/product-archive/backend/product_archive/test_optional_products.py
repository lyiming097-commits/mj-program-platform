import json
from unittest import mock
from decimal import Decimal

from django.test import TestCase

from . import views
from .models import (
    ProductArchiveCategory,
    ProductArchiveProduct,
    ProductArchiveProductOptionalGroup,
    ProductArchiveProductOptionalItem,
)
from .test_support import AdminRequestFactory, add_current_revisions


class ProductOptionalProductTests(TestCase):
    product_domain = "选配件测试域"
    level_two = "选配件测试二级"
    category = "选配件测试三级"

    def setUp(self):
        self.factory = AdminRequestFactory()
        domain = ProductArchiveCategory.objects.create(
            key="OPTIONAL-TEST-DOMAIN",
            name=self.product_domain,
            level=1,
            sort_order=1,
        )
        level_two = ProductArchiveCategory.objects.create(
            key="OPTIONAL-TEST-LEVEL-TWO",
            parent=domain,
            name=self.level_two,
            level=2,
            sort_order=1,
        )
        ProductArchiveCategory.objects.create(
            key="OPTIONAL-TEST-CATEGORY",
            parent=level_two,
            name=self.category,
            level=3,
            sort_order=1,
        )

    def json_request(self, method, path, payload=None):
        body = json.dumps(
            add_current_revisions(path, payload or {}),
            ensure_ascii=False,
        ).encode("utf-8")
        return getattr(self.factory, method.lower())(
            path,
            data=body,
            content_type="application/json",
        )

    def create_product(self, code, name=None, *, deleted=False):
        return views.upsert_product({
            "kingdeeCode": code,
            "name": name or code,
            "shortName": name or code,
            "productDomain": self.product_domain,
            "levelTwo": self.level_two,
            "category": self.category,
            "optionalProductIds": [],
        })

    def test_detail_returns_deduplicated_optional_products_without_self(self):
        owner = self.create_product("P-OPTIONAL-OWNER", "主产品")
        optional_a = self.create_product("P-OPTIONAL-A", "选配件A")
        optional_b = self.create_product("P-OPTIONAL-B", "选配件B")
        optional_a.payload = {
            **(optional_a.payload or {}),
            "imageData": "/files/product_archive/product_images/optional-a.png",
            "imageTone": "#e0f2fe",
        }
        optional_a.save(update_fields=["payload", "updated_at"])

        owner = views.upsert_product({
            "id": owner.pk,
            "name": owner.name,
            "shortName": owner.short_name,
            "productDomain": owner.product_domain,
            "levelTwo": owner.level_two,
            "category": owner.category,
            "optionalProductIds": [owner.pk, optional_a.pk, optional_a.pk, optional_b.pk],
        }, product_pk=owner.pk)

        response = views.product_detail(
            self.factory.get(f"/api/product-archive/products/{owner.pk}/"),
            owner.pk,
        )
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content.decode("utf-8"))
        item = payload["item"]
        self.assertEqual(item["optionalProductIds"], [optional_a.pk, optional_b.pk])
        self.assertEqual(
            [row["id"] for row in item["optionalProducts"]],
            [optional_a.pk, optional_b.pk],
        )
        self.assertEqual(
            item["optionalProducts"][0]["imageThumb"],
            f"/api/product-archive/products/{optional_a.pk}/image/?slot=cover&variant=thumbnail",
        )
        self.assertEqual(item["optionalProducts"][0]["imageTone"], "#e0f2fe")

    def test_save_rejects_missing_or_deleted_optional_product_and_can_clear(self):
        owner = self.create_product("P-OPTIONAL-SAVE", "主产品")
        optional = self.create_product("P-OPTIONAL-DELETED", "已删除选配件")

        optional.deleted_at = views.timezone.now()
        optional.save(update_fields=["deleted_at", "updated_at"])
        response = views.product_detail(
            self.json_request(
                "put",
                f"/api/product-archive/products/{owner.pk}/",
                {
                    "id": owner.pk,
                    "revision": owner.updated_at.isoformat(),
                    "name": owner.name,
                    "shortName": owner.short_name,
                    "productDomain": owner.product_domain,
                    "levelTwo": owner.level_two,
                    "category": owner.category,
                    "optionalProductIds": [optional.pk],
                },
            ),
            owner.pk,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("不存在或已删除", response.content.decode("utf-8"))

        owner.refresh_from_db()
        response = views.product_detail(
            self.json_request(
                "put",
                f"/api/product-archive/products/{owner.pk}/",
                {
                    "id": owner.pk,
                    "revision": owner.updated_at.isoformat(),
                    "name": owner.name,
                    "shortName": owner.short_name,
                    "productDomain": owner.product_domain,
                    "levelTwo": owner.level_two,
                    "category": owner.category,
                    "optionalProductIds": [999999],
                },
            ),
            owner.pk,
        )
        self.assertEqual(response.status_code, 400)

        response = views.product_detail(
            self.json_request(
                "put",
                f"/api/product-archive/products/{owner.pk}/",
                {
                    "id": owner.pk,
                    "revision": owner.updated_at.isoformat(),
                    "name": owner.name,
                    "shortName": owner.short_name,
                    "productDomain": owner.product_domain,
                    "levelTwo": owner.level_two,
                    "category": owner.category,
                    "optionalProductIds": [],
                },
            ),
            owner.pk,
        )
        self.assertEqual(response.status_code, 200)
        owner.refresh_from_db()
        self.assertEqual(owner.payload.get("optionalProductIds"), [])

    def test_restore_response_includes_optional_product_rows(self):
        owner = self.create_product("P-OPTIONAL-RESTORE", "主产品")
        optional = self.create_product("P-OPTIONAL-RESTORE-A", "恢复后的选配件")
        owner = views.upsert_product({
            "id": owner.pk,
            "name": owner.name,
            "shortName": owner.short_name,
            "productDomain": owner.product_domain,
            "levelTwo": owner.level_two,
            "category": owner.category,
            "optionalProductIds": [optional.pk],
        }, product_pk=owner.pk)
        owner.deleted_at = views.timezone.now()
        owner.save(update_fields=["deleted_at", "updated_at"])

        response = views.product_detail(
            self.json_request(
                "post",
                f"/api/product-archive/products/{owner.pk}/",
                {"restore": True, "revision": owner.updated_at.isoformat()},
            ),
            owner.pk,
        )

        self.assertEqual(response.status_code, 200)
        item = json.loads(response.content.decode("utf-8"))["item"]
        self.assertEqual([row["id"] for row in item["optionalProducts"]], [optional.pk])

    def test_hidden_optional_product_field_is_not_serialized(self):
        owner = self.create_product("P-OPTIONAL-HIDDEN", "主产品")
        optional = self.create_product("P-OPTIONAL-HIDDEN-A", "选配件")
        owner = views.upsert_product({
            "id": owner.pk,
            "name": owner.name,
            "shortName": owner.short_name,
            "productDomain": owner.product_domain,
            "levelTwo": owner.level_two,
            "category": owner.category,
            "optionalProductIds": [optional.pk],
        }, product_pk=owner.pk)

        item = views.product_to_dict(
            owner,
            field_permissions={"optionalProducts": "hidden"},
            include_optional_products=True,
        )
        self.assertNotIn("optionalProductIds", item)
        self.assertNotIn("optionalProducts", item)

    def test_optional_product_limit_is_enforced(self):
        with self.assertRaisesMessage(ValueError, "选配件最多选择200个产品"):
            views.normalize_optional_product_ids(
                list(range(1, 202)),
            )

    def test_product_model_is_unchanged_when_optional_relation_is_saved(self):
        owner = self.create_product("P-OPTIONAL-MODEL", "主产品")
        optional = self.create_product("P-OPTIONAL-MODEL-A", "选配件")
        views.upsert_product({
            "id": owner.pk,
            "name": owner.name,
            "shortName": owner.short_name,
            "productDomain": owner.product_domain,
            "levelTwo": owner.level_two,
            "category": owner.category,
            "optionalProductIds": [optional.pk],
        }, product_pk=owner.pk)
        owner.refresh_from_db()
        self.assertEqual(ProductArchiveProduct.objects.count(), 2)
        self.assertEqual(owner.payload.get("optionalProducts"), None)
        self.assertEqual(owner.payload.get("optionalProductIds"), [optional.pk])

    def test_grouped_options_keep_group_metadata_and_each_quantity(self):
        owner = self.create_product("P-OPTIONAL-GROUPED", "组合主产品")
        screen = self.create_product("P-OPTIONAL-SCREEN", "控制屏")
        microphone = self.create_product("P-OPTIONAL-MIC", "拾音设备")

        saved = views.upsert_product({
            "id": owner.pk,
            "name": owner.name,
            "shortName": owner.short_name,
            "productDomain": owner.product_domain,
            "levelTwo": owner.level_two,
            "category": owner.category,
            "optionalGroups": [
                {
                    "name": "控制屏",
                    "selectionType": "single",
                    "required": True,
                    "items": [{"productId": screen.pk, "quantity": "2.5"}],
                },
                {
                    "name": "拾音设备",
                    "selectionType": "multiple",
                    "required": False,
                    "items": [{"productId": microphone.pk, "quantity": "3"}],
                },
            ],
        }, product_pk=owner.pk)

        groups = list(ProductArchiveProductOptionalGroup.objects.filter(
            product_id=saved.pk,
        ).order_by("sort_order", "id"))
        self.assertEqual(
            [(group.name, group.selection_type, group.required) for group in groups],
            [("控制屏", "single", True), ("拾音设备", "multiple", False)],
        )
        self.assertEqual(
            list(ProductArchiveProductOptionalItem.objects.filter(
                group_id__in=[group.pk for group in groups],
            ).order_by("group_id", "sort_order").values_list("option_product_id", "quantity")),
            [(screen.pk, Decimal("2.5000")), (microphone.pk, Decimal("3.0000"))],
        )

        detail = json.loads(
            views.product_detail(
                self.factory.get(f"/api/product-archive/products/{owner.pk}/"),
                owner.pk,
            ).content.decode("utf-8"),
        )["item"]
        self.assertEqual(
            [(group["name"], group["selectionType"], group["required"])
             for group in detail["optionalGroups"]],
            [("控制屏", "single", True), ("拾音设备", "multiple", False)],
        )
        self.assertEqual(detail["optionalGroups"][0]["items"][0]["quantity"], "2.5")
        self.assertEqual(detail["optionalGroups"][1]["items"][0]["quantity"], "3")

    def test_product_list_includes_grouped_options_only_when_requested_and_visible(self):
        owner = self.create_product("P-OPTIONAL-LIST-OWNER", "组合主产品")
        option = self.create_product("P-OPTIONAL-LIST-OPTION", "控制屏")
        views.upsert_product({
            "id": owner.pk,
            "name": owner.name,
            "shortName": owner.short_name,
            "productDomain": owner.product_domain,
            "levelTwo": owner.level_two,
            "category": owner.category,
            "optionalGroups": [{
                "name": "控制屏",
                "selectionType": "single",
                "required": True,
                "items": [{"productId": option.pk, "quantity": "2"}],
            }],
        }, product_pk=owner.pk)

        path = "/api/product-archive/products/?page=1&pageSize=20"
        normal = json.loads(views.products(self.factory.get(path)).content)["items"]
        self.assertNotIn("optionalGroups", next(row for row in normal if row["id"] == owner.pk))

        rows = json.loads(views.products(self.factory.get(path + "&includeOptionalGroups=1")).content)["items"]
        listed = next(row for row in rows if row["id"] == owner.pk)
        self.assertEqual(len(listed["optionalGroups"]), 1)
        self.assertEqual(listed["optionalGroups"][0]["name"], "控制屏")
        self.assertEqual(listed["optionalGroups"][0]["selectionType"], "single")
        self.assertTrue(listed["optionalGroups"][0]["required"])
        self.assertEqual(listed["optionalGroups"][0]["items"][0]["shortName"], "控制屏")
        self.assertEqual(listed["optionalGroups"][0]["items"][0]["quantity"], "2")

        hidden = views.product_list_to_dicts(
            [owner],
            field_permissions={"optionalProducts": "hidden"},
            include_optional_groups=True,
        )[0]
        self.assertNotIn("optionalGroups", hidden)
        self.assertNotIn("optionalProductIds", hidden)

        with mock.patch.object(
            views,
            "effective_product_field_permissions",
            return_value={"optionalProducts": "hidden"},
        ):
            response = views.products(self.factory.get(path + "&includeOptionalGroups=1"))
        self.assertEqual(response.status_code, 200)
        for row in json.loads(response.content)["items"]:
            self.assertNotIn("optionalGroups", row)
            self.assertNotIn("optionalProductIds", row)

    def test_single_group_allows_multiple_options(self):
        owner = self.create_product("P-OPTIONAL-SINGLE-OWNER")
        option_a = self.create_product("P-OPTIONAL-SINGLE-A")
        option_b = self.create_product("P-OPTIONAL-SINGLE-B")

        saved = views.upsert_product({
            "id": owner.pk,
            "name": owner.name,
            "shortName": owner.short_name,
            "productDomain": owner.product_domain,
            "levelTwo": owner.level_two,
            "category": owner.category,
            "optionalGroups": [{
                "name": "控制屏",
                "selectionType": "single",
                "items": [
                    {"productId": option_a.pk, "quantity": "1"},
                    {"productId": option_b.pk, "quantity": "2"},
                ],
            }],
        }, product_pk=owner.pk)

        group = ProductArchiveProductOptionalGroup.objects.get(product_id=owner.pk)
        self.assertEqual(saved.pk, owner.pk)
        self.assertEqual(group.selection_type, ProductArchiveProductOptionalGroup.SELECTION_SINGLE)
        self.assertEqual(
            list(
                ProductArchiveProductOptionalItem.objects.filter(group_id=group.pk)
                .order_by("sort_order", "id")
                .values_list("option_product_id", "quantity")
            ),
            [(option_a.pk, Decimal("1.0000")), (option_b.pk, Decimal("2.0000"))],
        )

    def test_legacy_flat_rows_are_read_without_a_relation_row(self):
        owner = ProductArchiveProduct.objects.create(
            kingdee_code="P-OPTIONAL-LEGACY-OWNER",
            name="旧主产品",
            short_name="旧主产品",
            product_domain=self.product_domain,
            level_two=self.level_two,
            category=self.category,
            payload={"optionalProducts": [{"id": 0, "productId": 0}]},
        )
        option = ProductArchiveProduct.objects.create(
            kingdee_code="P-OPTIONAL-LEGACY-OPTION",
            name="旧选配件",
            short_name="旧选配件",
            product_domain=self.product_domain,
            level_two=self.level_two,
            category=self.category,
            payload={},
        )
        owner.payload = {"optionalProducts": [{"id": option.pk, "quantity": "4"}]}
        owner.save(update_fields=["payload", "updated_at"])

        groups = views.optional_group_payloads_for_item(owner)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["name"], "选配件")
        self.assertEqual(groups[0]["items"][0]["productId"], option.pk)
        self.assertEqual(groups[0]["items"][0]["quantity"], "4")

        response = views.products(self.factory.get(
            "/api/product-archive/products/?page=1&pageSize=20&includeOptionalGroups=1"
        ))
        self.assertEqual(response.status_code, 200)
        listed = next(row for row in json.loads(response.content)["items"] if row["id"] == owner.pk)
        self.assertEqual(listed["optionalGroups"][0]["name"], "选配件")
        self.assertEqual(listed["optionalGroups"][0]["items"][0]["quantity"], "4")

    def test_upsert_is_atomic_if_relation_application_fails(self):
        owner = self.create_product("P-OPTIONAL-ATOMIC", "保存前名称")
        option = self.create_product("P-OPTIONAL-ATOMIC-OPTION")
        payload = {
            "id": owner.pk,
            "name": "不应留下的新名称",
            "shortName": owner.short_name,
            "productDomain": owner.product_domain,
            "levelTwo": owner.level_two,
            "category": owner.category,
            "optionalProductIds": [option.pk],
        }
        with mock.patch.object(
            views,
            "apply_product_optional_groups",
            side_effect=ValueError("模拟选配组保存失败"),
        ):
            with self.assertRaisesMessage(ValueError, "模拟选配组保存失败"):
                views.upsert_product(payload, product_pk=owner.pk)

        owner.refresh_from_db()
        self.assertEqual(owner.name, "保存前名称")
        self.assertFalse(ProductArchiveProductOptionalGroup.objects.filter(product_id=owner.pk).exists())
