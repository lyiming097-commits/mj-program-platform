import io
import json

from django.test import RequestFactory, TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from .models import TempProduct
from .views_workflow import (
    TEMP_PRODUCT_BATCH_IMPORT_HEADERS,
    temp_product_batch_import,
    temp_product_import_template,
)


class TempProductBatchImportTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user_id = "temp-product-batch-user"

    def _request(self, method, path, *, body=None, upload=None):
        if upload is not None:
            request = self.factory.post(path, {"file": upload})
        elif method.lower() == "get":
            request = self.factory.get(path)
        else:
            request = getattr(self.factory, method.lower())(path, data=json.dumps(body or {}), content_type="application/json")
        request.auth_user_id = self.user_id
        request.auth_user_name = "批量录入用户"
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    @staticmethod
    def _workbook_bytes(rows):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "临时商品"
        sheet.append(["临时商品批量新增"])
        sheet.append(["说明"])
        sheet.append(list(TEMP_PRODUCT_BATCH_IMPORT_HEADERS))
        for row in rows:
            sheet.append(row)
        stream = io.BytesIO()
        workbook.save(stream)
        return stream.getvalue()

    def test_template_has_the_requested_columns_in_order(self):
        response = temp_product_import_template(self._request("get", "/temp-products/import-template"))
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content), data_only=True)
        sheet = workbook["临时商品"]
        self.assertEqual(
            [sheet.cell(row=2, column=index).value for index in range(1, len(TEMP_PRODUCT_BATCH_IMPORT_HEADERS) + 1)],
            list(TEMP_PRODUCT_BATCH_IMPORT_HEADERS),
        )
        image_column = TEMP_PRODUCT_BATCH_IMPORT_HEADERS.index("图片") + 1
        image_comment = sheet.cell(row=2, column=image_column).comment
        self.assertIsNotNone(image_comment)
        self.assertIn("粘贴或插入图片", image_comment.text)
        self.assertNotIn("图片地址", image_comment.text)
        self.assertNotIn("数量", TEMP_PRODUCT_BATCH_IMPORT_HEADERS)
        self.assertNotIn("报价总价", TEMP_PRODUCT_BATCH_IMPORT_HEADERS)

    def test_import_maps_short_name_cost_and_guide_price(self):
        content = self._workbook_bytes([
            ["互动黑板", "1.尺寸：86英寸\n2.触控：红外", "台", "迈杰", 1200, 1800, "https://example.test/board.png", "MJ-B-86"],
            ["空参数商品", None, None, None, None, None, None, None],
        ])
        upload = SimpleUploadedFile("临时商品.xlsx", content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response = temp_product_batch_import(self._request("post", "/temp-products/batch-import", upload=upload))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TempProduct.objects.count(), 2)
        item = TempProduct.objects.get(name="互动黑板")
        self.assertEqual(str(item.cost_price), "1200.00")
        self.assertEqual(str(item.guide_price), "1800.00")
        self.assertEqual(item.full_name, "")
        self.assertEqual(item.model, "MJ-B-86")
        self.assertEqual(json.loads(item.image_url), ["https://example.test/board.png"])
        self.assertEqual(item.archive_parameters[0]["scheme"], "尺寸：86英寸")

    def test_missing_name_is_reported_without_blocking_other_rows(self):
        content = self._workbook_bytes([
            [None, "参数已填写但缺少名称", None, None, None, None, None, None],
            ["有效商品", None, None, None, None, None, None, None],
        ])
        upload = SimpleUploadedFile("临时商品.xlsx", content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response = temp_product_batch_import(self._request("post", "/temp-products/batch-import", upload=upload))
        data = json.loads(response.content.decode("utf-8"))["data"]
        self.assertEqual(data["created_count"], 1)
        self.assertEqual(data["failed_count"], 1)
        self.assertEqual(data["failed"][0]["reason"], "设备名称不能为空")
