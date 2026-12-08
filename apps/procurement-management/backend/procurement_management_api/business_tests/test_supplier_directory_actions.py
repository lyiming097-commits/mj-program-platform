import csv
import io
import uuid
from datetime import date
from decimal import Decimal

from django.urls import resolve
from rest_framework.test import APIRequestFactory

from .base import ProcurementTests, PREFIX
from .material_archive_fixture import MaterialArchiveFixtureMixin
from ..audit.models import BusinessAction
from ..catalogs.models import Supplier, SupplierLedgerProfile
from ..supplier_relations.supply_models import SupplierSupply


class SupplierDirectoryActionsTests(MaterialArchiveFixtureMixin, ProcurementTests):
    def payload(self, **changes):
        return {"operationId": str(uuid.uuid4()), "code": "NEW-1", "name": "新增共享供应商",
                "cooperationStatus": "合作中", **changes}

    def test_business_roles_create_shared_profile_and_replay_once(self):
        for index, user in enumerate(("manager", "supervisor", "buyer")):
            data = self.payload(code=f"NEW-{index}", name=f"新增共享供应商{index}")
            result = self.api("post", "supplier-relations/suppliers", data, user=user, status=201)["item"]
            again = self.api("post", "supplier-relations/suppliers", data, user=user, status=201)["item"]
            self.assertEqual(result, again)
            profile = SupplierLedgerProfile.objects.get(supplier_id=result["supplierId"])
            self.assertIsNone(profile.ledger_id)
            self.assertEqual(profile.cooperation_status, "合作中")
            self.assertEqual(BusinessAction.objects.filter(object_id=result["id"], action="supplier.created").count(), 1)
        self.assertEqual(Supplier.objects.filter(code__startswith="NEW-").count(), 3)

    def test_duplicate_identity_and_changed_command_reject_without_writes(self):
        original = self.payload(taxNumber="TAX-1")
        self.api("post", "supplier-relations/suppliers", original, user="buyer", status=201)
        for data, code in [
            (self.payload(name="另一家"), "SUPPLIER_CODE_EXISTS"),
            (self.payload(code="OTHER"), "SUPPLIER_NAME_EXISTS"),
            (self.payload(code="OTHER", name="另一家", taxNumber="TAX-1"), "SUPPLIER_TAX_EXISTS"),
            ({**original, "name": "变更重试"}, "IDEMPOTENCY_CONFLICT"),
        ]:
            result = self.api("post", "supplier-relations/suppliers", data, user="buyer", status=409)
            self.assertEqual(result["code"], code)
        self.assertEqual(Supplier.objects.filter(code__in=["NEW-1", "OTHER"]).count(), 1)

    def test_authorization_revocation_proxy_and_options_validation(self):
        data = self.payload()
        self.api("post", "supplier-relations/suppliers", data, user="outsider", status=403)
        self.api("get", "supplier-relations/suppliers", user="outsider", status=403)
        options = self.api("get", "supplier-relations/suppliers", user="buyer")["item"]
        self.assertIn("合作中", options["cooperationStatuses"])
        self.api("post", "supplier-relations/suppliers", self.payload(cooperationStatus="不存在"), user="buyer", status=400)
        result = self.api("post", "supplier-relations/suppliers", data, user="buyer", actor="manager", status=201)["item"]
        audit = BusinessAction.objects.get(object_id=result["id"], action="supplier.created")
        self.assertEqual((audit.effective_user_id, audit.actor_user_id, audit.is_proxy), ("buyer", "manager", True))
        from ..access.models import BusinessRoleRule
        BusinessRoleRule.objects.filter(role="purchaser").delete()
        self.api("post", "supplier-relations/suppliers", data, user="buyer", status=403)

    def export(self, params=None, user="buyer", expected_status=200):
        request = APIRequestFactory().get(PREFIX + "supplier-relations/materials/export", params or {})
        request.auth_user_id = user
        request.auth_actor_user_id = user
        request.auth_can_use_system_admin = False
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, expected_status)
        return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")))) if expected_status == 200 else response

    def test_export_all_filtered_materials_zero_price_no_supplier_and_formula_safety(self):
        self.item.name = "=危险文本"
        self.item.save()
        other = self.archive_item(code="EMPTY-2", name="无供应商", unit="件", kind="material", default_supply="buy", created_by_user_id="manager")
        SupplierSupply.objects.create(supplier=self.profile.supplier, item=self.item, kind="outsource",
            reference_price=Decimal("0"), reference_price_date=date(2026, 11, 19), created_by_user_id="manager")
        rows = self.export({"page": 2, "pageSize": 1})
        self.assertEqual(len(rows), 3, "导出不受当前分页限制")
        material = next(row for row in rows[1:] if row[0] == self.item.code)
        self.assertEqual(material[1], "'=危险文本")
        self.assertEqual(material[8:12], ["0.0000", "2026-11-19", "委外加工", "启用"])
        empty = next(row for row in rows[1:] if row[0] == other.code)
        self.assertEqual(empty[4:6], ["0", "0"])
        self.assertEqual(len(self.export({"kind": "purchase"})), 1)
        self.assertEqual(len(self.export({"kind": "outsource", "supplier": self.profile.supplier.name})), 2)
        self.export(user="outsider", expected_status=403)
