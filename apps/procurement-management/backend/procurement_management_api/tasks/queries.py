from ..shared.serializers import record, wire
from ..shared.services import signature
from ..shared.reading import read_rows


def source_state(task):
    from ..demands.queries import source_attachments

    sources = []
    for link in read_rows(task, "sources", task.sources.select_related("document").order_by("document_id")):
        doc = link.document
        sources.append(
            {
                "document": record(
                    doc,
                    exclude=(
                        "row_version",
                        "created_at",
                        "updated_at",
                        "created_by_user_id",
                        "updated_by_user_id",
                        "detail_template_snapshot",
                        # Preserve signatures approved before execution modes
                        # existed. Only the new route changes the source hash.
                        *(("execution_mode",) if doc.execution_mode == "product_flow" else ()),
                    ),
                ),
                "lines": [record(x, exclude=("entry_source", *(("execution_mode",) if x.execution_mode == doc.execution_mode else ())))
                          for x in read_rows(doc, "lines", doc.lines.order_by("line_no"))],
                "attachments": [dict(id=x.pk, sha256=x.sha256, filename=x.filename) for x in source_attachments(doc)],
            }
        )
    return wire(sources)


def task_signature(task):
    from .classification import intake_product_series
    products = sorted(read_rows(task, "products", task.products.select_related("series")), key=lambda p: str(p.pk))
    product_supplies = [dict(id=str(p.pk), supply=p.supply)
                        for p in products
                        if p.source_product_id]
    series_by_product = intake_product_series(task, products)
    # Only pending reviews depend on the live classification. Preserve all
    # already-approved signatures and their historical series snapshots.
    classification = [dict(id=str(p.pk), seriesId=str(series_by_product[p.pk].pk))
                      for p in products if p.execution_mode != "direct_purchase" and series_by_product[p.pk]
                      and series_by_product[p.pk].source_category_id] if task.status == "pending_review" else []
    # Source hashes predate six-place money. Preserve their canonical spelling
    # for exactly representable legacy values, without changing source facts.
    from decimal import Decimal
    sources = source_state(task)
    for source in sources:
        for line in source['lines']:
            for key, places in (('unitPrice', 4), ('lineAmount', 2)):
                if line.get(key) is not None:
                    value = Decimal(line[key])
                    formatted = format(value, f'.{places}f')
                    if Decimal(formatted) == value:
                        line[key] = formatted
    return signature(
        {
            **({"productSupplies": product_supplies} if product_supplies else {}),
            **({"assignmentSeries": classification} if classification else {}),
            "sources": sources,
            # Frozen legacy value only: changing this hash would invalidate
            # existing intake approvals and BOM runs. New tasks leave it empty.
            "owner": task.owner_user_id,
            # Receipt overrides update live responsibility, never the approved
            # assignment input on which intake and existing BOM runs rely.
            "assignments": [dict(task_product_id=x.task_product_id, purchaser_user_id=(
                                x.signature_purchaser_user_id if x.signature_purchaser_user_id is not None else x.purchaser_user_id))
                            for x in read_rows(task, "signature_assignments", task.assignments.order_by("task_product_id"))],
        }
    )


def task_detail(task, ctx):
    from ..prototype_seed.queries import task_view

    from .intake import intake_series

    from .receipts import receipt_summary
    from ..access.reserve_scope import product_ids
    allowed = product_ids(ctx, task)
    result = record(task)
    result["receiptSummary"] = wire(receipt_summary(task, ctx.user_id, visible_product_ids=allowed))
    from ..settings.timing import timing_payload
    result.update(timing_payload(task))
    from ..workshops.progress import product_detail
    result.update(
        sourceSignature=task_signature(task),
        intakeSeries=intake_series(ctx, task),
        products=[product_detail(x) for x in read_rows(task, "products", task.products.order_by("line_no"))],
        assignments=[record(x, exclude=("signature_purchaser_user_id",)) for x in task.assignments.all()],
        reviews=[record(x) for x in read_rows(task, "reviews", task.reviews.order_by("round_no"))],
        sourceChanges=[record(x) for x in task.source_changes.all()],
        sources=[],
    )
    from ..demands.queries import demand_detail

    result["sources"] = [
        demand_detail(link.document, ctx)
        for link in read_rows(task, "sources", task.sources.select_related("document").order_by("document_id"))
    ]
    result["warehouseFacts"] = [
        record(x) for x in read_rows(task, "current_feedbacks", task.warehouse_feedbacks.filter(is_current=True))
    ]
    original = task_view(task, ctx)
    if original:
        result["prototypeView"] = original
    if allowed is not None:
        ids = {str(pk) for pk in allowed}
        result['products'] = [row for row in result['products'] if row['id'] in ids]
        result['assignments'] = [row for row in result['assignments'] if row['taskProductId'] in ids]
        result['warehouseFacts'] = [row for row in result['warehouseFacts'] if row.get('taskProductId') in ids]
        result['intakeSeries'] = intake_series(ctx, task, products=[row for row in read_rows(task, 'products', task.products.all()) if row.pk in allowed])
        if len(ids) != task.products.count():
            result.pop('prototypeView', None)
            for review in result['reviews']:
                review['assignmentSnapshot'] = [
                    row for row in review['assignmentSnapshot']
                    if str(row.get('taskProductId') or row.get('task_product_id')) in ids
                ]
                review.update(reason="", invalidationReason="", sourceVersions=[])
            result['sourceChanges'] = []
        result['viewScope'] = {'kind': 'own', 'productIds': sorted(ids)}
    return result
