from unittest.mock import patch
from django.test import TransactionTestCase
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..purchases.models import PurchaseOrder
from ..purchases.prepurchase_models import PrePurchase


class PreparationGroupTransactionTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def test_supplier_registration_survives_reservation_coordination_and_payload_replay(self):
        self.tree.append({**self.tree[0],'id':9002})
        task=self.received_task();self.remote.set_stock(self.item,'8')
        run=self.preview(task);data=self.payload(task,run);data['purchaseOrderMode']='by_supplier'
        class Warehouse:
            def command(self,action,payload,operator):
                return {'key':payload['key'],'status':'prepared' if action=='prepare' else 'confirmed','owners':[
                    {**owner,'id':str(701+i),'ledgerId':payload['ledgerId'],'version':'1',
                     'status':'prepared' if action=='prepare' else 'active','allocations':[],'documents':[]}
                    for i,owner in enumerate(payload['owners'])]}
        with patch('procurement_management_api.warehouse_sync.reservations.coordinator.ReservationClient',return_value=Warehouse()):
            first=self.save(task,run,data=data)['item']
            self.assertEqual(first['reservationStatus'],'confirmed')
            self.assertEqual(PurchaseOrder.objects.count(),0)
            self.assertEqual(PrePurchase.objects.count(),2)
            self.assertEqual(self.save(task,run,data=data)['item'],first)
            data['purchaseOrderMode']='separate'
            self.assertEqual(self.save(task,run,data=data,status=409)['code'],'IDEMPOTENCY_CONFLICT')
