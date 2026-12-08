"""Opt-in JSON contract driver. Runs exclusively inside Django's disposable test DB."""
import json
import os
import sys
from unittest import skipUnless
from unittest.mock import patch
from django.test import TransactionTestCase
from django.urls import resolve
from rest_framework.test import APIRequestFactory
from .base import ProcurementMixin, wire
from .test_workshops import WorkshopFixtures


@skipUnless(os.environ.get('WORKSHOP_CONTRACT_DRIVER') == '1', 'Run scripts/verify_workshop_bridge.py')
class WorkshopBridgeDriver(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    def internal(self, method, path, data=None):
        factory = APIRequestFactory()
        request = getattr(factory, method)('/api/internal/warehouse-collaboration/'+path, data=wire(data or {}), format='json')
        match = resolve(request.path)
        # The only remote dependency replaced is Auth service introspection.
        with patch('procurement_management_api.warehouse.collaboration_views.authorize', return_value='warehouse-management-backend'):
            response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200, getattr(response, 'data', response))
        return response.data

    def test_contract_session(self):
        self.setup_workshops()
        task, _ = self.issue(['wood'])
        def reply(value):
            print('WORKSHOP_RPC '+json.dumps(value, ensure_ascii=False, default=str), flush=True)
        reply({'ledgerId':str(self.ledger.pk), 'taskId':str(task.pk), 'itemId':str(self.item.pk), 'code':self.item.code, 'name':self.item.name, 'unit':self.item.unit})
        for line in sys.stdin:
            command = json.loads(line)
            action = command['action']
            if action == 'close':
                break
            if action == 'publish':
                with patch('procurement_management_api.workshops.warehouse.prepare_publication', return_value={'ledgerId':str(self.ledger.pk), 'companyId':command['companyId']}):
                    first = self.task_command(task, 'warehouse-requests')
                    again = self.task_command(task, 'warehouse-requests')
                self.assertEqual(first['id'], again['id'])
                result = self.internal('get', 'production-sources', {'ledgerId':str(self.ledger.pk)})
            elif action == 'finish':
                self.plan(task)
                self.finish(task)
                self.task_command(task, 'handoffs', decision='accept', recipientUserId='production')
                result = self.internal('get', 'production-sources/'+str(task.pk))
            elif action == 'feedback':
                result = self.internal('post', 'feedback', command['message'])
            elif action == 'state':
                task.refresh_from_db()
                task.production_line.refresh_from_db()
                request = task.warehouse_requests.get()
                result = {'qualified':str(task.production_line.qualified_quantity), 'requests':task.warehouse_requests.count(), 'status':request.status}
            else:
                self.fail('Unknown contract action: '+action)
            reply(result)
