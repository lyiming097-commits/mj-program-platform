from rest_framework.views import APIView
from ...access.queries import context
from ...shared.views import validated, item_response, page_response
from ..commands import execute
from . import serializers, queries, services


class Candidates(APIView):
    def get(self, request):
        ctx = context(request)
        query = serializers.CandidatesQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        task = queries.task_for(ctx, data['taskId'], data.get('ledgerId'))
        if data['selectionOnly']:
            from ...access.permissions import require_task_writer
            from ...tasks.mutation_guards import require_mutable_state
            require_task_writer(ctx, task)
            require_mutable_state(task=task)
        contracts = list(task.sources.exclude(document__contract_number='').values_list('document__contract_number', flat=True).distinct())
        customers = list(task.sources.exclude(document__customer_name='').values_list('document__customer_name', flat=True).distinct())
        due = task.confirmed_delivery_date or task.required_delivery_date
        return item_response({'ledgerId': str(task.ledger_id), 'ledgerName': task.ledger.name, 'taskId': str(task.pk), 'taskVersion': str(task.row_version),
            'orderNumber': task.number, 'contractName': '、'.join(contracts) or task.title,
            'customer': '、'.join(customers), 'deliveryDate': due.isoformat() if due else None,
            'workshop': data['workshop'], 'selectionOnly': data['selectionOnly'],
            'lines': queries.candidates(task, data['workshop'], data.get('productionLineIds'), selection_only=data['selectionOnly'], ctx=ctx)})


class Sheets(APIView):
    def get(self, request, pk=None):
        ctx = context(request)
        if pk:
            return item_response(queries.detail(queries.sheet_for(ctx, pk)))
        filters = serializers.ListQuery(data=request.query_params)
        filters.is_valid(raise_exception=True)
        query = queries.readable(ctx)
        for key, field in [('ledgerId', 'ledger_id'), ('taskId', 'task_id'), ('workshop', 'workshop__code')]:
            if key in filters.validated_data:
                query = query.filter(**{field: filters.validated_data[key]})
        if 'productionLineIds' in filters.validated_data:
            query = query.filter(lines__production_line_id__in=filters.validated_data['productionLineIds']).distinct()
        query = query.order_by('-updated_at', '-id')
        return page_response(request, query, queries.detail)

    def post(self, request, pk=None):
        ctx, data = context(request), validated(serializers.Save, request)
        task = queries.task_for(ctx, data['taskId'], data['ledgerId'])
        ctx.require_business()
        from ...access.permissions import require_task_writer
        from ...task_handoff.workshops import receiving_name
        require_task_writer(ctx, task)
        workshop_name = receiving_name(task.ledger_id, data['workshop'])
        return item_response(execute(ctx, task.ledger_id, f'production-sheet-save:{pk or task.pk}', data,
            lambda: services.save(ctx, task, data, queries.sheet_for(ctx, pk) if pk else None, workshop_name=workshop_name)))


class Export(APIView):
    def get(self, request, pk):
        from ...documents.production_excel import export_response, production_document
        return export_response(production_document(queries.sheet_for(context(request), pk)))
