from rest_framework import serializers

from .modification import task_is_modified
from .models import ProjectTask


class TaskSerializer(serializers.ModelSerializer):
    taskNo = serializers.CharField(source="task_no", required=False)
    projectId = serializers.IntegerField(source="project_id", required=False, min_value=1)
    stageId = serializers.IntegerField(source="project_stage_id", required=False, min_value=1)
    templateKey = serializers.CharField(source="template_key", required=False, allow_blank=True)
    detail = serializers.CharField(source="detail_content", required=False, allow_blank=True)
    isFixed = serializers.BooleanField(source="is_fixed", required=False)
    sortOrder = serializers.IntegerField(source="sort_order", required=False, min_value=0)
    taskGroupId = serializers.IntegerField(source="task_group_id", read_only=True, allow_null=True)
    completedSortOrder = serializers.SerializerMethodField()
    assigneeUserId = serializers.CharField(source="assignee_user_id", required=False, allow_blank=True)
    assigneeDepartmentId = serializers.CharField(source="assignee_department_id", required=False, allow_blank=True)
    assignee = serializers.CharField(source="assignee_name_snapshot", required=False, allow_blank=True)
    risk = serializers.CharField(source="risk_level", required=False)
    progress = serializers.CharField(source="progress_text", required=False, allow_blank=True)
    due = serializers.DateField(source="due_date", required=False, allow_null=True)
    completedAt = serializers.DateTimeField(source="completed_at", read_only=True, allow_null=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)
    isModified = serializers.SerializerMethodField()
    requirementIds = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, write_only=True)
    attachmentIds = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, write_only=True)
    access = serializers.SerializerMethodField()

    class Meta:
        model = ProjectTask
        fields = (
            "id", "taskNo", "projectId", "stageId", "templateKey", "name", "description", "detail",
            "isFixed", "sortOrder", "taskGroupId", "completedSortOrder", "assigneeUserId", "assigneeDepartmentId", "assignee", "status", "risk",
            "progress", "due", "completedAt", "createdAt", "updatedAt", "isModified", "requirementIds", "attachmentIds", "access",
        )
        read_only_fields = ("id", "completedAt", "createdAt", "updatedAt", "isModified", "access")

    def get_isModified(self, obj):
        return task_is_modified(obj)

    def get_completedSortOrder(self, obj):
        from .completion import completed_sort_order

        return completed_sort_order(obj)

    def get_access(self, obj):
        request = self.context.get("request")
        if request is None:
            return {"level": "read", "canManage": False, "canExecute": False}
        from ..access.permission_service import request_task_access
        from ..shared.authentication import raw_request

        level = request_task_access(raw_request(request), obj)
        return {
            "level": level,
            "canManage": level == "manage",
            "canExecute": level in {"manage", "execute"},
        }

    def validate(self, attrs):
        if self.instance is None and not attrs.get("project_id"):
            raise serializers.ValidationError({"projectId": "项目不能为空"})
        return attrs


class TaskDetailSerializer(TaskSerializer):
    taskLayoutVersion = serializers.SerializerMethodField()
    requirements = serializers.SerializerMethodField()
    attachments = serializers.SerializerMethodField()

    class Meta(TaskSerializer.Meta):
        fields = TaskSerializer.Meta.fields + ("requirements", "attachments", "taskLayoutVersion")
        read_only_fields = TaskSerializer.Meta.read_only_fields + ("requirements", "attachments")

    def get_taskLayoutVersion(self, obj):
        from ..projects.task_groups import stage_task_layout
        return stage_task_layout(obj.project_stage)["taskLayoutVersion"]

    def get_requirements(self, obj):
        return [
            {"id": (link.requirement or link.software_defect).pk,
             "kind": "hardware" if link.requirement_id else "software",
             "requirementNo": link.requirement.requirement_no if link.requirement_id else link.software_defect.defect_no,
             "title": (link.requirement or link.software_defect).title, "relationType": link.relation_type}
            for link in obj.requirement_links.select_related("requirement", "software_defect").all()
        ]

    def get_attachments(self, obj):
        from ..versions.main_access import attachment_content_url, protected_attachment_allowed
        request = self.context.get("request")
        return [
            {"id": link.attachment_id, "name": link.attachment.original_name, "url": attachment_content_url(request, link.attachment), "downloadUrl": f"/api/dev-management/attachments/{link.attachment_id}/download", "previewUrl": f"/api/dev-management/attachments/{link.attachment_id}/preview", "contentType": link.attachment.content_type, "size": link.attachment.size_bytes}
            for link in obj.attachment_links.all()
            if link.attachment.deleted_at is None and protected_attachment_allowed(request, link.attachment)
        ]
