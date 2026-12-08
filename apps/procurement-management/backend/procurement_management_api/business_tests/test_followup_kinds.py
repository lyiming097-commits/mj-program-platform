import csv
import io
from datetime import timedelta
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from .base import ProcurementTests, PREFIX
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..warehouse.models import WarehouseFeedback
from ..purchase_followup.query import QueryInput
from ..purchase_followup.reference import read_reference
from ..purchase_followup.sql_query import read_page, filter_options
from ..purchase_followup.views import ExportView


class FollowupKindsTests(ProcurementTests):
    def seed(self, kind, count=3, ledger=None):
        ledger = ledger or self.ledger
        order = PurchaseOrder.objects.create(
            ledger=ledger, number=f'{kind}-{ledger.code}', kind=kind, status='ordered',
            buyer_user_id='buyer', purpose='independent',
            header={'supplierSnapshot': {'name': f'{kind}供应商'}},
            required_date=timezone.localdate() - timedelta(days=2), created_by_user_id='test')
        lines = [PurchaseOrderLine.objects.create(
            ledger=ledger, order=order, line_no=i + 1, item_name=f'{kind}物料{i}',
            unit='件', quantity='10.123456', created_by_user_id='test') for i in range(count)]
        return order, lines

    def query(self, **changes):
        return self.api('post', 'purchase-followup/query', {'ledgerId': str(self.ledger.pk), 'status': 'all', **changes})

    def params(self, **changes):
        serializer = QueryInput(data={'ledgerId': str(self.ledger.pk), 'status': 'all', **changes})
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def export(self, **changes):
        request = self.factory.post(PREFIX + 'purchase-followup/export',
            {'ledgerId': str(self.ledger.pk), 'status': 'all', **changes}, format='json')
        request.auth_user_id = 'buyer'
        response = ExportView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        return list(csv.reader(io.StringIO(b''.join(response.streaming_content).decode('utf-8-sig'))))

    def test_type_applies_to_rows_global_counts_groups_candidates_and_full_export(self):
        self.seed('purchase', 3)
        self.seed('outsource', 25)
        self.seed('outsource', 1, self.other)
        self.assertEqual(self.query()['total'], 28)  # Old clients retain the combined view.
        for kind, total in [('purchase', 3), ('outsource', 25)]:
            result = self.query(kind=kind, group='supplier')
            self.assertEqual(result['total'], total)
            self.assertEqual({row['kind'] for row in result['items']}, {kind})
            self.assertEqual(next(tab['count'] for tab in result['tabs'] if tab['id'] == 'all'), total)
            self.assertEqual(sum(group['count'] for group in result['groupMeta'].values()), total)
            options = self.api('post', 'purchase-followup/filter-options',
                {'ledgerId': str(self.ledger.pk), 'kind': kind, 'field': 'supplier', 'filters': {'supplier': '无匹配'}, 'page': 99})
            self.assertEqual(options['items'], [{'value': f'{kind}供应商', 'label': f'{kind}供应商'}])
            exported = self.export(kind=kind)
            self.assertEqual(len(exported), total + 1)
            self.assertTrue(all(f'{kind}物料' in row[0] for row in exported[1:]))
            if kind == 'outsource':
                self.assertEqual(exported[0][0], '委外合同 / 加工件')
                self.assertNotIn('仓库验货', exported[0])
        self.assertEqual(self.api('post', 'purchase-followup/query', {'kind': 'outsource', 'status': 'all'})['total'], 26)

    def test_outsource_receipt_completion_and_partial_quantities_keep_existing_rules(self):
        _, lines = self.seed('outsource', 2)
        for i, line in enumerate(lines):
            qty = '10.123456' if i == 0 else '2.000001'
            WarehouseFeedback.objects.create(ledger=self.ledger, order_line=line,
                source_app='warehouse-management', external_id=str(line.pk), source_revision=1,
                received_quantity=qty, qualified_quantity=qty, inspection_required=False,
                status='completed' if i == 0 else 'partial', as_of=timezone.now(),
                source_snapshot={'postedQuantity': qty, 'documents': [{'documentDate': timezone.localdate().isoformat(), 'receivedQuantity': qty}]},
                created_by_user_id='test')
        result = self.query(kind='outsource')
        tabs = {tab['id']: tab['count'] for tab in result['tabs']}
        self.assertEqual([tabs[k] for k in ['all', 'completed', 'follow', 'remaining', 'todayActual']], [2, 1, 1, 1, 2])
        self.assertEqual(tabs['pendingInspection'], 0)
        partial = next(row for row in result['items'] if row['id'] == str(lines[1].pk))
        self.assertEqual(partial['warehouseExact']['remaining'], '8.123455')
        self.assertFalse(partial['inspectionApplicable'])

    def test_empty_disabled_ledger_validation_and_effective_identity(self):
        self.assertEqual(self.query(kind='outsource')['total'], 0)
        self.seed('outsource', 1)
        self.api('post', 'purchase-followup/query', {'kind': 'outsource'}, user='outsider', actor='manager', status=403)
        self.assertEqual(self.api('post', 'purchase-followup/query', {'kind': 'outsource'}, user='buyer', actor='outsider')['total'], 1)
        from ..access.models import BusinessRoleRule
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        self.api('post', 'purchase-followup/query', {'kind': 'outsource'}, user='buyer', status=403)
        self.ledger.enabled = False
        self.ledger.save()
        self.api('post', 'purchase-followup/query', {'ledgerId': str(self.ledger.pk), 'kind': 'outsource'}, status=400)
        self.api('post', 'purchase-followup/query', {'kind': 'invalid'}, status=400)
        for path in ['bootstrap', 'access/me']:
            payload = self.api('get', path)
            self.assertTrue((payload.get('access') or payload)['features']['purchaseFollowupKinds'])

    def test_postgresql_parity_and_bounded_query_projection_for_each_type(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL collection parity')
        self.seed('purchase', 35)
        self.seed('outsource', 55)
        ctx = self.ctx()
        for kind in ['all', 'purchase', 'outsource']:
            for changes in [{}, {'page': 2}, {'group': 'supplier'}, {'status': 'delayed'}, {'q': '物料1'}, {'filters': {'supplier': f'{kind}供应商'}}]:
                params = self.params(kind=kind, **changes)
                expected = read_reference(ctx, params)[0]
                with CaptureQueriesContext(connection) as queries:
                    actual = read_page(ctx, params)
                self.assertEqual(actual, expected, (kind, changes))
                self.assertLessEqual(len(queries), 22)
                self.assertLessEqual(len(actual['items']), 20)
            candidates = filter_options(ctx, self.params(kind=kind, field='supplier'))
            self.assertEqual(len(candidates['items']), 2 if kind == 'all' else 1)
