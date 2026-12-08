import json
from decimal import Decimal

from django.test import TestCase

from . import views
from .models import ProductArchiveBaseBomMaterial, ProductArchiveProduct, ProductArchiveStandardBom, ProductArchiveStandardBomNode
from .test_support import AdminRequestFactory, set_business_identity


class BomMaterialTimingTests(TestCase):
    def setUp(self):
        self.factory = AdminRequestFactory()
        self.material = ProductArchiveBaseBomMaterial.objects.create(material_code="TIMING-1", material_name="加工件")
        self.path = f"/api/product-archive/base-bom/{self.material.pk}/"

    def patch(self, payload, *, readonly=False):
        self.material.refresh_from_db()
        request = self.factory.patch(self.path, data=json.dumps({"revision": views.item_revision(self.material), **payload}), content_type="application/json")
        if readonly:
            set_business_identity(request, "U-NO-BOM-EDIT")
        return views.base_bom_material_detail(request, self.material.pk)

    def test_save_reload_partial_update_clear_and_zero(self):
        response = self.patch({"partCycleDays": "2.5", "processingTimeHours": "0.125"})
        self.assertEqual(response.status_code, 200)
        self.material.refresh_from_db()
        self.assertEqual(self.material.part_cycle_days, Decimal("2.5"))
        self.assertEqual(self.material.processing_time_hours, Decimal("0.125"))
        self.assertEqual(self.patch({"remark": "保留周期"}).status_code, 200)
        detail = views.base_bom_material_detail(self.factory.get(self.path), self.material.pk)
        item = json.loads(detail.content)["item"]
        self.assertEqual((item["partCycleDays"], item["processingTimeHours"]), ("2.5", "0.125"))
        listing = json.loads(views.base_bom_materials(self.factory.get('/api/product-archive/base-bom/')).content)
        self.assertTrue(listing['materialTimingFieldsSupported'])
        self.assertEqual(listing['items'][0]['partCycleDays'], '2.5')
        self.assertEqual(self.patch({"partCycleDays": "", "processingTimeHours": 0}).status_code, 200)
        self.material.refresh_from_db()
        self.assertIsNone(self.material.part_cycle_days)
        self.assertEqual(self.material.processing_time_hours, Decimal("0"))
        self.assertEqual(self.patch({"processingTimeHours": None}).status_code, 200)
        self.material.refresh_from_db()
        self.assertIsNone(self.material.processing_time_hours)

    def test_invalid_values_do_not_save_other_changes(self):
        for field in ("partCycleDays", "processingTimeHours"):
            for value in ("-1", "NaN", "Infinity", "abc", "0.1234567", "1000000000000"):
                with self.subTest(field=field, value=value):
                    response = self.patch({field: value, "remark": "不能保存"})
                    self.assertEqual(response.status_code, 400)
                    self.material.refresh_from_db()
                    self.assertEqual(self.material.remark, "")
                    self.assertIsNone(self.material.part_cycle_days)
                    self.assertIsNone(self.material.processing_time_hours)

    def test_permissions_and_stale_revision_still_apply(self):
        self.assertEqual(self.patch({"partCycleDays": "3"}, readonly=True).status_code, 403)
        self.assertEqual(self.patch({"processingTimeHours": "2", "revision": "stale"}).status_code, 409)
        self.material.refresh_from_db()
        self.assertIsNone(self.material.part_cycle_days)
        self.assertIsNone(self.material.processing_time_hours)

    def test_create_and_bom_node_display(self):
        request = self.factory.post('/api/product-archive/base-bom/', data=json.dumps({
            'materialCode':'TIMING-NEW', 'materialName':'新增加工件', 'partCycleDays':'0', 'processingTimeHours':'1.75',
        }), content_type='application/json')
        response=views.base_bom_materials(request)
        self.assertEqual(response.status_code, 201)
        item=json.loads(response.content)['item']
        self.assertEqual(item['partCycleDays'],'0')
        product=ProductArchiveProduct.objects.create(kingdee_code='TIMING-P',name='测试产品')
        bom=ProductArchiveStandardBom.objects.create(product=product)
        node=ProductArchiveStandardBomNode.objects.create(bom=bom,material_id=item['id'])
        payload=views.standard_bom_node_base_payload(node)
        self.assertEqual(payload['processingTimeHours'],'1.75')
        self.assertEqual(payload['partCycleDays'],'0')
