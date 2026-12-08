from django.test import TransactionTestCase
from unittest.mock import patch
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures


class PartsReservationTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def test_replacing_own_confirmed_plan_reuses_its_hold_without_purchasing_twice(self):
        from decimal import Decimal
        from ..purchases.models import PurchaseOrderLine
        task = self.received_task()
        self.remote.set_stock(self.item, '8')
        run = self.preview(task)
        class Warehouse:
            version = 0
            current = None
            def command(self, action, payload, operator):
                owner = payload['owners'][0]
                if action == 'prepare':
                    self.version += 1
                self.current = {**owner, 'id':str(700+self.version), 'ledgerId':payload['ledgerId'],
                    'companyId':payload['companyId'], 'version':str(self.version), 'sourceSignature':owner['sourceSignature'],
                    'status':'prepared' if action=='prepare' else 'active', 'reservedQuantity':'8.000000',
                    'consumedQuantity':'0.000000', 'requestedQuantity':'8.000000', 'releasedQuantity':'0.000000',
                    'factRevision':str(self.version), 'allocations':[{'id':'1','balanceId':'1','materialId':'1',
                        'companyId':'17','warehouseId':'1','heldQuantity':'8.000000','consumedQuantity':'0.000000',
                        'kind':'outbound','quantity':'8.000000','releasedQuantity':'0.000000'}], 'documents':[]}
                return {'key':payload['key'], 'status':'prepared' if action=='prepare' else 'confirmed', 'owners':[self.current]}
            def facts(self, *args, **kwargs):
                return [self.current]
        client = Warehouse()
        with patch('procurement_management_api.warehouse_sync.reservations.coordinator.ReservationClient', return_value=client), \
                patch('procurement_management_api.warehouse_sync.reservations.client.ReservationClient.facts', side_effect=client.facts):
            self.save(task, run)
            flow = self.api('get', f"tasks/{task['id']}/execution-detail")['item']['taskFlow']
            self.assertEqual(flow['products'][0]['preparationPercent'], 80)
            self.assertEqual(flow['warehouseReservations'][0]['consumedQuantity'], '0.000000')
            self.remote.advance()
            self.remote.set_stock(self.item, '8', business_reserved='8')
            task = self.task(task['id'])
            run = self.preview(task)
            self.assertEqual(Decimal(run['inventory']['rows'][0]['freeQuantity']), Decimal(0))
            self.assertEqual(Decimal(run['inventory']['rows'][0]['ownPlannedQuantity']), Decimal(8))
            self.save(task, run)
        from ..purchases.prepurchase_models import PrePurchase
        self.assertEqual(PrePurchase.objects.get().task_quantity, Decimal(2))
        self.assertFalse(PurchaseOrderLine.objects.exists(), '库存计划重算只登记缺口，不直接重复创建采购单')

    def test_confirming_parts_protects_the_reviewed_stock_version_at_warehouse(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '8')
        run = self.preview(task)
        payloads = []
        class Warehouse:
            def command(self, action, payload, operator):
                payloads.append(payload)
                return {'key':payload['key'], 'status':'prepared' if action=='prepare' else 'confirmed', 'owners':[
                    {**owner, 'id':'701', 'ledgerId':payload['ledgerId'], 'version':'1',
                     'status':'prepared' if action=='prepare' else 'active', 'allocations':[], 'documents':[]}
                    for owner in payload['owners']]}
        with patch('procurement_management_api.warehouse_sync.reservations.coordinator.ReservationClient', return_value=Warehouse()):
            result = self.save(task, run)['item']
        self.assertEqual(result['reservationStatus'], 'confirmed')
        self.assertEqual(payloads[0]['owners'][0]['items'][0]['quantity'], '8.000000')
        self.assertIn('1', payloads[0]['owners'][0]['items'][0]['inventoryVersions'])
