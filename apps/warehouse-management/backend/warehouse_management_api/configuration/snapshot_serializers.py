"""Company records and aggregate defaults intentionally have different optional keys."""
from rest_framework import serializers

from ..platform_api.serializers import ListQuerySerializer


class ConfigurationQuerySerializer(ListQuerySerializer):
    pass


class ConfigurationRecordSerializer(serializers.Serializer):
    id = serializers.CharField()
    companyId = serializers.CharField()
    companyName = serializers.CharField(required=False)
    companyCode = serializers.CharField(required=False)
    createdAt = serializers.CharField(required=False)
    updatedAt = serializers.CharField(required=False)
    version = serializers.CharField(required=False)
    sortOrder = serializers.IntegerField()
    order = serializers.IntegerField(required=False)
    builtIn = serializers.BooleanField(required=False)


class QueryFieldSnapshotSerializer(ConfigurationRecordSerializer):
    key = serializers.CharField(required=False)
    fieldKey = serializers.CharField()
    label = serializers.CharField()
    fieldLabel = serializers.CharField()
    description = serializers.CharField()
    sourceKey = serializers.CharField()
    enabled = serializers.BooleanField()


class MovementFieldSnapshotSerializer(ConfigurationRecordSerializer):
    key = serializers.CharField(required=False)
    fieldKey = serializers.CharField()
    label = serializers.CharField()
    description = serializers.CharField()
    sourceKey = serializers.CharField()
    enabled = serializers.BooleanField()


class WidgetSnapshotSerializer(ConfigurationRecordSerializer):
    widgetKey = serializers.CharField()
    roleKey = serializers.CharField()
    widgetType = serializers.CharField()
    label = serializers.CharField()
    displayValue = serializers.CharField()
    note = serializers.CharField()
    icon = serializers.CharField()
    tone = serializers.CharField()
    enabled = serializers.BooleanField()


class ParameterSnapshotSerializer(ConfigurationRecordSerializer):
    moduleKey = serializers.CharField()
    name = serializers.CharField()
    scope = serializers.CharField()
    value = serializers.CharField()
    status = serializers.CharField()
    icon = serializers.CharField()
    isBuiltin = serializers.BooleanField()


class ConfigurationSnapshotSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    companyId = serializers.CharField()
    revision = serializers.CharField(allow_null=True)
    readOnly = serializers.BooleanField(required=False)


class QueryFieldResponseSerializer(ConfigurationSnapshotSerializer):
    items = QueryFieldSnapshotSerializer(many=True)
    item = QueryFieldSnapshotSerializer(required=False)


class MovementFieldResponseSerializer(ConfigurationSnapshotSerializer):
    items = MovementFieldSnapshotSerializer(many=True)
    item = MovementFieldSnapshotSerializer(required=False)


class WidgetResponseSerializer(ConfigurationSnapshotSerializer):
    items = WidgetSnapshotSerializer(many=True)
    item = WidgetSnapshotSerializer(required=False)


class ParameterResponseSerializer(ConfigurationSnapshotSerializer):
    items = ParameterSnapshotSerializer(many=True)
    item = ParameterSnapshotSerializer(required=False)
