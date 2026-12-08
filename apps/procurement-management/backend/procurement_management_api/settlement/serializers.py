from ..shared.serializers import Price
from decimal import Decimal
from django.utils import timezone
from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, CommandSerializer, Money, ExactDecimal, Quantity


class ListQuery(StrictSerializer):
    ledgerId = s.UUIDField(required=False)


class SettlementCommandSerializer(CommandSerializer):
    flowVersion = s.IntegerField(required=False)
    operationId = s.UUIDField()
    # Creation has no existing row. Every update checks the current row version
    # in its locked service, including writes through legacy endpoints.
    expectedVersion = s.IntegerField(min_value=1, required=False, allow_null=True, default=None)


class PolicyInput(SettlementCommandSerializer):
    monthlyRule = s.ChoiceField(choices=['month_end_days','occurrence_days','next_month_day','manual'], default='month_end_days')
    monthlyDay = s.IntegerField(min_value=1, max_value=31, required=False, allow_null=True)
    monthlyBaseDate = s.DateField(required=False,allow_null=True)
    purchaseOrderId = s.UUIDField()
    prepayAmount = Money(required=False, allow_null=True, min_value=Decimal("0"))
    prepayPercent = s.DecimalField(max_digits=7, decimal_places=2, min_value=0, max_value=100, default=0)
    retentionPercent = s.DecimalField(max_digits=7, decimal_places=2, min_value=0, max_value=100, default=0)
    retentionReleaseDate = s.DateField(required=False, allow_null=True)
    maturityBasis = s.ChoiceField(choices=["accepted", "contract", "monthly"], default="accepted")
    contractDueDate = s.DateField(required=False, allow_null=True)
    settlementText = s.CharField(max_length=2000, allow_blank=True, default="")
    monthlyDays = s.IntegerField(min_value=1, max_value=365, required=False, allow_null=True)
    note = s.CharField(max_length=4000, allow_blank=True, default="")


class ExpenseInput(SettlementCommandSerializer):
    settlementMode = s.ChoiceField(choices=['immediate','monthly','agreed'], required=False)
    monthlyRule = s.ChoiceField(choices=['month_end_days','occurrence_days','next_month_day','manual'], required=False)
    monthlyDay = s.IntegerField(min_value=1, max_value=31, required=False, allow_null=True)
    ownerUserId = s.CharField(max_length=64, allow_blank=True, required=False)
    occurredDate = s.DateField(required=False, allow_null=True)
    fundingMethod = s.ChoiceField(choices=["company", "employee"], required=False)
    batchName = s.CharField(max_length=100, allow_blank=True, required=False)
    settlementPeriod = s.CharField(max_length=32, allow_blank=True, required=False)
    plannedDate = s.DateField(required=False, allow_null=True)
    includeInCost = s.BooleanField(required=False)
    ledgerId = s.UUIDField()
    number = s.CharField(max_length=100, required=False, allow_blank=True)
    category = s.CharField(max_length=100)
    serviceSupplierId = s.UUIDField(required=False, allow_null=True)
    issuerName = s.CharField(max_length=255, allow_blank=True)
    payeeSupplierId = s.UUIDField(required=False, allow_null=True)
    payeeName = s.CharField(max_length=255)
    amount = Money(min_value=Decimal("0.000001"))
    registeredDate = s.DateField()
    bankName = s.CharField(max_length=255, allow_blank=True, default="")
    bankAccount = s.CharField(max_length=160, allow_blank=True, default="")
    settlementText = s.CharField(max_length=2000, allow_blank=True, default="")
    monthlyDays = s.IntegerField(min_value=1, max_value=365, required=False, allow_null=True)
    paymentMethod = s.CharField(max_length=100, allow_blank=True, default="银行转账")
    invoiceLater = s.BooleanField(default=False)
    invoiceLaterReason = s.CharField(max_length=4000, allow_blank=True, default="")
    invoiceDueDate = s.DateField(required=False, allow_null=True)
    invoiceOwnerUserId = s.CharField(max_length=64, allow_blank=True, default="")
    note = s.CharField(max_length=4000, allow_blank=True, default="")


class ExpenseVoidInput(SettlementCommandSerializer):
    reason = s.CharField(max_length=4000)


class ExpenseAllocationLine(StrictSerializer):
    purchaseOrderId = s.UUIDField(required=False, allow_null=True)
    taskId = s.UUIDField(required=False, allow_null=True)
    amount = Money(min_value=Decimal("0.000001"))


class ExpenseBusinessInput(StrictSerializer):
    purchaseOrderId = s.UUIDField()
    taskProductId = s.UUIDField()


class ExpenseBasisInput(StrictSerializer):
    taskProductId = s.UUIDField()
    weight = Quantity(min_value=0, required=False, allow_null=True)
    volume = Quantity(min_value=0, required=False, allow_null=True)
    price = Money(min_value=0, required=False, allow_null=True)
    businessAmount = Money(min_value=0, required=False, allow_null=True)


class ExpenseEditorInput(ExpenseInput):
    invoiceRegistrationStatus = s.ChoiceField(choices=['unreceived', 'partial', 'received', 'unneeded'], required=False)
    plannedDateManual = s.BooleanField(required=False)
    businessLinks = ExpenseBusinessInput(many=True, max_length=500, required=False)
    beneficiaryBases = ExpenseBasisInput(many=True, max_length=500, required=False)
    allocations = ExpenseAllocationLine(many=True, max_length=500, required=False)


class ExpenseAllocationInput(SettlementCommandSerializer):
    expenseId = s.UUIDField(required=False)
    purchaseOrderId = s.UUIDField(required=False, allow_null=True)
    taskId = s.UUIDField(required=False, allow_null=True)
    amount = Money(min_value=Decimal("0.000001"), required=False)
    items = ExpenseAllocationLine(many=True, min_length=1, max_length=500, required=False)

    def validate(self, attrs):
        single = any(key in attrs for key in ("purchaseOrderId", "taskId", "amount"))
        if ("items" in attrs and single) or ("items" not in attrs and "amount" not in attrs):
            raise s.ValidationError("请提交单条分摊或 items 批量分摊，不能混用")
        return attrs


class ExpenseInvoiceLaterReviewInput(SettlementCommandSerializer):
    approved = s.BooleanField(default=True)
    reason = s.CharField(max_length=4000, allow_blank=True, default="")


class InvoiceEditorAllocation(StrictSerializer):
    purchaseOrderId = s.UUIDField(required=False, allow_null=True)
    expenseId = s.UUIDField(required=False, allow_null=True)
    amount = Money(min_value=Decimal("0.000001"))


class ExpenseInvoiceItem(StrictSerializer):
    invoiceId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    amount = Money(min_value=Decimal("0.000000"))


class ExpenseInvoicesInput(SettlementCommandSerializer):
    expectedVersion = s.IntegerField(min_value=1)
    items = ExpenseInvoiceItem(many=True, max_length=500)


class InvoiceProductInput(StrictSerializer):
    name = s.CharField(max_length=500)
    specification = s.CharField(max_length=500, allow_blank=True, default="")
    unit = s.CharField(max_length=32, allow_blank=True, default="")
    quantity = Quantity(min_value=0, required=False, allow_null=True)
    unitPrice = Price(min_value=0, required=False, allow_null=True)
    taxRate = s.DecimalField(max_digits=7, decimal_places=4, min_value=0, max_value=100)
    netAmount = Money(min_value=0)
    taxAmount = Money(min_value=0)
    totalAmount = Money(min_value=0)


class InvoiceInput(SettlementCommandSerializer):
    businessCategory = s.ChoiceField(choices=['purchase', 'outsource', 'expense', 'other'], required=False)
    stagedJobIds = s.ListField(child=s.UUIDField(), max_length=20, required=False, default=list)
    buyerName = s.CharField(max_length=255, allow_blank=True, required=False)
    buyerTaxNumber = s.CharField(max_length=80, allow_blank=True, required=False)
    currency = s.CharField(max_length=3, default="CNY")
    uppercaseAmount = s.CharField(max_length=255, allow_blank=True, required=False)
    issuerPerson = s.CharField(max_length=100, allow_blank=True, required=False)
    faceStatus = s.ChoiceField(choices=["valid", "void", "abnormal"], default="valid")
    productLines = InvoiceProductInput(many=True, max_length=5000, required=False)
    ledgerId = s.UUIDField()
    invoiceNumber = s.CharField(max_length=100)
    invoiceCode = s.CharField(max_length=100, allow_blank=True, default="")
    issuerSupplierId = s.UUIDField(required=False, allow_null=True)
    issuerName = s.CharField(max_length=255)
    issuerTaxNumber = s.CharField(max_length=80, allow_blank=True, default="")
    invoiceType = s.CharField(max_length=100)
    invoiceDate = s.DateField()
    purpose = s.ChoiceField(choices=["goods", "expense", "mixed"])
    totalAmount = Money(min_value=Decimal("0.000001"))
    taxRate = s.DecimalField(max_digits=7, decimal_places=4, required=False, allow_null=True)
    baseAmount = Money(required=False, allow_null=True, min_value=Decimal("0"))
    taxAmount = Money(required=False, allow_null=True, min_value=Decimal("0"))
    entryMode = s.ChoiceField(choices=["manual", "upload"], default="manual")
    note = s.CharField(max_length=4000, allow_blank=True, default="")
    allocations = InvoiceEditorAllocation(many=True, max_length=500, required=False)

    def validate_invoiceDate(self, value):
        if value > timezone.localdate():
            raise s.ValidationError("开票日期不能晚于今天")
        return value

    def validate_taxRate(self, value):
        if value is not None and value not in {Decimal(rate) for rate in (0, 1, 3, 6, 9, 13)}:
            raise s.ValidationError("请选择有效税率")
        return value


class InvoiceVoidInput(SettlementCommandSerializer):
    reason = s.CharField(max_length=4000)


class InvoiceAllocationInput(SettlementCommandSerializer):
    invoiceId = s.UUIDField(required=False)
    purchaseOrderId = s.UUIDField(required=False, allow_null=True)
    purchaseOrderLineId = s.UUIDField(required=False, allow_null=True)
    contractVersionId = s.UUIDField(required=False, allow_null=True)
    expenseId = s.UUIDField(required=False, allow_null=True)
    amount = Money(min_value=Decimal("0.000001"))


class ReviewInput(SettlementCommandSerializer):
    result = s.ChoiceField(choices=["verified", "rejected"])
    reason = s.CharField(max_length=4000, allow_blank=True, default="")


class RequestLineInput(StrictSerializer):
    purchaseOrderId = s.UUIDField(required=False, allow_null=True)
    expenseId = s.UUIDField(required=False, allow_null=True)
    employeeAdvanceId = s.UUIDField(required=False, allow_null=True)
    expectedVersion = s.IntegerField(min_value=1, required=False, allow_null=True)
    taskProductId = s.UUIDField(required=False, allow_null=True)
    purchaseAllocationId = s.UUIDField(required=False, allow_null=True)
    settlementQuantity = Quantity(min_value=0, required=False, allow_null=True)
    discount = Money(min_value=0, default=Decimal('0.000000'))
    currentAccount = s.CharField(max_length=64, allow_blank=True, default="")
    subject = s.CharField(max_length=255, allow_blank=True, default="")
    amount = Money(min_value=Decimal("0.000001"))


class InvoiceUsageInput(StrictSerializer):
    invoiceAllocationId = s.UUIDField(required=False)
    invoiceId = s.UUIDField(required=False)
    requestLineNo = s.IntegerField(min_value=1, default=1)
    amount = Money(min_value=Decimal("0.000001"))

    def validate(self,attrs):
        if bool(attrs.get('invoiceId'))==bool(attrs.get('invoiceAllocationId')):raise s.ValidationError('请选择一种正式发票证据引用')
        return attrs


class SubmissionMaterialsInput(StrictSerializer):
    evidenceTypes = s.ListField(child=s.ChoiceField(choices=['invoice', 'contract', 'warehouse']), max_length=3, default=list)
    warehouseNo = s.CharField(max_length=255, allow_blank=True, default='')
    acceptanceInfo = s.CharField(max_length=2000, allow_blank=True, default='')
    attachmentIds = s.ListField(child=s.UUIDField(), max_length=50, default=list)


class RequestInput(SettlementCommandSerializer):
    paymentFormVersion = s.IntegerField(min_value=0, max_value=1, default=0)
    suggestedCashAccountId = s.UUIDField(required=False, allow_null=True)
    submissionMaterials = SubmissionMaterialsInput(required=False, default=dict)
    attachmentDraftId = s.UUIDField(required=False, allow_null=True)
    supervisorUserId = s.CharField(max_length=64, allow_blank=True, default="")
    documentType = s.ChoiceField(choices=["payment", "prepay"], default="payment")
    documentDate = s.DateField(required=False)
    accountingUnit = s.CharField(max_length=255, allow_blank=True, default="")
    accountingSubject = s.CharField(max_length=64, allow_blank=True, default="")
    project = s.CharField(max_length=255, allow_blank=True, default="")
    purpose = s.CharField(max_length=4000, allow_blank=True, default="")
    currency = s.CharField(max_length=3, default="CNY")
    exchangeRate = s.DecimalField(max_digits=18, decimal_places=8, default=1)
    exchangeType = s.ChoiceField(choices=['company','spot','fixed'], default='fixed')
    invoiceLaterReason = s.CharField(max_length=4000, allow_blank=True, default="")
    ledgerId = s.UUIDField()
    kind = s.ChoiceField(choices=["goods", "expense", "non_order", "reimbursement"])
    scenario = s.ChoiceField(choices=["prepay", "payable"], required=False, allow_null=True,
        error_messages={"invalid_choice": "付款类型无效，请选择应付货款或预付货款"})
    # Empty legacy fields remain accepted; historical phases cannot create new requests.
    installment = s.ChoiceField(choices=[""], default="",
        error_messages={"invalid_choice": "分期付款已移除，请重新选择付款类型"})
    purchaseOrderId = s.UUIDField(required=False, allow_null=True)
    expenseId = s.UUIDField(required=False, allow_null=True)
    supplierId = s.CharField(max_length=128, allow_blank=True, default="")
    supplierName = s.CharField(max_length=255)
    payeeName = s.CharField(max_length=255)
    bankName = s.CharField(max_length=255, allow_blank=True, default="")
    bankAccount = s.CharField(max_length=160)
    amount = Money(min_value=Decimal("0.000001"))
    expectedPaymentDate = s.DateField()
    paymentMethod = s.CharField(max_length=100)
    settlementText = s.CharField(max_length=2000, allow_blank=True, default="")
    monthlyDays = s.IntegerField(min_value=1, max_value=365, required=False, allow_null=True)
    note = s.CharField(max_length=4000, allow_blank=True, default="")
    invoiceRequiredLater = s.BooleanField(default=False)
    invoiceDueDate = s.DateField(required=False, allow_null=True)
    invoiceOwnerUserId = s.CharField(max_length=64, allow_blank=True, default="")
    resubmissionOf = s.UUIDField(required=False, allow_null=True)
    lines = RequestLineInput(many=True, min_length=1, max_length=500)
    invoiceUsages = InvoiceUsageInput(many=True, required=False, max_length=500, default=list)

    def validate_expectedPaymentDate(self, value):
        if value < timezone.localdate():
            raise s.ValidationError("期望付款日期不能早于今天")
        return value


class DraftInput(RequestInput):
    kind = s.ChoiceField(choices=["goods", "expense", "non_order", "reimbursement"], default="non_order")
    payeeName = s.CharField(max_length=255, allow_blank=True, default="")
    supplierName = s.CharField(max_length=255, allow_blank=True, default="")
    bankAccount = s.CharField(max_length=160, allow_blank=True, default="")


class DraftActionInput(SettlementCommandSerializer):
    supervisorUserId = s.CharField(max_length=64, allow_blank=True, default="")
    action = s.ChoiceField(choices=["submit", "cancel"])
    reason = s.CharField(max_length=4000, allow_blank=True, default="")


class TransitionInput(SettlementCommandSerializer):
    action = s.ChoiceField(choices=["withdraw", "accept", "return", "approve", "reject", "confirm-invoice-later"])
    reason = s.CharField(max_length=4000, allow_blank=True, default="")


class ProvideInvoiceInput(SettlementCommandSerializer):
    expectedVersion = s.IntegerField(min_value=1)
    invoiceUsages = InvoiceUsageInput(many=True, min_length=1, max_length=500)


class TransactionInput(SettlementCommandSerializer):
    feedbackSource = s.CharField(max_length=255, required=False, allow_blank=True)
    payerAccountId = s.UUIDField(required=False)
    cashAccountId = s.UUIDField(required=False)
    amount = Money(min_value=Decimal("0.000001"))
    paymentDate = s.DateField()
    paymentMethod = s.CharField(max_length=100)
    bankVoucher = s.CharField(max_length=160)
    note = s.CharField(max_length=4000, allow_blank=True, default="")
    lines = s.ListField(child=s.DictField(), required=False, allow_empty=True, default=list)


class CorrectionInput(TransactionInput):
    replacesTransactionId = s.UUIDField()
    correctionReason = s.CharField(max_length=4000)


class AdjustmentInput(SettlementCommandSerializer):
    purchaseOrderId = s.UUIDField()
    kind = s.ChoiceField(choices=["return_deduction", "price_discount", "agreement_credit"])
    returnRequestId = s.UUIDField(required=False, allow_null=True)
    agreementReceiptId = s.CharField(max_length=128, allow_blank=True, default="")
    amount = Money(min_value=Decimal("0.000001"))
    reference = s.CharField(max_length=160)
    reason = s.CharField(max_length=4000)
    redInvoiceDueDate = s.DateField(required=False, allow_null=True)
    redInvoiceReference = s.CharField(max_length=160, allow_blank=True, default="")


class RefundInput(SettlementCommandSerializer):
    purchaseOrderId = s.UUIDField()
    amount = Money(min_value=Decimal("0.000001"))
    receivedDate = s.DateField()
    bankReference = s.CharField(max_length=160)
    note = s.CharField(max_length=4000, allow_blank=True, default="")


class BatchInput(SettlementCommandSerializer):
    ledgerId = s.UUIDField()
    requestIds = s.ListField(child=s.UUIDField(), allow_empty=False)
    note = s.CharField(max_length=4000, allow_blank=True, default="")


class RequestBatchInput(SettlementCommandSerializer):
    ledgerId = s.UUIDField()
    requests = RequestInput(many=True, min_length=1, max_length=100)


class RedInvoiceInput(SettlementCommandSerializer):
    expectedVersion = s.IntegerField(min_value=1)
    reference = s.CharField(max_length=160)
