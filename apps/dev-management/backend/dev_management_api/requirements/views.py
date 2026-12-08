from __future__ import annotations

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ..shared.authentication import PlatformAuthentication
from ..shared.authentication import raw_request
from ..access.permission_service import scope_requirement_queryset
from ..shared.pagination import DomainPagination
from .permissions import RequirementPermission
from .serializers import (
    RequirementBulkUpdateSerializer,
    RequirementConvertSerializer,
    RequirementDetailSerializer,
    RequirementDirectProcessSerializer,
    RequirementSerializer,
    RequirementReviewSerializer,
    RequirementTransitionSerializer,
)
from .services import RequirementService


class RequirementViewSet(viewsets.ModelViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [RequirementPermission]
    pagination_class = DomainPagination

    def classified_data(self, item):
        from ..software_defects.models import SoftwareDefect
        from ..software_defects.serializers import SoftwareDefectDetailSerializer
        software = isinstance(item, SoftwareDefect)
        data = (SoftwareDefectDetailSerializer if software else RequirementDetailSerializer)(item, context=self.get_serializer_context()).data
        data["recordKind"] = "software" if software else "hardware"
        if hasattr(item, "_classification_source_id"):
            data["sourceId"] = item._classification_source_id
        return data

    def get_queryset(self):
        queryset = RequirementService.queryset(
            self.request.query_params if self.action != "review" else {},
            include_rejected=self.action == "review",
            product_context={"request": self.request},
        )
        if self.action == "review":
            return queryset
        return scope_requirement_queryset(
            raw_request(self.request),
            queryset,
        )

    def get_serializer_class(self):
        return RequirementDetailSerializer if self.action == "retrieve" else RequirementSerializer

    @action(detail=True, methods=["post"], url_path="change-product")
    def change_product(self, request, pk=None):
        from .product_transfer import change_product_response
        return Response(change_product_response(request, "hardware", pk, self.get_serializer_context()))

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(page if page is not None else queryset, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response({"ok": True, "items": serializer.data, "total": queryset.count()})

    @action(detail=False, methods=["get"], url_path="mall-statistics")
    def mall_statistics(self, request):
        from .statistics import filter_statistics, statistics_filter_options, statistics_items, statistics_queryset, submitter_summary

        visible = statistics_queryset(raw_request(request))
        filtered = filter_statistics(visible, request.query_params)
        page = self.paginate_queryset(filtered)
        response = self.get_paginated_response(statistics_items(page))
        summary = submitter_summary(visible)
        response.data["summary"] = summary
        response.data["submitters"] = summary
        response.data["filterOptions"] = statistics_filter_options(visible)
        if request.query_params.get("includeFilterCounts", "").lower() == "true":
            from .statistics import statistics_facet_counts
            response.data["filterCounts"] = statistics_facet_counts(visible, request.query_params)
        return response

    @action(detail=False, methods=["get"], url_path="mall-statistics/export")
    def mall_statistics_export(self, request):
        from .statistics import filter_statistics, statistics_queryset
        from .statistics_export import statistics_export_response

        filtered = filter_statistics(statistics_queryset(raw_request(request)), request.query_params)
        return statistics_export_response(filtered)

    @action(detail=False, methods=["delete"], url_path=r"mall-statistics/(?P<statistics_id>[0-9]+)")
    def delete_mall_statistics(self, request, statistics_id=None):
        from .statistics import exclude_statistics

        return Response(exclude_statistics(requirement_id=statistics_id, request=request))

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = RequirementService.create(data=dict(serializer.validated_data), request=request)
        from ..software_defects.models import SoftwareDefect
        if isinstance(item, SoftwareDefect):
            from ..software_defects.serializers import SoftwareDefectDetailSerializer
            data = SoftwareDefectDetailSerializer(item, context=self.get_serializer_context()).data
            data["recordKind"] = "software"
            return Response(data, status=status.HTTP_201_CREATED)
        return Response(RequirementDetailSerializer(item, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        item = self.get_object()
        serializer = self.get_serializer(item, data=request.data, partial=kwargs.pop("partial", False))
        serializer.is_valid(raise_exception=True)
        item = RequirementService.update(item=item, data=dict(serializer.validated_data), request=request)
        return Response(RequirementDetailSerializer(item, context=self.get_serializer_context()).data)

    def destroy(self, request, *args, **kwargs):
        item = self.get_object()
        RequirementService.delete(item=item, request=request)
        return Response({"ok": True, "deleted": True})

    @action(detail=False, methods=["post"], url_path="bulk-update")
    def bulk_update(self, request):
        serializer = RequirementBulkUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        requirement_ids = data.pop("requirement_ids")
        stage_requirement_ids = data.pop("stage_requirement_ids", None)
        visible_items = {
            item.pk: item
            for item in self.get_queryset().filter(pk__in=requirement_ids)
        }
        if len(visible_items) != len(requirement_ids):
            from ..shared.exceptions import DomainError

            raise DomainError(
                "部分硬件需求不存在或不在当前可操作范围内",
                code="REQUIREMENT_BULK_SCOPE_CHANGED",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        for requirement_id in requirement_ids:
            self.check_object_permissions(request, visible_items[requirement_id])
        items = RequirementService.bulk_update(
            requirement_ids=requirement_ids,
            stage_requirement_ids=stage_requirement_ids,
            data=data,
            request=request,
        )
        result = [self.classified_data(item) for item in items]
        return Response({"ok": True, "items": result, "total": len(result)})

    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        serializer = RequirementTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = RequirementService.transition(
            item=self.get_object(),
            data=serializer.validated_data,
            request=request,
        )
        return Response(self.classified_data(item))

    @action(detail=True, methods=["post"], url_path="direct-process")
    def direct_process(self, request, pk=None):
        serializer = RequirementDirectProcessSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = RequirementService.direct_process(
            item=self.get_object(),
            data=serializer.validated_data,
            request=request,
        )
        return Response(self.classified_data(item))

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        item = self.get_object()
        serializer = RequirementReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = RequirementService.review(item=item, data=serializer.validated_data, request=request)
        return Response(self.classified_data(item))

    @action(detail=True, methods=["post"])
    def convert(self, request, pk=None):
        serializer = RequirementConvertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project = RequirementService.convert(item=self.get_object(), data=serializer.validated_data, request=request)
        from ..projects.serializers import ProjectDetailSerializer

        return Response(ProjectDetailSerializer(project, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)
