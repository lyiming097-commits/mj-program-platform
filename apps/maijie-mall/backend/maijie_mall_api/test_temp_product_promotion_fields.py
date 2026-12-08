import json
from decimal import Decimal

from django.test import RequestFactory, TestCase

from .models import Category, Product, TempProduct
from .views_workflow import temp_products


class TempProductPromotionFieldTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.root = Category.objects.create(
            name="自制设备",
            source_origin="product_archive",
            status="active",
        )
        self.middle = Category.objects.create(
            name="智能讲台系列产品",
            parent=self.root,
            source_origin="product_archive",
            status="active",
        )
        self.leaf = Category.objects.create(
            name="讲台系列产品",
            parent=self.middle,
            source_origin="product_archive",
            status="active",
        )
        self.optional_a = Product.objects.create(
            product_archive_id=81001,
            name="电动双屏支架",
            full_name="智能讲台电动双屏支架",
            model="MJ-ZJ-02",
            category=self.leaf,
            status="active",
        )
        self.optional_b = Product.objects.create(
            product_archive_id=81002,
            name="无线麦克风",
            full_name="智能讲台无线麦克风",
            model="MJ-MIC-01",
            category=self.leaf,
            status="active",
        )

    def request(self, method, path, payload=None):
        request_method = getattr(self.factory, method.lower())
        request = request_method(
            path,
            data=json.dumps(payload or {}),
            content_type="application/json",
        )
        request.auth_user_id = "temp-product-field-user"
        request.auth_user_name = "临时产品录入人"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    @staticmethod
    def response_json(response):
        return json.loads(response.content.decode("utf-8"))

    def required_payload(self, **overrides):
        payload = {
            "name": "智能讲台",
            "full_name": "迈杰多媒体智能讲台",
            "model": "MJ-JT-01",
            "brand": "迈杰",
            "unit": "台",
            "lifecycle": "新产品",
            "target_category_id": self.leaf.id,
            "kingdee_code": "KD-TEMP-TEST",
            "archive_parameters": [{"scheme": "方案参数", "tender": "招标参数", "bid": "投标参数"}],
            "package_size": {"length": "100", "width": "80", "height": "50"},
            "gross_weight": "20.5",
        }
        payload.update(overrides)
        return payload

    def create_temp_product(self, payload=None):
        response = temp_products(
            self.request("post", "/temp-products", payload or self.required_payload()),
        )
        self.assertEqual(response.status_code, 201, self.response_json(response))
        return response

    def test_draft_normalizes_measurements_and_returns_optional_product_projection(self):
        response = self.create_temp_product(self.required_payload(
            package_size={
                "length": "100.123456",
                "width": 80,
                "height": "50.000000",
                "volumeM3": "999",
            },
            gross_weight="12.345600",
            optional_product_archive_ids=[81001, "81001", 81002],
        ))

        data = self.response_json(response)["data"]
        item = TempProduct.objects.get(pk=data["id"])
        self.assertEqual(item.package_size, {
            "length": "100.123456",
            "width": "80",
            "height": "50",
            "volumeM3": "0.41",
        })
        self.assertEqual(item.gross_weight, Decimal("12.345600"))
        self.assertEqual(item.optional_product_archive_ids, [81001, 81002])
        self.assertEqual(data["optional_product_archive_ids"], [81001, 81002])
        self.assertEqual(data["optional_products"], [
            {
                "id": 81001,
                "name": "电动双屏支架",
                "short_name": "电动双屏支架",
                "full_name": "智能讲台电动双屏支架",
                "model": "MJ-ZJ-02",
            },
            {
                "id": 81002,
                "name": "无线麦克风",
                "short_name": "无线麦克风",
                "full_name": "智能讲台无线麦克风",
                "model": "MJ-MIC-01",
            },
        ])

    def test_draft_allows_empty_new_fields(self):
        response = self.create_temp_product({"name": "只有简称的草稿"})

        data = self.response_json(response)["data"]
        self.assertEqual(data["package_size"], {
            "length": "",
            "width": "",
            "height": "",
            "volumeM3": "",
        })
        self.assertIsNone(data["gross_weight"])
        self.assertEqual(data["optional_product_archive_ids"], [])
        self.assertEqual(data["optional_products"], [])

    def test_measurements_reject_negative_invalid_and_overprecision_values(self):
        cases = [
            ({"package_size": {"length": "-1"}}, "包装长度不能小于0"),
            ({"package_size": {"width": "1.1234567"}}, "包装宽度最多保留6位小数"),
            ({"gross_weight": "not-a-number"}, "产品毛重必须是有效数字"),
            ({"gross_weight": "1.1234567"}, "产品毛重最多保留6位小数"),
        ]
        for fields, message in cases:
            with self.subTest(fields=fields):
                response = temp_products(
                    self.request("post", "/temp-products", {"name": "校验草稿", **fields}),
                )
                self.assertEqual(response.status_code, 422)
                self.assertIn(message, self.response_json(response)["message"])

    def test_optional_products_must_be_synced_non_deleted_archive_products(self):
        deleted = Product.objects.create(
            product_archive_id=81003,
            name="已删除附件",
            category=self.leaf,
            status="inactive",
            is_deleted=True,
        )
        cases = [
            ([999999], "未同步或已删除"),
            ([deleted.product_archive_id], "未同步或已删除"),
            ([True], "必须是正整数"),
            (list(range(1, 202)), "最多选择200个产品"),
        ]
        for values, message in cases:
            with self.subTest(values=values[:3]):
                response = temp_products(
                    self.request("post", "/temp-products", {
                        "name": "选配件校验草稿",
                        "optional_product_archive_ids": values,
                    }),
                )
                self.assertEqual(response.status_code, 422)
                self.assertIn(message, self.response_json(response)["message"])

    def test_inactive_but_non_deleted_archive_product_can_be_selected(self):
        inactive = Product.objects.create(
            product_archive_id=81004,
            name="已淘汰但仍可选配的附件",
            category=self.leaf,
            status="inactive",
            is_deleted=False,
        )

        response = self.create_temp_product({
            "name": "选配件草稿",
            "optional_product_archive_ids": [inactive.product_archive_id],
        })

        self.assertEqual(
            self.response_json(response)["data"]["optional_product_archive_ids"],
            [inactive.product_archive_id],
        )

    def test_conversion_submit_uses_archive_required_fields_not_mall_commerce_fields(self):
        created = self.create_temp_product(self.required_payload(
            kingdee_code="KD-TEMP-100",
            archive_parameters=[{
                "id": "TEMP-PARAM-1",
                "scheme": "方案参数",
                "tender": "招标参数",
                "bid": "投标参数",
            }],
            package_size={"length": "100", "width": "80", "height": "50"},
            gross_weight="20.5",
            optional_product_archive_ids=[81002],
        ))
        temp_product_id = self.response_json(created)["data"]["id"]

        submitted = temp_products(
            self.request(
                "post",
                f"/temp-products/{temp_product_id}/conversion-request",
                {"note": "请审核并原子录入产品及参数"},
            ),
            product_id=temp_product_id,
            action="conversion-request",
        )

        self.assertEqual(submitted.status_code, 200, self.response_json(submitted))
        conversion = TempProduct.objects.get(pk=temp_product_id).conversion_requests.get()
        snapshot = conversion.snapshot
        self.assertEqual(snapshot["schemaVersion"], 2)
        self.assertEqual(snapshot["product"]["kingdeeCode"], "KD-TEMP-100")
        self.assertEqual(snapshot["product"]["packageSize"], {
            "length": "100",
            "width": "80",
            "height": "50",
            "volumeM3": "0.4",
        })
        self.assertEqual(snapshot["product"]["grossWeight"], "20.5")
        self.assertEqual(snapshot["product"]["optionalProductIds"], [81002])
        self.assertEqual(snapshot["product"]["archiveParameters"], [{
            "id": "TEMP-PARAM-1",
            "scheme": "方案参数",
            "tender": "招标参数",
            "bid": "投标参数",
        }])
        self.assertIsNone(snapshot["product"]["guidePrice"])
        self.assertIsNone(snapshot["product"]["costPrice"])
        self.assertEqual(snapshot["media"], [])
        self.assertIsNone(snapshot["classification"]["targetMallCatalog"]["mallCatalogId"])

    def test_conversion_submit_rejects_missing_archive_required_fields_and_incomplete_path(self):
        item = TempProduct.objects.create(
            name="只有简称",
            unit="",
            target_category=self.middle,
        )

        response = temp_products(
            self.request("post", f"/temp-products/{item.id}/conversion-request", {}),
            product_id=item.id,
            action="conversion-request",
        )

        self.assertEqual(response.status_code, 422)
        message = self.response_json(response)["message"]
        for label in ("产品名称", "品牌", "规格型号", "单位", "生命周期", "完整三级分类"):
            self.assertIn(label, message)
        for removed_requirement in ("目标商城类目", "指导价", "成本价", "商品图片", "产品参数"):
            self.assertNotIn(removed_requirement, message)

    def test_conversion_submit_revalidates_optional_product_existence(self):
        created = self.create_temp_product(self.required_payload(
            optional_product_archive_ids=[81001],
        ))
        temp_product_id = self.response_json(created)["data"]["id"]
        self.optional_a.is_deleted = True
        self.optional_a.save(update_fields=["is_deleted", "updated_at"])

        response = temp_products(
            self.request("post", f"/temp-products/{temp_product_id}/conversion-request", {}),
            product_id=temp_product_id,
            action="conversion-request",
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            self.response_json(response)["code"],
            "OPTIONAL_PRODUCT_ARCHIVE_IDS_NOT_FOUND",
        )

    def test_conversion_submit_rejects_lifecycle_outside_product_archive_options(self):
        created = self.create_temp_product(self.required_payload(lifecycle="自定义生命周期"))
        temp_product_id = self.response_json(created)["data"]["id"]

        response = temp_products(
            self.request("post", f"/temp-products/{temp_product_id}/conversion-request", {}),
            product_id=temp_product_id,
            action="conversion-request",
        )

        self.assertEqual(response.status_code, 422)
        payload = self.response_json(response)
        self.assertEqual(payload["code"], "INVALID_LIFECYCLE")
        self.assertIn("成熟产品", payload["message"])
