from .material_policy import policy_transaction
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from ..access.permissions import visible_purchases, require_purchase_writer
from ..shared.services import get_locked, touch, signature, number
from ..shared.errors import require
from ..audit.services import log
from .models import PurchaseContractVersion, PurchaseReview
from .queries import contract_content

from .draft_services import editable, participants
from .allocation_services import validate_allocations


@policy_transaction
def generate_contract(ctx, pk, data):
    order = get_locked(visible_purchases(ctx), pk, data["expectedVersion"])
    from .material_policy import freeze_order
    freeze_order(ctx, order)
    require_purchase_writer(ctx, order)
    editable(order)
    require(order.lines.exists(), "合同至少包含一条物料明细")
    require(order.document_origin != 'pre_purchase' or order.allocations.filter(pre_purchase__isnull=False).exists(), '请先完成采购单制作', status=409)
    if not order.contract_number and order.document_origin != 'legacy':
        order.contract_number = number('CGHT')
        order.save(update_fields=['contract_number'])
    content = contract_content(order, preserve_historical_format=False)
    digest = signature(content)
    current = order.contract_versions.order_by("-version_no").first()
    if current and current.content_signature == digest:
        if order.generated_contract_id != current.pk:
            order.generated_contract = current
            touch(order, ctx)
        return order
    total = sum((x.line_amount for x in order.lines.all()), Decimal(0))
    require(total <= Decimal("999999999999.999999"), "合同总金额超过上限")
    version = PurchaseContractVersion.objects.create(
        ledger=order.ledger,
        order=order,
        version_no=current.version_no + 1 if current else 1,
        content_signature=digest,
        header_snapshot={**content["header"], "allocations": content["allocations"],
                         **({"supplierContract": content["supplierContract"]} if "supplierContract" in content else {})},
        lines_snapshot=content["lines"],
        total_amount=total,
        source=order.contract_source,
        original_attachment=order.supplier_contract_original,
        created_by_user_id=ctx.user_id,
    )
    order.generated_contract = version
    touch(order, ctx)
    log(ctx, order, "generate_contract", {"contractId": str(version.pk)})
    return order


def valid_contract(order, contract_id):
    require(
        str(order.generated_contract_id) == str(contract_id),
        "合同版本已变化，请重新生成并审批",
        code="CONTRACT_CHANGED",
        status=409,
    )
    require(
        order.generated_contract
        and order.generated_contract.content_signature
        == signature(contract_content(order)),
        "合同内容已变化，请重新生成",
        code="CONTRACT_CHANGED",
        status=409,
    )


@policy_transaction
def submit(ctx, pk, data):
    order = get_locked(visible_purchases(ctx), pk, data["expectedVersion"])
    from .material_policy import freeze_order
    freeze_order(ctx, order)
    require_purchase_writer(ctx, order)
    editable(order)
    participants(ctx, order, complete=True)
    valid_contract(order, data["contractId"])
    validate_allocations(order)
    require(
        order.purpose != "task" or order.allocations.exists(),
        "任务采购必须关联已接收任务",
    )
    last = order.reviews.order_by("-round_no").first()
    PurchaseReview.objects.create(
        ledger=order.ledger,
        order=order,
        contract=order.generated_contract,
        round_no=last.round_no + 1 if last else 1,
        submitted_by_user_id=ctx.user_id,
        approver_user_id=order.approver_user_id,
        created_by_user_id=ctx.user_id,
    )
    order.status = "pending"
    touch(order, ctx)
    log(ctx, order, "submit_contract")
    return order


@transaction.atomic
def review(ctx, pk, data):
    ctx.require_approve()
    order = get_locked(visible_purchases(ctx), pk, data["expectedVersion"])
    require(order.status == "pending", "采购合同不在待审批状态")
    valid_contract(order, data["contractId"])
    item = order.reviews.select_for_update(no_key=True).order_by("-round_no").first()
    require(
        item
        and item.status == "pending"
        and item.contract_id == order.generated_contract_id,
        "审批版本不一致",
        status=409,
    )
    require(data["decision"] != "return" or data["note"], "请填写退回原因")
    item.status, order.status = (
        ("approved", "approved")
        if data["decision"] == "approve"
        else ("returned", "returned")
    )
    item.reviewed_by_user_id = ctx.user_id
    item.reason, item.reviewed_at = data["note"], timezone.now()
    item.save()
    touch(order, ctx)
    log(ctx, order, "contract_" + data["decision"], {"note": data["note"]})
    return order


@policy_transaction
def place_order(ctx, pk, data):
    order = get_locked(visible_purchases(ctx), pk, data["expectedVersion"])
    from .material_policy import freeze_order
    freeze_order(ctx, order)
    ctx.require_business()
    require(order.status == "approved", "合同尚未审批通过")
    valid_contract(order, data["contractId"])
    last = order.reviews.order_by("-round_no").first()
    require(
        last
        and last.status == "approved"
        and last.contract_id == order.generated_contract_id
        and last.approver_user_id == order.approver_user_id,
        "当前合同没有有效审批",
        status=409,
    )
    ctx.employee(order.approver_user_id, business=True)
    order.status, order.ordered_contract, order.ordered_at = (
        "ordered",
        order.generated_contract,
        timezone.now(),
    )
    touch(order, ctx)
    log(ctx, order, "place_order")
    from ..supplier_relations.supply_history import learn_order
    learn_order(ctx, order)
    if order.kind == 'outsource':
        from ..warehouse.publications import publish
        publish(order, list(order.lines.values_list('pk', flat=True)), ctx)
    return order
