import uuid
from unittest.mock import patch

from django.db.models.deletion import ProtectedError
from .base import ProcurementTests
from ..audit.models import BusinessAction
from ..catalogs.models import Supplier, SupplierLedgerProfile
from ..purchases.models import PurchaseOrder
from ..settlement.models import PaymentDraft
from ..supplier_relations.models import SupplierSettlementDefault
from ..supplier_relations.supply_models import SupplierSupply, SupplierSupplyCommand


class SupplierDeletionTests(ProcurementTests):
    def path(self, supplier=None):
        return f"supplier-relations/suppliers/{supplier.pk if supplier else self.profile.supplier_id}"

    def body(self, **changes):
        return {"operationId": str(uuid.uuid4()), "expectedVersion": 1, **changes}

    def test_unused_supplier_owned_settings_deleted_audit_kept_and_replay(self):
        supplier = self.profile.supplier
        SupplierSettlementDefault.objects.create(supplier=supplier, settlement_method="月结", created_by_user_id="buyer")
        preview = self.api("get", self.path(), user="buyer")["item"]
        self.assertTrue(preview["canDelete"])
        self.assertEqual(preview["version"], "1")
        body = self.body()
        result = self.api("delete", self.path(), body, user="buyer", actor="manager")["item"]
        self.assertTrue(result["deleted"])
        self.assertFalse(Supplier.objects.filter(pk=supplier.pk).exists())
        self.assertFalse(SupplierLedgerProfile.objects.filter(pk=self.profile.pk).exists())
        self.assertFalse(SupplierSettlementDefault.objects.exists())
        audit = BusinessAction.objects.get(action="supplier.deleted")
        self.assertEqual((audit.effective_user_id, audit.actor_user_id, audit.is_proxy), ("buyer", "manager", True))
        self.assertEqual(audit.detail["snapshot"]["name"], supplier.name)
        self.assertEqual(audit.detail["settlementDefaults"][0]["settlementMethod"], "月结")
        self.assertEqual(self.api("delete", self.path(), body, user="buyer", actor="manager")["item"], result)
        self.assertEqual(BusinessAction.objects.filter(action="supplier.deleted").count(), 1)
        self.api("delete", self.path(), {**body, "expectedVersion": 2}, user="buyer", actor="manager", status=409)
        self.api("get", self.path(), user="buyer", status=404)

    def test_reference_added_after_preview_blocks_all_changes_across_ledgers(self):
        self.assertTrue(self.api("get", self.path(), user="buyer")["item"]["canDelete"])
        order = PurchaseOrder.objects.create(ledger=self.other, supplier_profile=self.profile,
            number="HISTORICAL-CANCELLED", status="cancelled", created_by_user_id="buyer")
        preview = self.api("get", self.path(), user="buyer")["item"]
        self.assertEqual(preview["blockingReferences"], ["采购单"])
        body = self.body()
        result = self.api("delete", self.path(), body, user="buyer", status=409)
        self.assertEqual(result["code"], "SUPPLIER_REFERENCED")
        self.assertTrue(PurchaseOrder.objects.filter(pk=order.pk).exists())
        self.assertTrue(SupplierLedgerProfile.objects.filter(pk=self.profile.pk).exists())
        self.assertFalse(SupplierSupplyCommand.objects.filter(operation_id=body["operationId"]).exists())

    def test_inactive_supply_also_protects_supplier(self):
        SupplierSupply.objects.create(supplier=self.profile.supplier, item=self.item, kind="purchase", enabled=False, created_by_user_id="buyer")
        result = self.api("delete", self.path(), self.body(), user="supervisor", status=409)
        self.assertIn("物料供货关系", result["error"])
        self.assertTrue(Supplier.objects.filter(pk=self.profile.supplier_id).exists())

    def test_payment_text_identity_and_legacy_name_protected(self):
        data = dict(ledger=self.other, number="FK-DRAFT", supplier_id=str(self.profile.supplier_id),
            supplier_name="已修改的历史名称", payee_name="收款方", bank_account="123", amount="1",
            expected_payment_date=self.due, payment_method="银行转账", requester_user_id="buyer", created_by_user_id="buyer")
        draft = PaymentDraft.objects.create(**data)
        self.assertIn("付款草稿", self.api("get", self.path(), user="buyer")["item"]["blockingReferences"])
        self.api("delete", self.path(), self.body(), user="buyer", status=409)
        draft.supplier_id = ""
        draft.supplier_name = self.profile.supplier.name
        draft.save()
        self.api("delete", self.path(), self.body(), user="buyer", status=409)

    def test_version_auth_revocation_and_unknown_fields(self):
        for user in ["outsider"]:
            self.api("get", self.path(), user=user, status=403)
            self.api("delete", self.path(), self.body(), user=user, status=403)
        # Preserve the platform's existing system whitelist rule.
        self.api("get", self.path(), user="admin", system_admin=True)
        self.api("delete", self.path(), self.body(expectedVersion=2), user="buyer", status=409)
        self.api("delete", self.path(), self.body(force=True), user="buyer", status=400)
        body = self.body()
        self.api("delete", self.path(), body, user="buyer")
        from ..access.models import BusinessRoleRule
        BusinessRoleRule.objects.filter(role="purchaser").delete()
        self.api("delete", self.path(), body, user="buyer", status=403)

    def test_late_protection_rolls_back_audit_and_owned_settings(self):
        SupplierSettlementDefault.objects.create(supplier=self.profile.supplier, created_by_user_id="buyer")
        with patch.object(Supplier, "delete", side_effect=ProtectedError("late reference", [])):
            result = self.api("delete", self.path(), self.body(), user="buyer", status=409)
        self.assertEqual(result["code"], "SUPPLIER_REFERENCED")
        self.assertTrue(Supplier.objects.filter(pk=self.profile.supplier_id).exists())
        self.assertTrue(SupplierLedgerProfile.objects.filter(pk=self.profile.pk).exists())
        self.assertEqual(SupplierSettlementDefault.objects.count(), 1)
        self.assertFalse(BusinessAction.objects.filter(action="supplier.deleted").exists())

    def test_deleted_uuid_cannot_be_used_for_new_text_payment(self):
        from ..catalogs.supplier_locks import lock_payment_supplier
        from ..shared.errors import DomainError
        data = {"supplierId": str(self.profile.supplier_id), "supplierName": self.profile.supplier.name}
        self.api("delete", self.path(), self.body(), user="buyer")
        with self.assertRaises(DomainError) as caught:
            lock_payment_supplier(data)
        self.assertEqual(caught.exception.code, "SUPPLIER_NOT_FOUND")
