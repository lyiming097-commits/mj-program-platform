"""Personal-advance evidence uses disposable files and real transactional services."""
import base64
import json
import tempfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import resolve
from django.utils import timezone
from django.db import IntegrityError, transaction
from django.core.files.uploadedfile import SimpleUploadedFile

from .base import ProcurementMixin, PREFIX
from . import test_settlement_v3 as v3_test
from ..access.models import BusinessRoleRule
from ..attachments.models import Attachment, AttachmentLink
from ..settlement.models import EmployeeAdvance, SettlementAccount, SettlementCommand, PaymentRequest
from ..settlement.v3_inputs import AdvanceUploadInput
from ..settlement.v3_payments import advance_balance
from ..shared.serializers import wire

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a2ioAAAAASUVORK5CYII=')


class AdvanceHelpers(ProcurementMixin):
    cmd = v3_test.SettlementV3Tests.cmd
    payload = v3_test.SettlementV3Tests.payload
    expense = v3_test.SettlementV3Tests.expense
    original = v3_test.SettlementV3Tests.original
    action = v3_test.SettlementV3Tests.action

    def setUp(self):
        super().setUp()
        BusinessRoleRule.objects.filter(target_id='finance').update(role='finance')
        for code,name in [('1123','预付账款'),('2202','应付账款'),('2241','其他应付款')]:
            SettlementAccount.objects.get_or_create(code=code,defaults={'name':name,'kind':'current','created_by_user_id':'test'})
        self.media = tempfile.TemporaryDirectory(prefix='advance-test-')
        self.addCleanup(self.media.cleanup)
        self.settings = override_settings(MEDIA_ROOT=self.media.name)
        self.settings.enable(); self.addCleanup(self.settings.disable)
        self.source = self.expense()

    def data(self, source=None, **extra):
        source = source or self.source
        return self.cmd(ledgerId=str(source.ledger_id), expenseId=str(source.pk), expectedVersion=source.row_version,
                        employeeUserId='buyer', amount='10.00', paidDate=timezone.localdate().isoformat(), **extra)

    def proof(self, name='支付凭证.png', content=PNG):
        return SimpleUploadedFile(name, content, content_type='application/octet-stream')

    def upload(self, data=None, files=None, user='manager', status=201, extra=None):
        request = self.factory.post(PREFIX+'settlement/advances', {'payload':json.dumps(wire(data or self.data())),
            'files': files if files is not None else [self.proof()], **(extra or {})}, format='multipart')
        request.auth_user_id = request.auth_user_name = request.auth_actor_user_id = user
        request.auth_is_proxy = request.auth_can_use_system_admin = False
        match=resolve(request.path)
        response=match.func(request,**match.kwargs)
        self.assertEqual(response.status_code,status,getattr(response,'data',response))
        return response.data


class AdvanceTests(AdvanceHelpers, TestCase):
    def test_upload_records_bank_evidence_balance_and_immutable_reimbursement_snapshot(self):
        row=self.upload(self.data(bankAccount='原账户',bankName='原开户行'),[self.proof(),self.proof('第二张.png')])['item']
        self.assertEqual(row['voucher'],'')
        self.assertEqual(row['bankAccount'],'原账户')
        self.assertEqual(len(row['files']),2)
        self.assertTrue(all(file['contentType']=='image/png' for file in row['files']))
        source=self.api('get',f"settlement/sources/reimbursement/{row['id']}")['item']['source']
        self.assertEqual(source['bankName'],'原开户行');self.assertEqual(len(source['files']),2)
        body=self.payload(kind='reimbursement',payeeName='buyer',supplierName='buyer',bankAccount='核对后账户',bankName='核对后开户行',
            lines=[{'employeeAdvanceId':row['id'],'expectedVersion':int(row['version']),'amount':'10'}])
        request=self.api('post','settlement/requests',body,status=201)['item']
        self.assertEqual(request['bankAccount'],'核对后账户')
        request=self.action(request,'approve',user='supervisor')['item']
        self.assertEqual(request['status'],'pool')
        advance=EmployeeAdvance.objects.get();self.assertEqual(advance.bank_account,'原账户')
        self.assertEqual(advance_balance(advance)['available'],'0.000000')
        from ..settlement.payment_balances import balance
        self.assertEqual(balance(expense=self.source),(Decimal('10'),Decimal('0')))
        self.assertEqual(Attachment.objects.count(),2)
        from ..attachments.permissions import target
        self.assertEqual(target(self.ctx('finance'),'employee-advance',advance.pk).pk,advance.pk)
        with self.assertRaises(Exception):target(self.ctx(),'employee-advance',advance.pk,write=True)
        detail=self.api('get',f"settlement/v3-details/advances/{row['id']}")['item']
        self.assertEqual(len(detail['files']),2)

    def test_blank_bank_multiple_blank_vouchers_and_legacy_json_are_compatible(self):
        first=self.upload()['item'];second=self.upload()['item']
        self.assertNotEqual(first['id'],second['id']);self.assertEqual(first['bankAccount'],'')
        original=self.original(self.source,'expense')
        old=self.api('post','settlement/advances',{**self.data(), 'voucher':'OLD-REAL-REF','attachmentId':str(original.pk)},status=201)['item']
        self.assertEqual(old['voucher'],'OLD-REAL-REF');self.assertEqual(old['files'][0]['id'],str(original.pk))
        advance=EmployeeAdvance.objects.get(pk=old['id'])
        with self.assertRaises(IntegrityError),transaction.atomic():
            EmployeeAdvance.objects.create(ledger=self.ledger,expense=self.source,employee_user_id='buyer',supplier_name='服务商',
                amount='1',paid_date=timezone.localdate(),voucher=advance.voucher,created_by_user_id='manager')

    def test_files_participate_in_idempotency_and_unchanged_retry_does_not_upload_again(self):
        body=self.data();first=self.upload(body)['item'];again=self.upload(body)['item']
        self.assertEqual(first,again);self.assertEqual(EmployeeAdvance.objects.count(),1);self.assertEqual(Attachment.objects.count(),1)
        self.upload(body,[self.proof(content=PNG+b'changed')],status=409)
        self.assertEqual(len(list(Path(self.media.name).rglob('content'))),1)

    def test_second_file_failure_rolls_back_fact_command_links_and_disk_files(self):
        from ..attachments.storage import store_file
        calls=[]
        def store(*args,**kwargs):
            calls.append(1)
            if len(calls)==2:raise OSError('isolated disk failure')
            return store_file(*args,**kwargs)
        before=SettlementCommand.objects.count()
        with patch('procurement_management_api.attachments.storage.store_file',side_effect=store), self.assertRaises(OSError):
            self.upload(files=[self.proof(),self.proof('第二张.png')])
        self.assertFalse(EmployeeAdvance.objects.exists());self.assertFalse(AttachmentLink.objects.exists())
        self.assertFalse(Attachment.objects.exists());self.assertEqual(SettlementCommand.objects.count(),before)
        self.assertFalse(list(Path(self.media.name).iterdir()))
        self.upload() # the same balance is still available

    def test_amount_date_version_source_and_employee_guards(self):
        for field,value,status in [('amount','0',400),('amount','1.0000001',400),('amount','101',400),
                ('expectedVersion',999,409),('employeeUserId','missing',400),
                ('paidDate',(timezone.localdate()+timedelta(days=1)).isoformat(),400)]:
            self.upload({**self.data(),field:value},status=status)
        self.upload({**self.data(),'ledgerId':str(self.other.pk)},status=400)
        self.upload({**self.data(),'purchaseOrderId':str(uuid4())},status=400)
        self.upload(user='outsider',status=403)
        self.upload(user='finance',status=403)
        self.assertFalse(EmployeeAdvance.objects.exists())
        precise=self.upload({**self.data(),'amount':'1.000001'})['item']
        self.assertEqual(precise['amount'],'1.000001')
        self.upload({**self.data(),'amount':'90'})
        self.upload({**self.data(),'amount':'11'},status=400)

    def test_supported_formats_store_real_files_with_correct_media_types(self):
        from io import BytesIO
        import fitz
        from PIL import Image
        files=[]
        for suffix,fmt in [('png','PNG'),('jpg','JPEG'),('jpeg','JPEG'),('webp','WEBP')]:
            output=BytesIO();Image.new('RGB',(2,2),'white').save(output,format=fmt)
            files.append(self.proof('支付.'+suffix,output.getvalue()))
        doc=fitz.open();doc.new_page();files.append(self.proof('银行凭证.pdf',doc.tobytes()));doc.close()
        row=self.upload(files=files)['item']
        self.assertEqual([file['contentType'] for file in row['files']],['image/png','image/jpeg','image/jpeg','image/webp','application/pdf'])
        self.assertEqual(len(list(Path(self.media.name).rglob('content'))),5)

    def test_upload_validation_and_limits_are_not_bypassable(self):
        self.assertNotIn('voucher',AdvanceUploadInput().fields)
        self.assertNotIn('attachmentId',AdvanceUploadInput().fields)
        self.upload(files=[],status=400)
        self.upload(files=[self.proof('fake.png',b'not image')],status=400)
        self.upload(files=[self.proof('code.svg')],status=400)
        self.upload(files=[self.proof(str(i)+'.png') for i in range(11)],status=400)
        self.upload(extra={'voucher':'FAKE'},status=400)
        self.upload({**self.data(),'voucher':'FAKE'},status=400)
        with override_settings(PROCUREMENT_ATTACHMENT_MAX_BYTES=10):self.upload(status=400)
        with patch('procurement_management_api.settlement.v3_advances.MAX_TOTAL_BYTES',len(PNG)+1):
            self.upload(files=[self.proof(),self.proof('2.png')],status=400)
        self.assertFalse(EmployeeAdvance.objects.exists());self.assertFalse(list(Path(self.media.name).iterdir()))

    def test_purchase_and_outsource_real_sources_use_same_registration_rules(self):
        from ..purchases.models import PurchaseOrder,PurchaseOrderLine,PurchaseContractVersion
        for kind in ['purchase','outsource']:
            order=PurchaseOrder.objects.create(ledger=self.ledger,number=kind,kind=kind,purpose='independent',status='ordered',
                supplier_profile=self.profile,buyer_user_id='buyer',required_date=timezone.localdate(),header={'qualifiedAmount':'30'},created_by_user_id='manager')
            PurchaseOrderLine.objects.create(ledger=self.ledger,order=order,line_no=1,item=self.item,item_code=self.item.code,
                item_name=self.item.name,unit=self.item.unit,quantity='3',unit_price='10',line_amount='30',created_by_user_id='manager')
            contract=PurchaseContractVersion.objects.create(ledger=self.ledger,order=order,version_no=1,content_signature=kind,header_snapshot={},lines_snapshot=[],total_amount='30',created_by_user_id='manager')
            order.ordered_contract=contract;order.ordered_at=timezone.now();order.save()
            body=self.data();body.pop('expenseId');body.update(purchaseOrderId=str(order.pk),expectedVersion=order.row_version)
            row=self.upload(body,user='buyer')['item'];self.assertEqual(row['purchaseOrderId'],str(order.pk))
            self.assertEqual(row['supplierName'],self.profile.supplier.name)
            request=self.api('post','settlement/requests',self.payload(kind='reimbursement',payeeName='buyer',supplierName='buyer',
                lines=[{'employeeAdvanceId':row['id'],'expectedVersion':int(row['version']),'amount':'10'}]),status=201)['item']
            self.assertEqual(request['kind'],'reimbursement');self.assertEqual(advance_balance(EmployeeAdvance.objects.get(pk=row['id']))['available'],'0.000000')


class ConcurrentAdvanceTests(AdvanceHelpers, TransactionTestCase):
    def test_concurrent_retries_and_balance_competition_are_serialized(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections
        from ..settlement.v3_advances import create_uploaded
        ctx=self.ctx()
        def run(bodies):
            barrier=Barrier(2)
            def register(body):
                close_old_connections()
                try:
                    serializer=AdvanceUploadInput(data=body);serializer.is_valid(raise_exception=True)
                    barrier.wait(timeout=10)
                    return create_uploaded(ctx,serializer.validated_data,[self.proof()])
                except Exception as cause:
                    return cause
                finally:close_old_connections()
            with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(register,bodies))
        body={**self.data(),'amount':'20'}
        results=run([body,body])
        self.assertTrue(all(isinstance(result,dict) for result in results),results)
        self.assertEqual(results[0]['id'],results[1]['id'])
        self.assertEqual(EmployeeAdvance.objects.count(),1);self.assertEqual(Attachment.objects.count(),1)
        results=run([{**self.data(),'amount':'60'},{**self.data(),'amount':'60'}])
        self.assertEqual(sum(isinstance(result,dict) for result in results),1,results)
        self.assertEqual(EmployeeAdvance.objects.count(),2)
        self.assertEqual(sum(EmployeeAdvance.objects.values_list('amount',flat=True)),Decimal('80'))

    def test_migration_preserves_legacy_voucher_and_source_snapshot(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        previous=[('procurement_management_api','0115_payment_form_materials')]
        latest=MigrationExecutor(connection).loader.graph.leaf_nodes()
        try:
            executor=MigrationExecutor(connection);executor.migrate(previous)
            historical=executor.loader.project_state(previous).apps.get_model('procurement_management_api','EmployeeAdvance')
            original=historical.objects.create(ledger_id=self.ledger.pk,expense_id=self.source.pk,employee_user_id='buyer',supplier_name='服务商',
                amount='12.34',paid_date=timezone.localdate(),voucher='HISTORICAL-BANK-REF',source_snapshot={'attachmentId':str(uuid4())},created_by_user_id='buyer')
            key=original.pk;snapshot=original.source_snapshot
        finally:
            MigrationExecutor(connection).migrate(latest)
        row=EmployeeAdvance.objects.get(pk=key)
        self.assertEqual(row.voucher,'HISTORICAL-BANK-REF');self.assertEqual(row.source_snapshot,snapshot)
        self.assertEqual(row.amount,Decimal('12.34'));self.assertEqual(row.bank_account,'');self.assertEqual(row.bank_name,'')
