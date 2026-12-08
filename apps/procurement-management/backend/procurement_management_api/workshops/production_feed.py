from uuid import UUID
from django.core import signing
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.response import Response
from ..warehouse.collaboration_views import InternalView
from ..shared.errors import require
from .models import WarehouseCollaboration
from .production_publications import payload


class ProductionSources(InternalView):
    def get(self, request, pk=None):
        if request.query_params.get('purpose') == 'feeding':
            from .feeding_feed import response
            return response(request, pk)
        rows = WarehouseCollaboration.objects.exclude(company_id='').exclude(source_snapshot={}).select_related('task__workshop', 'task__procurement_task', 'ledger')
        if pk:
            row = rows.filter(task_id=pk).first()
            require(row is not None, '生产来源尚未下推或不存在', status=404)
            return Response({'ok':True, 'item':payload(row)})
        try:
            size = int(request.query_params.get('limit', 200))
            require(1 <= size <= 500, '分页大小须在1至500之间')
            cursor = request.query_params.get('cursor')
            window = signing.loads(cursor, salt='workshop-production-v1') if cursor else {
                'ledger':request.query_params.get('ledgerId'), 'after':None,
                'until':request.query_params.get('syncUntil') or timezone.now().isoformat()}
            require(window['ledger'], '请选择同步账套')
            UUID(window['ledger'])
            until = parse_datetime(window['until'])
            require(until is not None and timezone.is_aware(until), '同步窗口无效')
            # Full bounded scans also carry tombstones when parent eligibility changes.
            rows = rows.filter(ledger_id=window['ledger'], created_at__lte=until)
            if window['after']:
                rows = rows.filter(pk__gt=window['after'])
            result = list(rows.order_by('pk')[:size+1])
            more, result = len(result)>size, result[:size]
            next_cursor = None
            if more:
                window['after'] = str(result[-1].pk)
                next_cursor = signing.dumps(window, salt='workshop-production-v1')
            return Response({'ok':True, 'items':[payload(x) for x in result], 'syncUntil':window['until'], 'nextCursor':next_cursor})
        except (ValueError, TypeError, KeyError, signing.BadSignature):
            require(False, '生产来源同步参数无效')
