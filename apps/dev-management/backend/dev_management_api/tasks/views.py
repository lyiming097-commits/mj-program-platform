from __future__ import annotations

from rest_framework import status, viewsets
from rest_framework.response import Response

from ..shared.authentication import PlatformAuthentication
from ..shared.authentication import raw_request
from ..access.permission_service import scope_task_queryset
from ..shared.pagination import DomainPagination
from .permissions import TaskPermission
from .serializers import TaskDetailSerializer, TaskSerializer
from .services import TaskService


class TaskViewSet(viewsets.ModelViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [TaskPermission]
    pagination_class = DomainPagination

    def get_queryset(self):
        queryset = TaskService.queryset(self.request.query_params)
        if self.action == "list":
            # List fields and permission checks consume FK IDs, not related
            # project/stage objects. Keep the joins needed for scope/order only.
            queryset = queryset.select_related(None)
        return scope_task_queryset(
            raw_request(self.request),
            queryset,
        )

    def get_serializer_class(self):
        return TaskDetailSerializer if self.action == "retrieve" else TaskSerializer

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
        task = TaskService.create(data=dict(serializer.validated_data), request=request)
        return Response(TaskDetailSerializer(task, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        task = self.get_object()
        serializer = self.get_serializer(task, data=request.data, partial=kwargs.pop("partial", False))
        serializer.is_valid(raise_exception=True)
        task = TaskService.update(task=task, data=dict(serializer.validated_data), request=request)
        return Response(TaskDetailSerializer(task, context=self.get_serializer_context()).data)

    def destroy(self, request, *args, **kwargs):
        task = self.get_object()
        TaskService.delete(task=task, request=request)
        from ..projects.task_groups import stage_task_layout
        return Response({"ok": True, "deleted": True, "taskLayoutVersion": stage_task_layout(task.project_stage)["taskLayoutVersion"]})
