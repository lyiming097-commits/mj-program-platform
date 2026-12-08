from rest_framework import serializers

from ..catalogs.product_reads import ProductReadMixin
from ..requirements.serializers import requirement_product_is_active
from .models import VersionBranch, VersionLog
from .product_payloads import archive_path, archive_payload, prepare_product_nodes, product_active, product_path, product_summary


class ProductReadListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        items = list(data.all() if hasattr(data, "all") else data)
        nodes = []
        for item in items:
            branch = item if isinstance(item, VersionBranch) else item.branch
            if branch.custom_product_id:
                nodes.append(branch.custom_product)
            if isinstance(item, VersionLog):
                nodes.extend(link.requirement.custom_scope_node for link in item.requirement_links.all()
                             if link.requirement_id and link.requirement.custom_scope_node_id)
        prepare_product_nodes(nodes, self.context)
        return super().to_representation(items)


class BranchSerializer(ProductReadMixin, serializers.ModelSerializer):
    resolve_archive_ownership = True
    prepare_business_product_nodes = False
    access = serializers.SerializerMethodField()
    materialArea = serializers.ChoiceField(source="material_area", choices=(("production", "生产资料"), ("development", "开发资料")), required=False)
    branchNo = serializers.CharField(source="branch_no", read_only=True)
    branchType = serializers.CharField(source="branch_type", required=False)
    isDefaultMain = serializers.SerializerMethodField()
    parentBranchId = serializers.IntegerField(source="parent_branch_id", read_only=True)
    baseVersionId = serializers.IntegerField(source="base_version_id", required=False, allow_null=True)
    baseVersion = serializers.SerializerMethodField()
    sourceResolved = serializers.SerializerMethodField()
    versionCount = serializers.SerializerMethodField()
    productSource = serializers.ChoiceField(
        source="product_source",
        choices=VersionBranch.PRODUCT_SOURCE_CHOICES,
        required=False,
    )
    productArchiveId = serializers.IntegerField(source="product_archive_id", required=False, allow_null=True, min_value=1)
    customProductId = serializers.IntegerField(source="custom_product_id", required=False, allow_null=True, min_value=1)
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
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)

    class Meta:
        model = VersionBranch
        list_serializer_class = ProductReadListSerializer
        fields = (
            "id", "materialArea", "branchNo", "name", "branchType", "isDefaultMain", "access", "parentBranchId", "baseVersionId",
            "baseVersion", "sourceResolved", "versionCount", "productSource", "productArchiveId",
            "customTreeId", "customProductId", "customProduct", "productPath", "productIsActive", "productIsDeleted",
            "productDomain", "productCategoryA", "productCategoryB", "product",
            "productKingdeeCode", "status", "createdAt", "updatedAt",
        )
        read_only_fields = ("id", "status", "createdAt", "updatedAt")
        validators = []

    def get_isDefaultMain(self, obj):
        return bool(obj.default_main_kind)

    def get_access(self, obj):
        from .main_access import branch_access
        return branch_access(self.context.get("request"), obj) if self.context.get("request") else {"read": False, "write": False}

    def get_baseVersion(self, obj):
        version = obj.base_version
        if version is None:
            return None
        return {
            "id": version.pk,
            "version": version.version_label,
            "title": version.initial_requirement,
            "releaseDate": version.release_date,
            "branchId": version.branch_id,
        }

    def get_sourceResolved(self, obj):
        return obj.branch_type == VersionBranch.TYPE_MAIN or (
            obj.parent_branch_id is not None and obj.base_version_id is not None
        )

    def get_versionCount(self, obj):
        value = getattr(obj, "version_count", None)
        if value is not None:
            return value
        return obj.logs.filter(deleted_at__isnull=True).count()

    def get_customTreeId(self, obj):
        node = getattr(obj, "custom_product", None)
        return node.tree_id if node is not None else None

    def get_customProduct(self, obj):
        if obj.product_source != VersionBranch.PRODUCT_SOURCE_CUSTOM:
            return None
        return product_summary(obj.custom_product, self.context)

    def get_productPath(self, obj):
        if obj.product_source == VersionBranch.PRODUCT_SOURCE_CUSTOM:
            node = getattr(obj, "custom_product", None)
            if node is None:
                return []
            return product_path(node, self.context)
        return archive_path(obj, self.context)

    def get_productIsActive(self, obj):
        if obj.product_source != VersionBranch.PRODUCT_SOURCE_CUSTOM:
            return None
        node = getattr(obj, "custom_product", None)
        return product_active(node, self.context)

    def get_productIsDeleted(self, obj):
        if obj.product_source == VersionBranch.PRODUCT_SOURCE_CUSTOM:
            node = getattr(obj, "custom_product", None)
            return bool(node.deleted_at or node.tree.deleted_at) if node is not None else None
        return super().get_productIsDeleted(obj)


class VersionSerializer(serializers.ModelSerializer):
    materialArea = serializers.CharField(source="branch.material_area", read_only=True)
    access = serializers.SerializerMethodField()

    def to_internal_value(self, data):
        if hasattr(data, "keys") and "status" in data:
            raise serializers.ValidationError({"status": "版本记录不再支持状态字段"})
        return super().to_internal_value(data)

    def get_access(self, obj):
        from .main_access import branch_access
        return branch_access(self.context.get("request"), obj.branch) if self.context.get("request") else {"read": False, "write": False}
    def to_representation(self, instance):
        nodes = [instance.branch.custom_product] if instance.branch.custom_product_id else []
        nodes.extend(link.requirement.custom_scope_node for link in instance.requirement_links.all()
                     if link.requirement_id and link.requirement.custom_scope_node_id)
        prepare_product_nodes(nodes, self.context)
        return super().to_representation(instance)

    logNo = serializers.CharField(source="log_no", required=False)
    branchId = serializers.IntegerField(source="branch_id", required=False, allow_null=True)
    versionType = serializers.CharField(source="version_type", read_only=True)
    version = serializers.CharField(source="version_label", required=False)
    author = serializers.CharField(source="author_name_snapshot", required=False, allow_blank=True)
    releaseDate = serializers.DateField(source="release_date", required=False, allow_null=True)
    customerExternalId = serializers.CharField(source="customer_external_id", required=False, allow_blank=True)
    customer = serializers.CharField(source="customer_name_snapshot", required=False, allow_blank=True)
    initialRequirement = serializers.CharField(source="initial_requirement", required=False, allow_blank=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)
    productArchiveId = serializers.SerializerMethodField()
    productSource = serializers.SerializerMethodField()
    customTreeId = serializers.SerializerMethodField()
    customProductId = serializers.SerializerMethodField()
    customProduct = serializers.SerializerMethodField()
    productPath = serializers.SerializerMethodField()
    productIsActive = serializers.SerializerMethodField()
    productIsDeleted = serializers.SerializerMethodField()
    productDomain = serializers.SerializerMethodField()
    productCategoryA = serializers.SerializerMethodField()
    productCategoryB = serializers.SerializerMethodField()
    product = serializers.SerializerMethodField()
    productKingdeeCode = serializers.SerializerMethodField()
    requirementIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        write_only=True,
    )
    requirements = serializers.SerializerMethodField()
    softwareDefectIds = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, write_only=True)
    attachments = serializers.SerializerMethodField()
    expiredAttachments = serializers.SerializerMethodField()
    verifications = serializers.SerializerMethodField()
    verificationRevision = serializers.IntegerField(source="verification_revision", read_only=True)

    class Meta:
        model = VersionLog
        list_serializer_class = ProductReadListSerializer
        fields = (
            "id", "materialArea", "logNo", "branchId", "access", "productSource", "productArchiveId", "customTreeId",
            "customProductId", "customProduct", "productPath", "productIsActive", "productIsDeleted", "productDomain",
            "productCategoryA", "productCategoryB", "product", "productKingdeeCode",
            "versionType", "version", "author", "releaseDate",
            "customerExternalId", "customer", "initialRequirement", "updates",
            "createdAt", "updatedAt", "requirementIds", "softwareDefectIds", "requirements", "attachments",
            "expiredAttachments", "verifications", "verificationRevision",
        )
        read_only_fields = ("id", "createdAt", "updatedAt")
        validators = []

    def get_verifications(self, obj):
        from .verification import verification_values

        return verification_values(obj)

    def get_requirements(self, obj):
        request = self.context.get("request")
        source_request = None
        if request is not None:
            from ..shared.authentication import raw_request

            source_request = raw_request(request)
        rows = []
        for link in obj.requirement_links.all():
            if link.software_defect_id:
                from ..software_defects.serializers import SoftwareDefectSerializer
                from ..access.permission_service import scope_software_defect_queryset
                from ..software_defects.models import SoftwareDefect
                defect = link.software_defect
                if source_request is not None and not scope_software_defect_queryset(source_request, SoftwareDefect.objects.filter(pk=defect.pk)).exists():
                    continue
                row = dict(SoftwareDefectSerializer(defect, context=self.context).data)
                row.update(kind="software", requirementNo=defect.defect_no, relationType=link.relation_type,
                           isManual=True, isInherited=False, deleted=defect.deleted_at is not None)
                rows.append(row)
                continue
            if source_request is not None:
                from ..access.permission_service import request_can_view_requirement

                if not request_can_view_requirement(source_request, link.requirement):
                    continue
            requirement = link.requirement
            product_path = []
            custom_product = None
            if requirement.product_source == "custom" and requirement.custom_scope_node_id:
                product_path = self._custom_path(requirement.custom_scope_node)
                custom_product = product_summary(requirement.custom_scope_node, self.context)
            rows.append({
                "id": link.requirement_id,
                "kind": "hardware",
                "requirementNo": requirement.requirement_no,
                "title": requirement.title,
                "relationType": link.relation_type,
                "productArchiveId": requirement.product_archive_id,
                "productSource": requirement.product_source,
                "customTreeId": (
                    requirement.custom_scope_node.tree_id
                    if requirement.custom_scope_node_id else None
                ),
                "customScopeNodeId": requirement.custom_scope_node_id,
                "customProduct": custom_product,
                "productPath": product_path,
                "productIsActive": (
                    product_active(requirement.custom_scope_node, self.context)
                    if requirement.product_source == "custom" and requirement.custom_scope_node_id
                    and requirement.custom_scope_node.kind == "product"
                    else requirement_product_is_active(requirement, self.context)
                ),
                "productIsDeleted": None,
                "productScopeLevel": requirement.product_scope_level,
                "productDomain": requirement.product_domain_name,
                "productCategoryA": requirement.product_category_a_name,
                "productCategoryB": requirement.product_category_b_name,
                "product": requirement.product_name_snapshot,
                "productKingdeeCode": requirement.product_kingdee_code_snapshot,
                "isManual": True,
                "isInherited": False,
                "deleted": requirement.deleted_at is not None,
            }
            )
            if requirement.product_source == "archive":
                from ..catalogs.archive_ownership import archive_ownership
                rows[-1].update(archive_ownership(self.context).payload(requirement))
                rows[-1]["productIsActive"] = requirement_product_is_active(requirement, self.context)
        return rows

    def get_attachments(self, obj):
        from .main_access import protected_attachment_allowed, attachment_content_url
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
                "category": link.attachment.category,
                "uploadedAt": link.attachment.uploaded_at,
                "uploadedBy": link.attachment.uploaded_by_user_id,
                "uploadedByName": link.attachment.uploaded_by_name_snapshot,
            }
            for link in self._attachment_links(obj)
            if (
                link.retention_deleted_at is None
                and link.retention_purged_at is None
                and link.attachment is not None
                and link.attachment.deleted_at is None
                and (not request or protected_attachment_allowed(request, link.attachment))
            )
        ]

    def get_expiredAttachments(self, obj):
        from .main_access import protected_attachment_allowed
        result = []
        for link in self._attachment_links(obj):
            if link.retention_deleted_at is None:
                continue
            attachment = link.attachment
            if attachment is not None and not protected_attachment_allowed(self.context.get("request"), attachment):
                continue
            result.append({
                "linkId": link.pk,
                "name": getattr(attachment, "original_name", "") or link.original_name_snapshot or "已删除附件",
                "contentType": getattr(attachment, "content_type", "") or link.content_type_snapshot or "application/octet-stream",
                "size": attachment.size_bytes if attachment is not None else link.size_bytes_snapshot,
                "category": getattr(attachment, "category", "") or link.category_snapshot or "general",
                "uploadedAt": getattr(attachment, "uploaded_at", None) or link.uploaded_at_snapshot,
                "uploadedBy": getattr(attachment, "uploaded_by_user_id", "") or link.uploaded_by_user_id_snapshot,
                "uploadedByName": getattr(attachment, "uploaded_by_name_snapshot", "") or link.uploaded_by_name_snapshot,
                "expiredAt": link.retention_deleted_at,
                "status": "expired",
            })
        return result

    @staticmethod
    def _attachment_links(obj):
        return sorted(
            obj.attachment_links.all(),
            key=lambda link: (link.sort_order, link.pk),
        )

    @staticmethod
    def _branch(obj):
        return obj.branch if obj.branch_id else None

    def get_productArchiveId(self, obj):
        branch = self._branch(obj)
        return branch.product_archive_id if branch else None

    def get_productSource(self, obj):
        branch = self._branch(obj)
        return branch.product_source if branch else None

    def get_customTreeId(self, obj):
        branch = self._branch(obj)
        return branch.custom_product.tree_id if branch and branch.custom_product_id else None

    def get_customProductId(self, obj):
        branch = self._branch(obj)
        return branch.custom_product_id if branch else None

    def get_customProduct(self, obj):
        branch = self._branch(obj)
        return product_summary(branch.custom_product, self.context) if branch and branch.custom_product_id else None

    def _custom_path(self, node):
        return product_path(node, self.context)

    def get_productPath(self, obj):
        branch = self._branch(obj)
        if not branch:
            return []
        return self._custom_path(branch.custom_product) if branch.product_source == "custom" else archive_path(branch, self.context)

    def get_productIsActive(self, obj):
        branch = self._branch(obj)
        if branch is None:
            return None
        if branch.product_source == "custom":
            return product_active(branch.custom_product, self.context) if branch.custom_product_id else None
        return archive_payload(branch, self.context)["productIsActive"]

    def get_productIsDeleted(self, obj):
        branch = self._branch(obj)
        if branch is None:
            return None
        if branch.product_source == "custom":
            node = branch.custom_product if branch.custom_product_id else None
            return bool(node.deleted_at or node.tree.deleted_at) if node is not None else None
        return archive_payload(branch, self.context)["productIsDeleted"]

    def get_productDomain(self, obj):
        branch = self._branch(obj)
        return archive_payload(branch, self.context)["productDomain"] if branch and branch.product_source == "archive" else (
            branch.product_domain_name if branch else ""
        )

    def get_productCategoryA(self, obj):
        branch = self._branch(obj)
        return archive_payload(branch, self.context)["productCategoryA"] if branch and branch.product_source == "archive" else (
            branch.product_category_a_name if branch else ""
        )

    def get_productCategoryB(self, obj):
        branch = self._branch(obj)
        return archive_payload(branch, self.context)["productCategoryB"] if branch and branch.product_source == "archive" else (
            branch.product_category_b_name if branch else ""
        )

    def get_product(self, obj):
        branch = self._branch(obj)
        return archive_payload(branch, self.context)["product"] if branch and branch.product_source == "archive" else (
            branch.product_name_snapshot if branch else ""
        )

    def get_productKingdeeCode(self, obj):
        branch = self._branch(obj)
        return archive_payload(branch, self.context)["productKingdeeCode"] if branch and branch.product_source == "archive" else (
            branch.product_kingdee_code_snapshot if branch else ""
        )


class VersionDetailSerializer(VersionSerializer):
    pass
