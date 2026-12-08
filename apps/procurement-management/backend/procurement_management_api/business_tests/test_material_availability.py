"""Frozen source inspection, batching and fail-closed upstream validation."""
from copy import deepcopy
from decimal import Decimal
from uuid import uuid4
from unittest.mock import patch
from django.db import connection
from django.test.utils import CaptureQueriesContext
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_task_handoff
from ..bom.models import BomRunLine
from ..task_handoff.models import ProductionSheetClaim
from ..shared.errors import DomainError
from ..production_bridge import material_availability as service


class MaterialAvailabilityTests(WorkshopFixtures, ProcurementTests):
    sheet = test_task_handoff.TaskSheetDispatchTests.sheet
    send = test_task_handoff.TaskSheetDispatchTests.send
    register_payload = test_task_handoff.TaskSheetDispatchTests.register_payload

    def setUp(self):
        super().setUp(); self.setup_workshops()
        self.production,self.product=self.source(); self.order=self.product.task; self.line=self.production.lines.get()
        parent=self.production.disposition.bom_run_line
        self.material=BomRunLine.objects.create(ledger=self.ledger,run=parent.run,parent_line=parent,line_no=2,
            item=self.item,item_code=self.item.code,item_name=self.item.name,unit='件',quantity='7.000001',
            source_type='buy',suggested_action='purchase',created_by_user_id='manager')
        sheet=self.sheet(); self.outgoing=self.send(sheet)['item']; self.claim=ProductionSheetClaim.objects.get()
        self.payload={'operationId':str(uuid4()),'dispatchId':str(self.claim.dispatch_id),
            'sheetLineId':str(self.claim.sheet_line_id),'sourceSignature':self.claim.dispatch.freeze.signature}

    def warehouse(self, action, *, data):
        self.assertEqual(action,'production-materials/query')
        return {'ok':True,'item':{'asOf':'2026-11-24T10:00:00+00:00','factVersion':'facts','scopeSignature':'scope',
            'sourceCompanyId':'1','materials':[{'code':code,'matched':True,'unit':'件',
                'companies':[{'companyId':'1','companyName':'任务公司','companyStatus':'启用','allocatable':True,'availableQuantity':'999.999999'},
                             {'companyId':'2','companyName':'其他公司','companyStatus':'启用','allocatable':True,'availableQuantity':'123.000001'}]}
                for code in data['materialCodes']],
            'facts':[{'key':row['key'],'state':'verified','reservedQuantity':'1.000001',
                'consumedQuantity':'2.000001','sharedReservedQuantity':'3.000001'} for row in data['targets']]}}

    def test_pending_source_frozen_demand_no_registration_no_writes(self):
        # A newer BOM cannot replace the already issued sheet's requirement.
        self.material.quantity=Decimal('100'); self.material.save()
        with patch.object(service.ReservationClient,'request',side_effect=self.warehouse), CaptureQueriesContext(connection) as sql:
            result=service.read(self.payload)
        row=result['items'][0]
        self.assertEqual(row['requiredQuantity'],'7.000001')
        self.assertEqual(row['shortageQuantity'],'3.999999')
        self.assertEqual(row['sharedReservedQuantity'],'3.000001')
        self.assertEqual(len(row['companies']),2)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in sql))
        self.claim.refresh_from_db(); self.assertIsNone(self.claim.batch_id)

    def test_registration_pending_unknown_preserves_demand(self):
        def unassigned(action, *, data):
            value=self.warehouse(action,data=data)
            for row in value['item']['facts']: row.update(state='unassigned',reservedQuantity=None,consumedQuantity=None)
            return value
        with patch.object(service.ReservationClient,'request',side_effect=unassigned): result=service.read(self.payload)
        row=result['items'][0]
        self.assertEqual(row['requiredQuantity'],'7.000001')
        self.assertIsNone(row['shortageQuantity']); self.assertIsNone(row['reservedQuantity'])
        self.assertEqual(row['reason'],'用料映射待确认')

    def test_invalid_source_and_withdrawal_rejected_without_network(self):
        for payload in ({**self.payload,'sheetLineId':str(uuid4())},{**self.payload,'sourceSignature':'changed'},
                        {**self.payload,'materialCodes':['arbitrary']}):
            with self.subTest(payload=payload), patch.object(service.ReservationClient,'request') as remote:
                with self.assertRaises(DomainError): service.read(payload)
                remote.assert_not_called()
        def withdraw(action, *, data):
            ProductionSheetClaim.objects.filter(pk=self.claim.pk).update(active=False)
            return self.warehouse(action,data=data)
        with patch.object(service.ReservationClient,'request',side_effect=withdraw),self.assertRaises(DomainError) as error:
            service.read(self.payload)
        self.assertEqual(error.exception.status,409)

    def test_chunking_over_two_hundred_and_exact_shortage(self):
        prepared=service.source(self.payload)
        row,target=prepared['items'][0],prepared['targets'][0]
        prepared['items']=[{**row,'key':str(n)} for n in range(405)]
        prepared['targets']=[{**target,'key':str(n)} for n in range(405)]
        with patch.object(service,'source',return_value=prepared),patch.object(service.ReservationClient,'request',side_effect=self.warehouse) as remote:
            result=service.read(self.payload)
        self.assertEqual(len(result['items']),405)
        self.assertEqual([len(call.kwargs['data']['targets']) for call in remote.call_args_list],[200,200,5])
        self.assertTrue(all(row['shortageQuantity']=='3.999999' for row in result['items']))

    def test_malformed_upstream_is_502_and_does_not_fake_zero(self):
        prepared=service.source(self.payload)
        base=self.warehouse('production-materials/query',data={**prepared,
            'materialCodes':sorted({r['code'] for r in prepared['targets']})})
        invalid=[{}, {'item':{}}, deepcopy(base),deepcopy(base),deepcopy(base),deepcopy(base)]
        invalid[2]['item']['materials'][0]['companies'][0]['availableQuantity']=0
        invalid[3]['item']['facts'].append(invalid[3]['item']['facts'][0])
        invalid[4]['item']['facts'][0]['consumedQuantity']='NaN'
        invalid[5]['item']['asOf']='not-a-date'
        for response in invalid:
            with self.subTest(response=response),patch.object(service.ReservationClient,'request',return_value=response):
                with self.assertRaises(DomainError) as error: service.read(self.payload)
                self.assertEqual(error.exception.status,502)

    def test_internal_service_authorizes_before_read(self):
        from rest_framework.test import APIRequestFactory
        from django.urls import resolve
        path='/api/internal/procurement-management/production/v1/materials/availability'
        request=APIRequestFactory().post(path,self.payload,format='json')
        match=resolve(path)
        with patch.object(service,'read') as read:
            response=match.func(request,**match.kwargs)
        self.assertEqual(response.status_code,403);read.assert_not_called()
