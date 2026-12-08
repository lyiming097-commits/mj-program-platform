from rest_framework import serializers

from .models import AuditLog
from .presentation import audit_action_label, audit_object_type_label, operation_text


class AuditLogSerializer(serializers.ModelSerializer):
    objectType = serializers.CharField(source="object_type")
    objectId = serializers.CharField(source="object_id")
    objectLabel = serializers.CharField(source="object_label_snapshot")
    objectTypeLabel = serializers.SerializerMethodField(method_name="get_object_type_label")
    actionLabel = serializers.SerializerMethodField(method_name="get_action_label")
    operationText = serializers.SerializerMethodField(method_name="get_operation_text")
    subjectUserId = serializers.CharField(source="subject_user_id")
    actorUserId = serializers.CharField(source="actor_user_id")
    actorName = serializers.CharField(source="actor_name_snapshot")
    detailVersion = serializers.IntegerField(source="detail_version")
    changedFields = serializers.SerializerMethodField()
    changeCount = serializers.SerializerMethodField()
    requestId = serializers.CharField(source="request_id")
    createdAt = serializers.DateTimeField(source="created_at")

    class Meta:
        model = AuditLog
        fields = (
            "id", "objectType", "objectId", "objectLabel", "objectTypeLabel",
            "action", "actionLabel", "operationText", "summary", "subjectUserId",
            "actorUserId", "actorName", "detailVersion", "changedFields", "changeCount",
            "requestId", "createdAt",
        )

    def get_object_type_label(self, obj):
        return audit_object_type_label(obj.object_type)

    def get_action_label(self, obj):
        return audit_action_label(obj.action)

    def get_operation_text(self, obj):
        return operation_text(obj)

    def get_changedFields(self, obj):
        return list(dict.fromkeys([*(obj.before_values or {}).keys(), *(obj.after_values or {}).keys()]))

    def get_changeCount(self, obj):
        return len(self.get_changedFields(obj))


class AuditLogDetailSerializer(AuditLogSerializer):
    beforeValues = serializers.JSONField(source="before_values")
    afterValues = serializers.JSONField(source="after_values")

    class Meta(AuditLogSerializer.Meta):
        fields = (*AuditLogSerializer.Meta.fields, "beforeValues", "afterValues")
