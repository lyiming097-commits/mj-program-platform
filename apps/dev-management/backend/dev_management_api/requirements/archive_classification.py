"""Archive classification is derived from saved software-product links, never names.

Writers acquire this transaction lock before catalog/requirement/identity locks.
Readers only describe the saved links; they never reconcile historical data.
"""
import hashlib
import json
from functools import wraps

from django.db import connection, transaction
from django.db.models import Q


def lock_archive_classification():
    if connection.vendor == "postgresql":
        key = int.from_bytes(hashlib.sha256(b"dev-management:archive-classification:v1").digest()[:8], "big", signed=True)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [key])


def classification_writer(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        lock_archive_classification()
        item = kwargs.get("item")
        if item is not None:
            from .product_transfer import _lock_related_parents
            _lock_related_parents(item)
        elif kwargs.get("requirement_ids"):
            from .models import DevelopmentRequirement
            from .product_transfer import _lock_related_parents
            for item in DevelopmentRequirement.objects.filter(pk__in=kwargs["requirement_ids"]).order_by("pk"):
                _lock_related_parents(item)
        return fn(*args, **kwargs)
    return wrapped


def software_links():
    from ..catalogs.models import SoftwareProductArchiveLink
    # Deliberately not filtered by activation or the operator's product visibility.
    return SoftwareProductArchiveLink.objects.filter(
        product__deleted_at__isnull=True, product__kind="product",
        product__tree__deleted_at__isnull=True, product__tree__product_type="software",
    )


def archive_scope(value):
    from ..catalogs.archive_links import normalize_scope
    if isinstance(value, dict):
        get = value.get
    else:
        get = lambda key, default=None: getattr(value, key, default)
    return normalize_scope({
        "productScopeLevel": get("product_scope_level", get("productScopeLevel")),
        "productArchiveId": get("product_archive_id", get("productArchiveId")),
        "productDomain": get("product_domain_name", get("productDomain")),
        "productCategoryA": get("product_category_a_name", get("productCategoryA")),
        "productCategoryB": get("product_category_b_name", get("productCategoryB")),
    })


def archive_kind(value):
    from ..catalogs.archive_links import scope_key
    from ..shared.exceptions import DomainError
    source = value.get("product_source", value.get("productSource", "archive")) if isinstance(value, dict) else value.product_source
    if source != "archive":
        return "hardware"
    try:
        key = scope_key(archive_scope(value))
    except DomainError:
        # Legacy rows may have incomplete archive snapshots. No valid saved
        # association can match them, so keep them classified as hardware.
        return "hardware"
    return "software" if software_links().filter(scope_key=key).exists() else "hardware"


def classification_metadata(request, catalog=None):
    from ..catalogs.archive_links import catalog_context, visible_scope
    scopes = {link.scope_key: archive_scope(link.scope) for link in software_links().order_by("scope_key")}
    allowed, visible_catalog = catalog_context(request, {}) if catalog is None else catalog
    scopes = [scope for scope in scopes.values() if visible_scope(scope, allowed, visible_catalog)]
    # Hash only visible identities: no count, product ID or change timing leaks.
    revision = hashlib.sha256(json.dumps(scopes, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"softwareRequirementScopes": scopes, "classificationRevision": revision}


def waiting_for_review(item):
    from .models import DevelopmentRequirement
    from .product_transfer import origin_for
    from .review_results import current_review_result
    if not isinstance(item, DevelopmentRequirement):
        return False
    if item.stage in {"待审核", "已驳回"}:
        return True
    origin = origin_for(item)
    return bool(origin and origin.origin_app == "maijie-mall" and current_review_result(item.pk) != "通过")


def target_kind(item):
    return "hardware" if waiting_for_review(item) else archive_kind(item)


@transaction.atomic
def reconcile_requirement(item, request):
    """Use the normal transfer, relation, identity, permission and audit machinery."""
    from .models import DevelopmentRequirement
    from .product_transfer import change_product
    lock_archive_classification()
    if item.product_source != "archive":
        return item
    kind = target_kind(item)
    current = "hardware" if isinstance(item, DevelopmentRequirement) else "software"
    if current == kind:
        return item
    scope = {field: getattr(item, field) for field in (
        "product_source", "product_scope_level", "product_archive_id", "product_domain_name",
        "product_category_a_name", "product_category_b_name", "product_name_snapshot",
    )}
    scope["custom_scope_node_id"] = None
    converted, _ = change_product(
        source_kind=current, source_id=item.pk, request=request,
        data={"expected_updated_at": item.updated_at}, _classified_scope=(kind, scope),
    )
    converted._classification_source_id = item.pk
    return converted


def reconcile_scopes(scopes, request):
    from ..catalogs.archive_links import scope_query
    from .models import DevelopmentRequirement
    from ..software_defects.models import SoftwareDefect
    query = Q(pk__in=[])
    for scope in scopes:
        query |= scope_query(scope)
    # Materialize the original active rows before any counterpart is restored.
    items = [*DevelopmentRequirement.objects.filter(query, deleted_at__isnull=True).order_by("pk"),
             *SoftwareDefect.objects.filter(query, deleted_at__isnull=True).order_by("pk")]
    for item in items:
        reconcile_requirement(item, request)


def reconcile_removed_scopes(scopes, request):
    """Only final reference removal changes a scope's kind."""
    from ..catalogs.archive_links import scope_key
    remaining = set(software_links().values_list("scope_key", flat=True))
    reconcile_scopes([scope for scope in scopes if scope_key(scope) not in remaining], request)
