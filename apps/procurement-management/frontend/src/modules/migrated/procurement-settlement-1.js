// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderPaymentView = function renderPaymentView() {
      if (!ctx.paymentBoard) return;
      const kind = ctx.paymentState.tab;
      if (kind === "order") { ctx.renderProcurementPaymentTable(); return; }
      if (kind === "order" && !ctx.paymentState.supplier && ctx.paymentState.selectedCandidateIds.length) {
        const firstCandidate = ctx.orders.find(order => order.id === ctx.paymentState.selectedCandidateIds[0]);
        if (firstCandidate) {
          ctx.paymentState.supplier = firstCandidate.supplier;
          ctx.paymentState.supplierInput = firstCandidate.supplier;
        }
      }
      ctx.paymentBoard.innerHTML = `
        <div class="payment-board">
          <div class="payment-tabs" role="tablist" aria-label="付款管理类型">
            <button class="payment-tab ${kind === "order" ? "active" : ""}" type="button" role="tab" aria-selected="${kind === "order"}" data-payment-tab="order">采购单付款</button>
            <button class="payment-tab ${kind === "non_order" ? "active" : ""}" type="button" role="tab" aria-selected="${kind === "non_order"}" data-payment-tab="non_order">非采购单付款</button>
          </div>
          <div class="payment-board-note">${kind === "order" ? "采购人员发起付款申请，财务审核付款后回填付款凭证。" : "没有对应采购单的押金、服务费或临时款项，可从这里独立发起付款申请。"}</div>
          <div class="payment-grid" data-payment-grid="top">
            ${ctx.renderPaymentPoolCard()}
            <button class="payment-divider" type="button" data-payment-resizer="0" aria-label="拖动调整待付款申请池和新增付款宽度" title="拖动调整列宽"></button>
            ${ctx.renderPaymentNewCard()}
            <button class="payment-divider" type="button" data-payment-resizer="1" aria-label="拖动调整新增付款和选择付款内容宽度" title="拖动调整列宽"></button>
            ${ctx.renderPaymentSelectionCard()}
          </div>
          <div class="payment-grid bottom" data-payment-grid="bottom">
            ${ctx.renderPaymentTasksCard()}
            <button class="payment-divider" type="button" data-payment-resizer="0" aria-label="拖动调整财务付款任务和财务已付款宽度" title="拖动调整列宽"></button>
            ${ctx.renderPaymentDoneCard()}
            <button class="payment-divider" type="button" data-payment-resizer="1" aria-label="拖动调整财务已付款和付款情况查询宽度" title="拖动调整列宽"></button>
            ${ctx.renderPaymentStatsCard()}
          </div>
        </div>
      `;
      ctx.bindPaymentBoard();
    };

ctx.renderPurchaseInvoiceView = function renderPurchaseInvoiceView() {
      const all=ctx.fmScopedInvoices(),visible=ctx.fmVisibleInvoices(),suppliers=[...new Set(all.map(item=>item.supplier))].sort();
      ctx.invoiceBoard.innerHTML=`<div class="fm-board"><div class="pp-summary">
        ${[["发票总数",`${all.length} 张`],["价税合计",ctx.ppMoney(all.reduce((s,i)=>s+ctx.ppCents(i.totalAmount),0)/100)],["待关联",`${all.filter(i=>!i.links?.length).length} 张`],["待补原件",`${all.filter(i=>!i.originalFiles?.length).length} 张`]].map(([label,value])=>`<article><small>${label}</small><strong>${value}</strong></article>`).join("")}</div>
        <section class="pp-panel"><div class="fm-toolbar"><select data-fm-supplier aria-label="按开票方查询"><option value="">全部供应商 / 服务商</option>${suppliers.map(s=>`<option ${ctx.fmView.supplier===s?"selected":""}>${ctx.escapeHtml(s)}</option>`).join("")}</select>
          <input type="search" data-fm-invoice-query placeholder="搜索发票号、开票方、采购单或辅费" value="${ctx.escapeHtml(ctx.fmView.invoiceQuery)}" aria-label="搜索发票库">
          <select data-fm-invoice-status aria-label="发票资料状态">${["all","待关联","部分关联","已关联","待补原件","待确认信息"].map(s=>`<option value="${s}" ${ctx.fmView.invoiceStatus===s?"selected":""}>${s==="all"?"全部资料状态":s}</option>`).join("")}</select>
          <button type="button" class="secondary" data-fm-upload>上传发票</button><button type="button" class="primary" data-fm-manual>手动添加</button></div>
          <p class="fm-caption">按实际开票方归档。运输、卸货发票归服务商；可先保存再关联，同一张发票支持分摊至多个采购单或辅费。上传后请确认发票信息。</p>
          <div class="pp-table-scroll"><table class="pp-table fm-table"><thead><tr><th>开票方 / 发票号码</th><th>日期 / 类型</th><th>价税合计</th><th>用途</th><th>归属采购订单 / 辅费</th><th>资料状态</th><th>财务核对</th><th>原件 / 操作</th></tr></thead><tbody>${visible.map(invoice=>`<tr data-fm-invoice-row="${ctx.escapeHtml(invoice.id)}"><td><strong>${ctx.escapeHtml(invoice.supplier)}</strong><small>${ctx.escapeHtml(invoice.invoiceNo)}</small>${invoice.isDemo?'<small><span class="pp-badge">示例关联</span></small>':""}</td><td>${ctx.escapeHtml(invoice.invoiceDate||"待确认")}<small>${ctx.escapeHtml(invoice.invoiceType||"未填写")}</small></td><td class="pp-money">${ctx.ppMoney(invoice.totalAmount)}<small>已关联 ${ctx.ppMoney(ctx.fmSum(invoice.links||[]))}</small></td><td>${({goods:"货款",expense:"辅费",mixed:"货款与辅费"})[invoice.purpose]||"货款"}</td><td class="fm-invoice-links">${ctx.fmInvoiceLinksHtml(invoice)}</td><td>${ctx.ppBadge(ctx.fmInvoiceStatus(invoice),ctx.fmInvoiceReady(invoice)?"paid":"pending")}</td><td>${ctx.ppBadge(ctx.fmInvoiceAudit(invoice),ctx.fmInvoiceAudit(invoice)==="财务已核对"?"paid":"")}</td><td><div class="pp-actions"><button type="button" class="pp-link" data-fm-edit-invoice="${ctx.escapeHtml(invoice.id)}">查看 / 编辑关联</button>${invoice.originalFiles?.length?`<button type="button" class="pp-link" data-fm-preview="${ctx.escapeHtml(invoice.id)}">预览 / 下载（${invoice.originalFiles.length}）</button>`:"待补原件"}</div></td></tr>`).join("")||'<tr><td colspan="8" class="pp-empty">暂无发票，可上传文件或手动添加。</td></tr>'}</tbody></table></div></section></div>`;
      ctx.handle(ctx.invoiceBoard.querySelector("[data-fm-supplier]"), 'onchange', e=>{ctx.fmView.supplier=e.target.value;ctx.renderPurchaseInvoiceView();});
      ctx.handle(ctx.invoiceBoard.querySelector("[data-fm-invoice-status]"), 'onchange', e=>{ctx.fmView.invoiceStatus=e.target.value;ctx.renderPurchaseInvoiceView();});
      ctx.fmBindSearch(ctx.invoiceBoard,"[data-fm-invoice-query]","invoiceQuery",ctx.renderPurchaseInvoiceView);
      ctx.handle(ctx.invoiceBoard.querySelector("[data-fm-upload]"), 'onclick', ()=>ctx.fmOpenInvoiceEditor({mode:"upload"}));
      ctx.handle(ctx.invoiceBoard.querySelector("[data-fm-manual]"), 'onclick', ()=>ctx.fmOpenInvoiceEditor({mode:"manual"}));
      ctx.invoiceBoard.querySelectorAll("[data-fm-edit-invoice]").forEach(button=>{
        button.textContent="查看 / 编辑";ctx.handle(button, 'onclick', ()=>ctx.fmOpenInvoiceEditor({id:button.dataset.fmEditInvoice}));
        const associate=ctx.document.createElement("button");associate.type="button";associate.className="pp-link";associate.dataset.fmAssociateInvoice=button.dataset.fmEditInvoice;associate.textContent="关联采购单";button.before(associate);
      });
      ctx.invoiceBoard.querySelectorAll("[data-fm-associate-invoice]").forEach(button=>ctx.handle(button, 'onclick', ()=>ctx.fmOpenInvoiceEditor({id:button.dataset.fmAssociateInvoice,focusLinks:true})));
      ctx.fmBindPreview(ctx.invoiceBoard);
      ctx.fmBindInvoiceOrders(ctx.invoiceBoard);
    };

ctx.renderPurchaseExpenseView = function renderPurchaseExpenseView() {
      const all=ctx.fmScopedExpenses(),visible=ctx.fmVisibleExpenses();
      ctx.expenseBoard.innerHTML=`<div class="fm-board"><div class="pp-summary">${[["辅费总额",ctx.ppMoney(all.reduce((s,e)=>s+ctx.ppCents(e.amount),0)/100)],["已支付",ctx.ppMoney(all.reduce((s,e)=>s+ctx.ppCents(ctx.fmExpenseSummary(e).paid),0)/100)],["申请中",ctx.ppMoney(all.reduce((s,e)=>s+ctx.ppCents(ctx.fmExpenseSummary(e).reserved),0)/100)],["待收票",`${all.filter(e=>ctx.fmExpenseStatus(e)!=="发票齐全").length} 笔`]].map(([l,v])=>`<article><small>${l}</small><strong>${v}</strong></article>`).join("")}</div>
        <section class="pp-panel"><div class="fm-toolbar"><input type="search" data-fm-expense-query value="${ctx.escapeHtml(ctx.fmView.expenseQuery)}" placeholder="搜索运输、卸货、收款方或采购单" aria-label="搜索辅费"><select data-fm-expense-status aria-label="辅费发票状态">${["all","发票齐全","待收票 / 补原件"].map(v=>`<option value="${v}" ${ctx.fmView.expenseStatus===v?"selected":""}>${v==="all"?"全部发票状态":v}</option>`).join("")}</select><button class="primary" type="button" data-fm-new-expense>登记辅费</button></div>
        <p class="fm-caption">辅费归入关联采购单，按实际服务商收款；可分摊至多个订单。先登记费用，收票后从发票库关联，付款申请时一并勾选。</p>
        <div class="pp-table-scroll"><table class="pp-table fm-table"><thead><tr><th>辅费编号 / 类别</th><th>实际收款方</th><th>关联采购单 / 分摊</th><th>总额</th><th>已付 / 申请中</th><th>可申请</th><th>发票 / 财务核对</th><th>操作</th></tr></thead><tbody>${visible.map(expense=>{const s=ctx.fmExpenseSummary(expense),invoices=ctx.fmInvoicesFor(`expense:${expense.id}`);return `<tr data-fm-expense-row="${ctx.escapeHtml(expense.id)}"><td><strong>${ctx.escapeHtml(expense.category)}</strong><small>${ctx.escapeHtml(expense.id)}</small></td><td>${ctx.escapeHtml(expense.supplier)}<small>${ctx.escapeHtml(expense.settlement||"现付")}</small></td><td>${expense.allocations.map(l=>`<small>${ctx.escapeHtml(ctx.fmLinkLabel({kind:"order",...l}))} · ${ctx.ppMoney(l.amount)}</small>`).join("")||"待分摊"}<small>未分摊 ${ctx.ppMoney(Math.max(0,ctx.ppCents(expense.amount)-ctx.ppCents(ctx.fmSum(expense.allocations)))/100)}</small></td><td>${ctx.ppMoney(expense.amount)}</td><td>${ctx.ppMoney(s.paid)}<small>申请中 ${ctx.ppMoney(s.reserved)}</small></td><td>${ctx.ppMoney(s.available)}</td><td>${ctx.ppBadge(ctx.fmExpenseStatus(expense),ctx.fmExpenseStatus(expense)==="发票齐全"?"paid":"pending")}${invoices.map(i=>`<small>${ctx.escapeHtml(i.invoiceNo)} · ${ctx.escapeHtml(ctx.fmInvoiceAudit(i))}</small>`).join("")}</td><td><div class="pp-actions"><button type="button" class="pp-link" data-fm-edit-expense="${ctx.escapeHtml(expense.id)}">查看 / 编辑</button><button type="button" class="pp-link" data-fm-expense-invoice="${ctx.escapeHtml(expense.id)}">关联发票</button>${expense.allocations.length?`<button type="button" class="pp-link" data-fm-expense-pay="${ctx.escapeHtml(expense.id)}">申请付款</button>`:""}</div></td></tr>`;}).join("")||'<tr><td colspan="8" class="pp-empty">暂无辅费，请先登记。</td></tr>'}</tbody></table></div></section></div>`;
      ctx.fmBindSearch(ctx.expenseBoard,"[data-fm-expense-query]","expenseQuery",ctx.renderPurchaseExpenseView);
      ctx.handle(ctx.expenseBoard.querySelector("[data-fm-expense-status]"), 'onchange', e=>{ctx.fmView.expenseStatus=e.target.value;ctx.renderPurchaseExpenseView();});
      ctx.handle(ctx.expenseBoard.querySelector("[data-fm-new-expense]"), 'onclick', ()=>ctx.fmOpenExpenseEditor());
      ctx.expenseBoard.querySelectorAll("[data-fm-edit-expense]").forEach(b=>ctx.handle(b, 'onclick', ()=>ctx.fmOpenExpenseEditor(b.dataset.fmEditExpense)));
      ctx.expenseBoard.querySelectorAll("[data-fm-expense-invoice]").forEach(b=>ctx.handle(b, 'onclick', ()=>ctx.fmOpenExpenseInvoice(b.dataset.fmExpenseInvoice)));
      ctx.expenseBoard.querySelectorAll("[data-fm-expense-pay]").forEach(b=>ctx.handle(b, 'onclick', ()=>{const expense=ctx.fmExpense(b.dataset.fmExpensePay),link=expense.allocations.find(l=>ctx.fmExpenseSummary(expense,l.rowKey).available>0)||expense.allocations[0];ctx.activeModule="payment";ctx.paymentState.tab="order";ctx.render();ctx.openProcurementPaymentApplication(link.rowKey);if(ctx.ppDraft){ctx.ppDraft.amount="0";ctx.ppDraft.expenseDrafts[expense.id]={amount:ctx.fmExpenseSummary(expense,link.rowKey).available,account:expense.account,bank:expense.bank,settlement:expense.settlement,monthDays:expense.monthDays||30,paymentMethod:expense.paymentMethod,invoiceIds:ctx.fmInvoicesFor(`expense:${expense.id}`).filter(ctx.fmInvoiceReady).map(i=>i.id)};ctx.ppRenderApplication();}}));
    };

ctx.restoreProcurementPayments = function restoreProcurementPayments() {
      ctx.fmInstallExampleOrders();
      ctx.fmNormalize();
      try {
        const saved=JSON.parse(ctx.localStorage.getItem(ctx.procurementPaymentStorageKey)||"null");
        if (saved && Array.isArray(saved.requests) && Array.isArray(saved.records)) ctx.restoreProcurementPaymentSnapshot(saved);
      } catch (_) { ctx.showToast("本地财务数据无法读取，当前展示默认记录。"); }
      ctx.fmMigrateEvidence(); ctx.fmSyncOrderEntries(); ctx.procurementPaymentSavedState=ctx.fmSnapshot();
      if(ctx.fmAddInvoiceExamples())ctx.persistProcurementPayments();
    };

ctx.closeoutFinanceSettings = function closeoutFinanceSettings() {
  return {accountSetId:ctx.selectedAccountSet, accountLabel:ctx.accountLabelById(ctx.selectedAccountSet),
    categories:[...(ctx.appSettings.purchaseExpenseCategories || [])], invoiceTypes:[...(ctx.appSettings.invoiceTypes || [])],
    canVerify:['finance','manager'].includes(ctx.selectedRole)};
};

ctx.closeoutFinanceContext = function closeoutFinanceContext(orderId, write = false, kind = '') {
  const context = ctx.document.getElementById('integratedModuleFrame').contentWindow.mjProcurementCloseoutContext(orderId);
  if (write) {
    if (!context.canRegister || context.archived) throw new Error('该任务已归档或当前角色没有登记权限。');
    if (kind === 'expense' && context.expenseConfirmed) throw new Error('辅费已确认完成，请先重新打开辅费登记。');
    if (ctx.isConsolidatedAccountView()) throw new Error('请先切换到可登记的具体公司帐套。');
    if (context.accountSetId !== ctx.selectedAccountSet) throw new Error(`请切换到该采购任务所属帐套：${ctx.accountLabelById(context.accountSetId)}。`);
  }
  return context;
};

ctx.closeoutFinancePersist = function closeoutFinancePersist() {
  if(typeof ctx.fmSnapshot==='function') {
    if(!ctx.persistProcurementPayments())throw new Error('财务台账保存失败，本次变更已撤回。');
    return;
  }
  ctx.localStorage.setItem(ctx.closeoutFinanceStorageKey,JSON.stringify({
    expenses:ctx.purchaseExpenseTasks.filter(record => record.sourceType === ctx.closeoutFinanceSource),
    invoices:ctx.purchaseInvoiceRecords.filter(record => record.sourceType === ctx.closeoutFinanceSource),
  }));
};

ctx.closeoutFinanceMutate = function closeoutFinanceMutate(work) {
  const expenses = structuredClone(ctx.purchaseExpenseTasks), invoices = structuredClone(ctx.purchaseInvoiceRecords);
  const requests=structuredClone(ctx.paymentState.requests),payments=structuredClone(ctx.paymentState.records);
  try {const result = work(); ctx.closeoutFinancePersist(); ctx.renderNav(); return structuredClone(result);}
  catch(error) {
    ctx.purchaseExpenseTasks.splice(0,ctx.purchaseExpenseTasks.length,...expenses);
    ctx.purchaseInvoiceRecords.splice(0,ctx.purchaseInvoiceRecords.length,...invoices);
    ctx.paymentState.requests.splice(0,ctx.paymentState.requests.length,...requests);
    ctx.paymentState.records.splice(0,ctx.paymentState.records.length,...payments);
    throw new Error(`未保存：${error.message}`);
  }
};

ctx.closeoutFinanceAmount = function closeoutFinanceAmount(value) {
  const amount = Number(value);
  if (!Number.isFinite(amount) || amount <= 0 || Math.abs(amount * 100 - Math.round(amount * 100)) > 0.000001) throw new Error('金额须大于零，最多保留两位小数。');
  return amount;
};

ctx.closeoutFinanceDate = function closeoutFinanceDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || '') || !Number.isFinite(Date.parse(value)) || new Date(value).toISOString().slice(0,10) !== value || value > ctx.currentDateISO()) throw new Error('请填写有效的日期，不能晚于今天。');
  return value;
};

ctx.closeoutFinanceAttachments = function closeoutFinanceAttachments(files) {
  if (!Array.isArray(files) || files.length > 12 || files.reduce((sum,file) => sum + Number(file.size || 0),0) > 2 * 1024 * 1024) throw new Error('单次附件合计请控制在 2MB 内。');
  if (files.some(file => !file.name || !/^data:(application\/pdf|image\/(png|jpeg|webp));base64,/.test(file.data || ''))) throw new Error('附件须为 PDF、PNG、JPG 或 WebP 文件。');
  return structuredClone(files);
};

ctx.closeoutFinanceNextId = function closeoutFinanceNextId(prefix, records) {
  const base = `${prefix}-${ctx.currentDateISO().replaceAll('-','')}-`, ids = new Set(records.map(record => record.id));
  let serial=1; while(ids.has(`${base}${String(serial).padStart(3,'0')}`)) serial++;
  return `${base}${String(serial).padStart(3,'0')}`;
};

ctx.closeoutFinanceExpense = function closeoutFinanceExpense(orderId, fields) {
  const context = ctx.closeoutFinanceContext(orderId,true,'expense');
  if(fields.accountSetId!==ctx.selectedAccountSet)throw new Error('帐套已变更，请重新打开登记窗口。');
  const contract = fields.sourceKey ? context.contracts.find(item => item.key === fields.sourceKey && item.approved) : null;
  if (fields.sourceKey && !contract) throw new Error('关联采购单须已审批通过。');
  if (context.contracts.length && !contract) throw new Error('请选择一份已审批的采购单分摊本项费用。');
  const category = String(fields.category || '').trim(), amount = ctx.closeoutFinanceAmount(fields.amount), date = ctx.closeoutFinanceDate(fields.date);
  if (!ctx.closeoutFinanceSettings().categories.includes(category)) throw new Error('请选择费用类别。');
  const supplier = String(fields.supplier || '').trim();
  if (!supplier) throw new Error('请填写收款单位。');
  const files = ctx.closeoutFinanceAttachments(fields.files || []);
  const existing = fields.id ? ctx.purchaseExpenseTasks.find(record => record.id === fields.id && record.sourceOrderId === orderId && record.sourceType === ctx.closeoutFinanceSource && record.status !== 'void') : null;
  if (fields.id && !existing) throw new Error('费用记录已变更，请重新打开。');
  if(existing && (ctx.paymentState.requests.some(item=>item.expenseId===existing.id) || ctx.purchaseInvoiceRecords.some(item=>item.status!=='void'&&item.links?.some(link=>link.expenseId===existing.id)))) throw new Error('该辅费已关联发票或付款申请，不能修改，请先核对财务台账。');
  const record = {id:existing?.id || ctx.closeoutFinanceNextId('MJ-CGFY',ctx.purchaseExpenseTasks),sourceType:ctx.closeoutFinanceSource,sourceOrderId:orderId,
    category,amount,registeredAt:date,createdAt:existing?.createdAt || ctx.currentTimeText(),createdBy:existing?.createdBy || context.actor,
    supplier,accountSetId:ctx.selectedAccountSet,note:String(fields.note || '').trim(),files,status:'registered',
    allocations:[{orderId,orderName:context.name,sourceKey:contract?.key || '',contractNumber:contract?.number || '',
      rowKey:contract?`contract:${contract.key}`:`task:${orderId}`,supplier,buyer:context.owner,category,amount,time:ctx.currentTimeText(),by:context.actor}],
    account:String(fields.account || '').trim(),bank:String(fields.bank || '').trim(),paymentMethod:'银行转账',settlement:'现付'};
  return ctx.closeoutFinanceMutate(() => {if(existing) Object.assign(existing,record);else ctx.purchaseExpenseTasks.unshift(record);return record;});
};

ctx.closeoutFinanceInvoice = function closeoutFinanceInvoice(orderId, fields) {
  const context = ctx.closeoutFinanceContext(orderId,true), contract = context.contracts.find(item => item.key === fields.sourceKey && item.approved);
  const expense=fields.expenseId ? ctx.purchaseExpenseTasks.find(item=>item.id===fields.expenseId&&item.status!=='void'&&ctx.purchaseRecordInCurrentAccount(item)
    && item.allocations?.some(link=>link.orderId===orderId||context.contracts.some(contract=>link.rowKey===`contract:${contract.key}`))) : null;
  if(fields.accountSetId!==ctx.selectedAccountSet)throw new Error('帐套已变更，请重新打开登记窗口。');
  if (fields.expenseId ? !expense : !contract) throw new Error('请选择有效辅费或已审批通过的采购单。');
  if (!expense && fields.version !== contract.version) throw new Error('采购单版本已变更，请重新打开。');
  const invoiceNo = String(fields.invoiceNo || '').trim(), totalAmount = ctx.closeoutFinanceAmount(fields.amount), invoiceDate = ctx.closeoutFinanceDate(fields.date);
  if (!invoiceNo || invoiceNo.length > 80) throw new Error('请填写有效的发票号码。');
  if (!ctx.closeoutFinanceSettings().invoiceTypes.includes(fields.invoiceType)) throw new Error('请选择发票类型。');
  const taxRate = Number(fields.taxRate);
  if (![0,1,3,6,9,13].includes(taxRate)) throw new Error('请选择有效税率。');
  if (ctx.purchaseInvoiceRecords.some(record => record.accountSetId === ctx.selectedAccountSet && record.invoiceNo === invoiceNo && record.status !== 'void')) throw new Error('该帐套已登记此发票号码，请勿重复登记。');
  const matched = ctx.purchaseInvoiceRecords.filter(record => record.status !== 'void' && record.status !== 'rejected')
    .flatMap(record => record.links?.map(link=>({...link,sourceKey:link.rowKey?.startsWith('contract:')?link.rowKey.slice(9):'',orderId:link.rowKey?.startsWith('order:')?link.rowKey.slice(6):''})) || record.allocations || []).filter(item => expense ? item.expenseId===expense.id : item.sourceKey === contract.key || item.orderId === contract.number)
    .reduce((sum,item) => sum + Math.round(Number(item.amount || 0) * 100),0);
  if (Math.round(totalAmount * 100) > Math.round((expense?.amount || contract.amount) * 100) - matched) throw new Error('本次发票金额超过剩余未收票金额。');
  const files = ctx.closeoutFinanceAttachments(fields.files || []);
  if (!files.length) throw new Error('请上传发票附件。');
  const baseAmount = Math.round(totalAmount / (1 + taxRate / 100) * 100) / 100;
  const record = {id:ctx.closeoutFinanceNextId('MJ-JXFP',ctx.purchaseInvoiceRecords),sourceType:ctx.closeoutFinanceSource,sourceOrderId:orderId,
    invoiceNo,supplier:expense?.supplier || contract.supplier,invoiceType:fields.invoiceType,invoiceDate,totalAmount,taxRate,
    baseAmount,taxAmount:Math.round((totalAmount-baseAmount)*100)/100,accountSetId:ctx.selectedAccountSet,status:'pending',files,originalFiles:files,purpose:expense?'expense':'goods',
    expenseId:expense?.id,sourceKey:expense?'':contract.key,contractNumber:expense?'':contract.number,contractVersion:expense?0:contract.version,
    links:[expense?{kind:'expense',expenseId:expense.id,amount:totalAmount}:{kind:'order',rowKey:`contract:${contract.key}`,amount:totalAmount}],
    note:String(fields.note || '').trim(),createdAt:ctx.currentTimeText(),createdBy:context.actor,
    allocations:expense?[]:[{orderId,orderName:context.name,sourceKey:contract.key,contractNumber:contract.number,contractVersion:contract.version,
      lineIndex:0,content:contract.name,supplier:contract.supplier,amount:totalAmount,matchedAt:ctx.currentTimeText(),matchedBy:context.actor}]};
  return ctx.closeoutFinanceMutate(() => {ctx.purchaseInvoiceRecords.unshift(record);return record;});
};

ctx.closeoutFinanceReview = function closeoutFinanceReview(orderId,id,status,note) {
  const context = ctx.closeoutFinanceContext(orderId,true);
  if (!['finance','manager'].includes(ctx.selectedRole) || !context.canVerify) throw new Error('发票由财务人员核验。');
  const record = ctx.purchaseInvoiceRecords.find(item => item.id === id && ctx.purchaseInvoiceRecordInCurrentAccount(item));
  const snapshot=ctx.window.mjProcurementCloseoutSnapshot(orderId,context.contracts);
  if (!record || ![...snapshot.invoices,...snapshot.expenseInvoices].some(item=>item.id===id&&item.status==='pending') || !['verified','rejected'].includes(status)) throw new Error('该发票已处理，请刷新。');
  if (status === 'rejected' && !String(note || '').trim()) throw new Error('请填写退回原因。');
  if(!record.originalFiles?.length&&!record.files?.length)throw new Error('请先补充发票原件。');
  for(const link of record.links || []) {
    if(link.kind==='expense')continue;
    const contract=context.contracts.find(item=>link.rowKey===`contract:${item.key}`);
    if(!contract?.approved || record.contractVersion&&contract.version!==record.contractVersion)throw new Error('关联采购单版本或审批状态已变更。');
  }
  return ctx.closeoutFinanceMutate(() => {
    Object.assign(record,{status,reviewNote:String(note || '').trim(),reviewedAt:ctx.currentTimeText(),reviewedBy:context.actor});
    ctx.paymentState.requests.filter(request=>request.invoiceIds?.includes(id)).forEach(request=>{
      if(status==='rejected')request.invoiceReview='returned';
      else if(request.invoiceIds.every(invoiceId=>ctx.purchaseInvoiceRecords.find(invoice=>invoice.id===invoiceId)?.status==='verified'))request.invoiceReview='verified';
      const paid=ctx.paymentState.records.find(item=>item.id===request.id);if(paid)paid.invoiceReview=request.invoiceReview;
    });return record;
  });
};

ctx.closeoutFinanceVoid = function closeoutFinanceVoid(orderId,kind,id) {
  ctx.closeoutFinanceContext(orderId,true,kind);
  const rows = kind === 'expense' ? ctx.purchaseExpenseTasks : ctx.purchaseInvoiceRecords;
  const record = rows.find(item => item.id === id && item.sourceOrderId === orderId && item.sourceType === ctx.closeoutFinanceSource);
  if (!record || record.status === 'void' || (kind === 'invoice' && !['pending','rejected'].includes(record.status))) throw new Error('该记录不能作废。');
  if (kind === 'invoice' && ctx.paymentState.requests.some(item => item.invoiceIds?.includes(id) || item.accountSetId === ctx.selectedAccountSet && item.invoiceNo === record.invoiceNo)) throw new Error('发票已用于付款申请，不能作废。');
  if(kind==='expense'&&(ctx.paymentState.requests.some(item=>item.expenseId===id)||ctx.purchaseInvoiceRecords.some(item=>item.status!=='void'&&item.links?.some(link=>link.expenseId===id))))throw new Error('辅费已关联发票或付款申请，不能作废。');
  return ctx.closeoutFinanceMutate(() => {Object.assign(record,{status:'void',voidedAt:ctx.currentTimeText(),voidedBy:ctx.currentActorName()});return record;});
};

ctx.scStore = function scStore(){return ctx.paymentState.settlement ||= {policies:{},adjustments:[],refunds:[],history:[]};};

ctx.scFinance = function scFinance(){return ['finance','manager'].includes(ctx.selectedRole);};

ctx.scActive = function scActive(r){return !['done','withdrawn','returned','cancelled'].includes(r.status);};

ctx.scTransactions = function scTransactions(request){return ctx.paymentState.records.filter(r=>(r.requestId||r.id)===request.id&&!r.void);};

ctx.scPaid = function scPaid(request){return ctx.fmSum(ctx.scTransactions(request));};

ctx.scRemaining = function scRemaining(request){return Math.max(0,ctx.ppCents(request.amount)-ctx.ppCents(ctx.scPaid(request)))/100;};

ctx.scReservation = function scReservation(request){return ctx.scActive(request)?ctx.scRemaining(request):0;};

ctx.scLog = function scLog(record,action,note){(record.history ||= []).push({action,note,at:ctx.currentTimeText(),by:ctx.currentActorName()});};

ctx.scOwn = function scOwn(r){return ctx.selectedRole==='manager'||r.requester===ctx.currentActorName();};

ctx.scEffectivePayments = function scEffectivePayments(){
  // One evidence claim per request, independent of the number of bank transactions.
  const requests=ctx.paymentState.requests.filter(r=>!['withdrawn','returned','cancelled'].includes(r.status)||ctx.scPaid(r)>0).map(r=>{
    if(!['withdrawn','returned','cancelled'].includes(r.status))return r;
    return {...r,amount:ctx.scPaid(r),invoiceUsages:ctx.scScale(r.invoiceUsages||[],ctx.scPaid(r),r.amount)};
  });
  return [...requests,...ctx.paymentState.records.filter(r=>!r.void&&!ctx.paymentState.requests.some(q=>q.id===(r.requestId||r.id)))];
};

ctx.scScale = function scScale(lines,amount,total){
  if(!lines.length||!ctx.ppCents(total))return [];
  const capped=Math.min(ctx.ppCents(amount),ctx.ppCents(ctx.fmSum(lines))),weights=lines.map(l=>ctx.ppCents(l.amount));
  const sum=weights.reduce((a,b)=>a+b,0),values=weights.map(v=>Math.floor(capped*v/sum));
  values[values.length-1]+=capped-values.reduce((a,b)=>a+b,0);
  return lines.map((l,i)=>({...l,amount:values[i]/100}));
};

ctx.scAllocateActual = function scAllocateActual(request,amount,exclude=''){
  const prior=ctx.scTransactions(request).filter(t=>t.id!==exclude),lines=Object.entries(request.amountByOrder).map(([orderId,value])=>({orderId,amount:Math.max(0,ctx.ppCents(value)-prior.reduce((s,t)=>s+ctx.ppCents(t.amountByOrder?.[orderId]||0),0))/100}));
  return Object.fromEntries(ctx.scScale(lines,amount,ctx.fmSum(lines)).map(l=>[l.orderId,l.amount]));
};

ctx.scPolicy = function scPolicy(row){
  const text=row.settlement||'',deposit=/定金|预付/.test(text)?Number(/(?:定金|预付)[^\d]{0,5}(\d+(?:\.\d+)?)\s*%/.exec(text)?.[1]||0):0;
  return {prepayPercent:deposit,retentionPercent:0,retentionDate:'',basis:'accepted',...(ctx.scStore().policies[row.rowKey]||{})};
};

ctx.scAdjustments = function scAdjustments(row){return ctx.scStore().adjustments.filter(a=>a.rowKey===row.rowKey&&a.accountSetId===row.accountSetId&&a.status==='confirmed');};

ctx.scQualified = function scQualified(row){
  if(row.qualifiedAmount!==undefined)return Math.min(ctx.ppCents(row.total),Math.max(0,ctx.ppCents(row.qualifiedAmount)))/100;
  if(row.arrivalAmount!==undefined)return row.quality==='pass'?Math.min(Number(row.total),Number(row.arrivalAmount)):0;
  return row.arrived&&/合格|已入库/.test(row.arrival||'')?Number(row.total):0;
};

ctx.scSummary = function scSummary(row){
  const requests=ctx.ppRequests(row),records=ctx.ppRecords(row).filter(r=>!r.void),paid=records.reduce((s,r)=>s+ctx.ppCents(ctx.ppAllocatedAmount(r,row)),0);
  const reserved=requests.reduce((s,r)=>s+(ctx.scActive(r)?Math.max(0,ctx.ppCents(ctx.ppAllocatedAmount(r,row))-ctx.scTransactions(r).reduce((a,t)=>a+ctx.ppCents(ctx.ppAllocatedAmount(t,row)),0)):0),0);
  const adjustment=ctx.ppCents(ctx.fmSum(ctx.scAdjustments(row))),total=ctx.ppCents(row.total),net=Math.max(0,total-adjustment),p=ctx.scPolicy(row);
  const retention=!p.retentionDate||p.retentionDate>ctx.currentDateISO()?Math.round(net*Number(p.retentionPercent)/100):0;
  const returnAmount=ctx.scAdjustments(row).filter(a=>a.kind==='退货扣减').reduce((s,a)=>s+ctx.ppCents(a.amount),0),afterReturns=Math.max(0,total-returnAmount);
  const accepted=afterReturns?Math.min(net,Math.round(Math.min(afterReturns,ctx.ppCents(ctx.scQualified(row)))*net/afterReturns)):0,prepay=Math.round(net*Number(p.prepayPercent)/100);
  const matured=Math.min(net-retention,p.basis==='contract'?(p.contractDue&&p.contractDue<=ctx.currentDateISO()?net:prepay):Math.max(accepted,prepay));
  const refund=Math.max(0,paid-net),received=ctx.ppCents(ctx.fmSum(ctx.scStore().refunds.filter(r=>r.rowKey===row.rowKey&&r.accountSetId===row.accountSetId)));
  return {paid:paid/100,reserved:reserved/100,unpaid:Math.max(0,net-paid)/100,available:Math.max(0,matured-paid-reserved)/100,
    balance:Math.max(0,net-paid-reserved)/100,netTotal:net/100,adjustment:adjustment/100,retention:retention/100,qualified:accepted/100,
    refund:Math.max(0,refund-received)/100,refundReceived:received/100,paidFull:net<=paid,requests,records,
    invoicePending:ctx.fmRowRequests(row).filter(r=>!['withdrawn','returned','cancelled'].includes(r.status)&&ctx.fmPaymentInvoiceStatus(r)!=='财务已核对')};
};

ctx.scAssertWrite = function scAssertWrite(record){if(!ctx.ensureSpecificAccountForWrite('采购结算')||!record||record.accountSetId!==ctx.selectedAccountSet)throw new Error('请在该记录所属帐套操作。');};

ctx.scSave = function scSave(){if(!ctx.persistProcurementPayments())throw new Error('保存失败，变更已撤回。');};

ctx.scTransition = function scTransition(id,action,reason=''){
  const r=ctx.paymentState.requests.find(x=>x.id===id);ctx.scAssertWrite(r);
  if(action==='withdraw'){
    if(!ctx.scOwn(r)||r.status!=='pool'||ctx.scPaid(r)>0)throw new Error('仅申请人可在财务受理前撤回，已付款申请须保留。');
    r.status='withdrawn';ctx.scLog(r,'撤回申请',reason||'申请人撤回');
  }else if(action==='return'){
    if(!ctx.scFinance()||!ctx.scActive(r)||ctx.scPaid(r)>0||!reason.trim())throw new Error('财务退回须填写原因；已部分付款请继续登记或纠正流水。');
    r.status='returned';r.returnReason=reason.trim();ctx.scLog(r,'财务退回',reason.trim());
  }else if(action==='accept'){
    if(!ctx.scFinance()||r.status!=='pool')throw new Error('只有待核对申请可受理。');
    ctx.scCheckPayable(r);r.status='running';ctx.scLog(r,'财务受理','资料及收款信息已核对');
  }else throw new Error('无效操作。');
  ctx.scSave();return r;
};

ctx.scRequestRow = function scRequestRow(r){return ctx.ppAllRows().find(x=>x.rowKey===r.rowKey||r.sourceKey&&x.sourceKey===r.sourceKey||!r.sourceKey&&x.orderId===r.orderIds?.[0]);};

ctx.scCheckPayable = function scCheckPayable(r){
  if(r.allocationNeedsReview)throw new Error('历史多单申请须先确认逐单金额。');
  if(!r.account?.trim()||r.account==='供应商对公账户')throw new Error('请先退回申请，补充真实收款账户。');
  if(r.kind==='non_order')return;
  if(r.kind==='order'){
    const row=ctx.scRequestRow(r);if(!row)throw new Error('找不到来源采购单。');
    if(r.contractVersion&&row.contractVersion!==r.contractVersion)throw new Error('采购单版本已变化，请退回后重新申请。');
    const s=ctx.ppSummary(row);if(ctx.ppCents(ctx.scRemaining(r))>ctx.ppCents(s.available)+ctx.ppCents(ctx.scReservation(r)))throw new Error('合格入库或退货金额已变化，本申请超过当前可付金额。');
  }
  if(r.invoiceRequiredLater){
    if(r.kind==='expense'){
      const expense=ctx.fmExpense(r.expenseId);if(!expense?.invoiceLaterApprovedAt||!ctx.scFinance())throw new Error('辅费先付后票须经财务批准。');
    }
    if(!ctx.fmValidDate(r.invoiceDue)||!r.invoiceOwner)throw new Error('先付后票须明确补票日期和责任人。');
  }else if(ctx.fmPaymentInvoiceStatus(r)!=='财务已核对')throw new Error('请先核对关联发票原件，再登记付款。');
};

ctx.scRegisterPayment = function scRegisterPayment(id,fields){
  const r=ctx.paymentState.requests.find(x=>x.id===id);ctx.scAssertWrite(r);
  if(!ctx.scFinance()||!['running','partial'].includes(r.status))throw new Error('财务受理后才能登记付款。');
  ctx.scCheckPayable(r);
  if(!ctx.fmValidAmount(fields.amount)||ctx.ppCents(fields.amount)>ctx.ppCents(ctx.scRemaining(r)))throw new Error('实际付款须大于 0 且不超过申请剩余金额。');
  if(!ctx.fmValidDate(fields.date)||fields.date>ctx.currentDateISO()||!fields.voucher?.trim())throw new Error('请填写有效的付款日期和银行凭证。');
  if(ctx.paymentState.records.some(t=>!t.void&&t.accountSetId===r.accountSetId&&t.voucher===fields.voucher.trim()))throw new Error('该银行凭证已登记，请勿重复提交。');
  const idNew=ctx.fmId('MJ-FKLS',ctx.paymentState.records),record={...structuredClone(r),id:idNew,requestId:r.id,amount:Number(fields.amount),status:'done',
    paymentDate:fields.date,voucher:fields.voucher.trim(),paymentMethod:fields.method||r.paymentMethod,note:fields.note||r.note,registeredBy:ctx.currentActorName(),registeredAt:ctx.currentTimeText()};
  if(r.amountByOrder)record.amountByOrder=ctx.scAllocateActual(r,record.amount);
  ctx.paymentState.records.unshift(record);r.status=ctx.scRemaining(r)>0?'partial':'done';r.financeDate=fields.date;r.voucher=record.voucher;
  ctx.scLog(r,'登记实际付款',`${idNew} · ${ctx.ppMoney(record.amount)} · ${record.voucher}`);ctx.scSave();return record;
};

ctx.scCorrection = function scCorrection(id,fields){
  const record=ctx.paymentState.records.find(r=>r.id===id);ctx.scAssertWrite(record);
  if(!ctx.scFinance()||record.void||!fields.reason?.trim()||!ctx.fmValidAmount(fields.amount)||!ctx.fmValidDate(fields.date)||fields.date>ctx.currentDateISO()||!fields.voucher?.trim())throw new Error('请填写有效更正金额、日期、凭证和更正原因。');
  const r=ctx.paymentState.requests.find(r=>r.id===(record.requestId||record.id));if(!r)throw new Error('历史独立流水请保留并先核实关联申请。');
  const other=ctx.ppCents(ctx.scPaid(r))-ctx.ppCents(record.amount);if(other+ctx.ppCents(fields.amount)>ctx.ppCents(r.amount))throw new Error('更正后超出申请总额。');
  if(ctx.paymentState.records.some(x=>x.id!==id&&!x.void&&x.accountSetId===record.accountSetId&&x.voucher===fields.voucher.trim()))throw new Error('该凭证已用于其他流水。');
  record.void=true;record.correctedAt=ctx.currentTimeText();record.correctionReason=fields.reason.trim();
  const next={...structuredClone(record),id:ctx.fmId('MJ-FKLS',ctx.paymentState.records),requestId:r.id,void:false,replaces:id,amount:Number(fields.amount),voucher:fields.voucher.trim(),paymentDate:fields.date};
  if(r.amountByOrder)next.amountByOrder=ctx.scAllocateActual(r,next.amount,id);
  ctx.paymentState.records.unshift(next);r.status=ctx.scRemaining(r)>0?'partial':'done';ctx.scLog(r,'更正付款流水',`${id} → ${next.id}；${fields.reason.trim()}`);ctx.scSave();return next;
};
}
