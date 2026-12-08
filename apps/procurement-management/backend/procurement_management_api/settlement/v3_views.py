from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, HttpResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from ..access.queries import context
from ..shared.errors import require
from ..shared.serializers import record
from ..shared.services import check_version, touch
from ..shared.views import validated, item_response, page_response
from ..audit.services import log
from ..attachments.models import AttachmentLink
from . import v3_inputs as inputs
from .models import (SettlementAccount, EmployeeAdvance, SettlementReminder, SettlementJob, PurchaseExpense, InputInvoice)
from .services import execute, settlement_ledgers, request_for, invoice_for, expense_for, order_for
from . import v3_reads


class PagedView(APIView):
    def get(self, request, kind):
        return v3_reads.page(context(request),kind,request.query_params)


class PaymentParties(APIView):
    def get(self, request):
        from .payment_form import parties
        return Response(parties(context(request), request.query_params))


def invoice_options(query):
    from .services import _invoice_usage_amount
    from .read_models import files
    return [{**record(x), 'invoiceNumber': x.invoice.invoice_number, 'status': x.invoice.status,
        'availableEvidence': str(max(0, x.amount-_invoice_usage_amount(x))),
        'originalComplete': AttachmentLink.objects.filter(object_type='invoice',object_id=x.invoice_id).exists(),
        'files': files('invoice', x.invoice_id)}
        for x in query.select_related('invoice').exclude(invoice__status__in=['void','rejected'])]


class SourceDetail(APIView):
    def get(self,request,kind,pk):
        ctx=context(request);ctx.require_settlement()
        from .payment_form import source_materials
        if kind=='goods':
            order=order_for(ctx,pk)
            from .read_models import files
            from .services import policy_for,policy_result
            products = {}
            allocations = list(order.allocations.select_related('task','task_product','order_line').order_by('id'))
            from ..purchases.source_amounts import source_amounts
            from ..shared.money import money
            amounts = source_amounts(order, allocations)
            for allocation in allocations:
                if not allocation.task_product_id:
                    continue
                product = allocation.task_product
                entry = products.setdefault(str(product.pk), {'id':str(allocation.pk), 'taskProductId':str(product.pk),
                    'taskId':str(allocation.task_id), 'taskNumber':allocation.task.number, 'productName':product.item_name,
                    'itemCode':product.item_code, 'unit':product.unit, 'quantity':str(product.quantity), 'amount':money(0), 'allocationIds':[]})
                entry['amount'] += amounts[str(allocation.pk)]
                entry['allocationIds'].append(str(allocation.pk))
            from ..shared.serializers import wire
            business_name='、'.join(order.lines.order_by('line_no').values_list('item_name',flat=True)[:3])
            return item_response({'source':{**v3_reads.serialize('sources',v3_reads.orders(ctx).get(pk=pk)), 'businessName':business_name, 'files':files('purchase',pk),'contractNumber':order.contract_number,'policy':policy_result(policy_for(order))},
                'materials': source_materials(order), 'products':wire(list(products.values())),
                'invoices':invoice_options(order.invoice_allocations)})
        if kind=='expense':
            obj=expense_for(ctx,pk)
            from .read_models import files
            return item_response({'source':{**v3_reads.serialize('expenses',v3_reads.expenses(ctx).get(pk=pk)),'files':files('expense',pk)},
                'materials': source_materials(obj), 'invoices':invoice_options(obj.invoice_allocations)})
        if kind == 'reimbursement':
            obj = EmployeeAdvance.objects.filter(pk=pk, ledger_id__in=settlement_ledgers(ctx)).first()
            require(obj is not None, '垫付事实不存在或无权访问', status=404)
            from .v3_payments import advance_balance
            employee = ctx.employee(obj.employee_user_id)
            query = obj.purchase_order.invoice_allocations if obj.purchase_order_id else obj.expense.invoice_allocations
            from .v3_advances import advance_record
            return item_response({'source': {**advance_record(obj), **advance_balance(obj),
                'employeeName': employee.get('rawName') or employee.get('name'), 'payeeName': employee.get('rawName') or employee.get('name')},
                'materials': source_materials(obj), 'products': [], 'invoices': invoice_options(query)})
        require(False,'来源类型无效')


class V3Detail(APIView):
    def get(self,request,kind,pk):
        ctx=context(request);ctx.require_settlement()
        if kind=='requests':
            row=request_for(ctx,pk)
            from .queries import request_ledger_row
            result=request_ledger_row(row)
            result['approvals']=[record(x) for x in row.approvals.order_by('created_at','id')]
            result['invoiceUsages']=[record(x) for x in row.invoice_usages.select_related('invoice_allocation','invoice')]
            result['actions']={'approve':ctx.can_approve and row.supervisor_user_id==ctx.user_id and row.requester_user_id!=ctx.user_id and row.status=='supervisor',
                'withdraw':row.requester_user_id==ctx.user_id and row.status in ('supervisor','pool'),
                'accept':ctx.can_use_finance and row.status=='pool','pay':ctx.can_use_finance and row.status in ('running','partial'),
                'return':ctx.can_use_finance and row.status in ('pool','running') and not row.transactions.filter(is_void=False).exists(),
                'invoiceLater':ctx.can_use_finance and row.status=='pool' and row.invoice_required_later and not row.invoice_later_confirmed_at}
            result['progress'] = [
                {'key':'submit','name':'申请提交','done':True,'at':row.created_at.isoformat(),'userId':row.requester_user_id},
                {'key':'supervisor','name':'主管审核','done':bool(row.supervisor_approved_at),'at':row.supervisor_approved_at.isoformat() if row.supervisor_approved_at else None,'userId':row.supervisor_user_id},
                {'key':'finance','name':'财务核对／受理','done':bool(row.accepted_at),'at':row.accepted_at.isoformat() if row.accepted_at else None,'userId':row.accepted_by_user_id},
                {'key':'payment','name':'付款结果','done':row.status=='done','amount':result['paid']},
            ]
        elif kind=='expenses':
            row=expense_for(ctx,pk)
            from .queries import expense_ledger_row
            from .v3_expenses import projection
            from .expense_workspace import detail
            result=detail(ctx,row)
        elif kind=='invoices':
            row=invoice_for(ctx,pk)
            from .queries import invoice_ledger_row
            result=invoice_ledger_row(row)
            result['usedForPayment']=row.payment_usages.exclude(request__status__in=('returned','withdrawn','cancelled')).exists() or row.payment_usages.exclude(evidence_snapshot={}).exists()
            result['productLines']=[record(x) for x in row.product_lines.order_by('line_no')]
            result['actions']={'edit':ctx.can_use_business and not result['usedForPayment'] and row.status!='void',
                'associate':ctx.can_use_business and row.status!='void','review':ctx.can_use_finance and row.status!='void'}
        elif kind=='advances':
            row=EmployeeAdvance.objects.filter(pk=pk,ledger_id__in=settlement_ledgers(ctx)).first();require(row is not None,'垫付事实不存在',status=404)
            from .v3_payments import advance_balance
            from .v3_advances import advance_record
            result={**advance_record(row),**advance_balance(row)}
            employee=ctx.employee(row.employee_user_id);result['employeeName']=employee.get('rawName') or employee.get('name') or row.employee_user_id;result['payeeName']=result['employeeName']
        elif kind=='drafts':
            from .services import draft_for
            row=draft_for(ctx,pk);require(row.requester_user_id==ctx.user_id,'仅本人可读取草稿',status=403);result=record(row)
            from .read_models import files
            result['files'] = files('payment-draft', row.pk)
        else:require(False,'详情类型无效')
        result['ledgerName']=row.ledger.name
        from ..permissions import _employee_directory
        people = _employee_directory(ctx.employees)
        for key in ('requesterUserId','supervisorUserId','ownerUserId','invoiceOwnerUserId'):
            person = people.get(result.get(key), {})
            result[key.removesuffix('UserId')+'Name'] = person.get('rawName') or person.get('name') or '人员资料待核对'
        for event in result.get('approvals', []):
            person = people.get(event.get('userId'), {})
            event['userName'] = person.get('rawName') or person.get('name') or '人员资料待核对'
        result['reminders']=[record(x) for x in SettlementReminder.objects.filter(object_type={'requests':'request','expenses':'expense','invoices':'invoice'}.get(kind,''),object_id=pk).order_by('created_at','id')[:500]]
        return item_response(result)


class GroupPreview(APIView):
    def post(self,request):
        ctx=context(request);data=validated(inputs.GroupInput,request)
        from .v3_groups import preview
        with transaction.atomic(): return item_response(preview(ctx,data))


class Accounts(APIView):
    def get(self,request):
        ctx=context(request);ctx.require_settlement()
        return Response({'ok':True,'items':[record(x) for x in SettlementAccount.objects.filter(Q(ledger__isnull=True)|Q(ledger_id__in=settlement_ledgers(ctx))).order_by('kind','code')]})
    def post(self,request):
        ctx=context(request);require(ctx.can_manage_settings,'需要应用管理员权限',status=403)
        data=validated(inputs.AccountInput,request)
        def save():
            row=SettlementAccount.objects.select_for_update().filter(code=data['code']).first()
            if row:
                require(row.ledger_id is None or str(row.ledger_id)==str(data['ledgerId']),'科目或银行属于其他账套')
                check_version(row,data['expectedVersion'])
            else:
                row=SettlementAccount(code=data['code'],ledger_id=data['ledgerId'],created_by_user_id=ctx.user_id)
            for key in ('name','kind','enabled','details'):setattr(row,key,data[key])
            touch(row,ctx);log(ctx,row,'settlement_account_save');return record(row)
        return item_response(execute(ctx,data['ledgerId'],data['operationId'],data,save))


class ExpenseRules(APIView):
    def get(self, request):
        ctx = context(request); ctx.require_settlement()
        from .models import ExpenseCostRule
        return Response({'ok': True, 'items': [record(x) for x in ExpenseCostRule.objects.order_by('category')]})

    def post(self, request):
        ctx = context(request); require(ctx.can_manage_settings, '需要应用管理员权限', status=403)
        data = validated(inputs.ExpenseRuleInput, request)
        def save():
            from .models import ExpenseCostRule
            from .v3_invoices import identity_lock
            from ..settings.policy import option_value
            category = option_value(data['ledgerId'], 'options.purchaseExpenseCategories', data['category'], allow_blank=False)
            identity_lock('expense-cost-rule', category)
            row = ExpenseCostRule.objects.select_for_update().filter(category=category).first()
            if row:
                check_version(row, data['expectedVersion'])
            else:
                row = ExpenseCostRule(category=category, created_by_user_id=ctx.user_id)
            row.method = data['method']; row.enabled = data['enabled']; touch(row, ctx)
            log(ctx, row, 'expense_cost_rule_save')
            return record(row)
        return item_response(execute(ctx, data['ledgerId'], data['operationId'], data, save))


class Advances(APIView):
    def get(self,request):
        return v3_reads.page(context(request),'advances',request.query_params)
    def post(self,request):
        ctx=context(request)
        if request.content_type.split(';')[0]=='multipart/form-data':
            from .v3_advances import parse_upload, create_uploaded
            data,files=parse_upload(request)
            return item_response(create_uploaded(ctx,data,files),status=201)
        data=validated(inputs.AdvanceInput,request)
        from .v3_payments import register_advance
        return item_response(execute(ctx,data['ledgerId'],data['operationId'],data,lambda:register_advance(ctx,data)),status=201)


class Beneficiaries(APIView):
    def post(self,request,pk):
        ctx=context(request);data=validated(inputs.BenefitInput,request);row=expense_for(ctx,pk)
        from .v3_expenses import save_beneficiaries
        return item_response(execute(ctx,row.ledger_id,data['operationId'],data,lambda:save_beneficiaries(ctx,expense_for(ctx,pk,lock=True),data)))


class ProductCosts(APIView):
    def get(self,request,pk):
        ctx=context(request);ctx.require_settlement();row=expense_for(ctx,pk)
        from .v3_expenses import projection
        return item_response(projection(row))
    def post(self,request,pk):
        ctx=context(request);data=validated(inputs.CostInput,request);row=expense_for(ctx,pk)
        from .v3_expenses import calculate,confirm
        if data['preview']:
            ctx.require_business()
            check_version(row,data['expectedVersion'])
            return item_response({'items':calculate(row,data)})
        return item_response(execute(ctx,row.ledger_id,data['operationId'],data,lambda:confirm(ctx,expense_for(ctx,pk,lock=True),data)))


class ProductCandidates(APIView):
    def get(self,request):
        ctx=context(request);ctx.require_settlement()
        from ..tasks.models import TaskProduct
        from ..access.permissions import visible_tasks
        query=TaskProduct.objects.filter(ledger_id__in=settlement_ledgers(ctx)).select_related('task')
        if not ctx.can_use_finance:
            query=query.filter(task__in=visible_tasks(ctx))
        if request.query_params.get('ledgerId'):query=query.filter(ledger_id=request.query_params['ledgerId'])
        text=request.query_params.get('search','')
        if text:query=query.filter(Q(item_name__icontains=text)|Q(item_code__icontains=text)|Q(task__number__icontains=text))
        return page_response(request,query.order_by('item_code','id'),lambda x:{key:value for key,value in {**record(x),'taskNumber':x.task.number}.items() if key in ('id','ledgerId','taskId','taskNumber','itemCode','itemName','specification','unit','quantity','version')})


class InvoiceCandidates(APIView):
    def get(self,request,pk):
        ctx=context(request);ctx.require_settlement();row=invoice_for(ctx,pk)
        from .v3_invoices import matching_candidates
        return Response({'ok':True,'items':matching_candidates(ctx,row,request.query_params.get('search',''))})


class Reminders(APIView):
    def get(self,request):
        ctx=context(request);ctx.require_settlement()
        query=SettlementReminder.objects.filter(ledger_id__in=settlement_ledgers(ctx))
        if request.query_params.get('objectId'):query=query.filter(object_id=request.query_params['objectId'])
        return page_response(request,query)
    def post(self,request):
        ctx=context(request);ctx.require_settlement();data=validated(inputs.ReminderInput,request)
        row={'request':request_for,'invoice':invoice_for,'expense':expense_for}[data['objectType']](ctx,data['objectId'])
        require(str(row.ledger_id)==str(data['ledgerId']),'催办对象账套不一致')
        ctx.employee(data['recipientUserId'])
        def save():
            check_version(row,data['expectedVersion'])
            event=SettlementReminder.objects.create(ledger_id=row.ledger_id,object_type=data['objectType'],object_id=row.pk,recipient_user_id=data['recipientUserId'],content=data['content'],created_by_user_id=ctx.user_id)
            log(ctx,row,'settlement_reminder',data);return record(event)
        return item_response(execute(ctx,row.ledger_id,data['operationId'],data,save),status=201)


class Recognition(APIView):
    def post(self,request,pk):
        ctx=context(request);ctx.require_business();data=validated(inputs.RecognitionInput,request);row=invoice_for(ctx,pk)
        from .v3_jobs import enqueue_recognition
        return item_response(execute(ctx,row.ledger_id,data['operationId'],data,lambda:enqueue_recognition(ctx,invoice_for(ctx,pk,lock=True),data)),status=202)


class RecognitionUpload(APIView):
    def post(self,request):
        ctx=context(request);ctx.require_business();data=validated(inputs.RecognitionUploadInput,request)
        from ..attachments.storage import store_file, cleanup_files
        import hashlib
        file=data['file'];digest=hashlib.sha256()
        from django.conf import settings
        require(0<file.size<=settings.PROCUREMENT_ATTACHMENT_MAX_BYTES,'原件为空或超过容量限制')
        require(file.name.lower().endswith(('.pdf','.xml','.png','.jpg','.jpeg')), '请选择 PDF、XML、PNG 或 JPG 原件')
        for chunk in file.chunks():digest.update(chunk)
        file.seek(0);paths=[]
        def create():
            from .v3_invoices import identity_lock
            identity_lock('invoice-original', digest.hexdigest())
            duplicate=AttachmentLink.objects.filter(object_type='invoice',attachment__sha256=digest.hexdigest())
            require(not InputInvoice.objects.filter(pk__in=duplicate.values('object_id')).exclude(status='void').exists(),'发票原件已归档',code='DUPLICATE_INVOICE_ORIGINAL',status=409)
            row=SettlementJob.objects.create(ledger_id=data['ledgerId'],kind='recognition',requester_user_id=ctx.user_id,created_by_user_id=ctx.user_id)
            attachment=store_file(ctx,row,'settlement-job',file,paths)
            row.payload={'attachmentId':str(attachment.pk),'storageKey':attachment.storage_key,'filename':attachment.filename};row.save(update_fields=['payload'])
            log(ctx,row,'stage_invoice_original',{'sha256':attachment.sha256});return record(row)
        try:
            return item_response(execute(ctx,data['ledgerId'],data['operationId'],{'sha256':digest.hexdigest(),'filename':file.name,'flowVersion':data.get('flowVersion')},create),status=202)
        except BaseException:
            cleanup_files(paths);raise


class InvoiceAssociations(APIView):
    def put(self,request,pk):
        ctx=context(request);ctx.require_business();data=validated(inputs.AssociationInput,request);row=invoice_for(ctx,pk)
        from .v3_invoices import reconcile
        def save():
            obj=invoice_for(ctx,pk,lock=True);check_version(obj,data['expectedVersion'])
            require(obj.status!='void' and obj.face_status=='valid' and obj.currency=='CNY','仅有效人民币票据可关联结算')
            reconcile(ctx,obj,data['items']);return record(obj)
        return item_response(execute(ctx,row.ledger_id,data['operationId'],data,save))


class InvoiceSubmit(APIView):
    def post(self,request,pk):
        ctx=context(request);data=validated(inputs.SettlementCommandSerializer,request);row=invoice_for(ctx,pk)
        from .v3_invoices import submit_review
        return item_response(execute(ctx,row.ledger_id,data['operationId'],data,lambda:submit_review(ctx,invoice_for(ctx,pk,lock=True),data)))


class PaymentTicket(APIView):
    def get(self,request,pk):
        ctx=context(request);ctx.require_settlement();row=request_for(ctx,pk)
        from .v3_print import payment_html
        return HttpResponse('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>付款单</title><style>body{font:14px system-ui;padding:24px;color:#172334}table{width:100%;border-collapse:collapse}td,th{border:1px solid #64748b;padding:6px}h1{text-align:center}article{max-width:1200px;margin:auto}@media print{@page{size:A4 landscape;margin:10mm}body{padding:0}}</style>'+payment_html(ctx,row,display_decimals=True)+'</html>',content_type='text/html; charset=utf-8')


class Exports(APIView):
    def post(self,request):
        ctx=context(request);ctx.require_settlement();data=validated(inputs.ExportInput,request)
        if data['kind']=='handoff':ctx.require_finance()
        ledger_id=data.get('ledgerId') or settlement_ledgers(ctx).order_by('pk').values_list('pk',flat=True).first()
        require(ledger_id,'没有可导出的启用账套')
        def create():
            row=SettlementJob.objects.create(ledger_id=ledger_id,kind=data['kind'],requester_user_id=ctx.user_id,payload={'view':data['view'],'filters':{**data['filters'],'ledgerId':str(data['ledgerId']) if data.get('ledgerId') else ''},'_systemAdmin':ctx.is_system_admin},created_by_user_id=ctx.user_id)
            log(ctx,row,'request_settlement_export',data);return record(row)
        return item_response(execute(ctx,ledger_id,data['operationId'],data,create),status=202)


class JobDetail(APIView):
    def get(self,request,pk):
        ctx=context(request);ctx.require_settlement()
        row=SettlementJob.objects.filter(pk=pk,ledger_id__in=settlement_ledgers(ctx)).first()
        require(row and (row.requester_user_id==ctx.user_id or ctx.can_use_finance),'任务不存在或无权访问',status=404)
        if row.kind=='handoff':ctx.require_finance()
        if request.query_params.get('download')=='1':
            require(row.status=='done' and row.result.get('storageKey'),'文件尚未生成')
            from .v3_jobs import output_path
            path=output_path(row.result['storageKey'])
            require(path.is_file(),'文件不存在',status=404)
            return FileResponse(path.open('rb'),as_attachment=True,filename=row.result['filename'])
        result=record(row);result['result']={k:v for k,v in row.result.items() if k!='storageKey'}
        result['payload'] = {key: value for key, value in row.payload.items() if key not in ('storageKey', '_systemAdmin')}
        return item_response(result)


class TermsSuggestions(APIView):
    def get(self,request,pk):
        ctx=context(request);ctx.require_settlement();row=order_for(ctx,pk)
        from .v3_terms import suggest
        from .terms import effective_terms
        terms = effective_terms(row)
        return item_response({**suggest(terms['effectiveSettlementText']), **terms})


class ExpenseBusinessProducts(APIView):
    def get(self, request):
        from .expense_workspace import candidates
        return Response(candidates(context(request), request.query_params))
