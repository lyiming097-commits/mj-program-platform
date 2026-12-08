"""Opt-in bridge: only this process owns procurement's disposable database."""
import json
import os
import sys
from unittest import skipUnless
from django.test import TransactionTestCase
from django.db import transaction
from .base import ProcurementMixin
from .test_production_contract_coverage import CoverageFixtures
from . import test_workshop_bridge_driver as rpc
from ..bom.disposition_services import disposition_source
from ..warehouse_sync.models import WarehouseSyncBinding, WarehouseObjectBinding
from ..warehouse_sync.reservations.models import WarehouseReservationCommand
from ..warehouse_sync.reservations.state import remember_owners
from ..workshops.feeding_models import ProductionFeedingPublication
from ..workshops.feeding_feed import payload
from ..workshops.models import WorkshopTask
from ..workshops.contract_coverage import execution_state, budget
from ..workshops.material_readiness import readiness
from ..warehouse.publications import publish, source_payload


@skipUnless(os.environ.get('COVERAGE_CONTRACT_DRIVER') == '1', 'Run verify_production_contract_coverage.py')
class CoverageBridgeDriver(CoverageFixtures, ProcurementMixin, TransactionTestCase):
    internal = rpc.WorkshopBridgeDriver.internal

    def test_contract_session(self):
        self.setup_workshops()
        order, product, material, selection = self.sales_source()
        def reply(result):
            print('WORKSHOP_RPC '+json.dumps(result,ensure_ascii=False,default=str),flush=True)
        reply({'ledgerId':str(self.ledger.pk),'taskId':str(product.task_id),'productId':str(product.pk),
            'itemId':str(self.item.pk),'code':self.item.code,'name':self.item.name,'unit':self.item.unit,
            'ownerKey':'bom:'+disposition_source(material),'sourceSignature':material.run.source_signature})
        for raw in sys.stdin:
            command = json.loads(raw)
            action = command['action']
            if action == 'close':
                break
            if action == 'issue':
                WarehouseSyncBinding.objects.filter(ledger=self.ledger).update(company_id=command['companyId'],warehouse_ids=command['warehouseIds'])
                WarehouseObjectBinding.objects.filter(ledger=self.ledger,kind='material').update(company_id=command['companyId'],external_id=command['materialId'])
                purchase = self.ordered_via_api(material)
                with transaction.atomic():
                    publication = publish(purchase,list(purchase.lines.values_list('pk',flat=True)),self.ctx('buyer'))
                source = source_payload(publication)
                body = self.confirmed_body(order,selection)
                issued = self.issue_via_sheet(order.pk,body)['item']
                self.assertEqual(issued,self.issue_via_sheet(order.pk,body)['item'])
                task = WorkshopTask.objects.get(pk=issued['taskIds'][0])
                result = {'source':payload(ProductionFeedingPublication.objects.get(task=task)),'purchase':source}
            elif action == 'facts':
                with transaction.atomic():
                    reservation = WarehouseReservationCommand.objects.create(ledger=self.ledger,task=product.task,
                        status='confirmed',operation='bom-confirm',payload=command['payload'],signature='bridge',
                        operator={'userId':'manager','actorUserId':'manager'},created_by_user_id='manager')
                    remember_owners(reservation,command['facts'])
                result = {'source':payload(ProductionFeedingPublication.objects.get(task=task))}
            elif action == 'feedback':
                result = self.internal('post','feedback',command['message'])
            elif action == 'inventory':
                from types import SimpleNamespace
                from ..warehouse_sync.live_inventory import read_inventory, apply_inventory_read
                client = SimpleNamespace(page=lambda *args,**kwargs:command['snapshot'])
                read = read_inventory(self.ledger.pk,[self.item.pk],client=client)
                apply_inventory_read(read)
                result = {'ok':True}
            elif action == 'report':
                task.refresh_from_db()
                result = self.api('post',f'workshops/tasks/{task.pk}/reports',self.cmd(task,
                    operationIndex=0,quantity=command.get('quantity'),workerUserId='production'),status=command.get('status',200))
            elif action == 'state':
                task.refresh_from_db()
                feeding = task.feeding_lines.get()
                result = {**execution_state(task),'readiness':readiness(task),'completedQuantity':str(task.completed_quantity),
                    'coverageRevision':feeding.coverage_revision,'committed':str(budget(material)['committed']),
                    'physical':str(budget(material)['physical'])}
            else:
                self.fail('Unknown action: '+action)
            reply(result)
