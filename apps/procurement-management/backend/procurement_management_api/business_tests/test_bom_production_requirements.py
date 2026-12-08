from decimal import Decimal
from uuid import uuid4
from django.test import TransactionTestCase
from django.utils import timezone
from django.db import connection
from unittest.mock import patch

from .base import ProcurementMixin
from . import test_parts_planning as parts_fixtures
from . import test_workshops as workshop_fixtures
from . import test_assembly as assembly_fixtures
from . import test_production_feeding as feeding_fixtures
from ..bom.models import MaterialDisposition
from ..production.models import ProductionOrder
from ..purchases.models import PurchaseOrderLine
from ..inventory.models import InventoryReservation
from ..workshops.models import WorkshopTask
from ..warehouse_sync.reservations.models import WarehouseReservationOwner


class BomProductionRequirementsTests(parts_fixtures.PartsPlanningFixtures, workshop_fixtures.WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    issue_body = feeding_fixtures.ProductionFeedingTests.issue_body
    draft = assembly_fixtures.AssemblyTests.draft
    def tree_with_production_and_assembly_inputs(self):
        raw = {**self.tree[0], 'id': 9002, 'quantity': '2', 'extendedQuantity': '2'}
        self.tree = [{**self.tree[0], 'id': 9001, 'supplyType': '自制', 'children': [raw]},
            {**self.tree[0], 'id': 9003, 'quantity': '3', 'extendedQuantity': '3'}]

    def payload(self, task, run, **kwargs):
        data = super().payload(task, run, **kwargs)
        ids = {line['id'] for line in run['lines'] if line['purchaseMaterial']}
        demands = {row['lineId']: row['quantity'] for row in run['inventory']['rows']}
        data['items'] = [{**row, 'quantity': demands[row['runLineId']]} for row in data['items'] if row['runLineId'] in ids]
        return data

    def register_production(self, task, run, extra='0'):
        parent = next(line for line in run['lines'] if line['sourceType'] == 'make')
        return self.api('post', f"tasks/{task['id']}/flow/preparation", {
            **self.payload(task, run), 'action': 'production', 'items': [{
                'runLineId': parent['id'], 'action': 'production', 'quantity': parent['quantity'],
                'extraStockQuantity': extra}]})['item']

    def test_parts_include_manufacturing_raw_inputs_and_direct_assembly_materials(self):
        self.tree_with_production_and_assembly_inputs()
        task = self.received_task()
        run = self.preview(task)
        self.assertEqual([Decimal(row['quantity']) for row in run['inventory']['rows']], [Decimal(20), Decimal(30)])
        self.remote.set_stock(self.item, '15')
        run = self.preview(task)
        self.save(task, run)
        self.assertEqual(sum(PurchaseOrderLine.objects.values_list('quantity', flat=True)), Decimal(35))
        self.assertEqual(sum(InventoryReservation.objects.values_list('quantity', flat=True)), Decimal(15))
        task = self.api('get', f"tasks/{task['id']}")['item']
        result = self.register_production(task, self.preview(task))
        self.assertTrue(result['executionRefs'])
        self.assertEqual(ProductionOrder.objects.count(), 1)

    def test_extra_component_production_expands_raw_material_requirements_only(self):
        self.tree_with_production_and_assembly_inputs()
        task = self.received_task()
        self.register_production(task, self.preview(task), extra='5')
        task = self.api('get', f"tasks/{task['id']}")['item']
        run = self.preview(task)
        self.assertEqual([Decimal(row['quantity']) for row in run['inventory']['rows']], [Decimal(30), Decimal(30)])
        self.save(task, run)
        self.assertEqual(sum(PurchaseOrderLine.objects.values_list('quantity', flat=True)), Decimal(60))

    def test_arrival_reservation_keeps_ordered_purchase_unchanged(self):
        task = self.received_task()
        self.save(task, self.preview(task))
        purchase = PurchaseOrderLine.objects.get()
        order = purchase.order
        order.status, order.ordered_at = 'ordered', timezone.now()
        order.save()
        task = self.api('get', f"tasks/{task['id']}")['item']
        self.remote.set_stock(self.item, '10')
        run = self.preview(task)
        data = self.payload(task, run)
        data['items'] = [{**row, 'action': 'reserve'} for row in data['items']]
        first = self.save(task, run, data=data)
        order.refresh_from_db()
        purchase.refresh_from_db()
        self.assertEqual((order.status, purchase.quantity), ('ordered', Decimal(10)))
        self.assertEqual(PurchaseOrderLine.objects.count(), 1)
        self.assertEqual(InventoryReservation.objects.get(status='planned').quantity, Decimal(10))
        self.assertEqual(self.save(task, run, data=data), first)

    def test_arrival_reservation_rejects_stock_shortage_without_rewriting_contract(self):
        task = self.received_task()
        self.save(task, self.preview(task))
        task = self.api('get', f"tasks/{task['id']}")['item']
        self.remote.set_stock(self.item, '4')
        run = self.preview(task)
        data = self.payload(task, run)
        data['items'] = [{**row, 'action': 'reserve'} for row in data['items']]
        self.assertEqual(self.save(task, run, data=data, status=409)['code'], 'MATERIAL_NOT_READY')
        self.assertFalse(InventoryReservation.objects.filter(status='planned').exists())
        self.assertEqual(PurchaseOrderLine.objects.get().quantity, Decimal(10))

    def test_purchase_then_component_production_then_assembly_uses_each_input_once(self):
        self.setup_workshops()
        self.tree_with_production_and_assembly_inputs()
        task = self.received_task()
        self.register_production(task, self.preview(task))
        task = self.api('get', f"tasks/{task['id']}")['item']
        self.save(task, self.preview(task))
        order = ProductionOrder.objects.get()
        self.assertEqual(self.issue_via_sheet(order.pk,
            self.issue_body(order), status=409)['code'], 'PRODUCTION_MATERIALS_NOT_READY')
        # The isolated warehouse fixture now reports the real purchase receipts
        # as allocatable stock. An ordered contract alone never supplies inputs.
        PurchaseOrderLine.objects.update(unit_price='1')
        for purchase in PurchaseOrderLine.objects.all():
            purchase.order.status, purchase.order.ordered_at = 'ordered', timezone.now()
            purchase.order.save()
        self.remote.set_stock(self.item, '50')
        task = self.api('get', f"tasks/{task['id']}")['item']
        run = self.preview(task)
        data = self.payload(task, run)
        data['items'] = [{**row, 'action': 'reserve'} for row in data['items']]
        self.save(task, run, data=data)
        source = self.api('get', f'production-tasks/{order.pk}')['item']
        self.assertTrue(source['materialAvailability']['canIssue'])
        self.assertEqual(len(source['feedingCandidates']), 1)
        selection = source['feedingCandidates'][0]
        feeding = {key: selection[key] for key in ('ownerId', 'runLineId', 'sourceSignature', 'targetId')}
        issued = self.issue_via_sheet(order.pk, self.issue_body(order,
            feedingPlan=[{**feeding, 'workshopCode': 'sheet', 'totalQuantity': '20'}]))['item']
        production = WorkshopTask.objects.get(pk=issued['taskIds'][0])
        product = order.disposition.bom_run_line.run.task_product
        sheet = self.draft(product)
        self.assertFalse(sheet['materialAvailability']['canIssue'], '原料到齐不等于自制部件完工')
        self.api('post', f"assembly/sheets/{sheet['id']}/dispatch", {
            'operationId': str(uuid4()), 'expectedVersion': sheet['version'],
            'routeSignature': sheet['routeSignature']}, status=409)
        self.consume(production)
        self.task_command(production, 'reports', operationIndex=0, quantity='10', workerUserId='production')
        self.task_command(production, 'handoffs', decision='accept', recipientUserId='production')
        sheet = self.api('get', f"assembly/sheets/{sheet['id']}")['item']
        self.assertTrue(sheet['materialAvailability']['canIssue'])
        self.assertEqual(len(sheet['feedingCandidates']), 1, '装配不能重复领用部件已耗原料')
        assembly_material = sheet['feedingCandidates'][0]
        self.assertNotEqual(assembly_material['ownerId'], selection['ownerId'])
        self.api('post', f"assembly/sheets/{sheet['id']}/dispatch", {
            'operationId': str(uuid4()), 'expectedVersion': sheet['version'], 'routeSignature': sheet['routeSignature'],
            'feedingPlan': [{**{key: assembly_material[key] for key in ('ownerId','runLineId','sourceSignature','targetId')},
                'workshopCode': 'assembly', 'totalQuantity': '30'}]})
        assembly = WorkshopTask.objects.get(assembly_line__sheet_id=sheet['id'])
        self.assertEqual(assembly.feeding_lines.get().quantity, Decimal(30))
        self.consume(assembly)
        self.task_command(assembly, 'reports', operationIndex=0, quantity='10', workerUserId='production', wageMode='piece')
        self.assertEqual(assembly.completed_quantity, Decimal(10))

    def consume(self, task):
        feeding = task.feeding_lines.select_related('plan__owner').get()
        owner = feeding.plan.owner
        owner.facts['consumedQuantity'] = str(feeding.quantity)
        owner.facts['productionConsumptions'] = [{'taskId': str(task.pk), 'feedingLineId': str(feeding.pk),
            'consumedQuantity': str(feeding.quantity)}]
        for row in owner.facts['allocations']:
            row['heldQuantity'] = '0'
        owner.save()

    def ready_order(self):
        self.setup_workshops()
        self.tree_with_production_and_assembly_inputs()
        task = self.received_task()
        self.register_production(task, self.preview(task))
        self.remote.set_stock(self.item, '50')
        task = self.api('get', f"tasks/{task['id']}")['item']
        self.save(task, self.preview(task))
        order = ProductionOrder.objects.get()
        selection = self.api('get', f'production-tasks/{order.pk}')['item']['feedingCandidates'][0]
        feeding = {key: selection[key] for key in ('ownerId', 'runLineId', 'sourceSignature', 'targetId')}
        return order, self.issue_body(order, feedingPlan=[{**feeding,'workshopCode':'sheet','totalQuantity':'20'}])

    def test_issue_refreshes_warehouse_outside_transaction_and_rejects_released_holds(self):
        order, data = self.ready_order()
        owner = WarehouseReservationOwner.objects.get(pk=data['feedingPlan'][0]['ownerId'])
        fact = self.reservation_warehouse.owners[owner.owner_key]
        fact['status'] = 'cancelled'
        fact['factRevision'] = str(int(fact['factRevision']) + 1)
        def read(*args, **kwargs):
            self.assertFalse(connection.in_atomic_block, '不能持有写事务等待仓储网络')
            return self.reservation_warehouse.facts(*args, **kwargs)
        with patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.facts', side_effect=read) as remote:
            response = self.issue_via_sheet(order.pk, data, status=409)
            self.assertEqual(remote.call_count, 1)
        self.assertEqual(response['code'], 'PRODUCTION_MATERIALS_NOT_READY')
        self.assertFalse(WorkshopTask.objects.exists())

    def test_successful_issue_replay_does_not_require_warehouse_online(self):
        order, data = self.ready_order()
        result = self.issue_via_sheet(order.pk, data)
        with patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.facts', side_effect=AssertionError('幂等重试不能依赖网络')):
            self.assertEqual(self.issue_via_sheet(order.pk, data), result)

    def test_assembly_refresh_blocks_short_direct_materials_even_after_component_completion(self):
        order, _ = self.ready_order()
        # This source represents completed upstream production; the direct
        # assembly material must independently retain enough warehouse stock.
        order.lines.update(completed_quantity=10)
        product = order.disposition.bom_run_line.run.task_product
        sheet = self.draft(product)
        self.assertTrue(sheet['materialAvailability']['canIssue'])
        material = sheet['feedingCandidates'][0]
        owner = WarehouseReservationOwner.objects.get(pk=material['ownerId'])
        fact = self.reservation_warehouse.owners[owner.owner_key]
        fact['reservedQuantity'] = '12'
        for allocation in fact['allocations']:
            allocation['heldQuantity'] = '12'
        fact['factRevision'] = str(int(fact['factRevision']) + 1)
        response = self.api('post', f"assembly/sheets/{sheet['id']}/dispatch", {
            'operationId': str(uuid4()), 'expectedVersion': sheet['version'],
            'routeSignature': sheet['routeSignature']}, status=409)
        self.assertEqual(response['code'], 'ASSEMBLY_MATERIALS_NOT_READY')
        self.assertFalse(WorkshopTask.objects.filter(assembly_line__sheet_id=sheet['id']).exists())
        self.assertEqual(self.api('get', f"assembly/sheets/{sheet['id']}")['item']['status'], 'draft')

    def test_assembly_ready_stock_still_requires_complete_direct_feeding_assignment(self):
        order, _ = self.ready_order()
        order.lines.update(completed_quantity=10)
        sheet = self.draft(order.disposition.bom_run_line.run.task_product)
        self.assertTrue(sheet['materialAvailability']['canIssue'])
        response = self.api('post', f"assembly/sheets/{sheet['id']}/dispatch", {
            'operationId': str(uuid4()), 'expectedVersion': sheet['version'],
            'routeSignature': sheet['routeSignature']}, status=409)
        self.assertEqual(response['code'], 'ASSEMBLY_FEEDING_INCOMPLETE')
        self.assertFalse(WorkshopTask.objects.filter(assembly_line__sheet_id=sheet['id']).exists())
