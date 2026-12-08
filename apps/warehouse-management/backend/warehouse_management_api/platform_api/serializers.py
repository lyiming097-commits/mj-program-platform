"""Stable wire fields shared by the domain HTTP adapters."""
from rest_framework import serializers

from ..companies.scope import company_of
from ..application.contracts import parse_decimal
from .exceptions import DomainError


class StrictSerializer(serializers.Serializer):
    companyId = serializers.CharField(required=False, allow_blank=True)
    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise DomainError('请求必须是 JSON 对象', code='INVALID_JSON')
        unknown = set(data) - set(self.fields)
        if unknown:
            raise DomainError('请求包含不可写字段：' + sorted(unknown)[0], code='INVALID_FIELD')
        return super().to_internal_value(data)


class StringIdField(serializers.CharField):
    def __init__(self, **kwargs):
        kwargs.setdefault('allow_null', True)
        super().__init__(**kwargs)

    def to_representation(self, value):
        return None if value is None else str(value)


class DecimalStringField(serializers.CharField):
    def __init__(self, *, places=6, signed=False, max_digits=20, **kwargs):
        self.places, self.signed, self.max_digits = places, signed, max_digits
        super().__init__(**kwargs)

    def to_internal_value(self, value):
        return format(parse_decimal(value, places=self.places, signed=self.signed, max_digits=self.max_digits), f'.{self.places}f')

    def to_representation(self, value):
        return format(value, f'.{self.places}f')


class IsoDateTimeField(serializers.DateTimeField):
    def to_representation(self, value):
        return value.isoformat() if value is not None else None


class RecordSerializer(serializers.ModelSerializer):
    def to_representation(self, instance):
        result = super().to_representation(instance)
        company = company_of(instance)
        if company:
            result.update(companyId=str(company.pk), companyName=company.name, companyCode=company.code)
        from ..application.display_fields import display_fields
        result.update(display_fields(instance))
        from ..source_documents.field_snapshots import snapshot_representation
        result.update(snapshot_representation(instance))
        if instance._meta.model_name in ('purchaseorder', 'outsourcedorder', 'inboundorder', 'purchasereturn'):
            from ..integrations.procurement.representations import collaboration_status
            result['procurementIntegration'] = collaboration_status(instance)
        return result


class StrictBooleanField(serializers.Field):
    def validate_empty_values(self, data):
        if data is None:
            from ..application.inventory_costs import confirmation_flag
            confirmation_flag(data)
        return super().validate_empty_values(data)

    def to_internal_value(self, value):
        from ..application.inventory_costs import confirmation_flag
        return confirmation_flag(value)


class InventoryCostField(DecimalStringField):
    def __init__(self, **kwargs):
        kwargs.update(places=6, max_digits=22, allow_null=True, allow_blank=True)
        super().__init__(**kwargs)

    def to_internal_value(self, value):
        from ..application.inventory_costs import inventory_cost
        return format(inventory_cost(value), '.6f')


class CommandSerializer(StrictSerializer):
    companyId = StringIdField(required=False)
    key = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    version = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    revision = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    zeroCostConfirmed = StrictBooleanField(required=False)


class DeleteSerializer(StrictSerializer):
    companyId = StringIdField(required=False)
    revision = serializers.CharField(required=False, allow_blank=True)
    version = serializers.CharField(required=False, allow_blank=True)


class ListQuerySerializer(serializers.Serializer):
    usableOnly = serializers.BooleanField(required=False)
    categoryId = serializers.CharField(required=False, allow_blank=True)
    includeDescendants = serializers.BooleanField(required=False)
    uncategorized = serializers.BooleanField(required=False)
    category = serializers.CharField(required=False, allow_blank=True)
    direction = serializers.ChoiceField(choices=('inbound', 'outbound'), required=False)
    lineId = serializers.CharField(required=False, allow_blank=True)
    barcode = serializers.CharField(required=False, allow_blank=True)
    productionTaskId = serializers.CharField(required=False, allow_blank=True)
    ids = serializers.CharField(required=False, allow_blank=True)
    summaryOnly = serializers.BooleanField(required=False)
    filters = serializers.CharField(required=False, allow_blank=True)
    sort = serializers.CharField(required=False, allow_blank=True)
    purchaseOrderId = serializers.CharField(required=False, allow_blank=True)
    originalInboundId = serializers.CharField(required=False, allow_blank=True)
    sourceId = serializers.CharField(required=False, allow_blank=True)
    companyId = serializers.CharField(required=False, allow_blank=True)
    page = serializers.CharField(required=False)
    pageSize = serializers.CharField(required=False)
    q = serializers.CharField(required=False, allow_blank=True)
    keyword = serializers.CharField(required=False, allow_blank=True)
    warehouseId = serializers.CharField(required=False, allow_blank=True)
    materialId = serializers.CharField(required=False, allow_blank=True)
    lotId = serializers.CharField(required=False, allow_blank=True)
    locationId = serializers.CharField(required=False, allow_blank=True)
    status = serializers.CharField(required=False, allow_blank=True)


class ItemResponseSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    item = serializers.DictField()


class ListResponseSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    items = serializers.ListField(child=serializers.DictField())
    pagination = serializers.DictField()


class HealthResponseSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    code = serializers.CharField(required=False)
    database = serializers.CharField(required=False)


class SessionResponseSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    userId = serializers.CharField()
    name = serializers.CharField()
    actorUserId = serializers.CharField()
    actorName = serializers.CharField()
    isProxying = serializers.BooleanField()
    canUseSystemAdmin = serializers.BooleanField()
    appPermission = serializers.CharField()
    canManageApp = serializers.BooleanField()
