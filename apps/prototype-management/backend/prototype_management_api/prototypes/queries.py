from django.db.models import Count, OuterRef, Prefetch, Q, Subquery
from .models import PrototypeRequirement, PrototypeVersion, PrototypeAttachment
from .constants import MAX_DATABASE_ID
from ..shared.errors import ApiError


def _versions_query():
    return PrototypeVersion.objects.prefetch_related(Prefetch(
        "attachments", queryset=PrototypeAttachment.objects.defer("content"),
    ))


def _get_requirement(pk, *, lock=False):
    if not 0 < pk <= MAX_DATABASE_ID:
        return None
    query = (PrototypeRequirement.objects.select_for_update() if lock else
             PrototypeRequirement.objects.all())
    return query.filter(pk=pk).first()


def requirement_list(filters, *, deleted=False):
    query = PrototypeRequirement.objects.filter(deleted_at__isnull=not deleted)
    keyword = (filters.get("q") or "").strip()[:200]
    if keyword:
        query = query.filter(Q(name__icontains=keyword) | Q(customer__icontains=keyword)
                             | Q(description__icontains=keyword) | Q(remarks__icontains=keyword))
    status = filters.get("status")
    if status:
        if status not in PrototypeRequirement.Status.values:
            raise ApiError("状态筛选无效", status=400, code="INVALID_STATUS")
        query = query.filter(status=status)
    order = {"updated_desc": "-updated_at", "updated_asc": "updated_at", "name_asc": "name"}.get(filters.get("sort", "updated_desc"))
    if order is None:
        raise ApiError("排序参数无效", status=400, code="INVALID_SORT")
    try:
        page = max(1, min(int(filters.get("page", 1)), 100000))
        size = max(1, min(int(filters.get("pageSize", 20)), 100))
    except (ValueError, TypeError):
        raise ApiError("分页参数无效", status=400, code="INVALID_PAGE")
    total = query.count()
    pages = max(1, (total + size - 1) // size)
    page = min(page, pages)
    latest = PrototypeVersion.objects.filter(requirement=OuterRef("pk"), deleted_at__isnull=True).order_by("-number")
    rows = list(query.annotate(
        latest_id=Subquery(latest.values("pk")[:1]),
        version_count=Count("versions", filter=Q(versions__deleted_at__isnull=True)),
    ).order_by(order, "-id")[(page - 1) * size:page * size])
    latest_by_id = {v.pk: v for v in _versions_query().filter(pk__in=[r.latest_id for r in rows if r.latest_id])}
    return rows, latest_by_id, {"total": total, "page": page, "pageSize": size, "totalPages": pages}
