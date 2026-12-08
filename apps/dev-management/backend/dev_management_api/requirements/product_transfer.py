"""Explicit, transactional reassignment of a logical requirement's product."""
import hashlib
import json

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import DevelopmentRequirement, RequirementIdentity, RequirementOrigin
from .review_results import current_review_result
from ..software_defects.models import SoftwareDefect
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import requirement_snapshot, software_defect_snapshot
from ..shared.services import actor_id


class ChangeProductSerializer(serializers.Serializer):
    productSource = serializers.ChoiceField(choices=("archive", "custom"), source="product_source")
    productScopeLevel = serializers.ChoiceField(choices=DevelopmentRequirement.PRODUCT_SCOPE_CHOICES, source="product_scope_level", required=False)
    productArchiveId = serializers.IntegerField(min_value=1, allow_null=True, source="product_archive_id", required=False)
    customScopeNodeId = serializers.IntegerField(min_value=1, allow_null=True, source="custom_scope_node_id", required=False)
    productDomain = serializers.CharField(source="product_domain_name", required=False, allow_blank=True)
    productCategoryA = serializers.CharField(source="product_category_a_name", required=False, allow_blank=True)
    productCategoryB = serializers.CharField(source="product_category_b_name", required=False, allow_blank=True)
    levelFour = serializers.CharField(source="product_level_four_name", required=False, allow_blank=True, max_length=128)
    expectedUpdatedAt = serializers.DateTimeField(source="expected_updated_at")
    confirmStageReset = serializers.BooleanField(source="confirm_stage_reset", default=False)
    approveReview = serializers.BooleanField(source="approve_review", required=False)


def active_requirement(item):
    """Resolve a preserved external anchor without changing its external ID."""
    identity = getattr(item, "logical_identity", None)
    return getattr(identity, identity.active_kind) if identity else item


def origin_for(item):
    hardware = item if isinstance(item, DevelopmentRequirement) else getattr(getattr(item, "logical_identity", None), "hardware", None)
    return getattr(hardware, "origin", None) if hardware else None


def _scope(data, request=None):
    if data["product_source"] == "custom":
        from ..catalogs.models import CustomProductNode
        from ..catalogs.custom_product_service import custom_requirement_scope_snapshot
        node = CustomProductNode.objects.select_related("tree").filter(pk=data.get("custom_scope_node_id")).first()
        if node is None:
            raise DomainError("请选择有效的产品目录节点", code="CUSTOM_SCOPE_NODE_NOT_FOUND", status_code=404)
        if data.get("product_archive_id"):
            raise DomainError("不能同时选择两种产品来源", code="REQUIREMENT_PRODUCT_SOURCE_CONFLICT")
        kind = node.tree.product_type
        scope = custom_requirement_scope_snapshot(node.pk, expected_product_type=kind)
        if data.get("product_scope_level", scope["product_scope_level"]) != scope["product_scope_level"]:
            raise DomainError("归属层级与节点不一致", code="CUSTOM_SCOPE_LEVEL_MISMATCH")
        if kind == "hardware":
            scope["product_level_four_name"] = ""
        return kind, scope
    from .services import RequirementService
    scope = dict(data)
    RequirementService._prepare_scope(scope, request=request)
    from .archive_classification import archive_kind
    return archive_kind(scope), scope


def _check_relations(item, candidate, kind, request, *, check_permissions=True):
    from ..projects.models import DevelopmentProject
    from ..projects.products import project_product_records, product_record_snapshot
    from ..tasks.models import ProjectTask
    from ..versions.models import VersionLog
    from ..versions.services import VersionService
    from ..versions.branch_lifecycle import lock_branch_roots
    from ..versions.main_access import require_branch_write
    from ..access.permission_service import request_task_access, request_can_manage_project
    from .scopes import requirement_matches_product
    from ..software_defects.scopes import software_defect_matches_product
    matches = software_defect_matches_product if kind == "software" else requirement_matches_product
    tasks = list(ProjectTask.objects.select_for_update().filter(requirement_links__in=item.task_links.all()).order_by("pk"))
    project_ids = set(item.project_links.values_list("project_id", flat=True)) | {task.project_id for task in tasks}
    projects = list(DevelopmentProject.objects.select_for_update().filter(pk__in=project_ids).order_by("pk"))
    for project in projects:
        if check_permissions and not request_can_manage_project(raw_request(request), project):
            raise DomainError("没有迁移关联项目的权限", code="REQUIREMENT_RELATION_FORBIDDEN", status_code=403)
        if not any(matches(candidate, product_record_snapshot(row)) for row in project_product_records(project)):
            raise DomainError("新产品归属与关联项目或任务不匹配，请先调整关联", code="REQUIREMENT_PRODUCT_RELATION_CONFLICT", status_code=409)
    for task in tasks:
        if check_permissions and request_task_access(raw_request(request), task) != "manage":
            raise DomainError("没有迁移关联任务的权限", code="REQUIREMENT_RELATION_FORBIDDEN", status_code=403)
    versions = list(VersionLog.objects.filter(requirement_links__in=item.version_links.all()).select_related("branch").order_by("pk"))
    lock_branch_roots([version.branch_id for version in versions], include_deleted=True)
    for version in versions:
        if check_permissions:
            require_branch_write(request, version.branch)
        if not matches(candidate, version.branch):
            raise DomainError("新产品归属与关联版本不匹配，请先调整关联", code="REQUIREMENT_PRODUCT_RELATION_CONFLICT", status_code=409)
        VersionService._ensure_active(version.branch)
        VersionService._ensure_product_mutable(version.branch)
        if version.branch.branch_type == version.branch.TYPE_FROZEN or version.deleted_at or version.branch.deleted_at:
            raise DomainError("关联版本只读，无法迁移需求关联", code="REQUIREMENT_VERSION_READ_ONLY", status_code=409)


def _move_relations(source, target, request):
    from ..projects.models import ProjectRequirement, ProjectSoftwareDefect
    from ..tasks.models import TaskRequirement
    from ..versions.models import VersionRequirement
    from ..attachments.models import RequirementAttachment, SoftwareDefectAttachment
    from ..attachments.services import AttachmentService
    hardware = isinstance(source, DevelopmentRequirement)
    old_field, new_field = ("requirement", "software_defect") if hardware else ("software_defect", "requirement")
    project_model = ProjectSoftwareDefect if hardware else ProjectRequirement
    for link in source.project_links.all():
        row = project_model.objects.create(project_id=link.project_id, **{new_field: target}, relation_type=link.relation_type,
                                          is_conversion=link.is_conversion, created_by_user_id=link.created_by_user_id)
        project_model.objects.filter(pk=row.pk).update(created_at=link.created_at)
        link.delete()
    for model in (TaskRequirement, VersionRequirement):
        model.objects.filter(**{old_field: source}).update(**{old_field: None, new_field: target})
    attachment_model = SoftwareDefectAttachment if hardware else RequirementAttachment
    links = list(source.attachment_links.all())
    AttachmentService.lock_for_link_changes([link.attachment_id for link in links], request=request)
    for link in links:
        row = attachment_model.objects.create(**{new_field: target}, attachment_id=link.attachment_id, sort_order=link.sort_order)
        attachment_model.objects.filter(pk=row.pk).update(created_at=link.created_at)
    # Target links exist before source links are removed, so files never become orphaned.
    source.attachment_links.all().delete()


def _lock_related_parents(source):
    """Use the same parent-before-requirement order as project/version writes."""
    from ..projects.models import DevelopmentProject
    from ..tasks.models import ProjectTask
    from ..versions.models import VersionLog
    from ..versions.branch_lifecycle import lock_branch_roots
    task_ids = set(source.task_links.values_list("task_id", flat=True))
    project_ids = set(source.project_links.values_list("project_id", flat=True)) | set(
        ProjectTask.objects.filter(pk__in=task_ids).values_list("project_id", flat=True))
    list(DevelopmentProject.objects.select_for_update().filter(pk__in=project_ids).order_by("pk"))
    list(ProjectTask.objects.select_for_update().filter(pk__in=task_ids).order_by("pk"))
    version_ids = set(source.version_links.values_list("version_log_id", flat=True))
    branches = set(VersionLog.objects.filter(pk__in=version_ids).values_list("branch_id", flat=True))
    attachment_ids = source.attachment_links.values_list("attachment_id", flat=True)
    branches.update(VersionLog.objects.filter(attachment_links__attachment_id__in=attachment_ids).values_list("branch_id", flat=True))
    lock_branch_roots(branches, include_deleted=True)
    return task_ids, project_ids, version_ids


@transaction.atomic
def change_product(*, source_kind, source_id, data, request, _classified_scope=None):
    from .archive_classification import lock_archive_classification
    lock_archive_classification()
    from ..access.permission_service import request_has_permission, request_requirement_access, request_software_defect_access
    model = DevelopmentRequirement if source_kind == "hardware" else SoftwareDefect
    seed = model.all_objects.filter(pk=source_id, deleted_at__isnull=True).first()
    if seed is None:
        raise DomainError("需求不存在", code="REQUIREMENT_NOT_FOUND", status_code=404)
    task_ids, project_ids, version_ids = _lock_related_parents(seed)
    # Existing counterparts always serialize on their shared identity first.
    # Otherwise a stale forward retry can hold the retired row while the
    # reverse operation holds the active row and waits to update that row.
    RequirementIdentity.objects.select_for_update().filter(**{source_kind: seed}).first()
    source = model.all_objects.select_for_update().filter(pk=source_id, deleted_at__isnull=True).first()
    access = request_requirement_access if source_kind == "hardware" else request_software_defect_access
    if source is None or access(raw_request(request), source) != "manage":
        raise DomainError("需求不存在或无权修改", code="REQUIREMENT_NOT_FOUND", status_code=404)
    if not request_has_permission(raw_request(request), "requirement.edit"):
        raise DomainError("没有更改产品归属的权限", code="REQUIREMENT_PRODUCT_CHANGE_FORBIDDEN", status_code=403)
    approve_review = data.get("approve_review", False)
    if approve_review and not request_has_permission(raw_request(request), "requirement.review"):
        raise DomainError("没有审核需求的权限", code="MALL_REQUIREMENT_REVIEW_FORBIDDEN", status_code=403)
    signature = hashlib.sha256(json.dumps([data, _classified_scope], sort_keys=True, default=str).encode()).hexdigest()
    identity = RequirementIdentity.objects.select_for_update().filter(**{source_kind: source}).first()
    if identity and identity.last_source_kind == source_kind and identity.last_signature == signature:
        current = active_requirement(source)
        if current.deleted_at is None:
            return current, identity.active_kind != source_kind
    if source.transferred_at or (identity and identity.active_kind != source_kind) or source.updated_at != data["expected_updated_at"]:
        raise DomainError("需求已被修改或转换，请刷新后重试", code="REQUIREMENT_PRODUCT_CHANGE_CONFLICT", status_code=409)
    if (set(source.task_links.values_list("task_id", flat=True)) != task_ids
            or set(source.project_links.values_list("project_id", flat=True)) - project_ids
            or set(source.version_links.values_list("version_log_id", flat=True)) != version_ids):
        raise DomainError("需求关联已变化，请刷新后重试", code="REQUIREMENT_PRODUCT_CHANGE_CONFLICT", status_code=409)
    if identity is None:
        identity = RequirementIdentity.objects.create(**{source_kind: source}, active_kind=source_kind)
    scope_data = {key: value for key, value in data.items() if key not in {"expected_updated_at", "confirm_stage_reset", "approve_review"}}
    target_kind, scope = _classified_scope or _scope(scope_data, request=request)
    cross = target_kind != source_kind
    origin = origin_for(source)
    mall_software_transfer = (
        source_kind == "hardware" and cross and target_kind == "software"
        and origin is not None and origin.origin_app == RequirementOrigin.ORIGIN_MAIJIE_MALL
    )
    if mall_software_transfer and not (approve_review and source.stage == DevelopmentRequirement.STAGE_PENDING_REVIEW):
        if source.stage in {DevelopmentRequirement.STAGE_PENDING_REVIEW, DevelopmentRequirement.STAGE_REJECTED} or current_review_result(source.pk) != "通过":
            raise DomainError(
                "商城需求须审核通过后才能转为软件需求；待审核需求请使用确认通过，已驳回需求须重新提交审核",
                code="MALL_REQUIREMENT_REVIEW_REQUIRED", status_code=409,
            )
    reset = cross and source.stage in {"待审核", "已驳回"}
    if reset and (not (data.get("confirm_stage_reset") or approve_review) or not request_has_permission(raw_request(request), "requirement.review")):
        raise DomainError("转为软件需求需审核权限，并确认阶段改为未排期", code="REQUIREMENT_STAGE_RESET_CONFIRMATION_REQUIRED", status_code=403 if not request_has_permission(raw_request(request), "requirement.review") else 409)
    target_model = DevelopmentRequirement if target_kind == "hardware" else SoftwareDefect
    allowed = {field.name for field in target_model._meta.fields}
    scope = {key: value for key, value in scope.items() if key in allowed}
    candidate = target_model(**scope)
    _check_relations(source, candidate, target_kind, request)
    if approve_review:
        origin = origin_for(source)
        if (source_kind != "hardware" or not cross or target_kind != "software"
                or origin is None or origin.origin_app != RequirementOrigin.ORIGIN_MAIJIE_MALL):
            raise DomainError("仅待审核商城需求转软件时可同时审核通过", code="MALL_REQUIREMENT_APPROVAL_TRANSFER_INVALID", status_code=409)
        from .services import RequirementService
        # Review, transfer and both audit trails commit together. Reuse the
        # normal review's readiness and project-control checks under our locks.
        source = RequirementService.review(item=source, data={"decision": "approve"}, request=request, _classify=False)
        source.origin.refresh_from_db()
    snapshot = requirement_snapshot if source_kind == "hardware" else software_defect_snapshot
    before = snapshot(source)
    origin = origin_for(source)
    if origin and not origin.original_product_scope:
        anchor = origin.requirement
        origin.original_product_scope = {field: getattr(anchor, field) for field in (
            "product_source", "product_scope_level", "product_archive_id", "product_domain_name",
            "product_category_a_name", "product_category_b_name", "product_level_four_name", "product_name_snapshot",
        )}
    if origin and not origin.review_result_preserved:
        origin.preserved_review_result = current_review_result(origin.requirement_id)
        origin.review_result_preserved = True
    if origin:
        origin.save(update_fields=["original_product_scope", "preserved_review_result", "review_result_preserved"])
    if cross:
        target = getattr(identity, target_kind)
        if target is not None and target.deleted_at is not None:
            raise DomainError("历史对应需求已删除，无法恢复转换", code="REQUIREMENT_COUNTERPART_DELETED", status_code=409)
        values = {field.name: getattr(source, field.name) for field in target_model._meta.fields
                  if field.name in {field.name for field in model._meta.fields}
                  and field.name not in {"id", "custom_scope_node", "created_at", "updated_at", "transferred_at", "deleted_at"}}
        values.update(scope)
        values["requirement_no" if target_kind == "hardware" else "defect_no"] = source.requirement_no if source_kind == "hardware" else source.defect_no
        values["source" if target_kind == "hardware" else "defect_type"] = source.source if source_kind == "hardware" else source.defect_type
        values["stage"] = "未排期" if reset else source.stage
        values["transferred_at"] = None
        values["updated_by_user_id"] = actor_id(request)
        if target is None:
            number_field = "requirement_no" if target_kind == "hardware" else "defect_no"
            if target_model.all_objects.filter(**{number_field: values[number_field]}).exists():
                raise DomainError("目标需求编号已存在，请联系管理员", code="REQUIREMENT_NUMBER_CONFLICT", status_code=409)
            target = target_model.objects.create(**values)
        else:
            for key, value in values.items():
                setattr(target, key, value)
            target.save()
        target_model.all_objects.filter(pk=target.pk).update(created_at=source.created_at)
        target.created_at = source.created_at
        _move_relations(source, target, request)
        source.transferred_at = timezone.now()
        source.save(update_fields=["transferred_at", "updated_at"])
        setattr(identity, target_kind, target)
    else:
        target = source
        for key, value in scope.items():
            setattr(target, key, value)
        target.updated_by_user_id = actor_id(request)
        target.save()
    identity.active_kind = target_kind
    identity.revision += 1
    identity.last_source_kind = source_kind
    identity.last_signature = signature
    identity.save()
    after = (requirement_snapshot if target_kind == "hardware" else software_defect_snapshot)(target)
    after["conversion"] = {"sourceKind": source_kind, "sourceId": source.pk, "targetKind": target_kind, "targetId": target.pk}
    record_audit_change(request, object_type="requirement" if source_kind == "hardware" else "software_defect", object_id=source.pk,
                        action="change_product", summary=source.title, before=before, after=after)
    if cross:
        record_audit_change(request, object_type="requirement" if target_kind == "hardware" else "software_defect", object_id=target.pk,
                            action="change_product", summary=target.title, after=after)
    return target, cross


def change_product_response(request, source_kind, source_id, context):
    from .serializers import RequirementDetailSerializer
    from ..software_defects.serializers import SoftwareDefectDetailSerializer
    serializer = ChangeProductSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    item, converted = change_product(source_kind=source_kind, source_id=source_id, data=serializer.validated_data, request=request)
    kind = "hardware" if isinstance(item, DevelopmentRequirement) else "software"
    detail = (RequirementDetailSerializer if kind == "hardware" else SoftwareDefectDetailSerializer)(item, context=context).data
    return {"ok": True, "kind": kind, "id": item.pk, "converted": converted, "item": detail}
