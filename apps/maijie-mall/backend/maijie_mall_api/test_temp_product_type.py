import io
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from openpyxl import Workbook

from .models import Category, TempProduct
from .views_workflow import temp_product_batch_import, temp_products


class TempProductTypeTests(TestCase):
    def request(self, method, path, data=None, *, upload=False):
        factory = RequestFactory()
        request = getattr(factory, method)(path, data=data) if upload or method == "get" else getattr(factory, method)(
            path, data=json.dumps(data or {}), content_type="application/json",
        )
        request.auth_user_id = "temp-type-test"
        request.auth_user_name = "临时产品类型测试"
        request.auth_can_use_system_admin = True
        return request

    def test_type_roundtrip_search_partial_update_and_clear_without_category(self):
        category_count = Category.objects.count()
        response = temp_products(self.request("post", "/temp-products", {
            "name": "进口配件", "product_type": " 外贸产品 ",
        }))
        self.assertEqual(response.status_code, 201)
        item = TempProduct.objects.get(pk=json.loads(response.content)["data"]["id"])
        self.assertEqual(item.product_type, "外贸产品")
        self.assertFalse(item.converted)
        self.assertIsNone(item.target_category_id)
        response = temp_products(self.request("get", "/temp-products", {"keyword": "外贸产品", "page": 1}))
        rows = json.loads(response.content)["data"]["items"]
        self.assertEqual([row["id"] for row in rows], [item.pk])
        response = temp_products(self.request("put", "/temp-products", {"name": "进口配件更新"}), product_id=item.pk)
        self.assertEqual(json.loads(response.content)["data"]["product_type"], "外贸产品")
        response = temp_products(self.request("put", "/temp-products", {"product_type": ""}), product_id=item.pk)
        self.assertEqual(json.loads(response.content)["data"]["product_type"], "")
        self.assertEqual(Category.objects.count(), category_count)

    def test_invalid_type_is_rejected_without_creating_product(self):
        for value in [[], {}, 123, "型" * 201]:
            with self.subTest(value=value):
                response = temp_products(self.request("post", "/temp-products", {"name": "配件", "product_type": value}))
                self.assertEqual(response.status_code, 422)
        self.assertEqual(TempProduct.objects.count(), 0)

    def test_batch_import_accepts_product_attribute_header_and_blank_old_templates(self):
        book = Workbook()
        sheet = book.active
        sheet.append(["设备名称", "产品属性"])
        sheet.append(["配件", "加工业务（优学-加工）"])
        sheet.append(["未填写类型的配件", None])
        stream = io.BytesIO()
        book.save(stream)
        upload = SimpleUploadedFile("临时产品.xlsx", stream.getvalue())
        response = temp_product_batch_import(self.request("post", "/temp-products/batch-import", {"file": upload}, upload=True))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(TempProduct.objects.get(name="配件").product_type, "加工业务（优学-加工）")
        self.assertEqual(TempProduct.objects.get(name="未填写类型的配件").product_type, "")
