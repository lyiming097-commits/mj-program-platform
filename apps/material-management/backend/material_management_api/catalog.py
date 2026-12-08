"""Independent material/BOM domain. Only platform identity is shared."""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation, localcontext
from functools import wraps
from uuid import UUID

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import Material, Bom, BomNode, CatalogSettings, CatalogHistory
from .permissions import get_request_app_permission
from .org_client import AuthOrgClientError

DEFAULT_DICTIONARIES = {
    "materialCategory": ["组件", "零件", "原材料"],
    "supplyType": ["自制", "外购", "委外"],
    "workshopProcess": ["钣金下料", "钣金折弯", "钣金五金", "钣金焊接", "钣金喷塑", "木工", "装配"],
}
TEXT_FIELDS = {
    "materialCode": ("material_code", 128, "物料代码"),
    "materialName": ("material_name", 255, "物料名称"),
    "drawingNumber": ("drawing_number", 128, "图号"),
    "materialSpec": ("material_spec", 500, "物料规格"),
    "unit": ("unit", 32, "单位"),
    "materialCategory": ("material_category", 64, "物料分类"),
    "supplyType": ("supply_type", 64, "来源类型"),
    "materialStatus": ("material_status", 16, "状态"),
    "newMaterialCode": ("new_material_code", 128, "物料新代码"),
    "materialFullName": ("material_full_name", 255, "物料全称"),
    "materialShortName": ("material_short_name", 255, "物料简称"),
    "materialMaterial": ("material_material", 255, "材料"),
    "subjectLevelOne": ("subject_level_one", 128, "一级科目"),
    "subjectLevelTwo": ("subject_level_two", 128, "二级科目"),
    "subjectLevelThree": ("subject_level_three", 128, "三级科目"),
    "remark": ("remark", 5000, "备注"),
}
NUMBER_FIELDS = {
    "netWeight": ("net_weight", "净重"), "grossWeight": ("gross_weight", "毛重"),
    "timedWorkHours": ("timed_work_hours", "计时工时"), "timedWorkPrice": ("timed_work_price", "计时工价"),
    "pieceWorkHours": ("piece_work_hours", "计件工时"), "pieceWorkPrice": ("piece_work_price", "计件工价"),
    "partCycleDays": ("part_cycle_days", "零件周期（天）"), "processingTimeHours": ("processing_time_hours", "加工时间（小时）"),
}
NODE_TYPES = {"component", "part", "material", "purchased", "standard", "packaging"}
MAX_NODES = 10000
MAX_DEPTH = 64


class CatalogError(Exception):
    def __init__(self, message, status=400, code="INVALID_DATA", fields=None):
        self.message, self.status, self.code, self.fields = message, status, code, fields or {}


def endpoint(methods=("GET",), role="view"):
    def decorator(fn):
        @csrf_exempt
        @wraps(fn)
        def wrapped(request, *args, **kwargs):
            if request.method not in methods:
                response = JsonResponse({"error": "不支持的操作"}, status=405)
                response['Allow'] = ', '.join(methods)
                return response
            try:
                current = get_request_app_permission(request)
                required = role if request.method == "GET" else ("admin" if role == "admin" else "maintain")
                if {"": 0, "view": 1, "maintain": 2, "admin": 3}.get(current, 0) < {"view": 1, "maintain": 2, "admin": 3}[required]:
                    raise CatalogError("当前账号没有此操作权限", 403, "APP_PERMISSION_REQUIRED")
                return fn(request, *args, **kwargs)
            except CatalogError as exc:
                return JsonResponse({"ok": False, "error": exc.message, "code": exc.code, "fields": exc.fields}, status=exc.status)
            except ObjectDoesNotExist:
                return JsonResponse({"ok": False, "error": "记录不存在", "code": "NOT_FOUND"}, status=404)
            except (ValueError, ValidationError) as exc:
                return JsonResponse({"ok": False, "error": str(exc), "code": "INVALID_DATA"}, status=400)
            except IntegrityError:
                return JsonResponse({"ok": False, "error": "编码已存在或记录发生冲突，请核对后重试", "code": "CONFLICT"}, status=409)
            except AuthOrgClientError:
                return JsonResponse({"ok": False, "error": "组织权限暂时不可用，请稍后重试", "code": "AUTH_UNAVAILABLE"}, status=503)
        return wrapped
    return decorator


def body(request):
    if len(request.body) > 8 * 1024 * 1024:
        raise CatalogError("请求内容过大")
    try:
        value = json.loads(request.body or b'{}')
    except (ValueError, UnicodeDecodeError):
        raise CatalogError("请求 JSON 格式错误") from None
    if not isinstance(value, dict):
        raise CatalogError("请求内容必须是对象")
    return value


def text(value, limit, label, required=False):
    if value is None:
        value = ""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise CatalogError(f"{label}格式错误")
    value = str(value).strip()
    if required and not value:
        raise CatalogError(f"请填写{label}")
    if len(value) > limit:
        raise CatalogError(f"{label}不能超过 {limit} 个字符")
    return value


def decimal_value(value, label, *, positive=False, digits=12):
    if value is None or value == "":
        if positive:
            raise CatalogError(f"请填写{label}")
        return None
    if isinstance(value, bool) or len(str(value)) > 40:
        raise CatalogError(f"{label}格式错误")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise CatalogError(f"{label}必须是数字") from None
    if not number.is_finite() or number < 0 or (positive and number == 0) or number >= Decimal(10) ** digits or number.as_tuple().exponent < -6:
        raise CatalogError(f"{label}须为{'正数' if positive else '非负数'}，整数最多 {digits} 位，小数最多 6 位")
    return number


def dec_text(value):
    return '' if value is None else format(value, 'f').rstrip('0').rstrip('.') if '.' in format(value, 'f') else format(value, 'f')


def stamp(value):
    return value.isoformat() if value else ''


def metadata(item):
    return {"id": str(item.pk), "revision": str(item.revision), "createdAt": stamp(item.created_at), "updatedAt": stamp(item.updated_at),
            "createdBy": item.created_by_name or item.created_by, "updatedBy": item.updated_by_name or item.updated_by,
            "deleted": bool(item.deleted_at), "deletedAt": stamp(item.deleted_at)}


def material_data(item):
    result = {key: getattr(item, name) for key, (name, _limit, _label) in TEXT_FIELDS.items()}
    result.update({key: dec_text(getattr(item, name)) for key, (name, _label) in NUMBER_FIELDS.items()})
    result.update(metadata(item)); result['workshopProcess'] = item.workshop_process
    for prefix, attr in [('drawing', 'drawing'), ('workshopSample', 'workshop_sample')]:
        result.update({prefix+'Confirmed': getattr(item, attr+'_confirmed'), prefix+'ConfirmedAt': stamp(getattr(item, attr+'_confirmed_at')),
                       prefix+'ConfirmedBy': getattr(item, attr+'_confirmed_by'), prefix+'ConfirmedByName': getattr(item, attr+'_confirmed_by_name')})
    return result


def dictionaries():
    row = CatalogSettings.objects.first()
    return row.dictionaries if row else DEFAULT_DICTIONARIES


def material_values(payload, *, existing=None):
    allowed = set(TEXT_FIELDS) | set(NUMBER_FIELDS) | {'workshopProcess', 'revision'}
    if set(payload) - allowed:
        raise CatalogError('包含不支持的物料字段')
    result = {}
    errors = {}
    options = dictionaries()
    for key, (attr, limit, label) in TEXT_FIELDS.items():
        if key not in payload:
            continue
        try:
            value = text(payload[key], limit, label, required=key in {'materialCode','materialName','unit'})
            if key in options and value and value not in options[key]:
                raise CatalogError(f'{label}不在基础字典中')
            if key == 'materialStatus' and value not in {'启用','停用'}:
                raise CatalogError('状态只能为启用或停用')
            result[attr] = value
        except CatalogError as exc:
            errors[key] = exc.message
    for key, (attr, label) in NUMBER_FIELDS.items():
        if key in payload:
            try:
                result[attr] = decimal_value(payload[key], label)
            except CatalogError as exc:
                errors[key] = exc.message
    if 'workshopProcess' in payload:
        values = payload['workshopProcess']
        if not isinstance(values, list) or len(values) > 100 or any(not isinstance(v, str) or v not in options['workshopProcess'] for v in values):
            errors['workshopProcess'] = '请选择基础字典中的车间工艺'
        else:
            result['workshop_process'] = list(dict.fromkeys(values))
    if existing is None:
        for key in ('materialCode','materialName','unit'):
            if not result.get(TEXT_FIELDS[key][0]):
                errors.setdefault(key, f'请填写{TEXT_FIELDS[key][2]}')
    if errors:
        raise CatalogError(next(iter(errors.values())), fields=errors)
    return result


def check_revision(item, payload):
    if str(payload.get('revision', '')) != str(item.revision):
        raise CatalogError('记录已更新或缺少修订号，请重新加载后核对，当前修改尚未提交', 409, 'REVISION_CONFLICT')


def touch(item, request, *, created=False):
    if created:
        item.created_by = getattr(request, 'auth_user_id', '')
        item.created_by_name = getattr(request, 'auth_user_name', '')
    else:
        item.revision += 1
    item.updated_by = getattr(request, 'auth_user_id', '')
    item.updated_by_name = getattr(request, 'auth_user_name', '')
    item.save()


def audit(request, kind, item, action, before=None, after=None):
    CatalogHistory.objects.create(kind=kind, record_id=str(item.pk), action=action,
        actor_id=getattr(request, 'auth_actor_user_id', '') or getattr(request, 'auth_user_id', ''),
        actor_name=getattr(request, 'auth_actor_name', '') or getattr(request, 'auth_user_name', ''),
        effective_user_id=getattr(request, 'auth_user_id', ''), before=before or {}, after=after or {})


def positive_int(value, default, maximum=100000):
    try:
        return max(1, min(maximum, int(value or default)))
    except (ValueError, TypeError):
        return default


def page_response(request, rows, serialize):
    page_size = positive_int(request.GET.get('pageSize'), 20, 100)
    total = rows.count(); pages = max(1, (total + page_size - 1) // page_size)
    page = min(positive_int(request.GET.get('page'), 1), pages)
    return JsonResponse({'ok': True, 'items': [serialize(r) for r in rows[(page-1)*page_size:page*page_size]],
                         'page': page, 'pageSize': page_size, 'total': total, 'totalPages': pages})


def material_query(request):
    rows = Material.objects.filter(deleted_at__isnull=request.GET.get('deleted') != '1')
    q = request.GET.get('q', '').strip()[:255]
    if q:
        rows = rows.filter(Q(material_code__icontains=q)|Q(material_name__icontains=q)|Q(material_spec__icontains=q)|Q(drawing_number__icontains=q))
    for key, attr in [('materialCategory','material_category'),('supplyType','supply_type'),('materialStatus','material_status')]:
        if request.GET.get(key): rows = rows.filter(**{attr: request.GET[key]})
    if request.GET.get('workshopProcess'):
        # Exact membership using one indexed JSON list; SQLite is used by isolated tests.
        from django.db import connection
        process = request.GET['workshopProcess']
        if connection.vendor == 'postgresql': rows = rows.filter(workshop_process__contains=[process])
        else: rows = rows.filter(pk__in=[pk for pk, values in rows.values_list('pk','workshop_process') if process in values])
    return rows


@endpoint(('GET','POST'))
def materials(request):
    if request.method == 'GET': return page_response(request, material_query(request), material_data)
    payload = body(request)
    with transaction.atomic():
        CatalogSettings.objects.select_for_update().get(pk=1)
        values = material_values(payload)
        item = Material(**values); touch(item, request, created=True)
        result = material_data(item); audit(request, 'material', item, '新增物料', after=result)
    return JsonResponse({'ok': True, 'item': result}, status=201)


@endpoint(('GET','PATCH','DELETE'))
def material_item(request, record_id):
    if request.method == 'GET': return JsonResponse({'ok': True, 'item': material_data(Material.objects.get(pk=record_id))})
    payload = body(request)
    with transaction.atomic():
        CatalogSettings.objects.select_for_update().get(pk=1)
        item = Material.objects.select_for_update().get(pk=record_id)
        check_revision(item, payload); before = material_data(item)
        if item.deleted_at: raise CatalogError('请先从回收站恢复物料', 409)
        if request.method == 'DELETE':
            if item.bom_nodes.filter(bom__deleted_at__isnull=True).exists():
                raise CatalogError('该物料仍被有效 BOM 引用，请先解除引用或将物料停用', 409, 'MATERIAL_IN_USE')
            item.deleted_at = timezone.now(); action = '移入回收站'
        else:
            for key, value in material_values(payload, existing=item).items(): setattr(item, key, value)
            action = '编辑物料'
        touch(item, request); result = material_data(item); audit(request,'material',item,action,before,result)
    return JsonResponse({'ok': True,'item': result})


@endpoint(('POST',))
def material_restore(request, record_id):
    payload = body(request)
    with transaction.atomic():
        item = Material.objects.select_for_update().get(pk=record_id); check_revision(item,payload)
        before = material_data(item); item.deleted_at = None; touch(item,request)
        result = material_data(item); audit(request,'material',item,'恢复物料',before,result)
    return JsonResponse({'ok':True,'item':result})


@endpoint(('POST',))
def material_confirmation(request, record_id):
    payload = body(request); kind = payload.get('kind'); confirmed = payload.get('confirmed')
    if kind not in {'drawing','workshopSample'} or type(confirmed) is not bool: raise CatalogError('确认参数不正确')
    attr = 'drawing' if kind == 'drawing' else 'workshop_sample'
    with transaction.atomic():
        item = Material.objects.select_for_update().get(pk=record_id); check_revision(item,payload)
        if item.deleted_at: raise CatalogError('回收站物料不能执行确认',409)
        before = material_data(item)
        setattr(item,attr+'_confirmed',confirmed); setattr(item,attr+'_confirmed_at',timezone.now() if confirmed else None)
        setattr(item,attr+'_confirmed_by',request.auth_user_id if confirmed else '')
        setattr(item,attr+'_confirmed_by_name',request.auth_user_name if confirmed else '')
        touch(item,request); result = material_data(item); audit(request,'material',item,'更新生产确认',before,result)
    return JsonResponse({'ok':True,'item':result})


def bom_data(bom, *, structure=False):
    result = {**metadata(bom), 'code':bom.code,'name':bom.name,'model':bom.model,'remark':bom.remark}
    if not structure:
        return result
    nodes = list(bom.nodes.select_related('material').order_by('sort_order','id'))
    rows = {}; children = {}; totals = {}
    for node in nodes:
        row = {**material_data(node.material), 'materialId':str(node.material_id), 'materialRevision':str(node.material.revision),
               'id':str(node.pk),'parentId':str(node.parent_id) if node.parent_id else None,'quantity':dec_text(node.quantity),
               'nodeType':node.node_type,'sortOrder':node.sort_order,'remark':node.remark,'attributes':node.attributes,'children':[]}
        rows[node.pk] = row; children.setdefault(node.parent_id,[]).append(node)
    roots = children.get(None,[]); stack = [(node, Decimal(1), 0) for node in reversed(roots)]; visited = set()
    with localcontext() as ctx:
        ctx.prec = MAX_DEPTH * 20 + 50
        while stack:
            node, parent_quantity, depth = stack.pop()
            if node.pk in visited or depth >= MAX_DEPTH: raise CatalogError('BOM 结构异常，请联系管理员',409)
            visited.add(node.pk); row = rows[node.pk]; quantity = parent_quantity * node.quantity
            row['extendedQuantity'] = dec_text(quantity); child_nodes = children.get(node.pk,[])
            row['hasChildren'] = bool(child_nodes); row['children'] = [rows[n.pk] for n in child_nodes]
            if not child_nodes:
                total = totals.setdefault(node.material_id, {'row':row, 'quantity':Decimal(0),'count':0})
                total['quantity'] += quantity; total['count'] += 1
            stack.extend((child,quantity,depth+1) for child in reversed(child_nodes))
    if len(visited) != len(nodes): raise CatalogError('BOM 存在循环或孤立节点',409)
    result.update(nodeCount=len(nodes), treeRows=[rows[n.pk] for n in roots],
        nodes=[{k:v for k,v in rows[n.pk].items() if k!='children'} for n in nodes],
        explodedRows=[{**value['row'],'children':[],'quantity':dec_text(value['quantity']),'occurrenceCount':value['count']} for value in totals.values()])
    return result


def bom_values(payload):
    result = {}
    for key,limit,label in [('code',128,'BOM 编码'),('name',255,'BOM 名称'),('model',255,'型号'),('remark',5000,'备注')]:
        if key in payload: result[key] = text(payload[key],limit,label,required=key in {'code','name'})
    return result


def normalize_nodes(raw):
    if not isinstance(raw,list) or len(raw)>MAX_NODES: raise CatalogError(f'BOM 结构最多 {MAX_NODES} 个节点')
    rows = {}; children = {}
    for index, node in enumerate(raw):
        if not isinstance(node,dict): raise CatalogError('BOM 节点格式不正确')
        key = text(node.get('clientId') or node.get('id'),80,'节点编号',True)
        if key in rows: raise CatalogError('BOM 节点编号重复')
        parent = text(node.get('parentClientId') or node.get('parentId'),80,'上级节点')
        try: material_id = UUID(str(node.get('materialId')))
        except (ValueError,TypeError): raise CatalogError('请选择有效物料') from None
        quantity = decimal_value(node.get('quantity'),'节点用量',positive=True,digits=14)
        attributes = node.get('attributes',{})
        if not isinstance(attributes,dict) or len(json.dumps(attributes))>20000: raise CatalogError('节点扩展字段过大或格式错误')
        node_type = node.get('nodeType','part')
        if node_type not in NODE_TYPES: raise CatalogError('节点类型无效')
        rows[key] = {'key':key,'parent':parent,'material_id':material_id,'quantity':quantity,'node_type':node_type,
                     'remark':text(node.get('remark'),5000,'节点备注'),'attributes':attributes,'sort_order':index,
                     'material_revision':str(node.get('materialRevision',''))}
        children.setdefault(parent,[]).append(key)
    for key,row in rows.items():
        if row['parent'] and row['parent'] not in rows: raise CatalogError('上级节点不存在')
    ordered = []; stack = [(key,0) for key in reversed(children.get('',[]))]; seen=set()
    while stack:
        key, depth = stack.pop()
        if key in seen or depth >= MAX_DEPTH: raise CatalogError(f'BOM 存在循环或超过 {MAX_DEPTH} 层')
        seen.add(key); ordered.append(rows[key]); stack.extend((child,depth+1) for child in reversed(children.get(key,[])))
    if len(seen) != len(rows): raise CatalogError('BOM 结构存在循环引用')
    return ordered


def replace_nodes(bom, raw):
    rows = normalize_nodes(raw)
    materials_by_id = {m.pk:m for m in Material.objects.select_for_update().filter(pk__in={r['material_id'] for r in rows}).order_by('id')}
    previous = set(bom.nodes.values_list('material_id',flat=True))
    for row in rows:
        item = materials_by_id.get(row['material_id'])
        if item is None: raise CatalogError('BOM 包含不存在的物料')
        if (item.deleted_at or item.material_status!='启用') and item.pk not in previous: raise CatalogError('不能新增停用或回收站物料')
        if row['material_revision'] != str(item.revision): raise CatalogError('物料已被修改，请重新加载后核对 BOM',409,'MATERIAL_REVISION_CONFLICT')
    bom.nodes.all().delete(); created={}; new=[]
    for row in rows:
        node = BomNode(bom=bom,parent=created.get(row['parent']),material=materials_by_id[row['material_id']],quantity=row['quantity'],
                       node_type=row['node_type'],sort_order=row['sort_order'],remark=row['remark'],attributes=row['attributes'])
        created[row['key']] = node; new.append(node)
    BomNode.objects.bulk_create(new,batch_size=500)


@endpoint(('GET','POST'))
def boms(request):
    if request.method=='GET':
        rows=Bom.objects.filter(deleted_at__isnull=request.GET.get('deleted')!='1');q=request.GET.get('q','').strip()[:255]
        if q:rows=rows.filter(Q(name__icontains=q)|Q(code__icontains=q)|Q(model__icontains=q))
        return page_response(request,rows,bom_data)
    payload=body(request);values=bom_values(payload)
    if not values.get('code') or not values.get('name'):raise CatalogError('请填写 BOM 编码和名称')
    with transaction.atomic():
        item=Bom(**values);touch(item,request,created=True)
        if 'nodes' in payload:replace_nodes(item,payload['nodes'])
        result=bom_data(item,structure=True);audit(request,'bom',item,'新增 BOM',after=result)
    return JsonResponse({'ok':True,'item':result},status=201)


@endpoint(('GET','PATCH','DELETE'))
def bom_item(request, record_id):
    if request.method=='GET':return JsonResponse({'ok':True,'item':bom_data(Bom.objects.get(pk=record_id),structure=True)})
    payload=body(request)
    with transaction.atomic():
        item=Bom.objects.select_for_update().get(pk=record_id);check_revision(item,payload)
        if item.deleted_at:raise CatalogError('请先恢复 BOM',409)
        before=bom_data(item,structure=True)
        if request.method=='DELETE':item.deleted_at=timezone.now();action='移入回收站'
        else:
            for key,value in bom_values(payload).items():setattr(item,key,value)
            if 'nodes' in payload:replace_nodes(item,payload['nodes'])
            action='编辑 BOM'
        touch(item,request);result=bom_data(item,structure=True);audit(request,'bom',item,action,before,result)
    return JsonResponse({'ok':True,'item':result})


@endpoint(('POST',))
def bom_restore(request, record_id):
    payload=body(request)
    with transaction.atomic():
        item=Bom.objects.select_for_update().get(pk=record_id);check_revision(item,payload)
        materials = list(Material.objects.select_for_update().filter(pk__in=item.nodes.values('material_id')).order_by('id'))
        if any(m.deleted_at for m in materials): raise CatalogError('BOM 引用了回收站物料，请先恢复相关物料',409)
        before=bom_data(item,structure=True);item.deleted_at=None;touch(item,request)
        result=bom_data(item,structure=True);audit(request,'bom',item,'恢复 BOM',before,result)
    return JsonResponse({'ok':True,'item':result})


@endpoint()
def history(request, kind, record_id):
    if kind not in {'material','bom'}:raise CatalogError('记录类型不存在',404)
    (Material if kind=='material' else Bom).objects.get(pk=record_id)
    return page_response(request,CatalogHistory.objects.filter(kind=kind,record_id=str(record_id)),
        lambda h:{'id':h.pk,'action':h.action,'actor':h.actor_name or h.actor_id,'effectiveUserId':h.effective_user_id,
                  'createdAt':stamp(h.created_at),'before':h.before,'after':h.after})


@csrf_exempt
def capabilities(request):
    if request.method!='GET':return JsonResponse({'error':'不支持的操作'},status=405)
    try:role=get_request_app_permission(request)
    except AuthOrgClientError:return JsonResponse({'error':'组织权限暂时不可用'},status=503)
    return JsonResponse({'ok':True,'role':role,'canView':role in {'admin','maintain','view'},'canMaintain':role in {'admin','maintain'},'canManage':role=='admin'})


@endpoint(('GET','PUT'))
def settings(request):
    if request.method=='GET':
        item=CatalogSettings.objects.get(pk=1)
        return JsonResponse({'ok':True,'revision':str(item.revision),'dictionaries':item.dictionaries})
    if get_request_app_permission(request)!='admin':raise CatalogError('只有管理员可维护字典',403)
    payload=body(request);data=payload.get('dictionaries')
    if not isinstance(data,dict) or set(data)!=set(DEFAULT_DICTIONARIES):raise CatalogError('字典类型不正确')
    normalized={}
    for key,values in data.items():
        if not isinstance(values,list) or not 1<=len(values)<=100:raise CatalogError('每类字典须保留 1 至 100 项')
        normalized[key]=list(dict.fromkeys(text(v,64,'字典名称',True) for v in values))
    with transaction.atomic():
        item=CatalogSettings.objects.select_for_update().get(pk=1);check_revision(item,payload)
        for key,attr in [('materialCategory','material_category'),('supplyType','supply_type')]:
            used=set(Material.objects.exclude(**{attr:''}).values_list(attr,flat=True).distinct())
            if used-set(normalized[key]):raise CatalogError('不能移除仍有物料使用的字典项',409)
        used_processes={v for values in Material.objects.values_list('workshop_process',flat=True) for v in values}
        if used_processes-set(normalized['workshopProcess']):raise CatalogError('不能移除仍有物料使用的工艺',409)
        before=item.dictionaries;item.dictionaries=normalized;item.revision+=1;item.save()
        audit(request,'settings',item,'更新基础字典',before,normalized)
    return JsonResponse({'ok':True,'revision':str(item.revision),'dictionaries':normalized})
