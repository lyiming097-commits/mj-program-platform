from .material_policy import policy_transaction
from decimal import Decimal
from django.db import transaction
from django.conf import settings
from ..catalogs.models import Ledger, Item, SupplierLedgerProfile
from ..bom.models import MaterialDisposition
from ..access.permissions import (
    visible_purchases,
    visible_tasks,
    require_purchase_writer,
)
from ..shared.services import get_locked, touch, find, number, line_total
from ..shared.errors import require
from ..audit.services import log
from .models import PurchaseOrder, PurchaseOrderLine

from .allocation_services import validate_allocations
from ..purchases.templates import freeze_template


def editable(order):
    require(order.status in ["draft", "returned"], "已提交审批或下单的合同不能编辑")


def participants(ctx, order, *, complete=False, validate_approver=False):
    if order.buyer_user_id:
        ctx.employee(order.buyer_user_id, business=True)
    if order.approver_user_id and validate_approver:
        ctx.employee(order.approver_user_id, approval=True)
    if complete:
        require(
            order.buyer_user_id
            and order.approver_user_id
            and order.supplier_profile_id
            and order.required_date,
            "请补齐供方、采购人、审批人及交期",
        )


@policy_transaction
def save_purchase(ctx, data, pk=None, *, from_registration=False, document_part=None):
    ctx.require_business()
    if pk:
        order = get_locked(visible_purchases(ctx), pk, data["expectedVersion"])
        require_purchase_writer(ctx, order)
        from .material_policy import freeze_order
        freeze_order(ctx, order)
        editable(order)
        require(data["kind"] != "outsource" or order.kind == "outsource", "不能绕过委外登记修改单据类型", code="PRE_OUTSOURCE_REQUIRED", status=409)
        require(order.contract_source != "supplier_upload" or (data["kind"] == "purchase" and str(order.supplier_profile_id) == str(data.get("supplierProfileId"))),
                "供应商原件合同不能更改合同类型或供方，请在原件校对窗口办理", code="SUPPLIER_CONTRACT_LOCKED", status=409)
        require(not order.merge_sources.exists() or (data['kind'] == order.kind and data['purpose'] == order.purpose),
                "已合并采购单的类型及采购用途不能修改", code="MERGED_EXECUTION_LOCKED", status=409)
        require(str(order.ledger_id) == str(data["ledgerId"]), "不能修改采购账套")
        if document_part == 'contract':
            from .document_services import require_order_unchanged, save_contract_draft
            require_order_unchanged(order, data)
            require(data['kind'] == order.kind and data['purpose'] == order.purpose,
                    '采购单的业务类型不可在合同中修改', status=409)
            return save_contract_draft(ctx, pk, {'expectedVersion': data['expectedVersion'],
                'header': data.get('header', {}), 'approverUserId': data.get('approverUserId', '')})
    else:
        require(data["kind"] != "outsource" or from_registration, "委外请先登记，再到委外跟进的单据制作生成委外单", code="PRE_OUTSOURCE_REQUIRED", status=409)
        ledger = find(Ledger, data["ledgerId"])
        require(ledger.enabled, "账套已停用")
        order = PurchaseOrder(
            ledger=ledger, number=number("WW" if data["kind"] == "outsource" else "CGDD"), document_origin="direct", created_by_user_id=ctx.user_id
        )
    require(order.document_origin != "pre_purchase" or (data["kind"] == order.kind and data["purpose"] == order.purpose), "预采购制单的业务类型不可修改", status=409)
    previous_approver = order.approver_user_id
    previous_header = dict(order.header or {})
    for key, field in {
        "kind": "kind",
        "purpose": "purpose",
        "buyerUserId": "buyer_user_id",
        "approverUserId": "approver_user_id",
        "requiredDate": "required_date",
        "header": "header",
        "note": "note",
    }.items():
        if key in data:
            setattr(order, field, data[key])
    order.header = {
        **order.header,
        "buyerSubject": order.ledger.name,
        "buyerSubjectId": order.ledger.subject_id,
    }
    freeze_template(order, previous_header)
    if data.get("requiredDate"):
        order.target_date_snapshot = {"source": "manual", "targetDate": data["requiredDate"].isoformat()}
    profile_id = data.get("supplierProfileId")
    order.supplier_profile = (
        find(SupplierLedgerProfile, profile_id)
        if profile_id
        else None
    )
    if order.supplier_profile_id:
        from ..shared.serializers import record
        from ..settings.policy import require_supplier
        require_supplier(order.ledger_id, order.supplier_profile.supplier_id)

        order.header = {
            **order.header,
            "supplierSnapshot": record(order.supplier_profile.supplier),
            "settlementSnapshot": order.supplier_profile.settlement_snapshot,
        }
    participants(ctx, order, validate_approver=not pk or order.approver_user_id != previous_approver)
    if pk:
        order.generated_contract = None
        order.reviews.filter(status__in=["pending", "approved"]).update(
            status="invalidated"
        )
        touch(order, ctx)
    else:
        order.save()
    old = {str(x.pk): x for x in order.lines.all()}
    from .material_policy import identity, freeze_order
    previous_identities = {key: identity(line) for key, line in old.items()}
    retained = [row["id"] for row in data["lines"] if row.get("id")]
    removed = order.lines.exclude(pk__in=retained)
    require(
        not removed.filter(allocations__isnull=False).exists(),
        "先解除待删除采购行的任务分配",
    )
    merged = bool(pk and order.merge_sources.exists())
    made = order.document_origin == "pre_purchase"
    require(not made or (len(data["lines"]) == len(old) and {str(row.get("id")) for row in data["lines"]} == set(old)), "预采购制单明细不可增删，请撤销后重新制单", status=409)
    require(not merged or not removed.exists(), "已合并明细不能删除，须保留原始来源", code="MERGED_EXECUTION_LOCKED", status=409)
    removed.delete()
    from django.db.models import F

    order.lines.update(line_no=F("line_no") + 1000000)
    keep = set()
    for index, row in enumerate(data["lines"], 1):
        line = (
            old.get(str(row.get("id")))
            if row.get("id")
            else PurchaseOrderLine(
                ledger=order.ledger, order=order, created_by_user_id=ctx.user_id
            )
        )
        require(line is not None, "采购行不属于当前单据")
        require(str(line.pk) not in keep, "采购行重复")
        keep.add(str(line.pk))
        # Stable line IDs keep allocation links; changing quantities still checks the old allocations.
        item = find(Item, row["itemId"]) if row.get("itemId") else None
        disposition = (
            find(MaterialDisposition, row["dispositionId"], ledger_id=order.ledger_id)
            if row.get("dispositionId")
            else line.disposition
            if line.pk and not line._state.adding
            else None
        )
        require(not settings.PRE_PURCHASE_REQUIRE_REGISTRATION or not (disposition and disposition.action == 'purchase') or line.pk in [row.pk for row in old.values()],
            '零部件采购须从预采购余额制单', code='PRE_PURCHASE_REQUIRED', status=409)
        if made:
            require(item and item.pk == line.item_id and disposition == line.disposition and row['quantity'] == line.quantity
                and row['extraStockQuantity'] == line.extra_stock_quantity and row['model'] == line.model and row['unit'] == line.unit,
                '预采购制单的来源、身份及数量只读，请撤销后重新制单', status=409)
        if merged and not line._state.adding:
            require(item and item.pk == line.item_id and disposition == line.disposition,
                    "已合并明细的物料及来源不能修改", code="MERGED_EXECUTION_LOCKED", status=409)
        if disposition:
            from ..tasks.receipts import require_product_received
            require_product_received(disposition.bom_run_line.run.task_product)
            task = disposition.bom_run_line.run.task_product.task
            require(
                visible_tasks(ctx).filter(pk=task.pk).exists() and task.received_at,
                "分流来源未接收或无权访问",
            )
            require(
                disposition.action
                == ("outsource" if order.kind == "outsource" else "purchase"),
                "合同类型与分流方式不一致",
            )
        line.line_no, line.item, line.disposition = index, item, disposition
        line.item_code, line.item_name, line.model, line.brand, line.unit = (
            (item.code, item.name, item.model, item.brand, item.unit)
            if item
            else (
                row["itemCode"],
                row["itemName"],
                row["model"],
                row["brand"],
                row["unit"],
            )
        )
        line.quantity, line.unit_price, line.extra_stock_quantity = (
            row["quantity"],
            row["unitPrice"],
            row["extraStockQuantity"],
        )
        require(line.extra_stock_quantity <= line.quantity, "额外备库不能超过采购量")
        line.line_amount = line_total(
            line.quantity, line.unit_price, maximum="999999999999.9999999999"
        )
        require(line.line_amount <= Decimal("999999999999.999999"), "合同金额超过上限")
        line.required_date, line.note = (
            row["requestedDueDate"] if "requestedDueDate" in row else order.required_date,
            row["note"],
        )
        if not line._state.adding:
            line.row_version += 1
        line.save()
    removed = order.lines.exclude(pk__in=keep)
    require(
        not removed.filter(allocations__isnull=False).exists(),
        "先解除待删除采购行的任务分配",
    )
    removed.delete()
    freeze_order(ctx, order, previous_lines=previous_identities)
    validate_allocations(order)
    from ..settings.purchase_policy import derive_target
    derive_target(order)
    order.save(update_fields=["required_date", "target_date_snapshot"])
    log(ctx, order, "edit_draft" if pk else "create_draft")
    return order
