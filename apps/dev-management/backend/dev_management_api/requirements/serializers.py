from rest_framework import serializers

from ..catalogs.product_archive_client import ProductCatalogError, product_catalog_activity_map
from ..catalogs.product_reads import (
    ProductReadListSerializer, ProductReadMixin, product_active, product_path, product_summary,
)
from .development_periods import (
    validate_development_period,
)
from .models import DevelopmentRequirement, RequirementOrigin
from ..projects.cycles import PROJECT_CYCLES


_PRODUCT_ACTIVITY_CONTEXT_KEY = "_dev_management_product_activity"


def requirement_product_is_active(requirement, context: dict):
    if requirement.product_source == DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM:
        node = getattr(requirement, "custom_scope_node", None)
        if node is None or node.kind != "product":
            return None
        return product_active(node, context)
    if (
        requirement.product_scope_level or DevelopmentRequirement.SCOPE_PRODUCT
    ) != DevelopmentRequirement.SCOPE_PRODUCT:
        return None
    product_id = requirement.product_archive_id
    if not product_id:
        return None
    if _PRODUCT_ACTIVITY_CONTEXT_KEY not in context:
        try:
            context[_PRODUCT_ACTIVITY_CONTEXT_KEY] = product_catalog_activity_map()
        except ProductCatalogError:
            context[_PRODUCT_ACTIVITY_CONTEXT_KEY] = {}
    return context[_PRODUCT_ACTIVITY_CONTEXT_KEY].get(int(product_id))


class RequirementSerializer(ProductReadMixin, serializers.ModelSerializer):
    resolve_archive_ownership = True
    requirementNo = serializers.CharField(source="requirement_no", required=False)
    customerExternalId = serializers.CharField(source="customer_external_id", required=False, allow_blank=True)
    customer = serializers.CharField(source="customer_name_snapshot", required=False, allow_blank=True)
    productSource = serializers.ChoiceField(
        source="product_source",
        choices=DevelopmentRequirement.PRODUCT_SOURCE_CHOICES,
        required=False,
    )
    productScopeLevel = serializers.ChoiceField(
        source="product_scope_level",
        choices=DevelopmentRequirement.PRODUCT_SCOPE_CHOICES,
        required=False,
    )
    productArchiveId = serializers.IntegerField(
        source="product_archive_id",
        min_value=1,
        required=False,
        allow_null=True,
    )
    customScopeNodeId = serializers.IntegerField(
        source="custom_scope_node_id",
        min_value=1,
        required=False,
        allow_null=True,
    )
    customTreeId = serializers.SerializerMethodField()
    customProduct = serializers.SerializerMethodField()
    productPath = serializers.SerializerMethodField()
    productIsActive = serializers.SerializerMethodField()
    productIsDeleted = serializers.SerializerMethodField()
    productDomain = serializers.CharField(source="product_domain_name", required=False, allow_blank=True)
    productCategoryA = serializers.CharField(source="product_category_a_name", required=False, allow_blank=True)
    levelFour = serializers.CharField(source="product_level_four_name", required=False, allow_blank=True, max_length=128)
    productCategoryB = serializers.CharField(source="product_category_b_name", required=False, allow_blank=True)
    product = serializers.CharField(source="product_name_snapshot", read_only=True)
    productKingdeeCode = serializers.CharField(source="product_kingdee_code_snapshot", read_only=True)
    requirementType = serializers.CharField(
        source="source",
        required=False,
        allow_blank=True,
        max_length=64,
    )
    source = serializers.SerializerMethodField()
    originApp = serializers.SerializerMethodField()
    rejectionReason = serializers.SerializerMethodField()
    ownerUserId = serializers.CharField(source="owner_user_id", required=False, allow_blank=True)
    owner = serializers.CharField(source="owner_name_snapshot", required=False, allow_blank=True)
    priority = serializers.ChoiceField(
        choices=DevelopmentRequirement.PRIORITY_CHOICES,
        required=False,
    )
    devYear = serializers.IntegerField(
        source="development_year",
        min_value=2000,
        max_value=9999,
        required=False,
        allow_null=True,
    )
    devMonth = serializers.ChoiceField(
        source="development_month",
        choices=DevelopmentRequirement.DEVELOPMENT_MONTH_CHOICES,
        required=False,
        allow_null=True,
    )
    acceptance = serializers.CharField(source="acceptance_criteria", required=False, allow_blank=True)
    createdDate = serializers.DateField(source="created_date", required=False, allow_null=True)
    targetDate = serializers.DateField(source="target_date", required=False, allow_null=True)
    value = serializers.IntegerField(source="value_score", required=False, allow_null=True, min_value=0, max_value=100)
    effort = serializers.IntegerField(source="effort_score", required=False, allow_null=True, min_value=0, max_value=100)
    risk = serializers.IntegerField(source="risk_score", required=False, allow_null=True, min_value=0, max_value=100)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    createdByUserId = serializers.CharField(source="created_by_user_id", read_only=True)
    createdBy = serializers.SerializerMethodField()
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)
    attachmentIds = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, write_only=True)
    access = serializers.SerializerMethodField()
    stageControlled = serializers.SerializerMethodField()

    class Meta:
        model = DevelopmentRequirement
        list_serializer_class = ProductReadListSerializer
        fields = (
            "id", "requirementNo", "title", "customerExternalId", "customer", "productSource",
            "productScopeLevel", "productArchiveId", "customTreeId", "customScopeNodeId", "customProduct", "productPath",
            "productIsActive", "productIsDeleted",
            "productDomain", "productCategoryA", "productCategoryB", "levelFour", "product", "productKingdeeCode",
            "requirementType", "source", "originApp", "rejectionReason", "ownerUserId", "owner",
            "priority", "stage", "score", "value", "effort", "risk", "createdDate",
            "targetDate", "devYear", "devMonth", "summary", "acceptance", "extension", "createdAt", "createdByUserId", "createdBy", "updatedAt",
            "attachmentIds", "access", "stageControlled",
        )
        read_only_fields = (
            "id", "stage", "originApp", "rejectionReason", "createdAt", "updatedAt",
            "productIsActive", "productIsDeleted", "access", "stageControlled",
        )

    def to_internal_value(self, data):
        if "status" in data:
            raise serializers.ValidationError({"status": "硬件需求已使用 stage 字段，status 不再受支持"})
        if "stage" in data:
            raise serializers.ValidationError({"stage": "请使用硬件需求阶段流转接口修改阶段"})
        canonical_present = "requirementType" in data
        legacy_present = "source" in data
        if canonical_present and legacy_present and data.get("requirementType") != data.get("source"):
            raise serializers.ValidationError({
                "requirementType": "硬件需求类型与兼容字段 source 不一致",
            })
        if legacy_present and not canonical_present:
            data = data.copy()
            data["requirementType"] = data.get("source")
        return super().to_internal_value(data)

    def validate_requirementType(self, value):
        if value in DevelopmentRequirement.REQUIREMENT_TYPE_CHOICES:
            return value
        if self.instance is not None and value == self.instance.source:
            return value
        raise serializers.ValidationError("硬件需求类型必须为产品优化、新产品开发或问题修复")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is None and "source" not in attrs:
            raise serializers.ValidationError({"requirementType": "请选择硬件需求类型"})

        try:
            validate_development_period(
                attrs,
                original_period=(self.instance.development_year, self.instance.development_month) if self.instance else None,
                creating=self.instance is None,
            )
        except ValueError as error:
            raise serializers.ValidationError({"devMonth": str(error)}) from error
        return attrs

    def get_source(self, obj):
        return obj.source

    def get_originApp(self, obj):
        origin = getattr(obj, "origin", None)
        return origin.origin_app if origin is not None else ""

    def get_rejectionReason(self, obj):
        if obj.stage != DevelopmentRequirement.STAGE_PENDING_REVIEW or not obj.rejection_reason:
            return ""
        origin = getattr(obj, "origin", None)
        return obj.rejection_reason if origin is not None and origin.origin_app == RequirementOrigin.ORIGIN_MAIJIE_MALL else ""

    def get_productIsActive(self, obj):
        return requirement_product_is_active(obj, self.context)

    def get_productIsDeleted(self, obj):
        return ProductReadMixin.get_productIsDeleted(self, obj)

    def get_createdBy(self, obj):
        return obj.created_by_name_snapshot or obj.created_by_user_id

    def get_stageControlled(self, obj):
        if obj.pk is None:
            return False
        return any(
            link.is_conversion and link.project.deleted_at is None
            for link in obj.project_links.all()
        )

    def get_customTreeId(self, obj):
        node = getattr(obj, "custom_scope_node", None)
        return node.tree_id if node is not None else None

    def get_customProduct(self, obj):
        if obj.product_source != DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM:
            return None
        return product_summary(getattr(obj, "custom_scope_node", None), self.context)

    def get_productPath(self, obj):
        if obj.product_source == DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM:
            node = getattr(obj, "custom_scope_node", None)
            if node is None:
                return []
            return product_path(node, self.context)
        rows = [
            ("productDomain", obj.product_domain_name),
            ("categoryA", obj.product_category_a_name),
            ("categoryB", obj.product_category_b_name),
            ("levelFour", obj.product_level_four_name),
        ]
        if obj.product_archive_id:
            rows.append(("product", obj.product_name_snapshot))
        return [
            {"kind": kind, "name": name}
            for kind, name in rows
            if str(name or "").strip()
        ]

    def get_access(self, obj):
        request = self.context.get("request")
        if request is None:
            return {"level": "read", "canEdit": False, "canManage": False}
        from ..access.permission_service import request_requirement_access
        from ..shared.authentication import raw_request

        level = request_requirement_access(raw_request(request), obj)
        return {
            "level": level,
            "canEdit": level in {"manage", "content"},
            "canManage": level == "manage",
            "canEditContent": level in {"manage", "content"},
            "canReview": level == "manage",
            "canConvert": level == "manage",
            "canDelete": level == "manage",
        }


class RequirementDetailSerializer(RequirementSerializer):
    attachments = serializers.SerializerMethodField()
    projects = serializers.SerializerMethodField()

    class Meta(RequirementSerializer.Meta):
        fields = RequirementSerializer.Meta.fields + ("attachments", "projects")
        read_only_fields = RequirementSerializer.Meta.read_only_fields + ("attachments", "projects")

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
            for link in obj.attachment_links.select_related("attachment").all()
            if link.attachment.deleted_at is None and protected_attachment_allowed(request, link.attachment)
        ]

    def get_projects(self, obj):
        request = self.context.get("request")
        source_request = None
        if request is not None:
            from ..shared.authentication import raw_request

            source_request = raw_request(request)
        rows = []
        for link in obj.project_links.select_related("project").filter(project__deleted_at__isnull=True):
            if source_request is not None:
                from ..access.permission_service import request_can_view_project

                if not request_can_view_project(source_request, link.project):
                    continue
            project_access = {"canEdit": False}
            if source_request is not None:
                from ..access.permission_service import request_can_edit_project

                project_access["canEdit"] = request_can_edit_project(source_request, link.project)
            rows.append({
                "id": link.project_id,
                "projectNo": link.project.project_no,
                "name": link.project.name,
                "projectType": link.project.project_type,
                "status": link.project.status,
                "owner": link.project.owner_name_snapshot,
                "relationType": link.relation_type,
                "isManual": True,
                "isInherited": False,
                "isConversion": link.is_conversion,
                "access": project_access,
            })
        return rows


class RequirementTransitionSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=(
        DevelopmentRequirement.STAGE_UNSCHEDULED,
        DevelopmentRequirement.STAGE_DISCUSSION,
        DevelopmentRequirement.STAGE_SCHEDULED,
    ))
    score = serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=100)


class RequirementDirectProcessSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=DevelopmentRequirement.STAGE_CHOICES)


class RequirementBulkUpdateSerializer(serializers.Serializer):
    requirementIds = serializers.ListField(
        source="requirement_ids",
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
        max_length=200,
    )
    priority = serializers.ChoiceField(
        required=False,
        choices=DevelopmentRequirement.PRIORITY_CHOICES,
    )
    stage = serializers.ChoiceField(
        required=False,
        choices=(
            DevelopmentRequirement.STAGE_UNSCHEDULED,
            DevelopmentRequirement.STAGE_DISCUSSION,
            DevelopmentRequirement.STAGE_SCHEDULED,
        ),
    )
    stageRequirementIds = serializers.ListField(
        source="stage_requirement_ids",
        child=serializers.IntegerField(min_value=1),
        required=False,
        max_length=200,
    )

    def validate_requirementIds(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("硬件需求不能重复选择")
        return value

    def validate_stageRequirementIds(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("阶段处理硬件需求不能重复选择")
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        fields = {field for field in ("priority", "stage") if field in attrs}
        if not fields:
            raise serializers.ValidationError("请选择要批量设置的硬件需求优先级或阶段")
        stage_requirement_ids = attrs.get("stage_requirement_ids")
        if stage_requirement_ids is not None:
            if "stage" not in attrs:
                raise serializers.ValidationError({
                    "stageRequirementIds": "仅设置硬件需求阶段时可以指定阶段处理范围",
                })
            requirement_ids = set(attrs["requirement_ids"])
            if not set(stage_requirement_ids).issubset(requirement_ids):
                raise serializers.ValidationError({
                    "stageRequirementIds": "阶段处理硬件需求必须属于本次批量操作范围",
                })
            if not stage_requirement_ids and "priority" not in attrs:
                raise serializers.ValidationError({
                    "stageRequirementIds": "至少需要一条可设置阶段的硬件需求",
                })
        return attrs


class RequirementReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("approve", "reject"))
    approvalMode = serializers.ChoiceField(
        source="approval_mode", required=False, choices=("approveOnly", "schedule"),
    )
    reason = serializers.CharField(required=False, max_length=1000, trim_whitespace=True)
    title = serializers.CharField(required=False, max_length=255, trim_whitespace=True)
    requirementType = serializers.ChoiceField(
        source="source", required=False, allow_blank=True, choices=DevelopmentRequirement.REQUIREMENT_TYPE_CHOICES,
    )
    priority = serializers.ChoiceField(required=False, allow_blank=True, choices=DevelopmentRequirement.PRIORITY_CHOICES)
    ownerUserId = serializers.CharField(source="owner_user_id", required=False, allow_blank=True, max_length=64)
    owner = serializers.CharField(source="owner_name_snapshot", required=False, allow_blank=True, max_length=128)
    devYear = serializers.IntegerField(source="development_year", required=False, allow_null=True, min_value=2000, max_value=9999)
    devMonth = serializers.ChoiceField(
        source="development_month", required=False, allow_null=True, choices=DevelopmentRequirement.DEVELOPMENT_MONTH_CHOICES,
    )
    summary = serializers.CharField(required=False, allow_blank=True)
    acceptance = serializers.CharField(source="acceptance_criteria", required=False, allow_blank=True)
    productSource = serializers.ChoiceField(
        source="product_source",
        choices=DevelopmentRequirement.PRODUCT_SOURCE_CHOICES,
        required=False,
    )
    productScopeLevel = serializers.ChoiceField(
        source="product_scope_level",
        choices=DevelopmentRequirement.PRODUCT_SCOPE_CHOICES,
        required=False,
    )
    productArchiveId = serializers.IntegerField(
        source="product_archive_id", min_value=1, required=False, allow_null=True,
    )
    customScopeNodeId = serializers.IntegerField(
        source="custom_scope_node_id", min_value=1, required=False, allow_null=True,
    )
    productDomain = serializers.CharField(
        source="product_domain_name", required=False, allow_blank=True,
    )
    productCategoryA = serializers.CharField(
        source="product_category_a_name", required=False, allow_blank=True,
    )
    levelFour = serializers.CharField(source="product_level_four_name", required=False, allow_blank=True, max_length=128)
    productCategoryB = serializers.CharField(
        source="product_category_b_name", required=False, allow_blank=True,
    )

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - set(self.fields):
            raise serializers.ValidationError({"detail": "审核请求包含不支持的字段"})
        return super().to_internal_value(data)

    def validate(self, attrs):
        if attrs["decision"] == "reject":
            if not attrs.get("reason"):
                raise serializers.ValidationError({"reason": "请填写驳回原因"})
            if set(attrs) - {"decision", "reason"}:
                raise serializers.ValidationError({"detail": "驳回时不能同时修改硬件需求字段"})
        elif "reason" in attrs:
            raise serializers.ValidationError({"reason": "通过时不应提交驳回原因"})
        return attrs


class RequirementConvertSerializer(serializers.Serializer):
    transferMode = serializers.ChoiceField(choices=("existing", "new"), default="new")
    existingProjectId = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    productArchiveId = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    productSource = serializers.ChoiceField(
        choices=DevelopmentRequirement.PRODUCT_SOURCE_CHOICES,
        required=False,
    )
    customProductId = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    name = serializers.CharField(required=False, allow_blank=False, max_length=255)
    projectNo = serializers.CharField(required=False, max_length=32)
    projectType = serializers.CharField(required=False, max_length=64)
    priority = serializers.ChoiceField(choices=("P0", "P1", "P2", "P3"), required=False)
    cycle = serializers.ChoiceField(choices=PROJECT_CYCLES, allow_blank=True, required=False)
    owner = serializers.CharField(required=False, allow_blank=True, max_length=128)
    templateId = serializers.IntegerField(required=False, min_value=1)
    start = serializers.DateField(required=False, allow_null=True)
    due = serializers.DateField(required=False, allow_null=True)
    summary = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs.get("transferMode") == "existing" and not attrs.get("existingProjectId"):
            raise serializers.ValidationError({"existingProjectId": "请选择要关联的项目"})
        return attrs
