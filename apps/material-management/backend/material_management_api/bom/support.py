"""Local identity, audit and product-reference adapters for the extracted BOM module."""
import json
import os
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from django.http import JsonResponse
from django.utils import timezone
from platform_auth.client import extract_request_auth_token
from ..models import AppConfigurationRevision
from ..org_client import get_auth_user_department_scope
from .models import ProductArchiveProduct, ProductArchiveHistory, ProductArchiveBomPermission, BomMigrationState


class ProductDirectoryUnavailable(Exception):
    def __init__(self, message, status=503):
        self.message, self.status = message, status


def request_user_id(request):
    return str(getattr(request, 'auth_user_id', '') or '').strip()


def request_product_archive_subject(request, include_departments=False):
    user_id = request_user_id(request)
    if not hasattr(request, '_bom_subject') or (include_departments and not getattr(request, '_bom_subject_has_departments', False)):
        scope = get_auth_user_department_scope(user_id) if user_id and include_departments else {}
        request._bom_subject = {'userId': user_id, 'departmentIds': set(scope.get('directDepartmentIds', [])),
                                'ancestorDepartmentIds': set(scope.get('ancestorDepartmentIds', []))}
        request._bom_subject_has_departments = include_departments
    return request._bom_subject


def permission_scopes_match_subject(scopes, subject, request=None):
    scopes = scopes or {}
    identity = subject['userId']
    identifier = lambda item: str(item.get('id') or item.get('userId') or item.get('deptId') or '')
    if any(identifier(x) == identity for x in scopes.get('excludedEmployees', [])):
        return False
    if any(identifier(x) == identity for x in scopes.get('employees', [])):
        return True
    for item in scopes.get('departments', []):
        ids = set(subject.get('departmentIds', set()))
        if item.get('includeSubDepartments'):
            ids.update(subject.get('ancestorDepartmentIds', set()))
        if identifier(item) in ids:
            return True
    return False


def automatic_bom_administrator_scopes():
    state = BomMigrationState.objects.filter(pk=1).first()
    return (state.manifest.get('administratorScopes', {}) if state else {})


def request_is_product_archive_admin(request):
    if not request_user_id(request):
        return False
    if getattr(request, 'auth_can_use_system_admin', False) is True:
        return True
    return permission_scopes_match_subject(automatic_bom_administrator_scopes(), request_product_archive_subject(request, True))


def request_can_maintain_bom(request):
    if request_is_product_archive_admin(request):
        return True
    record = ProductArchiveBomPermission.objects.filter(key='default').first()
    return bool(record and permission_scopes_match_subject(record.administrator_scopes, request_product_archive_subject(request, True)))


def request_can_view_bom(request):
    if request_can_maintain_bom(request):
        return True
    record = ProductArchiveBomPermission.objects.filter(key='default').first()
    return bool(record and permission_scopes_match_subject(record.viewer_scopes, request_product_archive_subject(request, True)))


def require_product_archive_permission_admin(request):
    if not request_is_product_archive_admin(request):
        return JsonResponse({'ok': False, 'error': '当前账号没有BOM权限管理权限'}, status=403)
    return None


def configuration_revision_value(key):
    state, _ = AppConfigurationRevision.objects.get_or_create(key='bom:'+key)
    return state.revision


def lock_configuration_revision(payload, key):
    configuration_revision_value(key)
    state = AppConfigurationRevision.objects.select_for_update().get(key='bom:'+key)
    supplied = payload.get('revision')
    if isinstance(supplied, bool) or str(supplied) != str(state.revision):
        return None, JsonResponse({'ok': False, 'error': '配置已被其他用户修改，请刷新后重试'}, status=409)
    return state, None


def advance_configuration_revision(state):
    state.revision += 1
    state.save(update_fields=['revision', 'updated_at'])
    return state.revision


def record_archive_history(request, target_type, target_id, action, summary='', target_name=''):
    actor_id = str(getattr(request, 'auth_actor_user_id', '') or request_user_id(request))
    actor_name = str(getattr(request, 'auth_actor_name', '') or getattr(request, 'auth_user_name', '') or actor_id)
    return ProductArchiveHistory.objects.create(code=uuid.uuid4().hex, target_type=target_type,
        target_id=str(target_id), action=action, operator=actor_name[:128],
        time_text=timezone.localtime().strftime('%Y-%m-%d %H:%M:%S'),
        payload={'summary': summary or action, 'targetName': target_name, 'actorUserId': actor_id,
                 'actorName': actor_name, 'effectiveUserId': request_user_id(request)})


def history_to_dict(item, request=None):
    return {**item.payload, 'id': item.code, 'targetType': item.target_type, 'targetId': item.target_id,
            'action': item.action, 'operator': item.operator, 'time': item.time_text, 'createdAt': item.created_at.isoformat()}


def archive_item_history_name(kind, item):
    return str(getattr(item, 'material_name', None) or getattr(item, 'name', None) or item.pk)


def product_kingdee_code(product, payload=None):
    return product.kingdee_code


def fetch_product_references(request):
    """Read only product master data using the caller's original authenticated identity.

    This endpoint never reads BOM data; it cannot recurse after the BOM cutover.
    No fallback to an unfiltered local snapshot is permitted.
    """
    if hasattr(request, '_bom_product_directory'):
        return request._bom_product_directory
    base = os.environ.get('PRODUCT_ARCHIVE_URL', 'http://product-archive-backend:8000').rstrip('/')
    token = extract_request_auth_token(request)
    if not token:
        raise ProductDirectoryUnavailable('登录已失效', 401)
    headers = {'Authorization': 'Bearer '+token, 'Accept': 'application/json'}
    try:
        with urlopen(Request(base+'/api/product-archive/bom-product-references/', headers=headers), timeout=15) as response:
            raw = response.read(16*1024*1024+1)
        if len(raw) > 16*1024*1024:
            raise ValueError('directory too large')
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get('items'), list):
            raise ValueError('invalid directory')
        directory = {}
        for row in data['items']:
            if not isinstance(row, dict) or isinstance(row.get('id'), bool):
                raise ValueError('invalid product')
            key = int(row['id'])
            if key <= 0 or str(key) != str(row['id']) or key in directory:
                raise ValueError('invalid product id')
            directory[key] = row
    except HTTPError as exc:
        raise ProductDirectoryUnavailable('产品目录读取失败，请检查产品档案访问权限', exc.code if exc.code in (401,403) else 503) from None
    except (URLError, TimeoutError, ValueError, OSError, TypeError, KeyError):
        raise ProductDirectoryUnavailable('产品目录暂时不可用，请稍后重试') from None
    request._bom_product_directory = directory
    return request._bom_product_directory


def product_field_permissions_for_item(request, item, fallback=None, cache=None):
    return fetch_product_references(request).get(item.pk) if request else None


def product_directory_to_dict(product, field_permissions=None):
    # A filtered directory row is passed by the product master; never expose arbitrary payload keys.
    data = dict(field_permissions or {})
    data.update(id=product.pk, revision=product.updated_at.isoformat())
    return data


def filter_product_queryset_by_managed_domains(queryset, request):
    return queryset.filter(pk__in=fetch_product_references(request))


def require_product_managed_domain_access(request, item=None, payload=None):
    if item and item.pk in fetch_product_references(request):
        return None
    return JsonResponse({'ok': False, 'error': '当前无该产品管理范围'}, status=403)


def product_detail_to_dict(product, request=None, **kwargs):
    from . import domain
    result = product_directory_to_dict(product, product_field_permissions_for_item(request, product))
    result.update(bomRows=domain.product_bom_material_rows_to_dicts(product),
                  bomCombinationRows=domain.product_bom_combination_rows_to_dicts(product, request=request),
                  canEdit=bool(request and request_can_maintain_bom(request)))
    return result


def bom_writes_active():
    return AppConfigurationRevision.objects.filter(key='bom:write-owner', revision=2).exists()


def refresh_product_references(request, product_ids=None):
    directory = fetch_product_references(request)
    ids = set(directory) if product_ids is None else set(product_ids).intersection(directory)
    existing = {item.pk: item for item in ProductArchiveProduct.objects.filter(pk__in=ids)}
    if bom_writes_active():
        for key in ids - existing.keys():
            row = directory[key]
            existing[key], _ = ProductArchiveProduct.objects.get_or_create(pk=key, defaults={
                'name': str(row.get('name') or ''), 'model': str(row.get('model') or ''),
                'product_domain': str(row.get('productDomain') or ''),
                'kingdee_code': str(row.get('kingdeeCode') or ''),
                'source_revision': str(row.get('revision') or ''), 'payload': {},
            })
    # Product master changes never advance the independently owned BOM revision.
    # Every response uses authorized live fields and the local revision used by mutations.
    return {key: product_directory_to_dict(existing[key], row) if key in existing else dict(row)
            for key, row in directory.items()}


def freeze_revocation_key(frozen_at):
    import hashlib
    return 'bom:revoked:' + hashlib.sha256(frozen_at.encode()).hexdigest()[:48]
