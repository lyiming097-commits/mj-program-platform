"""Opt-in direct assembly contract driver; exchanges only public API JSON."""
import json
import os
import sys
from unittest import skipUnless

from django.test import TransactionTestCase

from .base import ProcurementMixin
from .test_workshops import WorkshopFixtures
from . import test_assembly_warehouse as assembly_cases
from . import test_workshop_bridge_driver as workshop_cases
from ..workshops.models import WorkshopTask
from ..workshops.progress import product_progress


@skipUnless(os.environ.get('WORKSHOP_CONTRACT_DRIVER') == '1', 'Run scripts/verify_workshop_bridge.py --assembly')
class AssemblyBridgeDriver(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    draft = assembly_cases.AssemblyWarehouseTests.draft
    dispatch_sheet = assembly_cases.AssemblyWarehouseTests.dispatch_sheet
    issued = assembly_cases.AssemblyWarehouseTests.issued
    publish = assembly_cases.AssemblyWarehouseTests.publish
    internal = workshop_cases.WorkshopBridgeDriver.internal

    def setUp(self):
        super().setUp()
        self.setup_workshops()
        part, self.product = self.issue(['wood'])
        self.finish(part)
        self.task_command(part, 'handoffs', decision='accept', recipientUserId='production')
        self.binding = {'ledgerId':str(self.ledger.pk), 'companyId':'17',
            'materials':{str(self.item.pk):{'unit':self.item.unit, 'materialId':'1'}}}

    def test_contract_session(self):
        sheet = self.issued()
        task = WorkshopTask.objects.get(assembly_line__sheet_id=sheet['id'])
        def reply(value):
            print('WORKSHOP_RPC '+json.dumps(value, ensure_ascii=False, default=str), flush=True)
        reply({'ledgerId':str(self.ledger.pk), 'taskId':str(task.pk), 'itemId':str(self.item.pk),
            'code':self.item.code, 'name':self.item.name, 'unit':self.item.unit})
        for line in sys.stdin:
            command = json.loads(line)
            action = command['action']
            if action == 'close':
                break
            if action == 'publish':
                self.binding['companyId'] = command['companyId']
                self.publish(sheet)
                result = self.internal('get', 'production-sources', {'ledgerId':str(self.ledger.pk)})
            elif action == 'feedback':
                result = self.internal('post', 'feedback', command['message'])
            elif action == 'state':
                task.refresh_from_db()
                request = task.warehouse_requests.get()
                facts = product_progress(self.product)
                from ..warehouse.models import WarehouseFeedback
                feedback = WarehouseFeedback.objects.filter(task_product=self.product, is_current=True).first()
                result = {'assembled':facts['assemblyQuantity'], 'assemblyRatio':facts['ratios']['assembly'],
                    'posted':str(feedback.qualified_quantity) if feedback else '0',
                    'requests':task.warehouse_requests.count(), 'status':request.status,
                    'reports':task.reports.count(), 'handoffs':task.handoffs.count(),
                    'rawCompleted':str(task.completed_quantity), 'rawHanded':str(task.handed_quantity)}
            else:
                self.fail('Unknown contract action: '+action)
            reply(result)
