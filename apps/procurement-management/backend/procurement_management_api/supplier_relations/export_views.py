"""Supplier detail CSV export, including retained historical reference records."""
import csv
import io
import re
from urllib.parse import quote

from django.http import HttpResponse
from rest_framework.views import APIView

from ..access.queries import context
from .import_queries import history_summary, require_supplier
from .serializers import RelationQuery


EXPORT_FIELDS = [
    ('supplier', '供应商'),
    ('type', '往来类型'),
    ('date', '日期'),
    ('no', '单号'),
    ('content', '内容'),
    ('amount', '金额'),
    ('status', '状态'),
    ('buyer', '采购员 / 记录人'),
    ('settlement', '结算方式'),
    ('accountPeriod', '账期'),
    ('paymentMethod', '支付方式'),
    ('contact', '联系人'),
    ('phone', '联系电话'),
    ('note', '备注'),
    ('ledgerCode', '来源账套编号'),
]


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    for row in rows:
        # Prevent spreadsheet formula evaluation when opening user-provided text.
        writer.writerow(["'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "@", "-")) and not re.fullmatch(r"-\d+(\.\d+)?", v) else v for v in row])
    return stream.getvalue().encode("utf-8-sig")


def download(rows, name):
    response = HttpResponse(csv_bytes(rows), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(name)}"
    return response


class SupplierExport(APIView):
    def get(self, request, supplier_id):
        from .queries import records
        from .settlement_profiles import settlement_profile
        from ..catalogs.models import Supplier
        from .import_queries import profiles_for
        ctx = context(request); ctx.require_business()
        serializer = RelationQuery(data=request.query_params); serializer.is_valid(raise_exception=True)
        params = serializer.validated_data
        require_supplier(ctx, supplier_id, params.get("ledgerId"))
        supplier = Supplier.objects.filter(pk=supplier_id).first()
        name = supplier.name if supplier else profiles_for(ctx, supplier_id, params.get("ledgerId")).first().name
        history = history_summary(ctx, supplier_id, params)
        profile = history["profiles"][0] if history and history["profiles"] else {}
        effective = settlement_profile(ctx, supplier_id, params.get("ledgerId"))["effective"]
        data = records(ctx, supplier_id, params)
        rows = []
        names = {str(e.get("userId")): e.get("name") or e.get("rawName") or "" for e in ctx.employees}
        from ..catalogs.models import Ledger
        source_codes = dict(Ledger.objects.values_list("id", "code"))
        def append(kind, day="", number="", content="", amount="", status="", buyer="", note="", ledger_id=None):
            row = {"supplier": name, "settlement": profile.get("settlement") or effective["settlementMethod"] or effective["settlementTerms"], "type": kind, "date": day, "no": number, "content": content, "amount": amount if amount is not None else "", "status": status, "buyer": buyer or profile.get("buyer", ""),
                   "accountPeriod": profile.get("accountPeriod", ""), "paymentMethod": profile.get("paymentMethod", ""), "contact": profile.get("contact", ""), "phone": profile.get("phone", ""), "note": note,
                   "ledgerCode": next((code for pk, code in source_codes.items() if str(pk) == str(ledger_id)), "")}
            rows.append([row[key] for key, _ in EXPORT_FIELDS])
        if profile: append("供应商档案", note=profile.get("note", ""), ledger_id=profile.get("ledgerId"))
        for row in data.get("orders", []): append("采购订单", row["orderDate"], row["number"], row.get("content") or row["number"], row["totalAmount"], row["status"], names.get(row.get("buyerUserId"), row.get("buyerUserId", "")), ledger_id=row.get("ledgerId"))
        for key, kind, day_key, no_key, amount_key in (("invoices", "进项发票", "invoiceDate", "invoiceNumber", "totalAmount"), ("payments", "付款", "paymentDate", "number", "amount"), ("expenses", "采购辅费", "registeredDate", "number", "amount")):
            for row in data.get(key, []): append(kind, row.get(day_key, ""), row.get(no_key, ""), row.get("note") or row.get("category") or kind, row.get(amount_key), row.get("status", ""), note=row.get("note", ""), ledger_id=row.get("ledgerId"))
        for row in data.get("paymentRequests", []):
            kind = {"goods": "采购订单付款申请", "expense": "采购辅费付款申请", "non_order": "非采购付款申请"}.get(row["kind"], "其他往来")
            append(kind, row["requestedDate"], row["number"], row.get("note") or kind, row["amount"], row["status"], row.get("requesterUserId", ""), ledger_id=row.get("ledgerId"))
        for row in [*data.get("inbound", []), *data.get("followups", []), *data.get("imported", [])]:
            append(row["factType"], row["factDate"], row["label"], row.get("content", ""), row.get("amount"), row.get("status", ""), row.get("buyer", ""), row.get("note", ""), ledger_id=row.get("ledgerId"))
        return download([[label for _, label in EXPORT_FIELDS], *rows], f"迈杰供应商往来-{name.replace('/', '_')}.csv")
