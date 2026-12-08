"""Route scoped parameter templates and legacy calls through their owners."""

from contextlib import contextmanager

from django.db import connection

from . import BY_NAME, BY_SLUG
from .context import current_domain, permission_scope, public_storage, storage_scope


TEMPLATE_RESOURCES = {"parameters", "parameter-bindings"}
PARAMETER_RESOURCES = TEMPLATE_RESOURCES | {"product-parameters", "product-parameter-bindings"}


def installed():
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('pa_identity.product_archive_parameter') IS NOT NULL")
        return cursor.fetchone()[0]


@contextmanager
def product_parameter_detail_scope(product):
    """Use the physical parameter tables for an unscoped product detail."""
    slug = BY_NAME.get(product.product_domain)
    if current_domain() is None and slug and installed():
        with storage_scope(slug):
            yield True
    else:
        yield False


def legacy_shared_parameter_bindings(source_codes):
    # The initial split kept copies without a product FK in this physical
    # table. Their product IDs can still appear in a template's old response.
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT id, source_parameter_code, product_id, payload->>'productId'
            FROM pa_shared.product_archive_product_parameter
            WHERE deleted_at IS NULL AND source_parameter_code = ANY(%s)
        """, [list(source_codes)])
        return cursor.fetchall()


def remap_legacy_shared_parameter_source(old_code, new_code):
    if current_domain() is None or not installed():
        return
    # The compatibility table retains pre-split copies without a product FK.
    # Update their reference in the same transaction as the domain template.
    with connection.cursor() as cursor:
        cursor.execute("""
            UPDATE pa_shared.product_archive_product_parameter
            SET source_parameter_code = CASE WHEN source_parameter_code IS NULL
                    THEN NULL ELSE %s END,
                payload = CASE WHEN jsonb_typeof(payload) = 'object'
                    THEN jsonb_set(payload, '{sourceParameterId}', to_jsonb(%s::text))
                    ELSE payload END,
                updated_at = statement_timestamp()
            WHERE source_parameter_code = %s
               OR (source_parameter_code IS NULL AND payload->>'sourceParameterId' = %s)
        """, [new_code, new_code, old_code, old_code])


def domain_materials_installed():
    from .commodity_storage import installed as commodities_installed

    return installed() and commodities_installed()


@public_storage
def _legacy_code_exists(code):
    from ..models import ProductArchiveParameter, ProductArchiveProductParameter

    return (ProductArchiveParameter.objects.filter(code=code).exists()
            or ProductArchiveProductParameter.objects.filter(code=code).exists())


def parameter_code_exists(code):
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('pa_identity.parameter_code') IS NOT NULL")
            if cursor.fetchone()[0]:
                cursor.execute("SELECT EXISTS (SELECT 1 FROM pa_identity.parameter_code WHERE code=%s)", [code])
                return cursor.fetchone()[0]
    return _legacy_code_exists(code)


def legacy_parameter_scope(path, data, explicit_scope, *, legacy_assignment=False):
    from ..views import product_id_ints, text
    from .api import error

    resource, *segments = path.rstrip("/").split("/")
    code = segments[0] if segments else ""
    if resource == "parameter-bindings" and isinstance(data, dict):
        code = text(data.get("originalId"))
    owner = None
    if code:
        table = "product_archive_product_parameter" if resource == "product-parameters" else "product_archive_parameter"
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT domain_slug FROM pa_identity.{table} WHERE code=%s", [code])
            row = cursor.fetchone()
        owner = row[0] if row else None
    product_ids = []
    if isinstance(data, dict):
        if resource == "parameter-bindings":
            product_ids = data.get("productIds")
        elif resource in {"product-parameters", "product-parameter-bindings"}:
            product_ids = [data["productId"]] if data.get("productId") else data.get("productIds")
    ids = [pk for pk in product_id_ints(product_ids) if pk <= 9223372036854775807]
    if legacy_assignment and owner == "_shared" and ids:
        return "_shared_assignment", None
    owners = {value for value in (explicit_scope, owner) if value}
    if ids:
        with connection.cursor() as cursor:
            cursor.execute("SELECT DISTINCT domain_slug FROM pa_identity.product_archive_product WHERE id=ANY(%s)", [ids])
            owners.update(slug for slug, in cursor.fetchall())
    if len(owners) > 1:
        return None, error("参数和关联产品必须属于同一产品域", 403)
    return next(iter(owners), None), None


def validate_legacy_shared_copy_assignment(request, code, data, explicit_scope):
    """Allow a legacy copy to take its first owner through the compatibility view."""
    from .. import views
    from .api import error

    ids = views.product_id_ints([*views.product_id_items(data.get("productIds")), data.get("productId")])
    if len(ids) != 1 or ids[0] > 9223372036854775807:
        return error("共享历史参数只能绑定到一个产品", 403)
    with connection.cursor() as cursor:
        cursor.execute("SELECT domain_slug FROM pa_identity.product_archive_product WHERE id=%s", [ids[0]])
        target = cursor.fetchone()
    if not target or (explicit_scope and explicit_scope != target[0]):
        return error("参数和关联产品必须属于同一产品域", 403)
    slug = target[0]
    with permission_scope(request, slug):
        denied = views.require_product_archive_module_edit(request, "parameterInfo", "参数")
    if denied is not None:
        return denied

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT p.product_id, p.source_parameter_code, p.payload->>'productId',
                   coalesce(nullif(p.payload->'productIds', 'null'::jsonb), '[]'::jsonb) <> '[]'::jsonb,
                   p.payload->>'sourceParameterId', p.payload->>'sourceParameterCode',
                   p.payload->>'sourceProductParameterId'
            FROM pa_identity.product_archive_product_parameter i
            JOIN pa_shared.product_archive_product_parameter p ON p.id=i.id
            WHERE i.code=%s AND i.domain_slug='_shared' AND jsonb_typeof(p.payload)='object'
            FOR UPDATE OF i
        """, [code])
        row = cursor.fetchone()
        if not row:
            return error("共享历史参数已变化，请刷新后重试", 409)
        product_id, source_code, payload_product_id, has_product_ids, source_id, source_alias, source_copy = row
        if product_id is not None or views.text(payload_product_id) or has_product_ids:
            return error("已绑定的共享历史参数不能跨产品域移动", 403)
        for table, sources in (
            ("parameter", [source_code, source_id, source_alias, data.get("sourceParameterId"), data.get("sourceParameterCode")]),
            ("product_parameter", [source_copy, data.get("sourceProductParameterId")]),
        ):
            codes = views.unique_text_list(sources)
            if not codes:
                continue
            cursor.execute(
                f"SELECT count(*) FROM pa_identity.product_archive_{table} WHERE code=ANY(%s) AND domain_slug=%s",
                [codes, slug],
            )
            if cursor.fetchone()[0] != len(codes):
                return error("共享历史参数来源必须属于目标产品域", 403)
    return None


def visible_templates(queryset, request):
    """Filter legacy aggregate reads with the same domain field permissions."""
    from .. import views

    if request is None or current_domain() is not None or not installed():
        return queryset
    slugs = ["_shared"]
    for slug, (name, _schema) in BY_SLUG.items():
        with permission_scope(request, slug):
            permissions = views.effective_product_field_permissions(request, name)
            if views.field_permission_is_visible(permissions, "parameterInfo") and (
                views.request_is_product_archive_admin(request)
                or views.product_permission_has_visible_product_field(permissions)
            ):
                slugs.append(slug)
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM pa_identity.product_archive_parameter WHERE domain_slug=ANY(%s)", [slugs])
        ids = [pk for pk, in cursor.fetchall()]
    return queryset.filter(pk__in=ids)
