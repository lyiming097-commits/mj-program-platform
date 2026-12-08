"""Read-only completeness checks shared by submission and every approval node."""
from .invoice_requirement import receipt_required, invoice_details_required
from decimal import Decimal
from .services import ExpenseValidationError, attachment_file_available, invoice_deduction_result
from .invoice_buyer import invoice_buyer_error
from .accounting_departments import validate_expense_ownership
from .item_scoped_edits import validate_money


def validate_claim_requirements(claim, items=None, *, receipt_available=None):
    def get(obj, key):
        return obj.get(key) if isinstance(obj, dict) else getattr(obj, key)
    for field, label in (("reason", "报销事由"), ("company", "公司抬头"), ("company_id", "公司抬头"),
                         ("expense_start_date", "费用开始日期"), ("expense_end_date", "费用结束日期")):
        if not get(claim, field):
            raise ExpenseValidationError(f"请填写{label}后再申报或通过审核")
    if get(claim, "expense_end_date") < get(claim, "expense_start_date"):
        raise ExpenseValidationError("费用结束日期不能早于开始日期")
    recipients = get(claim, "recipients") or []
    if not recipients or any(not row.get("id") or not row.get("name") for row in recipients):
        raise ExpenseValidationError("请选择一位收款人后再申报或通过审核")
    items = list(claim.items.all()) if items is None else list(items)
    if not items:
        raise ExpenseValidationError("请至少添加一条费用明细")
    for index, item in enumerate(items):
        prefix = f"第 {index + 1} 条费用："
        for field, label in (("category", "费用类型"), ("description", "费用说明"), ("expense_date", "费用发生日期"),
                             ("cash_subject", "现金科目"), ("expense_attribution", "费用归属")):
            if not get(item, field):
                raise ExpenseValidationError(prefix + f"请填写{label}")
        if get(item, "amount") <= 0:
            raise ExpenseValidationError(prefix + "报销金额必须大于 0")
        metadata = get(item, "recognition_data") or {}
        if get(item, "expense_attribution") == "project" and not get(item, "crm_project_id"):
            raise ExpenseValidationError(prefix + "请选择工程项目")
        try:
            validate_expense_ownership([{"expense_attribution": get(item, "expense_attribution"), "recognition_data": metadata, "amount": get(item, "amount")}])
            validate_money({key: get(item, key) for key in ("requires_invoice", "cash_subject", "invoice_no", "tax_amount", "amount", "invoice_amount", "amount_without_tax", "deductible_tax", "recognition_data")})
        except ExpenseValidationError as exc:
            raise ExpenseValidationError(prefix + str(exc)) from None
        readable = receipt_available(index) if receipt_available else any(attachment_file_available(a) for a in item.attachments.all() if a.kind == "receipt")
        if receipt_required(item) and not readable:
            raise ExpenseValidationError(prefix + "缺少可读取的原始票据，请重新上传")
        if not invoice_details_required(item, has_receipt=readable):
            continue
        for field, label in (("invoice_type", "票种"), ("invoice_no", "发票号码")):
            if not get(item, field):
                raise ExpenseValidationError(prefix + f"请填写{label}")
        if get(item, "invoice_amount") <= 0:
            raise ExpenseValidationError(prefix + "发票金额必须大于 0")
        error = invoice_buyer_error(get(item, "invoice_type"), get(item, "buyer_name"), get(claim, "company"),
            requires_invoice=True, from_company=metadata.get("buyerNameFromCompany", False))
        deduction = invoice_deduction_result(category=metadata.get("calculationCategory", get(item, "category")),
            company=get(claim, "company"), invoice_type=get(item, "invoice_type"), invoice_no=get(item, "invoice_no"),
            buyer_name=get(item, "buyer_name"), invoice_amount=get(item, "invoice_amount"), amount_without_tax=get(item, "amount_without_tax"),
            tax_amount=get(item, "tax_amount"), requires_invoice=True, tax_meta=metadata.get("invoiceTaxMeta"), description=get(item, "description"))
        if error or deduction["submission_error"]:
            raise ExpenseValidationError(prefix + (error or deduction["submission_error"]))
        net, tax, gross = (get(item, field) for field in ("amount_without_tax", "tax_amount", "invoice_amount"))
        if not metadata.get("approvalAmounts") and net is not None and tax is not None and abs(net + tax - gross) > Decimal("0.05"):
            raise ExpenseValidationError(prefix + "票面不含税金额与税额之和应等于发票金额")
