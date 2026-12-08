from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ...platform_api.actor import actor_from_request
from ...platform_api.pagination import WarehousePagination
from ...application.batch_outbound.service import process_batch
from ...application.batch_outbound.catalog import record_kind
from ..models import OutboundOrder
from .commands import CandidateQuery, validate_input
from .candidates import candidate_query, candidate_rows, SERIALIZERS


class OutboundBatchViewSet(GenericViewSet):
    http_method_names = ['get', 'post', 'head', 'options']
    pagination_class = WarehousePagination

    @action(detail=False, methods=['get'])
    def candidates(self, request):
        schema = CandidateQuery(data=dict(request.query_params.items()))
        schema.is_valid(raise_exception=True)
        params = schema.validated_data
        page = self.paginate_queryset(candidate_query(params))
        return self.get_paginated_response(candidate_rows(page, params, request))

    @action(detail=False, methods=['post'], url_path=r'(?P<stage>create|save|approve|prepare|post|archive|defer|reopen|dispatch|arrive|receive)')
    def execute(self, request, stage=None):
        payload = validate_input(request.data, stage)
        documents = process_batch(stage, payload, actor=actor_from_request(request))
        kind = record_kind(payload['type'])
        records = SERIALIZERS[kind](documents, many=True, context={'request': request}).data
        items = []
        for row, record in zip(payload['items'], records):
            actual_ids = list(OutboundOrder.objects.filter(production_requisition_id=record['id'], receipt_token=row['key']).values_list('pk', flat=True)) if kind == 'requisition' and stage == 'post' else []
            items.append({**record, 'recordType': kind, 'recordKey': kind + ':' + record['id'],
                          'clientKey': row.get('clientKey'), 'actualOutboundIds': [str(ident) for ident in actual_ids]})
        return Response({'ok': True, 'items': items, 'type': payload['type'], 'stage': stage,
                         'message': f'本批 {len(items)} 张单据已全部提交'})
