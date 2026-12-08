from django.db.models import Count
from django.urls import path
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from ...companies.scope import get_company
from ...platform_api.permissions import ReadOrAppAdminPermission, AppAdminPermission
from .client import ProcurementClient
from .configuration import configure, retry
from .models import ProcurementConnection


def connection_status(row):
    counts = {}
    for query in (row.sources, row.production_sources):
        for value in query.values('status').annotate(total=Count('pk')):
            counts[value['status']] = counts.get(value['status'], 0) + value['total']
    return {'id':str(row.pk), 'companyId':str(row.company_id), 'companyName':row.company.name, 'ledgerId':str(row.ledger_id),
        'ledgerName':row.ledger_name, 'warehouseIds':row.warehouse_ids, 'enabled':row.enabled,
        'version':str(row.version), 'lastSuccessfulAt':row.last_success_at, 'productionLastSuccessfulAt':row.production_last_success_at,
        'error':'；'.join(x for x in [row.last_error, '生产领料：'+row.feeding_error if row.feeding_error else '', '生产来源：'+row.production_error if row.production_error else ''] if x),
        'retryRequested':row.retry_requested,
        'sourceCounts':counts,
        'feedbackCounts':{x['status']:x['total'] for x in row.messages.values('status').annotate(total=Count('pk'))},
        'issues':[{'orderId':str(x.order_id), 'number':x.source_snapshot.get('number',''), 'reason':x.error}
                  for x in row.sources.filter(status='blocked').order_by('-updated_at')[:50]] +
                 [{'orderId':str(x.task_id), 'number':x.source_snapshot.get('number',''), 'reason':'生产来源：'+x.error}
                  for x in row.production_sources.filter(status='blocked').order_by('-updated_at')[:50]] + [{'orderId':str(x.task_id), 'number':x.feeding_snapshot.get('number',''), 'reason':'生产领料：'+x.feeding_error} for x in row.production_sources.exclude(feeding_error='').order_by('-updated_at')[:50]],
        'feedbackIssues':[{'kind':x.kind, 'key':x.source_key, 'reason':x.last_error}
                         for x in row.messages.exclude(last_error='').exclude(status='sent').order_by('-pk')[:50]]}


class ConnectionView(APIView):
    permission_classes = [IsAuthenticated, ReadOrAppAdminPermission]

    def get(self, request):
        company = get_company(request.query_params.get('companyId'))
        query = ProcurementConnection.objects.select_related('company')
        if company:
            query = query.filter(company=company)
        return Response({'ok':True, 'items':[connection_status(x) for x in query.order_by('pk')]})

    def post(self, request):
        # The remote validation finishes before configure() opens its transaction.
        ledgers = ProcurementClient().ledgers()
        return Response({'ok':True, 'item':connection_status(configure(request.data, ledgers))})


class LedgerView(APIView):
    permission_classes = [IsAuthenticated, AppAdminPermission]

    def get(self, request):
        return Response({'ok':True, 'items':ProcurementClient().ledgers()})


class RetryView(APIView):
    permission_classes = [IsAuthenticated, AppAdminPermission]

    def post(self, request):
        return Response({'ok':True, 'item':connection_status(retry(request.data.get('companyId')))})


urlpatterns = [path('', ConnectionView.as_view()), path('ledgers', LedgerView.as_view()), path('retry', RetryView.as_view())]
