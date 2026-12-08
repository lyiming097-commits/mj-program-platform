"""Versioned process-directory maintenance for the effective whitelist identity."""
from django.db.models import Q
from rest_framework import serializers as s
from rest_framework.views import APIView
from ..access.queries import context
from ..shared.serializers import StrictSerializer
from ..shared.views import validated, item_response, page_response
from ..shared.services import check_version, touch
from ..shared.errors import require
from ..audit.services import log
from .foundation import NAMES, require_workshops
from .process_models import ProcessDefinition
from .aps.services import execute
from ..catalogs.models import Ledger
from ..workspace import workspace_id


class CreateInput(StrictSerializer):
    operationId = s.UUIDField()
    name = s.CharField(max_length=100)
    workshopCode = s.ChoiceField(choices=tuple(NAMES))
    enabled = s.BooleanField(default=True)


class UpdateInput(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    name = s.CharField(max_length=100)
    enabled = s.BooleanField()


def payload(row):
    return {'code': row.code, 'name': row.name, 'workshopCode': row.workshop.code,
            'workshopName': row.workshop.name, 'enabled': row.enabled, 'version': str(row.row_version)}


def save(ctx, code, data):
    Ledger.objects.select_for_update().get(pk=workspace_id())
    workshops = require_workshops()
    row = ProcessDefinition.objects.select_for_update().select_related('workshop').filter(code=code).first() if code else None
    require(not code or row, '工序不存在', status=404)
    if row:
        check_version(row, data['expectedVersion'])
    else:
        row = ProcessDefinition(workshop=workshops[data['workshopCode']], created_by_user_id=ctx.user_id)
    require(not ProcessDefinition.objects.filter(workshop=row.workshop, name=data['name']).exclude(pk=row.pk).exists(),
            '该车间已存在同名工序', code='PROCESS_NAME_CONFLICT', status=409)
    before = payload(row) if code else None
    row.name, row.enabled = data['name'], data['enabled']
    if code:
        touch(row, ctx)
    else:
        row.save()
    log(ctx, row, 'update_process_definition' if code else 'create_process_definition', {'before': before, 'after': payload(row)})
    return payload(row)


class Definitions(APIView):
    def get(self, request):
        context(request).require_business()
        require_workshops()
        require(request.query_params.get('pageSize', '20') in ('20', '50', '100'), '每页请选择20、50或100条')
        query = ProcessDefinition.objects.select_related('workshop')
        if request.query_params.get('workshop'):
            require(request.query_params['workshop'] in NAMES, '车间无效')
            query = query.filter(workshop__code=request.query_params['workshop'])
        enabled = request.query_params.get('enabled', '')
        require(enabled in ('', 'true', 'false'), '启停状态无效')
        if enabled:
            query = query.filter(enabled=enabled == 'true')
        term = request.query_params.get('q', '').strip()[:100]
        if term:
            query = query.filter(Q(name__icontains=term) | Q(code__icontains=term))
        return page_response(request, query.order_by('workshop__code', 'name', 'code'), payload)

    def post(self, request):
        ctx, data = context(request), validated(CreateInput, request)
        return item_response(execute(ctx, 'process-definition:create', data, lambda: save(ctx, None, data)))


class Definition(APIView):
    def get(self, request, code):
        context(request).require_business()
        row = ProcessDefinition.objects.select_related('workshop').filter(code=code).first()
        require(row, '工序不存在', status=404)
        return item_response(payload(row))

    def put(self, request, code):
        ctx, data = context(request), validated(UpdateInput, request)
        return item_response(execute(ctx, 'process-definition:update:' + code, data, lambda: save(ctx, code, data)))
