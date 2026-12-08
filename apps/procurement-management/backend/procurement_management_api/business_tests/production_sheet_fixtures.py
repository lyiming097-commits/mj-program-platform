"""Saved task-sheet fixtures exercise the retained public issuance command."""
from django.utils import timezone

from ..production.models import ProductionOrder
from ..workshops.models import Workshop
from ..workshops.process_catalog import PROCESSES
from ..workshops.production_sheets.models import ProductionTaskSheet, ProductionTaskSheetLine


class ProductionSheetIssueFixtures:
    def sheet_issue_command(self, order, source):
        """Prepare an explicit saved document before testing its issue command."""
        if not isinstance(order, ProductionOrder):
            order = ProductionOrder.objects.get(pk=order)
        steps = [step for route in source.get('routes', []) for step in route['steps']]
        workshop_code = PROCESSES.get(steps[0]['processCode'], ('', 'sheet'))[1] if steps else 'sheet'
        workshop = Workshop.objects.get(ledger_id=order.ledger_id, code=workshop_code)
        sheet, created = ProductionTaskSheet.objects.get_or_create(
            ledger_id=order.ledger_id, number='TEST-' + str(order.pk), defaults={
                'task_id': order.task_id, 'workshop': workshop, 'document_date': timezone.localdate(),
                'contract_name': '隔离生产任务单', 'order_number': order.task.number,
                'leader_user_id': 'production', 'leader_name': 'production',
                'compiler_user_id': 'manager', 'compiler_name': 'manager',
                'task_type': 'standard', 'purposes': ['发货生产'], 'created_by_user_id': 'manager'})
        if created:
            for index, line in enumerate(order.lines.order_by('line_no', 'pk'), 1):
                ProductionTaskSheetLine.objects.create(ledger_id=order.ledger_id, sheet=sheet,
                    production_line=line, line_no=index, item=line.item, item_code=line.item_code,
                    item_name=line.item_name, unit=line.unit, quantity=line.quantity,
                    production_number=order.number, due_date=order.required_date or timezone.localdate(),
                    created_by_user_id='manager')
        body = {'operationId': source['operationId'], 'expectedVersion': str(sheet.row_version),
            'productionLineIds': [str(line.production_line_id) for line in sheet.lines.all()],
            'sources': [{'sourceId': str(order.pk), **{key: value for key, value in source.items()
                if key not in ('operationId', 'workshops')}, 'routes': source.get('routes', [])}]}
        return f'workshops/production-sheets/{sheet.pk}/issue', body

    def issue_via_sheet(self, order, source, **kwargs):
        path, body = self.sheet_issue_command(order, source)
        result = self.api('post', path, body, **kwargs)
        return {**result, 'item': result['item']['sources'][0]} if result.get('ok') else result
