from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import mimetypes
import re
import unicodedata
from urllib.parse import quote

from django.db.models import Case, Exists, F, Func, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, NullIf
from django.http import FileResponse, JsonResponse
from django.views.decorators.http import require_GET

from crm_api.models import (
    CrmContract, CrmCustomer, CrmExpenseAllocation, CrmExpenseRecord, CrmInvoiceApplication, CrmOpportunity,
    CrmPaymentRecord, CrmShipmentItem, CrmShipmentRecord, Employee,
)
from . import views
from .permissions import CRM_PERMISSION_USER


RELATIONS_PATH = "/api/crm/workbench-customer-relations"
SIGNED_CONTRACT_STATUSES = ("已签订", "已签合同", "已签约")
SIGNED_OPPORTUNITY_STAGES = ("已签合同", "项目签订")
VOID_BILLING_STATUSES = {"已作废", "作废", "void", "cancelled", "canceled"}
AVAILABLE = {key: key != "reminders" for key in ("contracts", "shipments", "invoices", "payments", "expenses", "reminders")}


def _access(request):
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    access = views._crm_request_context(request)
    if not (access["is_admin"] or access.get("permission") == CRM_PERMISSION_USER):
        return JsonResponse({"error": "当前账号无权查看工作中台客户往来"}, status=403)
    return None


def _customers(request):
    return views._filter_customer_management_queryset_for_crm(
        request, CrmCustomer.objects.filter(deleted_at__isnull=True),
    )


def _customer_contracts(customer_id):
    return Q(opportunity__customer_id=customer_id) | Q(opportunity__isnull=True, customer_id=customer_id)


def _contracts(request):
    return views._contract_visible_queryset(
        request, CrmContract.objects.filter(status__in=SIGNED_CONTRACT_STATUSES),
    ).annotate(
        sales_name=Case(
            When(opportunity__isnull=False, assigned_people_initialized=False, then="opportunity__owner"),
            default=F("owner"),
        ),
        sales_user_id=Case(
            When(opportunity__isnull=False, assigned_people_initialized=False, then="opportunity__owner_user_id"),
            When(opportunity__isnull=True, then=Coalesce(NullIf("owner_user_id", Value("")), "created_by")),
            default=F("owner_user_id"),
        ),
    )


def _legacy_orders(request):
    # Historical CRM stores signed contracts directly on opportunities. An
    # existing linked contract keeps its own authoritative workflow status.
    represented = CrmContract.objects.filter(opportunity_id=OuterRef("pk"), deleted_at__isnull=True)
    records = CrmOpportunity.objects.filter(deleted_at__isnull=True, stage__in=SIGNED_OPPORTUNITY_STAGES).exclude(
        Q(status=views.OPPORTUNITY_STATUS_FAILED) | Q(contract_no=""),
    )
    return views._filter_opportunity_queryset_for_crm(request, records).filter(~Exists(represented))


class _NormalizedName(Func):
    function = "normalize"
    template = "%(function)s(%(expressions)s, NFKC)"

    def as_sqlite(self, compiler, connection, **extra_context):
        connection.ensure_connection()
        connection.connection.create_function(
            "crm_normalize_name", 1, lambda value: unicodedata.normalize("NFKC", value or ""), deterministic=True,
        )
        return self.as_sql(compiler, connection, function="crm_normalize_name", template="%(function)s(%(expressions)s)")


def _salesperson_match(contracts, legacy, keyword, *, fuzzy=False):
    employees = Employee.objects.all()
    if fuzzy:
        employees = employees.alias(normalized_name=_NormalizedName("name"))
        contracts = contracts.alias(normalized_name=_NormalizedName("sales_name"))
        legacy = legacy.alias(normalized_name=_NormalizedName("owner"))
        ids = employees.filter(normalized_name__iregex=keyword).values("pk")
        contract_name = legacy_name = Q(normalized_name__iregex=keyword)
    else:
        ids = employees.filter(name__icontains=keyword).values("pk")
        contract_name = Q(sales_name__icontains=keyword)
        legacy_name = Q(owner__icontains=keyword)
    return (
        Exists(contracts.filter(contract_name | Q(sales_user_id__in=ids)))
        | Exists(legacy.filter(legacy_name | Q(owner_user_id__in=ids)))
    )


def _subsequence_pattern(term):
    # Each gap ends at the first occurrence of its next character.
    chars = list(map(re.escape, term))
    return chars[0] + "".join(f"[^{char}]*{char}" for char in chars[1:])


def _list_customers(request, customers):
    contracts = _contracts(request)
    linked = contracts.filter(_customer_contracts(OuterRef("pk")))
    legacy_orders = _legacy_orders(request)
    legacy = legacy_orders.filter(customer_id=OuterRef("pk"))
    invoices = CrmInvoiceApplication.objects.filter(customer_id=OuterRef("pk")).exclude(status=CrmInvoiceApplication.STATUS_VOID)
    payments = CrmPaymentRecord.objects.filter(customer_id=OuterRef("pk")).exclude(status=CrmPaymentRecord.STATUS_VOID)
    expenses = views._expense_visible_queryset(request, CrmExpenseRecord.objects.filter(
        allocations__customer_id=OuterRef("pk"), allocations__target_level=CrmExpenseAllocation.LEVEL_CUSTOMER,
    ))
    customers = customers.filter(Exists(linked) | Exists(legacy) | Exists(invoices) | Exists(payments) | Exists(expenses))
    keyword = (request.GET.get("q") or request.GET.get("customerName") or "").replace("\x00", "").strip()[:255]
    customers = customers.alias(normalized_name=_NormalizedName("name"))
    for term in dict.fromkeys(unicodedata.normalize("NFKC", keyword).split()):
        pattern = _subsequence_pattern(term)
        customers = customers.filter(Q(normalized_name__iregex=pattern) | _salesperson_match(linked, legacy, pattern, fuzzy=True))
    salesperson = (request.GET.get("salesperson") or request.GET.get("salespersonName") or "").replace("\x00", "").strip()[:255]
    if salesperson:
        customers = customers.filter(_salesperson_match(linked, legacy, salesperson))
    page = views._positive_int_query_param(request.GET.get("page"), 1, maximum=100000)
    page_size = views._positive_int_query_param(request.GET.get("pageSize"), 30, maximum=100)
    total = customers.count()
    items = list(customers.order_by("name", "pk").values("name", id=F("pk"))[(page - 1) * page_size:page * page_size])
    customer_ids = [row["id"] for row in items]
    salespeople = defaultdict(set)
    counts = defaultdict(int)
    assigned = contracts.filter(
        Q(opportunity__customer_id__in=customer_ids) | Q(opportunity__isnull=True, customer_id__in=customer_ids),
    ).order_by().values_list(Coalesce("opportunity__customer_id", "customer_id"), "sales_name", "sales_user_id")
    owners = list(assigned)
    owners += list(legacy_orders.filter(customer_id__in=customer_ids).values_list("customer_id", "owner", "owner_user_id"))
    names = dict(Employee.objects.filter(pk__in={row[2] for row in owners if not row[1] and row[2]}).values_list("pk", "name"))
    for customer_id, owner, owner_id in owners:
        counts[customer_id] += 1
        owner = owner or names.get(owner_id)
        if owner:
            salespeople[customer_id].add(owner)
    for row in items:
        row["orderCount"] = counts[row["id"]]
        row["salespeople"] = sorted(salespeople[row["id"]])
    return {
        "items": items, "total": total,
        "page": page, "pageSize": page_size, "totalPages": max(1, (total + page_size - 1) // page_size),
        "hasNext": page * page_size < total,
    }


def _money(value):
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if value is not None else None


def _decimal(value):
    try:
        number = Decimal(str(value))
    except (TypeError, ValueError, InvalidOperation):
        return None
    return number if number.is_finite() and 0 <= number <= views.OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT else None


def _attachment_content_type(value, name):
    content_type = str(value.get("contentType") or value.get("content_type") or "").lower().split(";")[0].strip()
    if not content_type or content_type == "application/octet-stream":
        return mimetypes.guess_type(name)[0]
    return content_type


def _file(value, url):
    if not isinstance(value, dict) or not value.get("path") or not value.get("id"):
        return None
    name = str(value.get("name") or "附件")
    content_type = _attachment_content_type(value, name)
    return {"id": value["id"], "name": name, "url": url, "contentType": content_type,
            "preview": content_type in {"application/pdf", "image/gif", "image/jpeg", "image/png", "image/webp", "image/bmp"}}


def _attachment_url(customer_id, kind, record_id, file_id):
    parts = "/".join(quote(str(part), safe="") for part in (customer_id, kind, record_id, file_id))
    return f"{RELATIONS_PATH}/attachments/{parts}"


def _subject(record_id, *, title, date, no, status, amount=None, order=None, files=(), **extra):
    date = date.strip() if isinstance(date, str) else ""
    return {
        "id": record_id, "title": title or None, "date": date or None,
        "no": no or None, "status": status or None,
        "amount": _money(amount), "orderId": order.pk if order else None,
        "orderNo": (order.contract_no or None) if order else None, "contractIds": [order.pk] if order else [],
        "files": list(files), **extra,
    }


def _billing_rows(customer_id, contracts, legacy, *, kind):
    invoice = kind == "invoices"
    model = CrmInvoiceApplication if invoice else CrmPaymentRecord
    complete = model.STATUS_ISSUED if invoice else model.STATUS_RECEIVED
    totals = defaultdict(Decimal)
    incomplete = set()
    result = []
    for item in model.objects.filter(customer_id=customer_id).exclude(status=model.STATUS_VOID).iterator(chunk_size=100):
        parts = item.contract_items if isinstance(item.contract_items, list) else []
        date = item.invoice_date if invoice else item.payment_date
        no = item.invoice_number if invoice else item.payment_number
        title = item.invoice_type if invoice else item.payment_method
        confirmed = item.status == complete
        referenced = _billing_contract_ids(item.contract_items)
        files = []
        if (isinstance(item.attachment, dict) and item.attachment
                and referenced is not None and referenced <= contracts.keys()):
            file = _file(item.attachment, _attachment_url(customer_id, kind, item.pk, item.attachment.get("id", "")))
            if file:
                files.append(file)
        for index, part in enumerate(parts):
            order = contracts.get(_billing_contract_id(part))
            if order is None:
                continue
            amount = _decimal(part.get("amount"))
            if confirmed:
                if amount is None:
                    incomplete.add(order.pk)
                else:
                    totals[order.pk] += amount
            result.append(_subject(f"{item.pk}:{index}", title=order.project_name or title, date=date, no=no,
                                   status=item.status, amount=amount, order=order, files=files, applied=confirmed,
                                   type="订单开票" if invoice else "订单收款"))
        extra_amount = item.non_contract_amount
        if referenced == set() and not extra_amount:
            extra_amount = item.total_amount
        if extra_amount:
            result.append(_subject(item.pk, title=title, date=date, no=no, status=item.status,
                                   amount=extra_amount, files=files, applied=confirmed,
                                   type="非订单开票" if invoice else "非订单收款"))
    for order in [*contracts.values(), *legacy.values()]:
        details = order.details if isinstance(order.details, dict) else {}
        finance = details.get("finance")
        legacy_rows = finance.get(kind) if isinstance(finance, dict) else None
        if not isinstance(legacy_rows, list):
            continue
        for index, item in enumerate(legacy_rows):
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "").strip()
            if status in VOID_BILLING_STATUSES:
                continue
            confirmed = (status not in {"申请开票", "待财务开票", "待商务交接", "pending"} if invoice
                         else status in {"已完成", "已收款", "商务确认", "confirmed", "completed"})
            amount = _decimal(item.get("amount"))
            if confirmed:
                if amount is None:
                    incomplete.add(order.pk)
                else:
                    totals[order.pk] += amount
            result.append(_subject(f"legacy:{order.pk}:{index}", title=order.project_name or item.get("type" if invoice else "method"),
                                   date=item.get("date"), no=item.get("number"), status=status, amount=amount,
                                   order=order, applied=confirmed, type="历史开票" if invoice else "历史收款"))
    balances = {key: (None if key in incomplete else totals[key]) for key in contracts}
    balances.update({key: (None if key in incomplete else totals.get(key)) for key in legacy})
    return result, balances


def _billing_contract_id(part):
    return str(part.get("contractId") or part.get("contract_id") or "").strip() if isinstance(part, dict) else ""


def _billing_contract_ids(parts):
    if not isinstance(parts, list):
        return None
    ids = {_billing_contract_id(part) for part in parts}
    return None if "" in ids else ids


def _shipment_rows(request, customer_id, contracts):
    visible_ids = set(views._shipment_visible_contract_queryset(request).filter(pk__in=contracts).values_list("pk", flat=True))
    shipments = CrmShipmentRecord.objects.filter(contract_id__in=visible_ids, status=CrmShipmentRecord.STATUS_ACTIVE)
    result = []
    shipped = defaultdict(lambda: defaultdict(Decimal))
    prices = {}
    for item in shipments.prefetch_related("items").iterator(chunk_size=100):
        order = contracts[item.contract_id]
        if order.pk not in prices:
            raw_lines = order.details.get("productLines") if isinstance(order.details, dict) else None
            lines = raw_lines if isinstance(raw_lines, list) else []
            prices[order.pk] = {
                str(line["id"]): _decimal(line.get("salePrice"))
                for line in lines if isinstance(line, dict) and line.get("id")
            }
        summaries = []
        quantity = Decimal(0)
        amounts = []
        for line in item.items.all():
            shipped[order.pk][line.product_line_id] += line.shipped_quantity
            summaries.append(line.product_name)
            quantity += line.shipped_quantity
            price = prices[order.pk].get(line.product_line_id)
            amounts.append(None if price is None else price * line.shipped_quantity)
        amount = sum(amounts, Decimal(0)) if amounts and all(value is not None for value in amounts) else None
        files = _files(item.attachments, customer_id, "shipments", item.pk)
        result.append(_subject(item.pk, title="、".join(filter(None, summaries)) or item.project_name,
                               date=item.shipment_date, no=item.tracking_no, status=item.status, order=order, amount=amount,
                               files=files, quantity=_money(quantity), type="订单发货", company=item.logistics_company))
    return result, shipped, visible_ids


def _files(attachments, customer_id, kind, record_id):
    if not isinstance(attachments, list):
        return []
    return [file for item in attachments if isinstance(item, dict)
            if (file := _file(item, _attachment_url(customer_id, kind, record_id, item.get("id", ""))))]


def _expense_allocations(request, customer_id, contract_ids):
    visible = views._expense_visible_queryset(request).values("pk")
    return CrmExpenseAllocation.objects.filter(expense_id__in=visible).filter(
        Q(target_level=CrmExpenseAllocation.LEVEL_CUSTOMER, customer_id=customer_id)
        | Q(target_level=CrmExpenseAllocation.LEVEL_CONTRACT, contract_id__in=contract_ids),
    )


def _expense_rows(request, customer_id, contracts):
    allocations = _expense_allocations(request, customer_id, contracts).select_related("expense")
    return [
        _subject(row.pk, title=row.expense.name, date=row.expense.expense_date, no=None, status=row.expense.status,
                 amount=row.amount, order=contracts.get(row.contract_id), type=row.expense.expense_type,
                 person=row.salesperson_name, files=_files(row.expense.attachments, customer_id, "expenses", row.expense_id))
        for row in allocations.iterator(chunk_size=100)
    ]


def _order_view(order, shipped, shipment_visible, invoice_amount, payment_amount, salesperson):
    details = order.details if isinstance(order.details, dict) else {}
    products, shipment_quantities = [], []
    shipped_amount = Decimal(0) if shipment_visible else None
    raw_lines = details.get("productLines")
    lines = raw_lines if isinstance(raw_lines, list) else []
    line_ids = [str(line.get("id") or "") for line in lines if isinstance(line, dict)]
    if (not line_ids or len(lines) != len(line_ids) or "" in line_ids
            or len(set(line_ids)) != len(line_ids) or shipped.keys() - set(line_ids)):
        shipment_visible = False
        shipped_amount = None
    for line in (line for line in lines if isinstance(line, dict)):
        line_id = str(line.get("id") or "")
        quantity, price = _decimal(line.get("quantity")), _decimal(line.get("salePrice"))
        shipped_quantity = shipped.get(line_id, Decimal(0)) if shipment_visible and line_id else None
        shipment_quantities.append((quantity, shipped_quantity))
        if shipped_amount is not None:
            if quantity is None or shipped_quantity > quantity or (shipped_quantity and price is None):
                shipped_amount = None
            else:
                shipped_amount += shipped_quantity * (price or Decimal(0))
        products.append({"id": line_id or None, "name": line.get("productName") or None,
                         "model": line.get("specModel") or line.get("brandModel") or None,
                         "unit": line.get("unit") or None, "quantity": _money(quantity), "unitPrice": _money(price),
                         "shippedQuantity": _money(shipped_quantity)})
    due = _money(order.contract_amount)
    shipment_status = _shipment_progress(shipment_quantities)
    if shipment_status == "已完成":
        shipped_amount = order.contract_amount
    title = order.project_name or (order.opportunity.name if order.opportunity_id else "")
    date = order.signing_date or (order.opportunity.contract_signing_date if order.opportunity_id else "")
    order_date = order.opportunity.order_time if order.opportunity_id else ""
    no = order.contract_no or details.get("contractNo")
    invoice = {"due": due, "done": _money(invoice_amount)}
    payment = {"due": due, "done": _money(payment_amount)}
    return {"id": order.pk, "no": no or None, "title": title or None, "date": date or None,
            "signingDate": date or None, "orderDate": order_date or None,
            "amount": due, "status": order.status, "sales": salesperson,
            "shipment": {"due": due, "done": _money(shipped_amount)},
            "invoice": invoice, "payment": payment,
            "productCount": len(products) if isinstance(raw_lines, list) else None,
            "deliveredCount": None, "products": products,
            "nodes": [
                {"key": "contracts", "status": "已签订"},
                {"key": "shipments", "status": shipment_status},
                {"key": "invoices", "status": _progress_status(invoice)},
                {"key": "payments", "status": _progress_status(payment)},
            ],
            "terms": _contract_terms(order, details)}


def _contract_terms(order, details):
    payment = details.get("payment")
    payment_text = ""
    if isinstance(payment, dict):
        percent = _decimal(payment.get("advancePercent"))
        payment_text = payment.get("manualTerm")
        if payment.get("mode") == "standard" and percent is not None and percent <= 100:
            payment_text = f"预付 {percent:f}%，发货前付清余款"
    delivery = details.get("delivery")
    delivery = delivery if isinstance(delivery, dict) else {}
    terms = (
        ("甲方", order.buyer_name or details.get("buyerName")),
        ("乙方", order.seller_name or order.signing_company),
        ("付款方式", payment_text), ("交货日期", delivery.get("date")),
        ("交货时间", delivery.get("leadTimeText")), ("交货地点", delivery.get("address")),
        ("包装要求", delivery.get("packageRequirement")), ("运输要求", delivery.get("transportRequirement")),
    )
    return [{"label": label, "value": value} for label, value in terms if value]


def _detail(request, customer):
    customer_id = customer.pk
    contracts = {row.pk: row for row in _contracts(request).filter(_customer_contracts(customer_id)).select_related("opportunity")}
    legacy = {}
    for opportunity in _legacy_orders(request).filter(customer_id=customer_id):
        record = CrmContract(
            contract_id=f"opportunity:{opportunity.pk}", opportunity=opportunity, project_name=opportunity.name,
            customer_id=customer_id, owner=opportunity.owner, contract_no=opportunity.contract_no,
            contract_amount=opportunity.our_amount, details=opportunity.contract_details,
            signing_date=opportunity.contract_signing_date, signing_company=opportunity.signing_company, status="已签订",
        )
        record.sales_name = opportunity.owner
        record.sales_user_id = opportunity.owner_user_id
        legacy[record.pk] = record
    shipments, shipped, shipment_visible = _shipment_rows(request, customer_id, contracts)
    invoices, invoiced = _billing_rows(customer_id, contracts, legacy, kind="invoices")
    payments, paid = _billing_rows(customer_id, contracts, legacy, kind="payments")
    all_orders = contracts | legacy
    sales_names = dict(Employee.objects.filter(
        pk__in={row.sales_user_id for row in all_orders.values() if not row.sales_name and row.sales_user_id},
    ).values_list("pk", "name"))
    orders = [
        _order_view(order, shipped[order.pk], order.pk in shipment_visible, invoiced[order.pk], paid[order.pk],
                    order.sales_name or sales_names.get(order.sales_user_id))
        for order in all_orders.values()
    ]
    contract_rows = []
    for order in orders:
        contract = all_orders[order["id"]]
        files = _contract_files(contract, customer_id)
        contract_rows.append(_subject(contract.pk, title=order["title"], date=order["date"], no=order["no"],
                                      status=order["status"], amount=contract.contract_amount, order=contract, files=files,
                                      person=order["sales"], type="合同"))
    subjects = {"contracts": contract_rows, "shipments": shipments, "invoices": invoices, "payments": payments,
                "expenses": _expense_rows(request, customer_id, contracts), "reminders": []}
    for kind in ("shipments", "invoices", "payments"):
        _set_order_sequence(subjects[kind], all_orders, kind)
    orders.sort(key=lambda row: (row["orderDate"] or row["date"] or "", row["id"]), reverse=True)
    for rows in subjects.values():
        rows.sort(key=lambda row: (row["date"] or "", row["id"]), reverse=True)
    return {"customer": {"id": customer_id, "name": customer.name}, "orders": orders,
            "subjects": subjects, "available": AVAILABLE}


def _set_order_sequence(rows, orders, kind):
    counts = defaultdict(int)
    balances = {key: order.contract_amount for key, order in orders.items()}
    for row in sorted(rows, key=lambda item: (item["date"] or "", item["id"])):
        order_id = row["orderId"]
        if not order_id:
            continue
        if kind == "shipments" or row["applied"]:
            counts[order_id] += 1
            row["sequence"] = counts[order_id]
        if kind != "shipments":
            balance = balances[order_id]
            amount = _decimal(row["amount"])
            if row["applied"]:
                balance = max(Decimal(0), balance - amount) if balance is not None and amount is not None else None
                balances[order_id] = balance
            row["remaining"] = _money(balance)


def _progress_status(total):
    due, done = total["due"], total["done"]
    if due is None or done is None:
        return "未同步"
    if due > 0 and done >= due:
        return "已完成"
    return "部分完成" if done > 0 else "待处理"


def _shipment_progress(quantities):
    if not quantities or any(due is None or done is None or due < done for due, done in quantities):
        return "未同步"
    if all(due == done for due, done in quantities):
        return "已完成"
    return "部分完成" if any(done > 0 for _, done in quantities) else "待处理"


def _contract_files(contract, customer_id):
    raw_files = views._contract_detail_attachments_from_value(contract.details)
    if contract.opportunity_id:
        opportunity = contract.opportunity
        raw_files += views._contract_attachments_from_value(opportunity.contract_attachment)
        raw_files += views._contract_detail_attachments_from_value(opportunity.contract_details)
        raw_files += views._contract_info_attachments_from_html(opportunity.contract_info)
    files = {}
    for item in raw_files:
        file_id = item.get("id", "")
        if contract.opportunity_id:
            opportunity_id = quote(contract.opportunity_id, safe="")
            url = f"/api/crm/opportunities/{opportunity_id}/contract-attachments/{quote(file_id, safe='')}"
        else:
            url = _attachment_url(customer_id, "contracts", contract.pk, file_id)
        if file := _file(item, url):
            files.setdefault(file["id"], file)
    return list(files.values())


@require_GET
def customer_relations(request):
    denied = _access(request)
    if denied is not None:
        return denied
    customers = _customers(request)
    customer_id = request.GET.get("customerId", "").strip()
    if customer_id:
        customer = customers.only("name").filter(pk=customer_id).first()
        if customer is None:
            return JsonResponse({"error": "客户不存在或当前账号无权查看"}, status=404)
        result = _detail(request, customer)
    else:
        result = _list_customers(request, customers)
    response = JsonResponse({"actorId": views.get_request_permission_user_id(request), **result})
    response["Cache-Control"] = "private, no-store"
    return response


def _download_attachment(attachment, resolve_path, missing):
    disk_path = resolve_path(attachment.get("path"))
    if disk_path is None:
        return missing
    try:
        handle = disk_path.open("rb")
    except (FileNotFoundError, IsADirectoryError):
        return missing
    filename = str(attachment.get("name") or disk_path.name)
    content_type = _attachment_content_type(attachment, filename) or "application/octet-stream"
    response = FileResponse(handle, as_attachment=True, filename=filename, content_type=content_type)
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def customer_relations_attachment(request, customer_id, kind, record_id, attachment_id):
    denied = _access(request)
    if denied is not None:
        return denied
    missing = JsonResponse({"error": "客户往来附件不存在"}, status=404)
    if not _customers(request).filter(pk=customer_id).exists():
        return missing
    contracts = _contracts(request).filter(_customer_contracts(customer_id)).values("pk")
    if kind == "contracts":
        contract = contracts.filter(pk=record_id, opportunity__isnull=True).values("details").first()
        if contract is None:
            return missing
        attachments = views._contract_detail_attachments_from_value(contract["details"])
        attachment = next((row for row in attachments if row.get("id") == attachment_id), None)
        return _download_attachment(attachment, views._contract_attachment_disk_path, missing) if attachment else missing
    if kind == "shipments" and CrmShipmentRecord.objects.filter(
        pk=record_id, contract_id__in=contracts, status=CrmShipmentRecord.STATUS_ACTIVE,
    ).exists():
        return views.shipment_record_attachment(request, record_id, attachment_id)
    if kind == "expenses" and _expense_allocations(request, customer_id, contracts).filter(expense_id=record_id).exists():
        return views.expense_record_attachment(request, record_id, attachment_id)
    if kind in {"invoices", "payments"}:
        invoice = kind == "invoices"
        model = CrmInvoiceApplication if invoice else CrmPaymentRecord
        item = model.objects.filter(pk=record_id, customer_id=customer_id).exclude(status=model.STATUS_VOID).first()
        if item and isinstance(item.attachment, dict) and item.attachment.get("id") == attachment_id:
            expected = _billing_contract_ids(item.contract_items)
            if expected is None:
                return missing
            visible = set(contracts.filter(pk__in=expected).values_list("pk", flat=True))
            if expected == visible:
                resolve_path = views._invoice_attachment_disk_path if invoice else views._payment_attachment_disk_path
                return _download_attachment(item.attachment, resolve_path, missing)
    return missing


@require_GET
def customer_relations_ledger(request, kind):
    denied = _access(request)
    if denied is not None:
        return denied

    if kind == "shipments":
        rows = views._shipment_visible_queryset(request)
        quantities = CrmShipmentItem.objects.filter(shipment_id=OuterRef("pk")).order_by().values("shipment_id")
        quantities = quantities.annotate(quantity=Sum("shipped_quantity")).values("quantity")
        fields = {
            "number": F("tracking_no"),
            "date": F("shipment_date"),
            "subject": F("project_name"),
            "company": F("logistics_company"),
            "contractNo": F("contract_no"),
            "quantity": Subquery(quantities),
        }
    elif kind in {"invoices", "payments"}:
        customers = _customers(request)
        if kind == "invoices":
            rows = CrmInvoiceApplication.objects.exclude(status=CrmInvoiceApplication.STATUS_VOID)
            fields = {"number": F("invoice_number"), "date": F("invoice_date"), "subject": F("invoice_type")}
        else:
            rows = CrmPaymentRecord.objects.exclude(status=CrmPaymentRecord.STATUS_VOID)
            fields = {"number": F("payment_number"), "date": F("payment_date"), "subject": F("payment_method")}
        rows = rows.filter(customer_id__in=customers.values("customer_id"))
        fields.update(company=F("company_name"), amount=F("total_amount"))
    else:
        return JsonResponse({"error": "往来类型不存在"}, status=404)

    customer_name = request.GET.get("customerName", "").strip()[:255]
    if customer_name:
        rows = rows.filter(customer_name__icontains=customer_name)
    page = max(1, views._int(request.GET.get("page"), 1))
    page_size = max(1, min(100, views._int(request.GET.get("pageSize"), 20)))
    total = rows.count()
    rows = rows.values("status", id=F("pk"), customerName=F("customer_name"), **fields)
    return JsonResponse({
        "items": list(rows[(page - 1) * page_size:page * page_size]),
        "page": page,
        "totalPages": max(1, (total + page_size - 1) // page_size),
        "total": total,
    })
