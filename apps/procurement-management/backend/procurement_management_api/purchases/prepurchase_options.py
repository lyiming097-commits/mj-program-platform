"""Candidate scopes reuse the same authorized lists and all their filters."""
import json
from rest_framework.views import APIView
from ..access.queries import context
from ..shared.errors import require
from ..shared.filter_options import filter_options
from .prepurchase_filters import parse
from .prepurchase_views import query, made_query


class DocumentFilterOptions(APIView):
    made = False

    def get(self, request):
        params = request.query_params.dict()
        field = params.get('field')
        require(field in (['ledgerId'] if self.made else ['ledgerId', 'unitExact']), '候选字段不存在')
        # Parse before removing fields so malformed or unknown filters still fail.
        parse(params, made=self.made)
        filters = json.loads(params.get('filters') or '{}')
        for key in (['ledgerId','ledgerName'] if field == 'ledgerId' else ['unit','unitExact']):
            filters.pop(key, None)
        params['filters'] = json.dumps(filters)
        rows = (made_query if self.made else query)(context(request), params)
        return filter_options(request, rows, value_field='ledger_id' if field == 'ledgerId' else 'item_snapshot__unit',
                              label_field='ledger__name' if field == 'ledgerId' else None,
                              description_field='ledger__code' if field == 'ledgerId' else None)


class MadeFilterOptions(DocumentFilterOptions):
    made = True
