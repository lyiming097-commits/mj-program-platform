"""Order-specific design work. Every write locks a task and checks its revision."""
import hashlib
import json
import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import PurePosixPath

from django.db import transaction
from django.db.models import Q, Count, Max
from django.http import JsonResponse, FileResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import DesignTask, Drawing, Delivery, DesignAudit, AppPermissionRule
from .org_client import AuthOrgClientError, get_auth_organization_snapshot
from .permissions import get_request_roles, get_user_app_permission, _employee_is_active

logger = logging.getLogger(__name__)


class DesignError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(condition, message, status=400):
    if not condition:
        raise DesignError(message, status)


def endpoint(methods):
    def decorate(fn):
        @csrf_exempt
        @require_http_methods(methods)
        @wraps(fn)
        def wrapped(request, *args, **kwargs):
            try:
                response = fn(request, *args, **kwargs)
            except (DesignError, AuthOrgClientError) as exc:
                response = JsonResponse({'ok': False, 'error': str(exc)}, status=getattr(exc, 'status', getattr(exc, 'status_code', 503)))
            response['Cache-Control'] = 'private, no-store'
            return response
        return wrapped
    return decorate


def body(request):
    try:
        payload = json.loads(request.body)
    except (ValueError, UnicodeError):
        raise DesignError('请求格式无效')
    require(isinstance(payload, dict), '请求须为对象')
    return payload


def text(value, limit=2000):
    require(value is None or isinstance(value, str), '文本字段格式无效')
    result = (value or '').strip()
    require(len(result) <= limit, f'内容不能超过 {limit} 字')
    return result


def user(request):
    return str(getattr(request, 'auth_user_id', '') or '')


def manager(roles):
    return bool(roles & {'admin', 'coordinator'})


def visible(request, roles):
    query = DesignTask.objects.all()
    if not manager(roles):
        if 'designer' not in roles:
            return query.none()
        query = query.filter(assignee_id=user(request))
    return query


def task_for(request, task_id, *, write=False):
    roles = get_request_roles(request)
    query = visible(request, roles)
    if write:
        query = query.select_for_update()
    task = query.filter(pk=task_id).first()
    require(task is not None, '任务不存在或无权访问', 404)
    return task, roles


def check_revision(task, payload):
    require(str(payload.get('revision', '')) == str(task.revision), '任务已更新，请重新加载后再操作，当前输入尚未提交', 409)


def audit(task, request, action, detail=None):
    DesignAudit.objects.create(task=task, action=action, user_id=user(request),
        user_name=getattr(request, 'auth_user_name', ''), actor_id=getattr(request, 'auth_actor_user_id', '') or user(request), detail=detail or {})


def advance(task):
    task.revision += 1
    task.save()


def file_data(row):
    return {'id': str(row.pk), 'name': row.name, 'size': row.size, 'sha256': row.sha256,
            'createdAt': row.created_at.isoformat(), 'downloadUrl': f'/api/design-management/drawings/{row.pk}/download'}


def serialize(task, *, detail=False, roles=None, user_id=''):
    result = {'id': str(task.pk), 'number': 'SJ-' + task.pk.hex[:10].upper(),
        'sourceOrderId': task.source_order_id, 'sourceLineId': task.source_line_id, 'source': task.source,
        'status': task.status, 'revision': task.revision, 'cycle': task.cycle,
        'assigneeId': task.assignee_id, 'assigneeName': task.assignee_name,
        'dueDate': task.due_date.isoformat() if task.due_date else '', 'progressNote': task.progress_note, 'deliveryNote': task.delivery_note,
        'hasSourceChange': bool(task.pending_source), 'updatedAt': task.updated_at.isoformat(),
        'completedAt': task.completed_at.isoformat() if task.completed_at else '',
        'deliveryCount': task.deliveries.count()}
    if roles is not None:
        result['canManage'] = manager(roles)
        result['canEdit'] = manager(roles) or ('designer' in roles and task.assignee_id == user_id)
    if detail:
        result.update(pendingSource=task.pending_source, drafts=[file_data(f) for f in task.drawings.filter(delivery=None)],
            deliveries=[{'id': d.pk, 'version': d.version, 'cycle': d.cycle, 'note': d.note,
                'authorName': d.author_name, 'createdAt': d.created_at.isoformat(), 'sourceSnapshot': d.source_snapshot,
                'drawings': [file_data(f) for f in d.drawings.all()]} for d in task.deliveries.prefetch_related('drawings')],
            events=[{'id': e.pk, 'action': e.action, 'userName': e.user_name or e.user_id, 'userId': e.user_id, 'actorId': e.actor_id,
                'createdAt': e.created_at.isoformat(), 'detail': e.detail} for e in task.events.all()[:100]])
    return result


def response_task(task, request, roles):
    return JsonResponse({'ok': True, 'item': serialize(task, detail=True, roles=roles, user_id=user(request))})


def designers():
    # Evaluate the role against one versioned Auth snapshot, not one remote call per person.
    departments, employees, _ = get_auth_organization_snapshot()
    parents = {str(row.get('deptId') or row.get('id')): str(row.get('parentDeptId') or '') for row in departments}
    rules = list(AppPermissionRule.objects.filter(permission='designer'))
    direct_users = {rule.target_id for rule in rules if rule.scope_type == 'employee'}
    excluded = {rule.target_id for rule in rules if rule.scope_type == 'excludedEmployee'}
    direct_departments = {rule.target_id for rule in rules if rule.scope_type == 'department'}
    descendant_departments = {rule.target_id for rule in rules if rule.scope_type == 'departmentSub'}
    result = []
    for row in employees:
        uid = str(row.get('userId') or row.get('id') or '')
        if not uid or uid in excluded or not _employee_is_active(row):
            continue
        direct = {str(value) for value in row.get('departmentIds', [])}
        direct.update(str(item.get('deptId') or item.get('id')) for item in row.get('departments', []) if isinstance(item, dict))
        ancestors = set(direct)
        for dept in direct:
            parent = parents.get(dept)
            while parent and parent not in ancestors:
                ancestors.add(parent)
                parent = parents.get(parent)
        if uid in direct_users or direct & direct_departments or ancestors & descendant_departments:
            result.append({**row, 'id': uid, 'name': row.get('rawName') or row.get('name') or uid})
    return result


@endpoint(['GET'])
def directory(request):
    require(manager(get_request_roles(request)), '只有设计负责人可以分配任务', 403)
    return JsonResponse({'ok': True, 'items': designers()})


@endpoint(['GET'])
def collection(request):
    roles = get_request_roles(request)
    require(bool(roles), '请联系管理员分配设计人员或设计负责人权限', 403)
    query = visible(request, roles)
    order = request.GET.get('orderId', '')
    if order:
        query = query.filter(source_order_id=order)
    keyword = request.GET.get('q', '').strip()[:200]
    if keyword:
        query = query.filter(Q(source__productName__icontains=keyword) | Q(source__orderNo__icontains=keyword)
            | Q(source__projectName__icontains=keyword) | Q(source__customerName__icontains=keyword) | Q(assignee_name__icontains=keyword))
    counts = {row['status']: row['total'] for row in query.values('status').annotate(total=Count('id'))}
    status = request.GET.get('status', '')
    require(status in ('', 'pending', 'in_progress', 'completed'), '任务状态无效')
    if status:
        query = query.filter(status=status)
    try:
        page = max(1, int(request.GET.get('page', 1)))
    except ValueError:
        raise DesignError('页码无效')
    total = query.count()
    page = min(page, max(1, (total + 29) // 30))
    return JsonResponse({'ok': True, 'items': [serialize(t, roles=roles, user_id=user(request)) for t in query[(page-1)*30:page*30]],
        'total': total, 'page': page, 'pageSize': 30, 'counts': counts})


@endpoint(['GET', 'PATCH'])
def item(request, task_id):
    with transaction.atomic():
        task, roles = task_for(request, task_id, write=request.method != 'GET')
        if request.method == 'PATCH':
            payload = body(request)
            check_revision(task, payload)
            require(task.status != 'completed', '任务已完成，请先重启', 409)
            before = {'assigneeId': task.assignee_id, 'dueDate': str(task.due_date or ''), 'progressNote': task.progress_note, 'deliveryNote': task.delivery_note}
            if 'assigneeId' in payload and str(payload['assigneeId']) != task.assignee_id:
                require(manager(roles), '只有设计负责人可以分配任务', 403)
                assignee_id = text(payload['assigneeId'], 64)
                employee = next((e for e in designers() if e['id'] == assignee_id), None) if assignee_id else None
                require(not assignee_id or employee is not None, '请选择在职且有设计人员权限的员工')
                task.assignee_id, task.assignee_name = assignee_id, employee['name'] if employee else ''
            if 'dueDate' in payload:
                require(manager(roles), '只有设计负责人可以设置计划日期', 403)
                try:
                    task.due_date = date.fromisoformat(payload['dueDate']) if payload['dueDate'] else None
                except (TypeError, ValueError):
                    raise DesignError('计划日期无效')
            if 'progressNote' in payload:
                task.progress_note = text(payload['progressNote'], 10000)
            if 'deliveryNote' in payload:
                task.delivery_note = text(payload['deliveryNote'], 5000)
            advance(task)
            audit(task, request, 'save', {'before': before, 'after': {'assigneeId': task.assignee_id, 'dueDate': str(task.due_date or ''), 'progressNote': task.progress_note, 'deliveryNote': task.delivery_note}})
        return response_task(task, request, roles)


@endpoint(['POST'])
def action(request, task_id, action):
    payload = body(request)
    with transaction.atomic():
        task, roles = task_for(request, task_id, write=True)
        check_revision(task, payload)
        if action == 'start':
            require(task.status == 'pending', '只有待接单任务可以开始', 409)
            require(bool(task.assignee_id), '请先分配设计人员')
            task.status = 'in_progress'
        elif action == 'deliver':
            require(task.status == 'in_progress', '请先接单开始设计', 409)
            require(not task.pending_source, '来源要求已变更，请负责人先确认变更', 409)
            drafts = task.drawings.filter(delivery=None)
            require(drafts.exists(), '请先上传本次交付图纸')
            version = (task.deliveries.aggregate(value=Max('version'))['value'] or 0) + 1
            delivery = Delivery.objects.create(task=task, version=version, cycle=task.cycle,
                note=text(payload.get('note', task.delivery_note), 5000), source_snapshot=task.source,
                author_id=user(request), author_name=getattr(request, 'auth_user_name', ''))
            drafts.update(delivery=delivery)
            task.delivery_note = ""
        elif action == 'complete':
            require(task.status == 'in_progress', '只有设计中的任务可以完成确认', 409)
            require(not task.pending_source, '来源要求已变更，请负责人先确认变更', 409)
            require(not task.drawings.filter(delivery=None).exists(), '还有未交付图纸，请先交付或移除')
            require(task.deliveries.filter(cycle=task.cycle).exists(), '请先交付当前轮次的图纸')
            task.status, task.completed_at = 'completed', timezone.now()
        elif action == 'restart':
            require(task.status == 'completed', '只有已完成任务可以重启', 409)
            task.status, task.completed_at = 'in_progress', None
            task.cycle += 1
        elif action == 'accept-source':
            require(manager(roles), '只有设计负责人可以确认来源变更', 403)
            require(task.status != 'completed', '请先重启任务，再确认来源变更', 409)
            require(bool(task.pending_source), '没有待确认的来源变更', 409)
            # A delivered older requirement cannot count as completion for new requirements.
            if task.deliveries.filter(cycle=task.cycle).exists():
                task.cycle += 1
            task.source, task.source_version = task.pending_source, task.pending_version
            task.pending_source, task.pending_version = {}, None
        else:
            raise DesignError('操作不存在', 404)
        advance(task)
        audit(task, request, action, {'cycle': task.cycle, 'revision': task.revision})
        return response_task(task, request, roles)


ALLOWED_EXTENSIONS = {'.pdf', '.dwg', '.dxf', '.step', '.stp', '.igs', '.iges', '.sldprt', '.sldasm', '.slddrw', '.zip', '.png', '.jpg', '.jpeg'}
MAX_FILE_BYTES = 49 * 1024 * 1024


def cleanup_file(storage, name):
    # The database has committed or rolled back already. Cleanup must not turn a
    # successful deletion into an API failure, nor mask the original upload error.
    try:
        storage.delete(name)
    except Exception:
        logger.exception('Drawing storage cleanup failed: %s', name)


@endpoint(['POST'])
def upload(request, task_id):
    uploaded = request.FILES.get('file')
    require(uploaded is not None, '请选择图纸文件')
    name = PurePosixPath(uploaded.name.replace('\\', '/')).name
    require(bool(name) and len(name) <= 255 and PurePosixPath(name).suffix.lower() in ALLOWED_EXTENSIONS, '支持 PDF、CAD、STEP、图片及 ZIP 图纸，文件名不超过 255 字')
    require(0 < uploaded.size <= MAX_FILE_BYTES, '单个图纸须大于 0 且不超过 49 MB')
    digest = hashlib.sha256()
    for chunk in uploaded.chunks():
        digest.update(chunk)
    uploaded.seek(0)
    drawing = None
    try:
        with transaction.atomic():
            task, roles = task_for(request, task_id, write=True)
            check_revision(task, request.POST)
            require(task.status == 'in_progress', '请先接单开始设计', 409)
            require(task.drawings.filter(delivery=None).count() < 50, '每次交付最多 50 份图纸')
            drawing = Drawing(task=task, name=name, size=uploaded.size, sha256=digest.hexdigest(), author_id=user(request))
            drawing.file.save(name, uploaded, save=False)
            drawing.save()
            advance(task)
            audit(task, request, 'upload', {'name': name, 'sha256': digest.hexdigest()})
            return response_task(task, request, roles)
    except Exception as exc:
        if drawing and drawing.file.name:
            cleanup_file(drawing.file.storage, drawing.file.name)
        if isinstance(exc, OSError):
            logger.exception('Drawing upload storage unavailable')
            raise DesignError('图纸暂未保存，存储服务不可用，请稍后重试', 503) from exc
        raise


@endpoint(['POST'])
def remove_drawing(request, task_id, drawing_id):
    with transaction.atomic():
        task, roles = task_for(request, task_id, write=True)
        check_revision(task, body(request))
        require(task.status != 'completed', '任务已完成，请先重启', 409)
        drawing = task.drawings.filter(pk=drawing_id).first()
        require(drawing is not None, '图纸不存在', 404)
        require(drawing.delivery_id is None, '已交付图纸不可删除', 409)
        audit(task, request, 'remove-draft', {'name': drawing.name})
        storage, name = drawing.file.storage, drawing.file.name
        drawing.delete()
        transaction.on_commit(lambda: cleanup_file(storage, name))
        advance(task)
        return response_task(task, request, roles)


@endpoint(['GET'])
def download(request, drawing_id):
    roles = get_request_roles(request)
    drawing = Drawing.objects.filter(pk=drawing_id, task__in=visible(request, roles)).first()
    require(drawing is not None, '图纸不存在或无权访问', 404)
    try:
        response = FileResponse(drawing.file.open('rb'), as_attachment=True, filename=drawing.name, content_type='application/octet-stream')
    except OSError:
        raise DesignError('图纸文件暂不可读取，请联系管理员', 503)
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def normalize_source(raw):
    require(isinstance(raw, dict), '来源产品格式无效')
    result = {key: text(raw.get(key), limit) for key, limit in (
        ('orderNo', 128), ('projectName', 255), ('customerName', 255), ('productName', 255),
        ('specification', 2000), ('unit', 32), ('requirements', 10000), ('expectedDate', 32),
        ('salesperson', 255), ('commercialOwner', 255), ('references', 10000))}
    require(bool(result['productName']), '产品名称不能为空')
    try:
        quantity = Decimal(str(raw.get('quantity', 0)))
        require(quantity.is_finite() and 0 <= quantity < Decimal('1000000000000'), '数量无效')
    except (InvalidOperation, ValueError):
        raise DesignError('数量无效')
    result['quantity'] = str(quantity)
    return result


@endpoint(['GET', 'POST'])
def commerce(request):
    from .transport import authorize
    authorize(request)
    if request.method == 'GET':
        order_id = text(request.GET.get('orderId'), 64)
        require(bool(order_id), '缺少订单 ID')
        rows = DesignTask.objects.filter(source_order_id=order_id)
        return JsonResponse({'ok': True, 'items': [serialize(t) for t in rows]})
    payload = body(request)
    order_id = text(payload.get('orderId'), 64)
    require(bool(order_id), '缺少订单 ID')
    try:
        version = parse_datetime(payload.get('sourceVersion', ''))
    except (ValueError, TypeError):
        version = None
    require(version is not None and timezone.is_aware(version), '来源版本必须为带时区的更新时间')
    rows = payload.get('items')
    require(isinstance(rows, list) and 0 < len(rows) <= 100, '每次下发 1 至 100 个定制产品')
    normalized, seen = [], set()
    for raw in rows:
        require(isinstance(raw, dict), '来源产品格式无效')
        line_id = text(raw.get('lineId'), 128)
        require(bool(line_id) and line_id not in seen, '产品行 ID 缺失或重复')
        seen.add(line_id)
        normalized.append((line_id, normalize_source(raw)))
    uid = text(payload.get('userId'), 64)
    actor_id = text(payload.get('actorId'), 64) or uid
    require(bool(uid), '缺少业务操作人')
    result = []
    with transaction.atomic():
        # Stable order also prevents deadlocks for simultaneous overlapping batches.
        for line_id, source in sorted(normalized, key=lambda row: row[0]):
            task, created = DesignTask.objects.select_for_update().get_or_create(source_order_id=order_id, source_line_id=line_id,
                defaults={'source': source, 'source_version': version})
            current_version = task.pending_version or task.source_version
            if not created:
                require(version >= current_version, '来源版本已过期，请刷新订单', 409)
                current_source = task.pending_source or task.source
                require(version != current_version or source == current_source, '同一来源版本的内容不一致', 409)
                if source != current_source:
                    # A revert clears the pending change without touching design work.
                    if source == task.source:
                        task.pending_source, task.pending_version = {}, None
                        task.source_version = version
                    else:
                        task.pending_source, task.pending_version = source, version
                    advance(task)
                    DesignAudit.objects.create(task=task, action='source-change', user_id=uid, actor_id=actor_id,
                        detail={'source': source, 'sourceVersion': version.isoformat()})
                elif version > current_version:
                    if task.pending_source:
                        task.pending_version = version
                    else:
                        task.source_version = version
                    task.save(update_fields=['source_version', 'pending_version'])
            else:
                DesignAudit.objects.create(task=task, action='receive', user_id=uid, actor_id=actor_id, detail={'source': source})
            result.append(serialize(task))
    return JsonResponse({'ok': True, 'items': result})
