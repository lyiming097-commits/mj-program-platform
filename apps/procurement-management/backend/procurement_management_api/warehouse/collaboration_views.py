from django.core import signing
from uuid import UUID
from django.db.models import Q, Max
from django.db.models.functions import Greatest
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.views import APIView
from rest_framework.response import Response
from ..access.queries import context
from ..catalogs.models import Ledger
from ..shared.errors import require
from .service_auth import authorize
from .publications import dispatch, source_payload
from .collaboration_models import WarehousePublication


class DispatchView(APIView):
    def post(self, request):
        return Response({'ok':True, **dispatch(context(request), request.data)})


class InternalView(APIView):
    authentication_classes = []
    permission_classes = []

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        authorize(request)


class LedgerFeed(InternalView):
    def get(self, request):
        return Response({'ok':True, 'items':[{'id':str(x.pk), 'code':x.code, 'name':x.name, 'enabled':x.enabled} for x in Ledger.objects.order_by('pk')]})


class SourceFeed(InternalView):
    def get(self, request, pk=None):
        query = WarehousePublication.objects.select_related('order__ledger', 'order__ordered_contract').annotate(
            item_changed=Max('order__lines__item__updated_at'),
            changed_at=Greatest('updated_at', 'order__updated_at', 'order__ledger__updated_at', 'item_changed'))
        if pk:
            row = query.filter(order_id=pk).first()
            require(row is not None, '来源尚未发布或不存在', code='SOURCE_NOT_PUBLISHED', status=404)
            return Response({'ok':True, 'item':source_payload(row)})
        try:
            limit = int(request.query_params.get('limit', 200))
            require(1 <= limit <= 500, '分页大小须在1至500之间')
            cursor = request.query_params.get('cursor')
            window = signing.loads(cursor, salt='warehouse-source-v1') if cursor else {
                'since':request.query_params.get('updatedSince'), 'until':request.query_params.get('syncUntil') or timezone.now().isoformat(),
                'ledger':request.query_params.get('ledgerId'), 'after':None}
            if window['ledger']:
                UUID(str(window['ledger']))
            until = parse_datetime(window['until'])
            since = parse_datetime(window['since']) if window['since'] else None
            require(until is not None and timezone.is_aware(until) and (not window['since'] or since is not None and timezone.is_aware(since) and since <= until), '同步时间窗口无效')
            query = query.filter(changed_at__lte=until)
            if since:
                query = query.filter(changed_at__gte=since)
            if window['ledger']:
                query = query.filter(ledger_id=window['ledger'])
            if window['after']:
                stamp, ident = window['after']
                stamp = parse_datetime(stamp)
                query = query.filter(Q(changed_at__gt=stamp) | Q(changed_at=stamp, pk__gt=ident))
            rows = list(query.order_by('changed_at', 'pk')[:limit+1])
            more, rows = len(rows)>limit, rows[:limit]
            next_cursor = None
            if more:
                window['after'] = [rows[-1].changed_at.isoformat(), str(rows[-1].pk)]
                next_cursor = signing.dumps(window, salt='warehouse-source-v1')
            return Response({'ok':True, 'items':[source_payload(x) for x in rows], 'syncUntil':window['until'], 'nextCursor':next_cursor})
        except (ValueError, TypeError, KeyError, signing.BadSignature):
            require(False, '同步参数或游标无效')


class FeedbackView(InternalView):
    def post(self, request):
        from .feedback import receive_feedback
        return Response({'ok':True, 'item':receive_feedback(request.data)})
