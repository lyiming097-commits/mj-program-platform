"""Domain endpoints run existing business contracts against independent tables."""
from contextlib import nullcontext
from django.http import JsonResponse
from django.urls import resolve, Resolver404
from django.views.decorators.csrf import csrf_exempt
from . import DOMAIN_MODULES, BY_SLUG
from .context import installed, permission_scope, mutation_scope
from .parameter_storage import TEMPLATE_RESOURCES, domain_materials_installed, installed as parameters_installed
from .certificate_storage_v1 import installed as certificates_installed

# Shared libraries and global administration retain their original endpoints.
DOMAIN_RESOURCES = {
    'bootstrap', 'categories', 'product-field-permissions', 'price-factor-defaults',
    'price-review-preferences', 'product-list-preferences', 'product-thumbnails',
    'products', 'files', 'history', 'recycle', 'price-change-settings',
    'price-change-flows', 'price-change-products', 'price-workflow',
    'price-submissions', 'price-releases', 'price-modifications',
    'product-parameters', 'product-parameter-bindings', 'commodities',
    'certificates', 'certificate-bindings',
} | TEMPLATE_RESOURCES
SCOPED_ONLY_RESOURCES = {'product-list-views'}


def error(message, status=400, code='DOMAIN_REQUEST_INVALID'):
    return JsonResponse({'ok': False, 'error': message, 'code': code}, status=status)


def module_list(request):
    from .. import views
    if request.method != 'GET':
        return views.method_not_allowed()
    if not views.request_user_id(request):
        return error('请先登录', 401)
    if not installed():
        return error('产品域拆分尚未发布', 503, 'DOMAIN_STORAGE_NOT_READY')
    items = []
    for slug, name, _schema in DOMAIN_MODULES:
        with permission_scope(request, slug):
            permissions = views.effective_product_field_permissions(request, name)
            if views.request_is_product_archive_admin(request) or views.product_permission_has_visible_product_field(permissions):
                items.append({'id': slug, 'name': name, 'canManage': views.request_is_product_archive_admin(request)})
    return JsonResponse({
        'ok': True, 'version': 1, 'items': items, 'fixed': True,
        'capabilities': {'domainMaterials': domain_materials_installed(), 'domainCertificates': certificates_installed()},
    })


def validate_request(request, slug, resource):
    """Validate boundaries before a bulk settings/category write can delete rows."""
    from .. import views
    from ..models import ProductArchiveCategory
    name = BY_SLUG[slug][0]
    if request.GET.get('productDomain') not in (None, '', name):
        return error('不能查询其他产品域的数据', 403)
    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        return None
    if not (request.content_type or '').startswith('application/json'):
        return None
    data = views.parse_body(request)
    if not isinstance(data, dict):
        return error('请求内容须为对象')
    product = data.get('product', data)
    if isinstance(product, dict) and product.get('productDomain') not in (None, name):
        return error('产品必须属于当前产品域，不能跨域移动', 403)
    if resource == 'categories' and 'items' in data:
        roots = data['items']
        existing = ProductArchiveCategory.objects.filter(parent__isnull=True).first()
        if not isinstance(roots, list) or len(roots) != 1 or not isinstance(roots[0], dict) or roots[0].get('name') != name or not existing or str(roots[0].get('id')) != existing.key:
            return error('产品域已固定，不能新增、删除或改名；请维护域内分类')
    if resource == 'product-field-permissions':
        config = data.get('domainFieldConfig', {})
        if not isinstance(config, dict):
            return error('字段配置必须是对象')
        enabled = config.get('enabledByDomain', {})
        if not isinstance(enabled, dict):
            return error('产品域字段配置必须是对象')
        if any(key != name for key in enabled):
            return error('字段配置只能修改当前产品域', 403)
        groups = data.get('groups', [])
        if not isinstance(groups, list):
            return error('权限组必须是数组')
        for group in groups:
            if not isinstance(group, dict):
                return error('权限组必须是对象')
            permissions = group.get('domainFieldPermissions', {})
            if not isinstance(permissions, dict):
                return error('产品域权限配置必须是对象')
            if any(key != name for key in permissions):
                return error('权限配置只能修改当前产品域', 403)
    return None


@csrf_exempt
def dispatch(request, slug, resource_path):
    from .. import views
    if slug not in BY_SLUG:
        return error('产品域不存在', 404)
    if not views.request_user_id(request):
        return error('请先登录', 401)
    resource = resource_path.split('/')[0]
    if resource not in DOMAIN_RESOURCES and resource not in SCOPED_ONLY_RESOURCES:
        return error('该功能不属于产品域模块', 404)
    if not installed():
        return error('产品域拆分尚未发布', 503, 'DOMAIN_STORAGE_NOT_READY')
    if resource in TEMPLATE_RESOURCES and not parameters_installed():
        return error('产品域参数库尚未发布', 503, 'DOMAIN_PARAMETERS_NOT_READY')
    if resource in {'certificates', 'certificate-bindings'} and not certificates_installed():
        return error('产品域证书库尚未发布', 503, 'DOMAIN_CERTIFICATES_NOT_READY')
    if resource == 'commodities':
        from .commodity_storage import installed as commodities_installed
        if not commodities_installed():
            return error('商品还未拆到产品域', 503, 'DOMAIN_STORAGE_NOT_READY')
    writing = request.method not in ('GET', 'HEAD', 'OPTIONS')
    guard = mutation_scope(local=True) if writing else nullcontext()
    with guard, permission_scope(request, slug):
        if writing and resource in {'commodities', 'products', 'recycle'}:
            from .commodity_storage import installed as commodities_installed, lock_domain_commodity_writes
            if resource == 'commodities' or commodities_installed():
                lock_domain_commodity_writes(slug)
        permissions = views.effective_product_field_permissions(request, BY_SLUG[slug][0])
        if not views.request_is_product_archive_admin(request) and not views.product_permission_has_visible_product_field(permissions):
            return error('没有当前产品域的访问权限', 403)
        denied = validate_request(request, slug, resource)
        if denied is not None:
            return denied
        try:
            match = resolve('/api/product-archive/' + resource_path)
        except Resolver404:
            return error('功能不存在', 404)
        response = match.func(request, *match.args, **match.kwargs)
        if getattr(response, 'streaming', False):
            # Keep downloads lazy, retain FileResponse/resource cleanup and scope
            # only each iterator advance. No transaction remains open while a
            # slow client consumes a chunk or while the server closes resources.
            content = iter(response.streaming_content)
            def scoped_content():
                while True:
                    with permission_scope(request, slug):
                        try:
                            chunk = next(content)
                        except StopIteration:
                            return
                    yield chunk
            response.streaming_content = scoped_content()
        response['X-Product-Domain'] = slug
        response['Cache-Control'] = 'private, no-store'
        return response
