"""Opt-in JSON exchange; each process only accesses its own disposable database."""
import json
import os
import sys
from unittest import skipUnless
from django.test import TransactionTestCase
from .base import ProcurementMixin
from .test_workshops import WorkshopFixtures
from . import test_production_feeding as feeding_fixtures
from . import test_workshop_bridge_driver as bridge_fixtures
from ..warehouse_sync.reservations.models import WarehouseReservationOwner, WarehouseReservationCommand
from ..warehouse_sync.reservations.state import remember_owners
from ..warehouse_sync.reservations.projection import task_facts
from ..workshops.models import WorkshopTask
from ..workshops.material_readiness import readiness


@skipUnless(os.environ.get('WORKSHOP_CONTRACT_DRIVER') == '1', 'Run scripts/verify_feeding_bridge.py')
class FeedingBridgeDriver(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    material = feeding_fixtures.ProductionFeedingTests.material
    issue_body = feeding_fixtures.ProductionFeedingTests.issue_body
    internal = bridge_fixtures.WorkshopBridgeDriver.internal

    def test_contract_session(self):
        self.setup_workshops()
        order, product = self.source()
        selection = self.material(order, product)
        owner = WarehouseReservationOwner.objects.get(pk=selection['ownerId'])
        reservation_command = None
        def reply(value):
            print('WORKSHOP_RPC '+json.dumps(value, ensure_ascii=False, default=str), flush=True)
        reply({'ledgerId':str(self.ledger.pk), 'itemId':str(self.item.pk), 'code':self.item.code,
            'name':self.item.name, 'unit':self.item.unit, 'taskId':str(product.task_id), 'productId':str(product.pk),
            'ownerKey':owner.owner_key, 'sourceSignature':owner.source_signature})
        for raw in sys.stdin:
            command = json.loads(raw)
            action = command['action']
            if action == 'close':
                break
            if action == 'facts':
                if reservation_command is None:
                    reservation_command = WarehouseReservationCommand.objects.create(ledger=self.ledger,
                        task=product.task, status='confirmed', operation='bom-confirm', signature='bridge', payload=command['payload'],
                        operator={}, created_by_user_id='manager')
                remember_owners(reservation_command, command['facts'])
                result = task_facts(product.task)
            elif action == 'issue':
                body = self.issue_body(order, ('sheet_cut', 'wood'), feedingPlan=[selection])
                result = self.issue_via_sheet(order.pk, body)['item']
                task_id = result['taskIds'][0]
                source = self.internal('get', 'production-sources/'+task_id, {'purpose':'feeding'})['item']
                result = {'source':source, 'taskIds':result['taskIds']}
            elif action == 'feedback':
                result = self.internal('post', 'feedback', command['message'])
            elif action == 'report':
                task = WorkshopTask.objects.get(pk=task_id)
                result = self.api('post', f'workshops/tasks/{task.pk}/reports', self.cmd(task,
                    operationIndex=0, quantity=command.get('quantity'), workerUserId='production'),
                    status=command.get('status', 200))
            elif action == 'state':
                from ..workshops.feeding_models import ProductionFeedingPublication
                task = WorkshopTask.objects.get(pk=task_id)
                result = {'syncStatus':ProductionFeedingPublication.objects.get().status,
                    'materialReadiness': readiness(task), 'completedQuantity': str(task.completed_quantity),
                    **task_facts(product.task)}
            else:
                self.fail('Unknown action: '+action)
            reply(result)
