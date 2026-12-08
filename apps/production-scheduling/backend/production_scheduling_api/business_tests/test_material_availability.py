"""Real received sheet/task endpoints, frozen fallback and authorization."""
from copy import deepcopy
from uuid import uuid4
from unittest.mock import patch
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from . import test_task_handoff
from .base import ProcurementMixin
from ..task_handoff.models import ReceivedProductionLine
from ..workshops.models import WorkshopTask
from ..shared.errors import DomainError
from ..material_availability import received_requirements


class MaterialAvailabilityTests(ProcurementMixin, TestCase):
    receive = test_task_handoff.ReceivedSheetTests.receive

    def setUp(self):
        super().setUp()
        test_task_handoff.ReceivedSheetTests.setup_received_sheet(self)
        self.material={'runLineId':str(uuid4()),'sourceKey':'frozen-material','sourcePath':'1.1',
            'item':{'code':'M-FROZEN','name':'冻结耗料','model':'','unit':'件'},'quantity':'7.000001'}
        self.line['materials']=[self.material]
        self.result=self.receive(); self.row=ReceivedProductionLine.objects.get()
        self.path=f"workshops/aps/production-sheets/production/{self.result['sheetId']}/material-availability?lineId={self.row.pk}"

    def api_material(self, **kwargs):
        # APIRequestFactory accepts GET query strings; the base helper drops none.
        return self.api('get',self.path,**kwargs)

    def response(self, requirements):
        return {'state':'ready','asOf':'2026-11-24T10:00:00+00:00','items':[
            {**row,'companies':[],'reservedQuantity':None,'consumedQuantity':None,'shortageQuantity':None,
             'state':'unassigned','reason':'用料映射待确认'} for row in requirements]}

    def test_sheet_unprepared_read_uses_frozen_requirements_and_never_registers(self):
        response=self.response(received_requirements(self.row))
        with patch('production_scheduling_api.material_availability.call',return_value=response) as remote,CaptureQueriesContext(connection) as sql:
            result=self.api_material()['item']
        payload=remote.call_args.args[1]
        self.assertEqual(payload['dispatchId'],self.data['dispatchId'])
        self.assertEqual(payload['sheetLineId'],self.line['sheetLineId'])
        self.assertEqual(result['items'][0]['requiredQuantity'],'7.000001')
        self.assertIsNone(result['items'][0]['shortageQuantity'])
        self.assertFalse(WorkshopTask.objects.exists())
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in sql))
        detail=self.api('get',f"workshops/aps/production-sheets/production/{self.result['sheetId']}")['item']
        self.assertEqual(detail['lines'][0]['materialRequirements'][0]['requiredQuantity'],'7.000001')

    def prepare_material(self):
        body={'operationId':str(uuid4()),'expectedVersion':self.row.row_version,'steps':[{'processCode':'wood'}],
              'materials':[{'runLineId':self.material['runLineId'],'routePosition':0}]}
        self.api('post',f'received-task-sheets/lines/{self.row.pk}/prepare',body)
        self.row.refresh_from_db()
        return WorkshopTask.objects.get()

    def test_pending_registration_does_not_read_or_increase_material_readiness(self):
        task=self.prepare_material()
        path=f'workshops/tasks/{task.pk}/material-availability'
        with patch('production_scheduling_api.material_availability.call') as remote:
            result=self.api('get',path)['item']
        remote.assert_not_called()
        self.assertEqual(result['items'][0]['requiredQuantity'],'7.000001')
        self.assertIsNone(result['items'][0]['reservedQuantity'])
        self.assertEqual(result['state'],'unlinked')
        task.refresh_from_db(); self.assertEqual(task.completed_quantity,0)

    def test_registered_execution_reads_only_own_consumption(self):
        task=self.prepare_material()
        from ..production_bridge.models import ProductionBridgeDelivery
        ProductionBridgeDelivery.objects.filter(pk=self.row.registration_id).update(status='sent')
        from ..material_availability import requirements_for_tasks
        expected=requirements_for_tasks([task])[str(task.pk)]
        with patch('production_scheduling_api.material_availability.call',return_value=self.response(expected)) as remote:
            result=self.api('get',f'workshops/tasks/{task.pk}/material-availability')['item']
        self.assertEqual(remote.call_args.args[1]['taskIds'],[str(task.pk)])
        self.assertEqual(result['items'][0]['key'],expected[0]['feedingLineId'])
        self.assertEqual(result['items'][0]['workshopName'],task.workshop.name)
        self.row.refresh_from_db()
        # Sheet selection identity stays stable after execution preparation.
        self.assertEqual(received_requirements(self.row)[0]['key'],self.material['runLineId'])

    def test_user_access_range_and_arbitrary_browser_scope(self):
        with patch('production_scheduling_api.material_availability.call') as remote:
            self.api_material(user='',status=401)
            self.api_material(user='outsider',status=403)
            original=self.path
            self.path=original.split('?')[0]+'?lineId='+str(uuid4())
            self.api_material(status=404)
            self.path=original+'&materialCodes=arbitrary'
            self.api_material(status=400)
        remote.assert_not_called()

    def test_read_failure_is_independent_and_404_is_not_ready(self):
        with patch('production_scheduling_api.material_availability.call',side_effect=DomainError('missing',code='HTTP_404',status=404)):
            result=self.api_material(status=503)
        self.assertEqual(result['code'],'MATERIAL_API_NOT_READY')
        detail=self.api('get',f"workshops/aps/production-sheets/production/{self.result['sheetId']}")['item']
        self.assertEqual(detail['lines'][0]['materialRequirements'][0]['name'],'冻结耗料')

    def test_changed_source_during_query_rejected(self):
        def changed(*args):
            ReceivedProductionLine.objects.filter(pk=self.row.pk).update(active=False)
            return self.response(received_requirements(self.row))
        with patch('production_scheduling_api.material_availability.call',side_effect=changed):
            self.api_material(status=409)
