from uuid import UUID
from rest_framework.response import Response
from rest_framework.views import APIView
from ..access.queries import context
from ..access.permissions import visible_tasks, visible_purchases
from ..shared.errors import require
from ..shared.serializers import record
from ..catalogs.models import Ledger
from .models import WarehouseSyncRun
from .runner import request_sync


def can_read(ctx, ledger_id):
    if not ctx.can_use_business:
        require(visible_tasks(ctx).filter(ledger_id=ledger_id).exists() or visible_purchases(ctx).filter(ledger_id=ledger_id).exists(), '无权读取该账套事实', status=403)


def report(run, ctx):
    result = record(run, exclude=('lease_token', 'lease_until', 'cursor', 'scopes',
                                 'pages_purge_started_at', 'pages_purged_at'))
    if not ctx.can_use_business:
        # A ledger sync may include orders outside this reader's task scope.
        result['errors'] = [{'error': '部分仓储事实未同步，请联系采购负责人核对'}] if run.errors else []
        result['unboundRecords'] = []
        for key in ('requestedByUserId', 'actorUserId', 'createdByUserId', 'updatedByUserId'):
            result.pop(key, None)
    return result


class SyncCollection(APIView):
    def get(self, request):
        ctx = context(request)
        ledgers = Ledger.objects.filter(enabled=True)
        requested = request.query_params.get('ledgerId')
        if requested:
            try:
                requested = UUID(requested)
            except ValueError:
                require(False, '账套格式无效')
            can_read(ctx, requested)
            ledgers = ledgers.filter(pk=requested)
        elif not ctx.can_use_business:
            ids = set(visible_tasks(ctx).values_list('ledger_id', flat=True)) | set(visible_purchases(ctx).values_list('ledger_id', flat=True))
            ledgers = ledgers.filter(pk__in=ids)
        rows = []
        for ledger in ledgers:
            run = WarehouseSyncRun.objects.filter(ledger=ledger).order_by('-created_at', '-pk').first()
            if run:
                rows.append(report(run, ctx))
        return Response({'ok': True, 'items': rows, 'totalPages': 1})

    def post(self, request):
        ctx = context(request)
        try:
            ledger_id = UUID(str(request.data.get('ledgerId')))
        except (ValueError, TypeError):
            require(False, '主动同步必须指定具体账套')
        can_read(ctx, ledger_id)
        run = request_sync(ledger_id, ctx=ctx, trigger='manual')
        return Response({'ok': True, 'item': report(run, ctx)}, status=202)


class SyncDetail(APIView):
    def get(self, request, pk):
        ctx = context(request)
        run = WarehouseSyncRun.objects.filter(pk=pk).first()
        require(run is not None, '同步任务不存在', status=404)
        can_read(ctx, run.ledger_id)
        return Response({'ok': True, 'item': report(run, ctx)})
