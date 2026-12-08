from uuid import uuid4
from unittest.mock import patch
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_task_handoff as handoff
from ..production_bridge.delivery import deliver
from ..task_handoff.models import ProductionSheetClaim, ProductionSheetDispatch
from ..tasks.flow_materials import material_executions
from ..workshops.models import WorkshopTask


class ProductionDispatchProjectionTests(WorkshopFixtures, ProcurementTests):
    sheet = handoff.TaskSheetDispatchTests.sheet
    send = handoff.TaskSheetDispatchTests.send

    def setUp(self):
        super().setUp()
        self.setup_workshops()
        self.production, self.product = self.source()
        self.order, self.line = self.product.task, self.production.lines.get()

    def fact(self):
        return material_executions(self.order)[0]

    def test_pending_receipt_and_delivery_error_read_exact_source_without_execution(self):
        outgoing = self.send(self.sheet())['item']
        pending = self.fact()
        self.assertEqual(pending['productionSources'][0]['workshopCodes'], ['wood'])
        self.assertEqual(pending['productionSources'][0]['workshopBasis'], 'dispatch')
        self.assertEqual(pending['productionDispatches'][0]['status'], 'pending')
        self.assertEqual(pending['executionAuthority'], 'scheduling')
        self.assertEqual(pending['productionDispatches'][0]['productionLineId'], str(self.line.pk))
        self.assertEqual(Decimal(pending['completedQuantity']), 0)
        with patch('procurement_management_api.production_bridge.transport.call', side_effect=AssertionError('no remote reads')):
            with CaptureQueriesContext(connection) as queries:
                self.fact()
        self.assertTrue(all(row['sql'].lstrip().upper().startswith('SELECT') for row in queries))
        self.assertIsNone(deliver(outgoing['id'], sender=lambda *_: {}))
        self.assertTrue(self.fact()['productionDispatches'][0]['error'])
        remote = str(uuid4())
        deliver(outgoing['id'], sender=lambda *_: {'dispatchId': outgoing['id'], 'status': 'received', 'sheetId': remote})
        received = self.fact()
        self.assertEqual(received['productionDispatches'][0]['status'], 'received')
        self.assertEqual(received['productionDispatches'][0]['remoteSheetId'], remote)
        self.assertTrue(received['productionDispatches'][0]['receivedAt'])
        self.assertEqual(received['productionDispatches'][0]['error'], '')
        self.production.refresh_from_db()
        self.assertEqual(self.production.status, 'draft')
        self.assertFalse(WorkshopTask.objects.exists())
        self.assertEqual(Decimal(received['completedQuantity']), 0)

    def test_partial_dispatch_does_not_claim_unselected_sibling_or_same_material_other_task(self):
        sheet = self.sheet(extra=True)
        self.send(sheet, [sheet['lines'][0]['id']])
        fact = self.fact()
        self.assertEqual(len(fact['productionSources']), 2)
        self.assertEqual(len(fact['productionDispatches']), 1)
        self.assertEqual(fact['productionSources'][1]['workshopCodes'], [])
        self.assertIsNone(fact['productionSources'][1]['dispatch'])
        _, other_product = self.source()
        self.assertEqual(material_executions(other_product.task)[0]['productionDispatches'], [])

    def test_withdrawal_keeps_destination_until_final_then_new_dispatch_wins(self):
        sheet = self.sheet()
        outgoing = self.send(sheet)['item']
        dispatch = ProductionSheetDispatch.objects.get(pk=outgoing['id'])
        dispatch.status = 'withdrawing'
        dispatch.withdrawal = {'error': '仓储核验暂不可用'}
        dispatch.save()
        fact = self.fact()
        self.assertEqual(fact['productionSources'][0]['workshopCodes'], ['wood'])
        self.assertEqual(fact['productionDispatches'][0]['status'], 'withdrawing')
        self.assertEqual(fact['productionDispatches'][0]['error'], '仓储核验暂不可用')
        dispatch.status = 'withdrawn'
        dispatch.save()
        dispatch.claims.update(active=False)
        fact = self.fact()
        self.assertEqual(fact['productionSources'][0]['workshopCodes'], [])
        self.assertEqual(fact['productionDispatches'][0]['status'], 'withdrawn')
        sheet['version'] = outgoing['version']
        new = self.send(sheet)['item']
        self.assertEqual(self.fact()['productionDispatches'][0]['id'], new['id'])
        self.assertEqual(self.fact()['productionDispatches'][0]['status'], 'pending')

    def test_detail_permissions_and_proxy_keep_existing_contract(self):
        self.send(self.sheet())
        for user, actor in [('buyer', None), ('buyer', 'manager')]:
            detail = self.api('get', f'tasks/{self.order.pk}/execution-detail', user=user, actor=actor)['item']
            fact = next(row for row in detail['taskFlow']['materialExecutions'] if row['productionOrderIds'])
            self.assertEqual(fact['productionDispatches'][0]['status'], 'pending')
        self.api('get', f'tasks/{self.order.pk}/execution-detail', user='outsider', status=404)

    def test_projection_uses_bounded_queries_and_does_not_select_frozen_bom_json(self):
        sheet = self.sheet(extra=True)
        first = self.send(sheet, [sheet['lines'][0]['id']])['item']
        with CaptureQueriesContext(connection) as before:
            self.fact()
        sheet['version'] = first['version']
        self.send(sheet)
        with CaptureQueriesContext(connection) as after:
            fact = self.fact()
        self.assertEqual(len(before), len(after))
        self.assertEqual(len(fact['productionDispatches']), 2)
        claim_query = next(row['sql'] for row in after if 'FROM "production_sheet_claims"' in row['sql'])
        self.assertNotIn('"snapshot"', claim_query)
        self.assertNotIn('"payload"', claim_query)
        self.assertNotIn('"result"', claim_query)

    def test_mismatched_source_identity_is_not_projected(self):
        self.send(self.sheet())
        ProductionSheetClaim.objects.update(source_key='production:' + str(uuid4()))
        self.assertEqual(self.fact()['productionDispatches'], [])
        self.assertEqual(self.fact()['productionSources'][0]['workshopCodes'], [])
