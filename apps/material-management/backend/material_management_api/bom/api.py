"""HTTP boundary for the migrated BOM module."""
from functools import wraps
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from ..org_client import AuthOrgClientError
from . import domain, support
from .models import BomMigrationState, ProductArchiveProduct, ProductArchiveHistory


def endpoint(fn):
    @csrf_exempt
    @wraps(fn)
    def wrapped(request, *args, **kwargs):
        try:
            if not BomMigrationState.objects.filter(pk=1).exists():
                return JsonResponse({'ok': False, 'code': 'BOM_MIGRATION_REQUIRED', 'error': 'BOM模块的数据迁移尚未完成'}, status=503)
            if request.method not in ('GET', 'HEAD', 'OPTIONS'):
                from django.db import transaction
                from ..models import AppConfigurationRevision
                with transaction.atomic():
                    state = AppConfigurationRevision.objects.select_for_update().filter(key='bom:write-owner').first()
                    if state is None or state.revision != 2:
                        return JsonResponse({'ok': False, 'error': 'BOM迁移正在核验，尚未开放修改'}, status=503)
                    return fn(request, *args, **kwargs)
            return fn(request, *args, **kwargs)
        except support.ProductDirectoryUnavailable as exc:
            return JsonResponse({'ok': False, 'code': 'PRODUCT_DIRECTORY_UNAVAILABLE', 'error': exc.message}, status=exc.status)
        except AuthOrgClientError:
            return JsonResponse({'ok': False, 'error': '组织权限暂时不可用，请稍后重试'}, status=503)
    return wrapped


@endpoint
def capabilities(request):
    return JsonResponse({'ok': True, 'migrated': True, 'canView': support.request_can_view_bom(request),
        'canMaintain': support.request_can_maintain_bom(request), 'canManage': support.request_is_product_archive_admin(request)})


@endpoint
def products(request, pk=None):
    if request.method != 'GET':
        return domain.method_not_allowed()
    denied = domain.bom_permission(request)
    if denied is not None:
        return denied
    directory = support.refresh_product_references(request)
    if pk is not None:
        item = ProductArchiveProduct.objects.filter(pk=pk).first()
        if item is None or pk not in directory:
            return domain.bad_request('产品不存在或无访问权限', status=404)
        return JsonResponse({'ok': True, 'item': support.product_detail_to_dict(item, request=request)})
    rows = list(directory.values())
    for key in ['productDomain', 'levelTwo', 'category', 'levelFour']:
        if request.GET.get(key):
            rows = [r for r in rows if r.get(key) == request.GET[key]]
    query = request.GET.get('q', '').strip().casefold()
    if query:
        rows = [r for r in rows if query in ' '.join(str(r.get(k) or '') for k in ['name','model','kingdeeCode']).casefold()]
    try:
        size = min(200, max(1, int(request.GET.get('pageSize', 50))))
        pages = max(1, (len(rows)+size-1)//size)
        page = min(pages, max(1, int(request.GET.get('page', 1))))
    except (ValueError, TypeError):
        return domain.bad_request('分页参数无效')
    return JsonResponse({'ok': True, 'items': rows[(page-1)*size:page*size], 'page': page, 'pageSize': size, 'total': len(rows), 'totalPages': pages})


@endpoint
def history(request):
    if request.method != 'GET':
        return domain.method_not_allowed()
    denied = domain.bom_permission(request)
    if denied is not None:
        return denied
    target_type, target_id = request.GET.get('targetType', ''), request.GET.get('targetId', '')
    if target_type not in ('baseBomMaterial', 'baseBom', 'product') or not target_id.isdigit():
        return domain.bad_request('请指定物料或产品记录')
    if target_type == 'product' and int(target_id) not in support.fetch_product_references(request):
        return domain.bad_request('当前无该产品管理范围', status=403)
    rows = ProductArchiveHistory.objects.filter(target_type=target_type, target_id=target_id)
    return JsonResponse({'ok': True, 'items': [support.history_to_dict(row, request) for row in rows[:100]]})


@endpoint
def permission_directory(request):
    from ..org_client import get_auth_organization_snapshot
    from ..views import build_auth_department_tree
    denied = support.require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    departments, employees, revision = get_auth_organization_snapshot()
    return JsonResponse({'ok': True, 'departments': build_auth_department_tree(departments), 'employees': employees, 'orgRevision': revision})


@csrf_exempt
@endpoint
def retired_binding(request, **kwargs):
    denied = domain.bom_permission(request)
    if denied is not None:
        return denied
    return domain.bad_request('请通过产品BOM结构维护物料，旧绑定及单独导入入口已停用', status=409)


def legacy_endpoint(view):
    """Stop old clients writing the retired UUID catalog once transfer completes."""
    from django.db import transaction
    from ..models import CatalogSettings
    @csrf_exempt
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        with transaction.atomic():
            CatalogSettings.objects.get_or_create(pk=1)
            CatalogSettings.objects.select_for_update().get(pk=1)
            if BomMigrationState.objects.filter(pk=1).exists():
                return JsonResponse({'ok': False, 'code': 'BOM_MODULE_MOVED',
                    'error': 'BOM模块已迁移，请刷新后使用新的BOM管理页面'}, status=410)
            return view(request, *args, **kwargs)
    return wrapped
