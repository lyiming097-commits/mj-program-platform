from urllib.parse import quote

from django.db import transaction
from django.http import FileResponse, HttpResponse
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from .custom_product_service import CustomProductTreeService
from .models import CustomProductNode, CustomProductTree
from .permissions import CustomProductCatalogPermission
from .serializers import (
    CustomProductNodeMoveSerializer,
    CustomProductNodeReorderSerializer,
    CustomProductNodeSerializer,
    CustomProductTreeDetailSerializer,
    CustomProductTreeReorderSerializer,
    CustomProductTreeSerializer,
)
from ..shared.authentication import PlatformAuthentication
from ..shared.exceptions import DomainError


class CustomProductTreeViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    authentication_classes = [PlatformAuthentication]
    permission_classes = [CustomProductCatalogPermission]
    pagination_class = None

    def get_queryset(self):
        filters = self.request.query_params.copy()
        if self.action not in {"list"}:
            filters["includeInactive"] = "true"
        return CustomProductTreeService.tree_queryset(filters)

    def get_serializer_class(self):
        return CustomProductTreeDetailSerializer if self.action == "retrieve" else CustomProductTreeSerializer

    @transaction.atomic
    def retrieve(self, request, *args, **kwargs):
        # Catalog writers take the same tree lock. Nodes and revision describe one snapshot.
        tree = self.get_queryset().select_for_update().get(pk=self.get_object().pk)
        return Response(self.get_serializer(tree).data)

    @action(detail=True, methods=["get"], url_path="archive-requirements")
    def archive_requirements(self, request, pk=None):
        from .archive_links import linked_requirements, requirement_matches
        from ..requirements.serializers import RequirementSerializer
        from ..requirements.models import DevelopmentRequirement
        from ..software_defects.serializers import SoftwareDefectSerializer
        from ..shared.pagination import DomainPagination

        queryset, links = linked_requirements(self.get_object(), request)
        paginator = DomainPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        payload = []
        for item in page:
            hardware = isinstance(item, DevelopmentRequirement)
            data = (RequirementSerializer if hardware else SoftwareDefectSerializer)(item, context=self.get_serializer_context()).data
            data["recordKind"] = "hardware" if hardware else "software"
            data["softwareProductIds"] = sorted({link.product_id for link in links if requirement_matches(link.scope, item)})
            payload.append(data)
        return paginator.get_paginated_response(payload)

    def list(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        return Response({
            "ok": True,
            "items": CustomProductTreeSerializer(queryset, many=True, context=self.get_serializer_context()).data,
            "total": queryset.count(),
        })

    def create(self, request, *args, **kwargs):
        serializer = CustomProductTreeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tree = CustomProductTreeService.create_tree(
            data=dict(serializer.validated_data),
            request=request,
        )
        return Response(
            CustomProductTreeDetailSerializer(tree, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        tree = self.get_object()
        serializer = CustomProductTreeSerializer(
            tree,
            data=request.data,
            partial=kwargs.pop("partial", False),
        )
        serializer.is_valid(raise_exception=True)
        tree = CustomProductTreeService.update_tree(
            tree=tree,
            data=dict(serializer.validated_data),
            request=request,
        )
        return Response(CustomProductTreeDetailSerializer(tree, context=self.get_serializer_context()).data)

    def destroy(self, request, *args, **kwargs):
        CustomProductTreeService.delete_tree(tree=self.get_object(), request=request)
        return Response({"ok": True, "deleted": True})

    @action(detail=False, methods=["post"])
    def reorder(self, request):
        serializer = CustomProductTreeReorderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trees = CustomProductTreeService.reorder_trees(
            tree_ids=serializer.validated_data["treeIds"],
            expected_ids=serializer.validated_data["expectedTreeIds"],
            request=request,
        )
        return Response({
            "ok": True,
            "items": CustomProductTreeSerializer(
                trees, many=True, context=self.get_serializer_context()
            ).data,
        })

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        tree = CustomProductTreeService.set_tree_active(
            tree=self.get_object(), active=False, request=request
        )
        return Response(CustomProductTreeDetailSerializer(tree, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        tree = CustomProductTreeService.set_tree_active(
            tree=self.get_object(), active=True, request=request
        )
        return Response(CustomProductTreeDetailSerializer(tree, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["get", "post"])
    def nodes(self, request, pk=None):
        tree = self.get_object()
        if request.method == "GET":
            queryset = CustomProductTreeService.node_queryset(tree, request.query_params)
            return Response({
                "ok": True,
                "items": CustomProductNodeSerializer(
                    queryset,
                    many=True,
                    context=self.get_serializer_context(),
                ).data,
                "total": queryset.count(),
            })
        serializer = CustomProductNodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        node = CustomProductTreeService.create_node(
            tree=tree,
            data=dict(serializer.validated_data),
            request=request,
        )
        return Response(
            CustomProductNodeSerializer(node, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="nodes/reorder")
    def reorder_nodes(self, request, pk=None):
        serializer = CustomProductNodeReorderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        nodes = CustomProductTreeService.reorder_nodes(
            tree=self.get_object(),
            parent_id=serializer.validated_data["parentId"],
            moved_node_id=serializer.validated_data["movedNodeId"],
            node_ids=serializer.validated_data["nodeIds"],
            expected_ids=serializer.validated_data["expectedNodeIds"],
            request=request,
        )
        return Response({
            "ok": True,
            "items": [{"id": node.pk, "sortOrder": node.sort_order} for node in nodes],
        })


class CustomProductNodeViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]
    authentication_classes = [PlatformAuthentication]
    permission_classes = [CustomProductCatalogPermission]
    serializer_class = CustomProductNodeSerializer
    pagination_class = None
    queryset = CustomProductNode.objects.select_related("tree", "parent").all()

    def create(self, request, *args, **kwargs):
        raise DomainError("请通过产品树节点接口创建节点", code="CUSTOM_PRODUCT_TREE_REQUIRED")

    def update(self, request, *args, **kwargs):
        if not kwargs.get("partial", False):
            raise MethodNotAllowed("PUT")
        node = self.get_object()
        serializer = self.get_serializer(
            node,
            data=request.data,
            partial=kwargs.pop("partial", False),
        )
        serializer.is_valid(raise_exception=True)
        node = CustomProductTreeService.update_node(
            node=node,
            data=dict(serializer.validated_data),
            request=request,
        )
        return Response(self.get_serializer(node).data)

    def destroy(self, request, *args, **kwargs):
        CustomProductTreeService.delete_node(node=self.get_object(), request=request)
        return Response({"ok": True, "deleted": True})

    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        serializer = CustomProductNodeMoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        node = CustomProductTreeService.move_node(
            node=self.get_object(),
            parent_id=serializer.validated_data.get("parentId"),
            sort_order=serializer.validated_data.get("sortOrder"),
            placement=serializer.validated_data.get("placement"),
            expected_tree_revision=serializer.validated_data.get("expectedTreeRevision"),
            request=request,
        )
        return Response(self.get_serializer(node).data)

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        node = CustomProductTreeService.set_node_active(
            node=self.get_object(), active=False, request=request
        )
        return Response(self.get_serializer(node).data)

    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        node = CustomProductTreeService.set_node_active(
            node=self.get_object(), active=True, request=request
        )
        return Response(self.get_serializer(node).data)

    @action(
        detail=True,
        methods=["get", "put", "delete"],
        parser_classes=[MultiPartParser, FormParser],
    )
    def cover(self, request, pk=None):
        node = self.get_object()
        if node.kind != CustomProductNode.KIND_PRODUCT:
            raise DomainError("只有产品节点具有封面", code="CUSTOM_PRODUCT_COVER_PRODUCT_ONLY")
        if request.method == "PUT":
            node = CustomProductTreeService.replace_cover(
                node=node,
                uploaded_file=request.FILES.get("file"),
                request=request,
            )
            return Response(self.get_serializer(node).data)
        if request.method == "DELETE":
            node = CustomProductTreeService.delete_cover(node=node, request=request)
            return Response(self.get_serializer(node).data)
        variant = str(request.query_params.get("variant") or "preview").strip()
        content, content_type = CustomProductTreeService.render_cover(node, variant)
        if variant == "original":
            response = FileResponse(content, content_type=content_type)
        else:
            response = HttpResponse(content, content_type=content_type)
        filename = node.cover_original_name or f"custom-product-{node.pk}"
        response["Content-Disposition"] = f"inline; filename*=UTF-8''{quote(filename)}"
        response["Cache-Control"] = "private, max-age=300"
        return response
