from __future__ import annotations
from ..access.external_people import is_external_person_id, prepare_business_person

import json
from datetime import date

from django.db import IntegrityError, transaction
from django.db.models import Max, Prefetch, Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import (
    DevelopmentProject,
    ProjectParticipant,
    ProjectProduct,
    ProjectProgressLog,
    ProjectRequirement,
    ProjectSoftwareDefect,
    ProjectStage,
    ProjectStageOutput,
    ProjectStageOutputLink,
    ProjectStageTransition,
)
from .locking import project_mutation
from .cycles import project_extension_with_default_cycle
from .products import SNAPSHOT_FIELDS, product_key, product_record_snapshot, project_product_records
from .scheduling import project_stage_schedule
from ..attachments.models import Attachment, StageOutputAttachment
from ..attachments.services import AttachmentService
from ..requirements.models import DevelopmentRequirement
from ..software_defects.models import SoftwareDefect
from ..tasks.models import ProjectTask
from ..tasks.modification import task_modification_queryset
from ..tasks.completion import (
    COMPLETED_SORT_ORDER_KEY,
    COMPLETED_STATUSES,
    completed_sort_order,
    completion_status,
    synchronize_completion,
)
from ..templates.models import ProjectLifecyclePeriod, ProjectTemplate, lifecycle_period_for_sequence
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import (
    output_snapshot,
    project_snapshot,
    requirement_snapshot,
    software_defect_snapshot,
    stage_snapshot,
    task_snapshot,
)
from ..shared.exceptions import DomainError
from ..shared.integrations.org_client import AuthOrgClientError, get_auth_organization_snapshot
from ..shared.services import actor_id, actor_name, public_no
from ..shared.authentication import raw_request
from ..access.permission_service import (
    scope_attachment_queryset,
    scope_requirement_queryset,
    scope_software_defect_queryset,
)


class ProjectService:
    @staticmethod
    def _ensure_mutable(project):
        if project.deleted_at is not None:
            raise DomainError("项目不存在或已删除", code="PROJECT_NOT_FOUND", status_code=404)

    @staticmethod
    def _validate_schedule_dates(project):
        if project.start_date and project.due_date and project.due_date < project.start_date:
            raise DomainError("正式上市日期不能早于项目开始日期", code="INVALID_PROJECT_DATES")

    @staticmethod
    def _validate_manual_stage_due(project, planned_due):
        if not project.start_date or not project.due_date:
            raise DomainError(
                "请先填写项目开始日期和正式上市日期，再设置节点需要完成时间",
                code="PROJECT_DATES_REQUIRED",
            )
        if not project.start_date < planned_due <= project.due_date:
            raise DomainError(
                f"节点需要完成时间 {planned_due} 必须晚于项目开始日期 {project.start_date}，"
                f"且不晚于正式上市日期 {project.due_date}。请先调整项目开始日期或正式上市日期。",
                code="STAGE_PLANNED_DUE_OUT_OF_RANGE",
            )

    @classmethod
    def _schedule_stages(cls, project, *, overwrite_manual=False):
        cls._validate_schedule_dates(project)
        stages = list(project.stages.select_for_update().order_by("sequence_no", "id"))
        dates, _ = project_stage_schedule(
            stages, project.start_date, project.due_date, overwrite_manual=overwrite_manual,
        )
        for stage in stages:
            if stage.pk not in dates:
                continue
            next_date = dates[stage.pk]
            if stage.planned_due_date != next_date or (overwrite_manual and stage.planned_due_manual):
                stage.planned_due_date = next_date
                if overwrite_manual:
                    stage.planned_due_manual = False
                stage.save(update_fields=["planned_due_date", "planned_due_manual", "updated_at"])
        if hasattr(project, "_prefetched_objects_cache"):
            project._prefetched_objects_cache.pop("stages", None)

    @staticmethod
    def _set_initial_first_stage_task_due(project):
        first_stage = project.stages.order_by("sequence_no", "id").first()
        if first_stage and first_stage.planned_due_date:
            tasks = list(first_stage.tasks.select_for_update(of=("self",)).filter(due_date__isnull=True).order_by("id"))
            for task in tasks:
                task.due_date = first_stage.planned_due_date
                if task.status in COMPLETED_STATUSES:
                    task.status = completion_status(task.completed_at, task.due_date)
            ProjectTask.objects.bulk_update(tasks, ["due_date", "status"])

    @classmethod
    @project_mutation
    def auto_schedule(cls, *, project, overwrite_manual, request):
        cls._ensure_mutable(project)
        if not project.start_date or not project.due_date:
            raise DomainError("请先填写项目开始日期和正式上市日期", code="PROJECT_DATES_REQUIRED")
        before = project_snapshot(project)
        cls._schedule_stages(project, overwrite_manual=overwrite_manual)
        record_audit_change(
            request, object_type="project", object_id=project.pk, action="auto_schedule",
            summary=project.name, before=before, after=project_snapshot(project),
        )
        return project

    @staticmethod
    def _requirement_stage_for_project(project):
        if project.deleted_at is not None:
            return DevelopmentRequirement.STAGE_SCHEDULED
        if project.status == "已完成":
            return DevelopmentRequirement.STAGE_COMPLETED
        if project.status == "暂停":
            return DevelopmentRequirement.STAGE_PAUSED
        return DevelopmentRequirement.STAGE_DEVELOPING

    @classmethod
    def _set_requirement_stage(cls, requirement, stage, request):
        if requirement.stage == stage:
            return False
        before = requirement_snapshot(requirement)
        requirement.stage = stage
        requirement.updated_by_user_id = actor_id(request)
        requirement.save(update_fields=["stage", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request,
            object_type="requirement",
            object_id=requirement.pk,
            action="transition",
            summary=stage,
            before=before,
            after=requirement_snapshot(requirement),
        )
        return True

    @classmethod
    @transaction.atomic
    def _sync_linked_requirement(cls, item, request, *, fallback_stage=None):
        # Serialize writes to a shared requirement and calculate from all active
        # projects, rather than letting the last edited project win.
        locked = type(item).objects.select_for_update().get(pk=item.pk)
        if locked.deleted_at is not None:
            return
        links = list(locked.project_links.select_related("project").filter(
            project__deleted_at__isnull=True,
        ))
        formal_links = [link for link in links if link.is_conversion]
        if (
            isinstance(locked, DevelopmentRequirement)
            and not formal_links
            and locked.stage in {
                DevelopmentRequirement.STAGE_PENDING_REVIEW,
                DevelopmentRequirement.STAGE_REJECTED,
            }
        ):
            # Retaining a historical manual link must not approve or revive a
            # Mall proposal; new links are already rejected by link validation.
            return
        controlling_links = formal_links or links
        stage = fallback_stage
        if controlling_links:
            stages = {cls._requirement_stage_for_project(link.project) for link in controlling_links}
            stage = next(value for value in (
                DevelopmentRequirement.STAGE_DEVELOPING,
                DevelopmentRequirement.STAGE_PAUSED,
                DevelopmentRequirement.STAGE_COMPLETED,
            ) if value in stages)
        if stage is not None:
            setter = cls._set_software_defect_stage if isinstance(locked, SoftwareDefect) else cls._set_requirement_stage
            setter(locked, stage, request)
            for field in ("stage", "updated_by_user_id", "updated_at"):
                setattr(item, field, getattr(locked, field))

    @classmethod
    def _sync_project_requirements(cls, project, request):
        fallback = DevelopmentRequirement.STAGE_SCHEDULED if project.deleted_at is not None else None
        for link in project.requirement_links.select_related("requirement").order_by("requirement_id"):
            cls._sync_linked_requirement(link.requirement, request, fallback_stage=fallback)
        for link in project.software_defect_links.select_related("software_defect").order_by("software_defect_id"):
            cls._sync_linked_requirement(link.software_defect, request, fallback_stage=fallback)

    @staticmethod
    def _set_software_defect_stage(defect, stage, request):
        if defect.stage == stage:
            return False
        before = software_defect_snapshot(defect)
        defect.stage = stage
        defect.updated_by_user_id = actor_id(request)
        defect.save(update_fields=["stage", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request,
            object_type="software_defect",
            object_id=defect.pk,
            action="transition",
            summary=stage,
            before=before,
            after=software_defect_snapshot(defect),
        )
        return True

    @classmethod
    def _release_conversion_requirement(cls, requirement, request):
        cls._sync_linked_requirement(
            requirement, request, fallback_stage=DevelopmentRequirement.STAGE_SCHEDULED,
        )

    @classmethod
    def _release_conversion_software_defect(cls, defect, request):
        cls._sync_linked_requirement(
            defect, request, fallback_stage=SoftwareDefect.STAGE_SCHEDULED,
        )

    @classmethod
    @project_mutation
    def reorder_stage_tasks(cls, *, project, stage, task_ids, request, completed_task_ids=None):
        cls._ensure_mutable(project)
        tasks = list(
            ProjectTask.objects.select_for_update()
            .filter(
                project=project,
                project_stage=stage,
                deleted_at__isnull=True,
            )
            .select_related("project", "project_stage")
            .order_by("sort_order", "id")
        )
        current_ids = [task.pk for task in tasks]
        if len(task_ids) != len(current_ids) or set(task_ids) != set(current_ids):
            raise DomainError(
                "节点任务列表已变化，请刷新后重试",
                code="TASK_ORDER_CONFLICT",
                status_code=409,
            )

        tasks_by_id = {task.pk: task for task in tasks}
        ordered_tasks = [tasks_by_id[task_id] for task_id in task_ids]
        completed_orders = {}
        if completed_task_ids is not None:
            current_completed = {task.pk for task in tasks if task.status in COMPLETED_STATUSES}
            if (
                len(completed_task_ids) != len(current_completed)
                or set(completed_task_ids) != current_completed
                or task_ids[len(task_ids) - len(completed_task_ids):] != completed_task_ids
            ):
                raise DomainError(
                    "任务完成状态或分区已变化，请刷新后重试",
                    code="TASK_ORDER_CONFLICT",
                    status_code=409,
                )
            completed_orders = {task_id: index for index, task_id in enumerate(completed_task_ids)}
        changed = []
        before_snapshots = {}
        now = timezone.now()
        user_id = actor_id(request)
        for index, task in enumerate(ordered_tasks):
            completed_order_changed = task.pk in completed_orders and completed_sort_order(task) != completed_orders[task.pk]
            if task.sort_order == index and not completed_order_changed:
                continue
            before_snapshots[task.pk] = task_snapshot(task)
            task.sort_order = index
            if completed_order_changed:
                extension = task.extension if isinstance(task.extension, dict) else {}
                task.extension = {**extension, COMPLETED_SORT_ORDER_KEY: completed_orders[task.pk]}
            task.updated_by_user_id = user_id
            task.updated_at = now
            changed.append(task)
        if changed:
            ProjectTask.objects.bulk_update(
                changed,
                ["sort_order", "extension", "updated_by_user_id", "updated_at"],
            )
            for task in changed:
                record_audit_change(
                    request,
                    object_type="task",
                    object_id=task.pk,
                    action="update",
                    summary=task.name,
                    before=before_snapshots[task.pk],
                    after=task_snapshot(task),
                )
        return ordered_tasks

    @staticmethod
    def queryset(filters=None):
        from .comments import annotate_summaries
        from .weekly_reports import annotate_missing_history, week_start
        from .models import ProjectWeeklyReport
        filters = filters or {}
        queryset = DevelopmentProject.objects.filter(deleted_at__isnull=True).select_related(
            "template", "current_stage", "custom_product__tree"
        ).prefetch_related(Prefetch("product_links", queryset=ProjectProduct.objects.select_related("custom_product__tree")))
        week = week_start(timezone.now())
        queryset = queryset.prefetch_related(Prefetch("weekly_reports", queryset=ProjectWeeklyReport.objects.filter(week_start=week).defer("content"), to_attr="_current_weekly_reports"))
        requested_status = filters.get("status")
        if requested_status == "已归档":
            raise DomainError("项目不再支持已归档状态", code="INVALID_PROJECT_STATUS")
        for key, field in (("status", "status"), ("projectType", "project_type"), ("ownerUserId", "owner_user_id"), ("risk", "risk_level")):
            if filters.get(key):
                queryset = queryset.filter(**{field: filters[key]})
        product_filters = {
            field: filters[key] for key, field in (
                ("productSource", "product_source"), ("productArchiveId", "product_archive_id"),
                ("customTreeId", "custom_product__tree_id"), ("customProductId", "custom_product_id"),
            ) if filters.get(key)
        }
        if product_filters:
            queryset = queryset.filter(
                Q(**{f"product_links__{field}": value for field, value in product_filters.items()})
                | Q(product_links__isnull=True, **product_filters)
            ).distinct()
        if filters.get("search"):
            value = filters["search"]
            queryset = queryset.filter(
                Q(project_no__icontains=value)
                | Q(name__icontains=value)
                | Q(customer_name_snapshot__icontains=value)
                | Q(product_domain_name__icontains=value)
                | Q(product_category_a_name__icontains=value)
                | Q(product_category_b_name__icontains=value)
                | Q(product_name_snapshot__icontains=value)
                | Q(product_kingdee_code_snapshot__icontains=value)
                | Q(custom_product__name__icontains=value)
                | Q(custom_product__internal_code__icontains=value)
                | Q(product_links__product_name_snapshot__icontains=value)
                | Q(product_links__product_domain_name__icontains=value)
                | Q(product_links__product_category_a_name__icontains=value)
                | Q(product_links__product_category_b_name__icontains=value)
                | Q(product_links__product_kingdee_code_snapshot__icontains=value)
                | Q(product_links__product_path_snapshot__icontains=value)
                | Q(product_links__product_path_snapshot__icontains=json.dumps(value, ensure_ascii=True)[1:-1])
                | Q(product_links__custom_product__name__icontains=value)
                | Q(product_links__custom_product__internal_code__icontains=value)
            ).distinct()
        if filters.get("include") in {"schedule", "cards"}:
            queryset = queryset.prefetch_related(
                Prefetch("requirement_links", queryset=ProjectRequirement.objects.only("project_id", "requirement_id")),
                Prefetch("software_defect_links", queryset=ProjectSoftwareDefect.objects.only("project_id", "software_defect_id")),
            )
        if filters.get("include") == "cards":
            queryset = queryset.prefetch_related(
                Prefetch("stages", queryset=ProjectStage.objects.order_by("sequence_no", "id")),
            )
        if filters.get("include") == "details":
            queryset = queryset.prefetch_related(
                "participants",
                Prefetch("requirement_links", queryset=ProjectRequirement.objects.select_related(
                    "requirement__origin", "requirement__custom_scope_node__tree",
                ).prefetch_related("requirement__project_links__project")),
                Prefetch("software_defect_links", queryset=ProjectSoftwareDefect.objects.select_related(
                    "software_defect__custom_scope_node__tree",
                    "software_defect__logical_identity__hardware__origin",
                ).prefetch_related("software_defect__project_links__project")),
                "stages__outputs__attachment_links__attachment",
                "stages__outputs__links",
                "stages__task_groups",
                Prefetch(
                    "stages__tasks",
                    queryset=task_modification_queryset(ProjectTask.objects.all()),
                ),
                "progress_logs",
                "stage_transitions",
            )
        return annotate_summaries(annotate_missing_history(queryset, week)).order_by("-created_at", "-id")

    product_fields = {
        "product_source",
        "product_archive_id",
        "custom_product_id",
    }

    @classmethod
    def _prepare_product(cls, data, *, project=None):
        if project is not None and not (cls.product_fields & set(data)):
            return None
        supplied_source = "product_source" in data
        supplied_archive = "product_archive_id" in data
        supplied_custom = "custom_product_id" in data
        source = data.pop(
            "product_source",
            project.product_source if project is not None else None,
        )
        archive_id = data.pop(
            "product_archive_id",
            project.product_archive_id if project is not None else None,
        )
        custom_id = data.pop(
            "custom_product_id",
            project.custom_product_id if project is not None else None,
        )
        if (
            project is not None
            and not supplied_source
            and supplied_archive
            and archive_id is None
            and not supplied_custom
        ):
            source = None
            custom_id = None
        if source in (None, "") and archive_id is None and custom_id is None:
            return {
                "product_source": None,
                "product_archive_id": None,
                "custom_product": None,
                "product_domain_name": "",
                "product_category_a_name": "",
                "product_category_b_name": "",
                "product_name_snapshot": "",
                "product_kingdee_code_snapshot": "",
            }
        if source in (None, ""):
            source = DevelopmentProject.PRODUCT_SOURCE_CUSTOM if custom_id else DevelopmentProject.PRODUCT_SOURCE_ARCHIVE
        if source == DevelopmentProject.PRODUCT_SOURCE_CUSTOM:
            from ..catalogs.custom_product_service import custom_product_snapshot

            return custom_product_snapshot(custom_id)
        if source != DevelopmentProject.PRODUCT_SOURCE_ARCHIVE:
            raise DomainError("产品来源无效", code="INVALID_PRODUCT_SOURCE")
        if not archive_id:
            raise DomainError("请选择产品档案产品", code="PRODUCT_ARCHIVE_PRODUCT_REQUIRED")
        from ..catalogs.product_archive_client import validated_product_snapshot

        snapshot = validated_product_snapshot(archive_id)
        snapshot.update({
            "product_source": DevelopmentProject.PRODUCT_SOURCE_ARCHIVE,
            "custom_product": None,
        })
        return snapshot

    @classmethod
    def _prepare_products(cls, data, *, project=None):
        existing = {product_key(row): product_record_snapshot(row) for row in project_product_records(project)} if project else {}
        if "products" in data:
            selections = data.pop("products")
            if cls.product_fields & set(data):
                raise DomainError("不能同时提交产品集合和旧产品字段", code="INVALID_PROJECT_PRODUCTS")
        else:
            if project is not None and not (cls.product_fields & set(data)):
                return None
            if project is not None:
                source = data.get("product_source", project.product_source)
                archive_id = data.get("product_archive_id", project.product_archive_id)
                custom_id = data.get("custom_product_id", project.custom_product_id)
                if "product_source" not in data and data.get("product_archive_id", False) is None and "custom_product_id" not in data:
                    source, custom_id = None, None
                if not source:
                    source = "custom" if custom_id else "archive" if archive_id else None
                candidate = (source, archive_id if source == "archive" else custom_id)
                if candidate != product_key(project) and len(existing) > 1:
                    raise DomainError("多产品项目请使用产品集合修改关联", code="PROJECT_MULTIPLE_PRODUCTS_CONFLICT", status_code=409)
                if candidate == product_key(project):
                    for field in cls.product_fields:
                        data.pop(field, None)
                    return None
            snapshot = cls._prepare_product(data, project=project)
            return [snapshot] if snapshot and snapshot.get("product_source") else []
        # A collection can span trees: acquire every catalog lock in the same
        # order before validating individual additions, including opposing requests.
        from ..catalogs.custom_product_service import lock_custom_catalog_nodes
        lock_custom_catalog_nodes({selection.get("custom_product_id") for selection in selections
                                   if selection.get("product_source") == "custom" and product_key(selection) not in existing})
        prepared = {}
        for selection in selections:
            key = product_key(selection)
            if key not in prepared:
                prepared[key] = existing.get(key) or cls._prepare_product(dict(selection))
        return [prepared[key] for key in sorted(prepared, key=lambda key: (key[0], key[1]))]

    @staticmethod
    def _set_products(project, snapshots):
        if snapshots is None:
            return
        from ..catalogs.product_reads import prepare_product_nodes, product_path
        context = {}
        prepare_product_nodes((row.get("custom_product") for row in snapshots), context)
        desired = {product_key(row): row for row in snapshots}
        existing = {product_key(row): row for row in project.product_links.all()}
        for key, row in existing.items():
            if key not in desired:
                row.delete()
        for key, snapshot in desired.items():
            if key not in existing:
                node = snapshot.get("custom_product")
                ProjectProduct.objects.create(
                    project=project, **snapshot,
                    product_path_snapshot=product_path(node, context) if node else [
                        {"kind": kind, "name": snapshot.get(field, "")} for kind, field in (
                            ("productDomain", "product_domain_name"), ("categoryA", "product_category_a_name"),
                            ("categoryB", "product_category_b_name"), ("product", "product_name_snapshot"),
                        ) if snapshot.get(field)
                    ],
                )
        projection = snapshots[0] if snapshots else {
            field: None if field in {"product_source", "product_archive_id", "custom_product"} else ""
            for field in SNAPSHOT_FIELDS
        }
        for field in SNAPSHOT_FIELDS:
            setattr(project, field, projection.get(field))
        project.save(update_fields=[*SNAPSHOT_FIELDS, "updated_at"])
        if hasattr(project, "_prefetched_objects_cache"):
            project._prefetched_objects_cache.pop("product_links", None)

    @staticmethod
    def _ensure_existing_software_defects_match(project, snapshots, retained_ids=None):
        if not snapshots:
            return
        from ..software_defects.scopes import software_defect_matches_product

        defects = SoftwareDefect.objects.select_related("custom_scope_node__tree").filter(
            project_links__project=project,
        )
        if retained_ids is not None:
            defects = defects.filter(pk__in=retained_ids)
        if any(not any(software_defect_matches_product(defect, snapshot) for snapshot in snapshots) for defect in defects):
            raise DomainError(
                "更换产品会使已有软件需求超出项目产品范围",
                code="PROJECT_PRODUCT_SOFTWARE_DEFECT_CONFLICT",
                status_code=409,
            )

    @staticmethod
    def _ensure_product_available_for_new_relation(project):
        records = project_product_records(project)
        if not records or any(row.product_source == "archive" or row.custom_product.is_effectively_active for row in records):
            return
        raise DomainError(
            "关联的自定义产品或其上级目录均已停用，不能新增需求关联",
            code="CUSTOM_PRODUCT_INACTIVE", status_code=409,
        )

    @staticmethod
    def _ensure_owner_participant(project, request):
        owner_user_id = str(project.owner_user_id or "").strip()
        if not owner_user_id or is_external_person_id(owner_user_id):
            return None
        participant, _created = ProjectParticipant.objects.update_or_create(
            project=project,
            user_id=owner_user_id,
            defaults={
                "user_name_snapshot": str(project.owner_name_snapshot or "").strip(),
                "added_by_user_id": actor_id(request),
            },
        )
        return participant

    @classmethod
    @project_mutation
    def replace_participants(cls, *, project, user_ids, expected_org_revision, request):
        cls._ensure_mutable(project)
        normalized_user_ids = []
        seen = set()
        for value in user_ids:
            user_id = str(value or "").strip()
            if is_external_person_id(user_id):
                raise DomainError("外部人员不能作为项目参与者", code="INVALID_PROJECT_PARTICIPANTS")
            if not user_id or user_id in seen:
                continue
            seen.add(user_id)
            normalized_user_ids.append(user_id)

        try:
            _departments, employees, org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            raise DomainError(
                str(exc),
                code="AUTH_ORG_UNAVAILABLE",
                status_code=exc.status_code,
            ) from exc
        if int(expected_org_revision) != int(org_revision):
            raise DomainError(
                "组织架构已变化，请刷新人员列表后重新确认",
                code="ORG_REVISION_CONFLICT",
                status_code=409,
            )

        employees_by_id = {
            str(employee.get("userId") or employee.get("id") or "").strip(): employee
            for employee in employees
            if isinstance(employee, dict)
        }
        missing_user_ids = [user_id for user_id in normalized_user_ids if user_id not in employees_by_id]
        if missing_user_ids:
            raise DomainError(
                "项目参与者不存在、已离职或账号已停用",
                code="INVALID_PROJECT_PARTICIPANTS",
            )

        owner_user_id = str(project.owner_user_id or "").strip()
        desired_user_ids = list(normalized_user_ids)
        if owner_user_id and not is_external_person_id(owner_user_id) and owner_user_id not in seen:
            desired_user_ids.insert(0, owner_user_id)

        before = project_snapshot(project)
        ProjectParticipant.objects.filter(project=project).exclude(
            user_id__in=desired_user_ids,
        ).delete()
        for user_id in desired_user_ids:
            employee = employees_by_id.get(user_id, {})
            name = str(
                employee.get("rawName")
                or employee.get("name")
                or (project.owner_name_snapshot if user_id == owner_user_id else "")
                or user_id
            ).strip()
            ProjectParticipant.objects.update_or_create(
                project=project,
                user_id=user_id,
                defaults={
                    "user_name_snapshot": name[:128],
                    "added_by_user_id": actor_id(request),
                },
            )
        cls._ensure_owner_participant(project, request)
        record_audit_change(
            request,
            object_type="project",
            object_id=project.pk,
            action="replace_participants",
            summary=f"{len(desired_user_ids)}名参与者",
            before=before,
            after=project_snapshot(project),
        )
        return project, org_revision

    @staticmethod
    def _ensure_requirement_linkable(requirement):
        if requirement.stage in {
            DevelopmentRequirement.STAGE_PENDING_REVIEW,
            DevelopmentRequirement.STAGE_REJECTED,
        }:
            raise DomainError(
                "待审核或已驳回硬件需求不能关联项目，请先完成审核流程",
                code="REQUIREMENT_STAGE_NOT_LINKABLE",
                status_code=409,
            )

    @staticmethod
    def _set_requirements(project, requirement_ids, request):
        if requirement_ids is None:
            return
        requirement_ids = list(dict.fromkeys(requirement_ids))
        existing_links = {
            link.requirement_id: link
            for link in ProjectRequirement.objects.select_related("requirement").filter(project=project)
        }
        new_requirement_ids = set(requirement_ids) - set(existing_links)
        if new_requirement_ids:
            ProjectService._ensure_product_available_for_new_relation(project)
        queryset = DevelopmentRequirement.objects.select_for_update().filter(
            pk__in=new_requirement_ids,
            deleted_at__isnull=True,
        ).order_by("pk")
        queryset = scope_requirement_queryset(raw_request(request), queryset)
        requirements = {item.pk: item for item in queryset}
        if len(requirements) != len(new_requirement_ids):
            raise DomainError("关联硬件需求不存在或已删除", code="INVALID_PROJECT_REQUIREMENTS")
        for requirement in requirements.values():
            ProjectService._ensure_requirement_linkable(requirement)
        requested_ids = set(requirement_ids)
        removed_links = [
            link for requirement_id, link in existing_links.items()
            if requirement_id not in requested_ids
        ]
        if removed_links:
            ProjectRequirement.objects.filter(pk__in=[link.pk for link in removed_links]).delete()
        for requirement_id in requirement_ids:
            if requirement_id in existing_links:
                continue
            ProjectRequirement.objects.create(
                project=project,
                requirement=requirements[requirement_id],
                relation_type="承接",
                created_by_user_id=actor_id(request),
            )
        for link in sorted(removed_links, key=lambda link: link.requirement_id):
            ProjectService._sync_linked_requirement(
                link.requirement, request,
                fallback_stage=DevelopmentRequirement.STAGE_SCHEDULED if link.is_conversion else None,
            )

    @staticmethod
    def _set_software_defects(project, defect_ids, request):
        if defect_ids is None:
            return
        defect_ids = list(dict.fromkeys(defect_ids))
        existing_links = {
            link.software_defect_id: link
            for link in ProjectSoftwareDefect.objects.select_related("software_defect").filter(project=project)
        }
        new_ids = set(defect_ids) - set(existing_links)
        if new_ids:
            ProjectService._ensure_product_available_for_new_relation(project)
        queryset = scope_software_defect_queryset(
            raw_request(request),
            SoftwareDefect.objects.select_for_update().filter(
                pk__in=new_ids, deleted_at__isnull=True,
            ).select_related("custom_scope_node__tree").order_by("pk"),
        )
        defects = {item.pk: item for item in queryset}
        if len(defects) != len(new_ids):
            raise DomainError(
                "关联软件需求不存在或已删除",
                code="INVALID_PROJECT_SOFTWARE_DEFECTS",
            )
        from ..software_defects.scopes import software_defect_matches_product

        if any(not software_defect_matches_product(item, project, require_active=True) for item in defects.values()):
            raise DomainError(
                "只能关联当前产品范围内的软件需求",
                code="PROJECT_SOFTWARE_DEFECT_PRODUCT_MISMATCH",
                status_code=409,
            )
        requested_ids = set(defect_ids)
        removed_links = [
            link for defect_id, link in existing_links.items() if defect_id not in requested_ids
        ]
        if removed_links:
            ProjectSoftwareDefect.objects.filter(pk__in=[link.pk for link in removed_links]).delete()
        for defect_id in defect_ids:
            if defect_id in existing_links:
                continue
            ProjectSoftwareDefect.objects.create(
                project=project,
                software_defect=defects[defect_id],
                relation_type="承接",
                created_by_user_id=actor_id(request),
            )
        for link in sorted(removed_links, key=lambda link: link.software_defect_id):
            ProjectService._sync_linked_requirement(
                link.software_defect, request,
                fallback_stage=SoftwareDefect.STAGE_SCHEDULED if link.is_conversion else None,
            )

    @classmethod
    @transaction.atomic
    def link_requirement(cls, *, project, requirement, request, conversion=False):
        project = DevelopmentProject.objects.select_for_update().get(pk=project.pk)
        cls._ensure_mutable(project)
        DevelopmentRequirement.objects.select_for_update().get(pk=requirement.pk)
        requirement.refresh_from_db()
        existing_link = ProjectRequirement.objects.filter(
            project=project,
            requirement=requirement,
        ).first()
        if existing_link is None and not conversion:
            cls._ensure_requirement_linkable(requirement)
        if existing_link is None or (conversion and not existing_link.is_conversion):
            cls._ensure_product_available_for_new_relation(project)
        before = {
            **project_snapshot(project),
            "affectedRequirement": requirement_snapshot(requirement),
        }
        link, created = ProjectRequirement.objects.get_or_create(
            project=project,
            requirement=requirement,
            defaults={
                "relation_type": "承接",
                "is_conversion": conversion,
                "created_by_user_id": actor_id(request),
            },
        )
        changed = created
        if not created and conversion and not link.is_conversion:
            link.is_conversion = True
            link.relation_type = "承接"
            link.created_by_user_id = actor_id(request)
            link.save(update_fields=["is_conversion", "relation_type", "created_by_user_id"])
            changed = True
        cls._sync_linked_requirement(requirement, request)
        if changed:
            record_audit_change(
                request,
                object_type="project",
                object_id=project.pk,
                action="link_requirement",
                summary=requirement.requirement_no,
                before=before,
                after={
                    **project_snapshot(project),
                    "affectedRequirement": requirement_snapshot(requirement),
                },
            )
        return link

    @classmethod
    @project_mutation
    def unlink_requirement(cls, *, project, requirement_id, request):
        cls._ensure_mutable(project)
        link = ProjectRequirement.objects.select_related("requirement").filter(
            project=project,
            requirement_id=requirement_id,
        ).first()
        if link is None:
            raise DomainError("项目未关联该硬件需求", code="PROJECT_REQUIREMENT_NOT_FOUND", status_code=404)
        requirement_no = link.requirement.requirement_no
        requirement = link.requirement
        before = {
            **project_snapshot(project),
            "affectedRequirement": requirement_snapshot(requirement),
        }
        was_conversion = link.is_conversion
        link.delete()
        if was_conversion:
            cls._release_conversion_requirement(requirement, request)
        else:
            cls._sync_linked_requirement(requirement, request)
        record_audit_change(
            request,
            object_type="project",
            object_id=project.pk,
            action="unlink_requirement",
            summary=requirement_no,
            before=before,
            after={
                **project_snapshot(project),
                "affectedRequirement": requirement_snapshot(requirement),
            },
        )
        return project

    @classmethod
    @transaction.atomic
    def link_software_defect(cls, *, project, defect, request, conversion=False):
        project = DevelopmentProject.objects.select_for_update().get(pk=project.pk)
        cls._ensure_mutable(project)
        SoftwareDefect.objects.select_for_update().get(pk=defect.pk)
        defect.refresh_from_db()
        from ..software_defects.scopes import software_defect_matches_product

        existing_link = ProjectSoftwareDefect.objects.filter(
            project=project, software_defect=defect,
        ).first()
        if existing_link is None or (conversion and not existing_link.is_conversion):
            cls._ensure_product_available_for_new_relation(project)
        if not software_defect_matches_product(
            defect, project, require_active=existing_link is None, allow_unassigned=conversion,
        ):
            raise DomainError(
                "只能关联当前产品范围内的软件需求",
                code="PROJECT_SOFTWARE_DEFECT_PRODUCT_MISMATCH",
                status_code=409,
            )
        before = {
            **project_snapshot(project),
            "affectedSoftwareDefect": software_defect_snapshot(defect),
        }
        link, created = ProjectSoftwareDefect.objects.get_or_create(
            project=project,
            software_defect=defect,
            defaults={
                "relation_type": "承接",
                "is_conversion": conversion,
                "created_by_user_id": actor_id(request),
            },
        )
        changed = created
        if not created and conversion and not link.is_conversion:
            link.is_conversion = True
            link.relation_type = "承接"
            link.created_by_user_id = actor_id(request)
            link.save(update_fields=["is_conversion", "relation_type", "created_by_user_id"])
            changed = True
        cls._sync_linked_requirement(defect, request)
        if changed:
            record_audit_change(
                request,
                object_type="project",
                object_id=project.pk,
                action="link_software_defect",
                summary=defect.defect_no,
                before=before,
                after={
                    **project_snapshot(project),
                    "affectedSoftwareDefect": software_defect_snapshot(defect),
                },
            )
        return link

    @classmethod
    @project_mutation
    def unlink_software_defect(cls, *, project, defect_id, request):
        cls._ensure_mutable(project)
        link = ProjectSoftwareDefect.objects.select_related("software_defect").filter(
            project=project, software_defect_id=defect_id,
        ).first()
        if link is None:
            raise DomainError(
                "项目未关联该软件需求",
                code="PROJECT_SOFTWARE_DEFECT_NOT_FOUND",
                status_code=404,
            )
        defect = link.software_defect
        before = {
            **project_snapshot(project),
            "affectedSoftwareDefect": software_defect_snapshot(defect),
        }
        was_conversion = link.is_conversion
        link.delete()
        if was_conversion:
            cls._release_conversion_software_defect(defect, request)
        else:
            cls._sync_linked_requirement(defect, request)
        record_audit_change(
            request,
            object_type="project",
            object_id=project.pk,
            action="unlink_software_defect",
            summary=defect.defect_no,
            before=before,
            after={
                **project_snapshot(project),
                "affectedSoftwareDefect": software_defect_snapshot(defect),
            },
        )
        return project

    @classmethod
    def _create_stage_children(cls, project, stage, raw_stage, request):
        def value(raw, *keys, default=None):
            if not isinstance(raw, dict):
                raise DomainError("阶段子项必须是对象", code="INVALID_STAGE_CHILD")
            for key in keys:
                if key in raw:
                    return raw[key]
            return default

        raw_tasks = value(raw_stage, "tasks", default=[]) or []
        if not isinstance(raw_tasks, list):
            raise DomainError("tasks必须是数组", code="INVALID_STAGE_TASKS")
        for task_index, raw_task in enumerate(raw_tasks):
            name = str(value(raw_task, "name", default="") or "").strip()
            if not name:
                raise DomainError("阶段任务名称不能为空", code="INVALID_STAGE_TASK")
            task = ProjectTask(
                task_no=public_no("T"),
                project=project,
                project_stage=stage,
                template_key=str(value(raw_task, "template_key", "templateKey", "task_key", "taskKey", default="") or "").strip(),
                name=name,
                description=str(value(raw_task, "description", default="") or ""),
                detail_content=str(value(raw_task, "detail_content", "detail", default="") or ""),
                is_fixed=bool(value(raw_task, "is_fixed", "isFixed", "required", default=False)),
                sort_order=int(value(raw_task, "sort_order", "sortOrder", default=task_index) or task_index),
                assignee_user_id=str(value(raw_task, "assignee_user_id", "assigneeUserId", default="") or "").strip(),
                assignee_name_snapshot=str(value(raw_task, "assignee_name_snapshot", "assignee", "owner", default="") or "").strip(),
                status=str(value(raw_task, "status", default="未开始") or "未开始"),
                risk_level=str(value(raw_task, "risk_level", "risk", default="正常") or "正常"),
                progress_text=str(value(raw_task, "progress_text", "progress", "progressText", default="") or ""),
                due_date=value(raw_task, "due_date", "due", default=None),
                created_by_user_id=actor_id(request),
                updated_by_user_id=actor_id(request),
            )
            synchronize_completion(task, operator_id=actor_id(request))
            assignment = {"assignee_user_id": task.assignee_user_id, "assignee_name_snapshot": task.assignee_name_snapshot}
            prepare_business_person(assignment, request, id_field="assignee_user_id", name_field="assignee_name_snapshot")
            task.assignee_user_id = assignment["assignee_user_id"]
            task.assignee_name_snapshot = assignment["assignee_name_snapshot"]
            task.save()

        raw_outputs = value(raw_stage, "outputs", default=[]) or []
        if not isinstance(raw_outputs, list):
            raise DomainError("outputs必须是数组", code="INVALID_STAGE_OUTPUTS")
        for output_index, raw_output in enumerate(raw_outputs):
            name = str(value(raw_output, "name", default="") or "").strip()
            if not name:
                raise DomainError("阶段成果名称不能为空", code="INVALID_STAGE_OUTPUT")
            ProjectStageOutput.objects.create(
                project_stage=stage,
                output_key=str(value(raw_output, "output_key", "outputKey", default=f"output-{output_index + 1}") or "").strip(),
                name=name,
                sort_order=output_index,
                is_required=bool(value(raw_output, "is_required", "isRequired", "required", default=True)),
                result_text=str(value(raw_output, "result_text", "resultText", default="") or ""),
            )

    @classmethod
    def _create_stages(cls, project, raw_stages, request, *, create_children=True):
        if not isinstance(raw_stages, list):
            raise DomainError("stages必须是数组", code="INVALID_STAGE")
        created = []
        for index, raw in enumerate(raw_stages, start=1):
            if not isinstance(raw, dict):
                raise DomainError("阶段必须是对象", code="INVALID_STAGE")

            def value(*keys, default=None):
                for key in keys:
                    if key in raw:
                        return raw[key]
                return default

            sequence_no = int(value("sequence_no", "sequenceNo", default=index))
            lifecycle_period = str(
                value(
                    "lifecycle_period",
                    "lifecyclePeriod",
                    default=lifecycle_period_for_sequence(sequence_no),
                )
            )
            if lifecycle_period not in ProjectLifecyclePeriod.values:
                raise DomainError("生命周期周期无效", code="INVALID_LIFECYCLE_PERIOD")

            planned_due = value("planned_due_date", "plannedDue")
            if planned_due is not None:
                if isinstance(planned_due, str):
                    try:
                        planned_due = parse_date(planned_due)
                    except ValueError:
                        planned_due = None
                elif type(planned_due) is not date:
                    planned_due = None
                if planned_due is None:
                    raise DomainError("节点需要完成时间格式无效", code="INVALID_STAGE_PLANNED_DUE")
                cls._validate_manual_stage_due(project, planned_due)

            assignment = {
                "owner_user_id": str(value("owner_user_id", "ownerUserId", default="") or "").strip(),
                "owner_name_snapshot": str(value("owner_name_snapshot", "owner", default="") or "").strip(),
            }
            prepare_business_person(assignment, request)
            stage = ProjectStage.objects.create(
                project=project,
                stage_key=str(value("stage_key", "stageKey", default=f"stage-{index}") or "").strip(),
                name=str(value("name", default="") or "").strip(),
                sequence_no=sequence_no,
                lifecycle_period=lifecycle_period,
                estimated_days=int(value("estimated_days", "estimatedDays", default=14)),
                **assignment,
                status="进行中" if index == 1 else str(value("status", default="未开始")),
                gate_status=str(value("gate_status", "gateStatus", default="未开始")),
                gate_note=str(value("gate_note", "gateNote", default="") or "").strip(),
                planned_start_date=value("planned_start_date", "plannedStart"),
                planned_due_date=planned_due,
                planned_due_manual=planned_due is not None,
            )
            if not stage.stage_key or not stage.name:
                raise DomainError("阶段标识和名称不能为空", code="INVALID_STAGE")
            created.append(stage)
            if create_children:
                cls._create_stage_children(project, stage, raw, request)
        if created:
            created[0].actual_start_date = timezone.localdate()
            created[0].save(update_fields=["actual_start_date", "updated_at"])
            project.current_stage = created[0]
            project.save(update_fields=["current_stage", "updated_at"])
        return created

    @classmethod
    def _clone_template(cls, project, template, request):
        raw_stages = []
        for stage in template.stages.prefetch_related("tasks", "outputs").all():
            raw_stages.append({
                "stageKey": stage.stage_key, "name": stage.name, "sequenceNo": stage.sequence_no,
                "lifecyclePeriod": stage.lifecycle_period,
                "estimatedDays": stage.estimated_days, "ownerUserId": project.owner_user_id,
                "owner": project.owner_name_snapshot,
                "tasks": list(stage.tasks.all()), "outputs": list(stage.outputs.all()),
            })
        created = cls._create_stages(project, raw_stages, request, create_children=False)
        for stage, raw in zip(created, raw_stages):
            for template_task in raw["tasks"]:
                ProjectTask.objects.create(task_no=public_no("T"), project=project, project_stage=stage, template_task=template_task, template_key=template_task.task_key, name=template_task.name, description=template_task.description, is_fixed=template_task.is_fixed, sort_order=template_task.sort_order, created_by_user_id=actor_id(request), updated_by_user_id=actor_id(request))
            for template_output in raw["outputs"]:
                ProjectStageOutput.objects.create(project_stage=stage, template_output=template_output, output_key=template_output.output_key, name=template_output.name, is_required=template_output.is_required, sort_order=template_output.sort_order)
        return created

    @classmethod
    @transaction.atomic
    def create(cls, *, data, request):
        requirement_ids = data.pop("requirementIds", None)
        software_defect_ids = data.pop("softwareDefectIds", None)
        raw_stages = data.pop("stages", None)
        template_id = data.pop("template_id", None)
        products = cls._prepare_products(data)
        data.setdefault("project_no", public_no("P"))
        data["created_by_user_id"] = actor_id(request)
        data["created_by_name_snapshot"] = actor_name(request)
        data["updated_by_user_id"] = actor_id(request)
        template = None
        if template_id:
            template = ProjectTemplate.objects.select_for_update().filter(pk=template_id, is_active=True).first()
            if template is None:
                raise DomainError("项目模板不存在或已停用", code="TEMPLATE_NOT_FOUND", status_code=404)
            data["template"] = template
            data["template_revision"] = template.revision
        prepare_business_person(data, request)
        data["extension"] = project_extension_with_default_cycle(data.get("project_type"), data.get("extension"))
        project = DevelopmentProject.objects.create(**data)
        cls._set_products(project, products)
        cls._validate_schedule_dates(project)
        cls._ensure_owner_participant(project, request)
        cls._set_requirements(project, requirement_ids, request)
        cls._set_software_defects(project, software_defect_ids, request)
        if template:
            cls._clone_template(project, template, request)
        elif raw_stages:
            cls._create_stages(project, raw_stages, request)
        cls._schedule_stages(project)
        cls._set_initial_first_stage_task_due(project)
        cls._sync_project_requirements(project, request)
        record_audit_change(
            request, object_type="project", object_id=project.pk, action="create",
            summary=project.name, after=project_snapshot(project),
        )
        return project

    @classmethod
    @transaction.atomic
    def convert_from_requirement(cls, *, requirement, data, request):
        requirement_source = requirement.product_source or DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE
        product_selection_supplied = "productArchiveId" in data or "customProductId" in data
        selected_source = data.get("productSource")
        if not selected_source:
            if data.get("customProductId"):
                selected_source = DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM
            elif data.get("productArchiveId"):
                selected_source = DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE
            else:
                selected_source = requirement_source
        if (
            selected_source == "custom" and data.get("productArchiveId")
            or selected_source == "archive" and data.get("customProductId")
        ):
            raise DomainError("请选择与来源一致的具体产品", code="INVALID_PRODUCT_SOURCE")
        if selected_source == DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM:
            selected_product_id = data.get("customProductId")
            if (
                not product_selection_supplied
                and requirement_source == DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM
                and requirement.product_scope_level == DevelopmentRequirement.SCOPE_CUSTOM_PRODUCT
            ):
                selected_product_id = requirement.custom_scope_node_id
        else:
            selected_product_id = data.get("productArchiveId")
            if (
                not product_selection_supplied
                and requirement_source == DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE
                and requirement.product_scope_level == DevelopmentRequirement.SCOPE_PRODUCT
            ):
                selected_product_id = requirement.product_archive_id
        product_snapshot = cls._prepare_product({
            "product_source": selected_source if selected_product_id else None,
            "product_archive_id": selected_product_id if selected_source == "archive" else None,
            "custom_product_id": selected_product_id if selected_source == "custom" else None,
        })
        project_type = data.get("projectType") or product_snapshot["product_name_snapshot"] or "产品开发"
        owner = data["owner"] if "owner" in data else requirement.owner_name_snapshot
        summary = data["summary"] if "summary" in data else requirement.summary
        project_data = {
            "project_no": data.get("projectNo") or public_no("P"),
            "name": data.get("name") or requirement.title,
            "project_type": project_type,
            "extension": project_extension_with_default_cycle(project_type, {
                "priority": data.get("priority") or requirement.priority or "P2",
                **({"cycle": data["cycle"]} if "cycle" in data else {}),
            }),
            "customer_external_id": requirement.customer_external_id,
            "customer_name_snapshot": requirement.customer_name_snapshot,
            **product_snapshot,
            "owner_user_id": requirement.owner_user_id,
            "owner_name_snapshot": owner,
            "start_date": data.get("start", timezone.localdate()),
            "due_date": data.get("due") or requirement.target_date,
            "summary": summary,
            "created_by_user_id": actor_id(request),
            "created_by_name_snapshot": actor_name(request),
            "updated_by_user_id": actor_id(request),
        }
        template_id = data.get("templateId")
        if template_id:
            template = ProjectTemplate.objects.select_for_update().filter(pk=template_id, is_active=True).first()
            if template is None:
                raise DomainError("项目模板不存在或已停用", code="TEMPLATE_NOT_FOUND", status_code=404)
        else:
            template = ProjectTemplate.objects.select_for_update().filter(
                project_type=project_type,
                is_active=True,
            ).order_by("-revision", "id").first()
        if template:
            project_data["template"] = template
            project_data["template_revision"] = template.revision
        project = DevelopmentProject.objects.create(**project_data)
        cls._set_products(project, [product_record_snapshot(project)] if project.product_source else [])
        project.refresh_from_db(fields=["start_date", "due_date"])
        cls._validate_schedule_dates(project)
        cls._ensure_owner_participant(project, request)
        cls.link_requirement(
            project=project,
            requirement=requirement,
            request=request,
            conversion=True,
        )
        if template:
            cls._clone_template(project, template, request)
        else:
            cls._create_stages(project, [{"stageKey": "planning", "name": "开发立项"}], request)
        cls._schedule_stages(project)
        cls._set_initial_first_stage_task_due(project)
        record_audit_change(
            request, object_type="project", object_id=project.pk, action="create",
            summary=project.name, after=project_snapshot(project),
        )
        return project

    @classmethod
    @transaction.atomic
    def convert_from_software_defect(cls, *, defect, data, request):
        default_product_id = defect.custom_scope_node_id if defect.product_scope_level == SoftwareDefect.SCOPE_CUSTOM_PRODUCT else None
        selected_product_id = data.get("customProductId", default_product_id)
        from ..software_defects.scopes import software_defect_matches_product

        product_snapshot = cls._prepare_product({
            "product_source": "custom" if selected_product_id else None,
            "custom_product_id": selected_product_id,
        })
        if selected_product_id and not software_defect_matches_product(defect, product_snapshot):
            raise DomainError(
                "所选产品不在软件需求归属范围内",
                code="SOFTWARE_DEFECT_CONVERSION_PRODUCT_SCOPE_MISMATCH",
                status_code=409,
            )
        project_type = data.get("projectType") or product_snapshot["product_name_snapshot"] or "产品开发"
        project_data = {
            "project_no": data.get("projectNo") or public_no("P"),
            "name": data.get("name") or defect.title,
            "project_type": project_type,
            "extension": project_extension_with_default_cycle(project_type, {
                "priority": data.get("priority") or defect.priority or "P2",
                **({"cycle": data["cycle"]} if "cycle" in data else {}),
            }),
            "customer_external_id": defect.customer_external_id,
            "customer_name_snapshot": defect.customer_name_snapshot,
            **product_snapshot,
            "owner_user_id": defect.owner_user_id,
            "owner_name_snapshot": data.get("owner", defect.owner_name_snapshot),
            "start_date": data.get("start", timezone.localdate()),
            "due_date": data.get("due") or defect.target_date,
            "summary": data.get("summary", defect.summary),
            "created_by_user_id": actor_id(request),
            "created_by_name_snapshot": actor_name(request),
            "updated_by_user_id": actor_id(request),
        }
        template_id = data.get("templateId")
        if template_id:
            template = ProjectTemplate.objects.select_for_update().filter(pk=template_id, is_active=True).first()
            if template is None:
                raise DomainError("项目模板不存在或已停用", code="TEMPLATE_NOT_FOUND", status_code=404)
        else:
            template = ProjectTemplate.objects.select_for_update().filter(
                project_type=project_type, is_active=True,
            ).order_by("-revision", "id").first()
        if template:
            project_data["template"] = template
            project_data["template_revision"] = template.revision
        project = DevelopmentProject.objects.create(**project_data)
        cls._set_products(project, [product_record_snapshot(project)] if project.product_source else [])
        project.refresh_from_db(fields=["start_date", "due_date"])
        cls._validate_schedule_dates(project)
        cls._ensure_owner_participant(project, request)
        cls.link_software_defect(
            project=project, defect=defect, request=request, conversion=True,
        )
        if template:
            cls._clone_template(project, template, request)
        else:
            cls._create_stages(project, [{"stageKey": "planning", "name": "开发立项"}], request)
        cls._schedule_stages(project)
        cls._set_initial_first_stage_task_due(project)
        record_audit_change(
            request,
            object_type="project",
            object_id=project.pk,
            action="create",
            summary=project.name,
            after=project_snapshot(project),
        )
        return project

    @classmethod
    @transaction.atomic
    def update(cls, *, project, data, request):
        project = (
            DevelopmentProject.objects.select_for_update(of=("self",))
            .select_related("custom_product__tree")
            .get(pk=project.pk)
        )
        cls._ensure_mutable(project)
        before = project_snapshot(project)
        requirement_ids = data.pop("requirementIds", None)
        software_defect_ids = data.pop("softwareDefectIds", None)
        data.pop("template_id", None)
        data.pop("stages", None)
        products = cls._prepare_products(data, project=project)
        prepare_business_person(data, request, project)
        if products is not None and {product_key(row) for row in products} != {product_key(row) for row in project_product_records(project)}:
            cls._ensure_existing_software_defects_match(project, products, software_defect_ids)
        data["updated_by_user_id"] = actor_id(request)
        for key, value in data.items():
            setattr(project, key, value)
        cls._validate_schedule_dates(project)
        project.save()
        cls._set_products(project, products)
        if "start_date" in data or "due_date" in data:
            cls._schedule_stages(project)
        cls._ensure_owner_participant(project, request)
        cls._set_requirements(project, requirement_ids, request)
        cls._set_software_defects(project, software_defect_ids, request)
        cls._sync_project_requirements(project, request)
        record_audit_change(
            request, object_type="project", object_id=project.pk, action="update",
            summary=project.name, before=before, after=project_snapshot(project),
        )
        return project

    @classmethod
    @project_mutation
    def set_paused(cls, *, project, paused, request):
        cls._ensure_mutable(project)
        before = project_snapshot(project)
        extension = dict(project.extension or {})
        if paused:
            if project.status != "暂停":
                extension["pausedStatus"] = project.status
                project.status = "暂停"
        elif project.status == "暂停":
            previous_status = extension.pop("pausedStatus", "")
            valid_statuses = {value for value, _label in DevelopmentProject.STATUS_CHOICES}
            if previous_status not in valid_statuses or previous_status == "暂停":
                current_stage = project.current_stage or project.stages.order_by("sequence_no", "id").first()
                previous_status = current_stage.name if current_stage and current_stage.name in valid_statuses else "开发立项"
            project.status = previous_status
        project.extension = extension
        project.updated_by_user_id = actor_id(request)
        project.save(update_fields=["status", "extension", "updated_by_user_id", "updated_at"])
        cls._sync_project_requirements(project, request)
        record_audit_change(
            request,
            object_type="project",
            object_id=project.pk,
            action="pause" if paused else "resume",
            summary=project.status,
            before=before,
            after=project_snapshot(project),
        )
        return project

    @classmethod
    @project_mutation
    def delete(cls, *, project, request):
        cls._ensure_mutable(project)
        before = project_snapshot(project)
        project.deleted_at = timezone.now()
        project.deleted_by_user_id = actor_id(request)
        project.updated_by_user_id = actor_id(request)
        project.save(update_fields=["deleted_at", "deleted_by_user_id", "updated_by_user_id", "updated_at"])
        cls._sync_project_requirements(project, request)
        record_audit_change(
            request, object_type="project", object_id=project.pk, action="delete",
            summary=project.name, before=before,
        )

    @classmethod
    @project_mutation
    def add_stages(cls, *, project, stages, request):
        cls._ensure_mutable(project)
        before = project_snapshot(project)
        created = cls._create_stages(project, stages, request)
        cls._schedule_stages(project)
        record_audit_change(
            request, object_type="project", object_id=project.pk, action="add_stages",
            summary=project.name, before=before, after=project_snapshot(project),
        )
        return created

    @classmethod
    @project_mutation
    def update_stage(cls, *, stage, data, request):
        cls._ensure_mutable(stage.project)
        if data.get("planned_due_date") is not None:
            cls._validate_manual_stage_due(stage.project, data["planned_due_date"])
        before = {
            **stage_snapshot(stage),
            "projectStatus": stage.project.status,
            "projectProgress": stage.project.progress,
        }
        fields = {"name", "status", "gate_status", "gate_note", "owner_user_id", "owner_name_snapshot", "planned_start_date", "planned_due_date", "actual_start_date", "actual_end_date"}
        prepare_business_person(data, request, stage)
        for field in fields:
            if field in data:
                setattr(stage, field, data[field])
        if "planned_due_date" in data:
            stage.planned_due_manual = True
        stage.save()
        if "planned_due_date" in data:
            cls._schedule_stages(stage.project)
        cls.recalculate_progress(stage.project, request=request)
        record_audit_change(
            request, object_type="stage", object_id=stage.pk, action="update",
            summary=stage.name, before=before,
            after={
                **stage_snapshot(stage),
                "projectStatus": stage.project.status,
                "projectProgress": stage.project.progress,
            },
        )
        return stage

    @staticmethod
    def _set_output_attachments(output, attachment_ids, request):
        if attachment_ids is None:
            return
        if len(set(attachment_ids)) != len(attachment_ids):
            raise DomainError("附件不能重复", code="INVALID_ATTACHMENT_LINK")
        queryset = scope_attachment_queryset(
            raw_request(request),
            Attachment.objects.filter(pk__in=attachment_ids, deleted_at__isnull=True),
        )
        attachments = {
            item.pk: item
            for item in queryset
        }
        if len(attachments) != len(attachment_ids):
            raise DomainError("附件不存在或已删除", code="INVALID_ATTACHMENT_LINK")
        current_links = StageOutputAttachment.objects.filter(stage_output=output)
        current_attachment_ids = set(current_links.values_list("attachment_id", flat=True))
        locked_attachments = AttachmentService.lock_for_link_changes(
            current_attachment_ids | set(attachment_ids),
            request=request,
        )
        if any(
            attachment_id not in locked_attachments
            or locked_attachments[attachment_id].deleted_at is not None
            for attachment_id in attachment_ids
        ):
            raise DomainError("附件不存在或已删除", code="INVALID_ATTACHMENT_LINK")
        AttachmentService.remove_links(current_links.exclude(attachment_id__in=attachment_ids))
        for index, attachment_id in enumerate(attachment_ids):
            StageOutputAttachment.objects.update_or_create(
                stage_output=output,
                attachment=locked_attachments[attachment_id],
                defaults={"sort_order": index},
            )

    @classmethod
    @project_mutation
    def add_output(cls, *, stage, data, request):
        cls._ensure_mutable(stage.project)
        attachment_ids = data.pop("attachmentIds", None)
        submitted = data.pop("submitted", False)
        next_order = stage.outputs.aggregate(value=Max("sort_order"))["value"]
        output = ProjectStageOutput.objects.create(project_stage=stage, sort_order=0 if next_order is None else next_order + 1, **data)
        if submitted:
            output.submitted_by_user_id = actor_id(request)
            output.submitted_at = timezone.now()
            output.save(update_fields=["submitted_by_user_id", "submitted_at", "updated_at"])
        cls._set_output_attachments(output, attachment_ids, request)
        record_audit_change(
            request, object_type="stage_output", object_id=output.pk, action="create",
            summary=output.name, after=output_snapshot(output),
        )
        return output

    @classmethod
    @project_mutation
    def update_output(cls, *, output, data, request):
        cls._ensure_mutable(output.project_stage.project)
        before = output_snapshot(output)
        attachment_ids = data.pop("attachmentIds", None)
        submitted = data.pop("submitted", None)
        if submitted:
            data["submitted_by_user_id"] = actor_id(request)
            data["submitted_at"] = timezone.now()
        for key, value in data.items():
            setattr(output, key, value)
        output.save()
        cls._set_output_attachments(output, attachment_ids, request)
        record_audit_change(
            request, object_type="stage_output", object_id=output.pk, action="update",
            summary=output.name, before=before, after=output_snapshot(output),
        )
        return output

    @classmethod
    @project_mutation
    def delete_output(cls, *, output, request):
        cls._ensure_mutable(output.project_stage.project)
        summary = output.name
        object_id = output.pk
        before = output_snapshot(output)
        output.delete()
        record_audit_change(
            request, object_type="stage_output", object_id=object_id, action="delete",
            summary=summary, before=before,
        )

    @classmethod
    @project_mutation
    def add_output_link(cls, *, output, data, request):
        cls._ensure_mutable(output.project_stage.project)
        before = output_snapshot(output)
        url = data["url"]
        if output.links.filter(url=url).exists():
            raise DomainError("该成果已存在相同链接", code="DUPLICATE_OUTPUT_LINK", status_code=409)
        highest_order = output.links.aggregate(value=Max("sort_order"))["value"]
        next_order = 0 if highest_order is None else highest_order + 1
        try:
            link = ProjectStageOutputLink.objects.create(
                stage_output=output,
                name=data.get("name", ""),
                url=url,
                sort_order=next_order,
            )
        except IntegrityError as error:
            raise DomainError(
                "该成果已存在相同链接",
                code="DUPLICATE_OUTPUT_LINK",
                status_code=409,
            ) from error
        record_audit_change(
            request,
            object_type="stage_output",
            object_id=output.pk,
            action="update",
            summary=output.name,
            before=before,
            after=output_snapshot(output),
        )
        return link

    @classmethod
    @project_mutation
    def update_output_link(cls, *, link, data, request):
        output = link.stage_output
        cls._ensure_mutable(output.project_stage.project)
        before = output_snapshot(output)
        url = data.get("url", link.url)
        if output.links.exclude(pk=link.pk).filter(url=url).exists():
            raise DomainError("该成果已存在相同链接", code="DUPLICATE_OUTPUT_LINK", status_code=409)
        link.name = data.get("name", link.name)
        link.url = url
        try:
            link.save(update_fields=["name", "url", "updated_at"])
        except IntegrityError as error:
            raise DomainError(
                "该成果已存在相同链接",
                code="DUPLICATE_OUTPUT_LINK",
                status_code=409,
            ) from error
        record_audit_change(
            request,
            object_type="stage_output",
            object_id=output.pk,
            action="update",
            summary=output.name,
            before=before,
            after=output_snapshot(output),
        )
        return link

    @classmethod
    @project_mutation
    def delete_output_link(cls, *, link, request):
        output = link.stage_output
        cls._ensure_mutable(output.project_stage.project)
        before = output_snapshot(output)
        link.delete()
        record_audit_change(
            request,
            object_type="stage_output",
            object_id=output.pk,
            action="update",
            summary=output.name,
            before=before,
            after=output_snapshot(output),
        )

    @classmethod
    def recalculate_progress(cls, project, *, request=None):
        stages = list(project.stages.all())
        if not stages:
            return
        completed = sum(stage.status == "已完成" for stage in stages)
        project.progress = round(completed * 100 / len(stages), 2)
        if completed == len(stages):
            project.status = "已完成"
        elif project.current_stage_id:
            project.status = project.current_stage.name if project.current_stage.name in {choice[0] for choice in DevelopmentProject.STATUS_CHOICES} else "开发立项"
        project.save(update_fields=["progress", "status", "updated_at"])
        if request is not None:
            cls._sync_project_requirements(project, request)

    @staticmethod
    def _validate_stage_completion(stage):
        if stage.tasks.filter(deleted_at__isnull=True).exclude(status__in=COMPLETED_STATUSES).exists():
            raise DomainError("当前阶段仍有未完成任务", code="STAGE_TASKS_NOT_COMPLETED", status_code=409)
        for output in stage.outputs.filter(is_required=True).prefetch_related(
            "attachment_links__attachment",
            "links",
        ):
            has_attachment = any(link.attachment.deleted_at is None for link in output.attachment_links.all())
            if output.submitted_at is None and not has_attachment and not output.links.exists():
                raise DomainError("当前阶段仍有未完成必填成果", code="STAGE_OUTPUTS_NOT_COMPLETED", status_code=409)

    @classmethod
    @project_mutation
    def transition(cls, *, project, action, target_stage_id=None, reason, request):
        cls._ensure_mutable(project)
        stages = list(project.stages.select_for_update().order_by("sequence_no", "id"))
        if not stages:
            raise DomainError("项目尚未配置阶段", code="PROJECT_HAS_NO_STAGES", status_code=409)
        current = project.current_stage or stages[0]
        index = stages.index(current)
        before = project_snapshot(project)
        if action == "advance":
            cls._validate_stage_completion(current)
            if current.gate_status != "通过":
                current.gate_status = "通过"
                current.save(update_fields=["gate_status", "updated_at"])
            current.status = "已完成"
            current.actual_end_date = timezone.localdate()
            current.save(update_fields=["status", "actual_end_date", "updated_at"])
            target = stages[index + 1] if index + 1 < len(stages) else None
            if target:
                target.status = "进行中"
                target.actual_start_date = timezone.localdate()
                target.save(update_fields=["status", "actual_start_date", "updated_at"])
                project.current_stage = target
            else:
                project.status = "已完成"
                project.current_stage = current
        else:
            if index == 0:
                raise DomainError("当前已经是第一个阶段", code="ALREADY_FIRST_STAGE", status_code=409)
            target = stages[index - 1]
            if target_stage_id is not None:
                target = next((stage for stage in stages if stage.pk == target_stage_id), None)
                if target is None:
                    raise DomainError("回退目标节点不属于当前项目", code="INVALID_ROLLBACK_TARGET", status_code=400)
                target_index = stages.index(target)
                if target_index >= index:
                    raise DomainError("回退目标必须位于当前节点之前", code="INVALID_ROLLBACK_TARGET", status_code=400)
            else:
                target_index = index - 1
            current.status = "未开始"
            current.actual_start_date = None
            current.save(update_fields=["status", "actual_start_date", "updated_at"])
            for stage in stages[target_index + 1:]:
                stage.status = "未开始"
                stage.gate_status = "未开始"
                stage.actual_start_date = None
                stage.actual_end_date = None
                stage.save(update_fields=["status", "gate_status", "actual_start_date", "actual_end_date", "updated_at"])
            target.status = "进行中"
            target.gate_status = "进行中"
            target.actual_start_date = target.actual_start_date or timezone.localdate()
            target.actual_end_date = None
            target.save(update_fields=["status", "gate_status", "actual_start_date", "actual_end_date", "updated_at"])
            project.current_stage = target
        project.updated_by_user_id = actor_id(request)
        project.save(update_fields=["current_stage", "status", "updated_by_user_id", "updated_at"])
        transition = ProjectStageTransition.objects.create(project=project, from_stage=current, to_stage=target, action=action, reason=reason, actual_date=timezone.localdate(), actor_user_id=actor_id(request), actor_name_snapshot=actor_name(request))
        cls.recalculate_progress(project, request=request)
        record_audit_change(
            request, object_type="project", object_id=project.pk, action=action,
            summary=project.status, before=before, after=project_snapshot(project),
        )
        return project, transition

    @classmethod
    @project_mutation
    def add_progress_log(cls, *, project, data, request):
        cls._ensure_mutable(project)
        stage = None
        if data.get("stageId"):
            stage = project.stages.filter(pk=data["stageId"]).first()
            if stage is None:
                raise DomainError("阶段不存在", code="STAGE_NOT_FOUND", status_code=404)
        log = ProjectProgressLog.objects.create(project=project, project_stage=stage, log_type=data.get("type", "进展"), title=data["title"], content=data.get("content", ""), actor_user_id=actor_id(request), actor_name_snapshot=actor_name(request))
        record_audit_change(
            request, object_type="project", object_id=project.pk, action="add_progress_log",
            object_label_snapshot=project.name,
            summary=log.title,
            after={
                "progressLog": {
                    "id": log.pk,
                    "type": log.log_type,
                    "title": log.title,
                    "content": log.content,
                    "stage": {"id": log.project_stage_id, "label": getattr(log.project_stage, "name", "")}
                    if log.project_stage_id else None,
                },
            },
        )
        return log
