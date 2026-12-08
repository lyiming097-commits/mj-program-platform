import copy
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import django.db.models.deletion
from django.db import migrations, models


READY_KEY = "sales-record-cutover-ready"
DETAIL_SECTION_KEYS = {
    "section2",
    "section3",
    "section4",
    "section5",
    "section6",
    "section7",
}


def _mapping(value):
    return copy.deepcopy(value) if isinstance(value, dict) else {}


def _decimal(value, *, places, maximum):
    try:
        number = Decimal(str(0 if value in (None, "") else value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")
    if not number.is_finite() or number < 0:
        return Decimal("0")
    quantum = Decimal("1").scaleb(-places)
    return min(number, maximum).quantize(quantum, rounding=ROUND_HALF_UP)


def _format_chinese_amount(value):
    digits = ("零", "壹", "贰", "叁", "肆", "伍", "陆", "柒", "捌", "玖")
    small_units = ("", "拾", "佰", "仟")
    big_units = ("", "万", "亿", "兆")
    cents = int((_decimal(
        value,
        places=2,
        maximum=Decimal("99999999999999.99"),
    ) * 100).to_integral_value(rounding=ROUND_HALF_UP))
    integer, decimal = divmod(cents, 100)

    def section_text(section):
        text = ""
        position = 0
        pending_zero = False
        while section > 0:
            digit = section % 10
            if digit == 0:
                if text:
                    pending_zero = True
            else:
                text = (
                    f"{digits[digit]}{small_units[position]}"
                    f"{'零' if pending_zero else ''}{text}"
                )
                pending_zero = False
            section //= 10
            position += 1
        return text

    if integer == 0:
        integer_text = digits[0]
    else:
        sections = []
        while integer > 0:
            sections.insert(0, integer % 10000)
            integer //= 10000
        integer_text = ""
        for index, section in enumerate(sections):
            if section == 0:
                if integer_text and not integer_text.endswith("零"):
                    integer_text += "零"
                continue
            if integer_text and section < 1000 and not integer_text.endswith("零"):
                integer_text += "零"
            unit_index = len(sections) - index - 1
            big_unit = big_units[unit_index] if unit_index < len(big_units) else ""
            integer_text += f"{section_text(section)}{big_unit}"
        integer_text = integer_text.rstrip("零")

    jiao, fen = divmod(decimal, 10)
    if not jiao and not fen:
        return f"{integer_text}元整"
    decimal_text = f"{digits[jiao]}角" if jiao else ""
    if fen:
        decimal_text += f"{'零' if not jiao else ''}{digits[fen]}分"
    return f"{integer_text}元{decimal_text}"


def _canonical_details(value):
    source = _mapping(value)
    result = {}
    buyer_type = str(source.get("buyerType") or "").strip()
    if buyer_type:
        result["buyerType"] = buyer_type
    if "buyerSourceId" in source:
        result["buyerSourceId"] = str(source.get("buyerSourceId") or "").strip()[:128]
    if isinstance(source.get("buyerBusinessInfo"), dict):
        result["buyerBusinessInfo"] = copy.deepcopy(source["buyerBusinessInfo"])
    if "warrantyYears" in source:
        result["warrantyYears"] = source.get("warrantyYears")
    if "amountUppercase" in source:
        result["amountUppercase"] = str(source.get("amountUppercase") or "")

    overrides = source.get("sectionOverrides")
    if isinstance(overrides, dict):
        result["sectionOverrides"] = {
            str(key): str(text or "")
            for key, text in overrides.items()
            if str(key) in DETAIL_SECTION_KEYS
        }

    payment = source.get("payment")
    if isinstance(payment, dict):
        result["payment"] = {
            key: copy.deepcopy(payment[key])
            for key in ("mode", "advancePercent", "manualTerm")
            if key in payment
        }

    delivery = source.get("delivery")
    if isinstance(delivery, dict):
        result["delivery"] = {
            key: copy.deepcopy(delivery[key])
            for key in (
                "date",
                "standardLeadDays",
                "leadTimeText",
                "address",
                "packageRequirement",
                "transportRequirement",
            )
            if key in delivery
        }

    internal = source.get("internal")
    if isinstance(internal, dict):
        result["internal"] = {
            key: str(internal.get(key) or "")
            for key in ("reviewNote", "otherNote")
            if key in internal
        }
    return result


def _backfill_order_lines(OrderLine, order, details):
    rows = details.get("productLines") if isinstance(details, dict) else None
    if not isinstance(rows, list):
        return

    used_ids = {
        str(value or "").strip()
        for value in OrderLine.objects.filter(order_id=order.pk).values_list(
            "crm_product_line_id",
            flat=True,
        )
        if str(value or "").strip()
    }
    records = []
    for index, raw in enumerate(rows):
        if not isinstance(raw, dict):
            continue
        line_id = str(raw.get("id") or "").strip()[:128]
        if line_id and line_id in used_ids:
            continue
        if not line_id:
            line_id = f"legacy-line-{uuid.uuid4().hex}"
        used_ids.add(line_id)
        quantity = _decimal(
            raw.get("quantity"),
            places=3,
            maximum=Decimal("99999999999.999"),
        )
        unit_price = _decimal(
            raw.get("unitPrice", raw.get("salePrice", raw.get("price"))),
            places=2,
            maximum=Decimal("99999999999999.99"),
        )
        raw_amount = raw.get("amount")
        amount = (
            min(quantity * unit_price, Decimal("99999999999999.99")).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            )
            if raw_amount in (None, "")
            else _decimal(
                raw_amount,
                places=2,
                maximum=Decimal("99999999999999.99"),
            )
        )
        records.append(OrderLine(
            order_id=order.pk,
            sort_order=index,
            crm_product_line_id=line_id,
            crm_product_id=str(raw.get("productId") or "").strip()[:128],
            kingdee_code=str(raw.get("kingdeeCode") or raw.get("productCode") or "").strip()[:128],
            product_name=str(raw.get("productName") or raw.get("label") or "").strip()[:255],
            specification=str(raw.get("specModel") or raw.get("specification") or "").strip()[:255],
            brand_model=str(raw.get("brandModel") or "").strip()[:255],
            unit=str(raw.get("unit") or "").strip()[:32],
            quantity=quantity,
            unit_price=unit_price,
            tax_rate=_decimal(
                raw.get("taxRate"),
                places=4,
                maximum=Decimal("100"),
            ),
            amount=amount,
            other_note=str(raw.get("otherNote") or raw.get("remark") or ""),
        ))
    if records:
        OrderLine.objects.bulk_create(records)


def _recalculate_order_amounts(OrderLine, order):
    total = Decimal("0")
    for line in OrderLine.objects.filter(order_id=order.pk).iterator():
        amount = _decimal(
            Decimal(line.quantity or 0) * Decimal(line.unit_price or 0),
            places=2,
            maximum=Decimal("99999999999999.99"),
        )
        if line.amount != amount:
            line.amount = amount
            line.save(update_fields=["amount"])
        total += amount
    return _decimal(
        total,
        places=2,
        maximum=Decimal("99999999999999.99"),
    )


def normalize_sales_record_data(apps, schema_editor):
    Order = apps.get_model("production_order_new_api", "SalesOrderRecord")
    OrderLine = apps.get_model("production_order_new_api", "SalesOrderLine")
    ShipmentLine = apps.get_model("production_order_new_api", "SalesShipmentLine")
    InvoiceAllocation = apps.get_model("production_order_new_api", "SalesInvoiceAllocation")
    PaymentAllocation = apps.get_model("production_order_new_api", "SalesPaymentAllocation")
    ExpenseAllocation = apps.get_model("production_order_new_api", "SalesExpenseAllocation")
    Attachment = apps.get_model("production_order_new_api", "SalesRecordAttachment")
    ConfigurationRevision = apps.get_model("production_order_new_api", "AppConfigurationRevision")

    for order in Order.objects.all().iterator():
        details = _mapping(order.details)
        _backfill_order_lines(OrderLine, order, details)
        contract_amount = _recalculate_order_amounts(OrderLine, order)
        if not isinstance(order.split_product_lines, list) or not order.split_product_lines:
            legacy_split_rows = details.get("splitProductLines")
            if isinstance(legacy_split_rows, list):
                order.split_product_lines = [
                    copy.deepcopy(row)
                    for row in legacy_split_rows
                    if isinstance(row, dict)
                ]

        buyer_business = details.get("buyerBusinessInfo")
        buyer_type = str(details.get("buyerType") or "终端用户").strip()
        buyer_source_id = str(details.get("buyerSourceId") or "").strip()
        if (
            isinstance(buyer_business, dict)
            and buyer_type == "终端用户"
            and (not buyer_source_id or buyer_source_id == str(order.crm_customer_id or ""))
        ):
            customer_snapshot = _mapping(order.crm_customer_snapshot)
            if not isinstance(customer_snapshot.get("businessInfo"), dict):
                customer_snapshot["businessInfo"] = copy.deepcopy(buyer_business)
                order.crm_customer_snapshot = customer_snapshot
        seller_business = details.get("sellerBusinessInfo")
        if isinstance(seller_business, dict):
            company_snapshot = _mapping(order.crm_company_entity_snapshot)
            company_snapshot.update(copy.deepcopy(seller_business))
            order.crm_company_entity_snapshot = company_snapshot
        if not order.buyer_name:
            order.buyer_name = str(details.get("buyerName") or "")[:255]
        candidate_no = str(details.get("contractNo") or "").strip()[:128]
        if (
            not order.order_no
            and candidate_no
            and not Order.objects.exclude(pk=order.pk).filter(order_no=candidate_no).exists()
        ):
            order.order_no = candidate_no

        order.contract_amount = contract_amount
        order.details = _canonical_details(details)
        order.details["amountUppercase"] = _format_chinese_amount(contract_amount)
        order.save(update_fields=[
            "order_no",
            "buyer_name",
            "contract_amount",
            "crm_customer_snapshot",
            "crm_company_entity_snapshot",
            "details",
            "split_product_lines",
        ])

    for row in ShipmentLine.objects.select_related("order_line").all().iterator():
        source_id = ""
        if row.order_line_id and row.order_line is not None:
            source_id = row.order_line.crm_product_line_id or str(row.order_line_id)
        row.source_contract_line_id = str(source_id or "")[:128]
        row.save(update_fields=["source_contract_line_id"])

    InvoiceAllocation.objects.filter(order_id__isnull=True).delete()
    PaymentAllocation.objects.filter(order_id__isnull=True).delete()
    ExpenseAllocation.objects.filter(target_level="order", order_id__isnull=True).delete()

    valid_expense_shape = (
        models.Q(
            target_level="salesperson",
            salesperson_user_id__gt="",
            crm_customer_id="",
            order_id__isnull=True,
        )
        | models.Q(
            target_level="customer",
            crm_customer_id__gt="",
            order_id__isnull=True,
        )
        | models.Q(target_level="order", order_id__isnull=False)
    )
    ExpenseAllocation.objects.exclude(valid_expense_shape).delete()

    for allocation_model in (InvoiceAllocation, PaymentAllocation):
        for row in allocation_model.objects.select_related("order").all().iterator():
            changed = []
            if not row.order_no_snapshot:
                row.order_no_snapshot = row.order.order_no or ""
                changed.append("order_no_snapshot")
            if not row.project_name_snapshot:
                row.project_name_snapshot = row.order.project_name or ""
                changed.append("project_name_snapshot")
            if changed:
                row.save(update_fields=changed)

    for row in ExpenseAllocation.objects.select_related("order").all().iterator():
        snapshot = _mapping(row.order_snapshot)
        if row.order_id:
            order_no = row.order.order_no or ""
            project_name = row.order.project_name or ""
        else:
            order_no = str(snapshot.get("orderNo") or snapshot.get("contractNo") or "")
            project_name = str(
                snapshot.get("projectName")
                or snapshot.get("contractName")
                or snapshot.get("name")
                or ""
            )
        row.order_no_snapshot = order_no[:128]
        row.project_name_snapshot = project_name[:255]
        row.save(update_fields=["order_no_snapshot", "project_name_snapshot"])

    # External-only URLs belonged to the retired CRM import path and cannot be
    # served by the local attachment endpoint.
    Attachment.objects.filter(storage_key="").delete()
    ConfigurationRevision.objects.get_or_create(key=READY_KEY)

    # PostgreSQL defers Django foreign-key checks until transaction commit. The
    # operations below alter tables populated by this backfill, so resolve the
    # queued constraint triggers before schema changes continue.
    schema_editor.connection.check_constraints()


REMOVED_CONSTRAINTS = (
    ("salesexpenseallocation", "chk_sales_exp_alloc_shape"),
    ("salesexpenseallocation", "uniq_sales_exp_alloc_crm"),
    ("salesexpenserecord", "uniq_sales_expense_no"),
    ("salesexpenserecord", "uniq_sales_expense_crm"),
    ("salesinvoiceallocation", "chk_sales_inv_alloc_target"),
    ("salesinvoiceallocation", "uniq_sales_inv_alloc_order"),
    ("salesinvoiceallocation", "uniq_sales_inv_alloc_crm"),
    ("salesinvoicerecord", "uniq_sales_invoice_app_no"),
    ("salesinvoicerecord", "uniq_sales_invoice_crm"),
    ("salesorderline", "chk_sales_line_values"),
    ("salesorderrecord", "uniq_sales_order_crm"),
    ("salesorderrecord", "chk_sales_order_amounts"),
    ("salespaymentallocation", "chk_sales_pay_alloc_target"),
    ("salespaymentallocation", "uniq_sales_pay_alloc_order"),
    ("salespaymentallocation", "uniq_sales_pay_alloc_crm"),
    ("salespaymentrecord", "uniq_sales_payment_record"),
    ("salespaymentrecord", "uniq_sales_payment_crm"),
    ("salesshipmentrecord", "uniq_sales_shipment_no"),
    ("salesshipmentrecord", "uniq_sales_shipment_crm"),
)

REMOVED_FIELDS = (
    ("salesexpenseallocation", "created_at"),
    ("salesexpenseallocation", "crm_contract_id"),
    ("salesexpenseallocation", "order_snapshot"),
    ("salesexpenseallocation", "updated_at"),
    ("salesexpenserecord", "crm_expense_id"),
    ("salesexpenserecord", "expense_no"),
    ("salesexpenserecord", "version"),
    ("salesinvoiceallocation", "created_at"),
    ("salesinvoiceallocation", "crm_contract_id"),
    ("salesinvoiceallocation", "updated_at"),
    ("salesinvoicerecord", "application_no"),
    ("salesinvoicerecord", "crm_invoice_id"),
    ("salesinvoicerecord", "version"),
    ("salesorderline", "cost_price"),
    ("salesorderline", "created_at"),
    ("salesorderline", "crm_product_snapshot"),
    ("salesorderline", "extra"),
    ("salesorderline", "internal_note"),
    ("salesorderline", "standard_lead_days"),
    ("salesorderline", "updated_at"),
    ("salesorderrecord", "assigned_people_snapshot"),
    ("salesorderrecord", "contract_stage"),
    ("salesorderrecord", "crm_contract_id"),
    ("salesorderrecord", "crm_contract_snapshot"),
    ("salesorderrecord", "external_updated_at"),
    ("salesorderrecord", "order_source"),
    ("salesorderrecord", "project_total_amount"),
    ("salesorderrecord", "signing_company"),
    ("salesorderrecord", "status"),
    ("salesorderrecord", "version"),
    ("salesorderrecord", "workflow_stage"),
    ("salespaymentallocation", "created_at"),
    ("salespaymentallocation", "crm_contract_id"),
    ("salespaymentallocation", "updated_at"),
    ("salespaymentrecord", "crm_payment_id"),
    ("salespaymentrecord", "record_no"),
    ("salespaymentrecord", "version"),
    ("salesrecordattachment", "external_attachment_id"),
    ("salesrecordattachment", "external_url"),
    ("salesrecordattachment", "metadata"),
    ("salesshipmentline", "created_at"),
    ("salesshipmentline", "crm_product_snapshot"),
    ("salesshipmentline", "order_line"),
    ("salesshipmentline", "updated_at"),
    ("salesshipmentrecord", "crm_shipment_id"),
    ("salesshipmentrecord", "shipment_no"),
    ("salesshipmentrecord", "version"),
)


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0036_salesshipmentrecord_fields"),
    ]

    operations = [
        *(
            migrations.RemoveConstraint(model_name=model_name, name=name)
            for model_name, name in REMOVED_CONSTRAINTS
        ),
        migrations.RemoveIndex(
            model_name="salesorderrecord",
            name="idx_sales_order_status",
        ),
        migrations.RemoveIndex(
            model_name="salesorderrecord",
            name="idx_sales_order_stage",
        ),
        migrations.RemoveIndex(
            model_name="salesrecordattachment",
            name="idx_sales_attach_external",
        ),
        migrations.AddField(
            model_name="salesexpenseallocation",
            name="order_no_snapshot",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="salesexpenseallocation",
            name="project_name_snapshot",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="salesshipmentline",
            name="source_contract_line_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.RunPython(
            normalize_sales_record_data,
            migrations.RunPython.noop,
        ),
        *(
            migrations.RemoveField(model_name=model_name, name=name)
            for model_name, name in REMOVED_FIELDS
        ),
        migrations.AlterField(
            model_name="salesinvoiceallocation",
            name="order",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="invoice_allocations",
                to="production_order_new_api.salesorderrecord",
            ),
        ),
        migrations.AlterField(
            model_name="salespaymentallocation",
            name="order",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="payment_record_allocations",
                to="production_order_new_api.salesorderrecord",
            ),
        ),
        migrations.AddConstraint(
            model_name="salesexpenseallocation",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        target_level="salesperson",
                        salesperson_user_id__gt="",
                        crm_customer_id="",
                        order__isnull=True,
                    )
                    | models.Q(
                        target_level="customer",
                        crm_customer_id__gt="",
                        order__isnull=True,
                    )
                    | models.Q(target_level="order", order__isnull=False)
                ),
                name="chk_sales_exp_alloc_shape",
            ),
        ),
        migrations.AddConstraint(
            model_name="salesinvoiceallocation",
            constraint=models.UniqueConstraint(
                fields=("invoice", "order"),
                name="uniq_sales_inv_alloc_order",
            ),
        ),
        migrations.AddConstraint(
            model_name="salesorderline",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    quantity__gte=0,
                    unit_price__gte=0,
                    tax_rate__gte=0,
                    tax_rate__lte=100,
                    amount__gte=0,
                ),
                name="chk_sales_line_values",
            ),
        ),
        migrations.AddConstraint(
            model_name="salesorderrecord",
            constraint=models.CheckConstraint(
                condition=models.Q(contract_amount__gte=0),
                name="chk_sales_order_amount",
            ),
        ),
        migrations.AddConstraint(
            model_name="salespaymentallocation",
            constraint=models.UniqueConstraint(
                fields=("payment", "order"),
                name="uniq_sales_pay_alloc_order",
            ),
        ),
    ]
