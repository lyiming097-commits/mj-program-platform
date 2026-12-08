from rest_framework import serializers

from .custom_product_service import custom_node_path_payload, custom_tree_revision
from .models import CustomProductNode, CustomProductTree


class ArchiveLinksField(serializers.ListField):
    def __init__(self, **kwargs):
        super().__init__(child=serializers.DictField(), max_length=200, required=False, **kwargs)

    def get_attribute(self, instance):
        return instance

    def to_representation(self, value):
        from .archive_links import read_links
        return read_links(value, self.context)


class CustomProductTreeSerializer(serializers.ModelSerializer):
    treeNo = serializers.CharField(source="tree_no", read_only=True)
    description = serializers.CharField(required=False, allow_blank=True)
    productType = serializers.ChoiceField(
        source="product_type",
        choices=CustomProductTree.PRODUCT_TYPE_CHOICES,
        required=False,
    )
    sortOrder = serializers.IntegerField(source="sort_order", required=False)
    active = serializers.BooleanField(source="is_active", read_only=True)
    nodeCount = serializers.SerializerMethodField()
    productCount = serializers.SerializerMethodField()
    requirementCount = serializers.SerializerMethodField()
    softwareDefectCount = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)

    class Meta:
        model = CustomProductTree
        fields = (
            "id", "treeNo", "name", "description", "productType", "sortOrder", "active",
            "nodeCount", "productCount", "requirementCount", "softwareDefectCount",
            "createdAt", "updatedAt",
        )
        read_only_fields = ("id", "treeNo", "active", "createdAt", "updatedAt")

    def get_nodeCount(self, obj):
        return obj.nodes.count()

    def get_productCount(self, obj):
        return obj.nodes.filter(kind=CustomProductNode.KIND_PRODUCT).count()

    def get_requirementCount(self, obj):
        from ..requirements.models import DevelopmentRequirement

        return DevelopmentRequirement.objects.filter(
            custom_scope_node__tree=obj,
            deleted_at__isnull=True,
        ).count()

    def get_softwareDefectCount(self, obj):
        from ..software_defects.models import SoftwareDefect

        return SoftwareDefect.objects.filter(
            custom_scope_node__tree=obj,
            deleted_at__isnull=True,
        ).count()


class CustomProductNodeSerializer(serializers.ModelSerializer):
    archiveLinks = ArchiveLinksField()
    treeId = serializers.IntegerField(source="tree_id", read_only=True)
    treeName = serializers.CharField(source="tree.name", read_only=True)
    parentId = serializers.IntegerField(source="parent_id", required=False, allow_null=True)
    levelLabel = serializers.CharField(source="level_label", required=False, allow_blank=True)
    sortOrder = serializers.IntegerField(source="sort_order", required=False)
    active = serializers.BooleanField(source="is_active", read_only=True)
    effectiveActive = serializers.SerializerMethodField()
    path = serializers.SerializerMethodField()
    pathText = serializers.SerializerMethodField()
    directRequirementCount = serializers.SerializerMethodField()
    subtreeRequirementCount = serializers.SerializerMethodField()
    directSoftwareDefectCount = serializers.SerializerMethodField()
    subtreeSoftwareDefectCount = serializers.SerializerMethodField()
    directChildCount = serializers.SerializerMethodField()
    subtreeProductCount = serializers.SerializerMethodField()
    internalCode = serializers.CharField(source="internal_code", required=False, allow_blank=True)
    hasCover = serializers.SerializerMethodField()
    coverThumbnailUrl = serializers.SerializerMethodField()
    coverPreviewUrl = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    updatedAt = serializers.DateTimeField(source="updated_at", read_only=True)

    class Meta:
        model = CustomProductNode
        fields = (
            "id", "treeId", "treeName", "parentId", "kind", "name", "levelLabel",
            "depth", "sortOrder", "active", "effectiveActive", "path", "pathText",
            "directRequirementCount", "subtreeRequirementCount", "directSoftwareDefectCount",
            "subtreeSoftwareDefectCount", "directChildCount",
            "subtreeProductCount", "abbreviation", "model", "internalCode", "brand",
            "lifecycle", "hasCover", "coverThumbnailUrl", "coverPreviewUrl",
            "createdAt", "updatedAt", "archiveLinks",
        )
        read_only_fields = (
            "id", "treeId", "treeName", "depth", "active", "effectiveActive", "path",
            "pathText", "directRequirementCount", "subtreeRequirementCount",
            "directSoftwareDefectCount", "subtreeSoftwareDefectCount",
            "directChildCount", "subtreeProductCount", "hasCover", "coverThumbnailUrl",
            "coverPreviewUrl", "createdAt", "updatedAt",
        )

    def get_effectiveActive(self, obj):
        nodes = self.context.get("catalog_nodes_by_id")
        if nodes is not None:
            return obj.tree.is_active and all(
                node_id in nodes and nodes[node_id].is_active for node_id in obj.path_ids
            )
        return obj.is_effectively_active

    def get_path(self, obj):
        return custom_node_path_payload(obj, nodes_by_id=self.context.get("catalog_nodes_by_id"))

    def get_pathText(self, obj):
        return " / ".join(item["name"] for item in self.get_path(obj))

    def get_directRequirementCount(self, obj):
        return obj.requirements.filter(deleted_at__isnull=True).count()

    def get_subtreeRequirementCount(self, obj):
        from ..requirements.models import DevelopmentRequirement

        node_ids = CustomProductNode.objects.filter(
            tree=obj.tree,
            path_key__startswith=obj.path_key,
        ).values_list("pk", flat=True)
        return DevelopmentRequirement.objects.filter(
            custom_scope_node_id__in=node_ids,
            deleted_at__isnull=True,
        ).count()

    def get_directSoftwareDefectCount(self, obj):
        return obj.software_defects.filter(deleted_at__isnull=True).count()

    def get_subtreeSoftwareDefectCount(self, obj):
        from ..software_defects.models import SoftwareDefect

        node_ids = CustomProductNode.objects.filter(
            tree=obj.tree,
            path_key__startswith=obj.path_key,
        ).values_list("pk", flat=True)
        return SoftwareDefect.objects.filter(
            custom_scope_node_id__in=node_ids,
            deleted_at__isnull=True,
        ).count()

    def get_directChildCount(self, obj):
        return obj.children.count()

    def get_subtreeProductCount(self, obj):
        return CustomProductNode.objects.filter(
            tree=obj.tree,
            path_key__startswith=obj.path_key,
            kind=CustomProductNode.KIND_PRODUCT,
        ).count()

    def get_hasCover(self, obj):
        return bool(obj.cover_storage_key)

    def get_coverThumbnailUrl(self, obj):
        return f"/api/dev-management/custom-product-nodes/{obj.pk}/cover?variant=thumbnail" if obj.cover_storage_key else ""

    def get_coverPreviewUrl(self, obj):
        return f"/api/dev-management/custom-product-nodes/{obj.pk}/cover?variant=preview" if obj.cover_storage_key else ""


class CustomProductNodeMoveSerializer(serializers.Serializer):
    parentId = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    sortOrder = serializers.IntegerField(required=False)
    placement = serializers.ChoiceField(choices=("last",), required=False)
    expectedTreeRevision = serializers.CharField(required=False, min_length=64, max_length=64)

    def validate(self, attrs):
        if "placement" in attrs:
            if "sortOrder" in attrs or not attrs.get("parentId") or not attrs.get("expectedTreeRevision"):
                raise serializers.ValidationError("移入目录须提交 parentId、placement 和 expectedTreeRevision，不能同时指定 sortOrder")
        elif "expectedTreeRevision" in attrs:
            raise serializers.ValidationError("expectedTreeRevision 须与 placement 一起提交")
        return attrs


class CustomProductTreeReorderSerializer(serializers.Serializer):
    treeIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=5000,
    )
    expectedTreeIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=5000,
    )

    def validate(self, attrs):
        tree_ids = attrs["treeIds"]
        expected_ids = attrs["expectedTreeIds"]
        if (len(tree_ids) != len(set(tree_ids))
                or len(expected_ids) != len(set(expected_ids))
                or set(tree_ids) != set(expected_ids)):
            raise serializers.ValidationError("目录树排序必须包含相同且不重复的目录树")
        return attrs


class CustomProductNodeReorderSerializer(serializers.Serializer):
    parentId = serializers.IntegerField(allow_null=True, min_value=1)
    movedNodeId = serializers.IntegerField(min_value=1)
    nodeIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=5000,
    )
    expectedNodeIds = serializers.ListField(
        child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=5000,
    )

    def validate(self, attrs):
        node_ids = attrs["nodeIds"]
        expected_ids = attrs["expectedNodeIds"]
        if (len(node_ids) != len(set(node_ids))
                or len(expected_ids) != len(set(expected_ids))
                or set(node_ids) != set(expected_ids)
                or attrs["movedNodeId"] not in node_ids):
            raise serializers.ValidationError("同级排序必须包含相同且不重复的全部节点")
        return attrs


class CustomProductTreeDetailSerializer(CustomProductTreeSerializer):
    nodes = serializers.SerializerMethodField()
    revision = serializers.SerializerMethodField()

    class Meta(CustomProductTreeSerializer.Meta):
        fields = CustomProductTreeSerializer.Meta.fields + ("nodes", "revision")
        read_only_fields = CustomProductTreeSerializer.Meta.read_only_fields + ("nodes", "revision")

    def snapshot_nodes(self, obj):
        if not hasattr(self, "_catalog_snapshots"):
            self._catalog_snapshots = {}
        if obj.pk not in self._catalog_snapshots:
            self._catalog_snapshots[obj.pk] = list(obj.nodes.select_related("tree", "parent")
                .prefetch_related("archive_links").order_by("depth", "sort_order", "name", "id"))
        return self._catalog_snapshots[obj.pk]

    def get_revision(self, obj):
        return custom_tree_revision(obj, self.snapshot_nodes(obj))

    def get_nodes(self, obj):
        nodes = self.snapshot_nodes(obj)
        context = {**self.context, "catalog_nodes_by_id": {node.pk: node for node in nodes}}
        return CustomProductNodeSerializer(nodes, many=True, context=context).data
