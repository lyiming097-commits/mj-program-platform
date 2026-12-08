"""Explicit HTTP representations; field names preserve the warehouse API contract."""
from rest_framework import serializers
from ..platform_api.serializers import RecordSerializer, StrictSerializer, StringIdField, DecimalStringField, IsoDateTimeField
from .models import AppPermissionRule, AppConfigurationRevision


class PermissionRuleInputSerializer(StrictSerializer):
    permission = serializers.CharField(required=False, allow_blank=True)
    scopeType = serializers.CharField(required=False, allow_blank=True)
    targetId = serializers.CharField(required=False, allow_blank=True)
    targetName = serializers.CharField(required=False, allow_blank=True)
    sortOrder = serializers.JSONField(required=False)


class PermissionWriteSerializer(StrictSerializer):
    revision = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    orgRevision = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    items = PermissionRuleInputSerializer(many=True)


class PermissionRuleResponseSerializer(serializers.Serializer):
    # Permission assignment IDs have always been JSON integers.
    id = serializers.IntegerField()
    permission = serializers.CharField()
    permissionLabel = serializers.CharField()
    scopeType = serializers.CharField()
    scopeLabel = serializers.CharField()
    targetId = serializers.CharField()
    targetName = serializers.CharField()
    sortOrder = serializers.IntegerField()
    createdBy = serializers.CharField()
    createdAt = serializers.CharField()
    updatedAt = serializers.CharField()


class PermissionSnapshotSerializer(serializers.Serializer):
    items = PermissionRuleResponseSerializer(many=True)
    revision = serializers.CharField()


class PermissionWriteResponseSerializer(PermissionSnapshotSerializer):
    ok = serializers.BooleanField()
    orgRevision = serializers.JSONField()


class PermissionDirectoryResponseSerializer(serializers.Serializer):
    # Auth owns the organization snapshot fields; retain its complete records.
    departments = serializers.ListField(child=serializers.DictField())
    roles = serializers.ListField(child=serializers.DictField())
    employees = serializers.ListField(child=serializers.DictField())
    directorySource = serializers.CharField()
    orgRevision = serializers.JSONField()


class AppPermissionRuleSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    permission = serializers.CharField(read_only=True)
    scopeType = serializers.CharField(read_only=True, source='scope_type')
    targetId = serializers.CharField(read_only=True, source='target_id')
    targetName = serializers.CharField(read_only=True, source='target_name')
    sortOrder = serializers.IntegerField(read_only=True, source='sort_order')
    createdBy = serializers.CharField(read_only=True, source='created_by')
    createdAt = IsoDateTimeField(read_only=True, source='created_at')
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = AppPermissionRule
        fields = ('id', 'permission', 'scopeType', 'targetId', 'targetName', 'sortOrder', 'createdBy', 'createdAt', 'updatedAt', 'version')

class AppConfigurationRevisionSerializer(RecordSerializer):
    id = StringIdField(read_only=True)
    key = serializers.CharField(read_only=True)
    revision = StringIdField(read_only=True)
    updatedAt = IsoDateTimeField(read_only=True, source='updated_at')
    version = IsoDateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = AppConfigurationRevision
        fields = ('id', 'key', 'revision', 'updatedAt', 'version')


class UserPreferenceWriteSerializer(serializers.Serializer):
    preferredCompanyId = serializers.CharField(required=True, allow_blank=True, allow_null=True)

    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise serializers.ValidationError({'non_field_errors': ['请求必须是 JSON 对象']})
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({
                'non_field_errors': [f'请求包含不可写字段：{sorted(unknown)[0]}'],
            })
        return super().to_internal_value(data)


class UserPreferenceResponseSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    preferredCompanyId = StringIdField(allow_null=True)
    updatedAt = IsoDateTimeField(allow_null=True)
