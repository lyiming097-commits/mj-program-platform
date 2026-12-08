import json
from unittest.mock import patch

from django.db.models.query import QuerySet
from django.test import TestCase
from django.utils import timezone

from . import commodity_views, views
from .commodity_service import (
    commodity_summary_map,
    replace_recycled_representative_product,
)
from .models import (
    ProductArchiveCommodity,
    ProductArchiveCommodityField,
    ProductArchiveCommodityOption,
    ProductArchiveCommodityProduct,
    ProductArchiveProductCommodityValue,
    ProductArchiveCategoryTree,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveProduct,
)
from .test_support import AdminRequestFactory, set_business_identity


class CommodityManagementTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.default_product_index = 0

    def product(self, code):
        return views.upsert_product({
            "id": code,
            "kingdeeCode": f"KD-{code}",
            "name": f"产品{code}",
            "shortName": code,
        })

    def request(self, method, path, payload=None):
        kwargs = {}
        if method.lower() != "get":
            kwargs.update(
                data=json.dumps(payload or {}, ensure_ascii=False).encode("utf-8"),
                content_type="application/json",
            )
        return getattr(self.factory, method.lower())(path, **kwargs)

    def business_request(self, method, path, payload=None, user_id="U-COMMODITY-EDITOR"):
        return set_business_identity(self.request(method, path, payload), user_id)

    @staticmethod
    def body(response):
        return json.loads(response.content.decode("utf-8"))

    def create_commodity(self, product_ids=None, fields=None, values=None):
        if product_ids is None:
            self.default_product_index += 1
            default_product = self.product(f"P-COMMODITY-DEFAULT-{self.default_product_index}")
            product_ids = [default_product.pk]
        payload = {
            "shortName": "商品A",
            "name": "商品A名称",
            "fields": fields or [],
            "productIds": list(product_ids),
            "productValues": values or {},
        }
        return commodity_views.commodities(self.request("post", "/api/product-archive/commodities/", payload))

    def test_commodity_write_lock_only_targets_the_commodity_table(self):
        with patch.object(QuerySet, "first", autospec=True, return_value=None) as first:
            commodity_views._find_commodity(
                self.request("put", "/api/product-archive/commodities/1/", {}),
                1,
                lock=True,
            )

        locked_queryset = first.call_args.args[0]
        self.assertTrue(locked_queryset.query.select_for_update)
        self.assertEqual(locked_queryset.query.select_for_update_of, ("self",))

    def test_product_can_bind_to_only_one_active_commodity(self):
        product = self.product("P-COMMODITY-1")
        first = self.create_commodity(product_ids=[product.pk])
        self.assertEqual(first.status_code, 201)

        second_payload = {
            "shortName": "商品B",
            "name": "商品B名称",
            "productIds": [product.pk],
        }
        second = commodity_views.commodities(
            self.request("post", "/api/product-archive/commodities/", second_payload),
        )
        self.assertEqual(second.status_code, 400)
        self.assertEqual(ProductArchiveCommodity.objects.count(), 1)

    def test_commodity_requires_at_least_one_product(self):
        response = self.create_commodity(product_ids=[])

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.body(response)["error"], "商品至少需要一个下属产品")
        self.assertFalse(ProductArchiveCommodity.objects.exists())

    def test_commodity_attribute_defaults_validates_and_updates(self):
        created = self.create_commodity()
        self.assertEqual(created.status_code, 201)
        item = self.body(created)["item"]
        self.assertEqual(item["commodityAttribute"], "普通商品")
        self.assertEqual(item["commodityAttributeColor"], "#475569")
        self.assertEqual(item["commodityAttributeTextColor"], "#475569")
        self.assertEqual(item["commodityAttributeBackgroundColor"], "#F1F5F9")
        self.assertEqual(
            ProductArchiveCommodity.objects.get(pk=item["id"]).commodity_attribute,
            "普通商品",
        )

        updated_item = item
        for commodity_attribute, expected_text_color, expected_background_color in (
            ("经济型商品", "#0F766E", "#CCFBF1"),
            ("推荐商品", "#2563EB", "#DBEAFE"),
            ("性价比王", "#15803D", "#DCFCE7"),
            ("明星商品", "#DC2626", "#FEE2E2"),
        ):
            updated_item["commodityAttribute"] = commodity_attribute
            updated = commodity_views.commodity_detail(
                self.request(
                    "put",
                    f"/api/product-archive/commodities/{item['id']}/",
                    updated_item,
                ),
                item["id"],
            )
            self.assertEqual(updated.status_code, 200)
            updated_item = self.body(updated)["item"]
            self.assertEqual(
                updated_item["commodityAttribute"],
                commodity_attribute,
            )
            self.assertEqual(
                updated_item["commodityAttributeColor"],
                expected_text_color,
            )
            self.assertEqual(updated_item["commodityAttributeTextColor"], expected_text_color)
            self.assertEqual(
                updated_item["commodityAttributeBackgroundColor"],
                expected_background_color,
            )

        rejected = commodity_views.commodity_detail(
            self.request(
                "patch",
                f"/api/product-archive/commodities/{item['id']}/",
                {
                    "revision": updated_item["revision"],
                    "commodityAttribute": "无效商品",
                },
            ),
            item["id"],
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("商品属性无效", self.body(rejected)["error"])
        self.assertEqual(
            ProductArchiveCommodity.objects.get(pk=item["id"]).commodity_attribute,
            "明星商品",
        )

    def test_representative_product_defaults_can_change_and_drives_commodity_images(self):
        product_a = views.upsert_product({
            "kingdeeCode": "KD-REPRESENTATIVE-A",
            "name": "代表产品A",
            "shortName": "代表A",
            "imageData": "/files/product_archive/product_images/representative-a.png",
            "productDomain": "自制设备",
            "levelTwo": "显示设备",
            "category": "电容屏",
        })
        product_b = views.upsert_product({
            "kingdeeCode": "KD-REPRESENTATIVE-B",
            "name": "代表产品B",
            "shortName": "代表B",
            "imageData": "/files/product_archive/product_images/representative-b.png",
            "productDomain": "合作设备",
            "levelTwo": "触控设备",
            "category": "电磁屏",
        })

        created = self.create_commodity(product_ids=[product_a.pk, product_b.pk])
        self.assertEqual(created.status_code, 201)
        item = self.body(created)["item"]
        self.assertEqual(item["representativeProductId"], product_a.pk)
        self.assertEqual(item["productDomain"], "自制设备")
        self.assertEqual(item["levelTwo"], "显示设备")
        self.assertEqual(item["category"], "电容屏")
        self.assertEqual(item["representativeProduct"]["id"], product_a.pk)
        self.assertEqual(
            item["imageThumb"],
            f"/api/product-archive/products/{product_a.pk}/image/?slot=cover&variant=thumbnail",
        )

        # Representative selection and product attributes are independent
        # update operations when a caller does not replace the binding list.
        updated = commodity_views.commodity_detail(
            self.request(
                "put",
                f"/api/product-archive/commodities/{item['id']}/",
                {
                    "revision": item["revision"],
                    "shortName": item["shortName"],
                    "name": item["name"],
                    "representativeProductId": product_b.pk,
                    "productAttributes": {str(product_a.pk): "推荐产品"},
                },
            ),
            item["id"],
        )
        self.assertEqual(updated.status_code, 200)
        updated_item = self.body(updated)["item"]
        self.assertEqual(updated_item["representativeProductId"], product_b.pk)
        self.assertEqual(updated_item["productDomain"], "合作设备")
        self.assertEqual(updated_item["levelTwo"], "触控设备")
        self.assertEqual(updated_item["category"], "电磁屏")
        self.assertEqual(updated_item["representativeProduct"]["id"], product_b.pk)
        self.assertEqual(
            updated_item["imageThumb"],
            f"/api/product-archive/products/{product_b.pk}/image/?slot=cover&variant=thumbnail",
        )
        self.assertEqual(
            ProductArchiveProduct.objects.get(pk=product_a.pk).product_attribute,
            "推荐产品",
        )

        summaries = commodity_summary_map([product_a, product_b])
        for product in (product_a, product_b):
            self.assertEqual(summaries[product.pk]["commodityAttributeColor"], "#475569")
            self.assertEqual(summaries[product.pk]["commodityAttributeTextColor"], "#475569")
            self.assertEqual(summaries[product.pk]["commodityAttributeBackgroundColor"], "#F1F5F9")
            self.assertEqual(summaries[product.pk]["representativeProductId"], product_b.pk)
            self.assertEqual(summaries[product.pk]["representativeProduct"]["id"], product_b.pk)
            self.assertEqual(summaries[product.pk]["imageThumb"], updated_item["imageThumb"])
        self.assertEqual(summaries[product_b.pk]["sortOrder"], 0)

    def test_representative_product_must_be_bound_and_follows_binding_removal(self):
        product_a = self.product("P-REPRESENTATIVE-A")
        product_b = self.product("P-REPRESENTATIVE-B")
        unbound_product = self.product("P-REPRESENTATIVE-UNBOUND")
        created = self.create_commodity(product_ids=[product_a.pk, product_b.pk])
        item = self.body(created)["item"]

        rejected = commodity_views.commodity_detail(
            self.request(
                "put",
                f"/api/product-archive/commodities/{item['id']}/",
                {
                    "revision": item["revision"],
                    "shortName": item["shortName"],
                    "name": item["name"],
                    "representativeProductId": unbound_product.pk,
                },
            ),
            item["id"],
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(
            ProductArchiveCommodity.objects.get(pk=item["id"]).representative_product_id,
            product_a.pk,
        )

        latest = commodity_views.commodity_detail(
            self.request("get", f"/api/product-archive/commodities/{item['id']}/"),
            item["id"],
        )
        latest_item = self.body(latest)["item"]
        removed = commodity_views.commodity_detail(
            self.request(
                "put",
                f"/api/product-archive/commodities/{item['id']}/",
                {
                    "revision": latest_item["revision"],
                    "shortName": latest_item["shortName"],
                    "name": latest_item["name"],
                    "productIds": [product_b.pk],
                    "productValues": {},
                },
            ),
            item["id"],
        )
        self.assertEqual(removed.status_code, 200)
        removed_item = self.body(removed)["item"]
        self.assertEqual(removed_item["representativeProductId"], product_b.pk)

        cleared = commodity_views.commodity_detail(
            self.request(
                "put",
                f"/api/product-archive/commodities/{item['id']}/",
                {
                    "revision": removed_item["revision"],
                    "shortName": removed_item["shortName"],
                    "name": removed_item["name"],
                    "productIds": [],
                    "productValues": {},
                },
            ),
            item["id"],
        )
        self.assertEqual(cleared.status_code, 400)
        self.assertEqual(self.body(cleared)["error"], "商品至少需要一个下属产品")
        commodity = ProductArchiveCommodity.objects.get(pk=item["id"])
        self.assertEqual(commodity.representative_product_id, product_b.pk)

    def test_recycled_representative_product_switches_to_next_bound_product(self):
        product_a = self.product("P-REPRESENTATIVE-RECYCLE-A")
        product_b = self.product("P-REPRESENTATIVE-RECYCLE-B")
        created = self.create_commodity(product_ids=[product_a.pk, product_b.pk])
        commodity = ProductArchiveCommodity.objects.get(pk=self.body(created)["item"]["id"])
        commodity.representative_product = product_b
        commodity.save(update_fields=["representative_product", "updated_at"])

        product_b.deleted_at = timezone.now()
        product_b.save(update_fields=["deleted_at", "updated_at"])
        replace_recycled_representative_product(product_b)

        commodity.refresh_from_db()
        self.assertEqual(commodity.representative_product_id, product_a.pk)

    def test_commodity_editor_updates_bound_product_attribute(self):
        product = self.product("P-COMMODITY-PRODUCT-ATTRIBUTE")
        created = self.create_commodity(product_ids=[product.pk])
        item = self.body(created)["item"]
        item["productAttributes"] = {str(product.pk): "明星产品"}

        saved = commodity_views.commodity_detail(
            self.request(
                "put",
                f"/api/product-archive/commodities/{item['id']}/",
                item,
            ),
            item["id"],
        )
        self.assertEqual(saved.status_code, 200)
        saved_product = ProductArchiveProduct.objects.get(pk=product.pk)
        self.assertEqual(saved_product.product_attribute, "明星产品")
        self.assertEqual(saved_product.payload.get("productAttribute"), "明星产品")
        self.assertEqual(
            self.body(saved)["item"]["products"][0]["productAttribute"],
            "明星产品",
        )

        invalid = dict(self.body(saved)["item"])
        invalid["productAttributes"] = {str(product.pk): "不是产品属性"}
        rejected = commodity_views.commodity_detail(
            self.request(
                "put",
                f"/api/product-archive/commodities/{item['id']}/",
                invalid,
            ),
            item["id"],
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("产品属性无效", self.body(rejected)["error"])
        self.assertEqual(
            ProductArchiveProduct.objects.get(pk=product.pk).product_attribute,
            "明星产品",
        )

    def test_commodity_editor_can_update_product_attribute_even_when_product_field_is_readonly(self):
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[{"id": "DOMAIN-ATTRIBUTE", "name": "属性域", "children": []}],
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="商品属性只读",
            scopes={
                "employees": [{"id": "U-COMMODITY-EDITOR", "name": "商品编辑"}],
                "managedDomains": [{"id": "DOMAIN-ATTRIBUTE", "name": "属性域"}],
            },
            field_permissions={
                "name": "edit",
                "commodityInfo": "edit",
                "productAttribute": "hidden",
            },
        )
        product = views.upsert_product({
            "id": "P-COMMODITY-READONLY-ATTRIBUTE",
            "name": "只读属性产品",
            "shortName": "只读属性产品",
            "productDomain": "属性域",
        })
        created = self.create_commodity(product_ids=[product.pk])
        commodity = self.body(created)["item"]

        detail = commodity_views.commodity_detail(
            self.business_request(
                "get",
                f"/api/product-archive/commodities/{commodity['id']}/",
            ),
            commodity["id"],
        )
        self.assertEqual(detail.status_code, 200)
        visible = self.body(detail)["item"]
        self.assertEqual(visible["products"][0]["productAttribute"], "普通产品")

        hidden_from_product_list = commodity_views._views().products(
            self.business_request(
                "get",
                "/api/product-archive/products/?page=1&pageSize=20",
            ),
        )
        self.assertEqual(hidden_from_product_list.status_code, 200)
        self.assertNotIn(
            "productAttribute",
            self.body(hidden_from_product_list)["items"][0],
        )
        visible_for_commodity_picker = commodity_views._views().products(
            self.business_request(
                "get",
                "/api/product-archive/products/?page=1&pageSize=20&forCommodityManagement=1",
            ),
        )
        self.assertEqual(visible_for_commodity_picker.status_code, 200)
        self.assertEqual(
            self.body(visible_for_commodity_picker)["items"][0]["productAttribute"],
            "普通产品",
        )

        unchanged = commodity_views.commodity_detail(
            self.business_request(
                "patch",
                f"/api/product-archive/commodities/{commodity['id']}/",
                {
                    "revision": visible["revision"],
                    "name": "只读属性产品更新",
                    "productAttributes": {str(product.pk): "普通产品"},
                },
            ),
            commodity["id"],
        )
        self.assertEqual(unchanged.status_code, 200)

        latest = self.body(unchanged)["item"]
        changed = commodity_views.commodity_detail(
            self.business_request(
                "patch",
                f"/api/product-archive/commodities/{commodity['id']}/",
                {
                    "revision": latest["revision"],
                    "productAttributes": {str(product.pk): "推荐产品"},
                },
            ),
            commodity["id"],
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(
            self.body(changed)["item"]["products"][0]["productAttribute"],
            "推荐产品",
        )
        self.assertEqual(
            ProductArchiveProduct.objects.get(pk=product.pk).product_attribute,
            "推荐产品",
        )

    def test_product_attribute_defaults_is_independent_and_respects_field_permissions(self):
        product = self.product("P-PRODUCT-ATTRIBUTE")
        self.assertEqual(product.product_attribute, "普通产品")

        product = views.upsert_product(
            {"productAttribute": "推荐产品"},
            product_pk=product.pk,
        )
        self.assertEqual(product.product_attribute, "推荐产品")

        product = views.upsert_product(
            {"productAttribute": "明星产品"},
            product_pk=product.pk,
        )
        self.assertEqual(product.product_attribute, "明星产品")

        # Older clients may omit the newly added field on an update. That must
        # preserve the selected value instead of resetting it or rejecting the
        # request.
        product = views.upsert_product(
            {"name": "更新后的产品"},
            product_pk=product.pk,
        )
        self.assertEqual(product.product_attribute, "明星产品")

        with self.assertRaisesRegex(ValueError, "产品属性无效"):
            views.upsert_product(
                {"productAttribute": "无效产品属性"},
                product_pk=product.pk,
            )

        self.assertEqual(
            views.product_to_dict(product, field_permissions={"productAttribute": "readonly"})[
                "productAttribute"
            ],
            "明星产品",
        )
        self.assertNotIn(
            "productAttribute",
            views.product_to_dict(product, field_permissions={"productAttribute": "hidden"}),
        )
        self.assertEqual(
            views.product_list_to_dict(product, field_permissions={"productAttribute": "readonly"})[
                "productAttribute"
            ],
            "明星产品",
        )
        self.assertNotIn(
            "productAttribute",
            views.product_directory_to_dict(product, field_permissions={"productAttribute": "hidden"}),
        )

    def test_new_field_is_required_and_values_are_saved(self):
        product = self.product("P-COMMODITY-2")
        field = {
            "key": "length",
            "name": "长度",
            "options": [{"key": "1200", "label": "1.2m"}],
        }

        missing_value = self.create_commodity(product_ids=[product.pk], fields=[field])
        self.assertEqual(missing_value.status_code, 400)
        self.assertIn("必填", self.body(missing_value)["error"])

        saved = self.create_commodity(
            product_ids=[product.pk],
            fields=[field],
            values={str(product.pk): {"length": "1200"}},
        )
        self.assertEqual(saved.status_code, 201)
        item = self.body(saved)["item"]
        self.assertTrue(item["fields"][0]["required"])
        self.assertEqual(item["products"][0]["commodityValues"]["length"], "1200")

        detail = commodity_views.commodity_detail(
            self.request("get", f"/api/product-archive/commodities/{item['id']}/"),
            item["id"],
        )
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(self.body(detail)["item"]["products"][0]["commodityValueLabels"]["length"], "1.2m")

    def test_required_flag_cannot_be_disabled_by_client(self):
        product = self.product("P-COMMODITY-REQUIRED")
        field = {
            "key": "color",
            "name": "颜色",
            "required": False,
            "options": [{"key": "blue", "label": "蓝色"}],
        }

        missing_value = self.create_commodity(product_ids=[product.pk], fields=[field])
        self.assertEqual(missing_value.status_code, 400)
        self.assertIn("必填", self.body(missing_value)["error"])

        saved = self.create_commodity(
            product_ids=[product.pk],
            fields=[field],
            values={str(product.pk): {"color": "blue"}},
        )
        self.assertEqual(saved.status_code, 201)
        item = self.body(saved)["item"]
        self.assertTrue(item["fields"][0]["required"])
        self.assertTrue(
            ProductArchiveCommodityField.objects.get(pk=item["fields"][0]["id"]).required,
        )

    def test_revision_conflict_does_not_overwrite_commodity(self):
        created = self.create_commodity()
        item = self.body(created)["item"]
        stale = dict(item)
        stale.update({"shortName": "被拒绝", "name": "被拒绝", "revision": "stale-revision"})
        response = commodity_views.commodity_detail(
            self.request("put", f"/api/product-archive/commodities/{item['id']}/", stale),
            item["id"],
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(ProductArchiveCommodity.objects.get(pk=item["id"]).short_name, "商品A")

    def test_cross_commodity_field_is_rejected(self):
        product = self.product("P-COMMODITY-3")
        first_product = self.product("P-COMMODITY-FIELD-OWNER")
        first = self.create_commodity(
            product_ids=[first_product.pk],
            fields=[{
                "key": "color",
                "name": "颜色",
                "options": [{"key": "red", "label": "红"}],
            }],
            values={str(first_product.pk): {"color": "red"}},
        )
        self.assertEqual(first.status_code, 201)
        first_field = ProductArchiveCommodityField.objects.get(commodity_id=self.body(first)["item"]["id"])

        second_payload = {
            "shortName": "商品B",
            "name": "商品B名称",
            "productIds": [product.pk],
            "productValues": {str(product.pk): {str(first_field.pk): "red"}},
        }
        response = commodity_views.commodities(
            self.request("post", "/api/product-archive/commodities/", second_payload),
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("字段不存在", self.body(response)["error"])

    def test_enabled_field_requires_at_least_one_available_option(self):
        response = self.create_commodity(fields=[{
            "key": "length",
            "name": "长度",
            "options": [],
        }])
        self.assertEqual(response.status_code, 400)
        self.assertIn("至少需要一个可用选项", self.body(response)["error"])
        self.assertFalse(ProductArchiveCommodity.objects.exists())

    def test_commodity_option_can_be_renamed_without_changing_product_selection(self):
        product = self.product("P-COMMODITY-OPTION-RENAME")
        created = self.create_commodity(
            product_ids=[product.pk],
            fields=[{
                "key": "touch_specification",
                "name": "触控规格",
                "options": [{"key": "capacitive", "label": "电容"}],
            }],
            values={str(product.pk): {"touch_specification": "capacitive"}},
        )
        self.assertEqual(created.status_code, 201)
        commodity = self.body(created)["item"]
        field = commodity["fields"][0]
        option = field["options"][0]
        option["label"] = "电磁电容"

        saved = commodity_views.commodity_detail(
            self.request("put", f"/api/product-archive/commodities/{commodity['id']}/", {
                "revision": commodity["revision"],
                "shortName": commodity["shortName"],
                "name": commodity["name"],
                "status": commodity["status"],
                "commodityAttribute": commodity["commodityAttribute"],
                "fields": [field],
                "productIds": [product.pk],
                "representativeProductId": product.pk,
                "productValues": {
                    str(product.pk): {"touch_specification": "capacitive"},
                },
            }),
            commodity["id"],
        )

        self.assertEqual(saved.status_code, 200)
        saved_item = self.body(saved)["item"]
        self.assertEqual(saved_item["fields"][0]["options"][0]["id"], option["id"])
        self.assertEqual(saved_item["fields"][0]["options"][0]["key"], "capacitive")
        self.assertEqual(saved_item["fields"][0]["options"][0]["label"], "电磁电容")
        self.assertEqual(
            saved_item["products"][0]["commodityValueLabels"]["touch_specification"],
            "电磁电容",
        )
        self.assertEqual(
            ProductArchiveProductCommodityValue.objects.get(product=product).option_id,
            option["id"],
        )

    def test_removed_commodity_option_is_deleted_and_clears_product_values(self):
        product = self.product("P-COMMODITY-OPTION-DELETE")
        created = self.create_commodity(
            product_ids=[product.pk],
            fields=[{
                "key": "install",
                "name": "安装方式",
                "options": [
                    {"key": "rack", "label": "机架式安装"},
                    {"key": "wall", "label": "壁挂式安装"},
                ],
            }],
            values={str(product.pk): {"install": "rack"}},
        )
        self.assertEqual(created.status_code, 201)
        commodity = self.body(created)["item"]
        field = ProductArchiveCommodityField.objects.get(commodity_id=commodity["id"])
        removed = ProductArchiveCommodityOption.objects.get(field=field, key="rack")
        self.assertTrue(ProductArchiveProductCommodityValue.objects.filter(option=removed).exists())

        payload = {
            "revision": commodity["revision"],
            "shortName": commodity["shortName"],
            "name": commodity["name"],
            "fields": [{
                "id": field.pk,
                "key": field.key,
                "name": field.name,
                "options": [{"key": "wall", "label": "壁挂式安装"}],
            }],
        }
        saved = commodity_views.commodity_detail(
            self.request("put", f"/api/product-archive/commodities/{commodity['id']}/", payload),
            commodity["id"],
        )
        self.assertEqual(saved.status_code, 200)
        saved_item = self.body(saved)["item"]
        self.assertEqual([option["key"] for option in saved_item["fields"][0]["options"]], ["wall"])
        self.assertFalse(ProductArchiveCommodityOption.objects.filter(pk=removed.pk).exists())
        self.assertFalse(ProductArchiveProductCommodityValue.objects.filter(product=product, field=field).exists())

    def test_failed_save_rolls_back_commodity_option_removal(self):
        product = self.product("P-COMMODITY-OPTION-ROLLBACK")
        created = self.create_commodity(
            product_ids=[product.pk],
            fields=[{
                "key": "install",
                "name": "安装方式",
                "options": [
                    {"key": "rack", "label": "机架式安装"},
                    {"key": "wall", "label": "壁挂式安装"},
                ],
            }],
            values={str(product.pk): {"install": "rack"}},
        )
        self.assertEqual(created.status_code, 201)
        commodity = self.body(created)["item"]
        field = ProductArchiveCommodityField.objects.get(commodity_id=commodity["id"])
        removed = ProductArchiveCommodityOption.objects.get(field=field, key="rack")

        failed = commodity_views.commodity_detail(
            self.request("put", f"/api/product-archive/commodities/{commodity['id']}/", {
                "revision": commodity["revision"],
                "shortName": commodity["shortName"],
                "name": commodity["name"],
                "fields": [{
                    "id": field.pk,
                    "key": field.key,
                    "name": field.name,
                    "options": [{"key": "wall", "label": "壁挂式安装"}],
                }],
                "productIds": [product.pk],
                "productValues": {},
            }),
            commodity["id"],
        )
        self.assertEqual(failed.status_code, 400)
        self.assertTrue(ProductArchiveCommodityOption.objects.filter(pk=removed.pk).exists())
        self.assertTrue(
            ProductArchiveProductCommodityValue.objects.filter(
                product=product,
                field=field,
                option=removed,
            ).exists(),
        )

    def test_deleted_commodity_releases_product_for_another_commodity(self):
        product = self.product("P-COMMODITY-REBIND")
        created = self.create_commodity(product_ids=[product.pk])
        first = self.body(created)["item"]

        deleted = commodity_views.commodity_detail(
            self.request(
                "delete",
                f"/api/product-archive/commodities/{first['id']}/",
                {"revision": first["revision"]},
            ),
            first["id"],
        )
        self.assertEqual(deleted.status_code, 200)

        second = commodity_views.commodities(self.request(
            "post",
            "/api/product-archive/commodities/",
            {
                "shortName": "商品B",
                "name": "商品B名称",
                "productIds": [product.pk],
            },
        ))
        self.assertEqual(second.status_code, 201)
        active_binding = ProductArchiveCommodityProduct.objects.get(product=product, is_active=True)
        self.assertEqual(active_binding.commodity_id, self.body(second)["item"]["id"])

    def test_scoped_editor_preserves_out_of_scope_product_values(self):
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[
                {"id": "DOMAIN-A", "name": "Domain A", "children": []},
                {"id": "DOMAIN-B", "name": "Domain B", "children": []},
            ],
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="商品编辑",
            scopes={
                "employees": [{"id": "U-COMMODITY-EDITOR", "name": "商品编辑"}],
                "managedDomains": [{"id": "DOMAIN-A", "name": "Domain A"}],
            },
            field_permissions={"name": "edit", "commodityInfo": "edit"},
        )
        product_a = views.upsert_product({
            "id": "P-COMMODITY-A",
            "name": "产品A",
            "shortName": "产品A",
            "productDomain": "Domain A",
        })
        product_b = views.upsert_product({
            "id": "P-COMMODITY-B",
            "name": "产品B",
            "shortName": "产品B",
            "productDomain": "Domain B",
        })
        created = self.create_commodity(
            product_ids=[product_a.pk, product_b.pk],
            fields=[{
                "key": "length",
                "name": "长度",
                "options": [
                    {"key": "1200", "label": "1.2m"},
                    {"key": "1400", "label": "1.4m"},
                ],
            }],
            values={
                str(product_a.pk): {"length": "1200"},
                str(product_b.pk): {"length": "1200"},
            },
        )
        commodity_id = self.body(created)["item"]["id"]
        commodity = ProductArchiveCommodity.objects.get(pk=commodity_id)
        commodity.representative_product = product_b
        commodity.save(update_fields=["representative_product", "updated_at"])
        detail = commodity_views.commodity_detail(
            self.business_request("get", f"/api/product-archive/commodities/{commodity_id}/"),
            commodity_id,
        )
        self.assertEqual(detail.status_code, 200)
        visible = self.body(detail)["item"]
        self.assertEqual(visible["productIds"], [product_a.pk])
        self.assertIsNone(visible["representativeProductId"])
        self.assertTrue(visible["representativeProductRestricted"])

        saved = commodity_views.commodity_detail(
            self.business_request(
                "patch",
                f"/api/product-archive/commodities/{commodity_id}/",
                {
                    "revision": visible["revision"],
                    "productValues": {str(product_a.pk): {"length": "1400"}},
                },
            ),
            commodity_id,
        )
        self.assertEqual(saved.status_code, 200)
        saved_product = self.body(saved)["item"]["products"][0]
        self.assertEqual(saved_product["commodityValues"]["length"], "1400")
        product_a_payload = views.product_detail_to_dict(product_a)
        product_b_payload = views.product_detail_to_dict(product_b)
        self.assertEqual(product_a_payload["commodityValues"]["length"], "1400")
        self.assertEqual(product_b_payload["commodityValues"]["length"], "1200")
        commodity.refresh_from_db()
        self.assertEqual(commodity.representative_product_id, product_b.pk)

    def test_product_detail_can_change_values_but_not_commodity_owner(self):
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[{"id": "DOMAIN-A", "name": "Domain A", "children": []}],
        )
        product = views.upsert_product({
            "id": "P-COMMODITY-PRODUCT-EDIT",
            "name": "产品属性编辑",
            "shortName": "产品属性编辑",
            "productDomain": "Domain A",
        })
        created = self.create_commodity(
            product_ids=[product.pk],
            fields=[{
                "key": "color",
                "name": "颜色",
                "options": [
                    {"key": "red", "label": "红色"},
                    {"key": "blue", "label": "蓝色"},
                ],
            }],
            values={str(product.pk): {"color": "red"}},
        )
        first_commodity = self.body(created)["item"]
        detail = views.product_detail(
            self.request("get", f"/api/product-archive/products/{product.pk}/"),
            product.pk,
        )
        payload = self.body(detail)["item"]
        payload["commodityValues"] = {"color": "blue"}
        saved = views.product_detail(
            self.request("put", f"/api/product-archive/products/{product.pk}/", payload),
            product.pk,
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.body(saved)["item"]["commodityValues"]["color"], "blue")

        other = commodity_views.commodities(self.request(
            "post",
            "/api/product-archive/commodities/",
            {
                "shortName": "商品B",
                "name": "商品B名称",
                "productIds": [self.product("P-COMMODITY-OTHER-OWNER").pk],
            },
        ))
        current = self.body(saved)["item"]
        rejected = views.product_detail(
            self.request(
                "patch",
                f"/api/product-archive/products/{product.pk}/",
                {
                    "revision": current["revision"],
                    "commodityId": self.body(other)["item"]["id"],
                },
            ),
            product.pk,
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(
            ProductArchiveCommodityProduct.objects.get(product=product, is_active=True).commodity_id,
            first_commodity["id"],
        )

    def test_saving_commodity_does_not_unbind_recycled_product(self):
        product = self.product("P-COMMODITY-RECYCLED")
        created = self.create_commodity(product_ids=[product.pk])
        commodity = self.body(created)["item"]
        product.deleted_at = timezone.now()
        product.save(update_fields=["deleted_at", "updated_at"])

        commodity["name"] = "商品A更新"
        commodity["productIds"] = []
        commodity["productValues"] = {}
        saved = commodity_views.commodity_detail(
            self.request(
                "put",
                f"/api/product-archive/commodities/{commodity['id']}/",
                commodity,
            ),
            commodity["id"],
        )
        self.assertEqual(saved.status_code, 400)
        self.assertEqual(self.body(saved)["error"], "商品至少需要一个下属产品")
        self.assertTrue(ProductArchiveCommodityProduct.objects.filter(
            commodity_id=commodity["id"],
            product=product,
            is_active=True,
        ).exists())
        deleted = commodity_views.commodity_detail(
            self.request(
                "delete",
                f"/api/product-archive/commodities/{commodity['id']}/",
                {"revision": commodity["revision"]},
            ),
            commodity["id"],
        )
        self.assertEqual(deleted.status_code, 200)

    def test_scoped_editor_cannot_create_unbound_commodity(self):
        ProductArchiveCategoryTree.objects.create(
            key="default",
            items=[{"id": "DOMAIN-A", "name": "Domain A", "children": []}],
        )
        ProductArchiveFieldPermissionGroup.objects.create(
            name="空商品编辑",
            scopes={
                "employees": [{"id": "U-COMMODITY-EDITOR", "name": "商品编辑"}],
                "managedDomains": [{"id": "DOMAIN-A", "name": "Domain A"}],
            },
            field_permissions={"name": "edit", "commodityInfo": "edit"},
        )
        created = commodity_views.commodities(self.business_request(
            "post",
            "/api/product-archive/commodities/",
            {"shortName": "待绑定商品", "name": "待绑定商品名称", "productIds": []},
        ))
        self.assertEqual(created.status_code, 400)
        self.assertEqual(self.body(created)["error"], "商品至少需要一个下属产品")
        self.assertFalse(ProductArchiveCommodity.objects.exists())

    def test_commodity_list_uses_bounded_batch_queries(self):
        for index in range(3):
            product = self.product(f"P-COMMODITY-BATCH-{index}")
            response = commodity_views.commodities(self.request(
                "post",
                "/api/product-archive/commodities/",
                {
                    "shortName": f"商品{index}",
                    "name": f"批量商品{index}",
                    "fields": [{
                        "key": f"field-{index}",
                        "name": f"属性{index}",
                        "options": [{"key": "value", "label": "选项"}],
                    }],
                    "productIds": [product.pk],
                    "productValues": {str(product.pk): {f"field-{index}": "value"}},
                },
            ))
            self.assertEqual(response.status_code, 201)

        with self.assertNumQueries(5):
            response = commodity_views.commodities(self.request(
                "get",
                "/api/product-archive/commodities/",
            ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.body(response)["items"]), 3)
