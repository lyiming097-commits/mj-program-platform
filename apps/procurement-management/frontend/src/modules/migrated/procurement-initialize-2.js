// Generated initialization; source declaration order is significant.
export function initialize(ctx) {
ctx.scView = {queue:'mine',section:'orders'};
ctx.scOriginal = {nav:ctx.renderNav,chrome:ctx.updateModuleChrome,payment:ctx.renderPaymentView,invoice:ctx.renderPurchaseInvoiceView,expense:ctx.renderPurchaseExpenseView,
  application:ctx.openProcurementPaymentApplication,applicationBody:ctx.ppRenderApplication,validate:ctx.ppValidateFields,submit:ctx.fmSubmitBatch,
  invoiceEditor:ctx.fmOpenInvoiceEditor,expenseEditor:ctx.fmOpenExpenseEditor,invoiceValidate:ctx.fmValidateInvoice,history:ctx.ppOpenHistory};
ctx.ppSummary=ctx.scSummary;
ctx.paymentOrderPaidAmount=orderId=>{const row=ctx.ppAllRows().find(r=>!r.sourceKey&&r.orderId===orderId);return row?ctx.ppSummary(row).paid:0;};
ctx.paymentOrderReservedAmount=orderId=>{const row=ctx.ppAllRows().find(r=>!r.sourceKey&&r.orderId===orderId);return row?ctx.ppSummary(row).reserved:0;};
ctx.paymentOrderBalance=order=>{const row=ctx.ppAllRows().find(r=>!r.sourceKey&&r.orderId===order.id);return row?ctx.ppSummary(row).available:0;};
ctx.scOldLabel = ctx.paymentStatusLabel;
ctx.paymentStatusLabel=status=>({partial:'部分付款',withdrawn:'已撤回',returned:'财务退回',running:'待付款',pool:'待财务核对',done:'已付清'}[status]||ctx.scOldLabel(status));
ctx.scInvoiceStatusBefore = ctx.fmPaymentInvoiceStatus;
ctx.fmPaymentInvoiceStatus=function(r){
  if(r.invoiceIds?.length&&ctx.ppCents(ctx.fmSum(r.invoiceUsages||[]))>=ctx.ppCents(r.amount)&&r.invoiceIds.every(id=>ctx.fmInvoice(id)?.status==='verified'&&ctx.fmInvoiceReady(ctx.fmInvoice(id))))return '财务已核对';
  return ctx.scInvoiceStatusBefore(r);
};
ctx.fmExpenseSummary=function(expense,rowKey=''){
  const total=rowKey?ctx.fmSum((expense.allocations||[]).filter(l=>l.rowKey===rowKey)):Number(expense.amount);
  const matches=r=>r.kind==='expense'&&r.expenseId===expense.id&&(!rowKey||r.expenseRowKey===rowKey)&&r.accountSetId===expense.accountSetId;
  const requests=ctx.paymentState.requests.filter(matches),paid=ctx.fmSum(ctx.paymentState.records.filter(r=>matches(r)&&!r.void)),reserved=requests.reduce((s,r)=>s+ctx.ppCents(ctx.scReservation(r)),0)/100;
  return {total,paid,reserved,available:Math.max(0,ctx.ppCents(total)-ctx.ppCents(paid)-ctx.ppCents(reserved))/100,requests};
};
ctx.renderNav=function(){ctx.scOriginal.nav();const buttons=[...ctx.document.querySelectorAll('[data-nav]')];buttons.forEach(b=>{
  if(b.dataset.nav==='invoice'||b.dataset.nav==='expense')b.remove();
  if(b.dataset.nav==='payment'){b.classList.toggle('active',['payment','invoice','expense'].includes(ctx.activeModule));b.querySelector('span').textContent='采购结算';}
});};
ctx.updateModuleChrome=function(){ctx.scOriginal.chrome();ctx.document.body.classList.toggle('sc-settlement',['payment','invoice','expense'].includes(ctx.activeModule));if(['payment','invoice','expense'].includes(ctx.activeModule)){ctx.searchTerm='';ctx.searchInput.value='';ctx.pageTitle.textContent='采购结算';ctx.viewSubtitle.textContent='货款、发票、辅费统一跟进，采购与财务协同处理。';ctx.document.getElementById('breadcrumbTrail').textContent='采购结算 / '+({payment:'付款',invoice:'发票',expense:'辅费'}[ctx.activeModule]);}};
ctx.renderPurchaseInvoiceView=function(){ctx.scOriginal.invoice();ctx.scWrap(ctx.invoiceBoard);ctx.invoiceBoard.querySelectorAll('[data-fm-associate-invoice]').forEach(b=>b.remove());ctx.invoiceBoard.querySelectorAll('[data-fm-edit-invoice]').forEach(b=>b.textContent='查看 / 编辑关联');if(ctx.scFinance())ctx.invoiceBoard.querySelectorAll('[data-fm-invoice-row]').forEach(row=>{const id=row.dataset.fmInvoiceRow,b=ctx.document.createElement('button');b.type='button';b.className='pp-link';b.textContent='财务核验';ctx.handle(b, 'onclick', ()=>ctx.scOpenInvoiceAudit(id));row.lastElementChild.appendChild(b);});};
ctx.renderPurchaseExpenseView=function(){ctx.scOriginal.expense();ctx.scWrap(ctx.expenseBoard);ctx.expenseBoard.querySelectorAll('[data-fm-expense-row]').forEach(row=>{const expense=ctx.fmExpense(row.dataset.fmExpenseRow);row.children[1].innerHTML=`${ctx.escapeHtml(expense.payee||expense.supplier)}<small>服务商 / 开票方：${ctx.escapeHtml(expense.supplier)}</small>${expense.invoiceLater?`<small>${expense.invoiceLaterApprovedAt?'先付后票已批准':'先付后票待财务确认'} · ${ctx.escapeHtml(expense.invoiceDue||'未设置补票日')}</small>`:''}`;});};
ctx.renderPaymentView=function(){
  if(ctx.scView.role!==ctx.selectedRole){ctx.scView.role=ctx.selectedRole;ctx.scView.section=ctx.scFinance()?'requests':'orders';ctx.scView.queue='mine';}
  if(ctx.paymentState.tab==='non_order'){ctx.scOriginal.payment();ctx.scWrap(ctx.paymentBoard);return;}
  const rows=ctx.ppAllRows(),requests=ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount),unpaid=rows.reduce((s,r)=>s+ctx.ppCents(ctx.ppSummary(r).unpaid),0)/100;
  const visible=requests.filter(ctx.scQueueMatches).filter(r=>ctx.paymentFuzzyMatches([r.id,r.supplier,r.contractNumber,r.requester].join(' '),ctx.ppView.query));
  ctx.scShell(ctx.paymentBoard,`<div class="sc-metrics">${[['未付货款',ctx.ppMoney(unpaid),'含尚未到付款节点的金额'],['当前可申请',ctx.ppMoney(rows.reduce((s,r)=>s+ctx.ppCents(ctx.ppSummary(r).available),0)/100),'已扣除申请占用、退货和质保金'],['待财务处理',requests.filter(ctx.scActive).length+' 笔','受理后可分次登记实际付款'],['退款待到账',ctx.ppMoney(rows.reduce((s,r)=>s+ctx.ppCents(ctx.ppSummary(r).refund),0)/100),'退货扣减与实际到账分别跟进']].map(([label,value,hint])=>`<article><span>${label}</span><strong>${value}</strong><small>${hint}</small></article>`).join('')}</div>
    <div class="sc-toolbar"><div class="sc-switch">${[['orders','采购单台账'],['requests','申请与待办']].map(([id,label])=>`<button data-sc-section="${id}" class="${ctx.scView.section===id?'active':''}">${label}</button>`).join('')}</div><input type="search" data-sc-search placeholder="搜索采购单、供应商、申请编号" value="${ctx.escapeHtml(ctx.ppView.query)}"><button class="secondary" data-sc-independent>独立款项</button><button class="primary" data-sc-apply>申请付款</button></div>
    ${ctx.scView.section==='requests'?`<div class="sc-queues">${[['mine',ctx.scFinance()?'待核对':'我的待处理'],['due','近期到期'],['overdue','逾期未付'],['invoice','逾期待补票'],['returned','退回申请'],['all','全部申请']].map(([id,label])=>`<button data-sc-queue="${id}" class="${ctx.scView.queue===id?'active':''}">${label}</button>`).join('')}</div><div class="pp-table-scroll"><table class="pp-table sc-table"><thead><tr><th>申请 / 来源采购单</th><th>收款方 / 申请人</th><th>申请金额</th><th>已付 / 剩余</th><th>期望付款 / 补票</th><th>申请状态</th><th>操作</th></tr></thead><tbody>${visible.map(r=>`<tr><td><strong>${ctx.escapeHtml(r.id)}</strong><small>${ctx.escapeHtml(r.contractNumber||r.subject||'独立款项')} · ${r.kind==='expense'?'辅费':'货款'}</small></td><td>${ctx.escapeHtml(r.payee||r.supplier)}<small>${ctx.escapeHtml(r.requester)}</small></td><td>${ctx.ppMoney(r.amount)}</td><td>${ctx.ppMoney(ctx.scPaid(r))}<small>剩余 ${ctx.ppMoney(ctx.scRemaining(r))}</small></td><td>${ctx.escapeHtml(r.dueDate||'未设置')}<small>${ctx.escapeHtml(r.invoiceDue||'')} ${ctx.escapeHtml(ctx.fmPaymentInvoiceStatus(r))}</small></td><td>${ctx.ppBadge(ctx.paymentStatusLabel(r.status),r.status==='done'?'paid':'pending')}<small>${ctx.escapeHtml(r.returnReason||'')}</small></td><td><div class="sc-actions">${ctx.scRequestActions(r)}</div></td></tr>`).join('')||'<tr><td colspan="7" class="pp-empty">当前筛选暂无申请</td></tr>'}</tbody></table></div>`:
    `<p class="sc-caption">未付货款包含未到付款节点的余额；当前可申请按结算约定、合格入库及申请占用计算。</p><div class="pp-table-scroll"><table class="pp-table sc-table"><thead><tr><th>来源订单 / 采购单</th><th>采购内容 / 供应商</th><th>到货状态</th><th>合同金额</th><th>已付 / 申请中</th><th>未付货款</th><th>当前可申请</th><th>结算 / 异常</th><th>操作</th></tr></thead><tbody>${rows.filter(r=>ctx.ppRowMatchesQuery(r,ctx.ppView.query)).map(r=>{const s=ctx.ppSummary(r);return `<tr><td><strong>${ctx.escapeHtml(r.sourceOrderNo||r.orderId)}</strong><small>${ctx.escapeHtml(r.contractNumber)}</small></td><td><strong>${ctx.escapeHtml(r.name)}</strong><small>${ctx.escapeHtml(r.supplier)} · ${ctx.escapeHtml(r.buyer)}</small></td><td>${ctx.ppBadge(r.arrival,r.arrived?'paid':'pending')}<small>合格金额 ${ctx.ppMoney(ctx.scQualified(r))}</small></td><td>${ctx.ppMoney(r.total)}${s.adjustment?`<small>扣减 ${ctx.ppMoney(s.adjustment)}</small>`:''}</td><td>${ctx.ppMoney(s.paid)}<small>申请中 ${ctx.ppMoney(s.reserved)}</small></td><td>${ctx.ppMoney(s.unpaid)}</td><td><strong class="sc-amount">${ctx.ppMoney(s.available)}</strong>${s.retention?`<small>质保金 ${ctx.ppMoney(s.retention)}</small>`:''}</td><td>${ctx.ppBadge(s.paidFull?'已结清':'待结算',s.paidFull?'paid':'pending')}${s.refund?`<small class="sc-danger">待退款 ${ctx.ppMoney(s.refund)}</small>`:''}<small>${ctx.escapeHtml(r.settlement||'按合格入库付款')}</small></td><td><div class="sc-actions"><button data-pp-apply="${ctx.escapeHtml(r.rowKey)}">申请付款</button><button data-sc-row="${ctx.escapeHtml(r.rowKey)}">结算详情</button><button data-sc-policy="${ctx.escapeHtml(r.rowKey)}">结算约定</button></div></td></tr>`;}).join('')||'<tr><td colspan="9" class="pp-empty">暂无采购单</td></tr>'}</tbody></table></div>`}`);
  ctx.scBind(ctx.paymentBoard);ctx.handle(ctx.paymentBoard.querySelector('[data-sc-search]'), 'oninput', e=>{const caret=e.target.selectionStart;ctx.ppView.query=e.target.value;ctx.renderPaymentView();const next=ctx.paymentBoard.querySelector('[data-sc-search]');next.focus();next.setSelectionRange(caret,caret);});
  ctx.handle(ctx.paymentBoard.querySelector('[data-sc-apply]'), 'onclick', ()=>ctx.openProcurementPaymentApplication());
  ctx.handle(ctx.paymentBoard.querySelector('[data-sc-independent]'), 'onclick', ()=>{ctx.paymentState.tab='non_order';ctx.renderPaymentView();});
  ctx.paymentBoard.querySelectorAll('[data-sc-section]').forEach(b=>ctx.handle(b, 'onclick', ()=>{ctx.scView.section=b.dataset.scSection;ctx.renderPaymentView();}));
  ctx.paymentBoard.querySelectorAll('[data-sc-queue]').forEach(b=>ctx.handle(b, 'onclick', ()=>{ctx.scView.queue=b.dataset.scQueue;ctx.renderPaymentView();}));
};
ctx.openPaymentTaskModal=id=>{const request=ctx.paymentState.requests.find(r=>r.id===id);if(!request)return;if(['pool','returned','withdrawn','done'].includes(request.status))ctx.scOpenRequest(id);else ctx.scPaymentDialog(id);};
ctx.savePaymentTask=event=>{event.preventDefault();ctx.showToast('请通过采购结算登记实际付款。');};
ctx.openProcurementPaymentApplication=function(key=''){
  ctx.scOriginal.application(key);if(!ctx.ppDraft)return;const row=ctx.ppAllRows().find(r=>r.rowKey===ctx.ppDraft.rowKey);if(!row)return;
  const p=ctx.scPolicy(row),s=ctx.ppSummary(row);ctx.ppDraft.scenario=p.prepayPercent>0&&ctx.scQualified(row)===0?'prepay':'payable';ctx.ppDraft.amount=s.available.toFixed(2);if(ctx.ppDraft.account==='供应商对公账户')ctx.ppDraft.account='';ctx.ppDraft.invoiceOwner=ctx.currentActorName();ctx.ppRenderApplication();
};
ctx.ppRenderApplication=function(){ctx.scOriginal.applicationBody();const row=ctx.ppAllRows().find(r=>r.rowKey===ctx.ppDraft?.rowKey),form=ctx.document.querySelector('#purchasePaymentDialog form');if(!row||!form)return;
  const s=ctx.ppSummary(row),box=ctx.document.createElement('div');box.className='sc-alert';box.innerHTML=`<strong>未付 ${ctx.ppMoney(s.unpaid)} · 当前可申请 ${ctx.ppMoney(s.available)}</strong><small>按结算约定及合格入库金额计算，扣除已付、申请占用、退货及未到期质保金。</small><button class="pp-link" type="button" data-sc-edit-terms>查看 / 设置结算约定</button>`;form.prepend(box);ctx.handle(box.querySelector('button'), 'onclick', ()=>ctx.scOpenPolicy(row.rowKey));
  const later=form.querySelector('[name="invoiceDue"]');if(!later){const label=ctx.document.createElement('label');label.innerHTML=`预计补发票日期<input name="invoiceDue" type="date" min="${ctx.currentDateISO()}" value="${ctx.escapeHtml(ctx.ppDraft.invoiceDue||'')}">`;form.querySelector('.pp-form').appendChild(label);ctx.handle(label.querySelector('input'), 'oninput', e=>ctx.ppDraft.invoiceDue=e.target.value);}
  const label=ctx.document.createElement('label');label.innerHTML=`补票责任人<input name="invoiceOwner" value="${ctx.escapeHtml(ctx.ppDraft.invoiceOwner||ctx.currentActorName())}">`;form.querySelector('.pp-form').appendChild(label);ctx.handle(label.querySelector('input'), 'oninput', e=>ctx.ppDraft.invoiceOwner=e.target.value);
};
ctx.ppValidateFields=function(row,fields){
  if(!row.canApply)throw new Error(row.blockedReason||'采购单尚未审批。');
  if(!ctx.fmValidAmount(fields.amount)||ctx.ppCents(fields.amount)>ctx.ppCents(ctx.ppSummary(row).available))throw new Error('申请金额超过当前可申请金额，请核对合格入库、结算约定和退货扣减。');
  if(!fields.account?.trim()||fields.account==='供应商对公账户'||!fields.note?.trim())throw new Error('请填写真实收款账户和付款说明。');
  if(!ctx.fmValidDate(fields.dueDate)||fields.dueDate<ctx.currentDateISO())throw new Error('期望付款日期不能早于今天。');
  if(fields.settlement==='月结'&&(!Number.isInteger(Number(fields.monthDays))||Number(fields.monthDays)<1||Number(fields.monthDays)>365))throw new Error('月结账期须为 1 至 365 天。');
  if(!ctx.ppScenarios[fields.scenario])throw new Error('请选择有效付款类型。');
  if(fields.scenario==='prepay'&&ctx.scPolicy(row).prepayPercent<=0)throw new Error('请先设置经确认的预付比例。');
};
ctx.fmSubmitBatch=function(row,fields,validated){
  if(Number(fields.amount)>0&&!validated.goodsUsages.length&&(!ctx.fmValidDate(fields.invoiceDue)||fields.invoiceDue<ctx.currentDateISO()||!fields.invoiceOwner?.trim()))throw new Error('先付后票须填写补票日期和责任人。');
  return ctx.scOriginal.submit(row,fields,validated);
};
ctx.ppOpenHistory=ctx.scOpenRow;
ctx.fmOpenInvoiceEditor=function(options={}){
  ctx.scOriginal.invoiceEditor(options);const form=ctx.document.querySelector('#financeInvoiceEditor form');if(!form)return;
  const original=options.id?ctx.fmInvoice(options.id):null,label=ctx.document.createElement('label');label.innerHTML=`税率<select name="taxRate">${[0,1,3,6,9,13].map(v=>`<option value="${v}" ${Number(original?.taxRate||0)===v?'selected':''}>${v}%</option>`).join('')}</select><small data-sc-tax></small>`;form.querySelector('.pp-form').appendChild(label);
  const update=()=>{const total=Number(form.elements.totalAmount.value||0),base=Math.round(total/(1+Number(form.elements.taxRate.value)/100)*100)/100;label.querySelector('small').textContent=`不含税 ${ctx.ppMoney(base)} · 税额 ${ctx.ppMoney(Math.round((total-base)*100)/100)}`;};ctx.listen(form.elements.totalAmount, 'input',update);ctx.handle(form.elements.taxRate, 'onchange', update);update();
};
ctx.fmValidateInvoice=function(record,original){
  if(ctx.purchaseInvoiceRecords.some(i=>i.id!==record.id&&i.accountSetId===record.accountSetId&&i.status!=='void'&&i.invoiceNo===record.invoiceNo))throw new Error('当前帐套已登记该发票号码，请补充原记录。');
  if(![0,1,3,6,9,13].includes(Number(record.taxRate||0)))throw new Error('请选择有效税率。');
  if(original&&ctx.fmAllPayments().some(r=>r.invoiceIds?.includes(record.id))&&Number(original.taxRate||0)!==Number(record.taxRate||0))throw new Error('已用于付款的发票税率不能变更。');
  if(original&&(['supplier','invoiceNo','invoiceDate','totalAmount','taxRate','purpose'].some(k=>String(record[k]??'')!==String(original[k]??''))||JSON.stringify(record.links)!==JSON.stringify(original.links))){record.status='pending';record.verifiedAt='';record.verifiedBy='';}
  ctx.scOriginal.invoiceValidate(record,original);
};
ctx.scInvalidateBefore = ctx.fmInvalidateInvoiceReview;
ctx.fmInvalidateInvoiceReview=function(id){const invoice=ctx.fmInvoice(id);if(invoice){invoice.status='pending';invoice.verifiedAt='';invoice.verifiedBy='';}ctx.scInvalidateBefore(id);};
ctx.fmOpenExpenseEditor=function(id='',options={}){
  ctx.scOriginal.expenseEditor(id);const form=ctx.document.querySelector('#financeExpenseEditor form');if(!form)return;const expense=id?ctx.fmExpense(id):null;
  const more=ctx.document.createElement('div');more.className='pp-form';more.innerHTML=`<label>实际收款方<input name="payee" value="${ctx.escapeHtml(expense?.payee||expense?.supplier||'')}"><small>员工垫付时填写员工姓名，发票仍归服务商。</small></label><label>补票责任人<input name="invoiceOwner" value="${ctx.escapeHtml(expense?.invoiceOwner||ctx.currentActorName())}"></label><label>预计补票日期<input name="invoiceDue" type="date" min="${ctx.currentDateISO()}" value="${expense?.invoiceDue||''}"></label><label>付款资料<select name="invoiceMode"><option value="first">先票后付</option><option value="later" ${expense?.invoiceLater?'selected':''}>申请先付后票（财务确认）</option></select><input name="invoiceLater" type="checkbox" hidden ${expense?.invoiceLater?'checked':''}></label><label class="full">先付后票原因<textarea name="invoiceLaterReason">${ctx.escapeHtml(expense?.invoiceLaterReason||'')}</textarea></label>`;
  form.querySelector('.pp-form').after(more);ctx.handle(form.elements.invoiceMode, 'onchange', ()=>form.elements.invoiceLater.checked=form.elements.invoiceMode.value==='later');
  ctx.listen(form, 'submit',event=>{if(form.elements.invoiceLater.checked&&(!form.elements.invoiceLaterReason.value.trim()||!ctx.fmValidDate(form.elements.invoiceDue.value)||!form.elements.invoiceOwner.value.trim())){event.preventDefault();event.stopImmediatePropagation();ctx.fmError(form,new Error('先付后票须填写原因、补票日期及责任人。'));}},true);
  const used=expense&&ctx.fmExpenseSummary(expense).requests.some(r=>ctx.scActive(r)||ctx.scPaid(r)>0);if(used){form.elements.payee.readOnly=true;form.elements.invoiceMode.disabled=true;}
  const tools=ctx.document.createElement('div');tools.className='sc-toolbar';tools.innerHTML='<select data-sc-allocation-mode><option value="amount">按采购金额</option><option value="quantity">按采购数量</option><option value="weight">按重量</option></select><button type="button" class="secondary" data-sc-auto-allocate>分摊到已选采购单</button><small>可逐单修改，尾差自动归到最后一单。</small>';form.querySelector('[data-fm-expense-links-query]').before(tools);
  tools.querySelector('button').disabled=Boolean(used);ctx.handle(tools.querySelector('button'), 'onclick', ()=>{try{
    const selected=[...form.querySelectorAll('[data-fm-exp-link]:checked')],rows=ctx.ppAllRows(),mode=tools.querySelector('select').value,total=Number(form.elements.amount.value);if(!selected.length||!ctx.fmValidAmount(total))throw new Error('先填费用金额并勾选采购单。');
    const weights=selected.map(i=>{const r=rows.find(r=>r.rowKey===i.dataset.fmExpLink);return Number(mode==='quantity'?r.quantity:mode==='weight'?r.weight:r.total);});if(weights.some(w=>!Number.isFinite(w)||w<=0))throw new Error('所选采购单缺少有效数量或重量，请补齐后分摊，或手动填写。');
    const sum=weights.reduce((a,b)=>a+b,0),values=weights.map(w=>Math.floor(ctx.ppCents(total)*w/sum));values[values.length-1]+=ctx.ppCents(total)-values.reduce((a,b)=>a+b,0);selected.forEach((i,n)=>{const input=form.querySelector(`[data-fm-exp-amount="${CSS.escape(i.dataset.fmExpLink)}"]`);input.value=(values[n]/100).toFixed(2);input.dispatchEvent(new Event('input',{bubbles:true}));});
  }catch(e){ctx.fmError(form,e);}});
  if(options.rowKey){const checkbox=form.querySelector(`[data-fm-exp-link="${CSS.escape(options.rowKey)}"]`);if(checkbox&&!checkbox.checked){checkbox.checked=true;checkbox.dispatchEvent(new Event('change'));}}
};
ctx.scSnapshotBefore = ctx.window.mjProcurementCloseoutSnapshot;
ctx.window.mjProcurementCloseoutSnapshot=function(...args){const data=ctx.scSnapshotBefore(...args);data.payments=data.payments.filter(r=>!r.void);data.expensePayments=data.expensePayments.filter(r=>!r.void);data.requests=data.requests.map(r=>({...r,remainingAmount:ctx.scRemaining(r)}));data.expenseRequests=data.expenseRequests.map(r=>({...r,remainingAmount:ctx.scRemaining(r)}));return data;};
ctx.window.mjSettlementTaskSummary=rows=>rows.map(row=>({...ctx.ppSummary(row),sourceKey:row.sourceKey,redInvoiceDone:ctx.scAdjustments(row).every(a=>a.kind==='货款抵扣'||!!a.redInvoiceReference)}));
ctx.window.mjSettlementOpenForTask=function(orderId,kind,options={}){
  const context=ctx.closeoutFinanceContext(orderId,true,kind);if(!context.canRegister)throw new Error('无该任务的财务登记权限。');
  const contract=context.contracts.find(c=>c.key===options.key)||context.contracts.find(c=>c.approved),expense=options.expenseId?ctx.fmExpense(options.expenseId):null;
  if(kind==='invoice'){
    if(!expense&&!contract?.approved)throw new Error('请先制作采购单并完成审批。');
    ctx.fmOpenInvoiceEditor({supplier:expense?.supplier||contract.supplier,purpose:expense?'expense':'goods',expenseId:expense?.id,rowKey:expense?'':`contract:${contract.key}`,onSaved:()=>{try{ctx.scFrame().render();}catch(_){}}});
  }else ctx.fmOpenExpenseEditor(options.id||'',{rowKey:contract?`contract:${contract.key}`:`task:${orderId}`});
};
ctx.window.mjSettlement={summary:ctx.scSummary,transition:ctx.scTransition,registerPayment:ctx.scRegisterPayment,correctPayment:ctx.scCorrection,addAdjustment:ctx.scAddAdjustment,receiveRefund:ctx.scReceiveRefund,openInvoice:ctx.fmOpenInvoiceEditor,openExpense:ctx.fmOpenExpenseEditor};
ctx.scSupplierPaymentBefore = ctx.supplierRelationPaymentRows;
ctx.supplierRelationPaymentRows=function(supplier){return ctx.scSupplierPaymentBefore(supplier).filter(row=>!row.void).map(row=>{
  if(!/付款申请/.test(row.type||''))return row;
  const request=ctx.paymentState.requests.find(r=>r.id===row.id);if(!request)return row;
  return {...row,amount:ctx.scReservation(request),content:`原申请 ${ctx.ppMoney(request.amount)}；剩余占用 ${ctx.ppMoney(ctx.scReservation(request))}；${row.content||''}`};
});};
for(const record of [...ctx.paymentState.requests,...ctx.paymentState.records]){
  if(record.kind==='order'&&!record.sourceKey&&record.orderIds?.length>1&&!record.amountByOrder){record.amountByOrder=Object.fromEntries(record.orderIds.map(orderId=>[orderId,ctx.ppAllocatedAmount(record,{orderId})]));record.allocationNeedsReview=true;}
}
}
