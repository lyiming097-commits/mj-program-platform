"""Resolve only mapped legacy objects; always re-check destination permissions."""
from urllib.parse import urlencode, urlsplit, parse_qs
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from .consolidation_models import ConsolidationMapping
from .models import ProjectNode, ServiceTicket
from . import views, presales_tasks, attachment_views
from .org_client import AuthOrgClientError
from .services import DomainValidationError


@require_GET
def resolve(request):
    if not getattr(request, 'auth_user_id', ''):
        return views._error('请先登录', status=401, code='AUTH_REQUIRED')
    try:
        denied = views._ensure_app_admin(request)
        if denied is not None:
            return denied
        kind = request.GET.get('kind', '')
        raw_id = request.GET.get('id', '')
        tables = {'project': 'service_projects', 'task': 'presales_tasks', 'node': 'project_nodes',
                  'ticket': 'service_tickets', 'attachment': 'private_attachments'}
        if kind not in tables or not raw_id.isascii() or not raw_id.isdigit() or not 0 < int(raw_id) < 2**63:
            return views._error('旧链接格式无效', status=400, code='INVALID_LEGACY_LINK')
        row = ConsolidationMapping.objects.filter(source_app='after-sales', source_table=tables[kind], source_id=int(raw_id)).first()
        if row is None:
            return views._error('旧记录未迁入或不存在', status=404, code='LEGACY_NOT_FOUND')
        pk = row.target_id
        resolved_project_id = None
        if kind == 'attachment':
            from .models import PrivateAttachment
            item = PrivateAttachment.objects.filter(pk=pk).first()
            if not item:
                return views._error('附件不存在或无权访问', status=404, code='ATTACHMENT_NOT_FOUND')
            _, _, failure = attachment_views._target_access(request, item.target_type, item.target_id)
            if failure is not None:
                return failure
            path = '/api/after-sales-2/attachments/%s/download' % pk
        elif kind == 'task':
            request._presales_detail_access = True
            task = presales_tasks.get_task(request, pk)
            resolved_project_id = task.project_id
            path = '/after-sales-2/presales-platform/?' + urlencode({'tab': 'tasks', 'presalesTaskId': task.pk})
        else:
            target = None
            if kind == 'node':
                target = ProjectNode.objects.filter(pk=pk).first()
            if kind == 'ticket':
                target = ServiceTicket.objects.filter(pk=pk).first()
            project_id = pk if kind == 'project' else target.project_id if target else None
            if project_id is None:
                return views._error('记录不存在或无权访问', status=404, code='LEGACY_NOT_FOUND')
            project, _, _, failure = views._project_access(request, project_id, include_deleted=True)
            if failure is not None:
                return failure
            resolved_project_id = project.pk
            params = {'projectId': project.pk}
            page = project.service_type
            if kind == 'node':
                params['nodeKey'] = target.node_key
            if kind == 'ticket':
                page, params = 'collaboration', {'ticketId': target.pk}
            path = '/after-sales-2/%s/?%s' % (page, urlencode(params))
        return JsonResponse({'ok': True, 'path': path, 'sourceApp': 'after-sales', 'kind': kind, 'targetId': pk, 'projectId': resolved_project_id})
    except DomainValidationError as exc:
        return views._domain_error(exc)
    except AuthOrgClientError as exc:
        return views._org_error(exc)


@require_GET
def attachment_download(request, attachment_id):
    mapping = ConsolidationMapping.objects.filter(source_app='after-sales', source_table='private_attachments', source_id=attachment_id).first()
    if mapping is None:
        return views._error('附件不存在或无权访问', status=404, code='ATTACHMENT_NOT_FOUND')
    return attachment_views.attachment_download(request, mapping.target_id)

