from __future__ import annotations

import hashlib
import json
import logging
import re

from django.db import IntegrityError, connection, transaction
from django.conf import settings
from django.db.models import Prefetch, Q
from django.utils import timezone
from platform_auth.client import extract_bearer_token

from ..attachments.models import Attachment, RequirementAttachment
from ..attachments.services import AttachmentService
from ..attachments.storage import StorageAdapter
from ..catalogs.product_archive_client import validated_product_snapshot, validated_requirement_scope_snapshot
from ..shared.audit import record_audit_change
from ..shared.audit_snapshots import requirement_snapshot
from ..shared.authentication import principal_from_request
from ..shared.exceptions import DomainError
from ..shared.services import public_no
from .models import DevelopmentRequirement, RequirementOrigin
from .product_transfer import active_requirement


def external_product_filter(product_ids):
    return (Q(origin__original_product_scope__product_archive_id__in=product_ids)
            | (Q(origin__original_product_scope={}) | Q(origin__isnull=True)) & Q(product_archive_id__in=product_ids))


MALL_ORIGIN_APP = RequirementOrigin.ORIGIN_MAIJIE_MALL
CATEGORY_SOURCE_ID = "product-category-proposals"
logger = logging.getLogger(__name__)
CATEGORY_PATH = ("productDomain", "categoryA", "categoryB", "levelFour")
CREATE_FIELDS = frozenset({
    "sourceId",
    "productArchiveId",
    "productScopeLevel", *CATEGORY_PATH,
    "title",
    "description",
    "expectedOutcome",
    "requirementType",
    "priority",
    "devYear",
    "devMonth",
    "ownerUserId",
    "owner",
})
PRODUCT_FEEDBACK_TITLE_RE = re.compile(
    r"^(?P<prefix>.+)-(?P<date>\d{6})-(?P<sequence>\d+)(?P<suffix>-.*)?$",
)


def _required_text(payload: dict, field: str, *, max_length: int | None = None) -> str:
    value = payload.get(field)
    if not isinstance(value, str):
        raise DomainError(f"{field} 必须为字符串", code="INVALID_MALL_REQUIREMENT_PAYLOAD", status_code=422)
    value = value.strip()
    if not value:
        raise DomainError(f"{field} 不能为空", code="INVALID_MALL_REQUIREMENT_PAYLOAD", status_code=422)
    if max_length is not None and len(value) > max_length:
        raise DomainError(
            f"{field} 不能超过 {max_length} 个字符",
            code="INVALID_MALL_REQUIREMENT_PAYLOAD",
            status_code=422,
        )
    if any(ord(character) < 32 and character not in "\r\n\t" for character in value):
        raise DomainError(
            f"{field} 包含无效控制字符",
            code="INVALID_MALL_REQUIREMENT_PAYLOAD",
            status_code=422,
        )
    return value


def _optional_text(payload: dict, field: str, *, max_length: int | None = None) -> str:
    value = payload.get(field, "")
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise DomainError(f"{field} 必须为字符串", code="INVALID_MALL_REQUIREMENT_PAYLOAD", status_code=422)
    value = value.strip()
    if max_length is not None and len(value) > max_length:
        raise DomainError(
            f"{field} 不能超过 {max_length} 个字符",
            code="INVALID_MALL_REQUIREMENT_PAYLOAD",
            status_code=422,
        )
    if any(ord(character) < 32 and character not in "\r\n\t" for character in value):
        raise DomainError(
            f"{field} 包含无效控制字符",
            code="INVALID_MALL_REQUIREMENT_PAYLOAD",
            status_code=422,
        )
    return value


def normalize_source_id(value) -> str:
    if not isinstance(value, str):
        raise DomainError("sourceId 必须为字符串", code="INVALID_SOURCE_ID", status_code=422)
    source_id = value.strip()
    if not source_id or len(source_id) > 255:
        raise DomainError("sourceId 不能为空且不能超过 255 个字符", code="INVALID_SOURCE_ID", status_code=422)
    if any(ord(character) < 32 or ord(character) == 127 for character in source_id):
        raise DomainError("sourceId 包含无效控制字符", code="INVALID_SOURCE_ID", status_code=422)
    return source_id


def normalize_product_archive_id(value) -> int:
    try:
        product_archive_id = int(value)
    except (TypeError, ValueError) as exc:
        raise DomainError(
            "productArchiveId 必须为正整数",
            code="INVALID_PRODUCT_ARCHIVE_ID",
            status_code=422,
        ) from exc
    if product_archive_id <= 0:
        raise DomainError(
            "productArchiveId 必须为正整数",
            code="INVALID_PRODUCT_ARCHIVE_ID",
            status_code=422,
        )
    return product_archive_id


def normalize_feedback_title_prefix(value) -> str:
    if not isinstance(value, str):
        raise DomainError(
            "titlePrefix 必须为字符串",
            code="INVALID_FEEDBACK_TITLE_PREFIX",
            status_code=422,
        )
    title_prefix = value.strip()
    if not title_prefix or len(title_prefix) > 255:
        raise DomainError(
            "titlePrefix 不能为空且不能超过 255 个字符",
            code="INVALID_FEEDBACK_TITLE_PREFIX",
            status_code=422,
        )
    return title_prefix


def normalize_proposal_scope(payload) -> dict:
    level = payload.get("productScopeLevel") or DevelopmentRequirement.SCOPE_PRODUCT
    if level == DevelopmentRequirement.SCOPE_PRODUCT:
        return {"productArchiveId": normalize_product_archive_id(payload.get("productArchiveId"))}
    if level not in CATEGORY_PATH:
        raise DomainError("请选择有效的产品分类", code="INVALID_REQUIREMENT_PRODUCT_SCOPE", status_code=422)
    if payload.get("productArchiveId") not in (None, ""):
        raise DomainError("分类提议不能同时关联具体产品", code="INVALID_REQUIREMENT_PRODUCT_SCOPE", status_code=422)
    result = {"productArchiveId": None, "productScopeLevel": level}
    if level != "levelFour" and payload.get("levelFour"):
        raise DomainError("四级分类与提议层级不符", code="INVALID_REQUIREMENT_PRODUCT_SCOPE", status_code=422)
    # Keep the exact normalized shape of older requests for idempotent retries.
    for field in CATEGORY_PATH[:3] if level != "levelFour" else CATEGORY_PATH:
        result[field] = (_required_text(payload, field, max_length=128)
                         if CATEGORY_PATH.index(field) <= CATEGORY_PATH.index(level) else "")
    return result


def proposal_scope_identity(scope):
    # Preserve the product identity and legacy idempotency fingerprints.
    return scope["productArchiveId"] or {key: scope[key] for key in ("productScopeLevel", *CATEGORY_PATH) if key in scope}


def external_scope_filter(identity):
    if not isinstance(identity, dict):
        return external_product_filter([identity])
    fields = {"product_scope_level": identity["productScopeLevel"],
              "product_domain_name": identity["productDomain"],
              "product_category_a_name": identity["categoryA"],
              "product_category_b_name": identity["categoryB"], "product_source": "archive"}
    if identity["productScopeLevel"] == "levelFour":
        fields["product_level_four_name"] = identity["levelFour"]
    return (Q(**{f"origin__original_product_scope__{key}": value for key, value in fields.items()})
            | (Q(origin__original_product_scope={}) | Q(origin__isnull=True)) & Q(**fields))


def normalize_create_payload(payload) -> dict:
    if not isinstance(payload, dict):
        raise DomainError("请求正文必须为 JSON 对象", code="INVALID_JSON", status_code=400)
    if "content" in payload:
        raise DomainError(
            "content 字段不受支持，请分别提交 description 和 expectedOutcome",
            code="UNSUPPORTED_MALL_REQUIREMENT_CONTENT",
            status_code=422,
        )
    unknown = sorted(set(payload) - CREATE_FIELDS)
    if unknown:
        raise DomainError(
            f"不支持的字段：{', '.join(unknown)}",
            code="UNSUPPORTED_MALL_REQUIREMENT_FIELD",
            status_code=422,
        )
    scope = normalize_proposal_scope(payload)
    source_id = normalize_source_id(payload.get("sourceId"))
    if (scope["productArchiveId"] is None) != (source_id == CATEGORY_SOURCE_ID):
        raise DomainError("分类提议来源无效", code="INVALID_SOURCE_ID", status_code=422)
    return {
        "sourceId": source_id,
        **scope,
        "title": _required_text(payload, "title", max_length=255),
        "description": _optional_text(payload, "description"),
        "expectedOutcome": _optional_text(payload, "expectedOutcome"),
        # Mall proposals enter review without assignment or scheduling metadata.
        # Product Development owns these fields after intake.
        "requirementType": "",
        "priority": "",
        "devYear": None,
        "devMonth": None,
        "ownerUserId": "",
        "owner": "",
    }


def actual_actor(request) -> tuple[str, str]:
    if not extract_bearer_token(request.headers.get("Authorization")):
        raise DomainError("缺少 Bearer 用户令牌", code="MISSING_AUTH_TOKEN", status_code=401)
    principal = principal_from_request(request)
    if principal is None:
        raise DomainError("缺少用户身份", code="MISSING_AUTH_TOKEN", status_code=401)
    user_id = str(principal.actor_user_id or principal.user_id or "").strip()
    name = str(principal.actor_name or principal.name or user_id).strip()
    if not user_id:
        raise DomainError("缺少用户身份", code="MISSING_AUTH_TOKEN", status_code=401)
    return user_id, name[:128]


def _payload_fingerprint(payload: dict, actor_user_id: str) -> str:
    encoded = json.dumps(
        {**payload, "actorUserId": actor_user_id},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def attachment_output(attachment) -> dict:
    return {
        "id": attachment.pk,
        "name": attachment.original_name,
        "contentType": attachment.content_type,
        "size": attachment.size_bytes,
        "uploadedAt": attachment.uploaded_at.isoformat() if attachment.uploaded_at else None,
    }


def requirement_output(
    item: DevelopmentRequirement,
    *,
    source_id: str,
    idempotent: bool | None = None,
) -> dict:
    anchor = item
    item = active_requirement(anchor)
    original_scope = getattr(getattr(anchor, "origin", None), "original_product_scope", {}) or {}
    software = not isinstance(item, DevelopmentRequirement)
    result = {
        "requirementId": anchor.pk,
        "currentRequirementId": item.pk,
        "currentRequirementKind": "software" if software else "hardware",
        "requirementNo": item.defect_no if software else item.requirement_no,
        "sourceId": source_id,
        "productScopeLevel": original_scope.get("product_scope_level", anchor.product_scope_level),
        "productArchiveId": original_scope.get("product_archive_id", getattr(anchor, "product_archive_id", None)),
        "product": {
            "name": original_scope.get("product_name_snapshot", anchor.product_name_snapshot),
            "productDomain": original_scope.get("product_domain_name", anchor.product_domain_name),
            "categoryA": original_scope.get("product_category_a_name", anchor.product_category_a_name),
            "levelFour": original_scope.get("product_level_four_name", "" if original_scope else anchor.product_level_four_name),
            "categoryB": original_scope.get("product_category_b_name", anchor.product_category_b_name),
        },
        "currentProduct": {"productSource": "custom" if software else item.product_source,
                           "productArchiveId": getattr(item, "product_archive_id", None),
                           "customScopeNodeId": item.custom_scope_node_id, "productScopeLevel": item.product_scope_level},
        "title": item.title,
        "description": item.summary,
        "expectedOutcome": item.acceptance_criteria,
        "requirementType": item.defect_type if software else item.source,
        "priority": item.priority,
        "devYear": item.development_year,
        "devMonth": item.development_month,
        "ownerUserId": item.owner_user_id,
        "owner": item.owner_name_snapshot,
        "stage": item.stage,
        "rejectionReason": getattr(item, "rejection_reason", ""),
        "createdByUserId": item.created_by_user_id,
        "createdByName": item.created_by_name_snapshot or item.created_by_user_id,
        "createdAt": item.created_at.isoformat() if item.created_at else None,
        "updatedAt": item.updated_at.isoformat() if item.updated_at else None,
        "attachments": [
            attachment_output(link.attachment)
            for link in item.attachment_links.all()
            if link.attachment.deleted_at is None
        ],
    }
    if idempotent is not None:
        result["idempotent"] = idempotent
    return result


class MallRequirementService:
    @staticmethod
    def _requirement_queryset():
        return DevelopmentRequirement.all_objects.exclude(
            logical_identity__active_kind="software", logical_identity__software__deleted_at__isnull=False,
        ).select_related("origin", "logical_identity__software").prefetch_related(
            Prefetch(
                "attachment_links",
                queryset=RequirementAttachment.objects.select_related("attachment").order_by(
                    "sort_order",
                    "id",
                ),
            ),
        )

    @staticmethod
    def _origin_queryset():
        return RequirementOrigin.objects.select_related("requirement").prefetch_related(
            Prefetch(
                "requirement__attachment_links",
                queryset=RequirementAttachment.objects.select_related("attachment").order_by(
                    "sort_order",
                    "id",
                ),
            ),
        )

    @classmethod
    def _existing_result(cls, origin, fingerprint):
        if origin.payload_fingerprint != fingerprint:
            raise DomainError(
                "Idempotency-Key 已被其他请求使用",
                code="IDEMPOTENCY_KEY_REUSED",
                status_code=409,
            )
        if active_requirement(origin.requirement).deleted_at is not None:
            raise DomainError(
                "Idempotency-Key 对应的硬件需求已删除",
                code="IDEMPOTENCY_TARGET_DELETED",
                status_code=409,
            )
        return origin

    @staticmethod
    def _lock_product_daily_sequence(product_archive_id: int, local_date, title_prefix: str) -> None:
        if connection.vendor != "postgresql":
            return
        digest = hashlib.sha256(
            (
                f"mall-requirement-title:{product_archive_id}:"
                f"{local_date.isoformat()}:{title_prefix}"
            ).encode("utf-8"),
        ).digest()
        lock_id = int.from_bytes(digest[:8], byteorder="big", signed=True)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_id])

    @staticmethod
    def _daily_sequence(product_archive_id: int, local_date, title_prefix: str) -> int:
        identity_prefix = f"{title_prefix}-{local_date:%y%m%d}-"
        titles = DevelopmentRequirement.all_objects.filter(
            external_scope_filter(product_archive_id),
            deleted_at__isnull=True,
            title__startswith=identity_prefix,
        ).values_list("title", flat=True)
        highest_sequence = 0
        for title in titles:
            remainder = title[len(identity_prefix):]
            match = re.match(r"^(\d+)(?:-|$)", remainder)
            if match:
                highest_sequence = max(highest_sequence, int(match.group(1)))
        return highest_sequence + 1

    @classmethod
    def title_identity(cls, product_archive_id: int, title_prefix: str) -> dict:
        local_date = timezone.localdate()
        sequence = cls._daily_sequence(product_archive_id, local_date, title_prefix)
        return {
            "dateCode": local_date.strftime("%y%m%d"),
            "sequence": sequence,
            "sequenceCode": str(sequence).zfill(2),
        }

    @classmethod
    def _title_for_create(cls, title: str, product_archive_id: int, local_date) -> str:
        match = PRODUCT_FEEDBACK_TITLE_RE.match(title)
        if match is None:
            return title
        title_prefix = match.group("prefix")
        sequence = cls._daily_sequence(product_archive_id, local_date, title_prefix)
        suffix = match.group("suffix") or ""
        return f"{title_prefix}-{local_date:%y%m%d}-{sequence:02d}{suffix}"

    @classmethod
    def create(cls, *, payload, idempotency_key: str, request):
        normalized = normalize_create_payload(payload)
        actor_user_id, actor_name = actual_actor(request)
        fingerprint = _payload_fingerprint(normalized, actor_user_id)
        existing = cls._origin_queryset().filter(
            origin_app=MALL_ORIGIN_APP,
            external_request_id=idempotency_key,
        ).first()
        if existing is not None:
            return cls._existing_result(existing, fingerprint), True

        if normalized["productArchiveId"]:
            # Feedback remains useful for retired products; other workflows
            # keep the catalog validator's active-product requirement.
            product_snapshot = {
                "product_scope_level": DevelopmentRequirement.SCOPE_PRODUCT,
                **validated_product_snapshot(normalized["productArchiveId"], allow_inactive=True, include_level_four=True),
            }
        else:
            product_snapshot = validated_requirement_scope_snapshot(
                normalized["productScopeLevel"], product_domain_name=normalized["productDomain"],
                product_category_a_name=normalized["categoryA"], product_category_b_name=normalized["categoryB"],
                product_level_four_name=normalized.get("levelFour", ""),
            )
        scope_identity = proposal_scope_identity(normalized)
        try:
            with transaction.atomic():
                existing = cls._origin_queryset().select_for_update().filter(
                    origin_app=MALL_ORIGIN_APP,
                    external_request_id=idempotency_key,
                ).first()
                if existing is not None:
                    return cls._existing_result(existing, fingerprint), True

                local_date = timezone.localdate()
                title_match = PRODUCT_FEEDBACK_TITLE_RE.match(normalized["title"])
                if title_match is not None:
                    cls._lock_product_daily_sequence(
                        scope_identity,
                        local_date,
                        title_match.group("prefix"),
                    )
                final_title = cls._title_for_create(
                    normalized["title"],
                    scope_identity,
                    local_date,
                )
                item = DevelopmentRequirement.objects.create(
                    requirement_no=public_no("R"),
                    title=final_title,
                    product_source=DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE,
                    source=normalized["requirementType"],
                    owner_user_id=normalized["ownerUserId"],
                    owner_name_snapshot=normalized["owner"],
                    priority=normalized["priority"],
                    stage=DevelopmentRequirement.STAGE_PENDING_REVIEW,
                    development_year=normalized["devYear"],
                    development_month=normalized["devMonth"],
                    summary=normalized["description"],
                    acceptance_criteria=normalized["expectedOutcome"],
                    created_date=local_date,
                    created_by_user_id=actor_user_id,
                    created_by_name_snapshot=actor_name,
                    updated_by_user_id=actor_user_id,
                    **product_snapshot,
                )
                origin = RequirementOrigin.objects.create(
                    requirement=item,
                    origin_app=MALL_ORIGIN_APP,
                    source_id=normalized["sourceId"],
                    external_request_id=idempotency_key,
                    payload_fingerprint=fingerprint,
                    original_product_scope=({"product_source": "archive", **product_snapshot}
                                            if normalized["productArchiveId"] is None else {}),
                )
                snapshot = requirement_snapshot(item)
                snapshot["origin"] = {
                    "app": origin.origin_app,
                    "sourceId": origin.source_id,
                    "externalRequestId": origin.external_request_id,
                }
                record_audit_change(
                    request,
                    object_type="requirement",
                    object_id=item.pk,
                    action="create",
                    summary=item.title,
                    after=snapshot,
                )
        except IntegrityError:
            existing = cls._origin_queryset().filter(
                origin_app=MALL_ORIGIN_APP,
                external_request_id=idempotency_key,
            ).first()
            if existing is None:
                raise
            return cls._existing_result(existing, fingerprint), True
        return cls._origin_queryset().get(pk=origin.pk), False

    @classmethod
    def list(
        cls,
        *,
        source_id: str,
        product_archive_ids: list[int],
        scope: str,
        actor_user_id: str,
    ):
        queryset = cls._requirement_queryset().filter(deleted_at__isnull=True)
        if product_archive_ids:
            queryset = queryset.filter(external_product_filter(product_archive_ids))
        else:
            queryset = queryset.filter(
                origin__origin_app=MALL_ORIGIN_APP,
                origin__source_id=source_id,
            )
        if scope == "mine":
            queryset = queryset.filter(created_by_user_id=actor_user_id)
        return queryset.order_by("-created_at", "-id")

    @classmethod
    def detail(cls, *, requirement_id: int, source_id: str, product_archive_ids: list[int]):
        queryset = cls._requirement_queryset().filter(
            pk=requirement_id,
            deleted_at__isnull=True,
        )
        if product_archive_ids:
            queryset = queryset.filter(external_product_filter(product_archive_ids))
        else:
            queryset = queryset.filter(
                origin__origin_app=MALL_ORIGIN_APP,
                origin__source_id=source_id,
            )
        item = queryset.first()
        if item is None:
            raise DomainError("商城硬件需求不存在", code="MALL_REQUIREMENT_NOT_FOUND", status_code=404)
        return item

    @classmethod
    @transaction.atomic
    def delete(cls, *, requirement_id: int, source_id: str, product_archive_ids: list[int], request):
        actor_user_id, _actor_name = actual_actor(request)
        anchor = DevelopmentRequirement.all_objects.select_for_update().filter(
            pk=requirement_id, deleted_at__isnull=True,
        ).first()
        if anchor is None:
            raise DomainError("商城硬件需求不存在", code="MALL_REQUIREMENT_NOT_FOUND", status_code=404)
        cls.detail(requirement_id=requirement_id, source_id=source_id, product_archive_ids=product_archive_ids)
        from .lifecycle import lock_active_requirement
        item = lock_active_requirement(active_requirement(anchor))
        if item.created_by_user_id != actor_user_id:
            raise DomainError("只能删除自己创建的提议", code="MALL_REQUIREMENT_DELETE_FORBIDDEN", status_code=403)

        from ..shared.audit_snapshots import software_defect_snapshot
        software = not isinstance(item, DevelopmentRequirement)
        before = software_defect_snapshot(item) if software else requirement_snapshot(item)
        item.deleted_at = timezone.now()
        item.deleted_by_user_id = actor_user_id
        item.updated_by_user_id = actor_user_id
        item.save(update_fields=["deleted_at", "deleted_by_user_id", "updated_by_user_id", "updated_at"])
        record_audit_change(
            request, object_type="software_defect" if software else "requirement", object_id=item.pk, action="delete",
            summary=item.title, before=before,
        )
        return {"requirementId": anchor.pk, "deleted": True}

    @classmethod
    def resubmit(cls, *, requirement_id: int, source_id: str, product_archive_ids: list[int],
                 payload: dict, files: list, request):
        if set(payload) != {"description", "expectedOutcome", "keepAttachmentIds"}:
            raise DomainError("重提字段无效", code="INVALID_MALL_RESUBMISSION", status_code=422)
        description = _optional_text(payload, "description")
        expected_outcome = _optional_text(payload, "expectedOutcome")
        keep_ids = payload["keepAttachmentIds"]
        if (not isinstance(keep_ids, list)
                or any(type(value) is not int or value <= 0 for value in keep_ids)
                or len(set(keep_ids)) != len(keep_ids)):
            raise DomainError("保留附件列表无效", code="INVALID_MALL_RESUBMISSION_ATTACHMENTS", status_code=422)
        actor_user_id, _actor_name = actual_actor(request)
        stored_keys = []
        try:
            with transaction.atomic():
                # Lock only the non-nullable requirement table; its optional origin is read afterwards.
                item = DevelopmentRequirement.all_objects.select_for_update().filter(
                    pk=requirement_id, deleted_at__isnull=True,
                ).first()
                origin = RequirementOrigin.objects.filter(requirement_id=requirement_id).first() if item else None
                if (origin is None or origin.origin_app != MALL_ORIGIN_APP
                        or ((origin.original_product_scope or {}).get("product_archive_id", item.product_archive_id) not in product_archive_ids if product_archive_ids
                            else origin.source_id != source_id)):
                    raise DomainError("商城硬件需求不存在", code="MALL_REQUIREMENT_NOT_FOUND", status_code=404)
                if item.created_by_user_id != actor_user_id:
                    raise DomainError("只有创建人可以重新提交提议", code="MALL_RESUBMISSION_FORBIDDEN", status_code=403)
                if active_requirement(item) is not item and not isinstance(active_requirement(item), DevelopmentRequirement):
                    raise DomainError("提议已转换为软件需求，不在驳回状态", code="MALL_RESUBMISSION_STAGE_CONFLICT", status_code=409)
                if item.stage != DevelopmentRequirement.STAGE_REJECTED:
                    raise DomainError("提议已不在驳回状态", code="MALL_RESUBMISSION_STAGE_CONFLICT", status_code=409)
                links = RequirementAttachment.objects.filter(requirement=item)
                current_ids = set(links.filter(attachment__deleted_at__isnull=True).values_list("attachment_id", flat=True))
                if not set(keep_ids).issubset(current_ids):
                    raise DomainError("保留附件不属于该提议", code="INVALID_MALL_RESUBMISSION_ATTACHMENTS", status_code=422)

                before = requirement_snapshot(item)
                AttachmentService.remove_links(links.exclude(attachment_id__in=keep_ids))
                for index, attachment_id in enumerate(keep_ids):
                    links.filter(attachment_id=attachment_id).update(sort_order=index)
                for index, uploaded_file in enumerate(files, start=len(keep_ids)):
                    if int(uploaded_file.size or 0) > int(settings.DEV_MANAGEMENT_ATTACHMENT_MAX_UPLOAD_BYTES):
                        raise DomainError("附件不能超过500MB", code="ATTACHMENT_TOO_LARGE", status_code=413)
                    storage_key, url = StorageAdapter.save(uploaded_file)
                    stored_keys.append(storage_key)
                    attachment = Attachment.objects.create(
                        attachment_no=public_no("A"), original_name=(uploaded_file.name or "unnamed")[:255],
                        storage_key=storage_key, url=url,
                        content_type=uploaded_file.content_type or "application/octet-stream",
                        size_bytes=uploaded_file.size, checksum=StorageAdapter.checksum(uploaded_file),
                        category="requirement", uploaded_by_user_id=actor_user_id,
                    )
                    RequirementAttachment.objects.create(requirement=item, attachment=attachment, sort_order=index)
                item.summary = description
                item.acceptance_criteria = expected_outcome
                item.stage = DevelopmentRequirement.STAGE_PENDING_REVIEW
                RequirementOrigin.objects.filter(pk=origin.pk).update(review_result_preserved=False, preserved_review_result=None)
                item.updated_by_user_id = actor_user_id
                item.save(update_fields=["summary", "acceptance_criteria", "stage", "updated_by_user_id", "updated_at"])
                item = cls._requirement_queryset().get(pk=item.pk)
                record_audit_change(
                    request, object_type="requirement", object_id=item.pk, action="resubmit",
                    summary=item.title, before=before, after=requirement_snapshot(item),
                )
        except Exception:
            for storage_key in stored_keys:
                try:
                    StorageAdapter.delete(storage_key)
                except Exception:
                    logger.exception("Failed to clean up resubmission file %s", storage_key)
            raise
        return item

    @classmethod
    def status_records(
        cls,
        source_ids: list[str],
        source_scopes: list[dict] | None = None,
    ) -> list[dict]:
        if source_scopes is not None:
            product_ids = {
                product_id
                for scope in source_scopes
                for product_id in scope["productArchiveIds"]
            }
            requirements_by_product_id: dict[int, list[DevelopmentRequirement]] = {}
            if product_ids:
                requirements = cls._requirement_queryset().filter(external_product_filter(product_ids), deleted_at__isnull=True).order_by("id")
                for item in requirements:
                    product_id = (getattr(getattr(item, "origin", None), "original_product_scope", {}) or {}).get("product_archive_id", item.product_archive_id)
                    requirements_by_product_id.setdefault(product_id, []).append(item)
            result = []
            for scope in source_scopes:
                seen_requirement_ids = set()
                for product_id in scope["productArchiveIds"]:
                    for item in requirements_by_product_id.get(product_id, []):
                        if item.pk in seen_requirement_ids:
                            continue
                        seen_requirement_ids.add(item.pk)
                        result.append(cls._status_record(item, source_id=scope["sourceId"]))
            return result

        order = {source_id: index for index, source_id in enumerate(source_ids)}
        origins = RequirementOrigin.objects.select_related("requirement").filter(
            origin_app=MALL_ORIGIN_APP,
            source_id__in=source_ids,
            requirement__deleted_at__isnull=True,
        )
        origins = sorted(
            origins,
            key=lambda origin: (order[origin.source_id], origin.requirement_id),
        )
        return [cls._status_record(origin.requirement, source_id=origin.source_id) for origin in origins
                if active_requirement(origin.requirement).deleted_at is None]

    @staticmethod
    def _status_record(item: DevelopmentRequirement, *, source_id: str) -> dict:
        anchor = item
        item = active_requirement(anchor)
        result = {
            "sourceId": source_id,
            "requirementId": anchor.pk,
            "productArchiveId": (getattr(getattr(anchor, "origin", None), "original_product_scope", {}) or {}).get("product_archive_id", anchor.product_archive_id),
            "stage": item.stage,
            "createdByUserId": item.created_by_user_id,
        }
        if getattr(anchor, "logical_identity", None):
            result.update(currentRequirementId=item.pk, currentRequirementKind="hardware" if isinstance(item, DevelopmentRequirement) else "software")
        return result

    @classmethod
    @transaction.atomic
    def upload_attachment(cls, *, requirement_id: int, uploaded_file, request):
        actor_user_id, _actor_name = actual_actor(request)
        origin = cls._origin_queryset().select_for_update().filter(
            origin_app=MALL_ORIGIN_APP,
            requirement_id=requirement_id,
            requirement__deleted_at__isnull=True,
        ).first()
        if origin is None:
            raise DomainError("商城硬件需求不存在", code="MALL_REQUIREMENT_NOT_FOUND", status_code=404)
        item = active_requirement(origin.requirement)
        if item.created_by_user_id != actor_user_id:
            raise DomainError("只有硬件需求创建人可以上传附件", code="MALL_REQUIREMENT_ATTACHMENT_FORBIDDEN", status_code=403)
        if item.stage != DevelopmentRequirement.STAGE_PENDING_REVIEW:
            raise DomainError(
                "只有待审核硬件需求可以继续上传附件",
                code="MALL_REQUIREMENT_ATTACHMENT_STAGE_LOCKED",
                status_code=409,
            )
        attachment = AttachmentService.create(
            data={
                "file": uploaded_file,
                "category": "requirement",
                "entityType": "requirement",
                "entityId": item.pk,
            },
            request=request,
        )
        return attachment


__all__ = [
    "MallRequirementService",
    "actual_actor",
    "attachment_output",
    "normalize_create_payload",
    "normalize_feedback_title_prefix",
    "normalize_product_archive_id",
    "normalize_source_id",
    "requirement_output",
]
