import copy
import datetime
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook
from build_signed_order_plan import build


class ReconciliationPlannerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'orders.xlsx'
        self.crm = {'customers': [], 'employees': [], 'opportunities': [{
            'opportunity_id': 'opp', 'name': '项目', 'contract_no': 'DOC-1',
            'deleted_at': None, 'stage': '已签合同', 'updated_at': '2026-01-01T00:00:00Z',
            'our_amount': '100.00', 'total_amount': '100.00', 'amount': '100.00', 'source': '新导入.xlsx',
        }]}
        raw = dict(A='账套', F='DOC-1', G='项目', I='CODE', J='产品', K='', L='个', M=1, O=100, P=100, AB=60, AA=50, Z=40, _row=2)
        self.mall = {
            'opportunities': [{'id': 1, 'is_deleted': False, 'linked_crm_opportunity_id': '', 'source_opportunity_id': 'opp'}],
            'solutions': [{'id': 1, 'opportunity_id': 1, 'is_current': True, 'is_deleted': False, 'review_status': 'approved'}],
            'solution_states': [{'solution_id': 1, 'content_revision': 'a' * 64}],
            'products': [],
            'items': [{'id': 1, 'solution_id': 1, 'quantity': '1', 'actual_factory_unit_price': '100',
                       'a1_unit_price': '60.00', 'a0_unit_price': None, 'bom_unit_price': None,
                       'snapshot_json': {'operation_statistics_import': {'source_file': '新导入.xlsx', 'raw_cells': raw}}}],
        }

    def row(self, document='DOC-1', name='项目'):
        row = dict(A='账套', B=datetime.date(2026, 1, 1), C='产品销售', E='业务员', F=document, G=name,
                   H='客户', J='CODE', K='产品', L='', M='个', N=1, S=100, T=100, U=40, V=50, W=60)
        return [row.get(c) for c in 'ABCDEFGHIJKLMNOPQRSTUVW']

    def plan(self, *rows):
        book = Workbook()
        book.active.title = 'Sheet1'
        book.active.append(['', '', '', '', '', '订单编号', '商机名称'])
        for row in rows: book.active.append(row)
        book.save(self.path)
        return build(self.path, self.crm, self.mall)

    def test_missing_admin_costs_are_filled_even_if_source_costs_unchanged(self):
        crm, mall, _, _ = self.plan(self.row())
        patch = mall['operations'][0]['item_patches']['1']
        self.assertEqual(patch['a0_unit_price'], '50.00')
        self.assertEqual(patch['bom_unit_price'], '40.00')
        self.assertNotIn('a1_unit_price', patch)
        self.assertEqual(crm['operations'][0]['reconciliation']['state'], 'synchronized')
        self.mall['items'][0].update(patch)
        crm, mall, _, _ = self.plan(self.row())
        self.assertFalse(mall['operations'])
        self.assertEqual(crm['operations'][0]['reconciliation']['state'], 'checked')

    def test_conflicting_order_does_not_partially_overwrite_opportunity_total(self):
        other = copy.deepcopy(self.crm['opportunities'][0])
        other.update(opportunity_id='other', name='另一个项目', contract_no='DOC-2')
        self.crm['opportunities'].append(other)
        crm, mall, _, issues = self.plan(self.row(), self.row('DOC-2'))
        self.assertEqual(len(issues), 1)
        self.assertFalse(mall['operations'])
        self.assertTrue(all(not o['patch'] and o['reconciliation']['state']=='pending' for o in crm['operations']))

    def test_date_in_document_column_is_quarantined_without_partial_update(self):
        crm, mall, _, issues = self.plan(self.row(), self.row(datetime.date(2026, 9, 28)))
        self.assertEqual(issues[0]['reason'], '串列，须核对原单')
        self.assertFalse(mall['operations'])
        self.assertEqual(crm['operations'][0]['reconciliation']['state'], 'pending')

    def test_manual_quote_is_never_declared_checked(self):
        self.mall['items'][0]['actual_factory_unit_price'] = '120'
        crm, mall, _, _ = self.plan(self.row())
        self.assertFalse(mall['operations'])
        self.assertEqual(crm['operations'][0]['reconciliation']['state'], 'pending')


if __name__ == '__main__':
    unittest.main()
