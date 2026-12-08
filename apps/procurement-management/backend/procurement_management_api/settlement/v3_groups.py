"""Preview grouping uses formal source conditions; submission remains all-or-nothing."""
from copy import deepcopy
from ..shared.errors import require
from ..shared.services import signature, same_ledger
from ..shared.serializers import wire
from .v3_payments import source, create, money, ZERO, require_v3, source_conditions


def preview(ctx, data):
    ctx.require_business(); require_v3(data)
    groups = {}
    for request in data['requests']:
        from .payment_form import validate_form
        if request.get('paymentFormVersion'):
            require(request.get('purpose', '').strip(), '请填写付款摘要')
        validate_form(ctx, request, submitting=False)
        require(str(request['ledgerId']) == str(data['ledgerId']), '批量申请不能跨账套', code='CROSS_LEDGER')
        conditions = []
        for line in request['lines']:
            obj, _, _ = source(ctx, line, scenario='prepay' if request.get('documentType')=='prepay' else request.get('scenario'))
            if obj:
                same_ledger(obj, data['ledgerId'])
                from ..shared.services import check_version
                check_version(obj, line.get('expectedVersion'))
                conditions.append(source_conditions(obj))
        require(not conditions or all(signature(x)==signature(conditions[0]) for x in conditions), '单张付款单来源结算条件不一致，请分别制作')
        key = signature(wire([str(data['ledgerId']),request['payeeName'],request.get('bankName',''),request['bankAccount'],request.get('currency','CNY'),
            request.get('documentType','payment'),request['kind']=='reimbursement',request.get('scenario'),
            conditions[0] if conditions else {},request.get('supervisorUserId'),request.get('invoiceRequiredLater'),
            request.get('invoiceDueDate'),request.get('invoiceOwnerUserId'),request.get('invoiceLaterReason'),
            request.get('paymentFormVersion',0),request.get('suggestedCashAccountId'),
            request.get('submissionMaterials',{}),request.get('attachmentDraftId')]))
        if key not in groups:
            groups[key] = deepcopy(request)
            if conditions and request['kind'] == 'goods':
                groups[key]['settlementText'] = conditions[0]['settlementText']
        else:
            group=groups[key]; offset=len(group['lines']); group['lines'].extend(request['lines']); group['amount']=money(group['amount'])+money(request['amount'])
            group['invoiceUsages'].extend([{**x,'requestLineNo':int(x.get('requestLineNo',1))+offset} for x in request.get('invoiceUsages',[])])
    values=list(groups.values())
    payload=wire(values)
    return {'flowVersion':3,'previewToken':signature({'user':ctx.user_id,'groups':payload}), 'groups':payload}


def submit(ctx,data):
    draft=None
    if data.get('draftId'):
        from .services import draft_for
        from ..shared.services import check_version
        draft=draft_for(ctx,data['draftId'],lock=True)
        same_ledger(draft,data['ledgerId'])
        require(draft.requester_user_id==ctx.user_id and draft.status=='draft','只能提交本人的未提交草稿',status=403)
        require(data.get('draftVersion') is not None,'草稿版本缺失，请刷新后重试',status=409)
        check_version(draft,data['draftVersion'])
    result=preview(ctx,data)
    require(data.get('previewToken')==result['previewToken'], '分组或来源已变化，请重新预览分组', code='GROUP_PREVIEW_CHANGED',status=409)
    requests=[create(ctx,x) for x in result['groups']]
    if draft:
        from ..shared.services import touch
        from ..audit.services import log
        draft.status='submitted';draft.submitted_request_id=requests[0]['id']
        draft.payload={**wire(data['requests'][0]),'submittedGroups':wire(result['groups']),'submittedRequestIds':[x['id'] for x in requests]}
        touch(draft,ctx);log(ctx,draft,'payment_draft_group_submit',{'requestIds':[x['id'] for x in requests]})
    return {'requests':requests}
