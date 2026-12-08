"""Authenticated service reads for product archive, procurement and warehouse consumers."""
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .service_auth import InternalServiceAuthError, validate_internal_service_request
from .models import ProductArchiveProduct, ProductArchiveStandardBom, BomMigrationState
from . import domain

ALLOWED_SERVICES=('product-archive-backend','procurement-management-backend','warehouse-management-backend','production-scheduling-backend')


def _json_response(payload,status=200):
    return JsonResponse(payload,status=status,json_dumps_params={'ensure_ascii':False})


def _require_catalog_access(request,allowed_services=None):
    try:
        identity=validate_internal_service_request(request,allowed_services=allowed_services or ALLOWED_SERVICES)
        if not BomMigrationState.objects.filter(pk=1).exists():
            return None,_json_response({'ok':False,'error':'BOM模块尚未迁移'},503)
        return identity,None
    except InternalServiceAuthError as exc:
        return None,_json_response({'ok':False,'code':exc.code,'error':str(exc)},exc.status_code)


def readonly(payload):
    if isinstance(payload, dict):
        return {key: False if key == 'canEdit' else readonly(value) for key, value in payload.items()}
    if isinstance(payload, list):
        return [readonly(value) for value in payload]
    return payload


def boms(request):
    _,denied=_require_catalog_access(request, allowed_services=('product-archive-backend',))
    if denied is not None:return denied
    if request.method!='GET':return domain.method_not_allowed()
    try:
        ids=[int(value) for value in request.GET.get('productIds','').split(',') if value]
        if not ids or len(ids)>200 or any(value<=0 for value in ids):raise ValueError()
    except ValueError:return domain.bad_request('productIds须为1至200个产品编号')
    products=ProductArchiveProduct.objects.filter(pk__in=ids)
    by_id={bom.product_id:bom for bom in ProductArchiveStandardBom.objects.filter(product_id__in=ids)}
    return _json_response(readonly({'ok':True,'source':'material-management','items':[
        {'productId':product.pk,'bom':domain.standard_bom_to_dict(by_id[product.pk],include_structure=True) if product.pk in by_id else None,
         'bomRows':domain.product_bom_material_rows_to_dicts(product),
         'bomCombinationRows':domain.product_bom_combination_rows_to_dicts(product)} for product in products]}))


def status(request):
    try:
        validate_internal_service_request(request, allowed_services=('product-archive-backend',))
    except InternalServiceAuthError as exc:
        return _json_response({'ok': False, 'code': exc.code, 'error': str(exc)}, exc.status_code)
    if request.method != 'GET':
        return domain.method_not_allowed()
    from ..models import AppConfigurationRevision
    state = BomMigrationState.objects.filter(pk=1).first()
    return _json_response({'ok': True, 'digest': state.digest if state else None,
        'counts': state.manifest.get('counts', {}) if state else {},
        'sourceFrozenAt': state.manifest.get('sourceFrozenAt') if state else None,
        'active': AppConfigurationRevision.objects.filter(key='bom:write-owner', revision=2).exists()})


@csrf_exempt
def revoke_freeze(request):
    """Fence an abandoned source freeze before the source can accept writes again."""
    from django.db import transaction
    from django.utils.dateparse import parse_datetime
    from ..models import AppConfigurationRevision
    from .support import freeze_revocation_key
    try:
        validate_internal_service_request(request, allowed_services=('product-archive-backend',))
    except InternalServiceAuthError as exc:
        return _json_response({'ok': False, 'code': exc.code, 'error': str(exc)}, exc.status_code)
    if request.method != 'POST':
        return domain.method_not_allowed()
    payload = domain.parse_body(request)
    frozen_at = (payload or {}).get('sourceFrozenAt')
    try:
        valid = isinstance(frozen_at, str) and len(frozen_at) <= 64 and parse_datetime(frozen_at) is not None
    except ValueError:
        valid = False
    if not valid:
        return domain.bad_request('冻结凭证无效')
    with transaction.atomic():
        AppConfigurationRevision.objects.get_or_create(key='bom:write-owner')
        owner = AppConfigurationRevision.objects.select_for_update().get(key='bom:write-owner')
        if owner.revision == 2:
            return domain.bad_request('新系统已开放写入，禁止回退旧库', status=409)
        AppConfigurationRevision.objects.get_or_create(key=freeze_revocation_key(frozen_at))
    return _json_response({'ok': True, 'revoked': True, 'sourceFrozenAt': frozen_at})
