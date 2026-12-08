from __future__ import annotations

from django.utils import timezone

from django.db import transaction
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import ProjectStageOutput, ProjectStageOutputLink
from ..shared.authentication import PlatformAuthentication
from ..shared.authentication import raw_request
from ..access.permission_service import scope_project_queryset
from ..shared.exceptions import DomainError
from ..shared.pagination import DomainPagination
from .permissions import ProjectPermission
from .serializers import (
    AutoScheduleSerializer,
    ProgressLogSerializer,
    ProjectDetailSerializer,
    ProjectCardSerializer,
    ProjectParticipantReplaceSerializer,
    ProjectTaskReorderSerializer,
    TaskGroupMutationSerializer,
    ProjectSerializer,
    ProjectScheduleSerializer,
    StageCollectionSerializer,
    StageOutputLinkSerializer,
    StageOutputSerializer,
    StageSerializer,
    TransitionSerializer,
    TemplateSyncSerializer,
    project_progress_log_payload,
)
from .services import ProjectService
from .requirement_management import (
    create_project_requirement, requirement_management, set_project_requirements,
)


class RequirementLinkModeSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=["replace", "append"], default="replace")


class ProjectViewSet(viewsets.ModelViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [ProjectPermission]
    pagination_class = DomainPagination

    def get_queryset(self):
        filters = self.request.query_params
        if self.action == "retrieve":
            filters = filters.copy()
            filters["include"] = "details"
        queryset = ProjectService.queryset(filters)
        return scope_project_queryset(raw_request(self.request), queryset)

    def get_serializer_class(self):
        if self.action == "list" and self.request.query_params.get("include") == "cards":
            return ProjectCardSerializer
        if self.action == "list" and self.request.query_params.get("include") == "schedule":
            return ProjectScheduleSerializer
        return ProjectDetailSerializer if self.action == "retrieve" or (
            self.action == "list" and self.request.query_params.get("include") == "details"
        ) else ProjectSerializer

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
        project = ProjectService.create(data=dict(serializer.validated_data), request=request)
        return Response(ProjectDetailSerializer(project, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        project = self.get_object()
        serializer = self.get_serializer(project, data=request.data, partial=kwargs.pop("partial", False))
        serializer.is_valid(raise_exception=True)
        project = ProjectService.update(project=project, data=dict(serializer.validated_data), request=request)
        return Response(ProjectDetailSerializer(project, context=self.get_serializer_context()).data)

    def destroy(self, request, *args, **kwargs):
        ProjectService.delete(project=self.get_object(), request=request)
        return Response({"ok": True, "deleted": True})

    @action(detail=True, methods=["post"], url_path="template-sync/preview")
    def template_sync_preview(self, request, pk=None):
        return self._template_sync(request, preview=True)

    @action(detail=True, methods=["post"], url_path="template-sync")
    def template_sync(self, request, pk=None):
        return self._template_sync(request, preview=False)

    def _template_sync(self, request, *, preview):
        from .template_sync import ProjectTemplateSyncService
        serializer = TemplateSyncSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not preview and not data.get("previewToken"):
            raise DomainError("请先预览同步内容", code="TEMPLATE_SYNC_PREVIEW_REQUIRED")
        project = self.get_object()
        return Response(ProjectTemplateSyncService.run(
            project_id=project.pk, template_id=data["templateId"], request=request,
            preview_token=None if preview else data["previewToken"], template_version=data.get("templateVersion"),
        ))

    @action(detail=True, methods=["post"], url_path="auto-schedule")
    def auto_schedule(self, request, pk=None):
        serializer = AutoScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project = ProjectService.auto_schedule(
            project=self.get_object(),
            overwrite_manual=serializer.validated_data["overwriteManual"],
            request=request,
        )
        return Response(ProjectDetailSerializer(project, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["get", "post"])
    def requirements(self, request, pk=None):
        project = self.get_object()
        if request.method == "GET":
            return Response({
                "ok": True,
                **({"management": requirement_management(project, request, self.get_serializer_context(), kind="hardware")}
                   if request.query_params.get("includeManagement") == "true" else {}),
                "items": [
                    {
                        "id": link.requirement_id,
                        "requirementNo": link.requirement.requirement_no,
                        "title": link.requirement.title,
                        "summary": link.requirement.summary,
                        "priority": link.requirement.priority,
                        "createdAt": (
                            link.requirement.created_at.isoformat()
                            if link.requirement.created_at else None
                        ),
                        "relationType": link.relation_type,
                        "isManual": True,
                        "isInherited": False,
                        "isConversion": link.is_conversion,
                    }
                    for link in project.requirement_links.select_related("requirement").all()
                ],
            })
        serializer = ProjectSerializer(data={"requirementIds": request.data.get("requirementIds", [])}, partial=True)
        serializer.is_valid(raise_exception=True)
        mode = RequirementLinkModeSerializer(data=request.data)
        mode.is_valid(raise_exception=True)
        project = set_project_requirements(project=project, ids=serializer.validated_data["requirementIds"],
                                           request=request, kind="hardware", mode=mode.validated_data["mode"])
        return Response(ProjectDetailSerializer(project, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["get", "post"], url_path="software-defects")
    def software_defects(self, request, pk=None):
        project = self.get_object()
        if request.method == "GET":
            return Response({
                "ok": True,
                **({"management": requirement_management(project, request, self.get_serializer_context(), kind="software")}
                   if request.query_params.get("includeManagement") == "true" else {}),
                "items": [
                    {
                        "id": link.software_defect_id,
                        "defectNo": link.software_defect.defect_no,
                        "title": link.software_defect.title,
                        "summary": link.software_defect.summary,
                        "priority": link.software_defect.priority,
                        "createdAt": (
                            link.software_defect.created_at.isoformat()
                            if link.software_defect.created_at else None
                        ),
                        "relationType": link.relation_type,
                        "isManual": True,
                        "isInherited": False,
                        "isConversion": link.is_conversion,
                    }
                    for link in project.software_defect_links.select_related("software_defect").all()
                ],
            })
        serializer = ProjectSerializer(
            data={"softwareDefectIds": request.data.get("softwareDefectIds", [])},
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        mode = RequirementLinkModeSerializer(data=request.data)
        mode.is_valid(raise_exception=True)
        project = set_project_requirements(project=project, ids=serializer.validated_data["softwareDefectIds"],
                                           request=request, kind="software", mode=mode.validated_data["mode"])
        return Response(ProjectDetailSerializer(project, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"], url_path="requirements/create")
    def create_requirement(self, request, pk=None):
        return self._create_requirement(request, kind="hardware")

    @action(detail=True, methods=["post"], url_path="software-defects/create")
    def create_software_defect(self, request, pk=None):
        return self._create_requirement(request, kind="software")

    def _create_requirement(self, request, *, kind):
        from ..requirements.serializers import RequirementDetailSerializer, RequirementSerializer
        from ..software_defects.serializers import SoftwareDefectDetailSerializer, SoftwareDefectSerializer
        project = self.get_object()
        serializer_class = SoftwareDefectSerializer if kind == "software" else RequirementSerializer
        detail_class = SoftwareDefectDetailSerializer if kind == "software" else RequirementDetailSerializer
        serializer = serializer_class(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        item, project = create_project_requirement(
            project=project, data=dict(serializer.validated_data), request=request, kind=kind,
        )
        return Response({"ok": True, "item": detail_class(item, context=self.get_serializer_context()).data,
                         "project": ProjectDetailSerializer(project, context=self.get_serializer_context()).data},
                        status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get", "post"])
    def participants(self, request, pk=None):
        project = self.get_object()
        if request.method == "GET":
            return Response({
                "ok": True,
                "items": ProjectDetailSerializer(
                    project,
                    context=self.get_serializer_context(),
                ).data["participants"],
            })
        serializer = ProjectParticipantReplaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project, org_revision = ProjectService.replace_participants(
            project=project,
            user_ids=serializer.validated_data["userIds"],
            expected_org_revision=serializer.validated_data["orgRevision"],
            request=request,
        )
        return Response({
            **ProjectDetailSerializer(project, context=self.get_serializer_context()).data,
            "orgRevision": org_revision,
        })

    @action(detail=True, methods=["delete"], url_path=r"requirements/(?P<requirement_id>[^/.]+)")
    def unlink_requirement(self, request, pk=None, requirement_id=None):
        project = self.get_object()
        project = ProjectService.unlink_requirement(
            project=project,
            requirement_id=requirement_id,
            request=request,
        )
        return Response(ProjectDetailSerializer(project, context=self.get_serializer_context()).data)

    @action(
        detail=True,
        methods=["delete"],
        url_path=r"software-defects/(?P<defect_id>[^/.]+)",
    )
    def unlink_software_defect(self, request, pk=None, defect_id=None):
        project = ProjectService.unlink_software_defect(
            project=self.get_object(), defect_id=defect_id, request=request,
        )
        return Response(ProjectDetailSerializer(project, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["get", "post"])
    def stages(self, request, pk=None):
        project = self.get_object()
        if request.method == "GET":
            return Response({"ok": True, "items": StageSerializer(project.stages.all(), many=True).data})
        serializer = StageCollectionSerializer(data=request.data if "stages" in request.data else {"stages": [request.data]})
        serializer.is_valid(raise_exception=True)
        stages = ProjectService.add_stages(project=project, stages=serializer.validated_data["stages"], request=request)
        return Response({"ok": True, "created": True, "items": StageSerializer(stages, many=True).data}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get", "patch"], url_path=r"stages/(?P<stage_id>[^/.]+)")
    def stage(self, request, pk=None, stage_id=None):
        project = self.get_object()
        stage = project.stages.filter(pk=stage_id).first()
        if stage is None:
            from ..shared.exceptions import DomainError

            raise DomainError("项目阶段不存在", code="STAGE_NOT_FOUND", status_code=404)
        if request.method == "GET":
            return Response(StageSerializer(stage).data)
        serializer = StageSerializer(stage, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        stage = ProjectService.update_stage(stage=stage, data=dict(serializer.validated_data), request=request)
        return Response(StageSerializer(stage).data)

    @action(
        detail=True,
        methods=["post"],
        url_path=r"stages/(?P<stage_id>[^/.]+)/tasks/reorder",
    )
    def reorder_stage_tasks(self, request, pk=None, stage_id=None):
        project = self.get_object()
        stage = project.stages.filter(pk=stage_id).first()
        if stage is None:
            raise DomainError("项目阶段不存在", code="STAGE_NOT_FOUND", status_code=404)
        serializer = ProjectTaskReorderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if "taskGroups" in serializer.validated_data:
            from .task_groups import TaskGroupService
            stage = TaskGroupService.reorder(project=project, stage=stage,
                task_groups=serializer.validated_data["taskGroups"],
                layout_version=serializer.validated_data["layoutVersion"], request=request)
            return self._task_layout_response(stage)
        ProjectService.reorder_stage_tasks(
            project=project,
            stage=stage,
            task_ids=serializer.validated_data["taskIds"],
            completed_task_ids=serializer.validated_data.get("completedTaskIds"),
            request=request,
        )
        return self._task_layout_response(stage)

    def _task_layout_response(self, stage):
        from .task_groups import stage_task_layout
        from .locking import lock_project
        from .models import ProjectStage
        from ..tasks.modification import attach_task_modification_flags
        from ..tasks.serializers import TaskSerializer
        with transaction.atomic():
            lock_project(stage.project_id)
            stage = ProjectStage.objects.get(pk=stage.pk)
            tasks = list(stage.tasks.filter(deleted_at__isnull=True))
            return Response({"ok": True, **stage_task_layout(stage), "items": TaskSerializer(
                attach_task_modification_flags(tasks), many=True, context=self.get_serializer_context()).data})

    @action(detail=True, methods=["get", "post"], url_path=r"stages/(?P<stage_id>[^/.]+)/task-groups")
    def task_groups(self, request, pk=None, stage_id=None):
        return self._mutate_task_group(request, stage_id)

    @action(detail=True, methods=["patch", "delete"], url_path=r"stages/(?P<stage_id>[^/.]+)/task-groups/(?P<group_id>[^/.]+)")
    def task_group(self, request, pk=None, stage_id=None, group_id=None):
        return self._mutate_task_group(request, stage_id, group_id)

    def _mutate_task_group(self, request, stage_id, group_id=None):
        from .task_groups import TaskGroupService
        project = self.get_object()
        stage = project.stages.filter(pk=stage_id).first()
        if stage is None:
            raise DomainError("项目阶段不存在", code="STAGE_NOT_FOUND", status_code=404)
        if request.method == "GET":
            return self._task_layout_response(stage)
        serializer = TaskGroupMutationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        kwargs = {"project": project, "stage": stage, "request": request,
                  "layout_version": serializer.validated_data["layoutVersion"]}
        if group_id is not None:
            try:
                kwargs["group_id"] = int(group_id)
            except ValueError:
                raise DomainError("分组不存在", code="TASK_GROUP_NOT_FOUND", status_code=404)
        if request.method == "DELETE":
            stage = TaskGroupService.delete(**kwargs)
        else:
            if not serializer.validated_data.get("name"):
                raise DomainError("分组名称不能为空", code="INVALID_TASK_GROUP_NAME")
            kwargs["name"] = serializer.validated_data["name"]
            stage = (TaskGroupService.create if group_id is None else TaskGroupService.rename)(**kwargs)
        return self._task_layout_response(stage)

    @action(detail=True, methods=["get", "post"], url_path=r"stages/(?P<stage_id>[^/.]+)/outputs")
    def outputs(self, request, pk=None, stage_id=None):
        project = self.get_object()
        stage = project.stages.filter(pk=stage_id).first()
        if stage is None:
            from ..shared.exceptions import DomainError

            raise DomainError("项目阶段不存在", code="STAGE_NOT_FOUND", status_code=404)
        if request.method == "GET":
            return Response({"ok": True, "items": StageOutputSerializer(stage.outputs.all(), many=True).data})
        serializer = StageOutputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        output = ProjectService.add_output(stage=stage, data=dict(serializer.validated_data), request=request)
        return Response({"ok": True, "created": True, "item": StageOutputSerializer(output).data}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["patch", "delete"], url_path=r"stages/(?P<stage_id>[^/.]+)/outputs/(?P<output_id>[^/.]+)")
    def output(self, request, pk=None, stage_id=None, output_id=None):
        project = self.get_object()
        output = ProjectStageOutput.objects.filter(
            pk=output_id,
            project_stage_id=stage_id,
            project_stage__project=project,
        ).first()
        if output is None:
            from ..shared.exceptions import DomainError

            raise DomainError("项目成果不存在", code="STAGE_OUTPUT_NOT_FOUND", status_code=404)
        if request.method == "DELETE":
            ProjectService.delete_output(output=output, request=request)
            return Response({"ok": True, "deleted": True})
        serializer = StageOutputSerializer(output, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        output = ProjectService.update_output(output=output, data=dict(serializer.validated_data), request=request)
        return Response({"ok": True, "changed": True, "item": StageOutputSerializer(output).data})

    def _get_output(self, project, stage_id, output_id):
        output = ProjectStageOutput.objects.select_related(
            "project_stage__project",
        ).filter(
            pk=output_id,
            project_stage_id=stage_id,
            project_stage__project=project,
        ).first()
        if output is None:
            raise DomainError("项目成果不存在", code="STAGE_OUTPUT_NOT_FOUND", status_code=404)
        return output

    @action(
        detail=True,
        methods=["get", "post"],
        url_path=r"stages/(?P<stage_id>[^/.]+)/outputs/(?P<output_id>[^/.]+)/links",
    )
    def output_links(self, request, pk=None, stage_id=None, output_id=None):
        project = self.get_object()
        output = self._get_output(project, stage_id, output_id)
        if request.method == "GET":
            return Response({
                "ok": True,
                "items": StageOutputLinkSerializer(output.links.all(), many=True).data,
            })
        serializer = StageOutputLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        link = ProjectService.add_output_link(
            output=output,
            data=dict(serializer.validated_data),
            request=request,
        )
        return Response(
            {"ok": True, "created": True, "item": StageOutputLinkSerializer(link).data},
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["patch", "delete"],
        url_path=r"stages/(?P<stage_id>[^/.]+)/outputs/(?P<output_id>[^/.]+)/links/(?P<link_id>[^/.]+)",
    )
    def output_link(self, request, pk=None, stage_id=None, output_id=None, link_id=None):
        project = self.get_object()
        output = self._get_output(project, stage_id, output_id)
        link = ProjectStageOutputLink.objects.filter(pk=link_id, stage_output=output).first()
        if link is None:
            raise DomainError("成果链接不存在", code="STAGE_OUTPUT_LINK_NOT_FOUND", status_code=404)
        if request.method == "DELETE":
            ProjectService.delete_output_link(link=link, request=request)
            return Response({"ok": True, "deleted": True})
        serializer = StageOutputLinkSerializer(link, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        link = ProjectService.update_output_link(
            link=link,
            data=dict(serializer.validated_data),
            request=request,
        )
        return Response({"ok": True, "changed": True, "item": StageOutputLinkSerializer(link).data})

    @action(detail=True, methods=["post"])
    def advance(self, request, pk=None):
        serializer = TransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project, transition = ProjectService.transition(
            project=self.get_object(),
            action="advance",
            target_stage_id=serializer.validated_data.get("targetStageId"),
            reason=serializer.validated_data.get("reason", ""),
            request=request,
        )
        return Response({"ok": True, "transitionId": transition.pk, "item": ProjectDetailSerializer(project, context=self.get_serializer_context()).data})

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        paused = request.data.get("paused", True)
        if isinstance(paused, str):
            normalized = paused.lower()
            if normalized in {"1", "true", "yes"}:
                paused = True
            elif normalized in {"0", "false", "no"}:
                paused = False
            else:
                paused = None
        if not isinstance(paused, bool):
            raise DomainError("paused必须是布尔值", code="INVALID_PAUSE_VALUE")
        project = ProjectService.set_paused(project=self.get_object(), paused=paused, request=request)
        return Response({"ok": True, "paused": paused, "item": ProjectDetailSerializer(project, context=self.get_serializer_context()).data})

    @action(detail=True, methods=["post"])
    def rollback(self, request, pk=None):
        serializer = TransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project, transition = ProjectService.transition(
            project=self.get_object(),
            action="rollback",
            target_stage_id=serializer.validated_data.get("targetStageId"),
            reason=serializer.validated_data.get("reason", ""),
            request=request,
        )
        return Response({"ok": True, "transitionId": transition.pk, "item": ProjectDetailSerializer(project, context=self.get_serializer_context()).data})

    @action(detail=True, methods=["get", "post"], url_path="weekly-reports")
    def weekly_reports(self, request, pk=None):
        from . import weekly_reports as weekly
        from .models import ProjectWeeklyReportPolicy
        project = self.get_object()
        if request.method == "POST":
            serializer = WeeklyReportWriteSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            row, current = weekly.save_report(project.pk, serializer.validated_data, request)
            return Response({"ok": True, "item": weekly.payload(row, request), "current": current}, status=201)
        rows = project.weekly_reports.prefetch_related("attachment_links__attachment").order_by("-week_start")
        page = self.paginate_queryset(rows)
        policy = ProjectWeeklyReportPolicy.objects.get(pk=1)
        current_row = project.weekly_reports.filter(week_start=weekly.week_start(timezone.now())).first()
        values = {"items": [weekly.payload(row, request) for row in page], "total": rows.count(),
                  "current": weekly.summary(project, current_row, request=request),
                  "firstWeekStart": str(max(weekly.week_start(policy.enabled_at), weekly.week_start(project.created_at)))}
        response = self.get_paginated_response(values["items"])
        response.data.update(values)
        return response

    @action(detail=True, methods=["patch", "delete"], url_path=r"weekly-reports/(?P<report_id>\d+)")
    def weekly_report(self, request, pk=None, report_id=None):
        from . import weekly_reports as weekly
        self.get_object()
        serializer = WeeklyReportWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row, current = weekly.save_report(pk, serializer.validated_data, request, report_id,
                                           delete=request.method == "DELETE")
        return Response({"ok": True, "item": weekly.payload(row, request), "current": current})

    @action(detail=True, methods=["get", "post"])
    def comments(self, request, pk=None):
        from . import comments as service
        from ..catalogs.comment_views import ProductCommentPagination
        project = service.visible_project(request, pk)
        if request.method == "POST":
            serializer = service.CommentCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            return Response(service.create(request, pk, serializer.validated_data), status=201)
        rows = service.active_comments(project.pk).prefetch_related("acceptances")
        paginator = ProductCommentPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        response = paginator.get_paginated_response([service.payload(row, project, request) for row in page])
        response.data.update(service.response_state(project), canComment=True)
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["delete"], url_path=r"comments/(?P<comment_id>\d+)")
    def project_comment(self, request, pk=None, comment_id=None):
        from .comments import mutate
        return Response(mutate(request, pk, comment_id, "delete"))

    @action(detail=True, methods=["post"], url_path=r"comments/(?P<comment_id>\d+)/accept")
    def accept_comment(self, request, pk=None, comment_id=None):
        from .comments import mutate
        return Response(mutate(request, pk, comment_id, "accept"))

    @action(detail=True, methods=["post"], url_path=r"comments/(?P<comment_id>\d+)/acknowledge")
    def acknowledge_comment(self, request, pk=None, comment_id=None):
        from .comments import mutate
        return Response(mutate(request, pk, comment_id, "acknowledge"))

    @action(detail=True, methods=["post"], url_path=r"comments/(?P<comment_id>\d+)/complete")
    def complete_comment(self, request, pk=None, comment_id=None):
        from .comments import mutate
        return Response(mutate(request, pk, comment_id, "complete"))

    @action(detail=True, methods=["get", "post"])
    def progress_logs(self, request, pk=None):
        project = self.get_object()
        if request.method == "GET":
            return Response({
                "ok": True,
                "items": [project_progress_log_payload(log) for log in project.progress_logs.all()],
            })
        serializer = ProgressLogSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        log = ProjectService.add_progress_log(project=project, data=serializer.validated_data, request=request)
        return Response(
            {"ok": True, "created": True, "item": project_progress_log_payload(log)},
            status=status.HTTP_201_CREATED,
        )


class WeeklyReportWriteSerializer(serializers.Serializer):
    weekStart = serializers.DateField()
    revision = serializers.IntegerField(min_value=0)
    content = serializers.CharField(required=False, allow_blank=True, default="", max_length=16 * 1024 * 1024, trim_whitespace=False)
    attachmentIds = serializers.ListField(child=serializers.IntegerField(min_value=1), default=list, max_length=100)
    sessionId = serializers.UUIDField(required=False, allow_null=True)

    def validate_attachmentIds(self, values):
        if len(values) != len(set(values)):
            raise serializers.ValidationError("附件不能重复")
        return values
