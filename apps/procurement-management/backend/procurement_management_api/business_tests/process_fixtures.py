"""Explicit commands and historical execution facts for isolated production tests."""
from decimal import Decimal
from .test_workshops import WorkshopFixtures
from ..workshops.models import WorkshopTask


class ProcessFixtures(WorkshopFixtures):
    def setup_processes(self):
        self.setup_workshops()

    def process_issue(self, codes=('sheet_cut', 'sheet_bend'), hours='0.1', piece='0.2'):
        order, product = self.source()
        context = self.api('get', f'production-tasks/{order.pk}')['item']
        result = self.issue_via_sheet(order.pk, self.cmd(order,
            routeSignature=context['routeSignature'], routes=[{'lineId': str(line.pk),
                'steps': [{'processCode': code} for code in codes]} for line in order.lines.all()]))['item']
        # Existing issued facts may have hours from before procurement/production
        # separation; no live configuration endpoint is used to create them.
        for task in WorkshopTask.objects.filter(pk__in=result['taskIds']):
            for step in task.execution_steps.all():
                step.unit_hours = Decimal(piece or hours) if piece or hours else None
                step.hours_source = 'historical' if step.unit_hours else 'missing'
                step.save()
        return WorkshopTask.objects.get(pk=result['taskIds'][0]), product
