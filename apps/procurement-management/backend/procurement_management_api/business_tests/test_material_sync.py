from datetime import timedelta
from unittest.mock import Mock, patch

from django.db import DatabaseError
from django.test import TestCase
from django.utils import timezone

from ..audit.models import BusinessAction
from ..bom.product_archive_client import ProductArchiveClientError, ProductArchiveSnapshot
from ..catalogs.models import Item
from ..material_sync.models import MaterialSyncBinding, MaterialSyncState
from ..material_sync.runner import ensure_materials, run_sync
from ..material_sync.writer import apply_materials
from ..shared.errors import DomainError
from .base import ProcurementTests


def material(material_id=1, **values):
    return {"id": material_id, "updatedAt": timezone.now().isoformat(), "materialCode": f"MAT-{material_id}", "materialName": "来源物料", "materialSpec": "规格", "unit": "件", "materialCategory": "原材料", "supplyType": "外购", "deleted": False, **values}


def page(rows, cursor=None, until=None):
    return ProductArchiveSnapshot({"ok": True, "items": rows, "nextCursor": cursor, "syncUntil": until or timezone.now().isoformat()}, "fresh")


class MaterialWriterTests(TestCase):
    def test_reuses_id_preserves_local_fields_and_replay_has_no_extra_audit(self):
        item = Item.objects.create(code="MAT-1", name="旧名", unit="件", kind="finished", default_supply="buy", brand="本地品牌", created_by_user_id="manager")
        row = material(materialSpec="规" * 500)
        self.assertEqual(apply_materials([row])["updated"], 1)
        binding = MaterialSyncBinding.objects.get(pk=1)
        self.assertEqual(binding.item_id, item.pk)
        item.refresh_from_db()
        self.assertEqual((item.kind, item.brand, len(item.model), item.model), ("finished", "本地品牌", 500, item.specification))
        version, actions = item.row_version, BusinessAction.objects.count()
        self.assertEqual(apply_materials([row])["unchanged"], 1)
        item.refresh_from_db()
        self.assertEqual((item.row_version, BusinessAction.objects.count()), (version, actions))

    def test_older_response_cannot_override_newer_and_identity_change_blocks(self):
        old = material(updatedAt=(timezone.now() - timedelta(hours=1)).isoformat())
        new = material(materialName="新名")
        apply_materials([new]); apply_materials([old])
        self.assertEqual(Item.objects.get(code="MAT-1").name, "新名")
        apply_materials([material(unit="套")])
        binding = MaterialSyncBinding.objects.get(pk=1)
        self.assertEqual(binding.error_code, "MATERIAL_IDENTITY_CHANGED")
        self.assertEqual(binding.item.unit, "件")

    def test_invalid_rows_do_not_block_valid_rows_or_default_to_buy(self):
        report = apply_materials([material(1, unit=""), material(2, supplyType=""), material(3, materialCategory="组件", supplyType="自制")])
        self.assertEqual((report["blocked"], report["created"]), (1, 2))
        self.assertEqual(Item.objects.get(code="MAT-3").kind, "semi_finished")
        self.assertEqual(Item.objects.get(code="MAT-3").default_supply, "make")

    def test_empty_unit_is_mirrored_and_same_revision_blocked_record_retries(self):
        from ..material_sync.models import MaterialSyncBinding
        row=material(unit="")
        self.assertEqual(apply_materials([row])["created"],1)
        binding=MaterialSyncBinding.objects.get(pk=1)
        self.assertEqual((binding.status,binding.item.unit),("ready",""))
        self.assertEqual(apply_materials([row])["unchanged"],1)
        binding.status="blocked";binding.error_code="INVALID_SOURCE_MATERIAL";binding.save()
        apply_materials([row]);binding.refresh_from_db()
        self.assertEqual(binding.status,"ready")
        item_id=binding.item_id
        apply_materials([material(unit="件")]);binding.refresh_from_db()
        self.assertEqual((binding.status,binding.item_id,binding.item.unit),("ready",item_id,"件"))

    def test_source_ownership_and_code_unit_collisions(self):
        apply_materials([material()])
        apply_materials([material(2, materialCode="MAT-1")])
        self.assertEqual(MaterialSyncBinding.objects.get(pk=2).error_code, "MATERIAL_SOURCE_CONFLICT")
        apply_materials([material(3, materialCode="MAT-1", unit="套")])
        self.assertEqual(MaterialSyncBinding.objects.get(pk=3).error_code, "MATERIAL_UNIT_CONFLICT")
        self.assertEqual(Item.objects.count(), 1)

    def test_source_unit_is_preserved_for_reuse_replay_and_identity_checks(self):
        item = Item.objects.create(code="MAT-1", name="旧名", unit=" 件 ", default_supply="buy")
        row = material(unit=" 件 ")
        self.assertEqual(apply_materials([row])["updated"], 1)
        binding = MaterialSyncBinding.objects.get(pk=1)
        self.assertEqual((binding.item_id, binding.item.unit), (item.pk, " 件 "))
        self.assertEqual(apply_materials([row])["unchanged"], 1)
        self.assertEqual(apply_materials([material(unit="件")])["blocked"], 1)
        item.refresh_from_db()
        self.assertEqual(item.unit, " 件 ")
        self.assertEqual(Item.objects.count(), 1)

    def test_soft_delete_and_restore_reuse_original_item(self):
        apply_materials([material()])
        item_id = MaterialSyncBinding.objects.get(pk=1).item_id
        apply_materials([material(deleted=True)])
        self.assertFalse(Item.objects.get(pk=item_id).enabled)
        apply_materials([material()])
        self.assertTrue(Item.objects.get(pk=item_id).enabled)
        self.assertEqual(MaterialSyncBinding.objects.get(pk=1).item_id, item_id)

    def test_invalid_envelope_rolls_back_page(self):
        with self.assertRaises(ProductArchiveClientError):
            apply_materials([material(), {"id": "bad"}])
        self.assertFalse(Item.objects.exists())

    def test_non_integer_source_ids_cannot_bind_to_an_existing_material(self):
        for material_id in (True, 1.5, 2**64):
            with self.subTest(material_id=material_id), self.assertRaises(ProductArchiveClientError):
                apply_materials([material(material_id)])
        self.assertFalse(MaterialSyncBinding.objects.exists())


class MaterialRunnerTests(TestCase):
    def test_resumes_failed_page_then_uses_incremental_overlap(self):
        until = (timezone.now() + timedelta(minutes=1)).isoformat()
        client = Mock()
        client.get_materials.side_effect = [page([material()], "page2", until), ProductArchiveClientError("断网")]
        with self.assertRaises(ProductArchiveClientError):
            run_sync(client=client)
        state = MaterialSyncState.objects.get()
        self.assertEqual(state.cursor, "page2")
        self.assertIsNone(state.checkpoint)
        client.get_materials.side_effect = [page([material(2)], None, until)]
        self.assertEqual(run_sync(client=client)["mode"], "full")
        self.assertEqual(client.get_materials.call_args.args[0]["cursor"], "page2")
        state.refresh_from_db()
        client.get_materials.side_effect = [page([])]
        self.assertEqual(run_sync(client=client)["mode"], "incremental")
        self.assertEqual(client.get_materials.call_args.args[0]["updatedSince"], (state.checkpoint - timedelta(minutes=5)).isoformat())
        self.assertEqual(Item.objects.count(), 2)

    def test_dry_run_has_no_writes_and_never_consumes_stale_source(self):
        client = Mock()
        client.get_materials.return_value = page([material()])
        self.assertEqual(run_sync(dry_run=True, client=client)["sourceCount"], 1)
        self.assertFalse(MaterialSyncState.objects.exists())
        self.assertFalse(Item.objects.exists())
        client.get_materials.return_value = ProductArchiveSnapshot(page([material()]).payload, "stale")
        self.assertEqual(ensure_materials([{"materialId": 1}], client=client)["status"], "unavailable")
        self.assertFalse(Item.objects.exists())

    def test_lease_prevents_duplicate_jobs_and_daily_full_reconciles(self):
        MaterialSyncState.objects.create(lease_owner="other", lease_until=timezone.now() + timedelta(minutes=1))
        client = Mock()
        self.assertEqual(run_sync(client=client)["status"], "busy")
        client.get_materials.assert_not_called()
        MaterialSyncState.objects.update(lease_until=None, last_full_at=timezone.now() - timedelta(days=2))
        client.get_materials.return_value = page([])
        self.assertEqual(run_sync(client=client)["mode"], "full")

    def test_missing_requested_material_blocks_even_with_old_local_binding(self):
        apply_materials([material()])
        client = Mock()
        client.get_materials.return_value = page([])
        self.assertEqual(ensure_materials([{"materialId": 1}], client=client)["code"], "SOURCE_MATERIAL_NOT_FOUND")

    def test_changed_window_does_not_commit_the_next_page(self):
        until = timezone.now() + timedelta(minutes=1)
        client = Mock()
        client.get_materials.side_effect = [
            page([material()], "second", until.isoformat()),
            page([material(2)], None, (until + timedelta(seconds=1)).isoformat()),
        ]
        with self.assertRaises(ProductArchiveClientError):
            run_sync(client=client)
        state = MaterialSyncState.objects.get()
        self.assertEqual(state.cursor, "second")
        self.assertIsNone(state.checkpoint)
        self.assertFalse(Item.objects.filter(code="MAT-2").exists())

    def test_database_failure_preserves_checkpoint_and_retry_creates_only_once(self):
        client = Mock()
        client.get_materials.return_value = page([material()])
        with patch("procurement_management_api.material_sync.runner.apply_materials", side_effect=DatabaseError("write failed")):
            with self.assertRaises(DatabaseError):
                run_sync(client=client)
        state = MaterialSyncState.objects.get()
        self.assertIsNone(state.checkpoint)
        self.assertEqual(state.cursor, "")
        self.assertEqual(state.last_error, "write failed")
        self.assertFalse(Item.objects.exists())
        self.assertEqual(run_sync(client=client)["created"], 1)
        self.assertEqual(Item.objects.count(), 1)


class MaterialImportProtectionTests(ProcurementTests):
    def test_unit_fill_does_not_rewrite_material_with_existing_business_references(self):
        apply_materials([material(materialCode=self.item.code)])
        self.received_task()
        # Reproduce an incomplete historical identity already used by a demand.
        self.item.unit = ''
        self.item.save(update_fields=['unit'])
        result = apply_materials([material(materialCode=self.item.code)])
        binding = MaterialSyncBinding.objects.get(pk=1)
        self.item.refresh_from_db()
        self.assertEqual(result['blocked'], 1)
        self.assertEqual(binding.error_code, 'MATERIAL_IDENTITY_CHANGED')
        self.assertEqual(self.item.unit, '')

    def test_manual_import_cannot_override_source_owned_fields(self):
        from ..catalogs.import_services import import_catalog
        apply_materials([material(materialCode=self.item.code)])
        with self.assertRaises(DomainError) as caught:
            import_catalog(self.ctx(), "item", {"id": str(self.item.pk), "name": "手工覆盖"}, 1)
        self.assertEqual(caught.exception.code, "SOURCE_MANAGED_ITEM")

    def test_long_product_spec_is_preserved_in_assembly_target(self):
        from ..assembly.services import target_for
        from ..tasks.models import ProcurementTask, TaskProduct
        task = self.received_task()
        product = TaskProduct.objects.get(pk=task["products"][0]["id"])
        product.model, product.supply = "规" * 500, "make"
        product.save()
        target = target_for(self.ctx(), ProcurementTask.objects.get(pk=task["id"]), {"taskProductId": product.pk, "splitKey": ""})
        target.refresh_from_db()
        self.assertEqual(target.model, product.model)

    def test_supplier_agreement_accepts_complete_long_material_spec(self):
        from uuid import uuid4
        agreement = self.api("post", "supplier-relations/agreements", {
            "operationId": str(uuid4()), "ledgerId": str(self.ledger.pk),
            "supplierId": str(self.profile.supplier_id), "agreementType": "rebate", "metric": "quantity",
            "thresholdQuantity": "1", "itemName": self.item.name, "itemCode": self.item.code,
            "model": "规" * 500, "unit": "件", "effectiveFrom": timezone.localdate().isoformat(),
            "effectiveTo": (timezone.localdate() + timedelta(days=1)).isoformat(),
        }, user="buyer", status=201)["item"]
        from ..supplier_relations.models import SupplierAgreement
        self.assertEqual(SupplierAgreement.objects.get(pk=agreement["id"]).model, "规" * 500)
