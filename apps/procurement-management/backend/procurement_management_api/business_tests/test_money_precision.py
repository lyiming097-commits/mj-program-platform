"""Six-place monetary boundaries, frozen history and transactional API flows."""
from decimal import Decimal
from types import SimpleNamespace as Row
from uuid import uuid4
from django.test import SimpleTestCase, TestCase
from django.db import transaction
from rest_framework.exceptions import ValidationError
from .base import ProcurementMixin
from . import test_settlement_v3 as v3
from ..shared.money import money, text, allocate
from ..shared.services import line_total
from ..shared.serializers import ExactDecimal, Money, Price
from ..shared.services import signature
from ..tasks.flow_inputs import FlowPrice
from ..purchases.source_amounts import source_amounts


class MoneyArithmeticTests(SimpleTestCase):
    def test_task_flow_preserves_legacy_signature_for_lossless_four_places(self):
        for value in ('0', '2.5', '2.5001', '9999999999999999.9999'):
            with self.subTest(value=value):
                old = ExactDecimal(min_value=0).run_validation(value)
                new = FlowPrice(min_value=0).run_validation(value)
                self.assertEqual(signature({'unitPrice': old}), signature({'unitPrice': new}))
        self.assertEqual(str(FlowPrice().run_validation('2.500100000')), '2.5001')
        self.assertEqual(str(FlowPrice().run_validation('2.500001000')), '2.500001')
        with self.assertRaises(ValidationError):
            FlowPrice().run_validation('2.5000001')

    def test_lossless_input_and_capacity(self):
        for value in ('313.9200000000','693.9200000000','0.0000010000','999999999999999999.999999','-0.000001'):
            self.assertEqual(text(Money().run_validation(value)), text(value))
        for value in ('1.0000001','1e2','NaN','Infinity','1000000000000000000.000000'):
            with self.assertRaises(ValidationError): Money().run_validation(value)
        self.assertEqual(Price().run_validation('9999999999999999.999999'), Decimal('9999999999999999.999999'))
        with self.assertRaises(ValidationError): Price().run_validation('10000000000000000')

    def test_round_once_and_preserve_integer_capacity(self):
        self.assertEqual(line_total(Decimal('.000001'),Decimal('.5')),Decimal('.000001'))
        self.assertEqual(line_total(Decimal('.000001'),Decimal('.499999')),Decimal('0'))
        self.assertEqual(line_total(Decimal('100'),Decimal('9999999999999999.999999')),Decimal('999999999999999999.999900'))

    def test_largest_remainder_and_legacy_frozen_amounts(self):
        self.assertEqual(allocate('.000002',[('a',1),('b',1),('c',1)]),{'a':Decimal('.000001'),'b':Decimal('.000001'),'c':Decimal('0')})
        amount='999999999999999999.999999'
        self.assertEqual(sum(allocate(amount,[('a',7),('b',11),('c',13)]).values()),Decimal(amount))
        line=Row(pk='L',quantity=Decimal('3'),unit_price=Decimal('.333333'),line_amount=Decimal('1.00'))
        entries=[Row(pk=str(i),order_line_id='L',order_line=line,quantity=Decimal('1')) for i in (3,1,2)]
        shares=source_amounts(None,entries)
        self.assertEqual(shares,{'1':Decimal('.333334'),'2':Decimal('.333333'),'3':Decimal('.333333')})
        self.assertEqual(sum(shares.values()),Decimal('1'))


class MoneyApiTests(ProcurementMixin, TestCase):
    cmd=v3.SettlementV3Tests.cmd
    payload=v3.SettlementV3Tests.payload
    action=v3.SettlementV3Tests.action

    def setUp(self):
        super().setUp()
        from ..access.models import BusinessRoleRule
        from ..settlement.models import SettlementAccount
        BusinessRoleRule.objects.filter(target_id='finance').update(role='finance')
        for code in ('1123','2202','2241'):
            SettlementAccount.objects.get_or_create(code=code,defaults={'name':code,'kind':'current','created_by_user_id':'test'})

    def test_payment_ticket_uses_display_decimals_but_handoff_retains_raw_quantities(self):
        from ..access.queries import AccessContext
        from ..settlement.models import PaymentRequest
        from ..settlement.v3_print import payment_html

        item = self.api('post', 'settlement/requests', self.payload(), status=201)['item']
        row = PaymentRequest.objects.get(pk=item['id'])
        first = row.lines.order_by('line_no').first()
        row.lines.filter(pk=first.pk).update(settlement_quantity=Decimal('12.340000'))
        ctx = AccessContext('manager', 'manager', False, False, frozenset({'admin'}), [], [], 0)

        ticket = payment_html(ctx, row, display_decimals=True)
        self.assertIn('汇率：1</p>', ticket)
        self.assertIn('<td>12.34</td><td>4.000000</td>', ticket)
        handoff = payment_html(ctx, row)
        self.assertIn('汇率：1.00000000</p>', handoff)
        self.assertIn('<td>12.340000</td><td>4.000000</td>', handoff)

    def test_six_place_payment_replay_conflict_and_atomic_validation(self):
        from ..settlement.models import PaymentRequest
        body=self.payload(amount='0.000003', lines=[{'subject':'一','amount':'0.000001'},{'subject':'二','amount':'0.000002'}])
        row=self.api('post','settlement/requests',body,status=201)['item']
        self.assertEqual(row['amount'],'0.000003')
        again=self.api('post','settlement/requests',body,status=201)['item']
        self.assertEqual(again['id'],row['id']);self.assertEqual(PaymentRequest.objects.count(),1)
        self.assertEqual(sum(x.amount for x in PaymentRequest.objects.get().lines.all()),Decimal('.000003'))
        self.action({**row,'version':999},'withdraw',status=409)
        bad=self.payload(amount='0.000003',lines=[{'subject':'合法','amount':'0.000001'},{'subject':'非法','amount':'0.0000001'}])
        self.api('post','settlement/requests',bad,status=400)
        self.assertEqual(PaymentRequest.objects.count(),1)

    def test_finished_purchase_preparation_preserves_six_place_price(self):
        from ..purchases.models import PurchaseOrderLine
        task = self.received_task()
        path = f"tasks/{task['id']}/flow/preparation"
        body = {'operationId': str(uuid4()), 'expectedVersion': task['version'],
                'productId': task['products'][0]['id'], 'action': 'finished', 'quantity': '10',
                'registeredDate': self.due, 'handlerUserId': 'buyer',
                'supplierProfileId': str(self.profile.pk), 'requiredDate': self.due}
        self.api('post', path, {**body, 'unitPrice': '2.5000001'}, user='buyer', status=400)
        self.assertFalse(PurchaseOrderLine.objects.exists())
        saved = self.api('post', path, {**body, 'unitPrice': '2.50000100'}, user='buyer')['item']
        line = PurchaseOrderLine.objects.get()
        self.assertEqual(line.unit_price, Decimal('2.500001'))
        self.assertEqual(line.line_amount, Decimal('25.000010'))
        self.assertEqual(self.api('post', path, {**body, 'unitPrice': '2.500001'}, user='buyer')['item'], saved)
        self.assertEqual(self.api('post', path, {**body, 'unitPrice': '2.500002'}, user='buyer', status=409)['code'],
                         'IDEMPOTENCY_CONFLICT')

    def test_source_read_uses_saved_amount_for_both_reported_orders(self):
        from ..purchases.models import PurchaseOrder,PurchaseOrderLine,PurchaseAllocation
        from ..tasks.models import TaskProduct
        task=self.received_task();product=TaskProduct.objects.filter(task_id=task['id']).first()
        for i,value in enumerate(('313.920000','693.920000')):
            order=PurchaseOrder.objects.create(ledger=self.ledger,number=f'MONEY-SOURCE-{i}',purpose='task',kind='purchase',status='ordered',buyer_user_id='buyer',supplier_profile=self.profile,created_by_user_id='manager')
            line=PurchaseOrderLine.objects.create(ledger=self.ledger,order=order,line_no=1,item=self.item,item_code=self.item.code,item_name=self.item.name,unit=self.item.unit,quantity='10',unit_price=str(Decimal(value)/10),line_amount=value,created_by_user_id='manager')
            PurchaseAllocation.objects.create(ledger=self.ledger,order=order,order_line=line,task_id=task['id'],task_product=product,quantity='10',created_by_user_id='manager')
            result=self.api('get',f'settlement/sources/goods/{order.pk}')['item']
            self.assertEqual(result['products'][0]['amount'],value)
            self.assertEqual(sum(Decimal(x['amount']) for x in result['products']),Decimal(value))
            line.refresh_from_db();self.assertEqual(line.line_amount,Decimal(value))

    def test_database_roundtrip_does_not_recompute_old_contract(self):
        from ..purchases.models import PurchaseOrderLine,PurchaseOrder
        order=PurchaseOrder.objects.create(ledger=self.ledger,number='FROZEN-MONEY',created_by_user_id='test')
        line=PurchaseOrderLine.objects.create(ledger=self.ledger,order=order,line_no=1,item=self.item,item_code=self.item.code,item_name=self.item.name,unit=self.item.unit,quantity='3',unit_price='.333333',line_amount='1.00',created_by_user_id='test')
        line.refresh_from_db();self.assertEqual(line.line_amount,Decimal('1.000000'))
        self.assertNotEqual(line.line_amount,line_total(line.quantity,line.unit_price))
        with self.assertRaises(ValueError):
            with transaction.atomic():
                line.line_amount=Decimal('.000001');line.save();raise ValueError('rollback')
        line.refresh_from_db();self.assertEqual(line.line_amount,Decimal('1.000000'))

    def test_expanding_precision_keeps_signed_contract_and_intake_approval(self):
        from ..purchases.models import PurchaseOrder,PurchaseContractVersion
        from ..purchases.queries import contract_content
        from ..purchases.contract_services import valid_contract
        from ..shared.services import signature
        from ..tasks.models import ProcurementTask
        from ..tasks.queries import task_signature
        from unittest.mock import patch
        from ..shared.serializers import record
        order_data=self.generated()
        order=PurchaseOrder.objects.get(pk=order_data['id'])
        version=order.generated_contract
        for line in order.lines.all():
            line.line_amount=Decimal(format(line.line_amount,'.2f'));line.save()
        version.total_amount=sum((line.line_amount for line in order.lines.all()),Decimal(0))
        original=contract_content(order)
        for line in original['lines']:
            line['unitPrice']=format(Decimal(line['unitPrice']),'.4f')
            line['lineAmount']=format(Decimal(line['lineAmount']),'.2f')
        version=PurchaseContractVersion.objects.create(ledger=order.ledger,order=order,version_no=version.version_no+1,header_snapshot=original['header'],lines_snapshot=original['lines'],content_signature=signature(original),total_amount=version.total_amount,created_by_user_id='test')
        order.generated_contract=version;order.save()
        order=PurchaseOrder.objects.get(pk=order.pk)
        valid_contract(order,version.pk)
        version.refresh_from_db();self.assertEqual(version.lines_snapshot,original['lines'])
        task=ProcurementTask.objects.get(pk=self.received_task()['id'])
        actual=task_signature(task)
        def legacy_record(obj, **kwargs):
            result=record(obj,**kwargs)
            for key,places in [('unitPrice',4),('lineAmount',2)]:
                if result.get(key) is not None:result[key]=format(Decimal(result[key]),f'.{places}f')
            return result
        with patch('procurement_management_api.tasks.queries.record',side_effect=legacy_record):
            self.assertEqual(task_signature(task),actual)

    def test_micro_payment_partial_distribution_and_replay(self):
        from ..settlement.models import PaymentTransaction,PaymentRequest
        from django.utils import timezone
        row=self.api('post','settlement/requests',self.payload(amount='0.000003',lines=[{'subject':'一','amount':'0.000001'},{'subject':'二','amount':'0.000002'}]),status=201)['item']
        row=self.action(row,'approve',user='supervisor')['item']
        row=self.action(row,'confirm-invoice-later',user='finance')['item']
        row=self.action(row,'accept',user='finance')['item']
        accounts=v3.SettlementV3Tests.payer(self)
        for amount in ('0.000001','0.000002'):
            body=self.cmd(expectedVersion=int(row['version']),amount=amount,paymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',bankVoucher=str(uuid4()),**accounts)
            self.api('post',f"settlement/requests/{row['id']}/transactions",body,user='finance',status=201)
            self.api('post',f"settlement/requests/{row['id']}/transactions",body,user='finance',status=201)
            row['version']=str(PaymentRequest.objects.get(pk=row['id']).row_version)
        txs=PaymentTransaction.objects.all()
        self.assertEqual(txs.count(),2)
        self.assertEqual(sum(tx.amount for tx in txs),Decimal('.000003'))
        self.assertEqual(PaymentRequest.objects.get().status,'done')
        for tx in txs:self.assertEqual(sum(line.amount for line in tx.lines.all()),tx.amount)
