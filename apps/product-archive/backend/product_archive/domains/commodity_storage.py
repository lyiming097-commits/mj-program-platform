"""Runtime routing for domain-owned commodities and their legacy URLs."""
from contextlib import contextmanager

from django.db import connection

from . import BY_NAME, BY_SLUG
from .context import MUTATION_LOCK, current_domain, mutation_scope, storage_scope


def installed():
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('pa_identity.product_archive_commodity') IS NOT NULL")
        return cursor.fetchone()[0]


def new_commodity_domain(payload):
    """Derive the legacy collection POST's scope from all requested products."""
    from ..commodity_service import COMMODITY_MAX_PRODUCTS, CommodityValidationError, positive_int

    raw_ids = payload.get("productIds")
    if not isinstance(raw_ids, list) or not 0 < len(raw_ids) <= COMMODITY_MAX_PRODUCTS:
        raise CommodityValidationError("商品至少需要一个有效的下属产品")
    ids = {positive_int(value, "产品编号") for value in raw_ids}
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT domain_slug FROM pa_identity.product_archive_product WHERE id = ANY(%s)",
            [list(ids)],
        )
        rows = cursor.fetchall()
    slugs = {slug for (slug,) in rows}
    if len(slugs) > 1:
        raise CommodityValidationError("一个商品只能绑定同一产品域的产品")
    if len(rows) != len(ids) or not slugs:
        raise CommodityValidationError("商品下属产品不存在或当前不可用")
    return slugs.pop()


def visible_legacy_commodity_ids(domain_names):
    """Apply owner scope even to commodities with only archived bindings."""
    if current_domain() is not None or domain_names is None or not installed():
        return None
    slugs = [BY_NAME[name] for name in domain_names if name in BY_NAME]
    if not slugs:
        return []
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM pa_identity.product_archive_commodity WHERE domain_slug = ANY(%s)",
            [slugs],
        )
        return [pk for (pk,) in cursor.fetchall()]


def lock_domain_commodity_writes(slug):
    """Serialize product and commodity mutations that lock their rows in opposite order."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(%s, %s)",
            [MUTATION_LOCK[0], MUTATION_LOCK[1] + 1 + list(BY_SLUG).index(slug)],
        )


@contextmanager
def maintenance_scope(domain_name):
    if not installed():
        yield
        return
    slug = BY_NAME[domain_name]
    with mutation_scope(local=True), storage_scope(slug):
        lock_domain_commodity_writes(slug)
        yield
