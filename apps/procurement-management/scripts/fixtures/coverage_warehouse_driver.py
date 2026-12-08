"""Test-only warehouse peer. Separate process/database; exchanges public JSON only.

Kept with procurement acceptance tooling; never imported by procurement runtime.
"""
import json
import os
import sys
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4
from django.test import TransactionTestCase
from rest_framework.test import APIRequestFactory
from warehouse_management_api.tests.factories import ACTOR, make_warehouse, make_location, make_material
from warehouse_management_api.application.purchase_receipt import receive_purchase
from warehouse_management_api.application.inbound_quality import inspect_receipt
from warehouse_management_api.application.inbound_posting import assign_putaway, complete_inbound
from warehouse_management_api.application.requisition_preparation import prepare_requisition, post_requisition
from warehouse_management_api.inventory.reservations.commands import prepare_reservations, confirm_reservations
from warehouse_management_api.inventory.reservations.representations import command_status
from warehouse_management_api.inventory.models import InventoryBalance, InventoryLedgerEntry
from warehouse_management_api.integrations.procurement.importer import apply_source
from warehouse_management_api.integrations.procurement.models import ProcurementConnection, ProcurementMaterialBinding, ProcurementOutbox
from warehouse_management_api.integrations.procurement.read_api.views import scope_signature
from warehouse_management_api.integrations.procurement.production.feeding_importer import apply_feeding_source
from warehouse_management_api.operations.models import ProductionRequisition


@skipUnless(os.environ.get('COVERAGE_CONTRACT_DRIVER') == '1', 'Run verify_production_contract_coverage.py')
class WarehouseCoverageDriver(TransactionTestCase):
    def test_contract_session(self):
        def reply(value):
            print('WORKSHOP_RPC '+json.dumps(value,ensure_ascii=False,default=str),flush=True)
        reply({'ready':True})
        for raw in sys.stdin:
            command = json.loads(raw)
            action = command['action']
            if action == 'close':
                break
            if action == 'initialize':
                origin = command['procurement']
                wh = make_warehouse()
                location = make_location(wh)
                material = make_material(code=origin['code'],name=origin['name'],unit=origin['unit'],default_warehouse=wh)
                connection = ProcurementConnection.objects.create(company=wh.company,ledger_id=origin['ledgerId'],
                    ledger_name='合同覆盖隔离联调',warehouse_ids=[str(wh.pk)])
                ProcurementMaterialBinding.objects.create(connection=connection,material=material,item_id=origin['itemId'],
                    source_code=material.code,source_unit=material.unit)
                result = {'companyId':str(wh.company_id),'warehouseIds':[str(wh.pk)],'materialId':str(material.pk)}
            elif action == 'import':
                feeding = apply_feeding_source(connection.pk,command['source'])
                result = {'error':feeding.feeding_error,'count':ProductionRequisition.objects.count()}
                if feeding.production_task_id:
                    doc = ProductionRequisition.objects.get(production_task=feeding.production_task)
                    result['id'] = str(doc.pk)
            elif action == 'arrive':
                binding = apply_source(connection.pk,command['purchase'])
                purchase = binding.purchase_order
                doc = receive_purchase(purchase.pk,{'companyId':str(wh.company_id),'revision':purchase.revision,
                    'lines':[{'lineId':str(purchase.lines.get().pk),'quantity':'8',
                        'warehouseId':str(wh.pk),'locationId':str(location.pk)}]},actor=ACTOR,key=uuid4())[0]
                doc = inspect_receipt(doc.pk,{'companyId':str(wh.company_id),'version':doc.updated_at.isoformat(),
                    'lines':[{'id':str(doc.lines.get().pk),'actualQuantity':'8','acceptedQuantity':'8','rejectedQuantity':'0'}]},actor=ACTOR)
                doc = assign_putaway(doc.pk,{'assigneeName':'验收上架','lines':[{
                    'id':str(doc.lines.get().pk),'locationId':str(location.pk)}]},actor=ACTOR,version=doc.updated_at.isoformat())
                complete_inbound(doc.pk,actor=ACTOR,key=uuid4())
                result = {'stock':str(InventoryBalance.objects.get().on_hand_quantity)}
            elif action == 'reserve':
                reservation = {'key':str(uuid4()),'ledgerId':origin['ledgerId'],'companyId':str(wh.company_id),
                    'scopeSignature':scope_signature(connection,[wh]),'owners':[{
                        **{key:origin[key] for key in ('ownerKey','taskId','productId','sourceSignature')},
                        'version':'0','items':[{'materialId':str(material.pk),'unit':material.unit,'quantity':'8','warehouseIds':[str(wh.pk)]}]}]}
                prepare_reservations(reservation,actor=ACTOR)
                result = {'payload':reservation,'facts':confirm_reservations(reservation['key'],ledger_id=connection.ledger_id,actor=ACTOR)}
            elif action == 'issue':
                doc = ProductionRequisition.objects.get(production_task=feeding.production_task)
                doc = prepare_requisition(doc.pk,actor=ACTOR,version=str(doc.revision))
                body = {'companyId':str(wh.company_id),'receiverName':'合同覆盖联调','lines':[{
                    'id':str(doc.lines.get().pk),'actualQuantity':command['quantity'],'unissuedReason':'分批领料'}]}
                token, version = uuid4(), str(doc.revision)
                post_requisition(doc.pk,actor=ACTOR,key=token,version=version,payload=body)
                post_requisition(doc.pk,actor=ACTOR,key=token,version=version,payload=body)
                stock = InventoryBalance.objects.get()
                result = {'stock':str(stock.on_hand_quantity),'held':str(stock.business_reserved_quantity),
                    'entries':InventoryLedgerEntry.objects.count(),'payload':reservation,
                    'facts':command_status(reservation['key'],connection.ledger_id)}
            elif action == 'messages':
                result = {'items':[{'kind':x.kind,'key':x.source_key,'revision':x.revision,'payload':x.payload}
                    for x in ProcurementOutbox.objects.order_by('pk')]}
            elif action == 'summary':
                from warehouse_management_api.integrations.procurement.read_api.summary import InventorySummary
                request = APIRequestFactory().get('/isolated-summary', {'materialCodes':json.dumps([material.code])})
                with patch('warehouse_management_api.integrations.procurement.read_api.summary.authorize'):
                    response = InventorySummary.as_view()(request)
                self.assertEqual(response.status_code,200,response.data)
                result = response.data
            else:
                self.fail('Unknown action: '+action)
            reply(result)
