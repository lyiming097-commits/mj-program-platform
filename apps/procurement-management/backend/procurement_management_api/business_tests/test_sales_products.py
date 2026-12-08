from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4
from ..bom.calculation_services import _find_product_bom
from ..bom.product_archive_client import ProductArchiveSnapshot
from ..demands.models import DemandDocument
from ..product_sync.models import ProductSyncBinding
from ..product_sync.writer import apply_products
from ..shared.errors import DomainError
from ..warehouse_sync.summary_reader import read_summary
from .base import ProcurementTests, configure_category_purchaser
from .test_product_sync import product
from .commerce_fixtures import CommerceSalesFixtures
from ..commerce_bridge.protocol import BridgeError
from ..commerce_bridge.intake import apply_release
from ..development_data.commerce import release_fixture


class SalesProductsTests(CommerceSalesFixtures, ProcurementTests):
    def source(self, **values):
        apply_products([product(**values)])
        binding=ProductSyncBinding.objects.get(pk=1)
        self.item=binding.item
        configure_category_purchaser(self.item.series, "buyer")
        return binding

    def matched(self, binding, **overrides):
        payload=self.payload()
        line=payload["lines"][0]
        line.update(sourceProductId=binding.pk,sourceProductRevision=binding.observed_revision)
        final={k:line[k] for k in ("itemCode","itemName","unit","quantity")}
        line["matchConfirmation"]={"sourceProductRevision":binding.observed_revision,"original":deepcopy(final),"final":deepcopy(final),"explicitSelection":True}
        line.update(overrides)
        return payload

    def test_product_directory_contract_uses_real_archive_field_names(self):
        from ..bom.management_queries import _product_summary
        row={"id":51,"kingdeeCode":"","label":"多功能电子讲台","product_model":"ELCP-C","product_brand":"迈杰","quantity_unit":"台","abbr":"讲台","product_domain":"自制设备"}
        result=_product_summary(row,{"bom":{"revision":"r1","treeRows":[],"nodeCount":1}})
        self.assertEqual((result["productName"],result["model"],result["unit"],result["brand"],result["bomName"]),("多功能电子讲台","ELCP-C","台","迈杰","多功能电子讲台"))

    def test_readonly_settings_include_bought_products_and_independent_sync_issues(self):
        row=product();row["categoryPath"][0]["name"]="合作设备"
        binding=self.source(**row)
        apply_products([product(2,unit="")])
        settings=self.api("get","settings/global")
        catalog=settings["catalog"]
        self.assertTrue(any(p["id"]==str(binding.catalog_product_id) for p in catalog["products"]))
        item=next(p for p in catalog["items"] if p["id"]==str(binding.item_id))
        self.assertNotIn("processEligible", item)
        self.assertEqual(item["product"]["sourceProductId"],1)
        self.assertEqual(catalog["productSync"]["counts"],{"ready":1,"blocked":1})
        self.assertEqual(catalog["productSync"]["issues"][0]["sourceProductId"],2)

    def test_blank_product_snapshots_idempotency_id_bom_and_warehouse_guard(self):
        binding=self.source(code="")
        payload=self.matched(binding,model="定制型号（升降）",note="原单业务说明")
        ident=uuid4();result=self.create_source(payload,submission_id=ident)
        self.assertEqual(self.create_source(payload,submission_id=ident)["item"]["taskId"],result["item"]["taskId"])
        task=self.task(result["item"]["taskId"])
        self.assertEqual(task["products"][0]["sourceProductId"],1)
        self.assertEqual(task["products"][0]["itemCode"],"")
        self.assertEqual(task["products"][0]["model"],"定制型号（升降）")
        doc=DemandDocument.objects.get();snapshot=doc.task_links.get().task.products.get().source_product_snapshot
        self.assertEqual(snapshot["commerceConfirmation"]["confirmedByUserId"],"manager")
        self.assertEqual(snapshot["original"]["itemCode"],"")
        with patch('procurement_management_api.bom.calculation_services.ProductArchiveClient') as client:
            client.return_value.get_boms.return_value=ProductArchiveSnapshot({"items":[{"product":{"id":1,"kingdeeCode":"","name":"产品"},"bom":{"revision":"r1","treeRows":[]}}]},"fresh")
            self.assertEqual(_find_product_bom(self.item,1)["productArchiveId"],1)
            client.return_value.get_boms.assert_called_once_with(product_ids=[1],fresh_only=True)
        with patch('procurement_management_api.warehouse_sync.summary_reader.WarehouseClient') as client:
            with self.assertRaises(DomainError) as error:read_summary([self.item.pk])
            self.assertEqual(error.exception.code,"WAREHOUSE_ITEM_CODE_REQUIRED");client.return_value.page.assert_not_called()

    def test_commerce_keeps_obsolete_product_and_unit_confirmation_rules(self):
        binding=self.source(active=False,lifecycle="淘汰产品",unit="台")
        payload=self.matched(binding);confirm=payload["lines"][0]["matchConfirmation"]
        confirm["original"].update(itemName="原单旧名",unit="套")
        with self.assertRaises(BridgeError):
            self.create_source(payload)
        confirm["differencesConfirmed"]=True
        with self.assertRaises(BridgeError) as caught:
            self.create_source(payload)
        self.assertEqual(caught.exception.code,"UNIT_CONFLICT")
        confirm["quantityConfirmed"]=True
        with self.assertRaises(BridgeError) as caught:
            self.create_source(payload)
        self.assertEqual(caught.exception.code,"OBSOLETE_PRODUCT_CONFIRMATION_REQUIRED")
        confirm["obsoleteConfirmed"]=True
        changed=deepcopy(payload);changed["lines"][0]["quantity"]="9"
        with self.assertRaises(BridgeError) as caught:
            self.create_source(changed)
        self.assertEqual(caught.exception.code,"PRODUCT_CHANGED")
        self.create_source(payload)
        apply_products([product(active=False,lifecycle="淘汰产品",unit="台",name="新名称")])
        with self.assertRaises(BridgeError):
            self.create_source(payload)

    def test_deleted_product_cannot_be_imported_by_commerce(self):
        binding=self.source();release=release_fixture(self.ctx(),self.matched(binding))
        apply_products([product(deleted=True)])
        with self.assertRaises(BridgeError) as caught:
            apply_release(release)
        self.assertEqual(caught.exception.code,"PRODUCT_MAPPING_REQUIRED")
        self.assertFalse(DemandDocument.objects.exists())

    def test_shared_material_product_projection_search_and_standard_snapshot(self):
        from ..material_sync.writer import apply_materials
        from .test_material_sync import material
        apply_materials([material(materialCode="P-1",materialName="物料名称",materialSpec="物料型号",materialCategory="组件",supplyType="自制")])
        binding=self.source(name="产品标准名称",brand="产品品牌")
        catalog=self.api("get","catalogs/items",{"salesProducts":"true","q":"产品品牌"})
        self.assertEqual(catalog["total"],1)
        self.assertEqual(catalog["capabilities"]["salesProductCatalog"],1)
        self.assertEqual(catalog["items"][0]["name"],"物料名称")
        self.assertEqual(catalog["items"][0]["product"]["name"],"产品标准名称")
        payload=self.matched(binding);payload["lines"][0]["itemName"]="产品标准名称"
        payload["lines"][0]["matchConfirmation"]["original"]["itemName"]="产品标准名称"
        payload["lines"][0]["matchConfirmation"]["final"]["itemName"]="产品标准名称"
        result=self.create_source(payload)
        task=self.task(result["item"]["taskId"])
        self.assertEqual(task["products"][0]["itemName"],"产品标准名称")
        self.assertEqual(task["products"][0]["supply"],"make")
        self.assertEqual(task["products"][0]["seriesId"],str(binding.item.series_id))

    def test_engineering_intake_requires_choice_and_freezes_for_receipt(self):
        row=product();row["categoryPath"][0]["name"]="配套工程"
        binding=self.source(**row)
        result=self.create_source(self.matched(binding));task=self.task(result["item"]["taskId"])
        self.assertEqual(task["products"][0]["supply"],"pending")
        self.assertEqual(task["intakeSeries"][0]["defaultPurchaserUserId"], "")
        self.assertEqual(task["intakeSeries"][0]["issues"], [])
        command={"operationId":str(uuid4()),"expectedVersion":task["version"],"sourceSignature":task["sourceSignature"],"decision":"approve","ownerUserId":"buyer","assignments":[{"productId":task["products"][0]["id"],"purchaserUserId":"buyer"}]}
        self.assertEqual(self.api("post",f"tasks/{task['id']}/review",command,status=400)["code"],"PRODUCT_SUPPLY_REQUIRED")
        command["assignments"][0]["supply"]="outsource"
        approved=self.api("post",f"tasks/{task['id']}/review",command)["item"]
        self.assertEqual(approved["products"][0]["supply"],"outsource")
        self.assertEqual(approved["reviews"][-1]["assignmentSnapshot"][0]["supply"],"outsource")
        received=self.api("post",f"tasks/{task['id']}/receive",{"operationId":str(uuid4()),"expectedVersion":approved["version"],"sourceSignature":approved["sourceSignature"],"confirmedDeliveryDate":"2026-11-30"},user="buyer")["item"]
        self.assertEqual(received["products"][0]["supply"],"outsource")
