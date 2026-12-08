"""Contract remarks are versioned contract content, never purchasing facts."""
from copy import deepcopy
from uuid import uuid4
from unittest.mock import patch
from django.test import TransactionTestCase
from .base import ProcurementMixin
from . import test_purchase_documents as purchases
from . import test_outsource_documents as outsourcing
from .test_parts_planning import PartsPlanningFixtures
from .test_outsourcing_supply import OutsourcingFixtures
from ..purchases.document_services import save_contract_draft


class ContractLineNoteChecks:
    def note_input(self, order, note='合同专用要求'):
        return {'expectedVersion': order.row_version, 'approverUserId': 'manager', 'header': {},
                'lineNotes': [{'id': str(order.lines.get().pk), 'note': note}]}

    def save_notes(self, order, data=None, **kwargs):
        return self.api('put', f'purchases/{order.pk}/contract-draft',
                        data or self.note_input(order), user='buyer', **kwargs)

    def test_notes_independent_clearable_versioned_and_preserved_by_document_edit(self):
        order = self.made()
        order.lines.update(note='原单据物料备注')
        old = self.generated({'id': str(order.pk), 'version': str(order.row_version)})
        order.refresh_from_db()
        old_contract = deepcopy(order.generated_contract.lines_snapshot)
        lines = list(order.lines.values())
        self.save_notes(order)
        order.refresh_from_db()
        self.assertEqual(list(order.lines.values()), lines)
        self.assertIsNone(order.generated_contract_id)
        self.assertEqual(order.contract_versions.get(pk=old['generatedContractId']).lines_snapshot, old_contract)
        self.generated({'id': str(order.pk), 'version': str(order.row_version)})
        order.refresh_from_db()
        self.assertEqual(order.generated_contract.lines_snapshot[0]['note'], '合同专用要求')
        self.assertEqual(order.contract_versions.count(), 2)
        self.save_notes(order, self.note_input(order, ''))
        order.refresh_from_db()
        self.save_notes(order, {'expectedVersion': order.row_version, 'approverUserId': 'manager', 'header': {}})
        order.refresh_from_db()
        self.assertEqual(order.header['contractLineNotes'][str(order.lines.get().pk)], '')
        data = purchases.PurchaseDocumentTests.order_input(self, order)
        data['lines'][0]['note'] = '只修改单据备注'
        self.api('put', f'purchases/{order.pk}/document', data, user='buyer')
        order.refresh_from_db()
        self.assertEqual(order.lines.get().note, '只修改单据备注')
        self.assertEqual(order.header['contractLineNotes'][str(order.lines.get().pk)], '')
        self.generated({'id': str(order.pk), 'version': str(order.row_version)})
        order.refresh_from_db()
        self.assertEqual(order.generated_contract.lines_snapshot[0]['note'], '')

    def test_foreign_duplicate_and_invalid_notes_are_atomic(self):
        order = self.made()
        before = (order.row_version, deepcopy(order.header), list(order.lines.values()))
        cases = [([{'id': str(uuid4()), 'note': '其他单据'}], 409),
                 (self.note_input(order)['lineNotes'] * 2, 409),
                 ([{'id': str(order.lines.get().pk), 'note': '长' * 2001}], 400),
                 ([{'id': str(order.lines.get().pk), 'note': '要求', 'quantity': '100'}], 400)]
        for rows, status in cases:
            self.save_notes(order, {**self.note_input(order), 'lineNotes': rows}, status=status)
            order.refresh_from_db()
            self.assertEqual((order.row_version, order.header, list(order.lines.values())), before)

    def test_permissions_frozen_status_proxy_and_stale_version(self):
        order = self.made()
        data = self.note_input(order)
        self.api('put', f'purchases/{order.pk}/contract-draft', data, user='outsider', status=403)
        order.status = 'pending'; order.save(update_fields=['status'])
        self.save_notes(order, data, status=400)
        order.status = 'draft'; order.save(update_fields=['status'])
        self.save_notes(order, data, actor='manager')
        order.refresh_from_db()
        saved = deepcopy(order.header)
        self.save_notes(order, {**data, 'lineNotes': []}, status=409)
        order.refresh_from_db()
        self.assertEqual(order.header, saved)

    def test_failure_rolls_back_note_and_contract_invalidation(self):
        order = self.made()
        self.generated({'id': str(order.pk), 'version': str(order.row_version)})
        order.refresh_from_db()
        before = (order.row_version, deepcopy(order.header), order.generated_contract_id)
        with patch('procurement_management_api.purchases.document_services.touch', side_effect=RuntimeError('stop')):
            with self.assertRaises(RuntimeError):
                save_contract_draft(self.ctx('buyer'), order.pk, self.note_input(order))
        order.refresh_from_db()
        self.assertEqual((order.row_version, order.header, order.generated_contract_id), before)


class PurchaseContractLineNoteTests(ContractLineNoteChecks, PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    register = purchases.PurchaseDocumentTests.register
    making = purchases.PurchaseDocumentTests.making
    confirm = purchases.PurchaseDocumentTests.confirm
    made = purchases.PurchaseDocumentTests.made


class OutsourceContractLineNoteTests(ContractLineNoteChecks, OutsourcingFixtures, ProcurementMixin, TransactionTestCase):
    register = outsourcing.OutsourceDocumentTests.register
    relation = outsourcing.OutsourceDocumentTests.relation
    making = outsourcing.OutsourceDocumentTests.making
    confirm = outsourcing.OutsourceDocumentTests.confirm
    made = outsourcing.OutsourceDocumentTests.made
