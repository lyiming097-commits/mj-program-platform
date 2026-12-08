from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, connection, connections, transaction
from django.test import TransactionTestCase

from .base import ProcurementMixin, ProcurementTests, organization
from .material_archive_fixture import MaterialArchiveFixtureMixin
from ..access.queries import AccessContext, roles_for
from ..audit.models import BusinessAction
from ..catalogs.models import Item, Supplier
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..shared.errors import DomainError
from ..supplier_relations.supply_imports import apply_import, projection, undo_import
from ..supplier_relations.supply_models import SupplierSupply, SupplierSupplyCommand
from ..supplier_relations.supply_services import patch as patch_supply


class SupplierMaterialsTests(MaterialArchiveFixtureMixin, ProcurementTests):
    def ctx(self, user="manager", actor=None):
        departments, employees, revision = organization()
        return AccessContext(user, actor or user, actor is not None and actor != user, False,
                             roles_for(user, departments, employees), departments, employees, revision)

    def manifest(self, *entries):
        relations = []
        source_line = 2
        for index, entry in enumerate(entries or [{}]):
            code = entry.get("code", self.item.code)
            name = entry.get("name", self.item.name)
            unit = entry.get("unit", self.item.unit)
            prices = entry.get("prices", ["5.2500"])
            source_rows, evidence = [], []
            for price in prices:
                source_rows.append({"sourceLine": source_line, "supplier": self.profile.supplier.name, "code": code, "name": name, "model": "", "price": price})
                evidence.append({"sourceLine": source_line, "供应商": self.profile.supplier.name, "物料长代码": code, "物料名称": name,
                                 "规格型号": "", "单位": unit, "币别": "人民币", "日期": "2026/01/02", "date": "2026-01-02",
                                 "实际含税单价": price, "单据编号": f"HISTORY-{index}"})
                source_line += 1
            conflict = len(set(map(Decimal, prices))) > 1
            relations.append({"supplier": self.profile.supplier.name, "code": code, "name": name, "model": "", "unit": unit,
                              "kind": "purchase", "referencePrice": None if conflict else format(Decimal(prices[0]), ".4f"),
                              "referencePriceDate": None if conflict else "2026-01-02", "referencePriceConflict": conflict,
                              "sourceRows": source_rows, "priceEvidence": evidence})
        return {"formatVersion": 1, "currency": "CNY", "fileName": "test-supplier-materials.xls", "fileDigest": "a" * 64,
                "sheet": "供应商物料", "historySheet": "采购订单序时簿", "batchNote": "系统维护", "relations": relations,
                "statistics": {"sourceRows": source_line - 2, "relations": len(relations), "suppliers": 1,
                               "referencePriceReady": sum(row["referencePrice"] is not None for row in relations),
                               "referencePriceConflict": sum(row["referencePriceConflict"] for row in relations),
                               "zeroReferencePrice": sum(row["referencePrice"] is not None and Decimal(row["referencePrice"]) == 0 for row in relations)}}

    def import_manifest(self, manifest=None):
        manifest = manifest or self.manifest()
        plan = projection(self.ctx(), manifest)
        return apply_import(self.ctx(), manifest, plan["projectionDigest"])

    def resolve_material(self, ledger=None):
        return self.api("post", "supplier-relations/supplies/resolve", {"ledgerId": str((ledger or self.ledger).pk), "kind": "purchase",
                        "items": [{"key": "one", "itemId": str(self.item.pk)}]}, user="buyer")["item"]["items"][0]

    def update(self, row, user="buyer", **changes):
        return self.api("patch", f"supplier-relations/supplies/{row.pk}", {"operationId": str(uuid4()), "expectedVersion": row.row_version, **changes}, user=user)["item"]

    def test_shared_reference_precedes_ledger_history_and_preserves_zero(self):
        self.ordered()
        row = SupplierSupply.objects.get(item=self.item)
        self.update(row, referencePrice="8.4321", referencePriceDate="2026-01-02")
        for ledger in (self.ledger, self.other):
            candidate = self.resolve_material(ledger)["candidates"][0]
            self.assertEqual(candidate["unitPrice"], "8.4321")
            self.assertEqual(candidate["priceSource"], "shared_reference")
        row.refresh_from_db(); self.update(row, referencePrice="0")
        self.assertEqual(self.resolve_material()["candidates"][0]["unitPrice"], "0.0000")
        row.refresh_from_db(); self.update(row, referencePrice=None)
        self.assertEqual(self.resolve_material()["candidates"][0]["unitPrice"], "12.3456")
        self.assertEqual(self.resolve_material()["candidates"][0]["priceSource"], "ledger_history")
        self.assertIsNone(self.resolve_material(self.other)["candidates"][0]["unitPrice"])

    def test_pending_history_is_readable_but_not_listed_recommended_or_preferred(self):
        self.import_manifest(self.manifest({"code": "OLD-CODE", "name": "历史待关联物料", "prices": ["0"]}))
        row = SupplierSupply.objects.get()
        response = self.api("get", "supplier-relations/supplies", {"association": "pending", "q": "历史待关联"}, user="buyer")
        self.assertEqual(response["total"], 0)
        self.assertEqual(response["capabilities"]["sharedSupplyReferencePrices"], 1)
        self.assertEqual(self.resolve_material()["reason"], "none")
        self.api("patch", f"supplier-relations/supplies/{row.pk}", {"operationId": str(uuid4()), "expectedVersion": 1, "isPreferred": True}, user="buyer", status=400)
        detail = self.api("get", f"supplier-relations/supplies/{row.pk}", user="buyer")["item"]
        self.assertEqual(detail["sourceEvidence"]["sourceRows"][0]["sourceLine"], 2)
        self.assertEqual(detail["sourceIdentity"]["code"], "OLD-CODE")

    def test_actual_order_learning_does_not_overwrite_imported_reference(self):
        self.import_manifest()
        row = SupplierSupply.objects.get()
        self.ordered()
        row.refresh_from_db()
        self.assertEqual(SupplierSupply.objects.count(), 1)
        self.assertEqual(row.reference_price, Decimal("5.2500"))
        self.assertEqual(row.reference_price_source, "import")
        self.assertEqual(row.row_version, 1)

    def test_pending_link_requires_unit_and_conflict_preserves_original(self):
        self.import_manifest(self.manifest({"code": "OLD-CODE"}))
        row = SupplierSupply.objects.get()
        wrong = self.archive_item(code="WRONG", name="不同单位", unit="套", kind="material", default_supply="buy", created_by_user_id="manager")
        body = {"operationId": str(uuid4()), "expectedVersion": 1, "itemId": str(wrong.pk)}
        self.api("patch", f"supplier-relations/supplies/{row.pk}", body, user="buyer", status=400)
        self.update(row, itemId=str(self.item.pk), isPreferred=True)
        row.refresh_from_db()
        self.assertEqual(row.item_id, self.item.pk)
        self.assertEqual(row.source_item_code, "OLD-CODE")
        self.assertEqual(row.reference_price_source, "import")
        self.assertEqual(self.resolve_material()["reason"], "preferred")
        duplicate = SupplierSupply.objects.create(supplier=self.profile.supplier, source_item_code="OLD-TWO", source_item_name="另一来源", source_unit=self.item.unit, kind="purchase", created_by_user_id="manager")
        self.api("patch", f"supplier-relations/supplies/{duplicate.pk}", {"operationId": str(uuid4()), "expectedVersion": 1, "itemId": str(self.item.pk)}, user="buyer", status=409)
        duplicate.refresh_from_db(); self.assertIsNone(duplicate.item_id)

    def test_all_three_roles_can_maintain_prices_and_proxy_uses_effective_identity(self):
        self.import_manifest()
        row = SupplierSupply.objects.get()
        for user in ("manager", "supervisor", "buyer"):
            self.update(row, user=user, referencePrice="3.0001")
            row.refresh_from_db()
        self.api("patch", f"supplier-relations/supplies/{row.pk}", {"operationId": str(uuid4()), "expectedVersion": row.row_version, "referencePrice": "2"}, user="outsider", actor="manager", status=403)
        self.api("get", f"supplier-relations/supplies/{row.pk}", user="outsider", actor="manager", status=403)
        row.refresh_from_db(); self.assertEqual(row.reference_price, Decimal("3.0001"))

    def test_import_is_atomic_idempotent_and_not_a_purchase_fact(self):
        manifest = self.manifest({}, {"code": "MISSING", "prices": ["1", "2"]})
        before = PurchaseOrder.objects.count(), PurchaseOrderLine.objects.count(), Supplier.objects.count()
        plan = self.import_manifest(manifest)
        self.assertEqual(plan["statistics"]["linked"], 1)
        self.assertEqual(plan["statistics"]["pending"], 1)
        self.assertEqual(apply_import(self.ctx(), manifest, "irrelevant-on-authorized-replay"), plan)
        self.assertEqual(SupplierSupply.objects.count(), 2)
        self.assertEqual((PurchaseOrder.objects.count(), PurchaseOrderLine.objects.count(), Supplier.objects.count()), before)
        self.assertEqual(SupplierSupply.objects.filter(reference_price_conflict=True).count(), 1)
        self.assertEqual(BusinessAction.objects.filter(action="supply.imported").count(), 2)
        self.assertFalse(BusinessAction.objects.filter(action="supply.imported").exclude(effective_user_id="manager").exists())

    def test_import_rechecks_admin_access_even_on_replay(self):
        manifest = self.manifest(); self.import_manifest(manifest)
        for ctx in (self.ctx("buyer"), self.ctx("outsider", "manager")):
            with self.assertRaises(DomainError):
                apply_import(ctx, manifest, "unused")
        from ..models import AppPermissionRule
        AppPermissionRule.objects.filter(target_id="manager").delete()
        with self.assertRaises(DomainError):
            apply_import(self.ctx(), manifest, "unused")

    def test_baseline_change_conflicts_and_bad_price_rule_write_nothing(self):
        manifest = self.manifest(); preview = projection(self.ctx(), manifest)
        self.item.row_version += 1; self.item.save()
        with self.assertRaises(DomainError):
            apply_import(self.ctx(), manifest, preview["projectionDigest"])
        self.assertFalse(SupplierSupply.objects.exists()); self.assertFalse(SupplierSupplyCommand.objects.exists())
        bad = deepcopy(manifest); bad["relations"][0]["referencePrice"] = "99.0000"
        with self.assertRaises(DomainError):
            projection(self.ctx(), bad)
        Supplier.objects.create(code="DUP", name=self.profile.supplier.name, created_by_user_id="manager")
        with self.assertRaises(DomainError):
            projection(self.ctx(), manifest)
        self.assertFalse(SupplierSupply.objects.exists())

    def test_failure_after_first_insert_rolls_back_rows_audit_and_command(self):
        manifest = self.manifest({}, {"code": "SECOND"}); preview = projection(self.ctx(), manifest)
        audits_before = BusinessAction.objects.count()
        with patch("procurement_management_api.supplier_relations.supply_imports.log", side_effect=[None, RuntimeError("forced import failure")]):
            with self.assertRaisesRegex(RuntimeError, "forced import failure"):
                apply_import(self.ctx(), manifest, preview["projectionDigest"])
        self.assertFalse(SupplierSupply.objects.exists()); self.assertFalse(SupplierSupplyCommand.objects.exists())
        self.assertEqual(BusinessAction.objects.count(), audits_before)

    def test_undo_preserves_followup_edits_and_is_repeatable(self):
        manifest = self.manifest({}, {"code": "PENDING"}); result = self.import_manifest(manifest)
        changed = SupplierSupply.objects.get(item=self.item); self.update(changed, note="后续人工维护")
        undone = undo_import(self.ctx(), result["batchId"])
        self.assertEqual(len(undone["removedIds"]), 1); self.assertEqual(len(undone["preserved"]), 1)
        self.assertEqual(SupplierSupply.objects.get().note, "后续人工维护")
        self.assertEqual(undo_import(self.ctx(), result["batchId"]), undone)
        with self.assertRaises(DomainError):
            apply_import(self.ctx(), manifest, result["projectionDigest"])

    def test_undo_keeps_relationship_used_by_followup_purchase(self):
        result = self.import_manifest()
        order = PurchaseOrder.objects.create(ledger=self.ledger, number="FOLLOWUP", supplier_profile=self.profile, kind="purchase", created_by_user_id="buyer")
        PurchaseOrderLine.objects.create(ledger=self.ledger, order=order, line_no=1, item=self.item, item_code=self.item.code, item_name=self.item.name,
                                         unit=self.item.unit, quantity=1, unit_price=5, line_amount=5, created_by_user_id="buyer")
        undone = undo_import(self.ctx(), result["batchId"])
        self.assertEqual(len(undone["removedIds"]), 0)
        self.assertEqual(undone["preserved"][0]["reason"], "已有采购单引用")
        self.assertTrue(PurchaseOrder.objects.filter(pk=order.pk).exists())

    def test_database_rejects_incomplete_pending_duplicate_source_and_negative_price(self):
        for changes in ({}, {"source_item_code": "OLD", "source_item_name": "旧物料", "source_unit": "件", "is_preferred": True},
                        {"item": self.item, "reference_price": -1}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                SupplierSupply.objects.create(supplier=self.profile.supplier, kind="purchase", created_by_user_id="manager", **changes)
        self.import_manifest(self.manifest({"code": "OLD"}))
        with self.assertRaises(IntegrityError), transaction.atomic():
            SupplierSupply.objects.create(supplier=self.profile.supplier, item=self.item, source_item_code="OLD", source_item_name="旧物料", source_unit=self.item.unit, kind="purchase", created_by_user_id="manager")

    def test_undo_preserves_pending_source_used_by_raw_purchase_line(self):
        result = self.import_manifest(self.manifest({"code": "PENDING"}))
        order = PurchaseOrder.objects.create(ledger=self.ledger, number="RAW-FOLLOWUP", supplier_profile=self.profile, kind="purchase", created_by_user_id="buyer")
        PurchaseOrderLine.objects.create(ledger=self.ledger, order=order, line_no=1, item_code="PENDING", item_name="历史物料",
                                         unit=self.item.unit, quantity=1, unit_price=5, line_amount=5, created_by_user_id="buyer")
        undone = undo_import(self.ctx(), result["batchId"])
        self.assertEqual(len(undone["removedIds"]), 0)
        self.assertEqual(undone["preserved"][0]["reason"], "已有采购单引用")

    def test_undo_keeps_import_used_by_preexisting_draft(self):
        order = PurchaseOrder.objects.create(ledger=self.ledger, number="EARLIER-DRAFT", supplier_profile=self.profile,
                                            kind="purchase", created_by_user_id="buyer")
        result = self.import_manifest()
        PurchaseOrderLine.objects.create(ledger=self.ledger, order=order, line_no=1, item=self.item, item_code=self.item.code,
                                         item_name=self.item.name, unit=self.item.unit, quantity=1, unit_price=5,
                                         line_amount=5, created_by_user_id="buyer")
        undone = undo_import(self.ctx(), result["batchId"])
        self.assertEqual(undone["removedIds"], [])
        self.assertEqual(undone["preserved"][0]["reason"], "已有采购单引用")

    def test_services_independently_reject_negative_price_and_stale_version(self):
        self.import_manifest(); row = SupplierSupply.objects.get()
        with self.assertRaises(DomainError):
            patch_supply(self.ctx("buyer"), row.pk, {"operationId": uuid4(), "expectedVersion": 1, "referencePrice": Decimal("-1")})
        self.update(row, referencePrice="7.0000")
        with self.assertRaises(DomainError):
            patch_supply(self.ctx("buyer"), row.pk, {"operationId": uuid4(), "expectedVersion": 1, "referencePrice": Decimal("2")})
        row.refresh_from_db(); self.assertEqual(row.reference_price, Decimal("7"))


@skipUnless(connection.vendor == "postgresql", "row locking is verified on PostgreSQL")
class SupplierMaterialConcurrencyTests(MaterialArchiveFixtureMixin, ProcurementMixin, TransactionTestCase):
    def race(self, calls):
        barrier = Barrier(len(calls))
        def run(call):
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                barrier.wait(timeout=10)
                try:
                    return {"ok": call()}
                except DomainError as error:
                    return {"status": error.status}
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(calls)) as pool:
            futures = [pool.submit(run, call) for call in calls]
            return [future.result(timeout=20) for future in futures]

    def business_ctx(self):
        departments, employees, revision = organization()
        return AccessContext("buyer", "buyer", False, False, frozenset({"purchaser"}), departments, employees, revision)

    def test_two_pending_records_cannot_link_to_the_same_supplier_item(self):
        rows = [SupplierSupply.objects.create(supplier=self.profile.supplier, source_item_code=code, source_item_name=code,
                source_unit=self.item.unit, kind="purchase", created_by_user_id="manager") for code in ("OLD-A", "OLD-B")]
        calls = [lambda row=row: patch_supply(self.business_ctx(), row.pk,
                 {"operationId": uuid4(), "expectedVersion": 1, "itemId": self.item.pk}) for row in rows]
        results = self.race(calls)
        self.assertEqual(sum("ok" in result for result in results), 1, results)
        self.assertEqual(sum(result.get("status") == 409 for result in results), 1, results)
        self.assertEqual(SupplierSupply.objects.filter(item=self.item).count(), 1)
        self.assertEqual(SupplierSupply.objects.filter(item__isnull=True).count(), 1)

    def test_concurrent_retries_apply_price_change_once(self):
        row = SupplierSupply.objects.create(supplier=self.profile.supplier, item=self.item, kind="purchase", created_by_user_id="manager")
        payload = {"operationId": uuid4(), "expectedVersion": 1, "referencePrice": Decimal("8.0001")}
        results = self.race([lambda: patch_supply(self.business_ctx(), row.pk, payload)] * 2)
        self.assertEqual(results[0], results[1])
        self.assertIn("ok", results[0])
        row.refresh_from_db(); self.assertEqual(row.row_version, 2)
        self.assertEqual(BusinessAction.objects.filter(action="supply.updated", object_id=row.pk).count(), 1)
