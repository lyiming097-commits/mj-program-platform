from rest_framework import serializers

from .models import Attachment


class AttachmentSerializer(serializers.ModelSerializer):
    def validate(self, attrs):
        if "operationId" in attrs and self.instance is not None:
            raise serializers.ValidationError({"operationId": "操作编号仅用于新上传"})
        return attrs

    def to_representation(self, instance):
        result = super().to_representation(instance)
        from ..versions.main_access import attachment_kinds
        request = self.context.get("request")
        material_linked = instance.development_material_links.filter(folder__deleted_at__isnull=True).exists()
        if request and (attachment_kinds(request).get(instance.pk) or material_linked or instance.weekly_report_links.exists() or hasattr(instance, "weekly_report_upload")):
            result.pop("storageKey", None)
            result["url"] = result["downloadUrl"]
        return result
    attachmentNo = serializers.CharField(source="attachment_no", required=False)
    originalName = serializers.CharField(source="original_name", required=False)
    storageKey = serializers.CharField(source="storage_key", required=False)
    contentType = serializers.CharField(source="content_type", required=False)
    size = serializers.IntegerField(source="size_bytes", required=False, min_value=0)
    category = serializers.CharField(required=False, allow_blank=True, max_length=64, default="general")
    file = serializers.FileField(write_only=True, required=False)
    uploadedBy = serializers.CharField(source="uploaded_by_user_id", read_only=True)
    uploadedByName = serializers.CharField(source="uploaded_by_name_snapshot", read_only=True)
    uploadRecordId = serializers.IntegerField(source="upload_record_id", read_only=True, default=None)
    operationId = serializers.UUIDField(write_only=True, required=False)
    uploadedAt = serializers.DateTimeField(source="uploaded_at", read_only=True)
    downloadUrl = serializers.SerializerMethodField()
    previewUrl = serializers.SerializerMethodField()
    entityType = serializers.ChoiceField(
        choices=("requirement", "softwareDefect", "task", "stageOutput", "version", "developmentMaterialFolder", "projectWeeklyReportDraft"),
        write_only=True,
        required=False,
    )
    entityId = serializers.IntegerField(write_only=True, required=False, min_value=1)

    class Meta:
        model = Attachment
        fields = ("id", "attachmentNo", "originalName", "storageKey", "url", "downloadUrl", "previewUrl", "contentType", "size", "category", "checksum", "metadata", "uploadedBy", "uploadedByName", "uploadRecordId", "uploadedAt", "entityType", "entityId", "file", "operationId")
        read_only_fields = ("id", "uploadedBy", "uploadedAt")

    def get_downloadUrl(self, obj):
        return f"/api/dev-management/attachments/{obj.pk}/download"

    def get_previewUrl(self, obj):
        return f"/api/dev-management/attachments/{obj.pk}/preview"


class AttachmentLinkSerializer(serializers.Serializer):
    entityType = serializers.ChoiceField(
        choices=("requirement", "softwareDefect", "task", "stageOutput", "version", "developmentMaterialFolder"),
    )
    entityId = serializers.IntegerField(min_value=1)
