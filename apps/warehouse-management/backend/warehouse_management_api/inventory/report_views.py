from django.utils import timezone

from ..application.errors import DomainError
from ..platform_api.viewsets import WarehouseReadOnlyViewSet
from .report_queries import ReportQuery, inventory_report


class InventoryReportViewSet(WarehouseReadOnlyViewSet):
    """Only GET is exposed by the explicit report routes."""
    http_method_names = ['get', 'head', 'options']

    def report(self, request):
        params = dict(request.query_params.items())
        business_date = timezone.localdate().isoformat()
        fiscal_keys = ('fiscalYear', 'fiscalPeriod', 'fiscalYearEnd', 'fiscalPeriodEnd')
        if any(params.get(key) not in (None, '') for key in fiscal_keys):
            raise DomainError('库存台账固定查询服务端当前业务日期，不支持历史会计期间', code='INVALID_PERIOD')
        if any(params.get(key) not in (None, '', business_date) for key in ('dateStart', 'dateEnd')):
            raise DomainError('库存台账固定查询服务端当前业务日期', code='INVALID_PERIOD')
        params['dateStart'] = business_date
        params['dateEnd'] = business_date
        query = ReportQuery(data=params)
        query.is_valid(raise_exception=True)
        result = inventory_report(query.validated_data, ledger=True)
        page = self.paginate_queryset(result['items'])
        response = self.get_paginated_response(page)
        response.data['summary'] = result['summary']
        return response

    def ledger(self, request):
        return self.report(request)
