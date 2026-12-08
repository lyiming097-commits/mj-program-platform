// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.fmExpenseSummary = function fmExpenseSummary(expense,rowKey="") {
      const allocations=(expense.allocations||[]).filter(link=>!rowKey||link.rowKey===rowKey),total=rowKey ? ctx.fmSum(allocations) : Number(expense.amount);
      const requests=ctx.fmAllPayments().filter(item=>item.kind==="expense"&&item.expenseId===expense.id&&(!rowKey||item.expenseRowKey===rowKey));
      const paid=ctx.fmSum(requests.filter(item=>item.status==="done"||ctx.paymentState.records.some(r=>r.id===item.id))),reserved=ctx.fmSum(requests.filter(item=>item.status!=="done"&&!ctx.paymentState.records.some(r=>r.id===item.id)));
      return {total,paid,reserved,available:Math.max(0,ctx.ppCents(total)-ctx.ppCents(paid)-ctx.ppCents(reserved))/100,requests};
    };

ctx.fmExpenseStatus = function fmExpenseStatus(expense){return ctx.ppCents(ctx.fmExpenseCoverage(expense))>=ctx.ppCents(expense.amount)?"发票齐全":"待收票 / 补原件";};

ctx.fmInvoicesFor = function fmInvoicesFor(target) {return ctx.fmScopedInvoices().filter(invoice=>(invoice.links||[]).some(link=>ctx.fmTarget(link)===target));};

ctx.fmLinkLabel = function fmLinkLabel(link) {
      if(link.kind==="expense"){const expense=ctx.fmExpense(link.expenseId);return `${expense?.category||"辅费"} · ${link.expenseId}`;}
      const row=ctx.ppAllRows().find(row=>row.rowKey===link.rowKey);
      return row ? `${row.contractNumber} · ${row.name}` : `${link.contractNumber||link.orderId||link.rowKey}${link.orderName?` · ${link.orderName}`:""}`;
    };

ctx.fmOpenExpenseEditor = function fmOpenExpenseEditor(id="") {
      if(!ctx.ensureSpecificAccountForWrite("辅费维护"))return;
      const original=id?ctx.fmExpense(id):null;if(original&&!ctx.purchaseRecordInCurrentAccount(original))return;
      const owner=ctx.selectedAccountSet,used=original&&ctx.fmExpenseSummary(original).requests.some(r=>ctx.scActive(r)||ctx.scPaid(r)>0),linked=original&&ctx.fmInvoicesFor(`expense:${id}`).length;
      const draft=original?structuredClone(original):{category:"运输费用",supplier:"",amount:"",note:"",account:"",bank:"",settlement:"现付",monthDays:30,paymentMethod:"银行转账",allocations:[]};
      const selection=new Map(draft.allocations.map(link=>[link.rowKey,{...link}])),dialog=ctx.fmDialog("financeExpenseEditor",original?"辅费详情":"登记辅费",used?"已申请付款的辅费金额、收款方和分摊已锁定。":"填写服务商和实际收款方，再分摊到采购单；发票可稍后从发票库关联。");
      dialog.querySelector(".pp-dialog-body").innerHTML=`<form id="fmExpenseForm"><div class="pp-form"><label>费用类别<select name="category" ${used?"disabled":""}>${[...new Set([draft.category,...ctx.closeoutFinanceSettings().categories])].map(v=>`<option ${v===draft.category?"selected":""}>${ctx.escapeHtml(v)}</option>`).join("")}</select></label><label>辅费金额 *<input name="amount" required type="number" min="0.01" step="0.01" value="${draft.amount}" ${used||linked?"readonly":""}></label><label>服务商 / 开票方 *<input name="supplier" required value="${ctx.escapeHtml(draft.supplier)}" ${used||linked?"readonly":""}><small>例如运输公司、卸货服务商。</small></label><label>收款账户<input name="account" value="${ctx.escapeHtml(draft.account)}"><small>付款申请前须填妥。</small></label><label>开户银行<input name="bank" value="${ctx.escapeHtml(draft.bank)}"></label><label>结算约定<select name="settlement">${["现付","月结","承兑"].map(v=>`<option ${v===draft.settlement?"selected":""}>${v}</option>`).join("")}</select></label><label>月结账期（天）<input name="monthDays" type="number" min="1" max="365" value="${draft.monthDays||30}"></label><label>支付方式<select name="paymentMethod">${(ctx.appSettings.paymentMethods||ctx.defaultAppSettings.paymentMethods).map(v=>`<option ${v===draft.paymentMethod?"selected":""}>${ctx.escapeHtml(v)}</option>`).join("")}</select></label><label class="full">费用说明<textarea name="note">${ctx.escapeHtml(draft.note)}</textarea></label></div><section class="fm-section"><h4>采购单分摊</h4><p>一笔费用可分摊到多个采购单，合计不得超过费用金额。</p><input type="search" class="fm-search" data-fm-expense-links-query placeholder="搜索采购单、供应商"><div class="fm-list" data-fm-expense-links></div></section><p class="pp-error" role="alert" hidden></p><footer class="pp-dialog-foot"><button class="primary" type="submit">保存辅费</button></footer></form>`;
      const form=dialog.querySelector("form"),rows=ctx.ppAllRows();
      function links(){const query=form.querySelector("[data-fm-expense-links-query]").value;form.querySelector("[data-fm-expense-links]").innerHTML=rows.filter(r=>ctx.paymentFuzzyMatches([r.contractNumber,r.name,r.supplier].join(" "),query)).map(row=>`<div class="fm-choice"><input type="checkbox" data-fm-exp-link="${ctx.escapeHtml(row.rowKey)}" ${selection.has(row.rowKey)?"checked":""} ${used?"disabled":""} aria-label="分摊至${ctx.escapeHtml(row.contractNumber)}"><span>${ctx.escapeHtml(row.contractNumber)}<small>${ctx.escapeHtml(row.name)} · ${ctx.escapeHtml(row.supplier)}</small></span><input type="number" min="0.01" step="0.01" data-fm-exp-amount="${ctx.escapeHtml(row.rowKey)}" value="${selection.get(row.rowKey)?.amount||""}" ${!selection.has(row.rowKey)||used?"disabled":""} aria-label="辅费分摊金额"></div>`).join("")||"暂无采购单";
        form.querySelectorAll("[data-fm-exp-link]").forEach(input=>ctx.handle(input, 'onchange', ()=>{const row=rows.find(r=>r.rowKey===input.dataset.fmExpLink);if(input.checked)selection.set(row.rowKey,{rowKey:row.rowKey,orderId:row.orderId,orderName:row.name,supplier:row.supplier,buyer:row.buyer,amount:0});else selection.delete(row.rowKey);links();}));
        form.querySelectorAll("[data-fm-exp-amount]").forEach(input=>ctx.handle(input, 'oninput', ()=>selection.get(input.dataset.fmExpAmount).amount=Number(input.value)));}
      links();ctx.handle(form.querySelector("[data-fm-expense-links-query]"), 'oninput', links);
      ctx.handle(form, 'onsubmit', event=>{event.preventDefault();try{
        if(owner!==ctx.selectedAccountSet||ctx.isConsolidatedAccountView())throw new Error("帐套已变更，请重新打开。");
        const record={...draft,id:original?.id||ctx.fmId("MJ-CGFY",ctx.purchaseExpenseTasks),payee:form.elements.payee?.value.trim()||form.elements.supplier.value.trim(),invoiceLater:(form.elements.invoiceLater?.checked),invoiceLaterReason:form.elements.invoiceLaterReason?.value.trim()||"",invoiceDue:form.elements.invoiceDue?.value||"",invoiceOwner:form.elements.invoiceOwner?.value.trim()||"",category:form.elements.category.value,supplier:form.elements.supplier.value.trim(),amount:Number(form.elements.amount.value),account:form.elements.account.value.trim(),bank:form.elements.bank.value.trim(),settlement:form.elements.settlement.value,monthDays:Number(form.elements.monthDays.value),paymentMethod:form.elements.settlement.value==="承兑"?"承兑汇票":form.elements.paymentMethod.value,note:form.elements.note.value.trim(),allocations:[...selection.values()],accountSetId:owner,createdAt:original?.createdAt||ctx.currentTimeText(),createdBy:original?.createdBy||ctx.currentActorName(),registeredAt:original?.registeredAt||ctx.currentDateISO()};
        if(!record.supplier||!ctx.fmValidAmount(record.amount))throw new Error("请填写实际收款方及有效的辅费金额。");
        if(record.settlement==="月结"&&(!Number.isInteger(record.monthDays)||record.monthDays<1||record.monthDays>365))throw new Error("月结账期须为 1 至 365 天。");
        if(record.allocations.some(l=>!rows.some(r=>r.rowKey===l.rowKey)||!ctx.fmValidAmount(l.amount))||ctx.ppCents(ctx.fmSum(record.allocations))>ctx.ppCents(record.amount))throw new Error("请检查分摊金额，合计不能超过费用总额。");
        if(original&&(used||linked)&&(record.supplier!==original.supplier||record.amount!==original.amount))throw new Error("已关联发票或付款的辅费不能修改金额与收款方。");
        if(used&&JSON.stringify(record.allocations)!==JSON.stringify(original.allocations))throw new Error("已申请付款的辅费不能修改分摊。");
        if(used&&record.payee!==(original.payee||original.supplier))throw new Error("已申请付款的辅费不能修改收款人。"); if(original&&(record.invoiceLater!==!!original.invoiceLater||record.invoiceDue!==(original.invoiceDue||"")||record.invoiceOwner!==(original.invoiceOwner||"")||record.invoiceLaterReason!==(original.invoiceLaterReason||""))){delete record.invoiceLaterApprovedAt;delete record.invoiceLaterApprovedBy;} if(original)ctx.purchaseExpenseTasks.splice(ctx.purchaseExpenseTasks.findIndex(e=>e.id===original.id),1,record);else ctx.purchaseExpenseTasks.unshift(record);
        if(!ctx.persistProcurementPayments())throw new Error("辅费保存失败，本次变更已撤回。");
        dialog.close();ctx.renderPurchaseExpenseView();ctx.showToast("辅费已保存，可从发票库关联发票。");
      }catch(error){ctx.fmError(form,error);}});dialog.showModal();
    };

ctx.fmOpenExpenseInvoice = function fmOpenExpenseInvoice(id) {
      const expense=ctx.fmExpense(id);if(!expense||!ctx.ensureSpecificAccountForWrite("关联辅费发票")||!ctx.purchaseRecordInCurrentAccount(expense))return;
      const owner=ctx.selectedAccountSet,dialog=ctx.fmDialog("financeExpenseInvoices","关联辅费发票",`${expense.category} · ${expense.supplier} · ${ctx.ppMoney(expense.amount)}`);
      const candidates=ctx.fmScopedInvoices().filter(i=>i.supplier===expense.supplier&&i.purpose!=="goods"),target=`expense:${id}`;
      dialog.querySelector(".pp-dialog-body").innerHTML=`<form><p class="fm-caption">从发票库选择同一开票方的辅费发票，填写本费用分摊金额。</p><div class="fm-list">${candidates.map(i=>{const amount=ctx.fmInvoiceAllocated(i,target);return `<div class="fm-choice"><input type="checkbox" data-fm-attach-invoice="${ctx.escapeHtml(i.id)}" ${amount?"checked":""}><span>${ctx.escapeHtml(i.invoiceNo)} · ${ctx.ppMoney(i.totalAmount)}<small>${ctx.escapeHtml(ctx.fmInvoiceStatus(i))}</small></span><input type="number" step="0.01" min="0.01" data-fm-attach-amount="${ctx.escapeHtml(i.id)}" value="${amount||""}" ${amount?"":"disabled"} aria-label="发票分摊至本辅费金额"></div>`;}).join("")||"该服务商暂无辅费发票"}</div><p class="pp-error" role="alert" hidden></p><footer class="pp-dialog-foot"><button type="button" class="secondary" data-fm-quick-expense-invoice>新增发票</button><button type="submit" class="primary">保存关联</button></footer></form>`;
      const form=dialog.querySelector("form");form.querySelectorAll("[data-fm-attach-invoice]").forEach(input=>ctx.handle(input, 'onchange', ()=>form.querySelector(`[data-fm-attach-amount="${CSS.escape(input.dataset.fmAttachInvoice)}"]`).disabled=!input.checked));
      ctx.handle(form.querySelector("[data-fm-quick-expense-invoice]"), 'onclick', ()=>ctx.fmOpenInvoiceEditor({supplier:expense.supplier,purpose:"expense",onSaved:()=>{dialog.close();ctx.fmOpenExpenseInvoice(id);}}));
      ctx.handle(form, 'onsubmit', event=>{event.preventDefault();try{
        if(owner!==ctx.selectedAccountSet||!ctx.purchaseRecordInCurrentAccount(expense))throw new Error("帐套已变更，请重新打开。");
        const changes=candidates.map(original=>{const selected=form.querySelector(`[data-fm-attach-invoice="${CSS.escape(original.id)}"]`).checked,amount=Number(form.querySelector(`[data-fm-attach-amount="${CSS.escape(original.id)}"]`).value),record=structuredClone(original);record.links=record.links.filter(l=>ctx.fmTarget(l)!==target);if(selected)record.links.push({kind:"expense",expenseId:id,amount});return{original,record};});
        const total=changes.reduce((s,c)=>s+ctx.ppCents(ctx.fmInvoiceAllocated(c.record,target)),0);if(total>ctx.ppCents(expense.amount))throw new Error("关联发票金额合计超过辅费金额。");
        changes.forEach(({original,record})=>ctx.fmValidateInvoice(record,ctx.fmInvoice(original.id)));
        changes.forEach(({original,record})=>ctx.purchaseInvoiceRecords.splice(ctx.purchaseInvoiceRecords.findIndex(i=>i.id===original.id),1,record));
        if(!ctx.persistProcurementPayments())throw new Error("保存失败，关联已撤回。");dialog.close();ctx.renderPurchaseExpenseView();ctx.showToast("发票已关联辅费，并随订单付款申请提供财务。");
      }catch(error){ctx.fmError(form,error);}});dialog.showModal();
    };

ctx.openProcurementPaymentApplication = function openProcurementPaymentApplication(rowKey = "") {
      const rows = ctx.ppAllRows();
      const row = rows.find(item => item.rowKey === rowKey || item.sourceKey === rowKey)
        || (!rowKey ? rows.find(item => item.canApply && ctx.ppSummary(item).available > 0) || rows[0] : null);
      if (!row) {
        const dialog = ctx.ppDialog("申请付款", "选择采购订单后申请付款。");
        dialog.querySelector(".pp-dialog-body").innerHTML = `<p class="pp-guidance" role="status">${rows.length ? "所选采购单已变更，请关闭后重新选择。" : "当前帐套暂无采购单。请先创建采购订单，或切换到有采购单的公司帐套。"}</p><footer class="pp-dialog-foot"><button type="button" class="secondary" data-pp-empty-close>关闭</button></footer>`;
        ctx.listen(dialog.querySelector("[data-pp-empty-close]"), "click", () => dialog.close());
        if (!dialog.open) dialog.showModal();
        return;
      }
      const s = ctx.ppSummary(row);
      ctx.ppDraft = { rowKey: row.rowKey, scenario: row.arrived ? "payable" : "prepay",
        amount: s.available.toFixed(2), dueDate: ctx.currentDateISO(), settlement: ctx.ppSettlement(row), monthDays: /月结\s*(\d+)/.exec(row.settlement || "")?.[1] || "30",
        paymentMethod: row.paymentMethod || "银行转账", account: row.supplierAccount || "供应商对公账户", bank: row.supplierBank || "", note: "",
        invoiceNo: row.invoiceNo || "", warehouseNo: row.warehouseNo || "", invoiceDue: "", attachmentData: {}, contractVersion: row.contractVersion,
        invoiceIds: [], expenseDrafts: {} };
      ctx.ppRenderApplication();
    };

ctx.ppRenderApplication = function ppRenderApplication() {
      const row = ctx.ppAllRows().find(item => item.rowKey === ctx.ppDraft.rowKey); if (!row) return;
      const s = ctx.ppSummary(row), scenario = ctx.ppDraft.scenario;
      const blockedReason = ctx.ppApplicationBlockedReason(row);
      const invoiceRequired = scenario === "payable";
      const dialog = ctx.ppDialog("申请付款", "采购提交申请，财务按关联采购订单及付款依据处理。");
      dialog.querySelector(".pp-dialog-body").innerHTML = `<form id="ppApplicationForm">
        <div class="pp-application-source"><small>采购单来源 · ${ctx.escapeHtml(row.sourceOriginType||"采购需求")}</small><strong>${ctx.escapeHtml(row.sourceOrderNo||row.orderId)}</strong><span>${ctx.escapeHtml(row.sourceOriginKind==="sales"?`客户：${row.sourceCustomer||"待补充客户信息"}`:`需求：${row.sourceDepartment||row.sourceOwner||row.sourceOrderName||"内部采购"}`)}</span></div>
        <div class="pp-form"><label class="full">选择采购订单<select name="rowKey" aria-label="选择采购订单">${ctx.ppAllRows().map(item => `<option value="${ctx.escapeHtml(item.rowKey)}" ${item.rowKey === row.rowKey ? "selected" : ""}>${ctx.escapeHtml(item.contractNumber)} · ${ctx.escapeHtml(item.supplier)} · ${ctx.escapeHtml(item.name)}${item.canApply ? "" : " · 暂不可申请"}</option>`).join("")}</select></label></div>
        ${blockedReason ? `<div class="pp-guidance pp-blocked" role="status"><strong>暂不能提交付款申请</strong><p>${ctx.escapeHtml(blockedReason)}</p><small>您可以查看申请内容，或从上方选择其他采购订单。</small></div>` : ""}
        <div class="pp-facts">${[["采购人员",row.buyer],["供应商",row.supplier],["采购金额",ctx.ppMoney(row.total)],["已支付",ctx.ppMoney(s.paid)],["申请中",ctx.ppMoney(s.reserved)],["可申请金额",ctx.ppMoney(s.available)]].map(([label,value]) => `<div><small>${label}</small><strong>${ctx.escapeHtml(value)}</strong></div>`).join("")}</div>
        <div class="pp-scenarios">${Object.entries(ctx.ppScenarios).map(([id,item]) => `<button type="button" class="pp-scenario ${scenario === id ? "active" : ""}" aria-pressed="${scenario === id}" data-pp-scenario="${id}"><strong>${item.label}</strong><small>${item.hint}</small></button>`).join("")}</div>
        <p class="pp-guidance">${ctx.ppScenarios[scenario].guide}</p>
        <div class="pp-form">
          <label>货款申请金额 *<input name="amount" type="number" min="0" max="${s.available}" step="0.01" required value="${ctx.escapeHtml(ctx.ppDraft.amount)}"><small>只付辅费时填写 0，货款与辅费分别记账。</small></label>
          <label>期望付款日期 *<input name="dueDate" type="date" required min="${ctx.currentDateISO()}" value="${ctx.escapeHtml(ctx.ppDraft.dueDate)}"></label>
          <label>供应商结算约定<select name="settlement">${["现付","月结","承兑"].map(value => `<option ${ctx.ppDraft.settlement === value ? "selected" : ""}>${value}</option>`).join("")}</select></label>
          ${ctx.ppDraft.settlement === "月结" ? `<label>月结账期（天） *<input name="monthDays" type="number" min="1" max="365" step="1" required value="${ctx.escapeHtml(ctx.ppDraft.monthDays)}"><small>期望付款日期按与供应商确认的账期填写。</small></label>` : `<label>支付方式<select name="paymentMethod">${(ctx.ppDraft.settlement === "承兑" ? ["承兑汇票"] : ctx.appSettings.paymentMethods || ctx.defaultAppSettings.paymentMethods).map(value => `<option ${ctx.ppDraft.paymentMethod === value ? "selected" : ""}>${ctx.escapeHtml(value)}</option>`).join("")}</select></label>`}
          ${ctx.ppDraft.settlement === "月结" ? `<label>支付方式<select name="paymentMethod">${(ctx.appSettings.paymentMethods || ctx.defaultAppSettings.paymentMethods).map(value => `<option ${ctx.ppDraft.paymentMethod === value ? "selected" : ""}>${ctx.escapeHtml(value)}</option>`).join("")}</select></label>` : ""}
          <label>采购订单编号<input readonly value="${ctx.escapeHtml(row.contractNumber)}"><small>自动关联本采购订单，财务按此编号核对。</small></label>
          <label>收款账户 *<input name="account" required value="${ctx.escapeHtml(ctx.ppDraft.account)}"></label><label>开户银行<input name="bank" value="${ctx.escapeHtml(ctx.ppDraft.bank)}"></label>
          ${!invoiceRequired ? `<label>预计补发票日期<input name="invoiceDue" type="date" min="${ctx.currentDateISO()}" value="${ctx.escapeHtml(ctx.ppDraft.invoiceDue)}"><small>预付款后，持续跟踪发票补交。</small></label>` : ""}
          <label class="full">采购订单 / 其他单据附件（可补充）<input name="evidence" type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp,.doc,.docx,.xls,.xlsx"><small>${ctx.ppDraft.attachmentData.evidence?.length ? `已选择：${ctx.escapeHtml(ctx.ppDraft.attachmentData.evidence.map(file=>file.name).join("、"))}` : "采购订单自动关联；发票请从下方发票库选择。"}</small></label>
          <label class="full">付款说明 *<textarea name="note" rows="2" required placeholder="填写付款原因、供应商约定及需要财务关注的事项">${ctx.escapeHtml(ctx.ppDraft.note)}</textarea></label>
        </div>${ctx.fmPaymentEvidenceHtml(row)}<p class="pp-error" role="alert" hidden></p><footer class="pp-dialog-foot"><button type="button" class="secondary" data-pp-cancel>取消</button><button type="submit" class="primary" ${blockedReason ? "disabled" : ""}>提交付款申请</button></footer></form>`;
      const form = dialog.querySelector("form");
      ctx.fmBindApplication(form,row);
      ctx.listen(form, "input", event => { if (event.target.name && event.target.type !== "file") ctx.ppDraft[event.target.name] = event.target.value; });
      ctx.listen(form.elements.evidence, "change", async () => {
        const draft = ctx.ppDraft, button = form.querySelector('[type="submit"]'); button.disabled = true;
        try { draft.attachmentData.evidence = await ctx.ppReadAttachments(form.elements.evidence.files); }
        catch (error) { form.querySelector(".pp-error").textContent = error.message; form.querySelector(".pp-error").hidden = false; form.elements.evidence.value = ""; draft.attachmentData.evidence = []; }
        finally { button.disabled = Boolean(ctx.ppApplicationBlockedReason(row)); }
      });
      ctx.listen(form.elements.rowKey, "change", () => ctx.openProcurementPaymentApplication(form.elements.rowKey.value));
      ctx.listen(form.elements.settlement, "change", () => { ctx.ppDraft.settlement = form.elements.settlement.value; if (ctx.ppDraft.settlement === "承兑") ctx.ppDraft.paymentMethod = "承兑汇票"; ctx.ppRenderApplication(); });
      dialog.querySelectorAll("[data-pp-scenario]").forEach(button => ctx.listen(button, "click", () => { ctx.ppDraft.scenario = button.dataset.ppScenario; ctx.ppDraft.attachmentData = {}; ctx.ppRenderApplication(); }));
      ctx.listen(form.querySelector("[data-pp-cancel]"), "click", () => dialog.close());
      ctx.listen(form, "submit", ctx.ppSubmitApplication);
      if (!dialog.open) dialog.showModal();
    };

ctx.formatPaymentAmount = function formatPaymentAmount(value) {
      const amount = Number(value || 0);
      return `¥${amount.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    };

ctx.paymentOrderTotal = function paymentOrderTotal(order) {
      return ctx.parsePaymentAmount(order?.amount);
    };

ctx.restoreProcurementPaymentSnapshot = function restoreProcurementPaymentSnapshot(snapshot) {
      if (snapshot.version === 3 && Array.isArray(snapshot.invoices) && Array.isArray(snapshot.expenses)) {
        ctx.fmInvoiceExampleVersion=Number(snapshot.invoiceExampleSeedVersion||0);
        ctx.paymentState.requests=structuredClone(snapshot.requests);
        ctx.paymentState.records=structuredClone(snapshot.records);
        ctx.paymentState.settlement=structuredClone(snapshot.settlement||{policies:{},adjustments:[],refunds:[],history:[]});
        ctx.purchaseInvoiceRecords.splice(0,ctx.purchaseInvoiceRecords.length,...structuredClone(snapshot.invoices));
        ctx.purchaseExpenseTasks.splice(0,ctx.purchaseExpenseTasks.length,...structuredClone(snapshot.expenses));
      } else {
        ctx.paymentState.requests=[...(snapshot.requests||[]),...ctx.paymentState.requests.filter(item=>!ctx.fmSources.includes(item.sourceType))];
        ctx.paymentState.records=[...(snapshot.records||[]),...ctx.paymentState.records.filter(item=>!ctx.fmSources.includes(item.sourceType))];
      }
      ctx.fmNormalize(); ctx.fmSyncOrderEntries();
    };

ctx.fmInstallExampleOrders = function fmInstallExampleOrders() {
      ctx.fmInvoiceExampleSeed.orders.forEach(order=>{
        if(!ctx.orders.some(item=>item.id===order.id))ctx.orders.push(structuredClone(order));
      });
    };

ctx.fmNormalize = function fmNormalize() {
      ctx.purchaseInvoiceRecords.forEach(invoice => {
        invoice.originalFiles ||= [];
        invoice.purpose ||= "goods";
        if (!invoice.links) {
          const grouped=new Map();
          (invoice.allocations || []).forEach(line => {const key=`order:${line.orderId}`; grouped.set(key,(grouped.get(key)||0)+ctx.ppCents(line.amount));});
          invoice.links=[...grouped].map(([rowKey,amount])=>({kind:"order",rowKey,amount:amount/100}));
        }
      });
      ctx.purchaseExpenseTasks.forEach(expense => {
        expense.allocations ||= [];
        expense.allocations.forEach(link => link.rowKey ||= `order:${link.orderId}`);
        expense.account ||= ""; expense.bank ||= ""; expense.settlement ||= "现付"; expense.paymentMethod ||= "银行转账";
      });
    };

ctx.fmMigrateEvidence = function fmMigrateEvidence() {
      ctx.fmAllPayments().filter(item=>ctx.fmSources.includes(item.sourceType)&&item.kind==="order"&&!item.invoiceIds?.length&&item.invoiceNo).forEach(request=>{
        const files=request.attachmentData?.invoice || (request.scenario==="payable" ? request.attachmentData?.evidence : []) || [];
        const rowKey=request.sourceKey ? `contract:${request.sourceKey}` : `order:${request.orderIds?.[0]}`;
        let invoice=ctx.purchaseInvoiceRecords.find(item=>item.accountSetId===request.accountSetId&&item.invoiceNo===request.invoiceNo&&item.supplier===request.supplier);
        if (!invoice) {
          invoice={id:`MIG-${request.id}`,invoiceNo:request.invoiceNo,supplier:request.supplier,accountSetId:request.accountSetId,
            invoiceDate:request.invoiceDate||"",totalAmount:Number(request.amount),purpose:"goods",invoiceType:"待确认",note:"由原付款附件迁入，请核对发票金额、日期及关联。",
            originalFiles:structuredClone(files),links:[{kind:"order",rowKey,amount:Number(request.amount)}],allocations:[],createdAt:request.requestDate,createdBy:request.requester,needsConfirmation:true};
          ctx.purchaseInvoiceRecords.push(invoice);
        }
        request.invoiceIds=[invoice.id]; request.invoiceReview="pending";
        const record=ctx.paymentState.records.find(item=>item.id===request.id); if(record)Object.assign(record,{invoiceIds:[invoice.id],invoiceReview:"pending"});
      });
    };

ctx.fmSyncOrderEntries = function fmSyncOrderEntries() {
      ctx.orders.forEach(order=>{
        order.invoiceEntries=(order.invoiceEntries||[]).filter(entry=>!ctx.purchaseInvoiceRecords.some(invoice=>invoice.id===entry.invoiceId));
        ctx.purchaseInvoiceRecords.forEach(invoice=>(invoice.links||[]).filter(link=>link.kind==="order"&&link.rowKey===`order:${order.id}`).forEach((link,index)=>order.invoiceEntries.push({id:`INV-${invoice.id}-${index}`,invoiceId:invoice.id,invoiceNo:invoice.invoiceNo,supplier:invoice.supplier,amount:link.amount,lineIndex:0,time:invoice.invoiceDate,by:invoice.createdBy,note:invoice.note})));
        order.expenseEntries=(order.expenseEntries||[]).filter(entry=>!ctx.purchaseExpenseTasks.some(expense=>expense.id===(entry.expenseId||entry.taskId)));
        ctx.purchaseExpenseTasks.forEach(expense=>(expense.allocations||[]).filter(link=>link.rowKey===`order:${order.id}`).forEach((link,index)=>order.expenseEntries.push({id:`EXP-${expense.id}-${index}`,expenseId:expense.id,taskId:expense.id,subject:expense.category,category:expense.category,supplier:expense.supplier,amount:link.amount,time:expense.registeredAt,by:expense.createdBy,note:expense.note})));
      });
      ctx.purchaseInvoiceRecords.forEach(invoice=>invoice.allocations=(invoice.links||[]).filter(link=>link.kind==="order"&&link.rowKey.startsWith("order:")).map(link=>({orderId:link.rowKey.slice(6),lineIndex:0,amount:link.amount,matchedAt:invoice.createdAt,matchedBy:invoice.createdBy})));
    };

ctx.fmSnapshot = function fmSnapshot() {
      return structuredClone({version:3,settlement:ctx.paymentState.settlement||null,invoiceExampleSeedVersion:ctx.fmInvoiceExampleVersion,requests:ctx.paymentState.requests,records:ctx.paymentState.records,invoices:ctx.purchaseInvoiceRecords,expenses:ctx.purchaseExpenseTasks});
    };

ctx.fmAddInvoiceExamples = function fmAddInvoiceExamples() {
      if(ctx.fmInvoiceExampleVersion>=ctx.fmInvoiceExampleSeed.version)return false;
      ctx.fmInvoiceExampleSeed.expenses.forEach(expense=>{
        if(!ctx.purchaseExpenseTasks.some(item=>item.id===expense.id))ctx.purchaseExpenseTasks.push(structuredClone(expense));
      });
      ctx.fmInvoiceExampleSeed.invoices.forEach(invoice=>{
        const exists=ctx.purchaseInvoiceRecords.some(item=>item.id===invoice.id || item.accountSetId===invoice.accountSetId&&item.supplier===invoice.supplier&&item.invoiceNo===invoice.invoiceNo);
        if(!exists)ctx.purchaseInvoiceRecords.push(structuredClone(invoice));
      });
      ctx.fmInvoiceExampleVersion=ctx.fmInvoiceExampleSeed.version;
      ctx.fmNormalize();return true;
    };

ctx.persistProcurementPayments = function persistProcurementPayments() {
      try {
        const snapshot=ctx.fmSnapshot();
        ctx.localStorage.setItem(ctx.procurementPaymentStorageKey,JSON.stringify(snapshot));
        ctx.procurementPaymentSavedState=snapshot; ctx.fmSyncOrderEntries(); ctx.renderNav(); return true;
      } catch (_) {
        ctx.restoreProcurementPaymentSnapshot(ctx.procurementPaymentSavedState);
        ctx.showToast("保存失败，本次变更已撤回。请减少附件大小后重试。"); return false;
      }
    };

ctx.purchaseInvoiceRecordInCurrentAccount = function purchaseInvoiceRecordInCurrentAccount(record) {
      if (ctx.isConsolidatedAccountView()) return true;
      if (record?.accountSetId) return record.accountSetId === ctx.selectedAccountSet;
      const linkedOrder = (record?.allocations || [])
        .map(allocation => ctx.orders.find(order => order.id === allocation.orderId))
        .find(Boolean);
      return linkedOrder ? ctx.orderInCurrentAccount(linkedOrder) : true;
    };

ctx.ppValidateFields = function ppValidateFields(row, fields) {
      const s = ctx.ppSummary(row), amount = Number(fields.amount);
      if (!ctx.ppScenarios[fields.scenario]) throw new Error("请选择付款类型。");
      if (!row.canApply) throw new Error(row.blockedReason || "采购订单尚未审批通过。");
      if (!Number.isFinite(amount) || amount <= 0 || Math.abs(amount * 100 - ctx.ppCents(amount)) > 0.000001) throw new Error("申请金额须大于 0，最多两位小数。");
      if (ctx.ppCents(amount) > ctx.ppCents(s.available)) throw new Error("申请金额超过可申请余额，请勿重复申请。");
      if (!fields.account.trim() || !fields.note.trim()) throw new Error("请填写收款账户和付款说明。");
      if (!/^\d{4}-\d{2}-\d{2}$/.test(fields.dueDate) || !Number.isFinite(Date.parse(fields.dueDate)) || new Date(fields.dueDate).toISOString().slice(0,10) !== fields.dueDate || fields.dueDate < ctx.currentDateISO()) throw new Error("请填写有效的期望付款日期，不能早于今天。");
      if (fields.settlement === "月结" && (!Number.isInteger(Number(fields.monthDays)) || Number(fields.monthDays) < 1 || Number(fields.monthDays) > 365)) throw new Error("请填写 1 至 365 天的月结账期。");
      if (fields.scenario === "payable" && !row.arrived) throw new Error("应付须已到货，并从发票库提供采购发票及原件。");
      if (fields.scenario === "prepay" && row.arrived) throw new Error("本采购单已到货，请选择应付申请。");
    };

ctx.fmSubmitBatch = function fmSubmitBatch(row,fields,validated) {
      const requests=[],amount=Number(fields.amount),batchId=ctx.fmId("MJ-FKPC",ctx.paymentState.requests.map(r=>({id:r.batchId}))),batchTotal=(ctx.ppCents(amount)+validated.expenses.reduce((s,e)=>s+ctx.ppCents(e.draft.amount),0))/100;
      if(amount>0){
        let request=row.sourceKey ? ctx.prepareProcurementPayment(row.sourceKey,fields) : {kind:"order",sourceType:"procurement-table",orderIds:[row.orderId],supplier:row.supplier,buyer:row.buyer,requester:ctx.currentActorName(),amount,accountSetId:ctx.selectedAccountSet,status:"pool",requestDate:ctx.currentDateISO(),financeDate:"",voucher:"",paymentMethod:fields.paymentMethod,account:fields.account,bank:fields.bank,note:fields.note,dueDate:fields.dueDate};
        Object.assign(request,{scenario:fields.scenario,settlement:fields.settlement,monthDays:fields.settlement==="月结"?Number(fields.monthDays):null,contractNumber:row.contractNumber,sourceSnapshot:request.sourceSnapshot||{...row},invoiceRequiredLater:!validated.goodsUsages.length,invoiceDue:fields.invoiceDue,attachmentData:fields.attachmentData,paidAtApplication:ctx.ppSummary(row).paid,rowKey:row.rowKey,paymentPurpose:"goods",...ctx.fmEvidenceFields(validated.goodsUsages)});
        requests.push(request);
      }
      validated.expenses.forEach(({expense,draft,usages})=>requests.push({kind:"expense",sourceType:"procurement-expense",expenseId:expense.id,expenseRowKey:row.rowKey,rowKey:row.rowKey,paymentPurpose:"expense",orderIds:[row.orderId],contractNumber:row.contractNumber,sourceSnapshot:{...row},supplier:expense.supplier,buyer:row.buyer,requester:ctx.currentActorName(),amount:Number(draft.amount),accountSetId:ctx.selectedAccountSet,status:"pool",requestDate:ctx.currentDateISO(),dueDate:fields.dueDate,financeDate:"",voucher:"",account:draft.account.trim(),bank:draft.bank||"",settlement:draft.settlement,monthDays:draft.settlement==="月结"?Number(draft.monthDays):null,paymentMethod:draft.settlement==="承兑"?"承兑汇票":draft.paymentMethod,note:`${expense.category} · ${expense.id}；${fields.note}`,invoiceRequiredLater:!usages.length,invoiceDue:expense.invoiceDue,invoiceOwner:expense.invoiceOwner,payee:expense.payee||expense.supplier,warehouseNo:fields.warehouseNo||row.warehouseNo||"",attachmentData:{},...ctx.fmEvidenceFields(usages)}));
      requests.forEach(request=>{request.id=ctx.ppNextId();request.batchId=batchId;request.batchTotal=batchTotal;ctx.paymentState.requests.unshift(request);});
      if(amount===0)requests[0].attachmentData=fields.attachmentData;
      requests.forEach(request=>request.documentRequestId=requests[0].id);
      if(typeof ctx.scFinalizeBatch==="function")ctx.scFinalizeBatch(requests,fields); if(!ctx.persistProcurementPayments())throw new Error("保存失败，本批申请已全部撤回，请减少附件大小后重试。");
      return{requests,batchId,batchTotal};
    };
}
