from decimal import Decimal
from uuid import uuid4
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import resolve
from ..workshops.models import WorkshopTask,ProductionReport
from ..workshops.feeding_models import ProductionFeedingPlan,ProductionFeedingTaskLine
from ..warehouse_sync.reservations.models import WarehouseReservationOwner,WarehouseMaterialIdentity
from ..warehouse_sync.reservations.material_identity import outbound_allocations
from ..bom.models import BomRunLine
from ..bom.disposition_services import disposition_source
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures


class LocalFactTests(WorkshopFixtures,ProcurementTests):
    def setUp(self):
        super().setUp();self.setup_workshops()
        self.task,self.product=self.issue()
        self.run=self.task.production_line.order.disposition.bom_run_line.run
        self.material=BomRunLine.objects.create(ledger=self.ledger,run=self.run,
            parent_line=self.run.lines.get(),line_no=2,item=self.item,item_code=self.item.code,
            item_name='原料',unit='件',quantity='8',source_type='buy',suggested_action='reserve',created_by_user_id='manager')
        self.owner=WarehouseReservationOwner.objects.create(ledger=self.ledger,task=self.product.task,product=self.product,
            owner_key='bom:'+disposition_source(self.material),source_signature=self.run.source_signature,
            status='active',facts={'companyId':'1'},created_by_user_id='manager')
        self.plan_row=ProductionFeedingPlan.objects.create(ledger=self.ledger,owner=self.owner,bom_line=self.material,
            workshop=self.task.workshop,production_scope='production:'+str(self.task.production_line_id),material_quantity='8',
            production_quantity='10',source_signature=self.run.source_signature,created_by_user_id='manager')
        self.feeding=ProductionFeedingTaskLine.objects.create(ledger=self.ledger,plan=self.plan_row,task=self.task,quantity='8',created_by_user_id='manager')

    def consume(self,quantity,rows=None):
        self.owner.facts={'companyId':'1','consumedQuantity':quantity,'productionConsumptions':rows if rows is not None else [
            {'taskId':str(self.task.pk),'feedingLineId':str(self.feeding.pk),'consumedQuantity':quantity}]}
        self.owner.save()

    def report(self,quantity,status=200):
        return self.api('post','workshops/tasks/'+str(self.task.pk)+'/reports',self.cmd(self.task,
            operationIndex=0,quantity=quantity,workerUserId='production'),status=status)

    def test_material_reservation_alone_never_counts_as_actual_issue(self):
        self.owner.facts={'reservedQuantity':'8','consumedQuantity':'0','companyId':'1'};self.owner.save()
        self.assertEqual(self.report('1',409)['code'],'MATERIAL_NOT_READY')
        self.assertFalse(ProductionReport.objects.exists())

    def test_foreign_duplicate_invalid_or_stale_consumption_fails_closed(self):
        row={'taskId':str(self.task.pk),'feedingLineId':str(self.feeding.pk),'consumedQuantity':'8'}
        for rows in [[{**row,'taskId':str(uuid4())}],[row,row],[{**row,'consumedQuantity':'NaN'}],[]]:
            self.consume('8',rows);self.report('1',409)
        self.consume('8');self.owner.source_signature='stale';self.owner.save()
        self.report('1',409)
        self.assertFalse(ProductionReport.objects.exists())

    def test_six_decimal_consumption_and_replay(self):
        self.task.scheduling_mode='operation';self.task.save()
        self.consume('0.000001')
        self.report('0.000002',409)
        data=self.cmd(self.task,operationIndex=0,quantity='0.000001',workerUserId='production')
        path='workshops/tasks/'+str(self.task.pk)+'/reports'
        first=self.api('post',path,data)
        self.assertEqual(first,self.api('post',path,data))
        self.assertEqual(ProductionReport.objects.count(),1)
        self.task.refresh_from_db();self.assertEqual(Decimal(self.task.operation_totals[0]),Decimal('0.000001'))

    def test_material_identity_requires_verified_company_warehouse_and_item(self):
        row={'kind':'outbound','companyId':'1','warehouseId':'W','materialId':'M','heldQuantity':'8','unit':'件'}
        self.assertEqual(outbound_allocations(self.owner,self.material,[row]),[])
        WarehouseMaterialIdentity.objects.create(item=self.item,item_code=self.item.code,unit='件',company_external_id='1',
            warehouse_external_id='W',material_external_id='M',source_revision=1,source_signature='test',created_by_user_id='test')
        self.assertEqual(outbound_allocations(self.owner,self.material,[row]),[row])
        for altered in [{**row,'companyId':'2'},{**row,'warehouseId':'X'},{**row,'itemId':str(uuid4())},{**row,'unit':'kg'}]:
            self.assertEqual(outbound_allocations(self.owner,self.material,[altered]),[])

    def test_unconnected_warehouse_never_writes_success(self):
        from ..workshops.models import WarehouseCollaboration
        from ..workshops.warehouse import request_receipt
        from ..shared.errors import DomainError
        with self.assertRaises(DomainError) as error:request_receipt(self.ctx(),self.task,{})
        self.assertEqual(error.exception.code,'INTEGRATION_NOT_CONFIGURED')
        self.assertFalse(WarehouseCollaboration.objects.exists())

    def test_reserved_ingress_validates_quantity_but_does_not_import(self):
        body={'operationId':str(uuid4()),'sourceApp':'isolated','externalId':'task-1','sourceRevision':1,
            'ledgerId':str(self.ledger.pk),'sourceSignature':'test','payload':{}}
        self.assertEqual(self.api('post','integrations/sources',body,status=409)['code'],'INTEGRATION_NOT_CONFIGURED')
        self.api('post','integrations/receipts',{**body,'receivedQuantity':'1','inspectedQuantity':'2','qualifiedQuantity':'0'},status=400)
        self.assertEqual(self.api('post','integrations/receipts',{**body,'receivedQuantity':'1.000001','inspectedQuantity':'1','qualifiedQuantity':'1'},status=409)['code'],'INTEGRATION_NOT_CONFIGURED')

    def test_attachments_use_own_storage_and_download_remains_protected(self):
        with TemporaryDirectory() as media,override_settings(MEDIA_ROOT=media):
            path='/api/production-scheduling/attachments'
            request=self.factory.post(path,{'objectType':'workshop_task','objectId':str(self.task.pk),
                'file':SimpleUploadedFile('工艺图纸.txt',b'isolated document')},format='multipart')
            request.auth_user_id='manager';request.auth_can_use_system_admin=True
            response=resolve(path).func(request)
            self.assertEqual(response.status_code,201,response.data)
            item=response.data['item']
            self.assertEqual(self.api('get','attachments?objectType=workshop_task&objectId='+str(self.task.pk))['items'][0]['filename'],'工艺图纸.txt')
            url=path+'/'+item['id'];request=self.factory.get(url)
            request.auth_user_id='manager';request.auth_can_use_system_admin=True
            response=resolve(url).func(request,pk=item['id'])
            self.assertEqual(b''.join(response.streaming_content),b'isolated document');response.file_to_stream.close()
            self.api('get','attachments/'+item['id'],user='outsider',status=403)
