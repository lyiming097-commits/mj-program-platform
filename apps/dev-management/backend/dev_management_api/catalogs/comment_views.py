from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .comment_serializers import (
    ProductCommentCreateSerializer,
    ProductCommentListSerializer,
    ProductCommentSearchSerializer,
    ProductCommentSerializer,
)
from .comment_services import ProductCommentService
from ..shared.authentication import PlatformAuthentication
from ..shared.pagination import DomainPagination
from ..shared.permissions import permission_class


class ProductCommentPagination(DomainPagination):
    page_size = 50
    max_page_size = 50


class ProductCommentViewSet(viewsets.ViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [permission_class("directory.view")]
    pagination_class = ProductCommentPagination

    @staticmethod
    def serialize_comment(comment, request, target_state):
        return ProductCommentSerializer(comment, context={
            "request": request,
            "reader_user_id": target_state["readerUserId"],
        }).data

    def list(self, request):
        serializer = ProductCommentListSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        target = ProductCommentService.resolve_target(
            request,
            serializer.validated_data["productSource"],
            serializer.validated_data["productId"],
        )
        queryset = ProductCommentService.search_comments(
            ProductCommentService.comments_for_target(target),
            serializer.validated_data["search"],
        )
        target_state = ProductCommentService.target_state(request, target)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        response = paginator.get_paginated_response(
            ProductCommentSerializer(page, many=True, context={
                "request": request,
                "reader_user_id": target_state["readerUserId"],
            }).data
        )
        response.data.update({
            "revision": target_state["revision"],
            "commentCount": target_state["commentCount"],
        })
        return response

    def create(self, request):
        serializer = ProductCommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment, target_state = ProductCommentService.create(request, dict(serializer.validated_data))
        return Response({
            "ok": True,
            "created": True,
            "item": self.serialize_comment(comment, request, target_state),
            "commentCount": target_state["commentCount"],
            "revision": target_state["revision"],
        }, status=status.HTTP_201_CREATED)

    def destroy(self, request, pk=None):
        _comment, target_state = ProductCommentService.delete(request, pk)
        return Response({
            "ok": True,
            "deleted": True,
            "commentCount": target_state["commentCount"],
            "revision": target_state["revision"],
        })

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        comment, target_state, changed = ProductCommentService.accept(request, pk)
        return Response({
            "ok": True,
            "accepted": True,
            "changed": changed,
            "item": self.serialize_comment(comment, request, target_state),
            "commentCount": target_state["commentCount"],
            "revision": target_state["revision"],
        })

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        _comment, target_state = ProductCommentService.complete(request, pk)
        return Response({
            "ok": True,
            "completed": True,
            "deleted": True,
            "commentCount": target_state["commentCount"],
            "revision": target_state["revision"],
        })

    @action(detail=False, methods=["get"])
    def counts(self, request):
        serializer = ProductCommentSearchSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response({
            "ok": True,
            "items": ProductCommentService.counts(request, search=serializer.validated_data["search"]),
            "refreshedAt": timezone.now().isoformat(),
        })
