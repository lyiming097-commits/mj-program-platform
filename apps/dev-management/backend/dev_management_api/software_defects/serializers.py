from rest_framework import serializers
from ..catalogs.product_reads import (
    ProductReadListSerializer, ProductReadMixin, product_active, product_path, product_summary,
)

from ..requirements.development_periods import (
    validate_development_period,
)
from ..requirements.serializers import requirement_product_is_active
from .models import SoftwareDefect
from ..projects.cycles import PROJECT_CYCLES


class SoftwareDefectSerializer(ProductReadMixin, serializers.ModelSerializer):
    resolve_archive_ownership = True
    originApp = serializers.SerializerMethodField()

    def get_originApp(self, obj):
        from ..requirements.product_transfer import origin_for
        origin = origin_for(obj)
        return origin.origin_app if origin else ""

    defectNo = serializers.CharField(source="defect_no", read_only=True)
    customerExternalId = serializers.CharField(
        source="customer_external_id", required=False, allow_blank=True,
    )
    customer = serializers.CharField(
        source="customer_name_snapshot", required=False, allow_blank=True,
    )
    productSource = serializers.ChoiceField(
        source="product_source", choices=SoftwareDefect.PRODUCT_SOURCE_CHOICES,
        required=False, default=SoftwareDefect.PRODUCT_SOURCE_CUSTOM,
    )
    productScopeLevel = serializers.ChoiceField(
        source="product_scope_level",
        choices=SoftwareDefect.PRODUCT_SCOPE_CHOICES,
        required=False,
    )
    customScopeNodeId = serializers.IntegerField(
        source="custom_scope_node_id", min_value=1, required=False, allow_null=True,
    )
    productArchiveId = serializers.IntegerField(
        source="product_archive_id", min_value=1, required=False, allow_null=True,
    )
    productDomain = serializers.CharField(source="product_domain_name", required=False, allow_blank=True)
    productCategoryA = serializers.CharField(source="product_category_a_name", required=False, allow_blank=True)
    productCategoryB = serializers.CharField(source="product_category_b_name", required=False, allow_blank=True)
    product = serializers.CharField(source="product_name_snapshot", read_only=True)
    productKingdeeCode = serializers.CharField(source="product_kingdee_code_snapshot", read_only=True)
    customTreeId = serializers.SerializerMethodField()
    customProduct = serializers.SerializerMethodField()
    productPath = serializers.SerializerMethodField()
    productIsActive = serializers.SerializerMethodField()
    productIsDeleted = serializers.SerializerMethodField()
    defectType = serializers.ChoiceField(
        source="defect_type", choices=SoftwareDefect.DEFECT_TYPE_CHOICES,
    )
    ownerUserId = serializers.CharField(
        source="owner_user_id", required=False, allow_blank=True,
    )
    owner = serializers.CharField(
        source="owner_name_snapshot", required=False, allow_blank=True,
    )
    priority = serializers.ChoiceField(
        choices=SoftwareDefect.PRIORITY_CHOICES, required=False,
    )
    devYear = serializers.IntegerField(
        source="development_year", min_value=2000, max_value=9999, required=False, allow_null=True,
    )
    devMonth = serializers.ChoiceField(
        source="development_month",
        choices=SoftwareDefect.DEVELOPMENT_MONTH_CHOICES,
        required=False,
        allow_null=True,
    )
    acceptance = serializers.CharField(
        source="acceptance_criteria", required=False, allow_blank=True,
    )
    createdDate = serializers.DateField(source="created_date", required=False, allow_null=True)
    targetDate = serializers.DateField(source="target_date", required=False, allow_null=True)
    value = serializers.IntegerField(
        source="value_score", required=False, allow_null=True, min_value=0, max_value=100,
    )
    effort = serializers.IntegerField(
        source="effort_score", required=False, allow_null=True, min_value=0, max_value=100,
    )
    risk = serializers.IntegerField(
        source="risk_score", required=False, allow_null=True, min_value=0, max_value=100,
    )
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    createdByUserId = serializers.CharField(source="created_by_user_id", read_only=True)
    createdBy = serializers.SerializerMethodField()
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)
    attachmentIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, write_only=True,
    )
    access = serializers.SerializerMethodField()
    stageControlled = serializers.SerializerMethodField()

    class Meta:
        model = SoftwareDefect
        list_serializer_class = ProductReadListSerializer
        fields = (
            "id", "defectNo", "title", "customerExternalId", "customer",
            "productSource", "productScopeLevel", "productArchiveId", "customTreeId",
            "customScopeNodeId", "customProduct", "productPath", "productIsActive", "productIsDeleted",
            "productDomain", "productCategoryA", "productCategoryB", "product", "productKingdeeCode",
            "defectType", "ownerUserId", "owner",
            "priority", "stage", "score", "value", "effort", "risk", "createdDate",
            "targetDate", "devYear", "devMonth", "summary", "acceptance", "extension",
            "createdAt", "createdByUserId", "createdBy", "updatedAt", "attachmentIds",
            "access", "stageControlled", "originApp",
        )
        read_only_fields = (
            "id", "stage", "createdAt", "updatedAt", "product", "productKingdeeCode", "productIsActive", "access",
            "stageControlled", "productIsDeleted",
        )

    def to_internal_value(self, data):
        unsupported = {
            "originApp", "rejectionReason",
        } & set(data)
        if unsupported:
            raise serializers.ValidationError({
                key: "该字段为只读字段" for key in unsupported
            })
        if "productSource" not in data:
            data = data.copy()
            if self.instance is not None:
                data["productSource"] = self.instance.product_source
            else:
                data["productSource"] = "archive" if data.get("productArchiveId") or data.get("productDomain") else "custom"
        if "stage" in data:
            raise serializers.ValidationError({"stage": "请使用软件需求阶段流转接口修改阶段"})
        return super().to_internal_value(data)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        source = attrs.get("product_source", getattr(self.instance, "product_source", "custom"))
        if source == SoftwareDefect.PRODUCT_SOURCE_ARCHIVE:
            if attrs.get("custom_scope_node_id"):
                raise serializers.ValidationError({"customScopeNodeId": "产品档案归属不能同时指定自定义节点"})
            level = attrs.get("product_scope_level", getattr(self.instance, "product_scope_level", ""))
            domain = str(attrs.get("product_domain_name", getattr(self.instance, "product_domain_name", "")) or "").strip()
            category_a = str(attrs.get("product_category_a_name", getattr(self.instance, "product_category_a_name", "")) or "").strip()
            category_b = str(attrs.get("product_category_b_name", getattr(self.instance, "product_category_b_name", "")) or "").strip()
            archive_id = attrs.get("product_archive_id", getattr(self.instance, "product_archive_id", None))
            if level not in {
                SoftwareDefect.SCOPE_PRODUCT_DOMAIN,
                SoftwareDefect.SCOPE_CATEGORY_A,
                SoftwareDefect.SCOPE_CATEGORY_B,
                SoftwareDefect.SCOPE_PRODUCT,
            }:
                raise serializers.ValidationError({"productScopeLevel": "请选择已关联至软件产品的产品档案范围"})
            if level == SoftwareDefect.SCOPE_PRODUCT_DOMAIN and (category_a or category_b or archive_id):
                raise serializers.ValidationError({"productScopeLevel": "产品域归属不能同时指定下级分类或产品"})
            if level == SoftwareDefect.SCOPE_CATEGORY_A and (not category_a or category_b or archive_id):
                raise serializers.ValidationError({"productScopeLevel": "二级分类归属必须完整且不能同时指定下级产品"})
            if level == SoftwareDefect.SCOPE_CATEGORY_B and not category_a:
                raise serializers.ValidationError({"productCategoryA": "请选择二级分类"})
            if level == SoftwareDefect.SCOPE_CATEGORY_B and not str(attrs.get("product_category_b_name", getattr(self.instance, "product_category_b_name", "")) or "").strip():
                raise serializers.ValidationError({"productCategoryB": "请选择产品分类"})
            if level == SoftwareDefect.SCOPE_CATEGORY_B and archive_id:
                raise serializers.ValidationError({"productScopeLevel": "产品分类归属不能同时指定具体产品"})
            if level == SoftwareDefect.SCOPE_PRODUCT and not attrs.get("product_archive_id", getattr(self.instance, "product_archive_id", None)):
                raise serializers.ValidationError({"productArchiveId": "请选择具体产品"})
        else:
            node_id = attrs.get("custom_scope_node_id", getattr(self.instance, "custom_scope_node_id", None))
            if not node_id:
                raise serializers.ValidationError({"customScopeNodeId": "请选择有效的软件产品目录节点"})
            if attrs.get("product_archive_id"):
                raise serializers.ValidationError({"productArchiveId": "自定义产品归属不能同时指定产品档案产品"})
        try:
            validate_development_period(
                attrs,
                original_period=(self.instance.development_year, self.instance.development_month) if self.instance else None,
                creating=self.instance is None,
            )
        except ValueError as error:
            raise serializers.ValidationError({"devMonth": str(error)}) from error
        return attrs

    def get_createdBy(self, obj):
        return obj.created_by_name_snapshot or obj.created_by_user_id

    def get_productIsDeleted(self, obj):
        return ProductReadMixin.get_productIsDeleted(self, obj)

    def get_customTreeId(self, obj):
        node = getattr(obj, "custom_scope_node", None)
        return node.tree_id if node is not None else None

    def get_customProduct(self, obj):
        return product_summary(getattr(obj, "custom_scope_node", None), self.context)

    def get_productPath(self, obj):
        if obj.product_source == SoftwareDefect.PRODUCT_SOURCE_ARCHIVE:
            rows = [
                ("productDomain", obj.product_domain_name),
                ("categoryA", obj.product_category_a_name),
                ("categoryB", obj.product_category_b_name),
            ]
            if obj.product_archive_id:
                rows.append(("product", obj.product_name_snapshot))
            return [{"kind": kind, "name": name} for kind, name in rows if str(name or "").strip()]
        node = getattr(obj, "custom_scope_node", None)
        return product_path(node, self.context)

    def get_productIsActive(self, obj):
        if obj.product_source == SoftwareDefect.PRODUCT_SOURCE_ARCHIVE:
            return requirement_product_is_active(obj, self.context)
        node = getattr(obj, "custom_scope_node", None)
        return product_active(node, self.context)

    def get_stageControlled(self, obj):
        if obj.pk is None:
            return False
        return any(
            link.is_conversion and link.project.deleted_at is None
            for link in obj.project_links.all()
        )

    def get_access(self, obj):
        request = self.context.get("request")
        if request is None:
            return {"level": "read", "canEdit": False, "canManage": False}
        from ..access.permission_service import request_software_defect_access
        from ..shared.authentication import raw_request

        level = request_software_defect_access(raw_request(request), obj)
        return {
            "level": level,
            "canEdit": level in {"manage", "content"},
            "canManage": level == "manage",
            "canEditContent": level in {"manage", "content"},
            "canConvert": level == "manage",
            "canDelete": level == "manage",
        }


class SoftwareDefectDetailSerializer(SoftwareDefectSerializer):
    attachments = serializers.SerializerMethodField()
    projects = serializers.SerializerMethodField()

    class Meta(SoftwareDefectSerializer.Meta):
        fields = SoftwareDefectSerializer.Meta.fields + ("attachments", "projects")
        read_only_fields = SoftwareDefectSerializer.Meta.read_only_fields + ("attachments", "projects")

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
            })
        return rows


class SoftwareDefectTransitionSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=(
        SoftwareDefect.STAGE_UNSCHEDULED,
        SoftwareDefect.STAGE_SCHEDULED,
        SoftwareDefect.STAGE_DISCUSSION,
    ))
    score = serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=100)


class SoftwareDefectDirectProcessSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=SoftwareDefect.STAGE_CHOICES)


class SoftwareDefectBulkUpdateSerializer(serializers.Serializer):
    softwareDefectIds = serializers.ListField(
        source="software_defect_ids",
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
        max_length=200,
    )
    priority = serializers.ChoiceField(
        required=False,
        choices=SoftwareDefect.PRIORITY_CHOICES,
    )
    stage = serializers.ChoiceField(
        required=False,
        choices=(
            SoftwareDefect.STAGE_UNSCHEDULED,
            SoftwareDefect.STAGE_SCHEDULED,
            SoftwareDefect.STAGE_DISCUSSION,
        ),
    )
    stageSoftwareDefectIds = serializers.ListField(
        source="stage_software_defect_ids",
        child=serializers.IntegerField(min_value=1),
        required=False,
        max_length=200,
    )

    def validate_softwareDefectIds(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("软件需求不能重复选择")
        return value

    def validate_stageSoftwareDefectIds(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("阶段处理软件需求不能重复选择")
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        fields = {field for field in ("priority", "stage") if field in attrs}
        if not fields:
            raise serializers.ValidationError("请选择要批量设置的软件需求优先级或阶段")
        stage_software_defect_ids = attrs.get("stage_software_defect_ids")
        if stage_software_defect_ids is not None:
            if "stage" not in attrs:
                raise serializers.ValidationError({
                    "stageSoftwareDefectIds": "仅设置软件需求阶段时可以指定阶段处理范围",
                })
            software_defect_ids = set(attrs["software_defect_ids"])
            if not set(stage_software_defect_ids).issubset(software_defect_ids):
                raise serializers.ValidationError({
                    "stageSoftwareDefectIds": "阶段处理软件需求必须属于本次批量操作范围",
                })
            if not stage_software_defect_ids and "priority" not in attrs:
                raise serializers.ValidationError({
                    "stageSoftwareDefectIds": "至少需要一条可设置阶段的软件需求",
                })
        return attrs


class SoftwareDefectConvertSerializer(serializers.Serializer):
    transferMode = serializers.ChoiceField(choices=("existing", "new"), default="new")
    existingProjectId = serializers.IntegerField(required=False, allow_null=True, min_value=1)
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
