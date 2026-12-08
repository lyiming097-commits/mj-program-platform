"""Keep legacy product URLs compatible without global configuration writes."""
import re
from django.db import connection
from . import BY_NAME
from .context import installed, mutation_scope
from .api import DOMAIN_RESOURCES, dispatch, error
from .parameter_storage import (
    PARAMETER_RESOURCES, TEMPLATE_RESOURCES, installed as parameters_installed,
    legacy_parameter_scope, validate_legacy_shared_copy_assignment,
)
from .certificate_storage_v1 import installed as certificates_installed


def _record_id(value):
    # Validate before int(): Python limits decimal conversion length, and
    # records outside PostgreSQL's bigint range cannot exist.
    digits = str(value)
    if not digits.isascii() or not digits.isdecimal() or len(digits) > 19:
        return None
    value = int(digits)
    return value if value <= 9223372036854775807 else None


def _record_domain(table, value, column='id'):
    if column == 'id':
        value = _record_id(value)
        if value is None:
            return None
    with connection.cursor() as cursor:
        cursor.execute(f'SELECT domain_slug FROM pa_identity.product_archive_{table} WHERE {column}=%s', [value])
        row = cursor.fetchone()
    return row[0] if row else None


def _certificate_domains(code):
    """Return every physical owner for a legacy certificate code.

    An unbound certificate is copied into every domain by 0102, so a legacy
    code can be ambiguous. Callers must reject that case instead of selecting
    an arbitrary copy.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT DISTINCT domain_slug FROM pa_identity.product_archive_certificate WHERE code=%s ORDER BY domain_slug',
            [str(code)],
        )
        return [row[0] for row in cursor.fetchall()]


def _certificate_payload_domain(data):
    ids = []
    if isinstance(data, dict):
        raw = data.get('productIds', data.get('product_ids', []))
        if isinstance(raw, list):
            ids.extend(_record_id(value) for value in raw)
        owner = _record_id(data.get('ownerProductId', data.get('owner_product_id', '')))
        if owner is not None:
            ids.append(owner)
    ids = sorted({value for value in ids if value is not None})
    if not ids:
        return None, False
    with connection.cursor() as cursor:
        cursor.execute('SELECT id, domain_slug FROM pa_identity.product_archive_product WHERE id=ANY(%s)', [ids])
        rows = cursor.fetchall()
    owners = {row[1] for row in rows}
    resolved_ids = {int(row[0]) for row in rows}
    # Multiple products in the same domain are valid. Only reject when a
    # payload mixes domains or references a product that does not exist.
    if len(owners) > 1 or resolved_ids != set(ids):
        return None, True
    return next(iter(owners)), False


class DomainCompatibilityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        prefix = '/api/product-archive/'
        if not request.path.startswith(prefix) or not installed():
            return self.get_response(request)
        path = request.path[len(prefix):]
        if path.startswith('domains/'):
            return self.get_response(request)
        resource = path.split('/')[0]
        commodity_storage = False
        if resource == 'commodities':
            from .commodity_storage import installed as commodities_installed
            commodity_storage = commodities_installed()
        parameter_storage = resource in PARAMETER_RESOURCES and parameters_installed()
        certificate_storage = resource in {'certificates', 'certificate-bindings'} and certificates_installed()
        slug = BY_NAME.get(request.GET.get('productDomain', ''))
        match = re.match(r'(products|price-change-flows|price-change-products|price-releases|categories)/(\d+)/', path)
        workflow = re.match(r'price-workflow/(?:queue|review)/(\d+)/', path)
        category_key = re.fullmatch(r'categories/by-key/([^/]+)/media/', path)
        commodity_id = re.fullmatch(r'commodities/(\d+)/', path) if commodity_storage else None
        certificate_code = re.fullmatch(r'certificates/([^/]+)/', path) if certificate_storage else None
        if match:
            table = {'products': 'product', 'price-change-flows': 'price_change_flow', 'price-change-products': 'price_change_product',
                     'price-releases': 'price_release', 'categories': 'category'}[match[1]]
            slug = _record_domain(table, match[2])
            if not slug:
                return error('记录不存在', 404)
        elif workflow:
            slug = _record_domain('product', workflow[1])
            if not slug:
                return error('产品不存在', 404)
        elif category_key:
            slug = _record_domain('category', category_key[1], 'key')
            if not slug:
                return error('分类不存在', 404)
        elif commodity_id:
            slug = _record_domain('commodity', commodity_id[1])
            if not slug:
                return error('商品不存在或当前无权查看', 404)
        elif certificate_code:
            owners = _certificate_domains(certificate_code[1])
            if not owners:
                return error('证书不存在', 404)
            if len(owners) != 1:
                return error('证书编号在多个产品域存在，请从产品域模块打开', 409, 'PRODUCT_DOMAIN_REQUIRED')
            slug = owners[0]
        legacy_commodity_creation = commodity_storage and path == 'commodities/' and request.method == 'POST'
        mutating = request.method not in ('GET', 'HEAD', 'OPTIONS')
        data = None
        if mutating and (
            (request.content_type or '').startswith('application/json') or legacy_commodity_creation or parameter_storage
        ):
            from ..views import parse_body
            data = parse_body(request)
            if data is None:
                return error('请求数据格式错误')
            product = data.get('product', data) if isinstance(data, dict) else {}
            if isinstance(product, dict):
                domain = product.get('productDomain', '')
                if not isinstance(domain, str):
                    return error('产品域必须是字符串')
                supplied = BY_NAME.get(domain)
                if slug and supplied and supplied != slug:
                    return error('产品不能跨产品域移动', 403)
                slug = slug or supplied
            if legacy_commodity_creation:
                from ..commodity_service import CommodityValidationError
                from .commodity_storage import new_commodity_domain
                if not isinstance(data, dict):
                    return error('请求内容须为对象')
                try:
                    owner = new_commodity_domain(data)
                except CommodityValidationError as exc:
                    return error(str(exc))
                if slug and slug != owner:
                    return error('一个商品只能绑定同一产品域的产品', 403)
                slug = owner
            if resource == 'certificate-bindings' and isinstance(data, dict):
                product_id = _record_id(data.get('productId'))
                slug = _record_domain('product', product_id) if product_id is not None else slug
                if not slug:
                    return error('证书绑定必须指定产品域产品', 409, 'PRODUCT_DOMAIN_REQUIRED')
            elif resource == 'certificates' and request.method == 'POST' and isinstance(data, dict):
                owner, mixed = _certificate_payload_domain(data)
                if mixed:
                    return error('证书只能绑定同一产品域的产品', 409)
                slug = slug or owner
                if not slug:
                    return error('新增证书必须从产品域模块操作', 409, 'PRODUCT_DOMAIN_REQUIRED')
            # Older clients submit a batch of product IDs without a domain.
            # Derive one owner, then let the normal domain handler validate the
            # complete payload. Never run a mixed batch with public settings.
            if not slug and resource in {'price-change-flows', 'price-submissions', 'price-releases', 'price-workflow'} and isinstance(data, dict):
                entries = data.get('products', data.get('items'))
                if isinstance(entries, list) and entries:
                    if len(entries) > (200 if resource == 'price-change-flows' else 10000):
                        return error('本次价格操作的产品数量过多')
                    ids = {_record_id(row.get('productId')) for row in entries if isinstance(row, dict)}
                    ids.discard(None)
                    with connection.cursor() as cursor:
                        cursor.execute('SELECT DISTINCT domain_slug FROM pa_identity.product_archive_product WHERE id=ANY(%s)', [list(ids)])
                        owners = {row[0] for row in cursor.fetchall()}
                    if len(owners) > 1:
                        return error('一次价格操作只能包含同一产品域的产品', 409)
                    if owners:
                        slug = owners.pop()
        if parameter_storage:
            assignment = re.fullmatch(r'product-parameters/([^/]+)/', path) if request.method in ('PUT', 'PATCH') else None
            inferred, denied = legacy_parameter_scope(path, data, slug, legacy_assignment=bool(assignment))
            if denied is not None:
                return denied
            if inferred == '_shared_assignment':
                with mutation_scope(local=False):
                    denied = validate_legacy_shared_copy_assignment(request, assignment[1], data, slug)
                    return denied if denied is not None else self.get_response(request)
            slug = inferred
            if slug == '_shared':
                # Pre-split records with no owner remain accessible by their
                # existing identifiers. They never enter a scoped library.
                slug = None
            elif resource in TEMPLATE_RESOURCES and mutating and not slug:
                return error('请从对应产品域模块维护参数', 409, 'PRODUCT_DOMAIN_REQUIRED')
        if (slug and resource in DOMAIN_RESOURCES
            and (resource != 'commodities' or commodity_storage)
            and (resource not in {'certificates', 'certificate-bindings'} or certificate_storage)
            and (resource not in TEMPLATE_RESOURCES or parameter_storage)):
            return dispatch(request, slug, path)
        blocked = {'categories', 'replace-all', 'price-factor-defaults', 'price-change-settings', 'price-change-flows',
                   'price-change-products', 'price-workflow', 'price-modifications', 'price-releases', 'price-submissions', 'products'}
        blocked.update({'certificates', 'certificate-bindings'})
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and resource in blocked:
            return error('请从对应产品域模块执行此操作', 409, 'PRODUCT_DOMAIN_REQUIRED')
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            with mutation_scope(local=False):
                return self.get_response(request)
        return self.get_response(request)
