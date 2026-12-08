from uuid import uuid4

from .base import ProcurementTests
from .material_archive_fixture import MaterialArchiveFixtureMixin
from ..access.models import BusinessRoleRule
from ..audit.models import BusinessAction
from ..catalogs.models import Supplier, SupplierLedgerProfile
from ..purchases.models import PurchaseOrder
from ..supplier_relations.supply_models import SupplierSupply, SupplierSupplyCommand


class MaterialSupplierMaintenanceTests(MaterialArchiveFixtureMixin, ProcurementTests):
    def create(self, **changes):
        data = {"operationId": str(uuid4()), "supplierId": str(self.profile.supplier_id),
                "itemIds": [str(self.item.pk)], "kind": "purchase", **changes}
        return self.api("post", "supplier-relations/supplies", data, user="buyer", status=201)["item"]["items"][0]

    def body(self, row, **changes):
        return {"operationId": str(uuid4()), "expectedVersion": row["version"], "itemId": str(self.item.pk), **changes}

    def remove(self, row, data=None, **kwargs):
        return self.api("delete", f"supplier-relations/supplies/{row['id']}", data or self.body(row), **kwargs)

    def test_three_roles_remove_only_selected_kind_and_keep_business(self):
        self.ordered()
        baseline = (Supplier.objects.count(), SupplierLedgerProfile.objects.count(), PurchaseOrder.objects.count())
        for user in ["manager", "supervisor", "buyer"]:
            learned = SupplierSupply.objects.filter(item=self.item, kind="purchase").first()
            row = {"id": str(learned.pk), "version": str(learned.row_version)} if learned else self.create()
            other = self.create(kind="outsource")
            self.remove(row, user=user)
            self.assertTrue(SupplierSupply.objects.filter(pk=other["id"]).exists())
            self.assertFalse(SupplierSupply.objects.filter(pk=row["id"]).exists())
            for ledger in [self.ledger, self.other]:
                resolved = self.api("post", "supplier-relations/supplies/resolve", {
                    "ledgerId": str(ledger.pk), "kind": "purchase", "items": [{"key":"one", "itemId":str(self.item.pk)}]}, user=user)["item"]
                self.assertEqual(resolved["items"][0]["candidates"], [])
            self.remove(other, user=user)
        self.assertEqual((Supplier.objects.count(), SupplierLedgerProfile.objects.count(), PurchaseOrder.objects.count()), baseline)

    def test_delete_retry_once_and_recreated_relationship_is_safe(self):
        row = self.create()
        data = self.body(row)
        result = self.remove(row, data, user="buyer")["item"]
        self.assertEqual(self.remove(row, data, user="buyer")["item"], result)
        replacement = self.create()
        self.remove(row, data, user="buyer")
        self.assertTrue(SupplierSupply.objects.filter(pk=replacement["id"]).exists())
        self.assertEqual(BusinessAction.objects.filter(action="supply.deleted").count(), 1)
        self.remove(row, self.body(row), user="buyer", status=404)
        self.remove(row, {**data, "expectedVersion": 9}, user="buyer", status=409)

    def test_version_material_conflict_and_denial_do_not_write(self):
        row = self.create()
        before = (SupplierSupplyCommand.objects.count(), BusinessAction.objects.count())
        self.remove(row, user="outsider", status=403)
        self.remove(row, self.body(row, expectedVersion=9), user="buyer", status=409)
        wrong = self.body(row, itemId=str(uuid4()))
        self.assertEqual(self.remove(row, wrong, user="buyer", status=409)["code"], "SUPPLY_ITEM_CONFLICT")
        self.assertEqual((SupplierSupplyCommand.objects.count(), BusinessAction.objects.count()), before)
        self.assertTrue(SupplierSupply.objects.filter(pk=row["id"]).exists())

    def test_import_evidence_proxy_audit_and_revoked_replay(self):
        row = self.create(isPreferred=True)
        supply = SupplierSupply.objects.get(pk=row["id"])
        supply.source = "import"
        supply.import_batch_id = uuid4()
        supply.source_snapshot = {"fileName":"来源.xls", "sourceRows":[{"sourceLine":8}]}
        supply.save()
        data = self.body(row)
        self.remove(row, data, user="buyer", actor="manager")
        audit = BusinessAction.objects.get(action="supply.deleted")
        self.assertEqual((audit.effective_user_id, audit.actor_user_id, audit.is_proxy), ("buyer", "manager", True))
        self.assertEqual(audit.detail["snapshot"]["sourceSnapshot"], supply.source_snapshot)
        self.assertEqual(audit.detail["snapshot"]["importBatchId"], str(supply.import_batch_id))
        self.assertTrue(audit.detail["snapshot"]["isPreferred"])
        BusinessRoleRule.objects.filter(role="purchaser").delete()
        self.remove(row, data, user="buyer", actor="manager", status=403)
