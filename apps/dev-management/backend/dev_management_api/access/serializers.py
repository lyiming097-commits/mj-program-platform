from rest_framework import serializers


class PermissionRuleSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    permission = serializers.CharField(source="permission_code", read_only=True)
    permissionCode = serializers.CharField(source="permission_code")
    scopeType = serializers.CharField(source="scope_type")
    targetId = serializers.CharField(source="target_id")
    targetName = serializers.CharField(source="target_name_snapshot", read_only=True)
    sortOrder = serializers.IntegerField(source="sort_order", required=False)
    createdBy = serializers.CharField(source="created_by_user_id", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)


class PermissionReplaceSerializer(serializers.Serializer):
    items = serializers.ListField(child=serializers.DictField())
    revision = serializers.CharField(required=True, allow_blank=False)
    orgRevision = serializers.IntegerField(required=True, min_value=0)


class VersionAttachmentRetentionSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    retainedVersionCount = serializers.IntegerField(min_value=1, max_value=10000)


class GeneralConfigurationUpdateSerializer(serializers.Serializer):
    revision = serializers.CharField(required=True, allow_blank=False)
    versionAttachmentRetention = VersionAttachmentRetentionSerializer()


class CanvasAppearanceSerializer(serializers.Serializer):
    backgroundGray = serializers.IntegerField(min_value=0, max_value=255)
    showGrid = serializers.BooleanField()


class CanvasPreferenceUpdateSerializer(serializers.Serializer):
    revision = serializers.CharField(required=True, allow_blank=False)
    canvasAppearance = CanvasAppearanceSerializer()


class RequirementTreeSettingsSerializer(serializers.Serializer):
    pruneAfterFilter = serializers.BooleanField()
    expandAfterFilter = serializers.BooleanField()
    selectDefaultStages = serializers.BooleanField(required=False)


class RequirementTreePreferenceUpdateSerializer(serializers.Serializer):
    revision = serializers.CharField(required=True, allow_blank=False)
    kind = serializers.ChoiceField(choices=["hardware", "software"])
    settings = RequirementTreeSettingsSerializer()
