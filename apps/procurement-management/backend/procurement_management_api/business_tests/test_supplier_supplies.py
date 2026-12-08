from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.apps import apps
from django.db import IntegrityError, transaction
from django.utils import timezone

from .base import ProcurementTests
from .material_archive_fixture import MaterialArchiveFixtureMixin, bind_material
from ..audit.models import BusinessAction
from ..catalogs.models import Item, Supplier, SupplierLedgerProfile
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..supplier_relations.supply_history import backfill
from ..supplier_relations.supply_models import SupplierSupply, SupplierSupplyCommand
from ..supplier_relations.models import SupplierSettlementDefault


class SupplierSupplyTests(MaterialArchiveFixtureMixin, ProcurementTests):
    def payload(self, **changes):
        return {"operationId": str(uuid4()), "supplierId": str(self.profile.supplier_id), "itemIds": [str(self.item.pk)], "kind": "purchase", **changes}

    def create_supply(self, **changes):
        return self.api("post", "supplier-relations/supplies", self.payload(**changes), user="buyer", status=201)["item"]["items"][0]

    def resolve(self, **changes):
        return self.api("post", "supplier-relations/supplies/resolve", {"ledgerId": str(self.ledger.pk), "kind": "purchase", "items": [{"key": "row", "itemId": str(self.item.pk)}], **changes}, user="buyer")["item"]

    def second(self):
        supplier = Supplier.objects.create(code="SECOND", name="另一供应商", created_by_user_id="manager")
        return SupplierLedgerProfile.objects.create(ledger=self.ledger, supplier=supplier, created_by_user_id="manager")

    def test_picker_and_create_reject_non_archive_identities_atomically(self):
        product = Item.objects.create(code="PRODUCT-ONLY", name="独立外购产品", unit="件", kind="finished",
            origin="product_archive", default_supply="buy", created_by_user_id="manager")
        result = self.api("get", "supplier-relations/supply-items", user="buyer")
        self.assertEqual([row["id"] for row in result["items"]], [str(self.item.pk)])
        self.assertEqual(self.api("get", "supplier-relations/supply-items?q=PRODUCT-ONLY", user="buyer")["total"], 0)
        before = SupplierSupplyCommand.objects.count(), BusinessAction.objects.count()
        self.api("post", "supplier-relations/supplies", self.payload(itemIds=[str(self.item.pk), str(product.pk)]), user="buyer", status=400)
        self.assertFalse(SupplierSupply.objects.exists())
        self.assertEqual((SupplierSupplyCommand.objects.count(), BusinessAction.objects.count()), before)
        bind_material(product)
        self.create_supply(itemIds=[str(self.item.pk), str(product.pk)])
        self.assertEqual(SupplierSupply.objects.count(), 2)

    def test_pending_link_rejects_product_only_and_preserves_history(self):
        product = Item.objects.create(code="PRODUCT-ONLY", name="独立外购产品", unit="件", kind="finished",
            origin="product_archive", default_supply="buy", created_by_user_id="manager")
        pending = SupplierSupply.objects.create(supplier=self.profile.supplier, kind="purchase", source_item_code="OLD",
            source_item_name="历史来源", source_unit="件", created_by_user_id="manager")
        data = {"operationId": str(uuid4()), "expectedVersion": 1, "itemId": str(product.pk)}
        self.api("patch", f"supplier-relations/supplies/{pending.pk}", data, user="buyer", status=400)
        pending.refresh_from_db()
        self.assertIsNone(pending.item_id)
        self.assertEqual(pending.row_version, 1)
        self.assertFalse(SupplierSupplyCommand.objects.exists())
        self.api("patch", f"supplier-relations/supplies/{pending.pk}",
            {**data, "itemId": str(self.item.pk)}, user="buyer")
        pending.refresh_from_db()
        self.assertEqual(pending.item_id, self.item.pk)
        self.assertEqual(pending.source_item_code, "OLD")

    def test_global_batch_and_idempotency_version_and_proxy_audit(self):
        other_item = self.archive_item(code="SECOND", name="新物料", unit="套", kind="material", default_supply="buy", created_by_user_id="manager")
        payload = self.payload(itemIds=[str(self.item.pk), str(other_item.pk)], isPreferred=True)
        first = self.api("post", "supplier-relations/supplies", payload, user="buyer", actor="manager", status=201)["item"]
        retry = self.api("post", "supplier-relations/supplies", payload, user="buyer", actor="manager", status=201)["item"]
        self.assertEqual(first, retry)
        self.api("post", "supplier-relations/supplies", {**payload, "note": "changed"}, user="buyer", actor="manager", status=409)
        self.assertEqual(SupplierSupply.objects.count(), 2)
        audit = BusinessAction.objects.filter(action="supply.created").first()
        self.assertIsNone(audit.ledger_id)
        self.assertEqual(audit.actor_user_id, "manager")
        row = first["items"][0]
        update = {"operationId": str(uuid4()), "expectedVersion": row["version"], "enabled": False}
        self.api("patch", f"supplier-relations/supplies/{row['id']}", update, user="buyer")
        self.api("patch", f"supplier-relations/supplies/{row['id']}", {**update, "operationId": str(uuid4())}, user="buyer", status=409)
        supply = SupplierSupply.objects.get(pk=row["id"])
        self.assertFalse(supply.is_preferred)
        self.api("post", "supplier-relations/supplies", payload | {"operationId": str(uuid4())}, user="buyer", status=409)

    def test_preference_is_separate_by_kind_and_current_ledger_filters(self):
        second = self.second()
        self.create_supply()
        self.create_supply(supplierId=str(second.supplier_id), isPreferred=True)
        self.create_supply(kind="outsource", isPreferred=True)
        resolved = self.resolve()["items"][0]
        self.assertEqual(resolved["recommendedSupplierProfileId"], str(second.pk))
        self.assertEqual(resolved["reason"], "preferred")
        second.cooperation_status_key = "supplier-status-2"
        second.save()
        self.assertEqual(self.resolve()["items"][0]["reason"], "single")
        self.assertEqual(self.resolve(kind="outsource")["items"][0]["recommendedSupplierProfileId"], str(self.profile.pk))
        self.assertEqual(self.resolve(ledgerId=str(self.other.pk))["items"][0]["reason"], "single")
        self.item.enabled = False
        self.item.save()
        self.assertEqual(self.resolve()["items"][0]["reason"], "item_unmatched")

    def test_ambiguous_candidates_exact_code_unit_and_price_isolation(self):
        second = self.second()
        self.ordered()
        self.create_supply(supplierId=str(second.supplier_id))
        result = self.resolve(items=[{"key": "one", "itemCode": self.item.code, "unit": self.item.unit}, {"key": "two", "itemCode": self.item.code, "unit": "套"}])["items"]
        self.assertEqual(result[0]["reason"], "multiple")
        self.assertFalse(result[0]["recommendedSupplierProfileId"])
        prices = {row["supplierProfileId"]: row["unitPrice"] for row in result[0]["candidates"]}
        self.assertEqual(prices[str(self.profile.pk)], "12.345600")
        self.assertIsNone(prices[str(second.pk)])
        self.assertEqual(result[1]["reason"], "item_unmatched")

    def test_permissions_directory_search_and_no_ledger_requirement(self):
        self.create_supply()
        for user in ["outsider"]:
            self.api("get", "supplier-relations/supplies", user=user, status=403)
        self.api("post", "supplier-relations/supplies", self.payload(kind="outsource"), user="outsider", status=403)
        self.assertEqual(self.api("get", "supplier-relations/supplies", user="finance")["total"], 1)
        self.ordered()
        self.assertEqual(self.api("get", "supplier-relations/supplies", user="finance")["total"], 1,
            {"orders": list(PurchaseOrder.objects.values("supplier_profile_id")), "supplies": list(SupplierSupply.objects.values("supplier_id"))})
        self.api("post", "supplier-relations/supplies", self.payload(kind="outsource"), user="admin", system_admin=True, status=201)
        self.item.model = "SEARCH-MODEL"
        self.item.save()
        self.assertEqual(self.api("get", "supplier-relations/supply-items?q=SEARCH-MODEL", user="buyer")["items"][0]["id"], str(self.item.pk))
        global_supplier = Supplier.objects.create(code="GLOBAL", name="无账套供应商", created_by_user_id="manager")
        self.assertIn(str(global_supplier.pk), [row["id"] for row in self.api("get", "supplier-relations/supply-suppliers", user="buyer")["items"]])

    def test_order_learns_but_does_not_restore_or_reassign_preference(self):
        supply = self.create_supply(enabled=False)
        self.ordered()
        row = SupplierSupply.objects.get(pk=supply["id"])
        self.assertFalse(row.enabled)
        self.assertFalse(row.is_preferred)
        self.assertEqual(row.source, "manual")

    def test_directory_filters_match_one_profile_and_use_effective_settlement(self):
        self.profile.settlement_snapshot = {"method": "月结"}
        self.profile.save()
        second = self.second()
        second.cooperation_status_key = ""
        second.cooperation_status = "暂停合作"
        second.settlement_snapshot = {"settlementMethod": "现结"}
        second.save()
        global_supplier = Supplier.objects.create(code="GLOBAL", name="未建合作档案", created_by_user_id="manager")
        result = self.api("get", "supplier-relations/supply-suppliers", {"pageSize": 1}, user="buyer")
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["filterOptions"]["settlementMethods"], ["月结", "现结"])
        self.assertEqual(set(result["filterOptions"]["cooperationStatuses"]), {"合作中", "暂停合作"})
        combined = self.api("get", "supplier-relations/supply-suppliers", {
            "cooperation": "合作中", "settlementMethod": "现结",
        }, user="buyer")
        self.assertEqual(combined["total"], 0, "两项筛选必须命中同一合作档案")
        SupplierSettlementDefault.objects.create(
            ledger=self.ledger, supplier=self.profile.supplier, settlement_method="账期结算", created_by_user_id="buyer",
        )
        filtered = self.api("get", "supplier-relations/supply-suppliers", {
            "q": "SUP", "cooperation": "合作中", "settlementMethod": "账期结算", "pageSize": 1,
        }, user="buyer")
        self.assertEqual([row["id"] for row in filtered["items"]], [str(self.profile.supplier_id)])
        self.assertEqual(filtered["unfilteredTotal"], 3)
        self.assertIn("现结", filtered["filterOptions"]["settlementMethods"])
        self.assertNotIn(str(global_supplier.pk), [row["id"] for row in filtered["items"]])

    def test_directory_filter_options_include_all_business_suppliers(self):
        self.profile.settlement_snapshot = {"settlementMethod": "月结"}
        self.profile.save()
        second = self.second()
        second.cooperation_status_key = ""
        second.cooperation_status = "不可见状态"
        second.settlement_snapshot = {"settlementMethod": "不可见结算"}
        second.save()
        self.ordered()
        result = self.api("get", "supplier-relations/supply-suppliers", {"settlementMethod": "月结"}, user="finance")
        self.assertEqual([row["id"] for row in result["items"]], [str(self.profile.supplier_id)])
        self.assertEqual(result["unfilteredTotal"], 2)
        self.assertIn("不可见结算", result["filterOptions"]["settlementMethods"])
        self.assertIn("不可见状态", result["filterOptions"]["cooperationStatuses"])

    def test_learning_failure_rolls_back_order_and_audit(self):
        with patch("procurement_management_api.supplier_relations.supply_history.learn_order", side_effect=RuntimeError("learning failed")):
            with self.assertRaisesRegex(RuntimeError, "learning failed"):
                self.ordered()
        self.assertFalse(PurchaseOrder.objects.filter(status="ordered").exists())
        self.assertFalse(BusinessAction.objects.filter(action="place_order").exists())

    def historical_line(self, profile, *, date=None, status="ordered", kind="purchase", code=None):
        order = PurchaseOrder.objects.create(ledger=profile.ledger, number=str(uuid4()), status=status, kind=kind, supplier_profile=profile,
            header={"prototype": {"date": date}} if date else {}, created_by_user_id="buyer")
        return PurchaseOrderLine.objects.create(ledger=profile.ledger, order=order, line_no=1, item_code=code or self.item.code,
            item_name=self.item.name, unit=self.item.unit, quantity=1, unit_price=1, line_amount=1, created_by_user_id="buyer")

    def test_backfill_uses_document_date_excludes_drafts_and_is_repeatable(self):
        second = self.second()
        self.historical_line(self.profile, date="2026-09-01")
        self.historical_line(second, date="2026-09-02")
        self.historical_line(self.profile, date="2026-10-01", status="approved")
        self.historical_line(self.profile, date="2026-10-02", status="cancelled")
        self.historical_line(self.profile, date="2026-09-03", kind="outsource")
        self.historical_line(self.profile, code="MISSING")
        stats = backfill(apps)
        self.assertEqual(stats["created"], 3)
        self.assertEqual(stats["unmatched"], 1)
        self.assertEqual(SupplierSupply.objects.get(kind="purchase", is_preferred=True).supplier_id, second.supplier_id)
        self.assertEqual(SupplierSupply.objects.get(kind="outsource", is_preferred=True).supplier_id, self.profile.supplier_id)
        self.assertEqual(backfill(apps)["created"], 0)

    def test_backfill_ties_and_missing_dates_do_not_guess(self):
        second = self.second()
        self.historical_line(self.profile, date="2026-09-01")
        self.historical_line(second, date="2026-09-01")
        self.historical_line(self.profile, kind="outsource")
        backfill(apps)
        self.assertFalse(SupplierSupply.objects.filter(is_preferred=True).exists())

    def test_database_constraints_reject_duplicate_preferred(self):
        self.create_supply(isPreferred=True)
        second = self.second()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SupplierSupply.objects.create(supplier=second.supplier, item=self.item, kind="purchase", is_preferred=True, created_by_user_id="buyer")
