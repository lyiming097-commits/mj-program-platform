from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ..access.permission_service import scope_software_defect_queryset
from ..shared.authentication import PlatformAuthentication, raw_request
from ..shared.pagination import DomainPagination
from .permissions import SoftwareDefectPermission
from .serializers import (
    SoftwareDefectBulkUpdateSerializer,
    SoftwareDefectConvertSerializer,
    SoftwareDefectDetailSerializer,
    SoftwareDefectDirectProcessSerializer,
    SoftwareDefectSerializer,
    SoftwareDefectTransitionSerializer,
)
from .services import SoftwareDefectService


class SoftwareDefectViewSet(viewsets.ModelViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [SoftwareDefectPermission]
    pagination_class = DomainPagination

    def get_queryset(self):
        return scope_software_defect_queryset(
            raw_request(self.request),
            SoftwareDefectService.queryset(self.request.query_params, product_context={"request": self.request}),
        )

    def get_serializer_class(self):
        return SoftwareDefectDetailSerializer if self.action == "retrieve" else SoftwareDefectSerializer

    @action(detail=True, methods=["post"], url_path="change-product")
    def change_product(self, request, pk=None):
        from ..requirements.product_transfer import change_product_response
        return Response(change_product_response(request, "software", pk, self.get_serializer_context()))

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(page if page is not None else queryset, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response({"ok": True, "items": serializer.data, "total": queryset.count()})

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = SoftwareDefectService.create(data=dict(serializer.validated_data), request=request)
        return Response(
            SoftwareDefectDetailSerializer(item, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        item = self.get_object()
        serializer = self.get_serializer(item, data=request.data, partial=kwargs.pop("partial", False))
        serializer.is_valid(raise_exception=True)
        item = SoftwareDefectService.update(item=item, data=dict(serializer.validated_data), request=request)
        return Response(SoftwareDefectDetailSerializer(item, context=self.get_serializer_context()).data)

    def destroy(self, request, *args, **kwargs):
        SoftwareDefectService.delete(item=self.get_object(), request=request)
        return Response({"ok": True, "deleted": True})

    @action(detail=False, methods=["post"], url_path="bulk-update")
    def bulk_update(self, request):
        serializer = SoftwareDefectBulkUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        software_defect_ids = data.pop("software_defect_ids")
        stage_software_defect_ids = data.pop("stage_software_defect_ids", None)
        visible_items = {
            item.pk: item
            for item in self.get_queryset().filter(pk__in=software_defect_ids)
        }
        if len(visible_items) != len(software_defect_ids):
            from ..shared.exceptions import DomainError

            raise DomainError(
                "部分软件需求不存在或不在当前可操作范围内",
                code="SOFTWARE_DEFECT_BULK_SCOPE_CHANGED",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        for software_defect_id in software_defect_ids:
            self.check_object_permissions(request, visible_items[software_defect_id])
        items = SoftwareDefectService.bulk_update(
            software_defect_ids=software_defect_ids,
            stage_software_defect_ids=stage_software_defect_ids,
            data=data,
            request=request,
        )
        result = SoftwareDefectDetailSerializer(
            items,
            many=True,
            context=self.get_serializer_context(),
        ).data
        return Response({"ok": True, "items": result, "total": len(result)})

    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        serializer = SoftwareDefectTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = SoftwareDefectService.transition(
            item=self.get_object(), data=serializer.validated_data, request=request,
        )
        return Response(SoftwareDefectDetailSerializer(item, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"], url_path="direct-process")
    def direct_process(self, request, pk=None):
        serializer = SoftwareDefectDirectProcessSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = SoftwareDefectService.direct_process(
            item=self.get_object(), data=serializer.validated_data, request=request,
        )
        return Response(SoftwareDefectDetailSerializer(item, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"])
    def convert(self, request, pk=None):
        serializer = SoftwareDefectConvertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project = SoftwareDefectService.convert(
            item=self.get_object(), data=serializer.validated_data, request=request,
        )
        from ..projects.serializers import ProjectDetailSerializer
        return Response(
            ProjectDetailSerializer(project, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )
