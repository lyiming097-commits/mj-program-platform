from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase
from django.urls import Resolver404, resolve
from django.utils import timezone

from ..purchases.models import PurchaseContractVersion, PurchaseOrder, PurchaseOrderLine
from ..supplier_relations.models import SupplierAgreement, SupplierSettlementDefault
from .base import ProcurementMixin


class SupplierRelationsApiTests(ProcurementMixin, TestCase):
    def setUp(self):
        super().setUp()
        today = timezone.localdate()
        self.order = PurchaseOrder.objects.create(
            ledger=self.ledger,
            number="PO-SR-1",
            status="ordered",
            supplier_profile=self.profile,
            buyer_user_id="buyer",
            required_date=today + timedelta(days=5),
            ordered_at=timezone.now(),
            created_by_user_id="buyer",
        )
        PurchaseOrderLine.objects.create(
            ledger=self.ledger,
            order=self.order,
            line_no=1,
            item=self.item,
            item_name=self.item.name,
            item_code=self.item.code,
            model="M-1",
            unit=self.item.unit,
            quantity=Decimal("10.0000"),
            unit_price=Decimal("12.00"),
            line_amount=Decimal("120.000000"),
            created_by_user_id="buyer",
        )
        contract = PurchaseContractVersion.objects.create(
            ledger=self.ledger,
            order=self.order,
            version_no=1,
            content_signature="supplier-relations-test",
            header_snapshot={},
            lines_snapshot=[],
            total_amount=Decimal("120.000000"),
            created_by_user_id="buyer",
        )
        self.order.ordered_contract = contract
        self.order.generated_contract = contract
        self.order.save(update_fields=["ordered_contract", "generated_contract"])

    def test_removed_products_route_preserves_purchase_facts_and_agreements(self):
        overview = self.api("get", f"supplier-relations/{self.profile.supplier_id}/overview?ledgerId={self.ledger.pk}")["item"]
        self.assertEqual(overview["statistics"]["purchaseTotal"], "120.000000")
        supplier_id = str(self.profile.supplier_id)
        with self.assertRaises(Resolver404):
            resolve(f"/api/procurement-management/supplier-relations/{supplier_id}/products")
        orders = self.api("get", f"supplier-relations/{supplier_id}/orders?ledgerId={self.ledger.pk}")["item"]["items"]
        self.assertEqual(orders[0]["id"], str(self.order.pk))
        self.assertEqual(orders[0]["totalAmount"], "120.000000")
        self.assertEqual(Decimal(orders[0]["lines"][0]["quantity"]), Decimal("10"))
        records = self.api("get", f"supplier-relations/{supplier_id}/records")["item"]
        self.assertEqual(records["orders"][0]["id"], str(self.order.pk))
        agreement = self.api(
            "post",
            "supplier-relations/agreements",
            {
                "operationId": str(uuid4()),
                "ledgerId": str(self.ledger.pk),
                "supplierId": supplier_id,
                "agreementType": "rebate",
                "metric": "quantity",
                "thresholdQuantity": "10.0000",
                "itemName": self.item.name,
                "itemCode": self.item.code,
                "model": "M-1",
                "unit": "件",
                "effectiveFrom": timezone.localdate().isoformat(),
                "effectiveTo": (timezone.localdate() + timedelta(days=1)).isoformat(),
            },
            user="buyer",
            status=201,
        )["item"]
        rows = self.api("get", f"supplier-relations/agreements?ledgerId={self.ledger.pk}&supplierId={supplier_id}")["item"]["items"]
        self.assertEqual(rows[0]["progressQuantity"], "10.0000")
        self.assertTrue(rows[0]["achieved"])
        self.assertIsNone(SupplierAgreement.objects.get(pk=agreement["id"]).ledger_id)

    def test_settlement_default_requires_version_and_is_separate_from_catalog_snapshot(self):
        supplier_id = str(self.profile.supplier_id)
        payload = {
            "operationId": str(uuid4()),
            "ledgerId": str(self.ledger.pk),
            "expectedVersion": 1,
            "settlementMethod": "月结",
            "settlementTerms": "月结30天",
            "paymentMethod": "银行转账",
            "note": "供应商往来默认值",
        }
        result = self.api("put", f"supplier-relations/{supplier_id}/settlement-default", payload, user="buyer")["item"]
        self.assertEqual(result["version"], "1")
        self.assertEqual(SupplierSettlementDefault.objects.get(pk=result["id"]).settlement_method, "月结")
        update = {**payload, "operationId": str(uuid4()), "expectedVersion": 1, "settlementMethod": "现金"}
        self.api("put", f"supplier-relations/{supplier_id}/settlement-default", update, user="buyer")
        conflict = {**payload, "operationId": str(uuid4()), "expectedVersion": 1, "settlementMethod": "现金"}
        self.api("put", f"supplier-relations/{supplier_id}/settlement-default", conflict, user="buyer", status=409)

    def test_finance_can_read_but_cannot_write_supplier_defaults(self):
        supplier_id = str(self.profile.supplier_id)
        self.api("get", f"supplier-relations/{supplier_id}/overview?ledgerId={self.ledger.pk}", user="finance")
        self.api(
            "put",
            f"supplier-relations/{supplier_id}/settlement-default",
            {
                "operationId": str(uuid4()),
                "ledgerId": str(self.ledger.pk),
                "expectedVersion": 1,
                "settlementMethod": "月结",
            },
            user="outsider",
            status=403,
        )

    def test_cancelled_orders_do_not_count_toward_agreement_progress(self):
        cancelled = PurchaseOrder.objects.create(
            ledger=self.ledger,
            number="PO-SR-CANCELLED",
            status="cancelled",
            supplier_profile=self.profile,
            buyer_user_id="buyer",
            ordered_at=timezone.now(),
            created_by_user_id="buyer",
        )
        PurchaseOrderLine.objects.create(
            ledger=self.ledger,
            order=cancelled,
            line_no=1,
            item=self.item,
            item_name=self.item.name,
            item_code=self.item.code,
            model="M-1",
            unit=self.item.unit,
            quantity=Decimal("100.0000"),
            unit_price=Decimal("12.00"),
            line_amount=Decimal("1200.00"),
            created_by_user_id="buyer",
        )
        supplier_id = str(self.profile.supplier_id)
        self.api(
            "post",
            "supplier-relations/agreements",
            {
                "operationId": str(uuid4()),
                "ledgerId": str(self.ledger.pk),
                "supplierId": supplier_id,
                "agreementType": "rebate",
                "metric": "amount",
                "thresholdAmount": "500.00",
                "effectiveFrom": timezone.localdate().isoformat(),
                "effectiveTo": (timezone.localdate() + timedelta(days=1)).isoformat(),
            },
            user="buyer",
            status=201,
        )
        row = self.api("get", f"supplier-relations/agreements?ledgerId={self.ledger.pk}&supplierId={supplier_id}")["item"]["items"][0]
        self.assertEqual(row["progressAmount"], "120.000000")
        self.assertFalse(row["achieved"])
