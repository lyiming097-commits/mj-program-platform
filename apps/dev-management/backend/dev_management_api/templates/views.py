from __future__ import annotations

from rest_framework import status, viewsets
from rest_framework.response import Response

from ..shared.authentication import PlatformAuthentication
from ..shared.pagination import DomainPagination
from .permissions import TemplatePermission
from .serializers import TemplateSerializer, TemplateSummarySerializer
from .services import TemplateService


class TemplateViewSet(viewsets.ModelViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [TemplatePermission]
    pagination_class = DomainPagination
    serializer_class = TemplateSerializer

    def get_queryset(self):
        filters = self.request.query_params
        if self.action != "list" and filters.get("include") == "summary":
            filters = filters.copy()
            filters.pop("include")
        queryset = TemplateService.queryset(filters)
        project = getattr(self, "assignment_project", None)
        if project is not None:
            queryset = queryset.filter(is_active=True, project_type=project.project_type)
        return queryset

    def get_serializer_class(self):
        if self.action == "list" and self.request.query_params.get("include") == "summary":
            return TemplateSummarySerializer
        return TemplateSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = TemplateService.create(data=dict(serializer.validated_data), request=request)
        return Response(TemplateSerializer(item).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        item = self.get_object()
        serializer = self.get_serializer(item, data=request.data, partial=kwargs.pop("partial", False))
        serializer.is_valid(raise_exception=True)
        item = TemplateService.update(template=item, data=dict(serializer.validated_data), request=request)
        return Response(TemplateSerializer(item).data)

    def destroy(self, request, *args, **kwargs):
        item = self.get_object()
        TemplateService.delete(template=item, request=request)
        return Response({"ok": True, "deleted": True})
