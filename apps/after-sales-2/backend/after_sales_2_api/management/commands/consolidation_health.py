import json
from pathlib import Path
from decimal import Decimal
from django.apps import apps
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Sum
from ...models import ServiceProject, PresalesTask, PresalesWorkLog
from ...consolidation_models import ConsolidationMapping
from .consolidate_legacy import verify_files


class Command(BaseCommand):
    help='Read-only checks while target remains behind maintenance gate'

    def add_arguments(self,parser):
        parser.add_argument('--report',required=True)

    def handle(self,*args,**options):
        report=json.loads(Path(options['report']).read_text())
        if report.get('status')!='passed' or not report.get('applied'):
            raise CommandError('Import did not pass')
        for model in apps.get_app_config('after_sales_2_api').get_models():
            if model._meta.db_table.startswith('consolidation_'):continue
            expected=report['target_after'][model._meta.db_table]
            if model.objects.count()!=expected:raise CommandError('Count changed: '+model._meta.db_table)
        effective=PresalesWorkLog.objects.filter(voided_at__isnull=True).aggregate(total=Sum('hours'))['total'] or Decimal(0)
        if effective!=Decimal(report['target_after']['effective_work_hours']):raise CommandError('Work hours changed')
        source=json.loads((Path(options['report']).parent.parent/'frozen-after-sales.json').read_text())
        verify_files(source)
        if ConsolidationMapping.objects.count()!=sum(report['source_counts'].values()):raise CommandError('Incomplete provenance ledger')
        self.stdout.write('Counts, effective hours, migration ledger and all attachment hashes verified')
