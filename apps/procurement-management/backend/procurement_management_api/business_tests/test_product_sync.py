from copy import deepcopy
from datetime import timedelta
from unittest.mock import Mock, patch
from django.db import DatabaseError, IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from ..catalogs.models import Item, ProductSeries
from ..material_sync.writer import apply_materials
from ..material_sync.models import MaterialSyncBinding, MaterialSyncState
from ..product_sync.models import ProductSyncBinding, ProductSyncState
from ..product_sync.writer import apply_products
from ..product_sync.runner import run_sync
from ..bom.product_archive_client import ProductArchiveClientError
from .test_material_sync import material, page


def product(ident=1, **values):
    return {"id": ident, "updatedAt": timezone.now().isoformat(), "revision": str(timezone.now().timestamp()).ljust(64,"0"),
            "code": f"P-{ident}", "name":"产品", "shortName":"", "model":"型号", "brand":"品牌", "unit":"件",
            "active":True, "deleted":False, "status":"", "lifecycle":"成熟产品",
            "categoryPath":[{"id":1,"name":"自制设备","level":1},{"id":2,"name":"讲台","level":2},{"id":3,"name":"电子讲台","level":3}], **values}


class ProductWriterTests(TestCase):
    def test_unchanged_source_reconciles_level_two_without_copying_assignment(self):
        from ..settings.models import GlobalProcurementSettings
        row = product()
        apply_products([row])
        binding = ProductSyncBinding.objects.get(pk=1)
        item_id, catalog_id = binding.item_id, binding.catalog_product_id
        old = ProductSeries.objects.create(source_category_id=2, source_category_level=2,
            code="PA-CATEGORY-2", name="讲台", created_by_user_id="test")
        binding.item.__class__.objects.filter(pk=item_id).update(series=old)
        binding.catalog_product.__class__.objects.filter(pk=catalog_id).update(series=old)
        assignment = {"seriesId": str(old.pk), "userId": "buyer"}
        GlobalProcurementSettings.objects.update_or_create(key="global", defaults={"data": {"productRules": {"seriesPurchasers": [assignment]}}, "created_by_user_id": "test"})
        self.assertEqual(apply_products([row])["updated"], 1)
        binding.refresh_from_db()
        self.assertEqual((binding.item_id, binding.catalog_product_id), (item_id, catalog_id))
        self.assertEqual(binding.item.series.source_category_id, 3)
        self.assertEqual(binding.item.series.source_category_level, 3)
        self.assertEqual(GlobalProcurementSettings.objects.get(key="global").data["productRules"]["seriesPurchasers"], [assignment])
        self.assertEqual(apply_products([row])["unchanged"], 1)

    def test_missing_third_level_keeps_product_selectable_without_inventing_category(self):
        row = product()
        row["categoryPath"] = row["categoryPath"][:2]
        self.assertEqual(apply_products([row])["created"], 1)
        binding = ProductSyncBinding.objects.get(pk=1)
        self.assertEqual(binding.status, "ready")
        self.assertIsNotNone(binding.item_id)
        self.assertIsNone(binding.item.series_id)
        self.assertFalse(ProductSeries.objects.exists())
        self.assertEqual(apply_products([row])["unchanged"], 1)

    def test_sibling_third_level_categories_have_separate_stable_series(self):
        first, second = product(1), product(2)
        second["categoryPath"][2] = {"id": 4, "name": "电子讲台", "level": 3}
        apply_products([first, second])
        self.assertNotEqual(ProductSyncBinding.objects.get(pk=1).item.series_id, ProductSyncBinding.objects.get(pk=2).item.series_id)
        self.assertEqual(set(ProductSeries.objects.values_list("source_category_id", flat=True)), {3, 4})

    def test_multiple_blank_codes_stable_ids_and_fill_code(self):
        rows = [product(1,code=""), product(2,code="")]
        self.assertEqual(apply_products(rows)["created"], 2)
        one, two = ProductSyncBinding.objects.get(pk=1), ProductSyncBinding.objects.get(pk=2)
        self.assertNotEqual(one.item_id, two.item_id)
        self.assertEqual(apply_products(rows)["unchanged"],2)
        apply_products([product(1,code="NEW")])
        one.refresh_from_db()
        self.assertEqual(one.item.code,"NEW")
        self.assertEqual(one.item_id, Item.objects.get(source_product_id=1).pk)
        self.assertEqual(one.item.default_supply, "make")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Item.objects.create(code="", name="非法空码", unit="件", kind="finished",default_supply="buy",created_by_user_id="test")

    def test_blank_identity_cannot_reference_a_nonexistent_product_binding(self):
        from django.db import connection
        with self.assertRaises(IntegrityError), transaction.atomic():
            Item.objects.create(source_product_id=9999, code="", name="悬空产品", unit="件", kind="finished",default_supply="buy",created_by_user_id="test")
            connection.check_constraints()

    def test_shared_material_ownership_and_obsolete_delete_restore(self):
        apply_materials([material(materialCode="P-1",materialName="BOM标准名",materialSpec="BOM规格",materialCategory="组件",supplyType="自制")])
        original=MaterialSyncBinding.objects.get(pk=1).item
        row=product(active=False,lifecycle="淘汰产品")
        apply_products([row]);binding=ProductSyncBinding.objects.get(pk=1)
        self.assertEqual(binding.item_id,original.pk)
        original.refresh_from_db()
        self.assertEqual((original.name,original.model,original.kind,original.default_supply,original.enabled),("BOM标准名","BOM规格","semi_finished","make",True))
        apply_products([product(deleted=True)])
        original.refresh_from_db();self.assertTrue(original.enabled)
        self.assertFalse(binding.catalog_product.__class__.objects.get(pk=binding.catalog_product_id).enabled)
        apply_products([product()]);binding.refresh_from_db()
        self.assertEqual(binding.status,"ready")
        self.assertEqual(binding.item_id,original.pk)
        apply_materials([material(materialCode="P-1", materialName="新物料名",supplyType="外购")])
        binding.refresh_from_db();self.assertEqual(binding.source_snapshot["name"],"产品")

    def test_deleted_nonshared_restore_does_not_recreate(self):
        apply_products([product()]);binding=ProductSyncBinding.objects.get(pk=1);ident=binding.item_id
        apply_products([product(deleted=True)]);binding.refresh_from_db()
        self.assertFalse(binding.item.enabled)
        apply_products([product()]);binding.refresh_from_db()
        self.assertEqual(binding.item_id,ident);self.assertTrue(binding.item.enabled)

    def test_category_rename_move_preserves_series_id_and_purchaser(self):
        row=product();apply_products([row]);item=ProductSyncBinding.objects.get(pk=1).item
        series=item.series;series.default_purchaser_user_id="buyer";series.save()
        renamed=product();renamed["categoryPath"][2]["name"]="新系列";renamed["categoryPath"][0]["name"]="合作设备"
        apply_products([renamed]);item.refresh_from_db();series.refresh_from_db()
        self.assertEqual(item.series_id,series.pk);self.assertEqual(series.name,"新系列")
        self.assertEqual(series.default_purchaser_user_id,"buyer");self.assertEqual(item.default_supply,"buy")

    def test_identity_conflicts_block_without_remapping(self):
        apply_products([product(code=""),product(2,code="TAKEN")]);one=ProductSyncBinding.objects.get(pk=1);identity=one.item_id
        for row, code in [(product(code="TAKEN"),"PRODUCT_IDENTITY_CONFLICT"),(product(unit="套"),"PRODUCT_IDENTITY_CHANGED")]:
            self.assertEqual(apply_products([row])["blocked"],1);one.refresh_from_db();self.assertEqual(one.error_code,code);self.assertEqual(one.item_id,identity)
        apply_products([product(code="OK")]);self.assertEqual(ProductSyncBinding.objects.get(pk=1).status,"ready")
        apply_products([product(code="CHANGED")]);self.assertEqual(ProductSyncBinding.objects.get(pk=1).error_code,"PRODUCT_IDENTITY_CHANGED")

    def test_supply_defaults_invalid_source_older_revision_and_page_rollback(self):
        for ident,domain in enumerate(["自制家具","合作家具","教室线材","配套工程","自有软件"],1):
            row=product(ident);row["categoryPath"][0]["name"]=domain;apply_products([row])
            self.assertEqual(ProductSyncBinding.objects.get(pk=ident).item.default_supply,"make" if ident==1 else "buy" if ident<4 else "pending")
        apply_products([product(8,unit="")]);self.assertEqual(ProductSyncBinding.objects.get(pk=8).status,"blocked")
        old=product(1,updatedAt=(timezone.now()-timedelta(days=1)).isoformat(),name="旧名")
        self.assertEqual(apply_products([old])["unchanged"],1)
        with patch("procurement_management_api.product_sync.writer.log", side_effect=DatabaseError("rollback")), self.assertRaises(DatabaseError):
            apply_products([product(20),product(21)])
        self.assertFalse(ProductSyncBinding.objects.filter(pk__in=[20,21]).exists())


class ProductRunnerTests(TestCase):
    def test_resume_failed_page_without_deleting_missing_and_independent_state(self):
        client=Mock();until=timezone.now().isoformat()
        row=product(updatedAt=until)
        client.get_products_sync.side_effect=[page([row],"next",until),ProductArchiveClientError("offline")]
        with self.assertRaises(ProductArchiveClientError):run_sync(client=client)
        state=ProductSyncState.objects.get();self.assertEqual(state.cursor,"next");self.assertTrue(state.last_error)
        client.get_products_sync.side_effect=[page([],None,until)]
        self.assertEqual(run_sync(client=client)["status"],"complete")
        self.assertTrue(ProductSyncBinding.objects.get(pk=1).item.enabled)
        self.assertIsNone(MaterialSyncState.objects.get().checkpoint)

    def test_invalid_page_cannot_advance_state(self):
        client=Mock();client.get_products_sync.return_value=page([product()],"loop",(timezone.now()-timedelta(days=1)).isoformat())
        with self.assertRaises(ProductArchiveClientError):run_sync(client=client)
        self.assertEqual(ProductSyncBinding.objects.count(),0)
        self.assertEqual(ProductSyncState.objects.get().cursor,"")

# Real database serialization: the two independent sources may encounter a new
# shared identity simultaneously. The source must not determine the winner UUID.
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, connections, close_old_connections
from django.test import TransactionTestCase


@skipUnless(connection.vendor == "postgresql", "requires real PostgreSQL locks")
class ProductConcurrencyTests(TransactionTestCase):
    def race(self, callbacks):
        barrier=Barrier(len(callbacks))
        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return callback()
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:return list(pool.map(run,callbacks))

    def test_material_and_product_share_one_identity_under_concurrency(self):
        self.race([lambda:apply_materials([material(materialCode="P-1",supplyType="自制",materialCategory="组件")]),lambda:apply_products([product()])])
        self.assertEqual(Item.objects.count(),1)
        self.assertEqual(ProductSyncBinding.objects.get(pk=1).item_id,MaterialSyncBinding.objects.get(pk=1).item_id)

    def test_repeated_products_and_multiple_blank_codes_concurrently(self):
        row=product(code="")
        self.race([lambda:apply_products([row]),lambda:apply_products([row])])
        self.assertEqual(Item.objects.count(),1)
        self.race([lambda:apply_products([product(2,code="")]),lambda:apply_products([product(3,code="")])])
        self.assertEqual(Item.objects.filter(code="").count(),3)

class ProductRecoveryTests(TestCase):
    def test_series_identity_conflict_is_reported_without_overwriting_owner(self):
        manual=ProductSeries.objects.create(code="PA-CATEGORY-3",name="手工系列",default_purchaser_user_id="buyer",created_by_user_id="test")
        self.assertEqual(apply_products([product()])["blocked"],1)
        self.assertEqual(ProductSyncBinding.objects.get(pk=1).error_code,"PRODUCT_SERIES_CONFLICT")
        manual.refresh_from_db()
        self.assertIsNone(manual.source_category_id)
        self.assertEqual(manual.default_purchaser_user_id,"buyer")


    def test_expired_cursor_restarts_full_without_removing_successful_data(self):
        apply_products([product()])
        ProductSyncState.objects.create(mode="full",cursor="expired",window_until=timezone.now()-timedelta(days=2))
        client=Mock();client.get_products_sync.return_value=page([])
        self.assertEqual(run_sync(client=client)["status"],"complete")
        self.assertEqual(client.get_products_sync.call_args.args[0],{"cursor":"","syncUntil":None})
        self.assertTrue(ProductSyncBinding.objects.get(pk=1).item.enabled)

    def test_material_arriving_after_product_preserves_product_presentation(self):
        apply_products([product(name="产品展示名",brand="产品品牌",model="产品型号")])
        original=ProductSyncBinding.objects.get(pk=1).item_id
        apply_materials([material(materialCode="P-1",materialName="物料标准名",materialSpec="物料规格")])
        self.assertEqual(MaterialSyncBinding.objects.get(pk=1).item_id,original)
        binding=ProductSyncBinding.objects.get(pk=1)
        self.assertEqual(binding.source_snapshot["name"],"产品展示名")
        self.assertEqual(binding.item.name,"物料标准名")
        apply_products([product(name="产品新名")])
        binding.refresh_from_db()
        self.assertEqual(binding.item.name,"物料标准名")
        self.assertEqual(binding.source_snapshot["name"],"产品新名")
