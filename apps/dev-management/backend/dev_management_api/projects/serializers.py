from django.utils import timezone
from rest_framework import serializers
from ..catalogs.product_reads import (
    ProductReadListSerializer, ProductReadMixin, product_active, product_path, product_summary,
)

from ..requirements.serializers import RequirementSerializer
from ..software_defects.serializers import SoftwareDefectSerializer
from ..templates.models import ProjectLifecyclePeriod
from .models import (
    DevelopmentProject,
    ProjectParticipant,
    ProjectStage,
    ProjectStageOutputLink,
)
from .products import project_product_records, project_products_payload
from .cycles import PROJECT_CYCLES


class ProjectProductSelectionSerializer(serializers.Serializer):
    productSource = serializers.ChoiceField(source="product_source", choices=("archive", "custom"))
    productArchiveId = serializers.IntegerField(source="product_archive_id", min_value=1, required=False, allow_null=True)
    customProductId = serializers.IntegerField(source="custom_product_id", min_value=1, required=False, allow_null=True)

    def validate(self, attrs):
        archive_id, custom_id = attrs.get("product_archive_id"), attrs.get("custom_product_id")
        if (attrs["product_source"] == "archive" and (not archive_id or custom_id)) or (
            attrs["product_source"] == "custom" and (not custom_id or archive_id)
        ):
            raise serializers.ValidationError("请选择与来源一致的具体产品")
        return attrs


def project_progress_datetime(value):
    if value is None:
        return ""
    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.get_default_timezone())
    return timezone.localtime(value, timezone.get_default_timezone()).isoformat()


def project_progress_log_payload(log):
    return {
        "id": log.pk,
        "stageId": log.project_stage_id,
        "type": log.log_type,
        "title": log.title,
        "content": log.content,
        "actorUserId": log.actor_user_id,
        "actor": log.actor_name_snapshot,
        "createdAt": project_progress_datetime(log.created_at),
    }


def project_stage_transition_payload(event):
    return {
        "id": event.pk,
        "action": event.action,
        "fromStageId": event.from_stage_id,
        "toStageId": event.to_stage_id,
        "reason": event.reason,
        "plannedDate": event.planned_date.isoformat() if event.planned_date else "",
        "actualDate": event.actual_date.isoformat() if event.actual_date else "",
        "actorUserId": event.actor_user_id,
        "actor": event.actor_name_snapshot,
        "createdAt": project_progress_datetime(event.created_at),
    }


def project_access_payload(obj, context):
    request = context.get("request")
    if request is None:
        return {"canEdit": False, "canManage": False, "canManageParticipants": False}
    from ..access.permission_service import (
        request_can_edit_project,
        request_can_manage_project,
        request_can_manage_project_participants,
    )
    from ..shared.authentication import raw_request

    source_request = raw_request(request)
    can_edit_content = request_can_edit_project(source_request, obj)
    can_manage_lifecycle = request_can_manage_project(source_request, obj)
    return {
        "canEdit": can_edit_content,
        "canManage": can_manage_lifecycle,
        "canEditContent": can_edit_content,
        "canManageLifecycle": can_manage_lifecycle,
        "canDelete": can_manage_lifecycle,
        "canManageParticipants": request_can_manage_project_participants(source_request, obj),
    }


class ProjectParticipantSerializer(serializers.ModelSerializer):
    userId = serializers.CharField(source="user_id", read_only=True)
    name = serializers.CharField(source="user_name_snapshot", read_only=True)
    isOwner = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = ProjectParticipant
        fields = ("id", "userId", "name", "isOwner", "createdAt")

    def get_isOwner(self, obj):
        return bool(obj.project.owner_user_id) and obj.user_id == obj.project.owner_user_id


class ProjectParticipantReplaceSerializer(serializers.Serializer):
    userIds = serializers.ListField(
        child=serializers.CharField(max_length=64, allow_blank=False),
        max_length=500,
    )
    orgRevision = serializers.IntegerField(min_value=0)


class TaskGroupLayoutSerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1, allow_null=True)
    taskIds = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=1000)
    completedTaskIds = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=1000)


class TaskGroupMutationSerializer(serializers.Serializer):
    layoutVersion = serializers.CharField(max_length=64)
    name = serializers.CharField(max_length=128, required=False)


class ProjectTaskReorderSerializer(serializers.Serializer):
    taskIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=True,
        max_length=1000,
        required=False,
    )
    taskGroups = TaskGroupLayoutSerializer(many=True, required=False)
    layoutVersion = serializers.CharField(max_length=64, required=False)

    def validate(self, attrs):
        if "taskGroups" in attrs:
            if not attrs.get("layoutVersion"):
                raise serializers.ValidationError({"layoutVersion": "请刷新节点后重试"})
        elif not attrs.get("taskIds"):
            raise serializers.ValidationError({"taskIds": "任务不能为空"})
        return attrs
    completedTaskIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        max_length=1000,
    )

    def validate_taskIds(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError("任务不能重复")
        return value

    def validate_completedTaskIds(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError("任务不能重复")
        return value


class AutoScheduleSerializer(serializers.Serializer):
    overwriteManual = serializers.BooleanField(default=False)


class StageSerializer(serializers.ModelSerializer):
    taskGroups = serializers.SerializerMethodField()
    taskLayoutVersion = serializers.SerializerMethodField()
    stageKey = serializers.CharField(source="stage_key", required=False)
    sequenceNo = serializers.IntegerField(source="sequence_no", required=False, min_value=1)
    lifecyclePeriod = serializers.ChoiceField(
        source="lifecycle_period",
        choices=ProjectLifecyclePeriod.choices,
        required=False,
    )
    estimatedDays = serializers.IntegerField(source="estimated_days", required=False, min_value=0)
    ownerUserId = serializers.CharField(source="owner_user_id", required=False, allow_blank=True)
    owner = serializers.CharField(source="owner_name_snapshot", required=False, allow_blank=True)
    gateStatus = serializers.CharField(source="gate_status", required=False)
    gateNote = serializers.CharField(source="gate_note", required=False, allow_blank=True)
    plannedStart = serializers.DateField(source="planned_start_date", required=False, allow_null=True)
    plannedDue = serializers.DateField(source="planned_due_date", required=False, allow_null=True)
    plannedDueManual = serializers.BooleanField(source="planned_due_manual", read_only=True)
    actualStart = serializers.DateField(source="actual_start_date", allow_null=True, read_only=True)
    actualEnd = serializers.DateField(source="actual_end_date", allow_null=True, read_only=True)
    outputs = serializers.SerializerMethodField()

    class Meta:
        model = ProjectStage
        fields = (
            "id", "stageKey", "name", "sequenceNo", "lifecyclePeriod", "estimatedDays", "ownerUserId", "owner",
            "status", "gateStatus", "gateNote", "plannedStart", "plannedDue", "plannedDueManual", "actualStart", "actualEnd",
            "outputs",
            "taskGroups", "taskLayoutVersion",
        )
        read_only_fields = ("id", "actualStart", "actualEnd", "outputs")

    def get_outputs(self, obj):
        return StageOutputSerializer(
            obj.outputs.all(),
            many=True,
            context=self.context,
        ).data

    def _task_layout(self, obj):
        from .task_groups import stage_task_layout
        cache = self.context.setdefault("task_layouts", {})
        if obj.pk not in cache:
            cache[obj.pk] = stage_task_layout(obj)
        return cache[obj.pk]

    def get_taskGroups(self, obj):
        return self._task_layout(obj)["taskGroups"]

    def get_taskLayoutVersion(self, obj):
        return self._task_layout(obj)["taskLayoutVersion"]


class ProjectSerializer(ProductReadMixin, serializers.ModelSerializer):
    resolve_archive_ownership = True
    products = ProjectProductSelectionSerializer(many=True, required=False, write_only=True)
    projectNo = serializers.CharField(source="project_no", required=False)
    projectType = serializers.CharField(source="project_type", required=False)
    templateId = serializers.IntegerField(source="template_id", required=False, allow_null=True)
    templateRevision = serializers.IntegerField(source="template_revision", read_only=True)
    customerExternalId = serializers.CharField(source="customer_external_id", required=False, allow_blank=True)
    customer = serializers.CharField(source="customer_name_snapshot", required=False, allow_blank=True)
    productSource = serializers.ChoiceField(
        source="product_source",
        choices=DevelopmentProject.PRODUCT_SOURCE_CHOICES,
        required=False,
        allow_null=True,
    )
    productArchiveId = serializers.IntegerField(
        source="product_archive_id",
        min_value=1,
        required=False,
        allow_null=True,
    )
    customProductId = serializers.IntegerField(
        source="custom_product_id",
        min_value=1,
        required=False,
        allow_null=True,
    )
    customTreeId = serializers.SerializerMethodField()
    customProduct = serializers.SerializerMethodField()
    productPath = serializers.SerializerMethodField()
    productIsActive = serializers.SerializerMethodField()
    productIsDeleted = serializers.SerializerMethodField()
    productDomain = serializers.CharField(source="product_domain_name", read_only=True)
    productCategoryA = serializers.CharField(source="product_category_a_name", read_only=True)
    productCategoryB = serializers.CharField(source="product_category_b_name", read_only=True)
    product = serializers.CharField(source="product_name_snapshot", read_only=True)
    productKingdeeCode = serializers.CharField(source="product_kingdee_code_snapshot", read_only=True)
    ownerUserId = serializers.CharField(source="owner_user_id", required=False, allow_blank=True)
    owner = serializers.CharField(source="owner_name_snapshot", required=False, allow_blank=True)
    currentStageId = serializers.IntegerField(source="current_stage_id", read_only=True, allow_null=True)
    risk = serializers.CharField(source="risk_level", required=False)
    start = serializers.DateField(source="start_date", required=False, allow_null=True)
    due = serializers.DateField(source="due_date", required=False, allow_null=True)
    cycle = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    createdByUserId = serializers.CharField(source="created_by_user_id", read_only=True)
    createdBy = serializers.SerializerMethodField()
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)
    stages = serializers.ListField(child=serializers.DictField(), required=False, write_only=True)
    requirementIds = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, write_only=True)
    softwareDefectIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, write_only=True,
    )

    class Meta:
        model = DevelopmentProject
        list_serializer_class = ProductReadListSerializer
        fields = (
            "id", "projectNo", "name", "projectType", "templateId", "templateRevision",
            "customerExternalId", "customer", "products", "productSource", "productArchiveId", "customTreeId",
            "customProductId", "customProduct", "productPath", "productIsActive", "productIsDeleted", "productDomain", "productCategoryA",
            "productCategoryB", "product", "productKingdeeCode",
            "ownerUserId", "owner", "status", "currentStageId", "progress", "risk", "start",
            "due", "cycle", "summary", "extension", "createdAt", "createdByUserId", "createdBy", "updatedAt",
            "stages", "requirementIds", "softwareDefectIds",
        )
        read_only_fields = (
            "id", "templateRevision", "currentStageId", "createdAt", "createdByUserId", "createdBy", "updatedAt",
        )

    def get_createdBy(self, obj):
        return obj.created_by_name_snapshot or obj.created_by_user_id

    def get_cycle(self, obj):
        extension = obj.extension if isinstance(obj.extension, dict) else {}
        value = extension.get("cycle", "")
        return value if value in PROJECT_CYCLES else ""

    def validate_extension(self, value):
        if isinstance(value, dict) and "cycle" in value and value["cycle"] not in ("", *PROJECT_CYCLES):
            raise serializers.ValidationError({"cycle": "项目周期只能选择长周期或短周期，或留空"})
        return value

    def validate(self, attrs):
        if "products" in attrs and {"product_source", "product_archive_id", "custom_product_id"} & attrs.keys():
            raise serializers.ValidationError({"products": "不能同时提交产品集合和旧产品字段"})
        return super().validate(attrs)

    def product_read_nodes(self, obj):
        return [row.custom_product for row in project_product_records(obj) if row.custom_product_id]

    def to_representation(self, instance):
        result = super().to_representation(instance)
        result["products"] = project_products_payload(instance, self.context)
        from .weekly_reports import summary, week_start
        rows = getattr(instance, "_current_weekly_reports", None)
        row = rows[0] if rows else None
        if rows is None:
            row = instance.weekly_reports.filter(week_start=week_start(timezone.now())).defer("content").first()
        result["weeklyReport"] = summary(instance, row, request=self.context.get("request"))
        from .comments import summary as comment_summary
        result["commentSummary"] = comment_summary(instance)
        return result

    def get_customTreeId(self, obj):
        node = getattr(obj, "custom_product", None)
        return node.tree_id if node is not None else None

    def get_customProduct(self, obj):
        if obj.product_source != DevelopmentProject.PRODUCT_SOURCE_CUSTOM:
            return None
        return product_summary(getattr(obj, "custom_product", None), self.context)

    def get_productPath(self, obj):
        if obj.product_source == DevelopmentProject.PRODUCT_SOURCE_CUSTOM:
            node = getattr(obj, "custom_product", None)
            if node is None:
                return []
            return product_path(node, self.context)
        return [
            {"kind": kind, "name": name}
            for kind, name in (
                ("productDomain", obj.product_domain_name),
                ("categoryA", obj.product_category_a_name),
                ("categoryB", obj.product_category_b_name),
                ("product", obj.product_name_snapshot),
            )
            if str(name or "").strip()
        ]

    def get_productIsActive(self, obj):
        if obj.product_source != DevelopmentProject.PRODUCT_SOURCE_CUSTOM:
            return None
        node = getattr(obj, "custom_product", None)
        return product_active(node, self.context)

    def get_productIsDeleted(self, obj):
        if obj.product_source == DevelopmentProject.PRODUCT_SOURCE_CUSTOM:
            node = getattr(obj, "custom_product", None)
            return bool(node.deleted_at or node.tree.deleted_at) if node is not None else None
        return super().get_productIsDeleted(obj)


class ProjectScheduleSerializer(ProjectSerializer):
    requirementIds = serializers.SerializerMethodField()
    softwareDefectIds = serializers.SerializerMethodField()

    class Meta(ProjectSerializer.Meta):
        fields = (
            "id", "projectNo", "name", "projectType", "status", "progress", "risk",
            "ownerUserId", "owner", "start", "due", "cycle", "currentStageId",
            "products", "productSource", "productArchiveId", "customTreeId", "customProductId",
            "customProduct", "productPath", "productIsActive", "productIsDeleted", "productDomain",
            "productCategoryA", "productCategoryB", "product", "productKingdeeCode",
            "requirementIds", "softwareDefectIds", "createdAt", "updatedAt",
        )
        read_only_fields = fields

    def get_requirementIds(self, obj):
        return [link.requirement_id for link in obj.requirement_links.all()]

    def get_softwareDefectIds(self, obj):
        return [link.software_defect_id for link in obj.software_defect_links.all()]


class ProjectCardStageSerializer(StageSerializer):
    class Meta(StageSerializer.Meta):
        fields = (
            "id", "stageKey", "name", "sequenceNo",
            "lifecyclePeriod", "estimatedDays", "status", "plannedDue", "actualEnd",
        )
        read_only_fields = fields


class ProjectCardSerializer(ProjectScheduleSerializer):
    priority = serializers.SerializerMethodField()
    projectRiskOverride = serializers.SerializerMethodField()
    stages = ProjectCardStageSerializer(many=True, read_only=True)
    access = serializers.SerializerMethodField()

    class Meta(ProjectScheduleSerializer.Meta):
        fields = ProjectScheduleSerializer.Meta.fields + (
            "customerExternalId", "customer", "priority", "projectRiskOverride", "stages", "access",
        )
        read_only_fields = fields

    def get_priority(self, obj):
        extension = obj.extension if isinstance(obj.extension, dict) else {}
        return extension.get("priority", "")

    def get_projectRiskOverride(self, obj):
        extension = obj.extension if isinstance(obj.extension, dict) else {}
        value = extension.get("projectRiskOverride")
        return value if value in {"正常", "风险"} else ""

    def get_access(self, obj):
        return project_access_payload(obj, self.context)


class ProjectDetailSerializer(ProjectSerializer):
    requirements = serializers.SerializerMethodField()
    softwareDefects = serializers.SerializerMethodField()
    stages = serializers.SerializerMethodField()
    progressLogs = serializers.SerializerMethodField()
    transitions = serializers.SerializerMethodField()
    participants = serializers.SerializerMethodField()
    access = serializers.SerializerMethodField()
    scheduleWarnings = serializers.SerializerMethodField()

    def product_read_nodes(self, obj):
        nodes = super().product_read_nodes(obj)
        nodes.extend(link.requirement.custom_scope_node for link in obj.requirement_links.all()
                     if link.requirement.custom_scope_node_id)
        nodes.extend(link.software_defect.custom_scope_node for link in obj.software_defect_links.all()
                     if link.software_defect.custom_scope_node_id)
        return nodes

    class Meta(ProjectSerializer.Meta):
        fields = tuple(field for field in ProjectSerializer.Meta.fields if field != "stages") + (
            "stages", "requirements", "softwareDefects", "progressLogs", "transitions", "participants", "access", "scheduleWarnings",
        )
        read_only_fields = ProjectSerializer.Meta.read_only_fields + (
            "requirements", "softwareDefects", "stages", "progressLogs", "transitions", "participants", "access", "scheduleWarnings",
        )

    def get_participants(self, obj):
        return ProjectParticipantSerializer(
            obj.participants.all(),
            many=True,
            context=self.context,
        ).data

    def get_access(self, obj):
        return project_access_payload(obj, self.context)

    def get_requirements(self, obj):
        return [
            {
                **RequirementSerializer(link.requirement, context=self.context).data,
                "relationType": link.relation_type,
                "isManual": True,
                "isInherited": False,
                "isConversion": link.is_conversion,
            }
            for link in obj.requirement_links.all()
        ]

    def get_softwareDefects(self, obj):
        return [
            {
                **SoftwareDefectSerializer(link.software_defect, context=self.context).data,
                "relationType": link.relation_type,
                "isManual": True,
                "isInherited": False,
                "isConversion": link.is_conversion,
            }
            for link in obj.software_defect_links.all()
        ]

    def get_stages(self, obj):
        from ..tasks.modification import attach_task_modification_flags
        from ..tasks.serializers import TaskSerializer

        stages = list(obj.stages.all())
        tasks_by_stage = {
            stage.pk: [task for task in stage.tasks.all() if task.deleted_at is None]
            for stage in stages
        }
        tasks = [task for stage_tasks in tasks_by_stage.values() for task in stage_tasks]
        if tasks and not all(hasattr(task, "_task_has_user_edit") for task in tasks):
            attach_task_modification_flags(tasks)
        return [
            {
                **StageSerializer(stage, context=self.context).data,
                "tasks": [
                    TaskSerializer(task, context=self.context).data
                    for task in tasks_by_stage[stage.pk]
                ],
            }
            for stage in stages
        ]

    def get_scheduleWarnings(self, obj):
        from .scheduling import project_stage_schedule

        stages = list(obj.stages.all())
        return project_stage_schedule(stages, obj.start_date, obj.due_date)[1]

    def get_progressLogs(self, obj):
        return [project_progress_log_payload(log) for log in obj.progress_logs.all()]

    def get_transitions(self, obj):
        return [project_stage_transition_payload(event) for event in obj.stage_transitions.all()]


class StageOutputLinkSerializer(serializers.ModelSerializer):
    sortOrder = serializers.IntegerField(source="sort_order", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    url = serializers.URLField(max_length=2048)

    class Meta:
        model = ProjectStageOutputLink
        fields = ("id", "name", "url", "sortOrder", "createdAt")
        read_only_fields = ("id", "sortOrder", "createdAt")

    def validate_name(self, value):
        return value.strip()

    def validate_url(self, value):
        value = value.strip()
        if not value.lower().startswith(("http://", "https://")):
            raise serializers.ValidationError("仅支持HTTP(S)链接")
        return value


class StageOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    sortOrder = serializers.IntegerField(source="sort_order", read_only=True)
    outputKey = serializers.CharField(source="output_key", max_length=64)
    name = serializers.CharField(max_length=255)
    isRequired = serializers.BooleanField(source="is_required", required=False, default=True)
    resultText = serializers.CharField(source="result_text", required=False, allow_blank=True)
    submitted = serializers.BooleanField(required=False, write_only=True)
    submittedByUserId = serializers.CharField(source="submitted_by_user_id", read_only=True)
    submittedAt = serializers.DateTimeField(source="submitted_at", read_only=True, allow_null=True)
    attachmentIds = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, write_only=True)
    attachments = serializers.SerializerMethodField()
    links = serializers.SerializerMethodField()

    def get_links(self, obj):
        return StageOutputLinkSerializer(obj.links.all(), many=True).data

    def get_attachments(self, obj):
        from ..versions.main_access import attachment_content_url, protected_attachment_allowed
        request = self.context.get("request")
        return [
            {
                "id": link.attachment_id,
                "name": link.attachment.original_name,
                "url": attachment_content_url(request, link.attachment),
                "downloadUrl": f"/api/dev-management/attachments/{link.attachment_id}/download",
                "previewUrl": f"/api/dev-management/attachments/{link.attachment_id}/preview",
                "contentType": link.attachment.content_type,
                "size": link.attachment.size_bytes,
            }
            for link in obj.attachment_links.all()
            if link.attachment.deleted_at is None and protected_attachment_allowed(request, link.attachment)
        ]


class StageCollectionSerializer(serializers.Serializer):
    stages = StageSerializer(many=True)


class TransitionSerializer(serializers.Serializer):
    targetStageId = serializers.IntegerField(required=False, min_value=1)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=10000)


class TemplateSyncSerializer(serializers.Serializer):
    templateId = serializers.IntegerField(min_value=1)
    previewToken = serializers.CharField(required=False, max_length=4096)
    templateVersion = serializers.CharField(required=False, max_length=64)


class ProgressLogSerializer(serializers.Serializer):
    stageId = serializers.IntegerField(required=False, min_value=1)
    type = serializers.CharField(required=False, allow_blank=True, max_length=32, default="进展")
    title = serializers.CharField(max_length=255)
    content = serializers.CharField(required=False, allow_blank=True, max_length=20000)
