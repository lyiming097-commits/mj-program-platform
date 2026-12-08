"""Reserve reads enforce the effective role/owner, independently of URL filters."""
import csv
import io
import json
from uuid import uuid4
from django.test import TransactionTestCase
from django.urls import resolve
from .base import ProcurementMixin, PREFIX
from .test_parts_planning import PartsPlanningFixtures
from . import test_material_purchasers as material_tests
from ..access.models import BusinessRoleRule
from ..tasks.models import TaskAssignment, TaskProduct
from ..purchases.prepurchase_models import PrePurchase


class ReserveVisibilityTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    settings = material_tests.MaterialPurchaserTests.settings
    rule = material_tests.MaterialPurchaserTests.rule
    register = material_tests.MaterialPurchaserTests.register
    making = material_tests.MaterialPurchaserTests.making
    make = material_tests.MaterialPurchaserTests.make

    def pair(self):
        self.rule(['buyer', 'buyer2'])
        own, _ = self.register('buyer')
        other, _ = self.register('buyer2')
        return own, other

    def export(self, path, user='buyer', actor=None):
        request = self.factory.get(PREFIX + path)
        request.auth_user_id = user
        request.auth_actor_user_id = actor or user
        request.auth_is_proxy = bool(actor and actor != user)
        response = resolve(request.path).func(request)
        self.assertEqual(response.status_code, 200)
        chunks = response.streaming_content if response.streaming else [response.content]
        content = ''.join(part.decode() if isinstance(part, bytes) else part for part in chunks)
        response.close()
        return list(csv.reader(io.StringIO(content.lstrip('\ufeff'))))

    def test_pending_scope_ignores_attempts_to_select_other_owner(self):
        own, other = self.pair()
        for suffix in ['', '?purchaserUserId=all', '?purchaserUserId=buyer2',
                       '?handlerUserId=buyer', '?filters=' + json.dumps({'purchaserUserId': 'buyer2'})]:
            with self.subTest(suffix=suffix):
                result = self.api('get', 'purchases/pre-purchases' + suffix, user='buyer')
                expected = 0 if 'buyer2' in suffix or 'purchaserUserId=all' in suffix else 1
                self.assertEqual(result['total'], expected)
                self.assertTrue(all(row['id'] == str(own.pk) for row in result['items']))
        self.api('get', f'purchases/pre-purchases/{other.pk}', user='buyer', status=404)
        self.assertEqual(self.api('get', f'purchases/pre-purchases/{own.pk}', user='buyer')['item']['id'], str(own.pk))

    def test_supervisor_admin_and_overlapping_roles_read_all(self):
        self.pair()
        BusinessRoleRule.objects.create(role='purchaser', scope_type='employee', target_id='supervisor', created_by_user_id='manager')
        for user in ['supervisor', 'manager']:
            self.assertEqual(self.api('get', 'purchases/pre-purchases', user=user)['total'], 2)
            access = self.api('get', 'access/me', user=user)
            self.assertTrue(access['capabilities']['canViewAllReserves'])
            self.assertTrue(access['features']['reserveReadScope'])
        self.assertFalse(self.api('get', 'access/me', user='buyer')['capabilities']['canViewAllReserves'])
        self.assertEqual(self.api('get', 'purchases/pre-purchases', user='outsider', status=403)['code'], 'ROLE_REQUIRED')

    def test_proxy_and_role_revocation_are_live(self):
        self.pair()
        self.assertEqual(self.api('get', 'purchases/pre-purchases', user='buyer', actor='manager')['total'], 1)
        self.assertEqual(self.api('get', 'purchases/pre-purchases', user='supervisor', actor='buyer')['total'], 2)
        BusinessRoleRule.objects.filter(role='supervisor', target_id='supervisor').delete()
        BusinessRoleRule.objects.create(role='purchaser', scope_type='employee', target_id='supervisor', created_by_user_id='manager')
        self.assertEqual(self.api('get', 'purchases/pre-purchases', user='supervisor', actor='manager')['total'], 0)
        self.assertEqual(self.api('get', 'purchases/pre-purchases', user='admin', actor='buyer', system_admin=True)['total'], 2)

    def test_export_and_candidate_counts_use_owner_scope(self):
        own, other = self.pair()
        other.item_snapshot = {**other.item_snapshot, 'unit': '隐藏单位'}
        other.save(update_fields=['item_snapshot'])
        rows = self.export('purchases/pre-purchases/export')
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], self.ledger.name)
        options = self.api('get', 'purchases/pre-purchases/filter-options?field=unitExact', user='buyer')
        self.assertNotIn('隐藏单位', str(options))
        self.assertEqual(len(self.export('purchases/pre-purchases/export', 'supervisor')), 3)

    def test_transfer_moves_read_access_without_changing_actor(self):
        own, _ = self.pair()
        self.api('post', f'purchases/pre-purchases/{own.pk}/transfer', {
            'operationId': str(uuid4()), 'expectedVersion': own.row_version,
            'purchaserUserId': 'buyer2', 'reason': '隔离权限移交'}, user='manager')
        self.api('get', f'purchases/pre-purchases/{own.pk}', user='buyer', status=404)
        self.api('get', f'purchases/pre-purchases/{own.pk}', user='buyer2')

    def test_made_scope_and_direct_purchase_detail(self):
        own, other = self.pair()
        first, _ = self.make(own, user='buyer')
        second, _ = self.make(other, user='buyer2')
        self.assertEqual(self.api('get', 'purchases/made', user='buyer')['total'], 1)
        self.assertEqual(self.api('get', 'purchases/made', user='supervisor')['total'], 2)
        self.api('get', f'purchases/{second.pk}', user='buyer', status=404)
        self.api('get', f'purchases/{first.pk}', user='buyer')
        self.assertEqual(len(self.export('purchases/made/export')), 2)

    def stock_task(self):
        self.own.name = '本人备库产品'
        self.own.save(update_fields=['name'])
        self.item.name = '他人备库产品'
        self.item.save(update_fields=['name'])
        doc = self.demand(kind='stock', requesterUserId='buyer', note='隔离备库权限验证', lines=[
            {'itemId': str(self.own.pk), 'itemName': '本人备库产品', 'unit': '件', 'quantity': '3'},
            {'itemId': str(self.item.pk), 'itemName': '他人备库产品', 'unit': '件', 'quantity': '4'},
        ])
        task = self.task(doc['taskIds'][0])
        for product, user in zip(TaskProduct.objects.filter(task_id=task['id']).order_by('line_no'), ['buyer', 'buyer2']):
            TaskAssignment.objects.update_or_create(task=product.task, task_product=product,
                defaults={'ledger': product.ledger, 'purchaser_user_id': user, 'purchaser_name': user, 'created_by_user_id': 'manager'})
        return doc, task

    def test_stock_tasks_and_demands_return_only_assigned_product(self):
        doc, task = self.stock_task()
        mine = self.api('get', f"tasks/{task['id']}", user='buyer')['item']
        self.assertEqual([row['itemName'] for row in mine['products']], ['本人备库产品'])
        self.assertEqual(mine['sourceSignature'], self.task(task['id'])['sourceSignature'])
        source = self.api('get', f"demands/{doc['id']}", user='buyer')['item']
        self.assertEqual([row['itemName'] for row in source['lines']], ['本人备库产品'])
        self.assertNotIn('他人备库产品', json.dumps(mine, ensure_ascii=False))
        self.assertEqual(len(self.api('get', f"tasks/{task['id']}", user='supervisor')['item']['products']), 2)
        TaskAssignment.objects.filter(task_id=task['id'], purchaser_user_id='buyer').update(purchaser_user_id='buyer2')
        self.api('get', f"tasks/{task['id']}", user='buyer', status=404)
        self.api('get', f"demands/{doc['id']}", user='buyer', status=404)

    def test_stock_progress_export_and_execution_do_not_expose_sibling_product(self):
        doc, task = self.stock_task()
        progress = self.api('get', 'workbench/progress', user='buyer')
        self.assertEqual(progress['total'], 1)
        self.assertNotIn('他人备库产品', json.dumps(progress, ensure_ascii=False))
        exported = self.export('workbench/export')
        self.assertNotIn('他人备库产品', str(exported))
        detail = self.api('get', f"tasks/{task['id']}/execution-detail", user='buyer')['item']
        self.assertEqual([row['name'] for row in detail['taskFlow']['products']], ['本人备库产品'])
        self.assertNotIn('他人备库产品', json.dumps(detail, ensure_ascii=False))

    def test_non_stock_tasks_keep_original_shared_visibility(self):
        self.received_task()
        self.assertEqual(self.api('get', 'tasks', user='buyer2')['total'], 1)

    def test_stock_applicant_can_read_before_assignment_then_scope_follows_assignment(self):
        doc, task = self.stock_task()
        TaskAssignment.objects.filter(task_id=task['id']).delete()
        self.assertEqual(len(self.api('get', f"tasks/{task['id']}", user='buyer')['item']['products']), 2)
        self.api('get', f"tasks/{task['id']}", user='buyer2', status=404)
        product = TaskProduct.objects.filter(task_id=task['id']).order_by('line_no').first()
        TaskAssignment.objects.create(task=product.task, task_product=product, ledger=product.ledger,
            purchaser_user_id='buyer2', created_by_user_id='manager')
        mine = self.api('get', f"tasks/{task['id']}", user='buyer')['item']
        self.assertEqual(len(mine['products']), 1)
        self.assertNotEqual(mine['products'][0]['id'], str(product.pk))

    def test_stock_bom_and_whole_document_attachments_cannot_expose_sibling(self):
        from ..bom.models import BomRun
        doc, task = self.stock_task()
        runs = []
        for product in TaskProduct.objects.filter(task_id=task['id']).order_by('line_no'):
            runs.append(BomRun.objects.create(ledger=product.ledger, task_product=product,
                run_no=1, source_signature=task['sourceSignature'], product_quantity=product.quantity,
                bom_source_snapshot={'name': product.item_name}, created_by_user_id='buyer'))
        result = self.api('get', 'bom-runs', user='buyer')
        self.assertEqual(result['total'], 1)
        self.assertNotIn('他人备库产品', json.dumps(result, ensure_ascii=False))
        self.api('get', f'bom-runs/{runs[1].pk}', user='buyer', status=404)
        for kind, pk in [('task', task['id']), ('demand', doc['id'])]:
            self.api('get', f'attachments?objectType={kind}&objectId={pk}', user='buyer', status=404)
            self.api('get', f'attachments?objectType={kind}&objectId={pk}', user='supervisor')

    def test_department_supervisor_exclusion_restores_personal_scope(self):
        self.pair()
        BusinessRoleRule.objects.create(role='supervisor', scope_type='departmentSub',
            target_id='1', created_by_user_id='manager')
        self.assertEqual(self.api('get', 'purchases/pre-purchases', user='buyer')['total'], 2)
        BusinessRoleRule.objects.create(role='supervisor', scope_type='excludedEmployee',
            target_id='buyer', created_by_user_id='manager')
        self.assertEqual(self.api('get', 'purchases/pre-purchases', user='buyer')['total'], 1)

    def test_shared_stock_sheets_and_handoff_state_require_whole_document_scope(self):
        from ..assembly.models import AssemblySheet, AssemblySheetLine, AssemblyTarget
        doc, task = self.stock_task()
        product_rows = list(TaskProduct.objects.filter(task_id=task['id']).order_by('line_no'))
        sheet = AssemblySheet.objects.create(ledger_id=task['ledgerId'], task_id=task['id'],
            number=str(uuid4()), document_date=self.due, task_type='assembly',
            contract_name='隔离备库装配', order_number=task['number'],
            leader_user_id='buyer', compiler_user_id='buyer', created_by_user_id='manager')
        lines = []
        for product in product_rows:
            target = AssemblyTarget.objects.create(ledger=product.ledger, task_product=product,
                name=product.item_name, item_code=product.item_code, unit=product.unit,
                required_quantity=product.quantity, created_by_user_id='manager')
            lines.append(AssemblySheetLine.objects.create(ledger=product.ledger, sheet=sheet, target=target,
                quantity=product.quantity, due_date=self.due, created_by_user_id='manager'))
        for path in [f'assembly/sheets/{sheet.pk}', f'production-task-sheets/assembly/{sheet.pk}/dispatches']:
            self.api('get', path, user='buyer', status=404)
            self.api('get', path, user='supervisor')
        lines[1].delete()
        self.api('get', f'assembly/sheets/{sheet.pk}', user='buyer')
        self.api('get', f'production-task-sheets/assembly/{sheet.pk}/dispatches', user='buyer')
