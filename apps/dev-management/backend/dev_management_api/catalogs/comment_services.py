from __future__ import annotations

from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils import timezone
from rest_framework import status

from .models import CustomProductNode, ProductComment, ProductCommentAcceptance
from .product_archive_client import ProductCatalogError, fetch_product_catalog
from ..access.permission_service import (
    get_request_catalog_product_ids,
    scope_requirement_queryset,
)
from ..requirements.models import DevelopmentRequirement
from ..shared.audit import record_audit_change
from ..shared.authentication import principal_from_request, raw_request
from ..shared.exceptions import DomainError
from ..shared.services import actor_context, actor_id, actor_name


def _acceptance_records(comment: ProductComment) -> list[ProductCommentAcceptance]:
    cache_name = "_product_comment_acceptance_records"
    if not hasattr(comment, cache_name):
        setattr(comment, cache_name, list(comment.acceptances.all()))
    return getattr(comment, cache_name)


def _clear_acceptance_records(comment: ProductComment) -> None:
    if hasattr(comment, "_product_comment_acceptance_records"):
        delattr(comment, "_product_comment_acceptance_records")


def _acceptance_snapshot(acceptance: ProductCommentAcceptance) -> dict:
    return {
        "id": acceptance.acceptor_user_id,
        "label": acceptance.acceptor_name_snapshot,
        "acceptedAt": acceptance.accepted_at,
    }


def _comment_snapshot(comment: ProductComment) -> dict:
    acceptors = [_acceptance_snapshot(item) for item in _acceptance_records(comment)]
    first_acceptor = acceptors[0] if acceptors else None
    return {
        "productSource": comment.product_source,
        "productId": comment.product_archive_id or comment.custom_product_id,
        "product": comment.product_name_snapshot,
        "content": comment.content,
        "author": {
            "id": comment.author_user_id,
            "label": comment.author_name_snapshot,
        },
        "status": "accepted" if acceptors else "pending",
        "acceptedBy": first_acceptor,
        "acceptedAt": first_acceptor["acceptedAt"] if first_acceptor else None,
        "acceptors": acceptors,
        "createdAt": comment.created_at,
        "deletedAt": comment.deleted_at,
    }


class ProductCommentService:
    @staticmethod
    def reader_user_id(request) -> str:
        context = actor_context(request)
        return (context["actor_user_id"] or context["subject_user_id"])[:64]

    @staticmethod
    def _normalize_target(product_source, product_id) -> tuple[str, int]:
        source = str(product_source or "").strip()
        try:
            target_id = int(product_id)
        except (TypeError, ValueError) as exc:
            raise DomainError("请选择有效产品", code="PRODUCT_COMMENT_TARGET_REQUIRED") from exc
        if source not in dict(ProductComment.PRODUCT_SOURCE_CHOICES) or target_id <= 0:
            raise DomainError("请选择有效产品", code="PRODUCT_COMMENT_TARGET_REQUIRED")
        return source, target_id

    @classmethod
    def _archive_snapshot(cls, request, product_id: int) -> dict:
        source_request = raw_request(request)
        allowed_ids = get_request_catalog_product_ids(source_request)
        if allowed_ids is not None and product_id not in allowed_ids:
            raise DomainError("产品不存在或无权访问", code="PRODUCT_COMMENT_TARGET_NOT_FOUND", status_code=404)

        try:
            catalog = fetch_product_catalog(
                force_refresh=False,
                allowed_product_ids=allowed_ids,
            )
        except ProductCatalogError:
            catalog = {"items": []}
        product = next(
            (
                item for item in catalog.get("items", [])
                if int(item.get("productArchiveId") or 0) == product_id
            ),
            None,
        )
        if product is not None:
            return {"name": str(product.get("name") or "未命名产品").strip()[:255]}

        historical = scope_requirement_queryset(
            source_request,
            DevelopmentRequirement.objects.filter(
                deleted_at__isnull=True,
                product_source=DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE,
                product_scope_level=DevelopmentRequirement.SCOPE_PRODUCT,
                product_archive_id=product_id,
            ),
        ).only("product_name_snapshot").first()
        if historical is None:
            raise DomainError("产品不存在或无权访问", code="PRODUCT_COMMENT_TARGET_NOT_FOUND", status_code=404)
        return {"name": (historical.product_name_snapshot or "历史产品")[:255]}

    @classmethod
    def resolve_target(cls, request, product_source, product_id) -> dict:
        source, target_id = cls._normalize_target(product_source, product_id)
        if source == ProductComment.PRODUCT_SOURCE_ARCHIVE:
            snapshot = cls._archive_snapshot(request, target_id)
            return {
                "product_source": source,
                "product_archive_id": target_id,
                "custom_product": None,
                "product_name_snapshot": snapshot["name"],
            }
        node = CustomProductNode.objects.filter(
            pk=target_id,
            kind=CustomProductNode.KIND_PRODUCT,
        ).first()
        if node is None:
            raise DomainError("产品不存在或无权访问", code="PRODUCT_COMMENT_TARGET_NOT_FOUND", status_code=404)
        return {
            "product_source": source,
            "product_archive_id": None,
            "custom_product": node,
            "product_name_snapshot": node.name[:255],
        }

    @staticmethod
    def target_filter(target: dict) -> Q:
        if target["product_source"] == ProductComment.PRODUCT_SOURCE_ARCHIVE:
            return Q(
                product_source=ProductComment.PRODUCT_SOURCE_ARCHIVE,
                product_archive_id=target["product_archive_id"],
            )
        return Q(
            product_source=ProductComment.PRODUCT_SOURCE_CUSTOM,
            custom_product=target["custom_product"],
        )

    @classmethod
    def comments_for_target(cls, target: dict, *, include_deleted: bool = False):
        queryset = ProductComment.objects.filter(cls.target_filter(target))
        if not include_deleted:
            queryset = queryset.filter(deleted_at__isnull=True)
        return queryset.select_related("custom_product").prefetch_related("acceptances")

    @classmethod
    def queryset(cls, request, product_source, product_id):
        target = cls.resolve_target(request, product_source, product_id)
        return cls.comments_for_target(target)

    @classmethod
    def visible_queryset(cls, request):
        source_request = raw_request(request)
        allowed_ids = get_request_catalog_product_ids(source_request)
        try:
            catalog = fetch_product_catalog(
                force_refresh=False,
                allowed_product_ids=allowed_ids,
            )
        except ProductCatalogError as exc:
            raise DomainError(
                "产品留言数量暂时无法读取",
                code="PRODUCT_COMMENT_COUNTS_UNAVAILABLE",
                status_code=503,
            ) from exc
        visible_archive_ids = {
            int(item.get("productArchiveId") or 0)
            for item in catalog.get("items", [])
            if item.get("isActive") is True and int(item.get("productArchiveId") or 0) > 0
        }
        visible_archive_ids.update(scope_requirement_queryset(
            source_request,
            DevelopmentRequirement.objects.filter(
                deleted_at__isnull=True,
                product_source=DevelopmentRequirement.PRODUCT_SOURCE_ARCHIVE,
                product_scope_level=DevelopmentRequirement.SCOPE_PRODUCT,
                product_archive_id__isnull=False,
            ),
        ).values_list("product_archive_id", flat=True))
        archive_filter = Q(
            product_source=ProductComment.PRODUCT_SOURCE_ARCHIVE,
            product_archive_id__in=visible_archive_ids,
        )
        return ProductComment.objects.filter(
            Q(deleted_at__isnull=True)
            & (archive_filter | Q(product_source=ProductComment.PRODUCT_SOURCE_CUSTOM))
        )

    @staticmethod
    def search_filter(search: str) -> Q:
        query = str(search or "").strip()
        return (Q(content__icontains=query) | Q(author_name_snapshot__icontains=query)
                | Q(author_user_id__icontains=query)) if query else Q()

    @classmethod
    def search_comments(cls, queryset, search: str):
        return queryset.filter(cls.search_filter(search))

    @classmethod
    def counts(cls, request, *, search: str = "") -> list[dict]:
        rows = cls.visible_queryset(request).values(
            "product_source", "product_archive_id", "custom_product_id",
        ).annotate(
            count=Count("id", distinct=True),
            latest_comment_id=Max("id"),
            acceptance_count=Count("acceptances", distinct=True),
            latest_acceptance_id=Max("acceptances__id"),
            matched_count=Count("id", filter=cls.search_filter(search), distinct=True),
        ).order_by()
        return [
            {
                "productSource": row["product_source"],
                "productId": row["product_archive_id"] or row["custom_product_id"],
                "count": row["count"],
                "matchedCount": row["matched_count"],
                "revision": cls.state_revision(
                    row["count"],
                    row["latest_comment_id"],
                    row["acceptance_count"],
                    row["latest_acceptance_id"],
                ),
            }
            for row in rows
        ]

    @staticmethod
    def state_revision(count, latest_comment_id, acceptance_count, latest_acceptance_id) -> str:
        return ":".join(str(int(value or 0)) for value in (
            count,
            latest_comment_id,
            acceptance_count,
            latest_acceptance_id,
        ))

    @classmethod
    def target_state(cls, request, target: dict) -> dict:
        reader_id = cls.reader_user_id(request)
        active_comments = cls.comments_for_target(target)
        aggregate = active_comments.aggregate(
            count=Count("id", distinct=True),
            latest_comment_id=Max("id"),
            acceptance_count=Count("acceptances", distinct=True),
            latest_acceptance_id=Max("acceptances__id"),
        )
        return {
            "commentCount": aggregate["count"],
            "revision": cls.state_revision(
                aggregate["count"],
                aggregate["latest_comment_id"],
                aggregate["acceptance_count"],
                aggregate["latest_acceptance_id"],
            ),
            "readerUserId": reader_id,
        }

    @classmethod
    @transaction.atomic
    def create(cls, request, data: dict) -> tuple[ProductComment, dict]:
        target = cls.resolve_target(request, data["productSource"], data["productId"])
        context = actor_context(request)
        comment = ProductComment.objects.create(
            **target,
            content=data["content"],
            author_user_id=actor_id(request)[:64],
            author_name_snapshot=actor_name(request)[:128],
            author_actor_user_id=(context["actor_user_id"] or context["subject_user_id"])[:64],
        )
        record_audit_change(
            request,
            object_type="product_comment",
            object_id=comment.pk,
            object_label_snapshot=comment.product_name_snapshot,
            action="create",
            summary=comment.product_name_snapshot,
            after=_comment_snapshot(comment),
        )
        return comment, cls.target_state(request, target)

    @classmethod
    def is_own(cls, comment: ProductComment, request) -> bool:
        return cls.reader_user_id(request) == comment.author_actor_user_id

    @classmethod
    def is_accepted_by_reader(cls, comment: ProductComment, request) -> bool:
        reader_id = cls.reader_user_id(request)
        return any(
            acceptance.acceptor_actor_user_id == reader_id
            for acceptance in _acceptance_records(comment)
        )

    @staticmethod
    def has_acceptances(comment: ProductComment) -> bool:
        return bool(_acceptance_records(comment))

    @staticmethod
    def acceptance_records(comment: ProductComment) -> list[ProductCommentAcceptance]:
        return _acceptance_records(comment)

    @classmethod
    def can_accept(cls, comment: ProductComment, request) -> bool:
        return bool(
            not cls.is_own(comment, request)
            and not cls.is_accepted_by_reader(comment, request)
        )

    @classmethod
    def can_complete(cls, comment: ProductComment, request) -> bool:
        return bool(cls.has_acceptances(comment) and cls.is_own(comment, request))

    @classmethod
    def can_delete(cls, comment: ProductComment, request) -> bool:
        if cls.is_own(comment, request):
            return True
        principal = principal_from_request(request)
        return bool(principal and principal.can_use_system_admin)

    @classmethod
    def locked_comment_and_target(cls, request, comment_id) -> tuple[ProductComment, dict]:
        comment = ProductComment.objects.select_for_update().filter(
            pk=comment_id,
            deleted_at__isnull=True,
        ).first()
        if comment is None:
            raise DomainError("留言不存在", code="PRODUCT_COMMENT_NOT_FOUND", status_code=404)
        target_id = comment.product_archive_id or comment.custom_product_id
        target = cls.resolve_target(request, comment.product_source, target_id)
        return comment, target

    @classmethod
    @transaction.atomic
    def accept(cls, request, comment_id) -> tuple[ProductComment, dict, bool]:
        comment, target = cls.locked_comment_and_target(request, comment_id)
        reader_id = cls.reader_user_id(request)
        if reader_id == comment.author_actor_user_id:
            raise DomainError(
                "不能受理自己发布的留言",
                code="PRODUCT_COMMENT_SELF_ACCEPT_FORBIDDEN",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        before = _comment_snapshot(comment)
        _acceptance, created = ProductCommentAcceptance.objects.get_or_create(
            comment=comment,
            acceptor_actor_user_id=reader_id,
            defaults={
                "acceptor_user_id": actor_id(request)[:64],
                "acceptor_name_snapshot": actor_name(request)[:128],
                "accepted_at": timezone.now(),
            },
        )
        if not created:
            return comment, cls.target_state(request, target), False
        _clear_acceptance_records(comment)
        record_audit_change(
            request,
            object_type="product_comment",
            object_id=comment.pk,
            object_label_snapshot=comment.product_name_snapshot,
            action="accept",
            summary=comment.product_name_snapshot,
            before=before,
            after=_comment_snapshot(comment),
        )
        return comment, cls.target_state(request, target), True

    @classmethod
    @transaction.atomic
    def complete(cls, request, comment_id) -> tuple[ProductComment, dict]:
        comment, target = cls.locked_comment_and_target(request, comment_id)
        if not cls.is_own(comment, request):
            raise DomainError(
                "只有留言者可以确认完成",
                code="PRODUCT_COMMENT_COMPLETE_FORBIDDEN",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if not cls.has_acceptances(comment):
            raise DomainError(
                "留言尚未受理",
                code="PRODUCT_COMMENT_NOT_ACCEPTED",
                status_code=status.HTTP_409_CONFLICT,
            )

        before = _comment_snapshot(comment)
        comment.deleted_at = timezone.now()
        comment.save(update_fields=["deleted_at"])
        record_audit_change(
            request,
            object_type="product_comment",
            object_id=comment.pk,
            object_label_snapshot=comment.product_name_snapshot,
            action="complete",
            summary=comment.product_name_snapshot,
            before=before,
            after=_comment_snapshot(comment),
        )
        return comment, cls.target_state(request, target)

    @classmethod
    @transaction.atomic
    def delete(cls, request, comment_id) -> tuple[ProductComment, dict]:
        comment, target = cls.locked_comment_and_target(request, comment_id)
        if not cls.can_delete(comment, request):
            raise DomainError("无权删除该留言", code="PRODUCT_COMMENT_DELETE_FORBIDDEN", status_code=status.HTTP_403_FORBIDDEN)
        before = _comment_snapshot(comment)
        comment.deleted_at = timezone.now()
        comment.save(update_fields=["deleted_at"])
        record_audit_change(
            request,
            object_type="product_comment",
            object_id=comment.pk,
            object_label_snapshot=comment.product_name_snapshot,
            action="delete",
            summary=comment.product_name_snapshot,
            before=before,
        )
        return comment, cls.target_state(request, target)
