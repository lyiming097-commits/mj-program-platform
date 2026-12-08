"""Dedicated return inputs: legacy agreement contracts remain unchanged."""
from decimal import Decimal
from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, Quantity, Money


class ReturnQuery(StrictSerializer):
    page = s.IntegerField(min_value=1, default=1)
    pageSize = s.ChoiceField(choices=[20, 50, 100], default=20)
    q = s.CharField(max_length=255, allow_blank=True, default="")
    supplierId = s.UUIDField(required=False)
    ownerUserId = s.CharField(max_length=64, required=False, allow_blank=True)
    category = s.ChoiceField(choices=['mould', 'sample', 'rebate', 'other'], required=False)
    status = s.ChoiceField(choices=['open', 'closed', 'all'], default='open')


class ReturnInput(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1, default=1)
    supplierId = s.UUIDField()
    returnCategory = s.ChoiceField(choices=['mould', 'sample', 'rebate', 'other'])
    contactName = s.CharField(max_length=100, allow_blank=True, required=False)
    contactPhone = s.CharField(max_length=100, allow_blank=True, required=False)
    itemName = s.CharField(max_length=255)
    itemCode = s.CharField(max_length=128, allow_blank=True, default='')
    quantityLimit = Quantity(min_value='0.000001', allow_null=True, default=None)
    conditionText = s.CharField(max_length=500, allow_blank=True, default='')
    mouldFee = Money(min_value=0, allow_null=True, default=None)
    returnAmount = Money(min_value=0, allow_null=True, default=None)
    contractDate = s.DateField(allow_null=True, default=None)
    ownerUserId = s.CharField(max_length=64)
    effectiveFrom = s.DateField()
    effectiveTo = s.DateField(allow_null=True, default=None)
    openingQuantity = Quantity(min_value=0, default='0')
    openingBasis = s.CharField(max_length=4000, allow_blank=True, default='')
    unit = s.CharField(max_length=32, allow_blank=True, default='')
    materialIds = s.ListField(child=s.UUIDField(), max_length=500, default=list)
    basis = s.CharField(max_length=4000, allow_blank=True, default='')
    recalculationConfirmed = s.BooleanField(default=False)

    def validate(self, data):
        if data['quantityLimit'] is None and not data['conditionText'].strip():
            raise s.ValidationError({'conditionText': '请填写数量门槛或文字条件（未知可填待确认）'})
        if data['effectiveTo'] and data['effectiveTo'] < data['effectiveFrom']:
            raise s.ValidationError({'effectiveTo': '截止日期不能早于起算日'})
        if data['openingQuantity'] and not data['openingBasis'].strip():
            raise s.ValidationError({'openingBasis': '历史期初数量必须填写依据'})
        if len(data['materialIds']) != len(set(data['materialIds'])):
            raise s.ValidationError({'materialIds': '累计物料不能重复'})
        return data


class ReturnAction(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    kind = s.ChoiceField(choices=['note', 'eligibility', 'partial', 'completed', 'close'])
    amount = Money(min_value=0, default=Decimal('0'))
    occurredOn = s.DateField()
    note = s.CharField(max_length=4000)

    def validate(self, data):
        if data['kind'] not in ['partial', 'completed'] and data['amount']:
            raise s.ValidationError({'amount': '本操作不登记返还金额'})
        return data
