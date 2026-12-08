from decimal import Decimal
import re

from django.db import transaction
from django.utils import timezone

from ..models import (
    Contract,
    ContractApprovalLevel,
    ContractApprovalTask,
    ContractFee,
    ContractLine,
    ContractReview,
    BusinessSetting,
    OrderProduct,
    ProductionOrder,
    WorkflowRecord,
)
from . import DomainError
from .crm_customers import assert_customer_match, model_customer_identity, normalize_customer_identity
from .orders import as_decimal, create_product_stages, parse_date, sync_derived_workshop_tasks
from .settings import (
    contract_signing_unit_profile,
    contract_signing_unit_options,
    ensure_default_settings,
    setting_value,
    validate_contract_signing_unit,
    validate_contract_product_type,
    validate_setting_option,
)


DEFAULT_APPROVAL_LEVELS = [
    {"code": "handler", "name": "组长审批", "approvers": "业务员直属组长", "mode": "直属领导审批"},
    {"code": "leader", "name": "商务审批", "approvers": "商务代表", "mode": "代表公司审批"},
]
VOID_APPROVAL_LEVELS = [
    {"code": "business", "name": "商务审核", "approvers": "商务", "mode": "代表公司审批"},
    {"code": "business-leader", "name": "商务主管审核", "approvers": "商务主管", "mode": "上级同意"},
]
CONTRACT_STAGES = [
    ("type", "第1阶段：合同类型和签约单位"),
    ("basic", "第2阶段：基础信息"),
    ("products", "第3阶段：产品明细"),
    ("fees", "第4阶段：订单辅助费用"),
    ("payment", "第5阶段：付款方式"),
    ("delivery", "第6阶段：发货信息"),
    ("clauses", "第7阶段：其他格式条款"),
]
CONTRACT_STAGE_IDS = {item[0] for item in CONTRACT_STAGES}
FINAL_REVIEW_STAGE = "final"
CLAUSE_KEYS = ["quality", "invoice", "custodySignoff", "ownershipTransfer", "breach", "forceMajeure", "dispute", "other"]
MANUAL_PAYMENT_PATTERN = re.compile(r"月结|节点|验收|签收|分期|其他|手工")
CONTRACT_NO_PATTERN = re.compile(r"^HT-(\d{8})-(\d{2,})$")


def _standard_contract_config():
    ensure_default_settings()
    return BusinessSetting.objects.get(key="contract_template").value


def _contract_signing_unit_profile(contract):
    """Use the immutable contract copy, with a legacy-record fallback."""
    stored = getattr(contract, "signing_unit_profile", None)
    if isinstance(stored, dict) and str(stored.get("fullName") or "").strip():
        return stored
    return contract_signing_unit_profile(getattr(contract, "signing_unit", ""))


def _is_crm_project_order(order):
    extra = order.extra if isinstance(getattr(order, "extra", None), dict) else {}
    project = extra.get("crmProject")
    return bool(
        isinstance(project, dict)
        and str(project.get("opportunityId") or project.get("id") or "").strip()
    )


def _normalize_verified_crm_signing_profile(payload, signing_unit):
    """Validate the CRM profile installed by the HTTP verification boundary."""
    entity_id = str(payload.get("crmCompanyEntityId") or "").strip()
    profile = payload.get("signingUnitProfile")
    if not entity_id and not isinstance(profile, dict):
        return None
    if not entity_id:
        raise DomainError("请选择CRM我司主体", code="CRM_COMPANY_ENTITY_REQUIRED")
    if not isinstance(profile, dict) or str(profile.get("source") or "").strip().lower() != "crm":
        raise DomainError("CRM我司主体快照无效", code="CRM_COMPANY_ENTITY_INVALID")

    profile_entity_id = str(profile.get("crmCompanyEntityId") or "").strip()
    if profile_entity_id != entity_id:
        raise DomainError(
            "CRM我司主体引用不一致",
            code="CRM_COMPANY_ENTITY_MISMATCH",
            status=409,
        )

    normalized = {
        "source": "crm",
        "crmCompanyEntityId": entity_id,
        "category": str(profile.get("category") or "").strip(),
        "fullName": str(profile.get("fullName") or "").strip(),
        "title": str(profile.get("title") or "销售合同").strip(),
        "taxNo": str(profile.get("taxNo") or "").strip(),
        "bank": str(profile.get("bank") or "").strip(),
        "account": str(profile.get("account") or "").strip(),
        "bankLine": str(profile.get("bankLine") or "").strip(),
        "address": str(profile.get("address") or "").strip(),
        "phone": str(profile.get("phone") or "").strip(),
        "deliveryLeadTime": str(profile.get("deliveryLeadTime") or "").strip(),
        "productMode": str(profile.get("productMode") or "standard").strip(),
        "snapshotAt": str(profile.get("snapshotAt") or "").strip(),
    }
    required = ("fullName", "taxNo", "bank", "account", "bankLine", "address", "phone")
    if any(not normalized[key] for key in required):
        raise DomainError("CRM我司主体资料不完整", code="CRM_COMPANY_ENTITY_INVALID")
    if normalized["fullName"] != str(signing_unit or "").strip():
        raise DomainError(
            "CRM我司主体与签约单位不一致",
            code="CRM_COMPANY_ENTITY_MISMATCH",
            status=409,
        )
    return normalized


def _standard_lead_days(contract):
    line_days = [line.standard_lead_days for line in contract.lines.all() if line.standard_lead_days]
    if line_days:
        return max(line_days)
    ensure_default_settings()
    value = BusinessSetting.objects.get(key="standard_lead_days").value
    return max(1, int(value.get("default") or 25))


def _approval_levels():
    return setting_value("contract_approval", {}).get("defaultLevels") or DEFAULT_APPROVAL_LEVELS


def _void_config():
    value = setting_value("contract_void", {})
    return {
        "operatorRoles": value.get("operatorRoles") or ["handler", "manager"],
        "levels": value.get("levels") or VOID_APPROVAL_LEVELS,
    }


def _validate_contract_number(contract, value, proposed_sign_date):
    if not value:
        return
    match = CONTRACT_NO_PATTERN.fullmatch(value)
    if not match:
        raise DomainError("合同编号必须使用 HT-YYYYMMDD-序号 格式", code="INVALID_CONTRACT_NO")
    reference_date = proposed_sign_date or contract.proposed_sign_date or timezone.localdate()
    if match.group(1) != reference_date.strftime("%Y%m%d"):
        raise DomainError("合同编号日期必须与拟签日期一致", code="CONTRACT_NO_DATE_MISMATCH")
    if Contract.objects.filter(contract_no=value).exclude(pk=contract.pk).exists():
        raise DomainError("合同编号已存在", code="CONTRACT_NO_EXISTS", status=409)


def _next_contract_number(contract, reference_date):
    prefix = f"HT-{reference_date.strftime('%Y%m%d')}-"
    serials = []
    for value in Contract.objects.select_for_update().filter(contract_no__startswith=prefix).exclude(pk=contract.pk).values_list("contract_no", flat=True):
        match = CONTRACT_NO_PATTERN.fullmatch(value or "")
        if match:
            serials.append(int(match.group(2)))
    return f"{prefix}{max(serials, default=0) + 1:02d}"


def _catalog_process_hours(product_no):
    catalog = setting_value("product_catalog", {}).get("products") or []
    item = next((row for row in catalog if str(row.get("code") or "") == product_no), {})
    hours = item.get("processHours") if isinstance(item.get("processHours"), dict) else {}
    return {
        key: float(as_decimal(hours.get(key) or 0, f"{label}工时"))
        for key, label in {"sheet": "钣金", "wood": "木工", "assembly": "装配"}.items()
    } if hours else {}


def _product_execution_values(item, product=None, previous_product_type=None):
    def value(key, current, default=""):
        return item.get(key) if key in item else (current if product else default)

    attachments = value("customFiles", product.attachments if product else [], [])
    submitted_custom = item.get("customRequirements") if isinstance(item.get("customRequirements"), dict) else None
    existing_custom = product.custom_requirements if product and isinstance(product.custom_requirements, dict) else {}
    # Contract lines are the editable source before acceptance. Keep the
    # structured customization fields on the execution product as well so
    # product detail, workshop and delivery views see the same snapshot.
    custom_requirements = {
        **existing_custom,
        **(submitted_custom or {}),
    }
    if attachments:
        custom_requirements["files"] = list(attachments) if isinstance(attachments, list) else []
    return {
        "name": str(value("productName", product.name if product else "") or "").strip(),
        "specification": str(value("specification", product.specification if product else "") or ""),
        "product_type": validate_contract_product_type(
            value("productType", product.product_type if product else "standard", "standard"),
            previous=previous_product_type,
        ) if previous_product_type is not None else validate_contract_product_type(
            value("productType", product.product_type if product else "standard", "standard"),
        ),
        "quantity": as_decimal(value("quantity", product.quantity if product else 1, 1), "合同数量", minimum=Decimal("0.001")),
        "unit": str(value("unit", product.unit if product else "件", "件") or "").strip(),
        "unit_price": as_decimal(value("unitPrice", product.unit_price if product else 0, 0), "合同单价"),
        "cost_price": as_decimal(value("costPrice", product.cost_price if product else 0, 0), "合同成本价"),
        "requirement": str(value("description", product.requirement if product else "") or ""),
        "remark": str(value("remark", product.remark if product else "") or ""),
        "attachments": attachments if isinstance(attachments, list) else [],
        "custom_requirements": custom_requirements,
    }


def _accepted_product_changes(product, values):
    labels = {
        "name": "名称",
        "specification": "规格",
        "product_type": "产品类型",
        "quantity": "数量",
        "unit": "单位",
        "unit_price": "销售单价",
        "cost_price": "成本价",
        "requirement": "定制说明",
        "remark": "备注",
        "attachments": "定制附件",
    }
    return [label for field, label in labels.items() if getattr(product, field) != values[field]]


def _product_removal_blockers(product):
    blockers = []
    checks = [
        (product.execution_batches, "节点执行批次"),
        (product.shipment_items, "发货明细"),
        (product.finance_task_items, "开票或收款任务"),
        (product.payment_allocations, "收款核销"),
        (product.expense_allocations, "费用分摊"),
        (product.urge_tasks, "催办任务"),
        (product.split_items, "拆单明细"),
        (product.workflow_records, "产品过程记录"),
    ]
    blockers.extend(label for manager, label in checks if manager.exists())
    if product.workshop_tasks.exclude(status="queued").exists() or product.workshop_tasks.filter(
        reservations__status__in={"planned", "locked", "delayed"},
    ).exists():
        blockers.append("车间排产")
    return blockers


def _contract_shipping_requirements(contract):
    fees = {fee.name: fee for fee in contract.fees.all()}

    def fee_requirement(name, none_text, required_label):
        fee = fees.get(name)
        if not fee:
            return none_text, 0.0, True
        owner = "供方承担" if fee.owner == "我方承担" else "客户承担"
        required = fee.owner in {"我方承担", "费用暂不确定"} or (fee.amount or 0) > 0
        text = f"需要{required_label}，费用{owner}" if required else none_text
        return text, float(fee.amount or 0), fee.owner == "费用暂不确定" or fee.amount is None

    unload, unload_amount, unload_unknown = fee_requirement("卸货费用", "无需卸货", "卸货")
    upstairs, upstairs_amount, upstairs_unknown = fee_requirement("搬楼费用", "无需上楼", "上楼")
    installation, installation_amount, installation_unknown = fee_requirement("安装费用", "无需安装", "安装")
    freight = fees.get("运输费用")
    fee_owner = "供方承担" if freight and freight.owner == "我方承担" else "客户承担"
    fee_amount = float(freight.amount or 0) if freight else 0.0
    fee_unknown = not freight or freight.owner == "费用暂不确定" or freight.amount is None
    current = contract.order.shipping_requirements if isinstance(contract.order.shipping_requirements, dict) else {}
    logistics_modes = setting_value("logistics_modes", ["物流发货"])
    logistics_unit = current.get("logisticsUnit")
    if logistics_unit not in logistics_modes:
        logistics_unit = logistics_modes[0]
    return {
        "logisticsUnit": logistics_unit,
        "transportRequirement": str(contract.delivery_info.get("transportRequirement") or ""),
        "address": str(contract.delivery_info.get("address") or contract.customer_address or ""),
        "contact": contract.customer_contact,
        "phone": contract.customer_phone,
        "unload": unload,
        "unloadFeeAmount": unload_amount,
        "unloadFeeUnknown": unload_unknown,
        "upstairs": upstairs,
        "upstairsFeeAmount": upstairs_amount,
        "upstairsFeeUnknown": upstairs_unknown,
        "installation": installation,
        "installationFeeAmount": installation_amount,
        "installationFeeUnknown": installation_unknown,
        "feeOwner": fee_owner,
        "feeAmount": fee_amount,
        "feeUnknown": fee_unknown,
    }


def _contract_line_snapshot(line):
    """Build the immutable product payload used by contract approvals.

    ContractLine stores the commercial values, while the linked OrderProduct
    owns execution-facing data (custom requirements, attachments, BOM-derived
    hours and split definitions).  Approval must cover both representations;
    otherwise those fields could change without invalidating the final review.
    """
    product = None
    if line.product_id:
        try:
            product = line.product
        except OrderProduct.DoesNotExist:
            # A legacy contract line may outlive its execution product.  Keep
            # the commercial line auditable instead of failing approval reads.
            product = None
    custom_requirements = (
        product.custom_requirements
        if product and isinstance(product.custom_requirements, dict)
        else {}
    )
    product_attachments = (
        product.attachments
        if product and isinstance(product.attachments, list)
        else line.custom_files
    )
    process_hours = (
        product.process_hours
        if product and isinstance(product.process_hours, dict)
        else {}
    )
    catalog_snapshot = (
        custom_requirements.get("catalogSnapshot")
        if isinstance(custom_requirements.get("catalogSnapshot"), dict)
        else {}
    )
    bom_snapshot = (
        custom_requirements.get("bom")
        or custom_requirements.get("bomSnapshot")
        or custom_requirements.get("BOM")
        or catalog_snapshot.get("bom")
        or {}
    )
    split_items = []
    if product:
        split_items = [{
            "id": item.id,
            "splitNo": item.split_no,
            "sequence": item.sequence,
            "category": item.category,
            "subCategory": item.sub_category,
            "code": item.code,
            "name": item.name,
            "brand": item.brand,
            "source": item.source,
            "owner": item.owner,
            "quantity": float(item.quantity),
            "unit": item.unit,
            "currentStep": item.current_step,
            "stepIndex": item.step_index,
            "processHours": item.process_hours if isinstance(item.process_hours, dict) else {},
            "drawings": item.drawings if isinstance(item.drawings, list) else [],
            "extra": item.extra if isinstance(item.extra, dict) else {},
        } for item in product.split_items.all()]
    return {
        "productNo": line.product_id or "",
        "productName": line.product_name,
        "quantity": float(line.quantity),
        "unit": line.unit,
        "unitPrice": float(line.unit_price),
        "costPrice": float(line.cost_price),
        "amount": float(line.amount),
        "productCode": line.product_code,
        "taxRate": float(line.tax_rate),
        "standardLeadDays": line.standard_lead_days,
        "customFiles": line.custom_files if isinstance(line.custom_files, list) else [],
        "description": line.description,
        "remark": line.remark,
        # Execution/product data is part of the approval contract even though
        # it is persisted on OrderProduct rather than ContractLine.
        "customRequirements": custom_requirements,
        "attachments": product_attachments if isinstance(product_attachments, list) else [],
        "processHours": process_hours,
        "catalogSnapshot": catalog_snapshot,
        "bom": bom_snapshot if isinstance(bom_snapshot, (dict, list)) else {},
        "splitMode": product.split_mode if product else "none",
        "splitItems": split_items,
    }


def _contract_stage_snapshot(contract, stage_id):
    if stage_id == "type":
        return {
            "contractNo": contract.contract_no or "",
            "contractType": contract.contract_type,
            "signingUnit": contract.signing_unit,
            "signingUnitProfile": _contract_signing_unit_profile(contract),
            "attachments": contract.attachments,
        }
    if stage_id == "basic":
        return {
            "proposedSignDate": contract.proposed_sign_date.isoformat() if contract.proposed_sign_date else "",
            "customerName": contract.customer_name,
            "crmCustomerId": contract.crm_customer_id,
            "crmCustomerSnapshot": contract.crm_customer_snapshot,
            "customerContact": contract.customer_contact,
            "customerPhone": contract.customer_phone,
            "customerAddress": contract.customer_address,
            "projectName": contract.project_name,
        }
    if stage_id == "products":
        return [{
            **_contract_line_snapshot(line),
            # Keep the stage snapshot's original decimal-string contract for
            # fields consumed by existing approval/audit tooling.
            "quantity": str(line.quantity),
            "unitPrice": str(line.unit_price),
            "costPrice": str(line.cost_price),
            "taxRate": str(line.tax_rate),
            "specification": line.specification,
            "brand": line.brand,
            "productType": line.product_type,
        } for line in contract.lines.all()]
    if stage_id == "fees":
        return [{
            "name": fee.name,
            "owner": fee.owner,
            "amount": None if fee.amount is None else str(fee.amount),
            "budgetDetail": fee.budget_detail,
            "note": fee.note,
        } for fee in contract.fees.all()]
    if stage_id == "payment":
        return {"paymentTerms": contract.payment_terms, "paymentPercent": str(contract.payment_percent), "paymentPlan": contract.payment_plan}
    if stage_id == "delivery":
        return {
            "deliveryDate": contract.delivery_date.isoformat() if contract.delivery_date else "",
            "deliveryInfo": contract.delivery_info,
        }
    if stage_id == "clauses":
        return {key: str(contract.clauses.get(key) or "") for key in CLAUSE_KEYS}
    return {}


def _contract_stage_missing(contract, stage_id):
    missing = []
    if stage_id == "type":
        if not contract.contract_no:
            missing.append("合同编号")
        if not contract.contract_type:
            missing.append("合同类型")
        if contract.contract_type == "standard" and not contract.signing_unit:
            missing.append("签约单位")
    elif stage_id == "basic":
        if not contract.proposed_sign_date:
            missing.append("拟签日期")
        if not contract.customer_name:
            missing.append("客户名称")
        if not contract.project_name:
            missing.append("项目名称")
    elif stage_id == "products":
        if not contract.lines.exists():
            missing.append("产品明细")
        for line in contract.lines.all():
            label = line.product_name or "未命名产品"
            if not line.product_name or not line.unit or line.quantity <= 0 or line.unit_price <= 0:
                missing.append(f"{label}名称、单位、数量或销售单价")
            if line.product_type == "custom" and not line.description.strip() and not line.custom_files:
                missing.append(f"{label}定制内容或附件")
    elif stage_id == "fees":
        required_names = {"运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用"}
        actual_names = {fee.name for fee in contract.fees.all()}
        if not required_names.issubset(actual_names):
            missing.append("五类辅助费用")
        for fee in contract.fees.all():
            if fee.owner == "费用暂不确定" or fee.amount is None:
                missing.append(f"{fee.name}承担方或预算")
    elif stage_id == "payment":
        if not contract.payment_terms:
            missing.append("付款方式")
        if contract.payment_plan.get("mode") == "manual" and not str(contract.payment_plan.get("manualTerm") or "").strip():
            missing.append("手工付款约定")
    elif stage_id == "delivery":
        if not contract.delivery_date:
            missing.append("交货日期")
        labels = {"leadTimeText": "交货时间说明", "address": "收货地址和收货人", "packageRequirement": "包装要求", "transportRequirement": "运输要求"}
        for key, label in labels.items():
            if not str(contract.delivery_info.get(key) or "").strip():
                missing.append(label)
    elif stage_id == "clauses":
        for key in CLAUSE_KEYS:
            if not str(contract.clauses.get(key) or "").strip():
                missing.append(key)
    return missing


def _risk_reviews(contract):
    risks = []
    lines = list(contract.lines.all())
    low_price = [{"productCode": line.product_code, "productName": line.product_name, "unitPrice": str(line.unit_price), "costPrice": str(line.cost_price)} for line in lines if line.unit_price > 0 and line.cost_price > 0 and line.unit_price < line.cost_price]
    if low_price:
        risks.append(("risk_low_price", "低价审批", low_price))
    custom_lines = [{"productCode": line.product_code, "productName": line.product_name, "customFiles": line.custom_files, "description": line.description} for line in lines if line.product_type == "custom"]
    if custom_lines:
        risks.append(("risk_custom_files", "定制附件审批", custom_lines))
    supplier_fees = [{"name": fee.name, "amount": None if fee.amount is None else str(fee.amount), "budgetDetail": fee.budget_detail} for fee in contract.fees.all() if fee.owner == "我方承担"]
    if supplier_fees:
        risks.append(("risk_fees", "辅助费用审批", supplier_fees))
    standard_days = _standard_lead_days(contract)
    if contract.proposed_sign_date and contract.delivery_date:
        actual_days = max(0, (contract.delivery_date - contract.proposed_sign_date).days)
        if actual_days < standard_days:
            risks.append(("risk_delivery", "交货期加急审批", {"proposedSignDate": contract.proposed_sign_date.isoformat(), "deliveryDate": contract.delivery_date.isoformat(), "standardDays": standard_days, "actualDays": actual_days}))
    manual_payment = contract.payment_plan.get("mode") == "manual" or bool(MANUAL_PAYMENT_PATTERN.search(contract.payment_terms or ""))
    if manual_payment:
        risks.append(("risk_payment", "付款方式审批", _contract_stage_snapshot(contract, "payment")))
    standard_clauses = (_standard_contract_config().get("clauses") or {})
    changed_clauses = {key: {"standard": str(standard_clauses.get(key) or ""), "current": str(contract.clauses.get(key) or "")} for key in CLAUSE_KEYS if str(contract.clauses.get(key) or "") != str(standard_clauses.get(key) or "")}
    if changed_clauses:
        risks.append(("risk_clauses", "格式条款审批", changed_clauses))
    risks.append(("risk_profit", "内部毛利审批", {"internalData": contract.internal_data, "totalAmount": str(contract.total_amount)}))
    if contract.contract_type == "nonstandard":
        risks.append(("risk_nonstandard", "非标合同分级审批", {"contractType": contract.contract_type, "attachments": contract.attachments}))
    return risks


def _contract_snapshot(contract):
    return {
        "contractNo": contract.contract_no or "",
        "contractType": contract.contract_type,
        "signingUnit": contract.signing_unit,
        "signingUnitProfile": _contract_signing_unit_profile(contract),
        "customerName": contract.customer_name,
        "projectName": contract.project_name,
        "proposedSignDate": contract.proposed_sign_date.isoformat() if contract.proposed_sign_date else "",
        "deliveryDate": contract.delivery_date.isoformat() if contract.delivery_date else "",
        "paymentTerms": contract.payment_terms,
        "paymentPlan": contract.payment_plan,
        "deliveryInfo": contract.delivery_info,
        "totalAmount": float(contract.total_amount),
        "clauses": contract.clauses,
        "internalData": contract.internal_data,
        "attachments": contract.attachments,
        "signedFiles": contract.signed_files,
        "stages": {stage_id: _contract_stage_snapshot(contract, stage_id) for stage_id, _label in CONTRACT_STAGES},
        "lines": [_contract_line_snapshot(line) for line in contract.lines.all()],
        "fees": [{"name": fee.name, "owner": fee.owner, "amount": None if fee.amount is None else float(fee.amount)} for fee in contract.fees.all()],
    }


def _validate_contract(contract):
    missing = [f"{label}：{'、'.join(_contract_stage_missing(contract, stage_id))}" for stage_id, label in CONTRACT_STAGES if _contract_stage_missing(contract, stage_id)]
    if not str(contract.internal_data.get("grossProfit") or "").strip():
        missing.append("内部毛利")
    if not str(contract.internal_data.get("reviewNote") or "").strip():
        missing.append("内部补充说明")
    if missing:
        raise DomainError("合同信息不完整：" + "、".join(missing), code="CONTRACT_INCOMPLETE")


def _review_matches(review, snapshot):
    return review.status == "approved" and review.content_snapshot == snapshot


def _reset_review(review, snapshot, category, actor_name):
    review.category = category
    review.status = "pending"
    review.reason = ""
    review.content_snapshot = snapshot
    review.submitted_by = actor_name
    review.submitted_at = timezone.now()
    review.completed_at = None
    review.save()
    review.levels.all().delete()
    _create_review_levels(review, _approval_levels())
    return review


def _sync_contract_approval_state(contract):
    active_risks = {stage_id: snapshot for stage_id, _label, snapshot in _risk_reviews(contract)}
    required = [("contract", stage_id, _contract_stage_snapshot(contract, stage_id)) for stage_id, _label in CONTRACT_STAGES]
    required += [("risk", stage_id, snapshot) for stage_id, snapshot in active_risks.items()]
    required.append(("contract", FINAL_REVIEW_STAGE, _contract_snapshot(contract)))
    approved = all(
        ContractReview.objects.filter(
            contract=contract,
            kind=kind,
            stage_id=stage_id,
            status="approved",
            content_snapshot=snapshot,
        ).exists()
        for kind, stage_id, snapshot in required
    )
    if approved:
        contract.status = "approved"
        contract.approved_at = timezone.now()
    elif contract.status not in {"draft", "rejected", "signed", "void_reviewing", "void"}:
        contract.status = "reviewing"
        contract.approved_at = None
    contract.save(update_fields=["status", "approved_at", "updated_at"])
    return approved


@transaction.atomic
def save_contract(order_no, payload, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    order_crm_id, order_crm_snapshot, order_crm_name = model_customer_identity(order)
    contract, _created = Contract.objects.select_for_update().get_or_create(
        order=order,
        defaults={
            "customer_name": order.customer,
            "crm_customer_id": order_crm_id,
            "crm_customer_snapshot": order_crm_snapshot,
            "payment_terms": order.payment_terms,
            "delivery_date": order.ship_date,
            "total_amount": order.total_amount,
            "created_by": actor_name or actor_id,
        },
    )
    if contract.status in {"reviewing", "approved", "signed", "void_reviewing", "void"}:
        raise DomainError("当前合同状态不允许修改", code="CONTRACT_LOCKED", status=409)
    contract_crm_id, contract_crm_snapshot, contract_crm_name = normalize_customer_identity(
        payload,
        fallback_id=contract.crm_customer_id or order_crm_id,
        fallback_snapshot=contract.crm_customer_snapshot or order_crm_snapshot,
        fallback_name=contract.customer_name or order_crm_name or order.customer,
    )
    is_internal_order = str(order.order_type or "").strip().lower() in {"internal", "内部", "内部订单"}
    if is_internal_order:
        # Internal demand contracts never represent an external customer.
        # Normalize direct callers as well as HTTP requests.
        contract_crm_id = ""
        contract_crm_snapshot = {}
        contract_crm_name = "内部需求"
        payload = {**payload, "customerName": "内部需求"}
    if order_crm_id and contract_crm_id and order_crm_id != contract_crm_id:
        raise DomainError("合同客户与订单CRM客户不一致", code="CRM_CUSTOMER_MISMATCH", status=409)
    if contract_crm_id:
        contract.crm_customer_id = contract_crm_id
        contract.crm_customer_snapshot = contract_crm_snapshot
        if contract_crm_name:
            payload = {**payload, "customerName": contract_crm_name}
    before_stage_snapshots = {stage_id: _contract_stage_snapshot(contract, stage_id) for stage_id, _label in CONTRACT_STAGES}
    before_risks = {stage_id: snapshot for stage_id, _label, snapshot in _risk_reviews(contract)}
    before_internal_data = {key: value for key, value in contract.internal_data.items() if not key.startswith("_")}
    previous_contract_type = contract.contract_type
    previous_signing_unit = contract.signing_unit
    previous_signing_unit_profile = (
        dict(contract.signing_unit_profile)
        if isinstance(contract.signing_unit_profile, dict)
        else {}
    )
    previous_payment_plan = contract.payment_plan if isinstance(contract.payment_plan, dict) else {}
    editable_stage = str(contract.internal_data.get("_editableStage") or "")
    mappings = {
        "contractType": "contract_type",
        "signingUnit": "signing_unit",
        "customerName": "customer_name",
        "customerContact": "customer_contact",
        "customerPhone": "customer_phone",
        "customerAddress": "customer_address",
        "projectName": "project_name",
        "paymentTerms": "payment_terms",
    }
    for source, target in mappings.items():
        if source in payload:
            value = str(payload[source] or "").strip()
            setattr(contract, target, value or None if target == "contract_no" else value)
    if contract.contract_type not in {"standard", "nonstandard"}:
        raise DomainError("合同类型无效", code="INVALID_CONTRACT_TYPE")
    crm_project_order = _is_crm_project_order(order)
    crm_signing_profile = None
    if contract.contract_type == "standard":
        crm_signing_profile = _normalize_verified_crm_signing_profile(
            payload,
            contract.signing_unit,
        )
    if contract.contract_type == "standard" and crm_project_order:
        if (
            crm_signing_profile is None
            and not _created
            and previous_contract_type == "standard"
            and contract.signing_unit == previous_signing_unit
            and str(previous_signing_unit_profile.get("source") or "").strip().lower() == "crm"
        ):
            crm_signing_profile = previous_signing_unit_profile
        if crm_signing_profile is None and (
            _created
            or previous_contract_type != "standard"
            or contract.signing_unit != previous_signing_unit
        ):
            raise DomainError("请选择CRM我司主体", code="CRM_COMPANY_ENTITY_REQUIRED")

    if (
        _created
        and contract.contract_type == "standard"
        and "signingUnit" not in payload
        and not crm_project_order
    ):
        # Direct API callers may omit the optional field; choose the first
        # configured label instead of relying on a stale model default.
        contract.signing_unit = contract_signing_unit_options()[0]
    if (
        contract.contract_type == "standard"
        and crm_signing_profile is None
        and (_created or "signingUnit" in payload or previous_contract_type != "standard")
    ):
        if not _created and previous_contract_type == "standard":
            contract.signing_unit = validate_contract_signing_unit(
                contract.signing_unit,
                previous=previous_signing_unit,
            )
        else:
            contract.signing_unit = validate_contract_signing_unit(contract.signing_unit)
    # Snapshot the selected legal entity while the contract is still
    # editable.  Once review starts the contract is locked, so subsequent
    # settings changes cannot alter the seller identity of an approved file.
    if contract.contract_type == "standard" and crm_signing_profile is not None:
        contract.signing_unit_profile = crm_signing_profile
    elif contract.contract_type == "standard":
        # This is an editable local draft. Always resolve the selected label
        # from current settings so changing A -> B cannot retain A's snapshot.
        contract.signing_unit_profile = contract_signing_unit_profile(contract.signing_unit)
    else:
        contract.signing_unit_profile = {}
    if "deliveryDate" in payload:
        contract.delivery_date = parse_date(payload.get("deliveryDate"), "交付日期")
    if "proposedSignDate" in payload:
        contract.proposed_sign_date = parse_date(payload.get("proposedSignDate"), "拟签日期")
    if "contractNo" in payload:
        contract_no = str(payload.get("contractNo") or "").strip()
        if not contract_no and contract.proposed_sign_date:
            contract_no = _next_contract_number(contract, contract.proposed_sign_date)
        _validate_contract_number(contract, contract_no, contract.proposed_sign_date)
        contract.contract_no = contract_no or None
    if "paymentPercent" in payload:
        contract.payment_percent = as_decimal(payload.get("paymentPercent"), "付款比例")
        if contract.payment_percent > Decimal("100"):
            raise DomainError("付款比例不能超过 100%", code="INVALID_PAYMENT_PERCENT")
    if "clauses" in payload:
        if not isinstance(payload["clauses"], dict):
            raise DomainError("合同条款格式错误", code="INVALID_CLAUSES")
        contract.clauses = payload["clauses"]
    if "paymentPlan" in payload:
        if not isinstance(payload["paymentPlan"], dict):
            raise DomainError("付款方案格式错误", code="INVALID_PAYMENT_PLAN")
        payment_plan = payload["paymentPlan"]
        mode = str(payment_plan.get("mode") or "standard").strip()
        if mode not in {"standard", "preset", "manual"}:
            raise DomainError("付款方案无效", code="INVALID_PAYMENT_PLAN")
        if mode == "preset":
            preset_term = str(payment_plan.get("presetTerm") or "").strip()
            if previous_payment_plan.get("mode") == "preset":
                preset_term = validate_setting_option(
                    "contract_payment_terms", preset_term, "合同付款方式",
                    previous=previous_payment_plan.get("presetTerm"), code="INVALID_CONTRACT_PAYMENT_TERMS",
                )
            else:
                preset_term = validate_setting_option(
                    "contract_payment_terms", preset_term, "合同付款方式",
                    code="INVALID_CONTRACT_PAYMENT_TERMS",
                )
            if str(contract.payment_terms or "").strip() != preset_term:
                raise DomainError("合同付款方式与预设方案不一致", code="PAYMENT_PLAN_MISMATCH")
            payment_plan = {**payment_plan, "mode": "preset", "source": "preset", "presetTerm": preset_term}
        contract.payment_plan = payment_plan
    if "deliveryInfo" in payload:
        if not isinstance(payload["deliveryInfo"], dict):
            raise DomainError("发货信息格式错误", code="INVALID_DELIVERY_INFO")
        contract.delivery_info = payload["deliveryInfo"]
    if "internalData" in payload:
        if not isinstance(payload["internalData"], dict):
            raise DomainError("合同内部数据格式错误", code="INVALID_INTERNAL_DATA")
        contract.internal_data = payload["internalData"]
    if "attachments" in payload:
        contract.attachments = payload["attachments"] if isinstance(payload["attachments"], list) else []
    if is_internal_order:
        contract.customer_name = "内部需求"
        contract.crm_customer_id = ""
        contract.crm_customer_snapshot = {}
    contract.updated_by = actor_name or actor_id
    contract.save()

    if "lines" in payload:
        if not isinstance(payload["lines"], list):
            raise DomainError("合同产品明细格式错误", code="INVALID_CONTRACT_LINES")
        total = Decimal("0")
        if not payload["lines"]:
            raise DomainError("合同至少需要一个产品", code="CONTRACT_LINE_REQUIRED")
        previous_line_types = {
            line.product_id: line.product_type
            for line in contract.lines.all()
            if line.product_id
        }
        retained_product_numbers = set()
        prepared_lines = []
        for index, item in enumerate(payload["lines"]):
            if not isinstance(item, dict):
                raise DomainError("合同产品明细格式错误", code="INVALID_CONTRACT_LINES")
            product_no = str(item.get("productNo") or item.get("productCode") or f"{order.order_no}-P{index + 1:02d}").strip()
            if product_no in retained_product_numbers:
                raise DomainError(f"合同产品编号 {product_no} 不能重复", code="DUPLICATE_CONTRACT_PRODUCT")
            product = order.products.filter(product_no=product_no).first()
            values = _product_execution_values(
                item,
                product,
                previous_product_type=previous_line_types.get(product_no),
            )
            quantity = values["quantity"]
            price = values["unit_price"]
            cost_price = values["cost_price"]
            amount = quantity * price
            if not product:
                if order.accepted_at:
                    raise DomainError("订单接单后不能在合同中新增执行产品", code="ORDER_PRODUCTS_LOCKED", status=409)
                if OrderProduct.objects.filter(product_no=product_no).exists():
                    raise DomainError(f"产品编号 {product_no} 已被其他订单使用", code="PRODUCT_NO_EXISTS", status=409)
            elif order.accepted_at:
                changed_fields = _accepted_product_changes(product, values)
                if changed_fields:
                    raise DomainError(
                        f"订单接单后不能修改合同产品的{'、'.join(changed_fields)}",
                        code="ORDER_PRODUCTS_LOCKED",
                        status=409,
                    )
            if product and (product.invoice_completed_amount > amount or product.payment_completed_amount > amount):
                raise DomainError("合同产品金额不能小于已开票或已收款金额", code="CONTRACT_AMOUNT_BELOW_COMPLETED", status=409)
            prepared_lines.append((index, item, product_no, product, values, amount))
            retained_product_numbers.add(product_no)
            total += amount
        if order.accepted_at and order.products.exclude(product_no__in=retained_product_numbers).exists():
            raise DomainError("订单接单后不能删除合同执行产品", code="ORDER_PRODUCTS_LOCKED", status=409)
        removable_products = list(order.products.exclude(product_no__in=retained_product_numbers)) if not order.accepted_at else []
        for product in removable_products:
            blockers = _product_removal_blockers(product)
            if blockers:
                raise DomainError(
                    f"产品 {product.product_no} 已有关联的{'、'.join(blockers)}，不能从合同中删除",
                    code="CONTRACT_PRODUCT_DELETE_BLOCKED",
                    status=409,
                )

        contract.lines.all().delete()
        for index, item, product_no, product, values, amount in prepared_lines:
            tax_rate = as_decimal(
                item.get("taxRate") if item.get("taxRate") not in {None, ""} else 13,
                "税率",
            )
            if tax_rate > Decimal("100"):
                raise DomainError("税率不能超过 100%", code="INVALID_TAX_RATE")
            try:
                standard_lead_days = int(item.get("standardLeadDays") or 0)
            except (TypeError, ValueError) as exc:
                raise DomainError("标准货期必须是非负整数", code="INVALID_STANDARD_LEAD_DAYS") from exc
            if standard_lead_days < 0:
                raise DomainError("标准货期必须是非负整数", code="INVALID_STANDARD_LEAD_DAYS")
            if not product:
                process_hours = _catalog_process_hours(product_no)
                product = OrderProduct.objects.create(
                    product_no=product_no,
                    order=order,
                    sequence=index,
                    name=values["name"],
                    specification=values["specification"],
                    product_type=values["product_type"],
                    quantity=values["quantity"],
                    unit=values["unit"],
                    unit_price=values["unit_price"],
                    cost_price=values["cost_price"],
                    due_date=contract.delivery_date,
                    requirement=values["requirement"],
                    remark=values["remark"],
                    attachments=values["attachments"],
                    custom_requirements=values["custom_requirements"],
                    process_hours=process_hours,
                )
                create_product_stages(product)
            product.sequence = index
            product.name = values["name"]
            product.specification = values["specification"]
            product.product_type = values["product_type"]
            product.quantity = values["quantity"]
            product.unit = values["unit"]
            product.unit_price = values["unit_price"]
            product.cost_price = values["cost_price"]
            product.due_date = contract.delivery_date or product.due_date
            product.requirement = values["requirement"]
            product.remark = values["remark"]
            product.attachments = values["attachments"]
            product.custom_requirements = values["custom_requirements"]
            product.save()
            if product.process_hours:
                sync_derived_workshop_tasks(order, product, None, actor_id=actor_id, actor_name=actor_name)
            ContractLine.objects.create(
                contract=contract,
                product=product,
                sequence=index,
                product_name=values["name"],
                product_code=str(item.get("productCode") or product.product_no).strip(),
                specification=values["specification"],
                product_type=values["product_type"],
                brand=str(item.get("brand") or ""),
                quantity=values["quantity"],
                unit=values["unit"],
                unit_price=values["unit_price"],
                cost_price=values["cost_price"],
                tax_rate=tax_rate,
                standard_lead_days=standard_lead_days,
                amount=amount,
                custom_files=values["attachments"],
                description=values["requirement"],
                remark=values["remark"],
            )
        if not order.accepted_at:
            order.products.filter(pk__in=[product.pk for product in removable_products]).delete()
        contract.total_amount = total
        contract.save(update_fields=["total_amount", "updated_at"])
        order.total_amount = total
        order.cost_amount = sum((values["quantity"] * values["cost_price"] for _index, _item, _no, _product, values, _amount in prepared_lines), Decimal("0"))
        order.save(update_fields=["total_amount", "cost_amount", "updated_at"])

    if "fees" in payload:
        if not isinstance(payload["fees"], list):
            raise DomainError("合同费用格式错误", code="INVALID_CONTRACT_FEES")
        previous_fee_owners = {fee.name: fee.owner for fee in contract.fees.all()}
        contract.fees.all().delete()
        for item in payload["fees"]:
            name = str(item.get("name") or "").strip()
            if name in previous_fee_owners:
                owner = validate_setting_option(
                    "contract_fee_owners", item.get("owner") or "费用暂不确定", "合同费用承担方",
                    previous=previous_fee_owners[name], code="INVALID_CONTRACT_FEE_OWNER",
                )
            else:
                owner = validate_setting_option(
                    "contract_fee_owners", item.get("owner") or "费用暂不确定", "合同费用承担方",
                    code="INVALID_CONTRACT_FEE_OWNER",
                )
            raw_amount = item.get("amount")
            ContractFee.objects.create(
                contract=contract,
                name=name,
                owner=owner,
                amount=None if raw_amount in {None, ""} else as_decimal(raw_amount, "费用预算"),
                budget_detail=item.get("budgetDetail") if isinstance(item.get("budgetDetail"), dict) else {},
                note=str(item.get("note") or ""),
            )
    contract.refresh_from_db()
    contract = Contract.objects.prefetch_related("lines", "fees").get(pk=contract.pk)
    changed_stages = [stage_id for stage_id, _label in CONTRACT_STAGES if before_stage_snapshots[stage_id] != _contract_stage_snapshot(contract, stage_id)]
    after_risks = {stage_id: snapshot for stage_id, _label, snapshot in _risk_reviews(contract)}
    approved_changed_sources = {
        stage_id
        for stage_id in changed_stages
        if ContractReview.objects.filter(contract=contract, kind="contract", stage_id=stage_id, status="approved").exists()
    }
    after_internal_data = {key: value for key, value in contract.internal_data.items() if not key.startswith("_")}
    if before_internal_data != after_internal_data and ContractReview.objects.filter(contract=contract, kind="risk", stage_id="risk_profit", status="approved").exists():
        approved_changed_sources.add("internal")
    if approved_changed_sources and (len(approved_changed_sources) > 1 or next(iter(approved_changed_sources)) != editable_stage):
        raise DomainError("阶段审核通过后内容已锁定，请先退回对应阶段再修改", code="CONTRACT_STAGE_LOCKED", status=409)
    contract_snapshot_changed = before_stage_snapshots != {stage_id: _contract_stage_snapshot(contract, stage_id) for stage_id, _label in CONTRACT_STAGES} or before_risks != after_risks
    invalidated = []
    for review in contract.reviews.filter(status="approved"):
        if review.kind == "contract" and review.stage_id in changed_stages:
            invalidated.append(review.stage_id)
        elif review.kind == "contract" and review.stage_id == FINAL_REVIEW_STAGE and contract_snapshot_changed:
            invalidated.append(review.stage_id)
        elif review.kind == "risk" and before_risks.get(review.stage_id) != after_risks.get(review.stage_id):
            invalidated.append(review.stage_id)
        else:
            continue
        review.status = "rejected"
        review.reason = "合同内容发生变化，原审批结果由系统自动失效"
        review.completed_at = timezone.now()
        review.save(update_fields=["status", "reason", "completed_at", "updated_at"])
    if editable_stage:
        contract.internal_data = {key: value for key, value in contract.internal_data.items() if key != "_editableStage"}
        contract.save(update_fields=["internal_data", "updated_at"])
    if invalidated:
        contract.status = "rejected"
        contract.approved_at = None
        contract.save(update_fields=["status", "approved_at", "updated_at"])
        WorkflowRecord.objects.create(
            order=order,
            step_id="contract",
            action="invalidate_review",
            actor_id=actor_id,
            actor_name=actor_name,
            note="合同内容变化，审批失效：" + "、".join(invalidated),
            after_state={"invalidatedReviews": invalidated},
        )
    if changed_stages or before_internal_data != after_internal_data:
        WorkflowRecord.objects.create(
            order=order,
            step_id="contract",
            action="save_contract",
            actor_id=actor_id,
            actor_name=actor_name,
            note="保存合同草稿",
            before_state={"stages": before_stage_snapshots, "internalData": before_internal_data},
            after_state={
                "changedStages": changed_stages,
                "contractNo": contract.contract_no or "",
                "totalAmount": float(contract.total_amount),
                "productCount": contract.lines.count(),
            },
            attachments=contract.attachments,
        )
    return contract


@transaction.atomic
def submit_preorder_review(order_no, payload, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    if order.stage not in {"contract", "pool"} or order.accepted_at:
        raise DomainError("订单已进入执行，不能重新申请预订单", code="PREORDER_LOCKED", status=409)
    if order.preorder_status == "approved":
        raise DomainError("预订单已经审批通过", code="PREORDER_APPROVED", status=409)
    reason = str(payload.get("reason") or "").strip()
    proof_files = payload.get("proofFiles")
    if not reason:
        raise DomainError("预订单申请理由不能为空", code="PREORDER_REASON_REQUIRED")
    if not isinstance(proof_files, list) or not proof_files:
        raise DomainError("预订单必须上传客户承诺证明", code="PREORDER_PROOF_REQUIRED")
    contract, _ = Contract.objects.select_for_update().get_or_create(
        order=order,
        defaults={
            "customer_name": order.customer,
            "crm_customer_id": getattr(order, "crm_customer_id", "") or "",
            "crm_customer_snapshot": getattr(order, "crm_customer_snapshot", {}) if isinstance(getattr(order, "crm_customer_snapshot", {}), dict) else {},
            "payment_terms": order.payment_terms,
            "delivery_date": order.ship_date,
            "total_amount": order.total_amount,
            "created_by": actor_name or actor_id,
        },
    )
    application = {
        **(order.preorder_data if isinstance(order.preorder_data, dict) else {}),
        "reason": reason,
        "conclusion": str(payload.get("conclusion") or ""),
        "proofFiles": proof_files,
        "submittedBy": actor_name or actor_id,
        "submittedAt": timezone.now().isoformat(),
    }
    review, _ = ContractReview.objects.update_or_create(
        contract=contract,
        kind="preorder",
        stage_id="preorder_application",
        defaults={
            "category": "预订单申请",
            "status": "pending",
            "reason": reason,
            "content_snapshot": application,
            "submitted_by": actor_name or actor_id,
            "submitted_at": timezone.now(),
            "completed_at": None,
        },
    )
    review.levels.all().delete()
    _create_review_levels(review, DEFAULT_APPROVAL_LEVELS)
    order.preorder_status = "pending"
    order.preorder_data = application
    order.version += 1
    order.save(update_fields=["preorder_status", "preorder_data", "version", "updated_at"])
    WorkflowRecord.objects.create(
        order=order,
        step_id="contract",
        action="submit_preorder",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"提交预订单申请：{reason}",
        attachments=proof_files,
        after_state={"preorderStatus": "pending"},
    )
    return review


@transaction.atomic
def submit_preorder_void_review(order_no, reason, *, actor_id="", actor_name="", actor_roles=None):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    if order.preorder_status != "approved":
        raise DomainError("预订单审核通过后才能申请作废", code="PREORDER_NOT_APPROVED", status=409)
    reason = str(reason or "").strip()
    if not reason:
        raise DomainError("预订单作废原因不能为空", code="PREORDER_VOID_REASON_REQUIRED")
    config = _void_config()
    if not set(actor_roles or []).intersection(config["operatorRoles"]):
        raise DomainError("当前角色没有预订单作废申请权限", code="PREORDER_VOID_FORBIDDEN", status=403)
    contract = Contract.objects.select_for_update().get(order=order)
    review, _ = ContractReview.objects.update_or_create(
        contract=contract,
        kind="preorder",
        stage_id="preorder_void",
        defaults={
            "category": "预订单作废审批",
            "status": "pending",
            "reason": reason,
            "content_snapshot": {"preorder": order.preorder_data, "voidReason": reason},
            "submitted_by": actor_name or actor_id,
            "submitted_at": timezone.now(),
            "completed_at": None,
        },
    )
    review.levels.all().delete()
    _create_review_levels(review, config["levels"])
    order.preorder_data = {**order.preorder_data, "voidReason": reason, "voidSubmittedAt": timezone.now().isoformat()}
    order.save(update_fields=["preorder_data", "updated_at"])
    WorkflowRecord.objects.create(
        order=order,
        step_id="contract",
        action="submit_preorder_void",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"提交预订单作废审批：{reason}",
    )
    return review


def _create_review_levels(review, level_specs):
    for index, spec in enumerate(level_specs):
        level = ContractApprovalLevel.objects.create(
            review=review,
            sequence=index,
            level_code=spec["code"],
            name=spec["name"],
            approver_description=spec["approvers"],
            approval_mode=spec["mode"],
            status="pending",
        )
        assignees = spec.get("assignees") if isinstance(spec.get("assignees"), list) else []
        if assignees:
            ContractApprovalTask.objects.bulk_create([
                ContractApprovalTask(
                    level=level,
                    assignee_id=str(assignee.get("id") or ""),
                    assignee_name=str(assignee.get("name") or spec["approvers"]),
                )
                for assignee in assignees
            ])
        else:
            ContractApprovalTask.objects.create(
                level=level,
                assignee_role=spec["code"],
                assignee_name=spec["approvers"],
            )


@transaction.atomic
def submit_contract_review(order_no, *, actor_id="", actor_name="", category=""):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    try:
        contract = Contract.objects.select_for_update().prefetch_related("lines", "fees").get(order=order)
    except Contract.DoesNotExist as exc:
        raise DomainError("请先创建合同", code="CONTRACT_REQUIRED") from exc
    if contract.status not in {"draft", "rejected"}:
        raise DomainError("当前合同不能重复提交", code="CONTRACT_ALREADY_SUBMITTED", status=409)
    _validate_contract(contract)
    submitted_reviews = []
    submitter = actor_name or actor_id
    for stage_id, stage_label in CONTRACT_STAGES:
        snapshot = _contract_stage_snapshot(contract, stage_id)
        review, _ = ContractReview.objects.get_or_create(
            contract=contract,
            kind="contract",
            stage_id=stage_id,
            defaults={"category": stage_label},
        )
        if not _review_matches(review, snapshot):
            _reset_review(review, snapshot, stage_label, submitter)
        submitted_reviews.append(review)
    active_risk_ids = set()
    for stage_id, risk_label, snapshot in _risk_reviews(contract):
        active_risk_ids.add(stage_id)
        review, _ = ContractReview.objects.get_or_create(
            contract=contract,
            kind="risk",
            stage_id=stage_id,
            defaults={"category": risk_label},
        )
        if not _review_matches(review, snapshot):
            _reset_review(review, snapshot, risk_label, submitter)
        submitted_reviews.append(review)
    final_review, _ = ContractReview.objects.get_or_create(
        contract=contract,
        kind="contract",
        stage_id=FINAL_REVIEW_STAGE,
        defaults={"category": "第8阶段：最终合同审核"},
    )
    final_snapshot = _contract_snapshot(contract)
    if not _review_matches(final_review, final_snapshot):
        _reset_review(final_review, final_snapshot, "第8阶段：最终合同审核", submitter)
    submitted_reviews.append(final_review)
    contract.reviews.filter(kind="risk").exclude(stage_id__in=active_risk_ids).exclude(status="cancelled").update(
        status="cancelled",
        reason="当前合同内容已不再触发该风险审批",
        completed_at=timezone.now(),
    )
    contract.status = "reviewing"
    contract.submitted_at = timezone.now()
    contract.standard_snapshot = {
        **_standard_contract_config(),
        "signingUnitProfile": _contract_signing_unit_profile(contract),
    }
    contract.save()
    WorkflowRecord.objects.create(
        order=order,
        step_id="contract",
        action="submit_review",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"提交合同分阶段审核，共 {len(CONTRACT_STAGES)} 个资料阶段、{len(active_risk_ids)} 个风险项和最终合同审核",
        after_state={"stageReviews": len(CONTRACT_STAGES), "riskReviews": len(active_risk_ids), "finalReview": True},
    )
    return submitted_reviews[0]


def _review_status_label(status):
    return dict(ContractReview.STATUS_CHOICES).get(status, status or "未提交")


def _risk_check_missing(contract):
    """Return the server-authoritative completeness buckets used by the UI.

    The prototype presents customer-facing and internal omissions separately.
    Keep that distinction in one backend function so the risk dialog and the
    submit/sign guards cannot drift apart as fields evolve.
    """
    customer_missing = []
    internal_missing = []

    def add(bucket, stage_id, key, label, detail=None):
        bucket.append({
            "stageId": stage_id,
            "key": key,
            "label": label,
            "detail": detail or label,
        })

    if str(getattr(contract.order, "order_type", "") or "").strip().lower() not in {"internal", "内部", "内部订单"}:
        for stage_id in ("type", "basic", "products", "payment", "delivery", "clauses"):
            for index, label in enumerate(_contract_stage_missing(contract, stage_id)):
                add(customer_missing, stage_id, f"{stage_id}-{index + 1}", label)
        # The signed contract scan is a customer-side deliverable in the
        # original workflow and is required before final sign-off.
        if not contract.signed_files:
            add(customer_missing, "review", "signedFiles", "合同附件未上传", "合同评审完成后仍需上传签订合同文件")

    # Fees are split by who bears them. Missing fee names are a customer-side
    # completeness problem because they describe the commercial scope.
    required_fee_names = {"运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用"}
    actual_fee_names = {str(fee.name or "").strip() for fee in contract.fees.all()}
    for name in sorted(required_fee_names - actual_fee_names):
        add(customer_missing, "fees", f"fee-{name}", f"{name}未登记")
    for fee in contract.fees.all():
        if fee.owner == "我方承担":
            if fee.amount is None:
                add(internal_missing, "fees", f"supplierFee-{fee.id}", f"{fee.name}预算未完整", "我方承担费用必须补齐预算")
        elif fee.owner in {"费用暂不确定", ""} or fee.amount is None:
            add(customer_missing, "fees", f"fee-{fee.id}", f"{fee.name}承担方或预算未完整")

    if str(contract.internal_data.get("grossProfit") or "").strip() == "":
        add(internal_missing, "internal", "grossProfit", "合同毛利未填写")
    if str(contract.internal_data.get("reviewNote") or "").strip() == "":
        add(internal_missing, "internal", "reviewNote", "内部补充说明未填写")
    return customer_missing, internal_missing


def contract_risk_check(order_no):
    """Build a read-only, authoritative risk/completeness report for a contract."""
    order = ProductionOrder.objects.get(order_no=order_no, deleted_at__isnull=True)
    try:
        contract = Contract.objects.prefetch_related("lines", "fees", "reviews__levels__tasks").get(order=order)
    except Contract.DoesNotExist:
        return {
            "orderNo": order_no,
            "contractStatus": "missing",
            "submitted": False,
            "customerMissing": [],
            "internalMissing": [],
            "stageReviews": [],
            "riskItems": [],
            "canSubmit": False,
            "blocking": ["合同尚未创建"],
        }

    customer_missing, internal_missing = _risk_check_missing(contract)
    review_by_key = {
        (review.kind, review.stage_id): review
        for review in contract.reviews.all()
    }
    stage_reviews = []
    for stage_id, label in CONTRACT_STAGES:
        review = review_by_key.get(("contract", stage_id))
        stage_reviews.append({
            "stageId": stage_id,
            "label": label,
            "status": review.status if review else "draft",
            "statusLabel": _review_status_label(review.status if review else "draft"),
            "reviewId": review.id if review else None,
        })

    risk_items = []
    for stage_id, label, details in _risk_reviews(contract):
        review = review_by_key.get(("risk", stage_id))
        status = review.status if review else "draft"
        risk_items.append({
            "riskId": stage_id,
            "label": label,
            "status": status,
            "statusLabel": _review_status_label(status),
            "reviewId": review.id if review else None,
            "required": True,
            "approved": status == "approved",
            "details": details,
        })

    submitted = bool(contract.submitted_at or contract.status in {"reviewing", "approved", "signed", "void_reviewing", "void"})
    blocking = [item["detail"] for item in customer_missing + internal_missing]
    return {
        "orderNo": order_no,
        "contractStatus": contract.status,
        "contractStatusLabel": contract.get_status_display(),
        "submitted": submitted,
        "submittedAt": contract.submitted_at.isoformat() if contract.submitted_at else "",
        "customerMissing": customer_missing,
        "internalMissing": internal_missing,
        "stageReviews": stage_reviews,
        "riskItems": risk_items,
        "canSubmit": not blocking,
        "blocking": blocking,
        "riskPending": [item["riskId"] for item in risk_items if item["status"] not in {"approved", "cancelled"}],
    }


@transaction.atomic
def cancel_contract_review_submission(order_no, *, actor_id="", actor_name="", actor_roles=None, actor_is_admin=False):
    """Withdraw an in-flight contract review while preserving its audit trail."""
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    contract = Contract.objects.select_for_update().get(order=order)
    if contract.status != "reviewing":
        raise DomainError("只有审批中的合同可以取消提交", code="CONTRACT_NOT_REVIEWING", status=409)
    roles = set(actor_roles or [])
    submitter = str(contract.reviews.filter(submitted_at__isnull=False).order_by("-submitted_at").values_list("submitted_by", flat=True).first() or "").strip()
    actor_values = {str(actor_id or "").strip(), str(actor_name or "").strip()} - {""}
    if not actor_is_admin and "manager" not in roles and submitter and not actor_values.intersection({submitter}):
        raise DomainError("只有合同提交人或管理人员可以取消提交", code="CONTRACT_CANCEL_FORBIDDEN", status=403)

    now = timezone.now()
    cancelled_reviews = []
    for review in contract.reviews.filter(status="pending"):
        review.status = "cancelled"
        review.reason = "合同提交审核已取消"
        review.completed_at = now
        review.save(update_fields=["status", "reason", "completed_at", "updated_at"])
        review.levels.exclude(status="approved").update(status="cancelled", updated_at=now)
        ContractApprovalTask.objects.filter(level__review=review, status="pending").update(
            status="cancelled",
            action_by=actor_name or actor_id,
            action_at=now,
        )
        cancelled_reviews.append(review.stage_id)

    before_status = contract.status
    contract.status = "draft"
    contract.submitted_at = None
    contract.approved_at = None
    contract.save(update_fields=["status", "submitted_at", "approved_at", "updated_at"])
    WorkflowRecord.objects.create(
        order=order,
        step_id="contract",
        action="cancel_submit_review",
        actor_id=actor_id,
        actor_name=actor_name,
        note="取消合同提交审核",
        before_state={"contractStatus": before_status, "cancelledReviews": cancelled_reviews},
        after_state={"contractStatus": contract.status, "submittedAt": None},
    )
    return contract


RISK_SOURCE_STAGE = {
    "risk_low_price": "products",
    "risk_custom_files": "products",
    "risk_fees": "fees",
    "risk_delivery": "delivery",
    "risk_payment": "payment",
    "risk_clauses": "clauses",
    "risk_profit": "internal",
    "risk_nonstandard": "type",
}


@transaction.atomic
def return_contract_stage(order_no, stage_id, reason, *, actor_id="", actor_name="", actor_roles=None, actor_is_admin=False):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    contract = Contract.objects.select_for_update().get(order=order)
    if contract.status in {"signed", "void_reviewing", "void"}:
        raise DomainError("当前合同状态不能退回阶段", code="CONTRACT_STAGE_RETURN_LOCKED", status=409)
    reason = str(reason or "").strip()
    if not reason:
        raise DomainError("退回阶段必须填写原因", code="CONTRACT_STAGE_RETURN_REASON_REQUIRED")
    review = contract.reviews.filter(stage_id=stage_id).first()
    if not review or review.kind not in {"contract", "risk"}:
        raise DomainError("合同审核阶段不存在", code="CONTRACT_REVIEW_STAGE_NOT_FOUND")
    if actor_roles is not None:
        tasks = ContractApprovalTask.objects.filter(level__review=review)
        assigned_to_actor = tasks.filter(assignee_id=actor_id).exists() if actor_id else False
        role_match = tasks.filter(assignee_id="", assignee_role__in=set(actor_roles)).exists()
        if not actor_is_admin and not assigned_to_actor and not role_match:
            raise DomainError("当前用户不是该阶段审批人，不能退回修改", code="APPROVAL_FORBIDDEN", status=403)
    source_stage = review.stage_id if review.kind == "contract" else RISK_SOURCE_STAGE.get(review.stage_id, "internal")
    review.status = "rejected"
    review.reason = reason
    review.completed_at = timezone.now()
    review.save(update_fields=["status", "reason", "completed_at", "updated_at"])
    contract.status = "rejected"
    contract.approved_at = None
    contract.internal_data = {**contract.internal_data, "_editableStage": source_stage}
    contract.save(update_fields=["status", "approved_at", "internal_data", "updated_at"])
    WorkflowRecord.objects.create(
        order=order,
        step_id="contract",
        action="return_contract_stage",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"退回{review.category}：{reason}",
        after_state={"reviewStage": stage_id, "editableStage": source_stage},
    )
    return contract


@transaction.atomic
def submit_void_review(order_no, reason, *, actor_id="", actor_name="", actor_roles=None):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    contract = Contract.objects.select_for_update().get(order=order)
    if contract.status == "void":
        raise DomainError("合同已经作废", code="CONTRACT_VOID", status=409)
    if contract.status not in {"signed", "void_reviewing"}:
        raise DomainError("合同签订完成后才能申请作废", code="CONTRACT_NOT_SIGNED_FOR_VOID", status=409)
    if not str(reason or "").strip():
        raise DomainError("作废原因不能为空", code="VOID_REASON_REQUIRED")
    config = _void_config()
    if not set(actor_roles or []).intersection(config["operatorRoles"]):
        raise DomainError("当前角色没有合同作废申请权限", code="CONTRACT_VOID_FORBIDDEN", status=403)
    review, _ = ContractReview.objects.update_or_create(
        contract=contract,
        kind="void",
        stage_id="void",
        defaults={
            "category": "合同作废审批",
            "status": "pending",
            "reason": str(reason).strip(),
            "content_snapshot": _contract_snapshot(contract),
            "submitted_by": actor_name or actor_id,
            "submitted_at": timezone.now(),
            "completed_at": None,
        },
    )
    review.levels.all().delete()
    _create_review_levels(review, config["levels"])
    contract.status = "void_reviewing"
    contract.void_reason = str(reason).strip()
    contract.save()
    WorkflowRecord.objects.create(
        order=order,
        step_id="contract",
        action="submit_contract_void",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"提交合同作废审批：{str(reason).strip()}",
        after_state={"contractStatus": "void_reviewing"},
    )
    return review


@transaction.atomic
def add_approval_level(review_id, payload, *, actor_id="", actor_roles=None, actor_is_admin=False):
    review = ContractReview.objects.select_for_update().select_related("contract__order").get(pk=review_id)
    if review.contract.order.deleted_at:
        raise DomainError("关联订单已移入回收站，恢复后才能继续办理", code="ORDER_DELETED", status=409)
    if review.status != "pending":
        raise DomainError("审批已结束，不能追加审批", code="REVIEW_CLOSED", status=409)
    if actor_roles is not None:
        active_tasks = ContractApprovalTask.objects.filter(level=_active_level(review), status="pending")
        is_assignee = active_tasks.filter(assignee_id=actor_id).exists() if actor_id else False
        role_match = active_tasks.filter(assignee_id="", assignee_role__in=set(actor_roles)).exists()
        if not actor_is_admin and not is_assignee and not role_match:
            raise DomainError("当前用户不是本级审批办理人，不能追加审批", code="APPROVAL_FORBIDDEN", status=403)
    if not setting_value("contract_approval", {}).get("allowEscalation", True):
        raise DomainError("系统设置已关闭追加审批", code="APPROVAL_ESCALATION_DISABLED", status=409)
    sequence = (review.levels.order_by("-sequence").values_list("sequence", flat=True).first() or 0) + 1
    level = ContractApprovalLevel.objects.create(
        review=review,
        sequence=sequence,
        level_code=str(payload.get("levelCode") or f"extra-{sequence}"),
        name=str(payload.get("name") or "追加审批"),
        approver_description=str(payload.get("approverDescription") or "上级领导"),
        approval_mode=str(payload.get("approvalMode") or "追加审批"),
        status="pending",
        is_additional=True,
    )
    assignees = payload.get("assignees") if isinstance(payload.get("assignees"), list) else [{}]
    for assignee in assignees:
        ContractApprovalTask.objects.create(
            level=level,
            assignee_role=str(assignee.get("role") or level.level_code),
            assignee_id=str(assignee.get("id") or ""),
            assignee_name=str(assignee.get("name") or level.approver_description),
        )
    return review


def _active_level(review):
    return review.levels.exclude(status="approved").order_by("sequence").first()


@transaction.atomic
def decide_approval_task(
    task_id,
    decision,
    note="",
    *,
    actor_id="",
    actor_name="",
    actor_roles=None,
    actor_is_admin=False,
):
    task = ContractApprovalTask.objects.select_for_update().select_related("level__review__contract__order").get(pk=task_id)
    review = task.level.review
    contract = review.contract
    order = contract.order
    if order.deleted_at:
        raise DomainError("关联订单已移入回收站，恢复后才能继续办理", code="ORDER_DELETED", status=409)
    if review.status != "pending" or task.status != "pending":
        raise DomainError("审批任务已处理", code="APPROVAL_TASK_CLOSED", status=409)
    if actor_roles is not None:
        assigned_to_actor = bool(task.assignee_id and task.assignee_id == actor_id)
        role_match = bool(not task.assignee_id and task.assignee_role in set(actor_roles))
        if not actor_is_admin and not assigned_to_actor and not role_match:
            raise DomainError("当前用户不是该审批任务的办理人", code="APPROVAL_FORBIDDEN", status=403)
    active_level = _active_level(review)
    if active_level.id != task.level_id:
        raise DomainError("上一级审批尚未完成", code="APPROVAL_LEVEL_BLOCKED", status=409)
    if decision == "approve" and review.kind == "contract" and review.stage_id == FINAL_REVIEW_STAGE:
        current_risks = {stage_id: snapshot for stage_id, _label, snapshot in _risk_reviews(contract)}
        prerequisites = [("contract", stage_id, _contract_stage_snapshot(contract, stage_id)) for stage_id, _label in CONTRACT_STAGES]
        prerequisites += [("risk", stage_id, snapshot) for stage_id, snapshot in current_risks.items()]
        if not all(ContractReview.objects.filter(contract=contract, kind=kind, stage_id=stage_id, status="approved", content_snapshot=snapshot).exists() for kind, stage_id, snapshot in prerequisites):
            raise DomainError("前七阶段和全部风险审批通过后才能办理最终合同审核", code="CONTRACT_FINAL_REVIEW_BLOCKED", status=409)
    now = timezone.now()
    if decision == "reject":
        if not str(note or "").strip():
            raise DomainError("驳回时必须填写原因", code="REJECT_NOTE_REQUIRED")
        task.status = "rejected"
        review.status = "rejected"
        review.reason = str(note).strip()
        review.completed_at = now
        if review.kind == "contract":
            contract.status = "rejected"
            contract.approved_at = None
            contract.internal_data = {**contract.internal_data, "_editableStage": review.stage_id}
        elif review.kind == "risk":
            contract.status = "rejected"
            contract.approved_at = None
            contract.internal_data = {**contract.internal_data, "_editableStage": RISK_SOURCE_STAGE.get(review.stage_id, "internal")}
        elif review.kind == "void":
            contract.status = "signed"
        elif review.kind == "preorder" and review.stage_id == "preorder_application":
            order.preorder_status = "rejected"
        task.level.status = "rejected"
    elif decision == "approve":
        task.status = "approved"
    else:
        raise DomainError("审批结论无效", code="INVALID_APPROVAL_DECISION")
    task.note = str(note or "")
    task.action_by = actor_name or actor_id
    task.action_at = now
    task.save()
    task.level.save()
    if decision == "approve" and not task.level.tasks.exclude(status="approved").exists():
        task.level.status = "approved"
        task.level.save(update_fields=["status", "updated_at"])
        if not review.levels.exclude(status="approved").exists():
            review.status = "approved"
            review.completed_at = now
            if review.kind == "void":
                contract.status = "void"
                contract.voided_at = now
                order.stage = "void"
            elif review.kind == "preorder" and review.stage_id == "preorder_application":
                order.preorder_status = "approved"
                order.preorder_approved_at = now
                if order.stage == "contract":
                    order.stage = "pool"
                    order.current_step = "pending"
            elif review.kind == "preorder" and review.stage_id == "preorder_void":
                order.preorder_status = "void"
                order.stage = "void"
                order.preorder_data = {
                    **order.preorder_data,
                    "voidedAt": now.isoformat(),
                    "voidedBy": actor_name or actor_id,
                }
                contract.status = "void"
                contract.void_reason = review.reason
                contract.voided_at = now
            elif review.kind not in {"contract", "risk"}:
                contract.status = "approved"
                contract.approved_at = now
    review.save()
    contract.save()
    order.save()
    if review.kind in {"contract", "risk"} and decision == "approve":
        _sync_contract_approval_state(contract)
    WorkflowRecord.objects.create(
        order=order,
        step_id="contract",
        action=f"review_{decision}",
        actor_id=actor_id,
        actor_name=actor_name,
        note=note or ("审批同意" if decision == "approve" else "审批驳回"),
        after_state={"reviewStatus": review.status, "contractStatus": contract.status},
    )
    return review


@transaction.atomic
def sign_contract(order_no, payload, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    contract = Contract.objects.select_for_update().get(order=order)
    is_internal_order = str(order.order_type or "").strip().lower() in {"internal", "内部", "内部订单"}
    if is_internal_order:
        contract.customer_name = "内部需求"
        contract.crm_customer_id = ""
        contract.crm_customer_snapshot = {}
        contract.save(update_fields=["customer_name", "crm_customer_id", "crm_customer_snapshot", "updated_at"])
    _validate_contract(Contract.objects.prefetch_related("lines", "fees").get(pk=contract.pk))
    _sync_contract_approval_state(contract)
    contract.refresh_from_db()
    if contract.status != "approved":
        raise DomainError("合同审批通过后才能签订", code="CONTRACT_NOT_APPROVED", status=409)
    files = payload.get("signedFiles")
    if not isinstance(files, list) or not files:
        raise DomainError("请上传签订合同文件", code="SIGNED_FILE_REQUIRED")
    sign_date = parse_date(payload.get("signDate"), "签订日期") or timezone.localdate()
    contract.status = "signed"
    contract.sign_date = sign_date
    contract.signed_at = timezone.now()
    contract.signed_files = files
    contract.updated_by = actor_name or actor_id
    contract.save()
    contract_crm_id, contract_crm_snapshot, _ = model_customer_identity(contract)
    order_crm_id, _order_crm_snapshot, _ = model_customer_identity(order)
    if contract_crm_id and order_crm_id and contract_crm_id != order_crm_id:
        raise DomainError("签订合同客户与订单CRM客户不一致", code="CRM_CUSTOMER_MISMATCH", status=409)
    if contract_crm_id and not order_crm_id:
        order.crm_customer_id = contract_crm_id
        order.crm_customer_snapshot = contract_crm_snapshot
    order.title = contract.project_name or order.title
    order.customer = "内部需求" if is_internal_order else (contract.customer_name or order.customer)
    order.payment_terms = contract.payment_terms
    order.ship_date = contract.delivery_date
    order.total_amount = contract.total_amount
    order.cost_amount = sum((line.quantity * line.cost_price for line in contract.lines.all()), Decimal("0"))
    order.shipping_requirements = _contract_shipping_requirements(contract)
    order.attachments = list(dict.fromkeys([*order.attachments, *contract.attachments, *files]))
    already_executing = bool(order.accepted_at or order.acceptance_basis == "preorder" or order.stage in {"running", "closing"})
    converted_preorder = bool(already_executing and order.acceptance_basis == "preorder")
    if converted_preorder:
        order.acceptance_basis = "contract"
        order.preorder_data = {
            **order.preorder_data,
            "convertedToContractAt": timezone.now().isoformat(),
            "convertedContractNo": contract.contract_no,
        }
    if not already_executing:
        order.stage = "pool"
        order.current_step = "pending"
    order.version += 1
    order.save()
    WorkflowRecord.objects.create(
        order=order,
        step_id="contract",
        action="sign",
        actor_id=actor_id,
        actor_name=actor_name,
        note="合同后补签完成，预订单接单转为正式合同接单并保留当前生产执行进度" if converted_preorder else "合同后补签完成，保留当前生产执行进度" if already_executing else "合同签订完成，订单进入待接单池",
        attachments=files,
        after_state={
            "contractStatus": "signed",
            "orderStage": order.stage,
            "currentStep": order.current_step,
            "acceptanceBasis": order.acceptance_basis,
            "preorderConverted": converted_preorder,
        },
    )
    return contract
