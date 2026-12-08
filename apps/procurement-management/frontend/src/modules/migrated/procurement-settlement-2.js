// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.scReturnCandidates = function scReturnCandidates(row){try{return ctx.scFrame().mjSettlementReturns?.(row.sourceKey)||[];}catch(_){return [];}};

ctx.scAddAdjustment = function scAddAdjustment(rowKey,fields){
  const row=ctx.ppAllRows().find(r=>r.rowKey===rowKey);ctx.scAssertWrite(row);
  if(!ctx.scFinance()||!ctx.fmValidAmount(fields.amount)||!fields.reason?.trim()||!fields.reference?.trim())throw new Error('财务须填写调整金额、依据编号及原因。');
  if(ctx.scStore().adjustments.some(a=>a.accountSetId===row.accountSetId&&a.reference===fields.reference.trim()))throw new Error('该退款或抵扣依据已登记，不能重复扣减。');
  if(ctx.ppCents(fields.amount)+ctx.ppCents(ctx.fmSum(ctx.scAdjustments(row)))>ctx.ppCents(row.total))throw new Error('累计调整不能超过采购金额。');
  const r={id:ctx.fmId('MJ-JSTZ',ctx.scStore().adjustments),rowKey,accountSetId:row.accountSetId,supplier:row.supplier,amount:Number(fields.amount),
    kind:fields.kind,reference:fields.reference.trim(),reason:fields.reason.trim(),status:'confirmed',at:ctx.currentTimeText(),by:ctx.currentActorName(),redInvoiceDue:fields.redInvoiceDue||'',redInvoiceReference:''};
  if(r.kind==='退货扣减'&&!ctx.scReturnCandidates(row).some(x=>x.id===r.reference))throw new Error('请从已确认的退货退款结果选择依据。');
  if(r.kind==='货款抵扣'){
    const receipts=ctx.supplierAgreementStore().agreements.filter(a=>a.accountSetId===row.accountSetId&&a.supplier===row.supplier).flatMap(a=>a.receipts||[]);
    const receipt=receipts.find(x=>x.id===r.reference&&x.method==='货款抵扣');if(!receipt||ctx.ppCents(receipt.amount)!==ctx.ppCents(r.amount))throw new Error('请选择供应商往来中已登记的抵扣凭据，金额须一致。');
  }
  ctx.scStore().adjustments.push(r);ctx.scSave();return r;
};

ctx.scReceiveRefund = function scReceiveRefund(rowKey,fields){
  const row=ctx.ppAllRows().find(r=>r.rowKey===rowKey);ctx.scAssertWrite(row);
  if(!ctx.scFinance()||!ctx.fmValidAmount(fields.amount)||ctx.ppCents(fields.amount)>ctx.ppCents(ctx.ppSummary(row).refund)||!ctx.fmValidDate(fields.date)||fields.date>ctx.currentDateISO()||!fields.reference?.trim())throw new Error('退款到账金额须在应收余额内，并填写日期和银行凭证。');
  if(ctx.scStore().refunds.some(r=>r.accountSetId===row.accountSetId&&r.reference===fields.reference.trim()))throw new Error('该退款银行凭证已登记。');
  ctx.scStore().refunds.push({id:ctx.fmId('MJ-TK',ctx.scStore().refunds),rowKey,accountSetId:row.accountSetId,amount:Number(fields.amount),date:fields.date,reference:fields.reference.trim(),by:ctx.currentActorName()});ctx.scSave();
};

ctx.scShell = function scShell(board,content){
  board.innerHTML=`<div class="sc-workspace"><div class="sc-heading"><div><strong>采购结算</strong><p>按采购单跟进货款、发票和辅费，处理记录统一留存。</p></div><span>${ctx.escapeHtml(ctx.accountLabelById(ctx.selectedAccountSet))} · ${ctx.scFinance()?'财务工作台':'采购工作台'}</span></div><nav class="sc-tabs" role="tablist" aria-label="采购结算">${[['payment','付款'],['invoice','发票'],['expense','辅费']].map(([id,label])=>`<button type="button" role="tab" aria-selected="${ctx.activeModule===id}" data-sc-tab="${id}" class="${ctx.activeModule===id?'active':''}">${label}</button>`).join('')}</nav><div class="sc-content">${content}</div></div>`;
  board.querySelectorAll('[data-sc-tab]').forEach(b=>ctx.handle(b, 'onclick', ()=>{ctx.activeModule=b.dataset.scTab;ctx.render();}));
};

ctx.scWrap = function scWrap(board){
  const nodes=[...board.childNodes];ctx.scShell(board,'');const content=board.querySelector('.sc-content');nodes.forEach(n=>content.appendChild(n));
};

ctx.scQueueMatches = function scQueueMatches(r){
  if(ctx.scView.queue==='all')return true;
  if(ctx.scView.queue==='mine')return ctx.scFinance()?r.status==='pool':ctx.scOwn(r)&&ctx.scActive(r);
  if(ctx.scView.queue==='due')return ctx.scActive(r)&&r.dueDate>=ctx.currentDateISO()&&r.dueDate<=new Date(Date.now()+3*86400000).toISOString().slice(0,10);
  if(ctx.scView.queue==='overdue')return ctx.scActive(r)&&r.dueDate<ctx.currentDateISO();
  if(ctx.scView.queue==='invoice')return !['withdrawn','returned'].includes(r.status)&&r.invoiceDue<ctx.currentDateISO()&&ctx.fmPaymentInvoiceStatus(r)!=='财务已核对';
  if(ctx.scView.queue==='returned')return r.status==='returned';return true;
};

ctx.scRequestActions = function scRequestActions(r){return `${r.status==='pool'&&ctx.scOwn(r)?`<button data-sc-withdraw="${ctx.escapeHtml(r.id)}">撤回申请</button>`:''}${ctx.scFinance()&&r.status==='pool'?`<button data-sc-accept="${ctx.escapeHtml(r.id)}">核对 / 受理</button>`:''}${ctx.scFinance()&&ctx.scActive(r)&&!ctx.scPaid(r)?`<button data-sc-return="${ctx.escapeHtml(r.id)}">退回</button>`:''}${ctx.scFinance()&&['running','partial'].includes(r.status)?`<button data-sc-pay="${ctx.escapeHtml(r.id)}">登记付款</button>`:''}${['returned','withdrawn'].includes(r.status)&&ctx.scOwn(r)?`<button data-sc-resubmit="${ctx.escapeHtml(r.id)}">修改重提</button>`:''}<button data-sc-request="${ctx.escapeHtml(r.id)}">处理记录</button>`;};

ctx.scBind = function scBind(root){
  const bind=(attr,fn)=>root.querySelectorAll(`[${attr}]`).forEach(b=>ctx.handle(b, 'onclick', ()=>{try{fn(b.getAttribute(attr));}catch(e){ctx.showToast(e.message);}}));
  bind('data-pp-apply',ctx.openProcurementPaymentApplication);bind('data-sc-row',ctx.scOpenRow);bind('data-sc-policy',ctx.scOpenPolicy);bind('data-sc-request',ctx.scOpenRequest);
  bind('data-sc-withdraw',id=>ctx.scReason('撤回付款申请','撤回后释放申请金额，记录保留。',reason=>{ctx.scTransition(id,'withdraw',reason);ctx.renderPaymentView();}));
  bind('data-sc-return',id=>ctx.scReason('退回付款申请','填写需要申请人补充或修正的内容。',reason=>{ctx.scTransition(id,'return',reason);ctx.renderPaymentView();}));
  bind('data-sc-accept',id=>ctx.scOpenRequest(id));
  bind('data-sc-pay',ctx.openPaymentTaskModal);bind('data-sc-resubmit',ctx.scResubmit);
};

ctx.scReason = function scReason(title,hint,save){const d=ctx.fmDialog('scReason',title,hint);d.querySelector('.pp-dialog-body').innerHTML='<form><label class="sc-label">处理原因<textarea name="reason" required rows="3"></textarea></label><p class="pp-error" hidden></p><footer class="pp-dialog-foot"><button class="primary">确认并保存</button></footer></form>';const f=d.querySelector('form');ctx.handle(f, 'onsubmit', e=>{e.preventDefault();try{if(!f.elements.reason.value.trim())throw new Error('请填写处理原因。');save(f.elements.reason.value.trim());d.close();}catch(err){ctx.fmError(f,err);}});d.showModal();};

ctx.scOpenRequest = function scOpenRequest(id){
  const r=ctx.paymentState.requests.find(r=>r.id===id);if(!r||!ctx.purchaseRecordInCurrentAccount(r))return;
  const d=ctx.fmDialog('scRequestDetail','付款申请详情',`${r.id} · ${r.supplier}`),row=ctx.scRequestRow(r);
  d.querySelector('.pp-dialog-body').innerHTML=`<div class="pp-facts">${[['申请金额',r.amount],['已付金额',ctx.scPaid(r)],['剩余金额',ctx.scRemaining(r)]].map(([l,a])=>`<div><small>${l}</small><strong>${ctx.ppMoney(a)}</strong></div>`).join('')}</div><p>${ctx.ppBadge(ctx.paymentStatusLabel(r.status))} ${ctx.escapeHtml(r.note||'')}</p><p>收款方：${ctx.escapeHtml(r.payee||r.supplier)} · 账户：${ctx.escapeHtml(r.account)}<br>发票：${ctx.escapeHtml(ctx.fmPaymentInvoiceStatus(r))} · 补票责任人：${ctx.escapeHtml(r.invoiceOwner||r.requester||'')} ${ctx.escapeHtml(r.invoiceDue||'')}</p>
    ${r.allocationNeedsReview?`<div class="sc-alert">历史多单金额为迁移估算，请财务核实后填写逐单金额。<form data-sc-allocation>${(r.orderIds||[]).map(id=>`<label class="sc-label">${ctx.escapeHtml(id)}<input type="number" min="0" step="0.01" data-sc-order="${ctx.escapeHtml(id)}" value="${r.amountByOrder?.[id]||0}"></label>`).join('')}<p class="pp-error" hidden></p><button class="primary">确认逐单金额</button></form></div>`:''}
    <div class="sc-actions">${ctx.scRequestActions(r)}${row?`<button data-sc-invoice>提供 / 补发票</button>`:''}${ctx.scFinance()&&r.status==='pool'?'<button class="primary" data-sc-confirm-accept>确认受理</button>':''}</div>
    <h4>关联发票</h4>${(r.invoiceIds||[]).map(id=>{const i=ctx.fmInvoice(id);return i?`<p>${ctx.escapeHtml(i.invoiceNo)} · ${ctx.ppMoney(i.totalAmount)} · ${ctx.escapeHtml(ctx.fmInvoiceAudit(i))} <button class="pp-link" data-sc-invoice-open="${ctx.escapeHtml(id)}">查看原件 / 核验</button></p>`:'';}).join('')||'<p>暂无发票；先付后票须跟进约定补票日期。</p>'}
    <h4>实际付款流水</h4>${ctx.paymentState.records.filter(t=>(t.requestId||t.id)===r.id).map(t=>`<div class="sc-log">${ctx.escapeHtml(t.paymentDate)} · ${ctx.ppMoney(t.amount)} · ${ctx.escapeHtml(t.voucher)} ${t.void?ctx.ppBadge('已更正'):ctx.scFinance()?`<button class="pp-link" data-sc-correct="${ctx.escapeHtml(t.id)}">更正记录</button>`:''}</div>`).join('')||'<p>尚未登记实际付款。</p>'}<h4>处理历史</h4>${(r.history||[]).map(h=>`<div class="sc-log"><strong>${ctx.escapeHtml(h.action)}</strong> · ${ctx.escapeHtml(h.at)} · ${ctx.escapeHtml(h.by)}<small>${ctx.escapeHtml(h.note)}</small></div>`).join('')||'<p>历史申请，暂无处理记录。</p>'}`;
  ctx.scBind(d);if(ctx.scFinance()&&r.kind==='expense'&&r.invoiceRequiredLater){const expense=ctx.fmExpense(r.expenseId),b=ctx.document.createElement('button');b.type='button';b.className='secondary';b.textContent=expense?.invoiceLaterApprovedAt?'先付后票已批准':'批准先付后票';b.disabled=!!expense?.invoiceLaterApprovedAt;ctx.handle(b, 'onclick', ()=>ctx.scReason('批准辅费先付后票',`${expense?.invoiceLaterReason||'待补充申请原因'}；责任人 ${r.invoiceOwner||'未填写'}，补票日 ${r.invoiceDue||'未填写'}`,reason=>{ctx.scAssertWrite(r);if(!ctx.scFinance()||!expense?.invoiceLater||!expense.invoiceLaterReason||!ctx.fmValidDate(r.invoiceDue)||!r.invoiceOwner)throw new Error('请先退回，补齐先付后票原因、责任人和补票日期。');expense.invoiceLaterApprovedAt=ctx.currentTimeText();expense.invoiceLaterApprovedBy=ctx.currentActorName();expense.invoiceLaterApprovalNote=reason;ctx.scLog(r,'批准先付后票',reason);ctx.scSave();ctx.scOpenRequest(id);}));d.querySelector('.sc-actions').appendChild(b);}
  ctx.listen(d.querySelector('[data-sc-confirm-accept]'), 'click',()=>{try{ctx.scTransition(id,'accept');d.close();ctx.renderPaymentView();ctx.showToast('已受理，可分次登记付款。');}catch(e){ctx.showToast(e.message);}});
  ctx.listen(d.querySelector('[data-sc-invoice]'), 'click',()=>ctx.ppOpenInvoice(row.rowKey,r.id));
  d.querySelectorAll('[data-sc-invoice-open]').forEach(b=>ctx.handle(b, 'onclick', ()=>ctx.scOpenInvoiceAudit(b.dataset.scInvoiceOpen)));
  d.querySelectorAll('[data-sc-correct]').forEach(b=>ctx.handle(b, 'onclick', ()=>ctx.scPaymentDialog(r.id,b.dataset.scCorrect)));
  const alloc=d.querySelector('[data-sc-allocation]');if(alloc)ctx.handle(alloc, 'onsubmit', e=>{e.preventDefault();try{if(!ctx.scFinance())throw new Error('须由财务确认。');ctx.scAssertWrite(r);const map=Object.fromEntries([...alloc.querySelectorAll('[data-sc-order]')].map(i=>[i.dataset.scOrder,Number(i.value)]));if(Object.values(map).some(a=>!Number.isFinite(a)||a<0||Math.abs(a*100-ctx.ppCents(a))>1e-6)||Object.values(map).reduce((s,a)=>s+ctx.ppCents(a),0)!==ctx.ppCents(r.amount))throw new Error('逐单金额须有效且合计等于申请金额。');r.amountByOrder=map;r.allocationNeedsReview=false;ctx.scLog(r,'确认历史分摊','已核实逐单金额');ctx.scSave();ctx.scOpenRequest(id);}catch(err){ctx.fmError(alloc,err);}});
  if(!d.open)d.showModal();
};

ctx.scOpenInvoiceAudit = function scOpenInvoiceAudit(id){
  const invoice=ctx.fmInvoice(id);if(!invoice||!ctx.purchaseInvoiceRecordInCurrentAccount(invoice))return;
  const d=ctx.fmDialog('scInvoiceAudit','核对发票',`${invoice.invoiceNo} · ${invoice.supplier}`);d.querySelector('.pp-dialog-body').innerHTML=`<p>价税合计 ${ctx.ppMoney(invoice.totalAmount)} · ${ctx.escapeHtml(ctx.fmInvoiceAudit(invoice))}</p><div data-sc-original></div>${ctx.scFinance()?'<form><label class="sc-label">退回原因<textarea name="reason" rows="2"></textarea></label><p class="pp-error" hidden></p><footer class="pp-dialog-foot"><button type="button" class="secondary" data-sc-reject>退回补充</button><button class="primary">核验通过</button></footer></form>':''}`;ctx.fmRenderInvoiceSource(d.querySelector('[data-sc-original]'),invoice.originalFiles||[]);
  const f=d.querySelector('form');function audit(verified){try{ctx.scAssertWrite(invoice);if(!ctx.scFinance())throw new Error('仅财务可核验。');if(verified&&!ctx.fmInvoiceReady(invoice))throw new Error('发票资料或原件不完整。');if(!verified&&!f.elements.reason.value.trim())throw new Error('请填写退回原因。');invoice.status=verified?'verified':'rejected';invoice.reviewNote=f.elements.reason.value.trim();invoice.verifiedBy=ctx.currentActorName();invoice.verifiedAt=ctx.currentTimeText();ctx.paymentState.requests.filter(r=>r.invoiceIds?.includes(id)).forEach(r=>{r.invoiceReview=verified&&(r.invoiceIds||[]).every(id=>ctx.fmInvoice(id)?.status==='verified')?'verified':verified?'pending':'returned';ctx.scLog(r,'发票核验',invoice.reviewNote||'核验通过');});ctx.scSave();d.close();ctx.render();}catch(e){ctx.fmError(f,e);}}if(f){ctx.handle(f, 'onsubmit', e=>{e.preventDefault();audit(true);});ctx.handle(f.querySelector('[data-sc-reject]'), 'onclick', ()=>audit(false));}d.showModal();
};

ctx.scPaymentDialog = function scPaymentDialog(id,correction=''){
  const r=ctx.paymentState.requests.find(x=>x.id===id);if(!r)return;const prior=ctx.paymentState.records.find(t=>t.id===correction),d=ctx.fmDialog('scActualPayment',prior?'更正付款流水':'登记实际付款',`${r.id} · 剩余 ${ctx.ppMoney(ctx.scRemaining(r))}`);
  d.querySelector('.pp-dialog-body').innerHTML=`<form><div class="pp-form"><label>本次实际金额 *<input name="amount" type="number" min="0.01" step="0.01" required value="${prior?.amount||ctx.scRemaining(r)}"></label><label>付款日期 *<input name="date" type="date" max="${ctx.currentDateISO()}" required value="${prior?.paymentDate||ctx.currentDateISO()}"></label><label class="full">银行凭证号 *<input name="voucher" required value="${ctx.escapeHtml(prior?.voucher||'')}"></label><label class="full">${prior?'更正原因 *':'付款说明'}<textarea name="reason" ${prior?'required':''}></textarea></label></div><p class="sc-caption">${prior?'原记录会保留并标记已更正。':'可分次登记，每次只冲减实际付款金额。'} 收款账户：${ctx.escapeHtml(r.account)}</p><p class="pp-error" hidden></p><footer class="pp-dialog-foot"><button class="primary">保存付款记录</button></footer></form>`;
  const f=d.querySelector('form');ctx.handle(f, 'onsubmit', e=>{e.preventDefault();try{const fields=Object.fromEntries(new FormData(f));if(prior)ctx.scCorrection(correction,fields);else ctx.scRegisterPayment(id,fields);d.close();ctx.document.getElementById('scRequestDetail')?.close();ctx.render();ctx.showToast('付款记录已保存。');}catch(err){ctx.fmError(f,err);}});d.showModal();
};

ctx.scResubmit = function scResubmit(id){const r=ctx.paymentState.requests.find(x=>x.id===id);if(!r||!ctx.scOwn(r)||!['withdrawn','returned'].includes(r.status))return;const row=ctx.scRequestRow(r);if(!row)return;ctx.openProcurementPaymentApplication(row.rowKey);ctx.ppDraft.resubmissionOf=id;ctx.ppDraft.amount=Math.min(Number(r.amount),ctx.ppSummary(row).available).toFixed(2);ctx.ppDraft.note=r.note||'';ctx.ppDraft.account=r.account||'';ctx.ppDraft.bank=r.bank||'';ctx.ppDraft.invoiceIds=r.invoiceIds||[];if(r.kind==='expense'){ctx.ppDraft.amount='0';const expense=ctx.fmExpense(r.expenseId);if(expense)ctx.ppDraft.expenseDrafts[expense.id]={amount:Math.min(Number(r.amount),ctx.fmExpenseSummary(expense,row.rowKey).available),account:r.account,bank:r.bank,settlement:r.settlement,paymentMethod:r.paymentMethod,invoiceIds:r.invoiceIds||[]};}ctx.ppRenderApplication();};

ctx.scFinalizeBatch = function scFinalizeBatch(requests,fields){requests.forEach(r=>{
    r.invoiceOwner=r.invoiceOwner||fields.invoiceOwner||ctx.currentActorName();r.invoiceDue=r.invoiceDue||fields.invoiceDue;r.resubmissionOf=fields.resubmissionOf||'';
    if(r.kind==='expense'){const expense=ctx.fmExpense(r.expenseId);r.payee=expense.payee||expense.supplier;r.invoiceRequiredLater=!r.invoiceIds?.length;}
    ctx.scLog(r,'提交申请',r.resubmissionOf?`由 ${r.resubmissionOf} 修改重提`:'申请已提交，等待财务核对');
  });};

ctx.scOpenPolicy = function scOpenPolicy(key){
  const row=ctx.ppAllRows().find(r=>r.rowKey===key);if(!row)return;const p=ctx.scPolicy(row),d=ctx.fmDialog('scPolicy','结算约定',`${row.contractNumber} · ${row.settlement||'按合格入库付款'}`);
  d.querySelector('.pp-dialog-body').innerHTML=`<form><div class="pp-form"><label>付款依据<select name="basis"><option value="accepted" ${p.basis==='accepted'?'selected':''}>合格入库金额</option><option value="contract" ${p.basis==='contract'?'selected':''}>按合同到期金额（财务确认）</option></select></label><label>货到前预付比例（%）<input name="prepayPercent" type="number" min="0" max="100" step="0.01" value="${p.prepayPercent}"></label><label>质保金比例（%）<input name="retentionPercent" type="number" min="0" max="100" step="0.01" value="${p.retentionPercent}"></label><label>质保金释放日期<input name="retentionDate" type="date" value="${p.retentionDate}"></label><label>合同付款到期日<input name="contractDue" type="date" value="${p.contractDue||''}"></label><label class="full">约定依据 / 调整原因 *<textarea name="note" required>${ctx.escapeHtml(p.note||'')}</textarea></label></div><p class="sc-caption">预付与合格入库金额取较高值作为累计可付上限，再扣除质保金、退货、已付和申请占用。按合同付款须由财务确认。</p><p class="pp-error" hidden></p><footer class="pp-dialog-foot"><button class="primary">保存结算约定</button></footer></form>`;
  const f=d.querySelector('form');ctx.handle(f, 'onsubmit', e=>{e.preventDefault();try{ctx.scAssertWrite(row);if(!['buyer','leader','finance','manager'].includes(ctx.selectedRole))throw new Error('无权维护结算约定。');const values=Object.fromEntries(new FormData(f));for(const k of ['prepayPercent','retentionPercent'])if(!Number.isFinite(Number(values[k]))||Number(values[k])<0||Number(values[k])>100)throw new Error('比例须在 0 至 100 之间。');if(Number(values.prepayPercent)+Number(values.retentionPercent)>100)throw new Error('预付与质保金比例合计不能超过 100%。');if(values.basis==='contract'&&(!ctx.scFinance()||!ctx.fmValidDate(values.contractDue)))throw new Error('按合同付款须由财务填写有效到期日。');if(!values.note.trim())throw new Error('请填写约定依据。');ctx.scStore().policies[key]={...values,prepayPercent:Number(values.prepayPercent),retentionPercent:Number(values.retentionPercent),by:ctx.currentActorName(),at:ctx.currentTimeText()};ctx.scStore().history.push({rowKey:key,action:'调整结算约定',...ctx.scStore().policies[key]});ctx.scSave();d.close();ctx.render();if(ctx.document.getElementById('purchasePaymentDialog')?.open)ctx.ppRenderApplication();}catch(err){ctx.fmError(f,err);}});d.showModal();
};

ctx.scOpenRow = function scOpenRow(key){
  const row=ctx.ppAllRows().find(r=>r.rowKey===key);if(!row)return;const s=ctx.ppSummary(row),d=ctx.fmDialog('scRowDetail','采购单结算详情',`${row.contractNumber} · ${row.supplier}`);
  d.querySelector('.pp-dialog-body').innerHTML=`<div class="pp-facts">${[['合同金额',row.total],['扣减后应付',s.netTotal],['已支付',s.paid],['当前可申请',s.available],['应收退款',s.refund],['退款已到账',s.refundReceived]].map(([l,v])=>`<div><small>${l}</small><strong>${ctx.ppMoney(v)}</strong></div>`).join('')}</div><div class="sc-actions"><button data-sc-policy="${ctx.escapeHtml(key)}">结算约定</button><button data-pp-apply="${ctx.escapeHtml(key)}">申请付款</button>${ctx.scFinance()?'<button data-sc-adjust>退货 / 折让 / 抵扣</button><button data-sc-refund>登记退款到账</button>':''}</div><h4>付款申请</h4>${s.requests.map(r=>`<p><button class="pp-link" data-sc-request="${ctx.escapeHtml(r.id)}">${ctx.escapeHtml(r.id)}</button> · ${ctx.ppMoney(r.amount)} · ${ctx.escapeHtml(ctx.paymentStatusLabel(r.status))}</p>`).join('')||'<p>尚无付款申请。</p>'}<h4>扣减与红字发票跟进</h4>${ctx.scAdjustments(row).map(a=>`<div class="sc-log">${ctx.escapeHtml(a.kind)} · ${ctx.ppMoney(a.amount)} · 依据 ${ctx.escapeHtml(a.reference)}<small>${ctx.escapeHtml(a.reason)} · ${ctx.escapeHtml(a.by)}</small>${a.kind!=='货款抵扣'?`<small>红字 / 折让凭据：${ctx.escapeHtml(a.redInvoiceReference||'待跟进')} ${ctx.escapeHtml(a.redInvoiceDue||'')}</small>${ctx.scFinance()?`<button class="pp-link" data-sc-red="${ctx.escapeHtml(a.id)}">补充红字 / 折让凭据</button>`:''}`:''}</div>`).join('')||'<p>暂无扣减。</p>'}<h4>退款到账记录</h4>${ctx.scStore().refunds.filter(r=>r.rowKey===key&&r.accountSetId===row.accountSetId).map(r=>`<p>${ctx.escapeHtml(r.date)} · ${ctx.ppMoney(r.amount)} · ${ctx.escapeHtml(r.reference)}</p>`).join('')||'<p>暂无实际退款到账。</p>'}`;
  ctx.scBind(d);ctx.listen(d.querySelector('[data-sc-adjust]'), 'click',()=>ctx.scAdjustmentDialog(key));ctx.listen(d.querySelector('[data-sc-refund]'), 'click',()=>ctx.scRefundDialog(key));d.querySelectorAll('[data-sc-red]').forEach(b=>ctx.handle(b, 'onclick', ()=>ctx.scReason('补充红字 / 折让凭据','填写红字发票号码或折让凭据编号。',value=>{const a=ctx.scStore().adjustments.find(a=>a.id===b.dataset.scRed);ctx.scAssertWrite(a);if(!ctx.scFinance())throw new Error('无核验权限。');a.redInvoiceReference=value;a.redInvoiceBy=ctx.currentActorName();ctx.scSave();ctx.scOpenRow(key);})));if(!d.open)d.showModal();
};

ctx.scAdjustmentDialog = function scAdjustmentDialog(key){
  const row=ctx.ppAllRows().find(r=>r.rowKey===key),returns=ctx.scReturnCandidates(row),credits=ctx.supplierAgreementStore().agreements.filter(a=>a.accountSetId===row.accountSetId&&a.supplier===row.supplier).flatMap(a=>(a.receipts||[]).filter(r=>r.method==='货款抵扣'));
  const d=ctx.fmDialog('scAdjustment','登记应付扣减','退货处理完成不等于退款到账；金额经财务确认后减少应付。');d.querySelector('.pp-dialog-body').innerHTML=`<form><div class="pp-form"><label>扣减类型<select name="kind"><option>退货扣减</option><option>价格折让</option><option>货款抵扣</option></select></label><label>确认金额 *<input name="amount" type="number" min="0.01" step="0.01" required></label><label class="full">依据编号 *<input name="reference" list="scAdjustmentRefs" required><datalist id="scAdjustmentRefs">${[...returns,...credits].map(r=>`<option value="${ctx.escapeHtml(r.id)}">${ctx.escapeHtml(r.id)} · ${ctx.ppMoney(r.amount||r.expectedAmount)}</option>`).join('')}</datalist><small>退货选择退货申请编号；抵扣选择供应商往来抵扣记录编号。${returns.map(r=>ctx.escapeHtml(r.id)+' 建议 '+ctx.ppMoney(r.expectedAmount)).join('；')}</small></label><label>红字发票跟进日期<input name="redInvoiceDue" type="date"></label><label class="full">原因 / 供应商确认依据 *<textarea name="reason" required></textarea></label></div><p class="pp-error" hidden></p><footer class="pp-dialog-foot"><button class="primary">确认扣减</button></footer></form>`;const f=d.querySelector('form');ctx.handle(f, 'onsubmit', e=>{e.preventDefault();try{ctx.scAddAdjustment(key,Object.fromEntries(new FormData(f)));d.close();ctx.scOpenRow(key);ctx.renderPaymentView();}catch(err){ctx.fmError(f,err);}});d.showModal();
};

ctx.scRefundDialog = function scRefundDialog(key){const row=ctx.ppAllRows().find(r=>r.rowKey===key),d=ctx.fmDialog('scRefund','登记退款到账',`应收退款 ${ctx.ppMoney(ctx.ppSummary(row).refund)}`);d.querySelector('.pp-dialog-body').innerHTML=`<form><div class="pp-form"><label>到账金额<input name="amount" type="number" min="0.01" step="0.01" required></label><label>到账日期<input name="date" type="date" required max="${ctx.currentDateISO()}" value="${ctx.currentDateISO()}"></label><label class="full">银行收款凭证<input name="reference" required></label></div><p class="pp-error" hidden></p><footer class="pp-dialog-foot"><button class="primary">保存到账记录</button></footer></form>`;const f=d.querySelector('form');ctx.handle(f, 'onsubmit', e=>{e.preventDefault();try{ctx.scReceiveRefund(key,Object.fromEntries(new FormData(f)));d.close();ctx.scOpenRow(key);ctx.renderPaymentView();}catch(err){ctx.fmError(f,err);}});d.showModal();};

ctx.renderProcurementPaymentTable = function renderProcurementPaymentTable(options = {}) {
      const all = ctx.ppVisibleRows(true), rows = ctx.ppVisibleRows(), groups=ctx.ppGroupRows(rows);
      const paidCount = all.filter(row => ctx.ppSummary(row).paidFull).length;
      const invoiceCount = all.filter(row => ctx.ppSummary(row).invoicePending.length).length;
      const buyers = [...new Set(ctx.ppAllRows().map(row => row.buyer))].sort();
      const unpaid = all.reduce((sum, row) => sum + ctx.ppCents(ctx.ppSummary(row).unpaid), 0) / 100;
      ctx.paymentBoard.innerHTML = `<div class="purchase-payment-board">
        <div class="pp-summary"><article><small>采购单总数</small><strong>${all.length}<small style="display:inline;margin-left:7px">单</small></strong></article>
          <article><small>待支付金额</small><strong>${ctx.ppMoney(unpaid)}</strong></article>
          <article><small>已支付采购单</small><strong>${paidCount}<small style="display:inline;margin-left:7px">单</small></strong></article>
          <article><small>待补发票采购单</small><strong>${invoiceCount}<small style="display:inline;margin-left:7px">单</small></strong></article></div>
        <section class="pp-panel"><div class="pp-toolbar">
          <div class="payment-tabs" role="tablist" aria-label="采购单支付状态">${[["pending", "待支付", all.length - paidCount], ["paid", "已支付", paidCount], ["all", "全部", all.length]].map(([id, label, count]) => `<button type="button" class="payment-tab ${ctx.ppView.status === id ? "active" : ""}" role="tab" aria-selected="${ctx.ppView.status === id}" data-pp-status="${id}">${label} ${count}</button>`).join("")}</div>
          <div class="pp-buyer-filter"><div class="combobox pp-buyer-picker" data-pp-buyer-picker>
            <input id="ppBuyerInput" class="combobox-input" type="search" data-pp-buyer role="combobox" aria-label="选择或搜索采购人员" aria-autocomplete="list" aria-controls="ppBuyerOptions" aria-expanded="false" autocomplete="off" placeholder="全部采购人员（可搜索）" value="${ctx.escapeHtml(ctx.ppView.buyer || ctx.ppView.buyerQuery)}">
            <button class="combobox-toggle" type="button" data-pp-buyer-toggle aria-label="展开采购人员" tabindex="-1">⌄</button><div class="combobox-menu" id="ppBuyerOptions" role="listbox" hidden></div>
          </div></div>
          <input type="search" class="pp-query" data-pp-query aria-label="搜索来源订单、客户或采购单" placeholder="搜索订单编号、客户、采购单或供应商" value="${ctx.escapeHtml(ctx.ppView.query)}">
          <label><input type="checkbox" data-pp-invoice-only ${ctx.ppView.invoiceOnly ? "checked" : ""}>待补发票</label>
          <button type="button" class="secondary" data-pp-reset>重置</button></div>
          <div class="pp-table-scroll"><table class="pp-table pp-payment-table"><thead><tr><th class="pp-pinned-number">订单编号</th><th>客户</th><th>采购单编号</th><th>供应商 / 结算约定</th><th>采购人员</th><th>到货情况</th><th>采购金额</th><th>已支付</th><th>申请中</th><th>可申请金额</th><th>支付状态</th><th>付款进度 / 发票</th><th>操作</th></tr></thead>
          ${groups.map(group=>`<tbody data-pp-source-order="${ctx.escapeHtml(group.key)}">${group.rows.map(ctx.ppPaymentRowHtml).join("")}</tbody>`).join("")||'<tbody><tr><td colspan="13" class="pp-empty">暂无符合条件的采购单，请调整筛选条件。</td></tr></tbody>'}</table></div>
          <footer class="pp-footnote"><span>当前筛选：${groups.length} 个来源 · ${rows.length} 张采购单 · 部分已付仍归入待支付</span><span>可申请金额 = 采购金额 − 已支付 − 申请中</span></footer></section>
        <div class="payment-board-note">预付提供采购订单并后补发票；应付提供采购发票；定金依据采购订单，尾款提供外购入库单。采购提交申请后，可在本表查看财务处理进度。 <button class="pp-link" type="button" data-payment-tab="non_order">非采购单付款</button></div>
        ${ctx.selectedRole === "finance" ? `<details class="pp-panel"><summary style="padding:16px;cursor:pointer">财务处理入口 · 含货款与辅费</summary><div style="padding:16px">${ctx.renderPaymentTasksCard()}</div></details>${ctx.fmRenderInvoiceReviews()}` : ""}
      </div>`;
      ctx.paymentBoard.querySelectorAll("[data-pp-status]").forEach(button => ctx.listen(button, "click", () => { ctx.ppView.status = button.dataset.ppStatus; ctx.renderPaymentView(); }));
      const buyerPicker = ctx.ppBindBuyerPicker(buyers);
      [["query", "[data-pp-query]"]].forEach(([field, selector]) => {
        ctx.listen(ctx.paymentBoard.querySelector(selector), "input", event => {
          const cursor = event.target.selectionStart; ctx.ppView[field] = event.target.value; ctx.renderPaymentView();
          const input = ctx.paymentBoard.querySelector(selector); input.focus(); input.setSelectionRange(cursor, cursor);
        });
      });
      ctx.listen(ctx.paymentBoard.querySelector("[data-pp-invoice-only]"), "change", event => { ctx.ppView.invoiceOnly = event.target.checked; ctx.renderPaymentView(); });
      ctx.listen(ctx.paymentBoard.querySelector("[data-pp-reset]"), "click", () => { Object.assign(ctx.ppView, {status:"all",buyer:"",buyerQuery:"",query:"",invoiceOnly:false}); ctx.searchTerm = ""; ctx.searchInput.value = ""; ctx.renderPaymentView(); });
      ctx.paymentBoard.querySelectorAll("[data-pp-apply]").forEach(button => ctx.listen(button, "click", () => ctx.openProcurementPaymentApplication(button.dataset.ppApply)));
      ctx.paymentBoard.querySelectorAll("[data-pp-history]").forEach(button => ctx.listen(button, "click", () => ctx.ppOpenHistory(button.dataset.ppHistory)));
      ctx.paymentBoard.querySelectorAll("[data-pp-invoice]").forEach(button => ctx.listen(button, "click", () => ctx.ppOpenInvoice(button.dataset.ppInvoice)));
      ctx.bindPaymentBoard();
      ctx.fmBindPaymentExtras();
      if (options.buyerFocus) {
        buyerPicker.input.focus();
        if (!options.buyerMenu) buyerPicker.closeMenu();
        if (options.caret !== undefined) buyerPicker.input.setSelectionRange(options.caret, options.caret);
      }
    };

ctx.renderPaymentPoolCard = function renderPaymentPoolCard() {
      const kind = ctx.paymentState.tab;
      if (kind === "non_order") {
        const requests = ctx.paymentState.requests.filter(request =>
          request.kind === "non_order"
          && request.status !== "done"
          && ctx.paymentSearchMatches(request.id, request.supplier, request.note, request.requester)
        );
        return ctx.renderPaymentCard(
          "pool",
          "待付款申请池",
          "非采购付款申请先进入这里，财务审核后执行。",
          `${requests.length} 条`,
          requests.length
            ? `<div class="payment-list">${requests.map(request => ctx.renderPaymentTask(request, "pool")).join("")}</div>`
            : `<div class="payment-empty"><strong>暂无非采购付款申请</strong><span>新增非采购付款后，会先进入待付款申请池。</span></div>`,
        );
      }
      const pool = ctx.paymentPoolOrders();
      const selected = new Set(ctx.paymentState.selectedCandidateIds);
      return ctx.renderPaymentCard(
        "pool",
        "待付款申请池",
        "从采购订单点击“去付款”后，采购单先进入这里。",
        `${pool.length} 条`,
        pool.length
          ? `
            <div class="payment-card-toolbar">
              <strong>勾选采购单后，在右侧选择付款内容</strong>
              <span class="muted">可按供应商合并申请</span>
            </div>
            <div class="payment-list">
              ${pool.map(order => `
                <label class="payment-list-row">
                  <div class="payment-list-row-main">
                    <div>
                      <strong>${ctx.escapeHtml(order.id)} · ${ctx.escapeHtml(order.name)}</strong>
                      <span>${ctx.escapeHtml(order.supplier)} · ${ctx.escapeHtml(order.buyer || "待分配采购员")} · ${ctx.escapeHtml(order.items)}</span>
                      <span>采购单金额 ${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderTotal(order)))} · 本次可申请 ${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderBalance(order)))}</span>
                    </div>
                    <input type="checkbox" data-payment-candidate="${ctx.escapeHtml(order.id)}" ${selected.has(order.id) ? "checked" : ""} aria-label="选择${ctx.escapeHtml(order.id)}">
                  </div>
                </label>
              `).join("")}
            </div>
          `
          : `<div class="payment-empty"><strong>暂无待付款申请</strong><span>可在采购订单的“采购付款”阶段点击“去付款”，将采购单送入这里。</span></div>`,
      );
    };
}
