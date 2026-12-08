"""Explicit HTTP representations; field names preserve the warehouse API contract."""
from rest_framework import serializers
from ..platform_api.serializers import RecordSerializer, StrictSerializer, StringIdField, DecimalStringField, IsoDateTimeField
from .models import WarehouseParameter, InventoryQueryField, MovementListField, DashboardWidget


class WarehouseParameterSerializer(RecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    moduleKey = serializers.CharField(read_only=True, source='module_key')
    name = serializers.CharField(read_only=True)
    scope = serializers.CharField(read_only=True)
    value = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    icon = serializers.CharField(read_only=True)
    isBuiltin = serializers.BooleanField(read_only=True, source='is_builtin')
    sortOrder = serializers.IntegerField(read_only=True, source='sort_order')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = WarehouseParameter
        fields = ('companyId', 'id', 'moduleKey', 'name', 'scope', 'value', 'status', 'icon', 'isBuiltin', 'sortOrder', 'createdAt', 'updatedAt', 'version')


class WarehouseParameterInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    revision = serializers.CharField(required=False, allow_blank=True)
    companyId = StringIdField(required=False)
    moduleKey = serializers.CharField(required=False, allow_blank=True, max_length=64)
    name = serializers.CharField(required=False, allow_blank=True, max_length=128)
    scope = serializers.CharField(required=False, allow_blank=True, max_length=128)
    value = serializers.CharField(required=False, allow_blank=True)
    status = serializers.CharField(required=False, allow_blank=True, max_length=16)
    icon = serializers.CharField(required=False, allow_blank=True, max_length=64)
    isBuiltin = serializers.BooleanField(required=False)
    sortOrder = serializers.IntegerField(required=False)

class InventoryQueryFieldSerializer(RecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    fieldKey = serializers.CharField(read_only=True, source='field_key')
    label = serializers.CharField(read_only=True)
    fieldLabel = serializers.CharField(read_only=True, source='field_label')
    description = serializers.CharField(read_only=True)
    sourceKey = serializers.CharField(read_only=True, source='source_key')
    enabled = serializers.BooleanField(read_only=True)
    sortOrder = serializers.IntegerField(read_only=True, source='sort_order')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = InventoryQueryField
        fields = ('companyId', 'id', 'fieldKey', 'label', 'fieldLabel', 'description', 'sourceKey', 'enabled', 'sortOrder', 'createdAt', 'updatedAt', 'version')


class MovementListFieldSerializer(RecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    fieldKey = serializers.CharField(read_only=True, source='field_key')
    label = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    sourceKey = serializers.CharField(read_only=True, source='source_key')
    enabled = serializers.BooleanField(read_only=True)
    sortOrder = serializers.IntegerField(read_only=True, source='sort_order')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = MovementListField
        fields = ('companyId', 'id', 'fieldKey', 'label', 'description', 'sourceKey', 'enabled', 'sortOrder', 'createdAt', 'updatedAt', 'version')


class MovementListFieldInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    revision = serializers.CharField(required=False, allow_blank=True)
    companyId = StringIdField(required=False)
    fieldKey = serializers.CharField(required=False, allow_blank=True, max_length=64)
    label = serializers.CharField(required=False, allow_blank=True, max_length=128)
    description = serializers.CharField(required=False, allow_blank=True, max_length=500)
    sourceKey = serializers.CharField(required=False, allow_blank=True, max_length=64)
    enabled = serializers.BooleanField(required=False)
    sortOrder = serializers.IntegerField(required=False)

class DashboardWidgetSerializer(RecordSerializer):
    companyId = StringIdField(read_only=True, source='company_id')
    id = StringIdField(read_only=True)
    roleKey = serializers.CharField(read_only=True, source='role_key')
    widgetKey = serializers.CharField(read_only=True, source='widget_key')
    widgetType = serializers.CharField(read_only=True, source='widget_type')
    label = serializers.CharField(read_only=True)
    displayValue = serializers.CharField(read_only=True, source='display_value')
    note = serializers.CharField(read_only=True)
    icon = serializers.CharField(read_only=True)
    tone = serializers.CharField(read_only=True)
    enabled = serializers.BooleanField(read_only=True)
    sortOrder = serializers.IntegerField(read_only=True, source='sort_order')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = DashboardWidget
        fields = ('companyId', 'id', 'roleKey', 'widgetKey', 'widgetType', 'label', 'displayValue', 'note', 'icon', 'tone', 'enabled', 'sortOrder', 'createdAt', 'updatedAt', 'version')


class DashboardWidgetInputSerializer(StrictSerializer):
    version = serializers.CharField(required=False, allow_blank=True)
    revision = serializers.CharField(required=False, allow_blank=True)
    companyId = StringIdField(required=False)
    roleKey = serializers.CharField(required=False, allow_blank=True, max_length=32)
    widgetKey = serializers.CharField(required=False, allow_blank=True, max_length=64)
    widgetType = serializers.CharField(required=False, allow_blank=True, max_length=16)
    label = serializers.CharField(required=False, allow_blank=True, max_length=128)
    displayValue = serializers.CharField(required=False, allow_blank=True, max_length=128)
    note = serializers.CharField(required=False, allow_blank=True, max_length=500)
    icon = serializers.CharField(required=False, allow_blank=True, max_length=64)
    tone = serializers.CharField(required=False, allow_blank=True, max_length=32)
    enabled = serializers.BooleanField(required=False)
    sortOrder = serializers.IntegerField(required=False)
