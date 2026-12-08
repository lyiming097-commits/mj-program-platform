"""Role boundaries use real endpoints and isolated business records, never production data."""
from decimal import Decimal
from uuid import uuid4
from django.utils import timezone
from ..access.models import BusinessRoleRule
from ..access.queries import AccessContext, roles_for
from ..audit.models import BusinessAction
from ..attachments.models import Attachment, AttachmentLink
from ..models import AppPermissionRule
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseReview
from ..settlement.models import (PurchaseExpense, InputInvoice, InvoiceAllocation,
                                  PaymentRequest, PaymentRequestLine, SettlementCommand)
from ..shared.errors import DomainError
from .base import ProcurementTests, organization


class ThreeLevelPermissionsTests(ProcurementTests):
    def ctx(self, user):
        departments, employees, revision = organization()
        return AccessContext(user, user, False, False,
                             roles_for(user, departments, employees), departments, employees, revision)

    def expense(self):
        return PurchaseExpense.objects.create(ledger=self.ledger, number=str(uuid4()), category='运输费',
            issuer_name='测试供应商', payee_name='测试供应商', amount='100', registered_date=timezone.localdate(),
            invoice_later=True, invoice_due_date=self.due, invoice_owner_user_id='buyer', created_by_user_id='buyer')

    def case(self, kind, action):
        payload = {'operationId': str(uuid4()), 'reason': '权限边界测试'}
        if kind == 'intake':
            doc = self.demand()
            task = self.task(doc['taskIds'][0])
            from ..tasks.models import ProcurementTask
            obj = ProcurementTask.objects.get(pk=task['id'])
            return obj, f"tasks/{obj.pk}/review", {
                'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature'],
                'decision': action, 'note': '权限边界测试', 'ownerUserId': 'buyer',
                'assignments': [{'productId': p['id'], 'purchaserUserId': 'buyer'} for p in task['products']],
            }
        if kind in {'purchase', 'auxiliary', 'outsource'}:
            if kind == 'auxiliary':
                from .test_direct_purchase import DirectPurchaseTests as Aux
                document = self.demand(**Aux.auxiliary_payload(self))
                task = Aux.receive(self, Aux.approve(self, document))
                result = self.api('post', f"tasks/{task['id']}/flow/direct-purchase", Aux.purchase_command(self, task), user='buyer')['item']
                value = self.api('get', f"purchases/{result['purchaseId']}")['item']
            elif kind == 'outsource':
                # Existing legacy orders still require the full approval matrix;
                # new outsourcing orders must use registration and document making.
                order = PurchaseOrder.objects.create(
                    ledger=self.ledger, number=str(uuid4()), kind='outsource',
                    document_origin='legacy', purpose='independent',
                    supplier_profile=self.profile, buyer_user_id='buyer',
                    approver_user_id='manager', required_date=self.due,
                    header={'settlementTerms': '到货后付款'}, created_by_user_id='buyer')
                PurchaseOrderLine.objects.create(
                    ledger=self.ledger, order=order, line_no=1, item=self.item,
                    item_code=self.item.code, item_name=self.item.name, unit=self.item.unit,
                    quantity=10, unit_price=Decimal('12.3456'),
                    line_amount=Decimal('123.46'), created_by_user_id='buyer')
                value = self.api('get', f'purchases/{order.pk}', user='buyer')['item']
            else:
                value = self.api('post', 'purchases', self.purchase_payload(),
                                 user='buyer', status=201)['item']
            value = self.api('post', f"purchases/{value['id']}/generate-contract", {'expectedVersion': value['version']}, user='buyer')['item']
            value = self.api('post', f"purchases/{value['id']}/submit", {
                'expectedVersion': value['version'], 'contractId': value['generatedContractId']}, user='buyer')['item']
            return PurchaseOrder.objects.get(pk=value['id']), f"purchases/{value['id']}/review", {
                'expectedVersion': value['version'], 'contractId': value['generatedContractId'],
                'decision': action, 'note': '权限边界测试'}
        if kind == 'expense':
            obj = self.expense()
            if not action:
                obj.invoice_later_approved_at = timezone.now()
                obj.invoice_later_approved_by_user_id = 'manager'
                obj.save()
            payload['approved'] = action
            path = f'settlement/expenses/{obj.pk}/invoice-later-review'
        elif kind == 'invoice':
            expense = self.expense()
            obj = InputInvoice.objects.create(ledger=self.ledger, invoice_number=str(uuid4()), issuer_name='测试供应商',
                issuer_supplier=self.profile.supplier, invoice_type='增值税专用发票', invoice_date=timezone.localdate(),
                purpose='expense', total_amount='100', status='pending', created_by_user_id='buyer')
            InvoiceAllocation.objects.create(ledger=self.ledger, invoice=obj, expense=expense, amount='100',
                                             matched_by_user_id='buyer', created_by_user_id='buyer')
            attachment = Attachment.objects.create(ledger=self.ledger, storage_key=str(uuid4()), filename='隔离原件.pdf',
                size=10, sha256='0'*64, created_by_user_id='buyer')
            AttachmentLink.objects.create(ledger=self.ledger, attachment=attachment, object_type='invoice', object_id=obj.pk,
                                          created_by_user_id='buyer')
            payload['result'] = action
            path = f'settlement/invoices/{obj.pk}/review'
        else:
            obj = PaymentRequest.objects.create(ledger=self.ledger, number=str(uuid4()), kind='non_order', scenario='prepay',
                supplier_name='测试供应商', payee_name='测试收款方', bank_account='62220000', amount='100',
                requested_date=timezone.localdate(), expected_payment_date=timezone.localdate(), payment_method='银行转账',
                requester_user_id='supervisor', created_by_user_id='supervisor')
            PaymentRequestLine.objects.create(ledger=self.ledger, request=obj, line_no=1, amount='100',
                                             non_order_subject='测试服务费', created_by_user_id='supervisor')
            payload['action'] = action
            path = f'settlement/requests/{obj.pk}/transition'
        payload['expectedVersion'] = obj.row_version
        return obj, path, payload

    def fingerprint(self, obj):
        return (obj.__class__.objects.filter(pk=obj.pk).values().get(), BusinessAction.objects.count(),
                SettlementCommand.objects.count(), PurchaseReview.objects.count())

    def test_full_approval_matrix_including_returns_and_revocation_no_writes(self):
        cases = [('intake','approve'), ('intake','return'), ('purchase','approve'), ('purchase','return'),
                 ('auxiliary','approve'), ('auxiliary','return'), ('outsource','approve'), ('outsource','return'),
                 ('expense',True), ('expense',False), ('invoice','verified'), ('invoice','rejected'),
                 ('request','accept'), ('request','return')]
        for user in ['buyer', 'supervisor', 'manager']:
            for kind, action in cases:
                with self.subTest(user=user, kind=kind, action=action):
                    obj, path, payload = self.case(kind, action)
                    before = self.fingerprint(obj)
                    self.api('post', path, payload, user=user, status=403 if user == 'buyer' else 200)
                    if user == 'buyer':
                        self.assertEqual(self.fingerprint(obj), before)
                    else:
                        obj.refresh_from_db()
                        self.assertGreater(obj.row_version, before[0]['row_version'])

    def test_service_layer_denies_before_lock_or_mutation(self):
        from ..tasks.intake import review_task
        from ..purchases.contract_services import review
        from ..settlement.services import review_expense_invoice_later, review_invoice, transition_request
        for service, data in [(review_task, {}), (review, {}), (review_expense_invoice_later, {}),
                              (review_invoice, {}), (transition_request, {'action':'accept'}),
                              (transition_request, {'action':'return'})]:
            with self.subTest(service=service.__name__, data=data):
                with self.assertRaises(DomainError) as caught:
                    service(self.ctx('buyer'), None, data)
                self.assertEqual(caught.exception.status, 403)

    def test_revoked_supervisor_cannot_replay_successful_idempotent_commands(self):
        for kind, action in [('expense', True), ('invoice', 'verified'), ('request', 'accept')]:
            with self.subTest(kind=kind):
                BusinessRoleRule.objects.update_or_create(role='supervisor', scope_type='employee', target_id='supervisor',
                                                         defaults={'target_name':'supervisor'})
                obj, path, payload = self.case(kind, action)
                self.api('post', path, payload, user='supervisor')
                BusinessRoleRule.objects.filter(role='supervisor', target_id='supervisor').delete()
                BusinessRoleRule.objects.get_or_create(role='purchaser', scope_type='employee', target_id='supervisor')
                before = self.fingerprint(obj)
                self.api('post', path, payload, user='supervisor', status=403)
                self.assertEqual(self.fingerprint(obj), before)

    def test_effective_role_precedence_inheritance_exclusions_and_proxy(self):
        self.assertTrue(self.api('get', 'access/me', user='supervisor')['capabilities']['reviewIntake'])
        self.assertFalse(self.api('get', 'access/me', user='buyer')['capabilities']['canApprove'])
        BusinessRoleRule.objects.create(role='supervisor', scope_type='departmentSub', target_id='1')
        self.assertEqual(self.api('get', 'access/me', user='buyer')['roles'], ['supervisor'])
        BusinessRoleRule.objects.create(role='supervisor', scope_type='excludedEmployee', target_id='buyer')
        value = self.api('get', 'access/me', user='buyer', actor='manager')
        self.assertEqual(value['roles'], ['purchaser'])
        self.assertFalse(value['capabilities']['canApprove'])
        self.assertTrue(self.api('get', 'access/me', user='supervisor', actor='buyer')['capabilities']['canApprove'])
        self.assertTrue(self.api('get', 'access/me', user='buyer', actor='supervisor', system_admin=True)['capabilities']['canApprove'])
        self.api('get', 'settings/global', user='supervisor', status=403)
        self.assertEqual(self.api('get', 'access/me', user='manager')['roles'], ['admin'])

    def test_new_approver_requires_approval_role_historical_assignment_preserved(self):
        self.api('post', 'purchases', self.purchase_payload(approverUserId='buyer2'), user='buyer', status=400)
        value = self.api('post', 'purchases', self.purchase_payload(approverUserId='supervisor'), user='buyer', status=201)['item']
        BusinessRoleRule.objects.filter(role='supervisor', target_id='supervisor').delete()
        body = {'approverUserId': 'supervisor', 'expectedVersion': value['version'],
                'header': {'settlementTerms': '到货后付款'}}
        saved = self.api('put', f"purchases/{value['id']}/contract-draft", body, user='buyer')['item']
        self.assertEqual(saved['approverUserId'], 'supervisor')
        body['approverUserId'] = 'buyer2'; body['expectedVersion'] = saved['version']
        self.api('put', f"purchases/{value['id']}/contract-draft", body, user='buyer', status=400)

    def test_ordinary_finance_and_withdrawal_still_allowed_for_purchaser(self):
        obj, path, body = self.case('request', 'accept')
        self.api('post', path, body, user='supervisor')
        obj.refresh_from_db()
        paid = self.api('post', f'settlement/requests/{obj.pk}/transactions', {
            'operationId':str(uuid4()), 'expectedVersion':obj.row_version, 'amount':'25',
            'paymentDate':timezone.localdate().isoformat(), 'paymentMethod':'银行转账', 'bankVoucher':str(uuid4())},
            user='buyer', status=201)
        self.assertTrue(paid['ok'])
        tx = paid['item']
        self.api('post', f"settlement/transactions/{tx['id']}/correct", {
            'operationId':str(uuid4()), 'expectedVersion':tx['version'], 'replacesTransactionId':tx['id'],
            'amount':'20', 'paymentDate':timezone.localdate().isoformat(), 'paymentMethod':'银行转账',
            'bankVoucher':str(uuid4()), 'correctionReason':'采购人员更正'}, user='buyer', status=201)
        expense = self.expense()
        self.api('post', f'settlement/expenses/{expense.pk}/void', {
            'operationId':str(uuid4()), 'expectedVersion':expense.row_version, 'reason':'采购人员作废'}, user='buyer')
        obj, path, body = self.case('request', 'withdraw')
        self.api('post', path, body, user='buyer')
        obj.refresh_from_db(); self.assertEqual(obj.status, 'withdrawn')

    def test_business_roles_save_versions_and_both_roles_remain(self):
        data = self.api('get', 'access/rules')
        self.assertEqual(data['permissionsVersion'], 3)
        items = [{'role':role, 'scopeType':'employee', 'targetId':user, 'targetName':user}
                 for role, user in [('supervisor','supervisor'), ('purchaser','buyer')]]
        saved = self.api('put', 'access/rules', {'revision':data['revision'], 'orgRevision':10, 'items':items})
        self.assertEqual({row['role'] for row in saved['items']}, {'supervisor','purchaser'})
        before = list(BusinessRoleRule.objects.values())
        self.api('put', 'access/rules', {'revision':data['revision'], 'orgRevision':10, 'items':[]}, status=409)
        self.api('put', 'access/rules', {'revision':saved['revision'], 'orgRevision':9, 'items':[]}, status=409)
        self.assertEqual(list(BusinessRoleRule.objects.values()), before)

    def test_proxy_approval_uses_effective_identity_for_each_class(self):
        for kind, action in [('intake','return'), ('purchase','return'), ('expense',False),
                             ('invoice','rejected'), ('request','return')]:
            with self.subTest(kind=kind):
                obj, path, body = self.case(kind, action)
                before = self.fingerprint(obj)
                self.api('post', path, body, user='buyer', actor='manager', status=403)
                self.assertEqual(self.fingerprint(obj), before)
                self.api('post', path, body, user='supervisor', actor='buyer')
