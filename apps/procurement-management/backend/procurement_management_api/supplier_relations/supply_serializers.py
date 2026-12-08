from ..shared.serializers import Price
from decimal import Decimal

from rest_framework import serializers as s

from ..shared.serializers import StrictSerializer


class SupplySupplierQuery(StrictSerializer):
    supplierId = s.UUIDField(required=False)
    companySubjectId = s.CharField(required=False, max_length=128)
    q = s.CharField(required=False, allow_blank=True)
    cooperation = s.CharField(max_length=100, required=False, allow_blank=True)
    settlementMethod = s.CharField(max_length=100, required=False, allow_blank=True)
    page = s.IntegerField(min_value=1, required=False)
    pageSize = s.IntegerField(min_value=1, max_value=100, required=False)


class SupplyValueFilters(StrictSerializer):
    unitExact = s.CharField(max_length=32, required=False, allow_blank=True)
    referencePriceMin = Price(min_value=Decimal("0"), required=False)
    referencePriceMax = Price(min_value=Decimal("0"), required=False)
    referencePriceDateFrom = s.DateField(required=False)
    referencePriceDateTo = s.DateField(required=False)

    def validate(self, attrs):
        for lower, upper in [("referencePriceMin", "referencePriceMax"),
                             ("referencePriceDateFrom", "referencePriceDateTo"),
                             ("supplierCountMin", "supplierCountMax")]:
            if lower in attrs and upper in attrs and attrs[lower] > attrs[upper]:
                raise s.ValidationError({upper: "范围上限不能小于下限"})
        return attrs


class SupplyQuery(SupplyValueFilters):
    supplierId = s.UUIDField(required=False)
    kind = s.ChoiceField(choices=["purchase", "outsource"], required=False)
    q = s.CharField(required=False, allow_blank=True)
    itemCode = s.CharField(required=False, allow_blank=True)
    itemName = s.CharField(required=False, allow_blank=True)
    model = s.CharField(required=False, allow_blank=True)
    unit = s.CharField(required=False, allow_blank=True)
    note = s.CharField(max_length=4000, required=False, allow_blank=True)
    enabled = s.BooleanField(required=False)
    isPreferred = s.BooleanField(required=False)
    source = s.ChoiceField(choices=["manual", "history", "order", "import"], required=False)
    association = s.ChoiceField(choices=["linked", "pending"], required=False)
    page = s.IntegerField(min_value=1, required=False)
    pageSize = s.IntegerField(min_value=1, max_value=100, required=False)


class MaterialQuery(SupplyValueFilters):
    q = s.CharField(max_length=255, required=False, allow_blank=True)
    itemCode = s.CharField(max_length=255, required=False, allow_blank=True)
    itemName = s.CharField(max_length=255, required=False, allow_blank=True)
    model = s.CharField(max_length=255, required=False, allow_blank=True)
    unit = s.CharField(max_length=32, required=False, allow_blank=True)
    supplierCountMin = s.IntegerField(min_value=0, required=False)
    supplierCountMax = s.IntegerField(min_value=0, required=False)
    supplier = s.CharField(max_length=255, required=False, allow_blank=True)
    association = s.ChoiceField(choices=["linked", "pending", "active", "inactive"], required=False)
    kind = s.ChoiceField(choices=["purchase", "outsource"], required=False)
    enabled = s.BooleanField(required=False)
    page = s.IntegerField(min_value=1, required=False)
    pageSize = s.IntegerField(min_value=1, max_value=100, required=False)


class SupplyFilterOptions(SupplyQuery):
    field = s.ChoiceField(choices=['unitExact'])
    optionQuery = s.CharField(max_length=200, required=False, allow_blank=True)
    optionPage = s.IntegerField(min_value=1, required=False)


class MaterialFilterOptions(MaterialQuery):
    field = s.ChoiceField(choices=['unitExact'])
    optionQuery = s.CharField(max_length=200, required=False, allow_blank=True)
    optionPage = s.IntegerField(min_value=1, required=False)


class SupplyCreate(StrictSerializer):
    operationId = s.UUIDField()
    supplierId = s.UUIDField()
    itemIds = s.ListField(child=s.UUIDField(), min_length=1, max_length=100)
    kind = s.ChoiceField(choices=["purchase", "outsource"])
    enabled = s.BooleanField(default=True)
    isPreferred = s.BooleanField(default=False)
    note = s.CharField(max_length=4000, allow_blank=True, default="")
    referencePrice = Price(min_value=Decimal("0"), allow_null=True, required=False)
    referencePriceDate = s.DateField(allow_null=True, required=False)


class SupplyPatch(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    enabled = s.BooleanField(required=False)
    isPreferred = s.BooleanField(required=False)
    note = s.CharField(max_length=4000, allow_blank=True, required=False)
    itemId = s.UUIDField(required=False)
    referencePrice = Price(min_value=Decimal("0"), allow_null=True, required=False)
    referencePriceDate = s.DateField(allow_null=True, required=False)


class SupplyDelete(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    itemId = s.UUIDField()


class ResolveItem(StrictSerializer):
    key = s.CharField(max_length=255)
    itemId = s.UUIDField(required=False, allow_null=True)
    itemCode = s.CharField(max_length=128, allow_blank=True, required=False)
    unit = s.CharField(max_length=32, allow_blank=True, required=False)


class SupplyResolve(StrictSerializer):
    ledgerId = s.UUIDField()
    kind = s.ChoiceField(choices=["purchase", "outsource"])
    items = ResolveItem(many=True, allow_empty=False)

    def validate_items(self, value):
        if len(value) > 500 or len({row["key"] for row in value}) != len(value):
            raise s.ValidationError("一次最多查询 500 条物料，且明细 key 不得重复")
        return value
