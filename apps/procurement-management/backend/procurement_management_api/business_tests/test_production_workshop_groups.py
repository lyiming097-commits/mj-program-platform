"""Read-only workshop scopes are exact, current, and queried in bulk."""
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from .legacy_workshops import historical_order
from ..production.models import ProductionLine
from ..tasks.flow_materials import material_executions
from ..workshops.models import WorkshopTask


class ProductionWorkshopGroupsTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()
        self.production, self.product = self.source()
        self.order = self.product.task
        self.line = self.production.lines.get()

    def sources(self):
        return material_executions(self.order)[0]['productionSources']

    def test_drafts_are_unassigned_without_reading_production_configuration(self):
        result = self.sources()
        self.assertEqual(result[0]['productionLineId'], str(self.line.pk))
        self.assertEqual(result[0]['productionOrderId'], str(self.production.pk))
        self.assertEqual(result[0]['workshopCodes'], [])
        self.assertEqual(result[0]['workshopBasis'], 'unassigned')
        self.assertEqual(result[0]['quantity'], '10.000000')
        self.assertFalse(WorkshopTask.objects.exists())
        self.production.refresh_from_db()
        self.assertEqual(self.production.status, 'draft')

    def test_actual_execution_overrides_changed_configuration_and_deduplicates_segments(self):
        historical_order(self.production, self.product, ['wood'])
        result = self.sources()
        self.assertEqual(result[0]['workshopCodes'], ['wood'])
        self.assertEqual(result[0]['workshopBasis'], 'actual')
        fact = material_executions(self.order)[0]
        self.assertEqual(fact['workshops'][0]['productionLineId'], str(self.line.pk))
        WorkshopTask.objects.filter(production_line=self.line).update(status='cancelled')
        self.production.status = 'draft'; self.production.progress_authority = 'external'; self.production.save()
        self.assertEqual(self.sources()[0]['workshopCodes'], [])

    def test_same_item_different_sources_remain_exact_and_query_count_does_not_grow(self):
        with CaptureQueriesContext(connection) as first:
            self.sources()
        for index in range(2, 10):
            ProductionLine.objects.create(ledger=self.ledger, order=self.production, line_no=index,
                item=self.item, item_code=self.item.code, item_name=self.item.name, unit='件',
                quantity='0.123456', created_by_user_id='manager')
        with CaptureQueriesContext(connection) as many:
            result = self.sources()
        self.assertEqual(len(result), 9)
        self.assertEqual(len({row['productionLineId'] for row in result}), 9)
        self.assertEqual(len(first), len(many))
