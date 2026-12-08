from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import patch
from uuid import UUID, uuid4

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase

from .base import ProcurementMixin
from ..access.queries import AccessContext
from ..audit.models import BusinessAction
from ..catalogs.models import Supplier
from ..purchases.models import PurchaseContractVersion, PurchaseOrder
from ..settings.policy import require_supplier
from ..shared.errors import DomainError
from ..supplier_relations.company_scope import DIRECTORY_KEY
from ..supplier_relations.directory_actions import create_supplier
from ..supplier_relations.directory_import import apply, build_plan, revert, review
from ..supplier_relations.directory_models import SupplierRegion
from ..models import AppConfigurationRevision


def administrator():
    return AccessContext("manager", "manager", False, False, frozenset({"admin"}), [], [], 0)


def row(company, namespace, number, code, name, path, status=""):
    return dict(company=company, companyName=company, namespace=namespace, file="fixture.xls", line=number,
                code=code, name=name, path=path, status=status, tax="", phone="", contact="", address="", disabled=False)


class SupplierCompanyTests(ProcurementMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.ledger.subject_id = "1"
        self.ledger.save()
        self.other.subject_id = "3"
        self.other.save()
        self.profile.supplier.name = "同名供货有限公司"
        self.profile.supplier.save()
        self.rows = [row("1", "maijie", 2, "18", "浙江", "浙江"),
                     row("1", "maijie", 3, "18.01", "杭州", "浙江_杭州"),
                     row("1", "maijie", 4, "18.01.001", self.profile.supplier.name, "浙江_杭州_同名供货有限公司", "使用"),
                     row("3", "baonuo", 2, "18", "浙江", "浙江"),
                     row("3", "baonuo", 3, "18.01", "杭州", "浙江_杭州"),
                     row("3", "baonuo", 4, "18.01.001", self.profile.supplier.name, "浙江_杭州_同名供货有限公司")]
        self.files = {"fixture.xls": "a" * 64}

    def create_batch(self):
        reviewed = review(build_plan(self.files, self.rows))
        return apply(administrator(), self.files, self.rows, reviewed["approvalDigest"])

    def test_company_isolation_pending_legacy_id_and_replay(self):
        outdated = review(build_plan(self.files, self.rows))["approvalDigest"]
        Supplier.objects.filter(pk=self.profile.supplier_id).update(contact_name="后来维护")
        with self.assertRaisesMessage(DomainError, "基线已改变"):
            apply(administrator(), self.files, self.rows, outdated)
        result = self.create_batch()
        first = Supplier.objects.get(company_subject_id="1")
        second = Supplier.objects.get(company_subject_id="3")
        self.assertEqual((first.code, second.code), ("18.01.001", "18.01.002"))
        self.profile.supplier.refresh_from_db()
        self.assertEqual(self.profile.supplier.company_subject_id, "")
        with self.assertRaisesMessage(DomainError, "不属于当前采购公司"):
            require_supplier(self.ledger.pk, second.pk)
        self.assertEqual(require_supplier(self.other.pk, second.pk).supplier_id, second.pk)
        items = self.api("get", "supplier-relations/supply-suppliers?companySubjectId=3&q=18.01.001")["items"]
        self.assertEqual([UUID(item["id"]) for item in items], [second.pk])
        self.assertTrue(apply(administrator(), self.files, self.rows, "ignored-for-replay")["replayed"])
        self.api("patch", f"supplier-relations/suppliers/{first.pk}/company",
                 {"companySubjectId": "3", "expectedVersion": 1, "operationId": str(uuid4())},
                 user="buyer", status=403)
        self.assertEqual(Supplier.objects.count(), 3)
        revert(administrator(), result["batchId"])
        self.profile.supplier.refresh_from_db()
        self.assertEqual(self.profile.supplier.code, "SUP")
        self.assertEqual(Supplier.objects.count(), 1)

    def test_history_keeps_the_contract_signature_and_audits_the_change(self):
        original_header = {"supplierSnapshot": {"id": str(self.profile.supplier_id), "code": "SUP"}}
        original_header_copy = deepcopy(original_header)
        order = PurchaseOrder.objects.create(ledger=self.ledger, number="SIGNED", supplier_profile=self.profile,
                   header=original_header, created_by_user_id="manager")
        contract = PurchaseContractVersion.objects.create(ledger=self.ledger, order=order, version_no=1,
                    content_signature="unchanged", header_snapshot={"header": original_header},
                    lines_snapshot=[], total_amount=0, created_by_user_id="manager")
        order.generated_contract = contract
        order.save()
        audit = BusinessAction.objects.create(object_type="supplier", object_id=self.profile.supplier_id,
            action="supplier.created", effective_user_id="manager", actor_user_id="manager",
            detail={"code": "SUP"}, created_by_user_id="manager")
        result = self.create_batch()
        self.profile.supplier.refresh_from_db()
        self.assertEqual(self.profile.supplier.company_subject_id, "1")
        order.refresh_from_db()
        contract.refresh_from_db()
        audit.refresh_from_db()
        self.assertEqual(order.header, original_header_copy)
        self.assertEqual(contract.content_signature, "unchanged")
        self.assertEqual(contract.header_snapshot["header"], original_header_copy)
        self.assertEqual(audit.detail["code"], self.profile.supplier.code)
        self.assertTrue(BusinessAction.objects.filter(object_id=order.pk, action="supplier.code_corrected").exists())
        other = Supplier.objects.get(company_subject_id="3")
        PurchaseOrder.objects.create(ledger=self.other, number="LATER", supplier_profile=other.supplierledgerprofile_set.get(),
                                     created_by_user_id="manager")
        with self.assertRaisesMessage(DomainError, "后续引用"):
            revert(administrator(), result["batchId"])

    def test_admin_assigns_pending_supplier_and_rejects_stale_update(self):
        self.profile.supplier.name = "待核实的原档案"
        self.profile.supplier.save()
        self.create_batch()
        self.profile.supplier.refresh_from_db()
        body = {"companySubjectId": "1", "expectedVersion": self.profile.supplier.row_version,
                "operationId": str(uuid4())}
        path = f"supplier-relations/suppliers/{self.profile.supplier_id}/company"
        with patch("procurement_management_api.supplier_relations.directory_actions.company_subject",
                   return_value={"companyName": "测试迈杰"}):
            result = self.api("patch", path, body)["item"]
            self.api("patch", path, {**body, "operationId": str(uuid4())}, status=409)
        self.assertEqual(result["companyName"], "测试迈杰")
        self.assertEqual(require_supplier(self.ledger.pk, self.profile.supplier_id).pk, self.profile.pk)


class SupplierDirectoryNumberingTests(TransactionTestCase):
    def test_concurrent_create_uses_global_sequence(self):
        if connection.vendor != "postgresql":
            self.skipTest("requires PostgreSQL advisory locks")
        AppConfigurationRevision.objects.create(key=DIRECTORY_KEY)
        SupplierRegion.objects.create(prefix="18.01", label="浙江 / 杭州", last_sequence=998)

        def create(company):
            try:
                return create_supplier(administrator(), {"operationId": uuid4(), "companySubjectId": company,
                    "regionPrefix": "18.01", "name": "跨公司同名供应商", "contactName": "", "contactPhone": "",
                    "taxNumber": "", "address": "", "cooperationStatus": "合作中"})["code"]
            finally:
                connections.close_all()

        with patch("procurement_management_api.supplier_relations.directory_actions.company_subject",
                   return_value={"companyName": "测试公司"}), ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(create, ("1", "3")))
        self.assertEqual(set(codes), {"18.01.999", "18.01.1000"})
