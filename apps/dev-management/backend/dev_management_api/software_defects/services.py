from __future__ import annotations
from ..access.external_people import prepare_business_person

from django.db import transaction
from ..requirements.archive_classification import archive_kind, classification_writer
from django.db.models import Q
from django.utils import timezone

from .models import SoftwareDefect
from ..requirements.lifecycle import lock_active_requirement
from ..access.permission_service import (
    request_has_permission,
    request_software_defect_access,
    scope_attachment_queryset,
)
from ..attachments.models import Attachment, SoftwareDefectAttachment
from ..attachments.services import AttachmentService
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import software_defect_snapshot
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError
from ..shared.services import actor_id, actor_name, public_no


class SoftwareDefectService:
    @staticmethod
    def _prepare_scope(data, *, item=None, request=None):
        from ..requirements.models import DevelopmentRequirement
        from ..requirements.services import RequirementService

        supplied_source = data.pop("product_source", None)
        source = supplied_source or (item.product_source if item is not None else SoftwareDefect.PRODUCT_SOURCE_CUSTOM)
        supplied_id = data.pop("custom_scope_node_id", None)
        supplied_archive_id = data.pop("product_archive_id", None)
        supplied_level = data.pop("product_scope_level", None)
        supplied_domain = data.pop("product_domain_name", None)
        supplied_category_a = data.pop("product_category_a_name", None)
        supplied_category_b = data.pop("product_category_b_name", None)
        if item is not None:
            if source != item.product_source:
                raise DomainError(
                    "软件需求产品来源创建后不能修改",
                    code="SOFTWARE_DEFECT_PRODUCT_SCOPE_IMMUTABLE",
                    status_code=409,
                )
            # A concrete product's directory is descriptive, not its identity.
            # Old clients may echo the pre-move path; do not reject or save it.
            same_archive_product = (
                source == "archive" and item.product_scope_level == "product"
                and (supplied_level is None or supplied_level == "product")
                and (supplied_archive_id is None or int(supplied_archive_id) == item.product_archive_id)
                and supplied_id is None
            )
            if same_archive_product:
                return
            changed = (
                supplied_id is not None and int(supplied_id) != int(item.custom_scope_node_id or 0)
                or supplied_archive_id is not None and int(supplied_archive_id) != int(item.product_archive_id or 0)
                or supplied_level is not None and supplied_level != item.product_scope_level
                or supplied_domain is not None and supplied_domain != item.product_domain_name
                or supplied_category_a is not None and supplied_category_a != item.product_category_a_name
                or supplied_category_b is not None and supplied_category_b != item.product_category_b_name
            )
            if changed:
                raise DomainError(
                    "软件需求产品归属创建后不能修改",
                    code="SOFTWARE_DEFECT_PRODUCT_SCOPE_IMMUTABLE",
                    status_code=409,
                )
            return
        if source == SoftwareDefect.PRODUCT_SOURCE_ARCHIVE:
            scope_data = {
                "product_source": source,
                "product_scope_level": supplied_level or DevelopmentRequirement.SCOPE_PRODUCT,
                "product_archive_id": supplied_archive_id,
                "product_domain_name": supplied_domain or "",
                "product_category_a_name": supplied_category_a or "",
                "product_category_b_name": supplied_category_b or "",
                "custom_scope_node_id": None,
            }
            # Resolve the archive identity before checking saved associations.
            RequirementService._prepare_scope(scope_data, request=request)
            if archive_kind(scope_data) != "software":
                raise DomainError(
                    "该产品档案范围尚未被软件产品关联，请重新选择",
                    code="SOFTWARE_DEFECT_ARCHIVE_SCOPE_INVALID",
                    status_code=409,
                )
            scope_data.pop("product_level_four_name", None)
            data.update(scope_data)
            data["custom_scope_node"] = None
            return

        if source != SoftwareDefect.PRODUCT_SOURCE_CUSTOM or supplied_archive_id:
            raise DomainError("软件需求产品来源无效", code="SOFTWARE_DEFECT_PRODUCT_SOURCE_INVALID")
        from ..catalogs.custom_product_service import custom_requirement_scope_snapshot

        snapshot = custom_requirement_scope_snapshot(supplied_id, expected_product_type="software")
        if supplied_level and supplied_level != snapshot["product_scope_level"]:
            raise DomainError("软件需求归属层级与目录节点不一致", code="CUSTOM_SCOPE_LEVEL_MISMATCH")
        data.update(snapshot)
        data["product_source"] = SoftwareDefect.PRODUCT_SOURCE_CUSTOM

    @staticmethod
    def queryset(filters=None, *, product_context=None):
        filters = filters or {}
        requested_stage = filters.get("stage")
        valid_stages = {value for value, _label in SoftwareDefect.STAGE_CHOICES}
        if requested_stage and requested_stage not in valid_stages:
            raise DomainError("软件需求阶段无效", code="INVALID_SOFTWARE_DEFECT_STAGE")
        queryset = SoftwareDefect.objects.filter(deleted_at__isnull=True).select_related(
            "custom_scope_node__tree",
            "logical_identity__hardware__origin",
        ).prefetch_related("project_links__project")
        if filters.get("productSource"):
            queryset = queryset.filter(product_source=filters["productSource"])
        if requested_stage:
            queryset = queryset.filter(stage=requested_stage)
        if filters.get("priority"):
            queryset = queryset.filter(priority=filters["priority"])
        if filters.get("ownerUserId"):
            queryset = queryset.filter(owner_user_id=filters["ownerUserId"])
        if filters.get("defectType"):
            queryset = queryset.filter(defect_type=filters["defectType"])
        if filters.get("customTreeId"):
            queryset = queryset.filter(custom_scope_node__tree_id=filters["customTreeId"])
        if filters.get("customScopeNodeId"):
            queryset = queryset.filter(custom_scope_node_id=filters["customScopeNodeId"])
        if filters.get("productScopeLevel"):
            queryset = queryset.filter(product_scope_level=filters["productScopeLevel"])
        if filters.get("productArchiveId"):
            queryset = queryset.filter(product_archive_id=filters["productArchiveId"])
        from ..catalogs.archive_ownership import archive_ownership, PATH_FILTERS
        ownership = None
        if filters.get("search") or any(filters.get(key) for key in PATH_FILTERS):
            ownership = archive_ownership(product_context)
            queryset = queryset.filter(ownership.path_query(filters))
        if filters.get("search"):
            value = filters["search"]
            queryset = queryset.filter(
                Q(defect_no__icontains=value)
                | Q(title__icontains=value)
                | Q(custom_scope_node__name__icontains=value)
                | Q(custom_scope_node__internal_code__icontains=value)
                | ownership.search_query(value)
                | Q(defect_type__icontains=value)
                | Q(created_by_name_snapshot__icontains=value)
                | Q(created_by_user_id__icontains=value)
                | Q(owner_name_snapshot__icontains=value)
            )
        return queryset.order_by("-created_at", "-id")

    @staticmethod
    def _attachments(item, attachment_ids, request):
        if attachment_ids is None:
            return
        if len(set(attachment_ids)) != len(attachment_ids):
            raise DomainError("附件不能重复", code="INVALID_ATTACHMENT_LINK")
        queryset = scope_attachment_queryset(
            raw_request(request),
            Attachment.objects.filter(pk__in=attachment_ids, deleted_at__isnull=True),
        )
        attachments = {attachment.pk: attachment for attachment in queryset}
        if len(attachments) != len(attachment_ids):
            raise DomainError("附件不存在或已删除", code="INVALID_ATTACHMENT_LINK")
        current_links = SoftwareDefectAttachment.objects.filter(software_defect=item)
        current_ids = set(current_links.values_list("attachment_id", flat=True))
        locked = AttachmentService.lock_for_link_changes(current_ids | set(attachment_ids), request=request)
        if any(
            attachment_id not in locked or locked[attachment_id].deleted_at is not None
            for attachment_id in attachment_ids
        ):
            raise DomainError("附件不存在或已删除", code="INVALID_ATTACHMENT_LINK")
        AttachmentService.remove_links(current_links.exclude(attachment_id__in=attachment_ids))
        for index, attachment_id in enumerate(attachment_ids):
            SoftwareDefectAttachment.objects.update_or_create(
                software_defect=item,
                attachment=locked[attachment_id],
                defaults={"sort_order": index},
            )

    @classmethod
    @transaction.atomic
    @classification_writer
    def create(cls, *, data, request):
        attachment_ids = data.pop("attachmentIds", None)
        cls._prepare_scope(data, request=request)
        data.setdefault("defect_no", public_no("D"))
        data.setdefault("created_date", timezone.localdate())
        data["stage"] = SoftwareDefect.STAGE_UNSCHEDULED
        if not request_has_permission(raw_request(request), "requirement.edit"):
            data["owner_user_id"] = actor_id(request)
            data["owner_name_snapshot"] = actor_name(request)
        data["created_by_user_id"] = actor_id(request)
        data["created_by_name_snapshot"] = actor_name(request)
        data["updated_by_user_id"] = actor_id(request)
        prepare_business_person(data, request)
        item = SoftwareDefect.objects.create(**data)
        from ..requirements.models import RequirementIdentity
        RequirementIdentity.objects.create(software=item, active_kind="software")
        cls._attachments(item, attachment_ids, request)
        record_audit_change(
            request,
            object_type="software_defect",
            object_id=item.pk,
            action="create",
            summary=item.title,
            after=software_defect_snapshot(item),
        )
        return item

    @classmethod
    @transaction.atomic
    @classification_writer
    def update(cls, *, item, data, request):
        item = lock_active_requirement(item)
        before = software_defect_snapshot(item)
        attachment_ids = data.pop("attachmentIds", None)
        cls._prepare_scope(data, item=item, request=request)
        prepare_business_person(data, request, item)
        data["updated_by_user_id"] = actor_id(request)
        for key, value in data.items():
            setattr(item, key, value)
        item.save()
        cls._attachments(item, attachment_ids, request)
        record_audit_change(
            request,
            object_type="software_defect",
            object_id=item.pk,
            action="update",
            summary=item.title,
            before=before,
            after=software_defect_snapshot(item),
        )
        return item

    @classmethod
    @transaction.atomic
    @classification_writer
    def delete(cls, *, item, request):
        item = lock_active_requirement(item)
        before = software_defect_snapshot(item)
        item.deleted_at = timezone.now()
        item.deleted_by_user_id = actor_id(request)
        item.updated_by_user_id = actor_id(request)
        item.save(update_fields=["deleted_at", "deleted_by_user_id", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request,
            object_type="software_defect",
            object_id=item.pk,
            action="delete",
            summary=item.title,
            before=before,
        )

    @classmethod
    def _transition_locked(cls, *, item, data, request):
        if item.project_links.filter(
            project__deleted_at__isnull=True,
            is_conversion=True,
        ).exists():
            raise DomainError(
                "软件需求阶段由正式承接项目维护，不能人工修改",
                code="SOFTWARE_DEFECT_STAGE_PROJECT_CONTROLLED",
                status_code=409,
            )
        target_stage = data["stage"]
        manually_transitionable = {
            SoftwareDefect.STAGE_UNSCHEDULED,
            SoftwareDefect.STAGE_SCHEDULED,
            SoftwareDefect.STAGE_DISCUSSION,
        }
        if item.stage not in manually_transitionable or target_stage not in manually_transitionable:
            raise DomainError(
                "当前软件需求阶段不支持人工流转",
                code="INVALID_SOFTWARE_DEFECT_STAGE_TRANSITION",
                status_code=409,
            )
        before = software_defect_snapshot(item)
        update_fields = []
        if item.stage != target_stage:
            item.stage = target_stage
            update_fields.append("stage")
        if "score" in data and item.score != data["score"]:
            item.score = data["score"]
            update_fields.append("score")
        if update_fields:
            item.updated_by_user_id = actor_id(request)
            item.save(update_fields=[*update_fields, "updated_by_user_id", "updated_at"])
            record_audit_change(
                request,
                object_type="software_defect",
                object_id=item.pk,
                action="transition",
                summary=item.stage,
                before=before,
                after=software_defect_snapshot(item),
            )
        return item

    @classmethod
    @transaction.atomic
    @classification_writer
    def transition(cls, *, item, data, request):
        item = lock_active_requirement(item)
        return cls._transition_locked(item=item, data=data, request=request)

    @classmethod
    @transaction.atomic
    @classification_writer
    def direct_process(cls, *, item, data, request):
        item = lock_active_requirement(item)
        if request_software_defect_access(raw_request(request), item) not in {"manage", "content"}:
            raise DomainError(
                "无权直接处理该软件需求",
                code="SOFTWARE_DEFECT_DIRECT_PROCESS_FORBIDDEN",
                status_code=403,
            )
        if item.project_links.filter(
            project__deleted_at__isnull=True,
            is_conversion=True,
        ).exists():
            raise DomainError(
                "软件需求阶段由正式承接项目维护，不能人工修改",
                code="SOFTWARE_DEFECT_STAGE_PROJECT_CONTROLLED",
                status_code=409,
            )
        target_stage = data["stage"]
        if item.stage == target_stage:
            return item
        before = software_defect_snapshot(item)
        item.stage = target_stage
        item.updated_by_user_id = actor_id(request)
        item.save(update_fields=["stage", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request,
            object_type="software_defect",
            object_id=item.pk,
            action="transition",
            summary=target_stage,
            before=before,
            after=software_defect_snapshot(item),
        )
        return item

    @classmethod
    @transaction.atomic
    @classification_writer
    def bulk_update(
        cls,
        *,
        software_defect_ids,
        stage_software_defect_ids=None,
        data,
        request,
    ):
        locked_items = list(
            SoftwareDefect.objects.select_for_update()
            .filter(pk__in=software_defect_ids, deleted_at__isnull=True)
            .order_by("pk")
        )
        if len(locked_items) != len(software_defect_ids):
            raise DomainError(
                "软件需求数据已发生变化，请刷新后重试",
                code="SOFTWARE_DEFECT_BULK_SCOPE_CHANGED",
                status_code=409,
            )

        if "priority" in data:
            updated_by_id = actor_id(request)
            priority = data["priority"]
            for item in locked_items:
                if item.priority == priority:
                    continue
                before = software_defect_snapshot(item)
                item.priority = priority
                item.updated_by_user_id = updated_by_id
                item.save(update_fields=["priority", "updated_by_user_id", "updated_at"])
                record_audit_change(
                    request,
                    object_type="software_defect",
                    object_id=item.pk,
                    action="update",
                    summary=item.title,
                    before=before,
                    after=software_defect_snapshot(item),
                )

        if "stage" in data:
            stage_ids = set(
                software_defect_ids
                if stage_software_defect_ids is None
                else stage_software_defect_ids
            )
            for item in locked_items:
                if item.pk in stage_ids:
                    cls._transition_locked(
                        item=item,
                        data={"stage": data["stage"]},
                        request=request,
                    )

        by_id = {item.pk: item for item in locked_items}
        return [by_id[software_defect_id] for software_defect_id in software_defect_ids]

    @classmethod
    @transaction.atomic
    def convert(cls, *, item, data, request):
        item = lock_active_requirement(item)
        before = software_defect_snapshot(item)
        if item.project_links.filter(
            project__deleted_at__isnull=True,
            is_conversion=True,
        ).exists():
            raise DomainError(
                "该软件需求已经转为项目",
                code="SOFTWARE_DEFECT_ALREADY_CONVERTED",
                status_code=409,
            )
        if item.stage != SoftwareDefect.STAGE_SCHEDULED:
            raise DomainError(
                "软件需求加入排期后才可转为项目",
                code="SOFTWARE_DEFECT_NOT_SCHEDULED",
                status_code=409,
            )
        from ..projects.models import DevelopmentProject
        from ..projects.services import ProjectService
        from .scopes import software_defect_matches_product

        if data.get("transferMode") == "existing":
            project = DevelopmentProject.objects.filter(
                pk=data.get("existingProjectId"), deleted_at__isnull=True,
            ).first()
            if project is None:
                raise DomainError("关联项目不存在或已删除", code="PROJECT_NOT_FOUND", status_code=404)
            if not software_defect_matches_product(item, project, allow_unassigned=True):
                raise DomainError(
                    "只能选择软件需求归属范围内的项目",
                    code="SOFTWARE_DEFECT_PROJECT_SCOPE_MISMATCH",
                    status_code=409,
                )
            ProjectService.link_software_defect(
                project=project, defect=item, request=request, conversion=True,
            )
        else:
            project = ProjectService.convert_from_software_defect(
                defect=item, data=data, request=request,
            )
        record_audit_change(
            request,
            object_type="software_defect",
            object_id=item.pk,
            action="convert",
            summary=project.project_no,
            before=before,
            after=software_defect_snapshot(item),
        )
        return project
