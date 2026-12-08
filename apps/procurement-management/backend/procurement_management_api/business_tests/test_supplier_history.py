import csv
import io
from decimal import Decimal
from uuid import uuid4

from django.urls import Resolver404, resolve

from ..supplier_relations.import_models import SupplierImportProfile
from ..supplier_relations.models import SupplierRelationCommand
from .supplier_history_fixture import SupplierHistoryMixin
from .test_supplier_relations import SupplierRelationsApiTests


class SupplierHistoryTests(SupplierHistoryMixin, SupplierRelationsApiTests):
    def export(self, supplier_id=None, *, user="buyer", status=200):
        request = self.factory.get(
            f"/api/procurement-management/supplier-relations/{supplier_id or self.profile.supplier_id}/export"
        )
        request.auth_user_id = request.auth_actor_user_id = user
        request.auth_can_use_system_admin = request.auth_is_proxy = False
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, status)
        if status == 200:
            self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
            return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))

    def test_retired_directory_upload_and_batch_routes_are_not_registered(self):
        history = self.historical_record()
        before = (history.profile.row_version, history.batch.row_version,
                  SupplierRelationCommand.objects.count())
        for path in ("summary", "imports/template", "imports/preview", "imports/commit", "imports",
                     f"imports/{history.batch_id}", f"imports/{history.batch_id}/undo"):
            for suffix in ("", "/"):
                with self.subTest(path=path + suffix), self.assertRaises(Resolver404):
                    resolve(f"/api/procurement-management/supplier-relations/{path}{suffix}")
        history.refresh_from_db()
        self.assertTrue(history.active)
        self.assertEqual((history.profile.row_version, history.batch.row_version,
                          SupplierRelationCommand.objects.count()), before)

    def test_history_still_reads_across_ledgers_without_changing_business_totals(self):
        self.historical_record(amount="0.00")
        self.historical_record(ledger=self.other, amount="99.00")
        supplier_id = self.profile.supplier_id
        for ledger in (self.ledger, self.other):
            result = self.api("get", f"supplier-relations/{supplier_id}/overview?ledgerId={ledger.pk}")["item"]
            self.assertEqual(result["statistics"]["purchaseTotal"], "120.00")
            self.assertEqual(result["importSummary"]["recordCount"], 2)
            self.assertEqual(Decimal(result["importSummary"]["totals"]["采购订单"]), Decimal("99.00"))
            rows = self.api("get", f"supplier-relations/{supplier_id}/records?ledgerId={ledger.pk}")["item"]["imported"]
            self.assertEqual({row["ledgerId"] for row in rows}, {str(self.ledger.pk), str(self.other.pk)})
            self.assertEqual({row["amount"] for row in rows}, {"0.00", "99.00"})
        self.api("get", f"supplier-relations/{supplier_id}/records", user="outsider", status=403)

    def test_import_only_details_remain_available(self):
        history = self.historical_record(supplier_name="仅有历史的供应商")
        profile = history.profile
        self.assertIsNone(profile.supplier_id)
        overview = self.api("get", f"supplier-relations/{profile.pk}/overview")["item"]
        self.assertEqual(overview["statistics"]["purchaseTotal"], "0.00")
        self.assertEqual(overview["importSummary"]["profiles"][0]["contact"], "历史联系人")
        self.assertTrue(self.export(profile.pk))

    def test_export_preserves_history_sources_zero_negative_prices_and_formula_protection(self):
        self.historical_record(amount="0.00", content="=1+1", note="@危险公式")
        self.historical_record(number="RETURN-001", amount="-5.00", kind="退货", content="正常冲销")
        self.historical_record(ledger=self.other, number="OTHER-001", amount="10.00")
        before_count = self.order.__class__.objects.count()
        exported = self.export()
        headers = list(exported[0])
        self.assertEqual(headers, ["供应商", "往来类型", "日期", "单号", "内容", "金额", "状态",
                                   "采购员 / 记录人", "结算方式", "账期", "支付方式", "联系人", "联系电话", "备注", "来源账套编号"])
        by_number = {row["单号"]: row for row in exported if row["单号"]}
        self.assertEqual(by_number["HISTORY-001"]["金额"], "0.00")
        self.assertEqual(by_number["HISTORY-001"]["内容"], "'=1+1")
        self.assertEqual(by_number["HISTORY-001"]["备注"], "'@危险公式")
        self.assertEqual(by_number["RETURN-001"]["金额"], "-5.00")
        self.assertEqual(by_number["OTHER-001"]["来源账套编号"], self.other.code)
        self.assertEqual(by_number[self.order.number]["金额"], "120.00")
        self.assertEqual(self.order.__class__.objects.count(), before_count)
        self.export(user="outsider", status=403)

    def test_surviving_mutations_keep_idempotency_and_reject_operation_reuse(self):
        path = f"supplier-relations/{self.profile.supplier_id}/settlement-default"
        data = {"operationId": str(uuid4()), "expectedVersion": 1, "settlementMethod": "月结"}
        first = self.api("put", path, data, user="buyer")
        self.assertEqual(self.api("put", path, data, user="buyer"), first)
        self.api("put", path, {**data, "settlementMethod": "现结"}, user="buyer", status=409)
        self.assertEqual(SupplierRelationCommand.objects.count(), 1)
        self.assertFalse(SupplierImportProfile.objects.exists())
