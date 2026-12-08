import json
from urllib.parse import urlencode
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from ..purchases.models import PurchaseOrder, PurchaseOrderLine


class PurchaseApprovalInboxTests(ProcurementTests):
    def add(self, number, *, ledger=None, approver='manager', status='pending', lines=1):
        ledger = ledger or self.ledger
        order = PurchaseOrder.objects.create(ledger=ledger, number=number, status=status,
            approver_user_id=approver, created_by_user_id='buyer')
        for index in range(lines):
            PurchaseOrderLine.objects.create(ledger=ledger, order=order, line_no=index + 1,
                item=self.item, item_name=f'物料 {index}', unit='件', quantity=1,
                created_by_user_id='buyer')
        return order

    def read(self, **params):
        return self.api('get', 'purchases/approvals?' + urlencode(params))

    def test_only_pending_lines_and_bounded_paging_without_business_detail(self):
        self.add('draft', status='draft')
        self.add('approved', status='approved')
        with patch('procurement_management_api.purchases.queries.purchase_detail', side_effect=AssertionError('detail read')):
            self.add('pending', lines=25)
            with CaptureQueriesContext(connection) as small:
                first = self.read(page=1, pageSize=20)
            for i in range(10):
                self.add(f'extra-{i}', lines=3)
            with CaptureQueriesContext(connection) as large:
                result = self.read(page=1, pageSize=20)
        self.assertEqual((first['total'], len(first['items'])), (25, 20))
        self.assertEqual((result['total'], len(result['items'])), (55, 20))
        self.assertLessEqual(len(large), len(small) + 1)
        self.assertLessEqual(len(large), 8)
        for row in large:
            self.assertTrue(row['sql'].lstrip().upper().startswith('SELECT'))
            self.assertNotIn('warehouse_', row['sql'])
            self.assertNotIn('bom_', row['sql'])
        self.assertNotIn('lines', result['items'][0])
        self.assertEqual(result['items'][0]['purchaseId'], result['items'][0]['id'])

    def test_full_scope_candidates_and_server_filters(self):
        self.add('CG-A', approver='manager', lines=21)
        self.add('CG-B', approver='manager2')
        page = self.read(pageSize=20)
        self.assertEqual(page['filterOptions']['by'], ['manager', 'manager2'])
        for filters, count in [({'title': 'CG-A · 物料 0'}, 1), ({'by': 'manager2'}, 1), ({'status': '无审批权限'}, 0)]:
            self.assertEqual(self.read(filters=json.dumps(filters))['total'], count)

    def test_pages_do_not_duplicate_and_stale_page_clamps_after_approval(self):
        order = self.add('CG-A', lines=41)
        pages = [self.read(page=page, pageSize=20) for page in (1, 2, 3)]
        ids = [row['id'] for page in pages for row in page['items']]
        self.assertEqual(len(set(ids)), 41)
        self.assertEqual(ids, [row['id'] for row in self.read(pageSize=100)['items']])
        PurchaseOrder.objects.filter(pk=order.pk).update(status='approved')
        result = self.read(page=3)
        self.assertEqual((result['page'], result['total'], result['items']), (1, 0, []))

    def test_ledger_and_effective_identity_preserve_existing_scope(self):
        self.add('A')
        self.add('B', ledger=self.other)
        self.assertEqual(self.read()['total'], 2)
        self.assertEqual(self.read(ledgerId=self.ledger.pk)['total'], 1)
        buyer = self.api('get', 'purchases/approvals', user='buyer', actor='manager')
        self.assertEqual(buyer['items'][0]['status'], '无审批权限')
        supervisor = self.api('get', 'purchases/approvals', user='supervisor', actor='buyer')
        self.assertEqual(supervisor['items'][0]['status'], '待审批')
        self.api('get', 'purchases/approvals', user='outsider', actor='manager', status=403)
        self.api('get', 'purchases/approvals', user='', status=401)
        self.assertEqual(self.api('get', 'purchases/approvals', user='outsider', system_admin=True)['total'], 2)

    def test_invalid_filters_ids_and_dates_are_rejected(self):
        for query in ['ledgerId=all', 'page=-1', 'filters=broken', 'filters=[]',
                      'filters=' + json.dumps({'unknown': 'x'}),
                      'filters=' + json.dumps({'time': {'from': 'invalid'}}),
                      'filters=' + json.dumps({'time': {'from': '2026-12-02', 'to': '2026-12-01'}})]:
            self.api('get', 'purchases/approvals?' + query, status=400)

    def test_time_range_and_blank_boundaries(self):
        from django.utils import timezone
        self.add('date')
        day = timezone.localdate().isoformat()
        self.assertEqual(self.read(filters=json.dumps({'time': {'from': day, 'to': day}}))['total'], 1)
        self.assertEqual(self.read(filters=json.dumps({'time': {'from': '', 'to': ''}}))['total'], 1)

    def test_bootstrap_advertises_paged_inbox(self):
        self.assertTrue(self.api('get', 'bootstrap')['access']['features']['purchaseApprovalInbox'])

    def test_real_contract_submission_appears_and_review_removes_it(self):
        order = self.generated()
        submitted = self.api('post', f"purchases/{order['id']}/submit", {
            'expectedVersion': order['version'], 'contractId': order['generatedContractId']}, user='buyer')['item']
        self.assertEqual(self.read()['items'][0]['orderId'], order['id'])
        self.api('post', f"purchases/{order['id']}/review", {'expectedVersion': submitted['version'],
            'contractId': submitted['generatedContractId'], 'decision': 'approve'}, user='manager')
        self.assertEqual(self.read()['total'], 0)
