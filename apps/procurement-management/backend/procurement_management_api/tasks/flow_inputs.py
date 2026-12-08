from decimal import Decimal
from rest_framework import serializers as s
from ..shared.serializers import CommandSerializer, Price, Quantity, StrictSerializer
from ..bom.serializers import DispositionInput


class FlowCommand(CommandSerializer):
    operationId = s.UUIDField()


class FlowPrice(Price):
    def to_internal_value(self, value):
        amount = super().to_internal_value(value)
        legacy = amount.quantize(Decimal('0.0001'))
        # Task and reservation commands hash validated decimal strings. Keep the
        # old representation whenever it expresses the entire value.
        return legacy if amount == legacy else amount


class TechnicalInput(FlowCommand):
    productId = s.UUIDField()
    splitKey = s.CharField(max_length=128, allow_blank=True, default="")
    field = s.ChoiceField(choices=["drawing", "bom"])
    value = s.BooleanField()


class DirectPurchaseLine(StrictSerializer):
    productId = s.UUIDField()
    quantity = Quantity(min_value="0.000001")
    unitPrice = FlowPrice(min_value=0, default="0")
    requiredDate = s.DateField(required=False, allow_null=True)
    note = s.CharField(max_length=2000, allow_blank=True, default="")


class DirectPurchaseInput(FlowCommand):
    supplierProfileId = s.UUIDField(required=False, allow_null=True, default=None)
    approverUserId = s.CharField(max_length=64, allow_blank=True, default="")
    requiredDate = s.DateField(required=False, allow_null=True, default=None)
    note = s.CharField(max_length=4000, allow_blank=True, default="")
    items = DirectPurchaseLine(many=True, min_length=1, max_length=500)


class PreparationLine(DispositionInput):
    purchaserUserId = s.CharField(max_length=64, allow_blank=True, required=False)
    materialRuleVersion = s.CharField(max_length=64, allow_blank=True, required=False)
    supplierProfileId = s.UUIDField(required=False, allow_null=True, default=None)
    unitPrice = FlowPrice(min_value=0, default="0")
    requiredDate = s.DateField(required=False, allow_null=True, default=None)


class PreparationInput(FlowCommand):
    productionRelease = s.JSONField(required=False)
    prePurchase = s.BooleanField(default=False)
    preOutsource = s.BooleanField(required=False)
    purchaseOrderMode = s.ChoiceField(choices=["separate", "by_supplier"], default="separate")
    productId = s.UUIDField()
    splitKey = s.CharField(max_length=128, allow_blank=True, default="")
    action = s.ChoiceField(choices=["stock", "finished", "parts", "production"])
    quantity = Quantity(min_value="0.000001")
    reserveQuantity = Quantity(min_value=0, default="0")
    registeredDate = s.DateField(required=False)
    handlerUserId = s.CharField(max_length=64, required=False)
    supplierProfileId = s.UUIDField(required=False, allow_null=True, default=None)
    unitPrice = FlowPrice(min_value=0, default="0")
    requiredDate = s.DateField(required=False, allow_null=True, default=None)
    note = s.CharField(max_length=4000, allow_blank=True, default="")
    completed = s.BooleanField(default=False)
    runId = s.UUIDField(required=False, allow_null=True, default=None)
    runVersion = s.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    items = PreparationLine(many=True, max_length=1000, default=list)
    inventorySignature = s.CharField(max_length=128, allow_blank=True, default='')
    warehouseIds = s.ListField(child=s.CharField(max_length=64), max_length=200, default=list)

    def validate(self, data):
        # Pre-purchase metadata comes from the effective session and task.
        # Accept legacy fields for command replay, but the service ignores them.
        if not (data['action'] == 'parts' and data['prePurchase']) and not (data['action'] == 'production' and data.get('preOutsource') and all(row['action'] == 'outsource' for row in data['items'])):
            missing = {key: '此字段是必填项。' for key in ('registeredDate', 'handlerUserId') if key not in data}
            if missing:
                raise s.ValidationError(missing)
        return data


class FinishedInboundInput(PreparationInput):
    warehouseId = s.CharField(max_length=64)
    unitCost = FlowPrice(min_value=0)
    zeroCostConfirmed = s.BooleanField(default=False)


class ExpenseConfirmationInput(FlowCommand):
    confirmed = s.BooleanField()


class NoExternalInput(FlowCommand):
    confirmed = s.BooleanField()


from ..settlement.serializers import ExpenseInput, ExpenseAllocationLine


class TaskExpenseInput(ExpenseInput):
    expectedVersion = s.IntegerField(min_value=1)
    expenseId = s.UUIDField(required=False, allow_null=True, default=None)
    expenseVersion = s.IntegerField(min_value=1, required=False, allow_null=True)
    purchaseOrderId = s.UUIDField(required=False, allow_null=True, default=None)
    allocations = ExpenseAllocationLine(many=True, min_length=1, max_length=500, required=False)


class AssemblyCompletionInboundInput(FlowCommand):
    productId = s.UUIDField()
    splitKey = s.CharField(max_length=128, allow_blank=True, default='')
    recordId = s.UUIDField()
    warehouseId = s.CharField(max_length=64)
    unitCost = FlowPrice(min_value=0)
    zeroCostConfirmed = s.BooleanField(default=False)
    confirmed = s.BooleanField()


class PreparationUpdateInput(FlowCommand):
    registrationId = s.UUIDField()
    registrationVersion = s.IntegerField(min_value=1)
    registeredDate = s.DateField()
    handlerUserId = s.CharField(max_length=64)
    note = s.CharField(max_length=4000, allow_blank=True, default="")
    completed = s.BooleanField(required=False)
