from django.db import connection, transaction
from django.utils import timezone

from ..access.permissions import visible_purchases
from ..catalogs.models import Ledger, Supplier, SupplierLedgerProfile
from ..shared.errors import require
from ..shared.services import check_version, signature
from .models import SupplierAgreement, SupplierRelationCommand, SupplierSettlementDefault
from .queries import supplier_for


def execute(ctx, ledger_id, operation_id, data, callback):
    ctx.require_business()
    with transaction.atomic():
        # Serialize shared settlement and agreement mutations across ledgers.
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(73621, 1)")
        digest = signature({"user": ctx.user_id, "operation": str(operation_id), "data": data})
        previous = SupplierRelationCommand.objects.filter(operation_id=operation_id).first()
        if previous:
            require(previous.signature == digest, "操作 ID 已被其他内容使用", code="IDEMPOTENCY_CONFLICT", status=409)
            return previous.result
        result = callback()
        SupplierRelationCommand.objects.create(ledger_id=ledger_id, operation_id=operation_id, signature=digest, result=result, created_by_user_id=ctx.user_id)
        return result


def require_ledger_supplier(ctx, supplier_id, ledger_id):
    profile = supplier_for(ctx, supplier_id, ledger_id).first()
    require(profile is not None, "供应商不存在或无权访问", code="NOT_FOUND", status=404)
    return profile


def save_settlement_default(ctx, supplier_id, data):
    ctx.require_business()
    profile = require_ledger_supplier(ctx, supplier_id, None)
    data = {key: value for key, value in data.items() if key != "ledgerId"}
    def save():
        row = SupplierSettlementDefault.objects.select_for_update().filter(supplier_id=supplier_id).first()
        if row:
            check_version(row, data["expectedVersion"])
        else:
            require(int(data["expectedVersion"]) == 1, "默认结算约定版本无效", code="VERSION_CONFLICT", status=409)
            row = SupplierSettlementDefault(supplier_id=supplier_id, created_by_user_id=ctx.user_id)
        existing = bool(row.pk and SupplierSettlementDefault.objects.filter(pk=row.pk).exists())
        row.settlement_method = data.get("settlementMethod", "")
        row.settlement_terms = data.get("settlementTerms", "")
        from ..settings.policy import option_value
        row.payment_method = option_value(profile.ledger_id, "options.paymentMethods", data.get("paymentMethod", ""), previous=row.payment_method)
        row.note = data.get("note", "")
        row.updated_by_user_id = ctx.user_id
        row.row_version = row.row_version + 1 if existing else 1
        row.save()
        return {"id": str(row.pk), "version": str(row.row_version), "ledgerId": "", "supplierId": str(row.supplier_id)}
    return execute(ctx, None, data["operationId"], {"kind": "settlement-default", "supplierId": str(supplier_id), **data}, save)


def _validate_agreement(data):
    require(data["effectiveTo"] >= data["effectiveFrom"], "有效期结束日期不能早于开始日期")
    if data["metric"] == "amount":
        require(data.get("thresholdAmount") is not None, "金额约定必须填写金额门槛")
    else:
        require(data.get("thresholdQuantity") is not None, "数量约定必须填写数量门槛")
        require(bool(data.get("unit")), "数量约定必须填写单位")


def create_agreement(ctx, data):
    ctx.require_business()
    _validate_agreement(data)
    require_ledger_supplier(ctx, data["supplierId"], None)
    data = {key: value for key, value in data.items() if key != "ledgerId"}
    def save():
        row = SupplierAgreement.objects.create(supplier_id=data["supplierId"], agreement_type=data["agreementType"], metric=data["metric"], threshold_amount=data.get("thresholdAmount"), threshold_quantity=data.get("thresholdQuantity"), item_name=data.get("itemName", ""), item_code=data.get("itemCode", ""), model=data.get("model", ""), unit=data.get("unit", ""), return_amount=data.get("returnAmount"), fulfillment_method=data.get("fulfillmentMethod", ""), effective_from=data["effectiveFrom"], effective_to=data["effectiveTo"], owner_user_id=data.get("ownerUserId", ""), basis=data.get("basis", ""), created_by_user_id=ctx.user_id)
        return {"id": str(row.pk), "version": str(row.row_version)}
    return execute(ctx, None, data["operationId"], {"kind": "agreement-create", **data}, save)


def patch_agreement(ctx, agreement, data):
    require(not agreement.return_category, "请通过返还管控办理该约定", code="RETURN_CONTROL_REQUIRED", status=409)
    ctx.require_business()
    require(agreement.status not in {"requested", "fulfilled", "closed"}, "该合作约定当前不可修改")
    merged = {
        "effectiveFrom": agreement.effective_from,
        "effectiveTo": agreement.effective_to,
        "metric": agreement.metric,
        "thresholdAmount": agreement.threshold_amount,
        "thresholdQuantity": agreement.threshold_quantity,
        "unit": agreement.unit,
    }
    merged.update(data)
    _validate_agreement(merged)
    check_version(agreement, data["expectedVersion"])
    for key, field in [("agreementType", "agreement_type"), ("metric", "metric"), ("thresholdAmount", "threshold_amount"), ("thresholdQuantity", "threshold_quantity"), ("itemName", "item_name"), ("itemCode", "item_code"), ("model", "model"), ("unit", "unit"), ("returnAmount", "return_amount"), ("fulfillmentMethod", "fulfillment_method"), ("effectiveFrom", "effective_from"), ("effectiveTo", "effective_to"), ("ownerUserId", "owner_user_id"), ("basis", "basis")]:
        if key in data:
            setattr(agreement, field, data[key])
    agreement.row_version += 1; agreement.updated_by_user_id = ctx.user_id; agreement.save()
    return {"id": str(agreement.pk), "version": str(agreement.row_version)}


def request_agreement(ctx, agreement, data):
    require(not agreement.return_category, "请通过返还管控办理该约定", code="RETURN_CONTROL_REQUIRED", status=409)
    ctx.require_business()
    check_version(agreement, data["expectedVersion"])
    require(agreement.status == "active", "当前约定不能申请跟进")
    agreement.status = "requested"; agreement.requested_at = timezone.now(); agreement.requested_by_user_id = ctx.user_id; agreement.row_version += 1; agreement.updated_by_user_id = ctx.user_id; agreement.save()
    return {"id": str(agreement.pk), "status": agreement.status, "version": str(agreement.row_version)}


def close_agreement(ctx, agreement, data):
    require(not agreement.return_category, "请通过返还管控办理该约定", code="RETURN_CONTROL_REQUIRED", status=409)
    ctx.require_business()
    check_version(agreement, data["expectedVersion"])
    require(agreement.status != "closed", "合作约定已关闭")
    require(str(data.get("reason", "")).strip(), "关闭合作约定必须填写原因")
    agreement.status = "closed"; agreement.closed_at = timezone.now(); agreement.closed_by_user_id = ctx.user_id; agreement.close_reason = data["reason"].strip(); agreement.row_version += 1; agreement.updated_by_user_id = ctx.user_id; agreement.save()
    return {"id": str(agreement.pk), "status": agreement.status, "version": str(agreement.row_version)}
