"""Product master boundary used by the independent material/BOM application."""
from django.http import JsonResponse
from .domains.context import public_storage


def product_references(request):
    """Only authorized product directory fields. Deliberately contains no BOM reads."""
    from . import views
    from .models import ProductArchiveProduct
    if request.method != 'GET':
        return views.method_not_allowed()
    if not views.request_user_id(request):
        return JsonResponse({'ok': False, 'error': '请先登录'}, status=401)
    products = views.filter_product_queryset_by_managed_domains(
        ProductArchiveProduct.objects.filter(deleted_at__isnull=True).order_by('id'), request)
    permission_cache = {}
    rows = [views.product_directory_to_dict(product,
        field_permissions=views.product_field_permissions_for_item(request, product, cache=permission_cache)) for product in products]
    response = JsonResponse({'ok': True, 'items': rows}, json_dumps_params={'ensure_ascii': False})
    response['Cache-Control'] = 'private, no-store'
    return response


# 1: source owns BOM, 2: source writes frozen for final export, 3: new App owns BOM.
OWNER_KEY='bom-module-owner'


@public_storage
def owner_state(request=None):
    if request is not None and hasattr(request,'_bom_owner_state'):
        return request._bom_owner_state
    from .models import ProductArchiveConfigurationRevision
    state=ProductArchiveConfigurationRevision.objects.filter(key=OWNER_KEY).values_list('revision',flat=True).first() or 1
    if request is not None:request._bom_owner_state=state
    return state


def external(request=None):
    return owner_state(request)==3


def relay(request, target_path):
    """Preserve caller authentication; never substitute an administrator identity."""
    import os
    from urllib.request import Request,urlopen
    from urllib.error import HTTPError,URLError
    from django.http import HttpResponse
    base=os.getenv('MATERIAL_MANAGEMENT_URL','http://material-management-backend:8000').rstrip('/')
    headers={key:request.headers[key] for key in ['Authorization','Cookie','Content-Type','Origin','Referer','Sec-Fetch-Site','X-Internal-Service','X-Internal-Auth-Secret','X-Request-Id'] if request.headers.get(key)}
    url=base+target_path+('?' + request.META['QUERY_STRING'] if request.META.get('QUERY_STRING') else '')
    try:
        outgoing=Request(url,data=request.body if request.method not in ('GET','HEAD') else None,method=request.method,headers=headers)
        try: upstream=urlopen(outgoing,timeout=125)
        except HTTPError as exc:upstream=exc
        with upstream:
            body=upstream.read();status=upstream.code;content_type=upstream.headers.get('Content-Type','application/json')
            if target_path.endswith('/bom-permissions/') and status==200:
                import json
                data=json.loads(body);data['externalManagement']=True;body=json.dumps(data,ensure_ascii=False).encode()
            response=HttpResponse(body,status=status,content_type=content_type)
            for key in ['Content-Disposition','Cache-Control']:
                if upstream.headers.get(key):response[key]=upstream.headers[key]
            return response
    except (URLError,TimeoutError,OSError,ValueError):
        return JsonResponse({'ok':False,'error':'独立物料管理暂时不可用，请稍后重试'},status=503)


def route(view):
    from functools import wraps
    from django.views.decorators.csrf import csrf_exempt
    @csrf_exempt
    @wraps(view)
    def wrapped(request,*args,**kwargs):
        from django.db import transaction
        from .models import ProductArchiveConfigurationRevision
        def dispatch(state):
            request._bom_owner_state = state
            if state == 2 and request.method not in ('GET', 'HEAD', 'OPTIONS'):
                return JsonResponse({'ok': False, 'code': 'BOM_MIGRATION_IN_PROGRESS', 'error': 'BOM管理正在迁移，暂时不能修改'}, status=503)
            if state == 3:
                return relay(request, request.path.replace('/api/product-archive/', '/api/material-management/', 1))
            return view(request, *args, **kwargs)
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return dispatch(owner_state(request))
        # The freeze command waits for every mutation already in progress.
        with transaction.atomic():
            ProductArchiveConfigurationRevision.objects.get_or_create(key=OWNER_KEY, defaults={'revision': 1})
            state = ProductArchiveConfigurationRevision.objects.select_for_update().get(key=OWNER_KEY)
            return dispatch(state.revision)
    return wrapped


class BomServiceUnavailable(RuntimeError):
    pass


def internal_request(path,params=None,*,data=None):
    import os,json
    from urllib.request import Request,urlopen
    from urllib.parse import urlencode
    from urllib.error import URLError
    base=os.getenv('MATERIAL_MANAGEMENT_URL','http://material-management-backend:8000').rstrip('/')
    secret=os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET','')
    if not secret:raise BomServiceUnavailable('BOM服务认证未配置')
    request=Request(base+'/api/internal/material-catalog/'+path+('?' + urlencode(params) if params else ''),
        data=json.dumps(data).encode() if data is not None else None, headers={
        'Content-Type':'application/json', 'X-Internal-Service':os.getenv('SERVICE_NAME','product-archive-backend'),'X-Internal-Auth-Secret':secret})
    try:
        with urlopen(request,timeout=20) as response:data=json.loads(response.read())
        if data.get('ok') is not True:raise ValueError()
        return data
    except (URLError,TimeoutError,ValueError,OSError):raise BomServiceUnavailable('独立物料管理暂时不可用') from None


def internal_boms(product_ids):
    result={}
    for start in range(0,len(product_ids),200):
        data=internal_request('boms/',{'productIds':','.join(str(pk) for pk in product_ids[start:start+200])})
        result.update({row['productId']:row for row in data['items']})
    return result


def browser_permissions(request):
    import json
    if not hasattr(request,'_external_bom_permissions'):
        response=relay(request,'/api/material-management/bom-module/capabilities/')
        if response.status_code!=200:raise BomServiceUnavailable('独立物料管理权限暂时不可用')
        request._external_bom_permissions=json.loads(response.content)
    return request._external_bom_permissions


def browser_product_bom(request,product_id):
    import json
    response=relay(request,f'/api/material-management/products/{product_id}/')
    if response.status_code!=200:raise BomServiceUnavailable('独立物料管理暂时不可用')
    return json.loads(response.content)['item']


def persist_expired_confirmation(model, pk, field, value):
    """Lazy expiry must not change a frozen or retired source database."""
    from django.db import transaction
    from .models import ProductArchiveConfigurationRevision
    with transaction.atomic():
        ProductArchiveConfigurationRevision.objects.get_or_create(key=OWNER_KEY, defaults={'revision': 1})
        state = ProductArchiveConfigurationRevision.objects.select_for_update().get(key=OWNER_KEY)
        if state.revision == 1:
            model.objects.filter(pk=pk, **{field: True}).update(**{field: value})


class BomServiceErrorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if isinstance(exception, BomServiceUnavailable):
            return JsonResponse({'ok': False, 'code': 'BOM_SERVICE_UNAVAILABLE', 'error': str(exception)}, status=503)
