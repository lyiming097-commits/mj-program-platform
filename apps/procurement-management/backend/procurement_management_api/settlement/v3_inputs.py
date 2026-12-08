from decimal import Decimal
from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, Money, Quantity
from .serializers import SettlementCommandSerializer, RequestInput, InvoiceEditorAllocation


class AdvanceInput(SettlementCommandSerializer):
    ledgerId = s.UUIDField()
    purchaseOrderId = s.UUIDField(required=False)
    expenseId = s.UUIDField(required=False)
    employeeUserId = s.CharField(max_length=64)
    amount = Money(min_value=Decimal('.000001'))
    paidDate = s.DateField()
    voucher = s.CharField(max_length=160)
    attachmentId = s.UUIDField()
    note = s.CharField(max_length=4000, allow_blank=True, default='')
    bankAccount = s.CharField(max_length=255, allow_blank=True, default='')
    bankName = s.CharField(max_length=255, allow_blank=True, default='')

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if bool(attrs.get('purchaseOrderId')) == bool(attrs.get('expenseId')):
            raise s.ValidationError('请选择且仅选择一个采购单或辅费来源')
        return attrs


class AdvanceUploadInput(AdvanceInput):
    # New multipart commands carry real files, not a made-up bank voucher.
    voucher = None
    attachmentId = None


class BenefitLine(StrictSerializer):
    taskProductId = s.UUIDField()
    weight = Quantity(min_value=0, required=False, allow_null=True)
    volume = Quantity(min_value=0, required=False, allow_null=True)
    price = Money(min_value=0, required=False, allow_null=True)
    businessAmount = Money(min_value=0, required=False, allow_null=True)


class BenefitInput(SettlementCommandSerializer):
    items = BenefitLine(many=True, max_length=500)
    reason = s.CharField(max_length=4000)


class CostLine(StrictSerializer):
    taskProductId = s.UUIDField()
    amount = Money(min_value=0)


class CostBusinessLine(CostLine):
    purchaseOrderId = s.UUIDField()


class CostInput(SettlementCommandSerializer):
    businessItems = CostBusinessLine(many=True, max_length=500, required=False)
    taskProductIds = s.ListField(child=s.UUIDField(), min_length=1, max_length=500, required=False)
    targetAmount = Money(min_value=Decimal('.000001'), required=False)
    bases = BenefitLine(many=True, max_length=500, required=False)
    method = s.ChoiceField(choices=['amount','quantity','weight','volume','price','manual','equal'])
    items = CostLine(many=True, required=False, max_length=500, default=list)
    reason = s.CharField(max_length=4000)
    preview = s.BooleanField(default=False)


class ReminderInput(SettlementCommandSerializer):
    ledgerId = s.UUIDField()
    objectType = s.ChoiceField(choices=['request','invoice','expense'])
    objectId = s.UUIDField()
    recipientUserId = s.CharField(max_length=64)
    content = s.CharField(max_length=4000)


class RecognitionInput(SettlementCommandSerializer):
    attachmentId = s.UUIDField()


class RecognitionUploadInput(SettlementCommandSerializer):
    ledgerId = s.UUIDField()
    file = s.FileField()


class AssociationInput(SettlementCommandSerializer):
    items = InvoiceEditorAllocation(many=True, max_length=500)


class ExportInput(SettlementCommandSerializer):
    ledgerId = s.UUIDField(required=False,allow_null=True)
    kind = s.ChoiceField(choices=['export','handoff'])
    view = s.ChoiceField(choices=['purchases','sources','requests','expenses','invoices','drafts','advances','missing-invoices','cost-history'])
    filters = s.DictField(default=dict)


class AccountInput(SettlementCommandSerializer):
    ledgerId = s.UUIDField()
    code = s.CharField(max_length=64)
    name = s.CharField(max_length=255)
    kind = s.ChoiceField(choices=['current','cash','bank'])
    enabled = s.BooleanField(default=True)
    details = s.DictField(default=dict)


class GroupInput(SettlementCommandSerializer):
    ledgerId = s.UUIDField()
    requests = RequestInput(many=True, min_length=1, max_length=100)
    previewToken = s.CharField(max_length=128, required=False)
    draftId = s.UUIDField(required=False)
    draftVersion = s.IntegerField(min_value=1, required=False)


class ExpenseRuleInput(SettlementCommandSerializer):
    ledgerId = s.UUIDField()
    category = s.CharField(max_length=100)
    method = s.ChoiceField(choices=['amount','quantity','weight','volume','price','manual','equal'])
    enabled = s.BooleanField(default=True)
