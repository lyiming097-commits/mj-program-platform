from __future__ import annotations
from ..access.external_people import prepare_business_person

from django.db import transaction
from .archive_classification import archive_kind, classification_writer, reconcile_requirement
from django.utils import timezone

from .models import DevelopmentRequirement
from .lifecycle import lock_active_requirement
from ..attachments.models import Attachment, RequirementAttachment
from ..attachments.services import AttachmentService
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import requirement_snapshot
from ..shared.exceptions import DomainError
from ..access.permission_service import (
    request_has_permission,
    request_requirement_access,
    scope_attachment_queryset,
)
from ..shared.authentication import raw_request
from ..shared.services import actor_id, actor_name, public_no


class RequirementService:
    scope_fields = {
        "product_source",
        "product_scope_level",
        "product_archive_id",
        "custom_scope_node_id",
        "product_domain_name",
        "product_category_a_name",
        "product_category_b_name",
        "product_level_four_name",
    }

    @classmethod
    def _prepare_scope(cls, data, *, item=None, request=None):
        from ..catalogs.product_archive_client import validated_requirement_scope_snapshot
        from .scopes import SCOPE_PATH_FIELDS, requirement_scope_identity

        if item is not None and not (cls.scope_fields & set(data)):
            return False

        supplied_level = "product_scope_level" in data
        source = data.get(
            "product_source",
            item.product_source if item is not None else DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE,
        ) or DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE
        level = data.get(
            "product_scope_level",
            item.product_scope_level if item is not None else DevelopmentRequirement.SCOPE_PRODUCT,
        ) or DevelopmentRequirement.SCOPE_PRODUCT
        candidate = {
            "product_source": source,
            "product_scope_level": level,
            "product_archive_id": (
                data.get("product_archive_id")
                if "product_archive_id" in data
                else getattr(item, "product_archive_id", None)
            ),
            "product_domain_name": str(
                data.get("product_domain_name", getattr(item, "product_domain_name", "")) or ""
            ).strip(),
            "product_category_a_name": str(
                data.get("product_category_a_name", getattr(item, "product_category_a_name", "")) or ""
            ).strip(),
            "product_category_b_name": str(
                data.get("product_category_b_name", getattr(item, "product_category_b_name", "")) or ""
            ).strip(),
            "product_level_four_name": str(data.get("product_level_four_name", getattr(item, "product_level_four_name", "")) or "").strip(),
            "custom_scope_node_id": (
                data.get("custom_scope_node_id")
                if "custom_scope_node_id" in data
                else getattr(item, "custom_scope_node_id", None)
            ),
        }
        candidate_identity = (
            (source, level, candidate["custom_scope_node_id"])
            if source == DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM
            else ((source, level, candidate["product_archive_id"])
            if level == DevelopmentRequirement.SCOPE_PRODUCT
            else (
                source,
                level,
                *(candidate[field] for field in SCOPE_PATH_FIELDS.get(level, ())),
            ))
        )
        if item is not None:
            if candidate_identity == requirement_scope_identity(item):
                for field in cls.scope_fields:
                    data.pop(field, None)
                return False

        for field in cls.scope_fields:
            data.pop(field, None)
        if source == DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM:
            from ..catalogs.custom_product_service import custom_requirement_scope_snapshot

            if candidate["product_archive_id"]:
                raise DomainError(
                    "自定义产品树归属不能同时提交产品档案产品",
                    code="REQUIREMENT_PRODUCT_SOURCE_CONFLICT",
                )
            scope_snapshot = custom_requirement_scope_snapshot(
                candidate["custom_scope_node_id"],
                expected_product_type="hardware",
            )
            if supplied_level and candidate["product_scope_level"] != scope_snapshot["product_scope_level"]:
                raise DomainError(
                    "归属层级与自定义产品节点类型不一致",
                    code="CUSTOM_SCOPE_LEVEL_MISMATCH",
                )
            data.update(scope_snapshot, product_level_four_name="")
        else:
            if candidate["custom_scope_node_id"]:
                raise DomainError(
                    "产品档案归属不能同时提交自定义产品节点",
                    code="REQUIREMENT_PRODUCT_SOURCE_CONFLICT",
                )
            data.update(validated_requirement_scope_snapshot(
                candidate["product_scope_level"],
                product_archive_id=candidate["product_archive_id"],
                product_domain_name=candidate["product_domain_name"],
                product_category_a_name=candidate["product_category_a_name"],
                product_category_b_name=candidate["product_category_b_name"],
                product_level_four_name=candidate["product_level_four_name"],
            ))
            data["product_source"] = DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE
            data["custom_scope_node"] = None
        cls._ensure_scope_target_visible(data, request=request)
        return True

    @staticmethod
    def _ensure_scope_target_visible(scope, *, request):
        if request is None:
            return
        source_request = raw_request(request)
        if request_has_permission(source_request, "requirement.edit"):
            return
        if scope.get("product_source") == DevelopmentRequirement.PRODUCT_SOURCE_CUSTOM:
            # The custom product-tree GET API is shared by every business user.
            return

        from ..access.permission_service import get_request_catalog_product_ids

        allowed_ids = get_request_catalog_product_ids(source_request)
        if allowed_ids is None:
            return
        if scope.get("product_scope_level") == DevelopmentRequirement.SCOPE_PRODUCT:
            visible = int(scope.get("product_archive_id") or 0) in allowed_ids
        else:
            from ..catalogs.product_archive_client import ProductCatalogError, fetch_product_catalog

            try:
                catalog = fetch_product_catalog(
                    force_refresh=False,
                    allowed_product_ids=allowed_ids,
                )
            except ProductCatalogError as exc:
                raise DomainError(
                    str(exc), code="PRODUCT_ARCHIVE_UNAVAILABLE", status_code=503,
                ) from exc
            from .scopes import SCOPE_PATH_FIELDS
            fields = SCOPE_PATH_FIELDS[scope["product_scope_level"]]
            visible = any(all(
                str(product.get({
                    "product_domain_name": "productDomain",
                    "product_category_a_name": "categoryA",
                    "product_category_b_name": "categoryB",
                    "product_level_four_name": "levelFour",
                }[field]) or "").strip() == str(scope.get(field) or "").strip()
                for field in fields
            ) for product in catalog.get("items", []))
        if not visible:
            raise DomainError(
                "只能选择当前业务范围内可见的产品归属",
                code="REQUIREMENT_PRODUCT_SCOPE_FORBIDDEN",
                status_code=403,
            )

    @staticmethod
    def queryset(filters=None, *, include_rejected=False, product_context=None):
        filters = filters or {}
        if "status" in filters:
            raise DomainError(
                "硬件需求已使用 stage 查询参数，status 不再受支持",
                code="UNSUPPORTED_REQUIREMENT_STATUS_FILTER",
            )
        requested_stage = filters.get("stage")
        valid_stages = {value for value, _label in DevelopmentRequirement.STAGE_CHOICES}
        if requested_stage and requested_stage not in valid_stages:
            raise DomainError("硬件需求阶段无效", code="INVALID_REQUIREMENT_STAGE")
        queryset = DevelopmentRequirement.objects.filter(deleted_at__isnull=True).select_related(
            "custom_scope_node__tree",
            "origin",
        ).prefetch_related(
            "project_links__project",
        )
        if not include_rejected:
            queryset = queryset.exclude(stage=DevelopmentRequirement.STAGE_REJECTED)
        if requested_stage:
            queryset = queryset.filter(stage=requested_stage)
        if filters.get("priority"):
            queryset = queryset.filter(priority=filters["priority"])
        if filters.get("ownerUserId"):
            queryset = queryset.filter(owner_user_id=filters["ownerUserId"])
        if filters.get("productSource"):
            queryset = queryset.filter(product_source=filters["productSource"])
        if filters.get("customTreeId"):
            queryset = queryset.filter(custom_scope_node__tree_id=filters["customTreeId"])
        if filters.get("customScopeNodeId"):
            queryset = queryset.filter(custom_scope_node_id=filters["customScopeNodeId"])
        if filters.get("productArchiveId"):
            queryset = queryset.filter(product_archive_id=filters["productArchiveId"])
        from ..catalogs.archive_ownership import archive_ownership, PATH_FILTERS
        ownership = None
        if filters.get("search") or filters.get("levelFour") or any(filters.get(key) for key in PATH_FILTERS):
            ownership = archive_ownership(product_context)
            queryset = queryset.filter(ownership.path_query(filters, include_fourth=True))
        if filters.get("search"):
            from django.db.models import Q

            value = filters["search"]
            queryset = queryset.filter(
                Q(requirement_no__icontains=value)
                | Q(title__icontains=value)
                | ownership.search_query(value, include_fourth=True)
                | Q(custom_scope_node__name__icontains=value)
                | Q(custom_scope_node__internal_code__icontains=value)
                | Q(source__icontains=value)
                | Q(created_by_name_snapshot__icontains=value)
                | Q(created_by_user_id__icontains=value)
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
        current_links = RequirementAttachment.objects.filter(requirement=item)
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
            RequirementAttachment.objects.update_or_create(
                requirement=item,
                attachment=locked_attachments[attachment_id],
                defaults={"sort_order": index},
            )

    @staticmethod
    def _ensure_pending_requirement_ready(item):
        missing = []
        if item.source not in DevelopmentRequirement.REQUIREMENT_TYPE_CHOICES:
            missing.append("硬件需求类型")
        if item.priority not in {value for value, _label in DevelopmentRequirement.PRIORITY_CHOICES}:
            missing.append("优先级")
        if missing:
            raise DomainError(
                f"硬件需求进入排期流程前请补充：{'、'.join(missing)}",
                code="REQUIREMENT_PENDING_FIELDS_REQUIRED",
                status_code=409,
            )

    @classmethod
    @transaction.atomic
    @classification_writer
    def create(cls, *, data, request):
        attachment_ids = data.pop("attachmentIds", None)
        cls._prepare_scope(data, request=request)
        if data.get("product_source", "archive") == "archive" and archive_kind(data) == "software":
            from ..software_defects.models import SoftwareDefect
            from ..software_defects.services import SoftwareDefectService

            software_fields = {field.name for field in SoftwareDefect._meta.fields}
            software_data = {key: value for key, value in data.items() if key in software_fields}
            software_data["defect_type"] = data["source"]
            software_data["attachmentIds"] = attachment_ids
            return SoftwareDefectService.create(data=software_data, request=request)
        data.setdefault("requirement_no", public_no("R"))
        data.setdefault("created_date", timezone.localdate())
        data["stage"] = DevelopmentRequirement.STAGE_UNSCHEDULED
        if not request_has_permission(raw_request(request), "requirement.edit"):
            data["owner_user_id"] = actor_id(request)
            data["owner_name_snapshot"] = actor_name(request)
        data["created_by_user_id"] = actor_id(request)
        data["created_by_name_snapshot"] = actor_name(request)
        data["updated_by_user_id"] = actor_id(request)
        prepare_business_person(data, request)
        item = DevelopmentRequirement.objects.create(**data)
        cls._attachments(item, attachment_ids, request)
        record_audit_change(
            request, object_type="requirement", object_id=item.pk, action="create",
            summary=item.title, after=requirement_snapshot(item),
        )
        return item

    @classmethod
    @transaction.atomic
    @classification_writer
    def update(cls, *, item, data, request):
        item = lock_active_requirement(item)
        before = requirement_snapshot(item)
        attachment_ids = data.pop("attachmentIds", None)
        cls._prepare_scope(data, item=item, request=request)
        prepare_business_person(data, request, item)
        data["updated_by_user_id"] = actor_id(request)
        for key, value in data.items():
            setattr(item, key, value)
        item.save()
        cls._attachments(item, attachment_ids, request)
        record_audit_change(
            request, object_type="requirement", object_id=item.pk, action="update",
            summary=item.title, before=before, after=requirement_snapshot(item),
        )
        return item

    @classmethod
    @transaction.atomic
    @classification_writer
    def delete(cls, *, item, request):
        item = lock_active_requirement(item)
        before = requirement_snapshot(item)
        item.deleted_at = timezone.now()
        item.deleted_by_user_id = actor_id(request)
        item.updated_by_user_id = actor_id(request)
        item.save(update_fields=["deleted_at", "deleted_by_user_id", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request, object_type="requirement", object_id=item.pk, action="delete",
            summary=item.title, before=before,
        )

    @classmethod
    def _transition_locked(cls, *, item, data, request):
        if (
            item.stage == DevelopmentRequirement.STAGE_PENDING_REVIEW
            and getattr(item, "origin", None) is not None
            and item.origin.origin_app == "maijie-mall"
        ):
            raise DomainError(
                "商城待审核硬件需求请使用审核接口",
                code="MALL_REQUIREMENT_REVIEW_REQUIRED",
                status_code=409,
            )
        if item.project_links.filter(
            project__deleted_at__isnull=True,
            is_conversion=True,
        ).exists():
            raise DomainError(
                "硬件需求阶段由正式承接项目维护，不能人工修改",
                code="REQUIREMENT_STAGE_PROJECT_CONTROLLED",
                status_code=409,
            )
        manually_transitionable = {
            DevelopmentRequirement.STAGE_UNSCHEDULED,
            DevelopmentRequirement.STAGE_DISCUSSION,
            DevelopmentRequirement.STAGE_SCHEDULED,
        }
        target_stage = data["stage"]
        if (
            item.stage not in {*manually_transitionable, DevelopmentRequirement.STAGE_PENDING_REVIEW}
            or target_stage not in manually_transitionable
            or (
                item.stage == DevelopmentRequirement.STAGE_PENDING_REVIEW
                and target_stage == DevelopmentRequirement.STAGE_DISCUSSION
            )
        ):
            raise DomainError(
                "当前硬件需求阶段不支持人工流转",
                code="INVALID_REQUIREMENT_STAGE_TRANSITION",
                status_code=409,
            )
        if item.stage == DevelopmentRequirement.STAGE_PENDING_REVIEW or (
            target_stage == DevelopmentRequirement.STAGE_SCHEDULED
            and getattr(getattr(item, "origin", None), "origin_app", None) == "maijie-mall"
        ):
            cls._ensure_pending_requirement_ready(item)
        before = requirement_snapshot(item)
        update_fields = []
        if item.stage != target_stage:
            item.stage = target_stage
            update_fields.append("stage")
        if "score" in data:
            score = data["score"]
            if item.score != score:
                item.score = score
                update_fields.append("score")
        if update_fields:
            item.updated_by_user_id = actor_id(request)
            item.save(update_fields=[*update_fields, "updated_by_user_id", "updated_at"])
            record_audit_change(
                request, object_type="requirement", object_id=item.pk, action="transition",
                summary=item.stage, before=before, after=requirement_snapshot(item),
            )
        return reconcile_requirement(item, request)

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
        if request_requirement_access(raw_request(request), item) not in {"manage", "content"}:
            raise DomainError(
                "无权直接处理该硬件需求",
                code="REQUIREMENT_DIRECT_PROCESS_FORBIDDEN",
                status_code=403,
            )
        if item.project_links.filter(
            project__deleted_at__isnull=True,
            is_conversion=True,
        ).exists():
            raise DomainError(
                "硬件需求阶段由正式承接项目维护，不能人工修改",
                code="REQUIREMENT_STAGE_PROJECT_CONTROLLED",
                status_code=409,
            )
        target_stage = data["stage"]
        if item.stage == target_stage:
            return item
        before = requirement_snapshot(item)
        item.stage = target_stage
        item.updated_by_user_id = actor_id(request)
        item.save(update_fields=["stage", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request,
            object_type="requirement",
            object_id=item.pk,
            action="transition",
            summary=target_stage,
            before=before,
            after=requirement_snapshot(item),
        )
        return reconcile_requirement(item, request)

    @classmethod
    @transaction.atomic
    @classification_writer
    def bulk_update(cls, *, requirement_ids, stage_requirement_ids=None, data, request):
        locked_items = list(
            DevelopmentRequirement.objects.select_for_update()
            .filter(pk__in=requirement_ids, deleted_at__isnull=True)
            .order_by("pk")
        )
        if len(locked_items) != len(requirement_ids):
            raise DomainError(
                "硬件需求数据已发生变化，请刷新后重试",
                code="REQUIREMENT_BULK_SCOPE_CHANGED",
                status_code=409,
            )

        if "priority" in data:
            updated_by_id = actor_id(request)
            priority = data["priority"]
            for item in locked_items:
                if item.priority == priority:
                    continue
                before = requirement_snapshot(item)
                item.priority = priority
                item.updated_by_user_id = updated_by_id
                item.save(update_fields=["priority", "updated_by_user_id", "updated_at"])
                record_audit_change(
                    request,
                    object_type="requirement",
                    object_id=item.pk,
                    action="update",
                    summary=item.title,
                    before=before,
                    after=requirement_snapshot(item),
                )

        if "stage" in data:
            stage_ids = set(
                requirement_ids if stage_requirement_ids is None else stage_requirement_ids
            )
            for item in locked_items:
                if item.pk in stage_ids:
                    converted = cls._transition_locked(
                        item=item,
                        data={"stage": data["stage"]},
                        request=request,
                    )
                    item._classified_result = converted

        by_id = {item.pk: item for item in locked_items}
        return [getattr(by_id[requirement_id], "_classified_result", by_id[requirement_id]) for requirement_id in requirement_ids]

    @classmethod
    @transaction.atomic
    @classification_writer
    def review(cls, *, item, data, request, _classify=True):
        item = lock_active_requirement(item)
        from .development_periods import validate_development_period
        from .models import RequirementOrigin

        origin = getattr(item, "origin", None)
        if origin is None or origin.origin_app != RequirementOrigin.ORIGIN_MAIJIE_MALL:
            raise DomainError("仅商城来源硬件需求支持审核", code="MALL_REQUIREMENT_ORIGIN_REQUIRED", status_code=409)
        if item.stage != DevelopmentRequirement.STAGE_PENDING_REVIEW or item.deleted_at is not None:
            raise DomainError("该硬件需求已不在待审核阶段", code="MALL_REQUIREMENT_ALREADY_REVIEWED", status_code=409)
        if item.project_links.filter(project__deleted_at__isnull=True, is_conversion=True).exists():
            raise DomainError("该硬件需求已由项目承接", code="REQUIREMENT_STAGE_PROJECT_CONTROLLED", status_code=409)

        before = requirement_snapshot(item)
        if data["decision"] == "reject":
            item.rejection_reason = data["reason"]
            item.stage = DevelopmentRequirement.STAGE_REJECTED
            summary = "驳回硬件需求"
        else:
            try:
                validate_development_period(data, original_period=(item.development_year, item.development_month))
            except ValueError as error:
                raise DomainError(str(error), code="INVALID_REQUIREMENT_DEVELOPMENT_PERIOD") from error
            cls._prepare_scope(data, item=item, request=request)
            prepare_business_person(data, request, item)
            approval_mode = data.get("approval_mode")
            fields = set(data) - {"decision", "approval_mode"}
            for field in fields:
                setattr(item, field, data[field])
            if not item.title.strip():
                raise DomainError("请填写硬件需求名称", code="REQUIREMENT_TITLE_REQUIRED")
            if approval_mode != "approveOnly":
                cls._ensure_pending_requirement_ready(item)
            item.stage = (
                DevelopmentRequirement.STAGE_SCHEDULED
                if approval_mode == "schedule"
                else DevelopmentRequirement.STAGE_UNSCHEDULED
            )
            summary = "通过硬件需求并加入排期" if approval_mode == "schedule" else "通过硬件需求"
        item.updated_by_user_id = actor_id(request)
        item.save(update_fields=[
            *(fields if data["decision"] == "approve" else ("rejection_reason",)),
            "stage", "updated_by_user_id", "updated_at",
        ])
        record_audit_change(
            request, object_type="requirement", object_id=item.pk, action="review",
            summary=summary, before=before, after=requirement_snapshot(item),
        )
        item.origin.__class__.objects.filter(pk=item.origin.pk).update(review_result_preserved=False, preserved_review_result=None)
        return reconcile_requirement(item, request) if _classify and data["decision"] == "approve" else item

    @classmethod
    @transaction.atomic
    def convert(cls, *, item, data, request):
        item = lock_active_requirement(item)
        before = requirement_snapshot(item)
        if item.project_links.filter(
            project__deleted_at__isnull=True,
            is_conversion=True,
        ).exists():
            raise DomainError("该硬件需求已经转为项目", code="REQUIREMENT_ALREADY_CONVERTED", status_code=409)
        if item.stage != DevelopmentRequirement.STAGE_SCHEDULED:
            raise DomainError("硬件需求加入排期后才可转为项目", code="REQUIREMENT_NOT_SCHEDULED", status_code=409)
        from ..projects.models import DevelopmentProject
        from ..projects.services import ProjectService

        if data.get("transferMode") == "existing":
            project = DevelopmentProject.objects.filter(
                pk=data.get("existingProjectId"),
                deleted_at__isnull=True,
            ).first()
            if project is None:
                raise DomainError("关联项目不存在或已删除", code="PROJECT_NOT_FOUND", status_code=404)
            ProjectService.link_requirement(
                project=project,
                requirement=item,
                request=request,
                conversion=True,
            )
        else:
            project = ProjectService.convert_from_requirement(requirement=item, data=data, request=request)
        record_audit_change(
            request, object_type="requirement", object_id=item.pk, action="convert",
            summary=project.project_no, before=before, after=requirement_snapshot(item),
        )
        return project
