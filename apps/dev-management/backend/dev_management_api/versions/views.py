from __future__ import annotations

from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ..shared.authentication import PlatformAuthentication
from ..shared.authentication import raw_request
from ..access.permission_service import scope_version_branch_queryset, scope_version_queryset
from ..shared.pagination import DomainPagination
from .permissions import VersionManagePermission, VersionPermission
from .serializers import BranchSerializer, VersionDetailSerializer, VersionSerializer
from .services import VersionService


class PrivateVersionResponseMixin:
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


class VersionBranchViewSet(PrivateVersionResponseMixin, viewsets.ModelViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [VersionPermission]
    serializer_class = BranchSerializer
    pagination_class = DomainPagination

    def get_permissions(self):
        self.permission_classes = [VersionPermission if self.action in {"list", "retrieve"} else VersionManagePermission]
        return super().get_permissions()

    def get_queryset(self):
        filters = self.request.query_params.copy()
        if self.request.method != "GET" and "materialArea" in self.request.data:
            filters["materialArea"] = self.request.data["materialArea"]
        if self.action in {"update", "partial_update", "destroy", "reactivate", "delete_main"}:
            filters["includeInactive"] = "true"
        return scope_version_branch_queryset(
            raw_request(self.request),
            VersionService.branch_queryset(filters),
        )

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = VersionService.create_branch(data=dict(serializer.validated_data), request=request)
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        item = self.get_object()
        serializer = self.get_serializer(item, data=request.data, partial=kwargs.pop("partial", False))
        serializer.is_valid(raise_exception=True)
        item = VersionService.update_branch(branch=item, data=dict(serializer.validated_data), request=request)
        return Response(self.get_serializer(item).data)

    def destroy(self, request, *args, **kwargs):
        VersionService.deactivate_branch(branch=self.get_object(), request=request)
        return Response({"ok": True, "inactive": True})

    @action(detail=True, methods=["post"])
    def reactivate(self, request, *args, **kwargs):
        item = VersionService.reactivate_branch(branch=self.get_object(), request=request)
        return Response(self.get_serializer(item).data)

    @action(detail=True, methods=["post"], url_path="delete")
    def delete_main(self, request, *args, **kwargs):
        return Response(VersionService.delete_branch(branch=self.get_object(), request=request))


class VersionViewSet(PrivateVersionResponseMixin, viewsets.ModelViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [VersionPermission]
    pagination_class = DomainPagination

    def get_permissions(self):
        self.permission_classes = [VersionPermission if self.action in {"list", "retrieve", "product_summaries"} else VersionManagePermission]
        return super().get_permissions()

    @action(detail=False, methods=["get"], url_path="product-summaries")
    def product_summaries(self, request):
        from .product_summaries import product_summaries, summary_filters

        queryset = scope_version_branch_queryset(
            raw_request(request), VersionService.branch_queryset(summary_filters(request.query_params)),
        )
        return Response({"ok": True, "items": product_summaries(queryset, self.get_serializer_context())})

    def get_queryset(self):
        filters = self.request.query_params.copy()
        if self.request.method != "GET" and "materialArea" in self.request.data:
            filters["materialArea"] = self.request.data["materialArea"]
        if self.action in {"retrieve", "update", "partial_update", "destroy", "verification"}:
            filters["includeInactive"] = "true"
        return scope_version_queryset(
            raw_request(self.request),
            VersionService.queryset(filters),
        )

    def get_serializer_class(self):
        return VersionDetailSerializer if self.action == "retrieve" else VersionSerializer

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
        item = VersionService.create(data=dict(serializer.validated_data), request=request)
        return Response(VersionDetailSerializer(item, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        item = self.get_object()
        serializer = self.get_serializer(item, data=request.data, partial=kwargs.pop("partial", False))
        serializer.is_valid(raise_exception=True)
        item = VersionService.update(version=item, data=dict(serializer.validated_data), request=request)
        return Response(VersionDetailSerializer(item, context=self.get_serializer_context()).data)

    def destroy(self, request, *args, **kwargs):
        VersionService.delete(version=self.get_object(), request=request)
        return Response({"ok": True, "deleted": True})

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def verification(self, request, *args, **kwargs):
        from .verification import VersionVerificationService

        item = VersionVerificationService.set(version_id=self.get_object().pk, data=request.data, request=request)
        return Response(VersionDetailSerializer(item, context=self.get_serializer_context()).data)
