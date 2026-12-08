from decimal import Decimal
from django.db.models import Sum
from ..shared.serializers import record, wire
from ..shared.reading import read_rows
from ..warehouse.models import WarehouseFeedback
from .models import ReturnRequest


def warehouse_fact(line):
    if hasattr(line, "_read_warehouse_fact"):
        return line._read_warehouse_fact
    return WarehouseFeedback.objects.filter(order_line=line, is_current=True).first()


def return_available(line):
    if hasattr(line, "_read_return_available"):
        return line._read_return_available
    from ..warehouse.collaboration_models import WarehousePublication
    if WarehousePublication.objects.filter(order_id=line.order_id).exists():
        return Decimal(0)
    feedback = warehouse_fact(line)
    if not feedback:
        return Decimal(0)
    used = ReturnRequest.objects.filter(order_line=line).exclude(
        status="cancelled"
    ).aggregate(total=Sum("quantity"))["total"] or Decimal(0)
    return max(
        Decimal(0), min(feedback.received_quantity, feedback.abnormal_quantity) - used
    )


def contract_content(order, *, preserve_historical_format=True):
    header = {
        "number": order.number,
        "kind": order.kind,
        "purpose": order.purpose,
        "ledgerId": str(order.ledger_id),
        "buyerUserId": order.buyer_user_id,
        "approverUserId": order.approver_user_id,
        "supplierProfileId": str(order.supplier_profile_id)
        if order.supplier_profile_id
        else None,
        "requiredDate": order.required_date,
        "header": order.header,
        "note": order.note,
    }
    if order.contract_number:
        header['number'] = order.contract_number
        header['purchaseOrderNumber'] = order.number
    lines = [
        record(
            x,
            exclude=(
                "created_at",
                "updated_at",
                "created_by_user_id",
                "updated_by_user_id",
                "row_version",
            ),
        )
        for x in read_rows(order, 'contract_lines', order.lines.order_by("line_no"))
    ]
    # Widening numeric columns must not invalidate signed historical evidence.
    # Retain the exact saved spelling only while the numeric fact is unchanged.
    previous = (order.generated_contract or order.ordered_contract) if preserve_historical_format else None
    historical = {str(row['id']): row for row in previous.lines_snapshot} if previous else {}
    for line in lines:
        original = historical.get(str(line['id']), {})
        for key in ('unitPrice', 'lineAmount'):
            if line.get(key) is not None and original.get(key) is not None and Decimal(line[key]) == Decimal(original[key]):
                line[key] = original[key]
    notes = order.header.get('contractLineNotes', {})
    for line in lines:
        if str(line['id']) in notes:
            line['note'] = notes[str(line['id'])]
    allocations = list(read_rows(order, 'contract_allocations',
        order.allocations.order_by(
            "order_line_id", "task_product_id", "allocation_kind"
        ).values(
            "order_line_id",
            "task_id",
            "task_product_id",
            "disposition_id",
            "quantity",
            "allocation_kind",
        )
    ))
    if order.document_origin == 'pre_purchase':
        allocations = list(read_rows(order, 'contract_allocations', order.allocations.order_by('order_line_id', 'task_product_id', 'allocation_kind', 'pre_purchase_id').values(
            'order_line_id', 'task_id', 'task_product_id', 'disposition_id', 'quantity', 'allocation_kind',
            'pre_purchase_id', 'source_required_date', 'source_registered_at')))
    content = {"header": header, "lines": lines, "allocations": allocations}
    # Keep old generated-contract signatures byte-for-byte compatible.
    if order.contract_source == "supplier_upload":
        content["supplierContract"] = {
            "number": order.supplier_contract_number,
            "originalId": str(order.supplier_contract_original_id),
            "snapshot": order.supplier_contract_snapshot,
        }
    return wire(content)


def purchase_detail(order, ctx):
    from ..prototype_seed.queries import purchase_view
    if not hasattr(order, "_read_warehouse_publication"):
        from .read_model import prepare_purchase_page
        prepare_purchase_page([order], ctx)

    result = record(order)
    if order.supplier_profile_id:
        from ..supplier_relations.company_scope import code_correction
        original_code = ((order.header or {}).get("supplierSnapshot") or {}).get("code")
        correction = code_correction(order.supplier_profile.supplier, original_code)
        if correction:
            result["supplierCodeCorrection"] = correction
    result['purchaseOrderNumber'] = order.number
    result['contractNumber'] = order.contract_number or (order.number if order.contract_versions.exists() else '')
    from .merge_models import PurchaseMergeSource
    from ..access.permissions import visible_purchases
    source = order._read_merge_source if hasattr(order, "_read_merge_source") else PurchaseMergeSource.objects.filter(source=order).first()
    def can_view(pk):
        if hasattr(order, "_read_visible_merge_ids"):
            return pk in order._read_visible_merge_ids
        return visible_purchases(ctx).filter(pk=pk).exists()
    if source:
        # Historical access and permission to see the successor are checked separately.
        result.update(lines=source.snapshot["lines"], allocations=source.snapshot["allocations"],
            contracts=[record(x) for x in read_rows(order, "contract_versions", order.contract_versions.order_by("version_no"))],
            reviews=[record(x) for x in read_rows(order, "reviews", order.reviews.order_by("round_no"))], followups=[], returns=[],
            mergedInto={"id": str(source.target_id), "number": source.target.number}
                if can_view(source.target_id) else None)
        return result
    result["mergeSources"] = [{"id": str(link.source_id), "number": link.source.number}
        for link in order.merge_sources.all() if can_view(link.source_id)]
    from ..settings.timing import timing_payload, timeliness
    result.update(timing_payload(order))
    from ..warehouse.collaboration_models import WarehousePublication
    publication = order._read_warehouse_publication if hasattr(order, "_read_warehouse_publication") else WarehousePublication.objects.filter(order=order).first()
    result['warehousePublication'] = record(publication) if publication else None
    result["lines"] = []
    for line in read_rows(order, "lines", order.lines.order_by("line_no")):
        row = record(line)
        fact = warehouse_fact(line)
        row.update(
            warehouse=record(fact) if fact else None,
            returnAvailable=str(return_available(line)),
            timeliness=timeliness(line.required_date or order.required_date, order.ledger_id,
                completed=order.status == "cancelled" or bool(fact and fact.qualified_quantity >= line.quantity)),
        )
        result["lines"].append(row)
    from .source_quantities import assigned
    line_sources = {line.pk: (assigned(line, 'received_quantity'), assigned(line)) for line in order.lines.all()}
    source_rows = list(order.allocations.all()) if 'allocations' in getattr(order, '_prefetched_objects_cache', {}) else list(order.allocations.select_related('task', 'task_product', 'pre_purchase'))
    from .source_amounts import source_amounts
    from ..shared.money import text as money_text
    line_models = {line.pk: line for line in order.lines.all()}
    for entry in source_rows:
        entry.order_line = line_models[entry.order_line_id]
    allocated_amounts = source_amounts(order, source_rows)
    result.update(
        allocations=[{**record(x), 'amount': money_text(allocated_amounts[str(x.pk)]), 'orderNumber': x.task.number, 'productName': x.task_product.item_name,
            'sourcePath': x.pre_purchase.source_path if x.pre_purchase_id else '',
            'receivedQuantity': str(line_sources.get(x.order_line_id, ({}, {}))[0].get(x.pk, 0)),
            'qualifiedQuantity': str(line_sources.get(x.order_line_id, ({}, {}))[1].get(x.pk, 0))} for x in source_rows],
        contracts=[record(x) for x in read_rows(order, "contract_versions", order.contract_versions.order_by("version_no"))],
        reviews=[record(x) for x in read_rows(order, "reviews", order.reviews.order_by("round_no"))],
        followups=[record(x) for x in order.followups.all()],
        returns=[return_detail(x, ctx) for x in order.returns.all()],
    )
    original = purchase_view(order)
    if original:
        result["prototypeView"] = original
    return result


def return_detail(item, ctx):
    result = record(item)
    result["resolutions"] = [record(x) for x in item.resolutions.all()]
    return result
