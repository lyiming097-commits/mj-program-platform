// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.fmOpenInvoiceEditor = function fmOpenInvoiceEditor(options={}) {
      if(!ctx.ensureSpecificAccountForWrite("发票维护"))return;
      const original=options.id ? ctx.fmInvoice(options.id) : null;
      if(original&&!ctx.purchaseInvoiceRecordInCurrentAccount(original))return;
      const owner=ctx.selectedAccountSet,used=original&&!original.needsConfirmation&&ctx.fmAllPayments().some(item=>item.invoiceIds?.includes(original.id));
      const draft=original ? structuredClone(original) : {invoiceNo:"",supplier:options.supplier||"",invoiceDate:ctx.currentDateISO(),invoiceType:"增值税普通发票",totalAmount:"",purpose:options.purpose||"goods",note:"",originalFiles:[],links:[]};
      if(options.rowKey&&!original)draft.links=[{kind:"order",rowKey:options.rowKey,amount:0}];
      if(options.expenseId&&!original)draft.links=[{kind:"expense",expenseId:options.expenseId,amount:0}];
      const mode=options.mode||(original&&!draft.originalFiles.length?"manual":"upload");
      const dialog=ctx.fmDialog("financeInvoiceEditor",original?"发票详情 / 关联":"新增发票",used?"发票已用于付款，金额和关联已锁定；可补充原件。":"上传和手动添加均保存到同一发票库，可先保存为待关联。");
      dialog.querySelector(".pp-dialog-body").innerHTML=`${original?.links?.length?`<section class="fm-section fm-invoice-origin"><h4>已关联采购订单${original.isDemo?" · 示例关联":""}</h4>${ctx.fmInvoiceLinksHtml(original)}</section>`:""}${ctx.fmInvoiceFaceHtml(draft)}<form id="fmInvoiceForm"><div class="pp-form">
        <label>录入方式<select name="mode"><option value="upload" ${mode==="upload"?"selected":""}>上传发票文件</option><option value="manual" ${mode==="manual"?"selected":""}>手动添加信息</option></select></label><label>用途<select name="purpose" ${used?"disabled":""}>${[["goods","货款发票"],["expense","辅费发票"],["mixed","货款与辅费"]].map(([v,l])=>`<option value="${v}" ${draft.purpose===v?"selected":""}>${l}</option>`).join("")}</select></label>
        <label>实际开票方 *<input name="supplier" required list="fmIssuerOptions" value="${ctx.escapeHtml(draft.supplier)}" ${used?"readonly":""}><small>填写供应商或运输、卸货等服务商的完整名称。</small></label>
        <label>发票号码 *<input name="invoiceNo" required value="${ctx.escapeHtml(draft.invoiceNo)}" ${used?"readonly":""}></label>
        <label>开票日期 *<input name="invoiceDate" type="date" max="${ctx.currentDateISO()}" required value="${ctx.escapeHtml(draft.invoiceDate)}" ${used?"readonly":""}></label>
        <label>价税合计 *<input name="totalAmount" type="number" min="0.01" step="0.01" required value="${ctx.escapeHtml(draft.totalAmount)}" ${used?"readonly":""}></label>
        <label>发票类型<select name="invoiceType">${[...new Set([draft.invoiceType,"增值税普通发票","增值税专用发票","其他发票"])].filter(Boolean).map(v=>`<option ${v===draft.invoiceType?"selected":""}>${ctx.escapeHtml(v)}</option>`).join("")}</select></label>
        <label>发票原件<input name="files" type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp"><small>${draft.originalFiles.length?`已存 ${ctx.escapeHtml(draft.originalFiles.map(f=>f.name).join("、"))}；选择文件将替换原件。`:"手动添加可暂缺原件；提供给财务前须补齐。单次文件合计不超过 2MB。"}</small></label>
        <label class="full">备注<textarea name="note" rows="2">${ctx.escapeHtml(draft.note)}</textarea></label></div>
        <p class="fm-source-status" data-fm-source-status role="status">当前原型支持保存和查看原件，票面信息需核对填写；自动识别尚未接入。</p>
        <details class="fm-section fm-source-preview" data-fm-source-details ${draft.originalFiles.length?"":"hidden"}><summary>查看发票原件，核对开票方、采购内容和金额</summary><div data-fm-source-preview></div></details>
        <datalist id="fmIssuerOptions">${[...new Set([...ctx.ppAllRows().map(r=>r.supplier),...ctx.fmScopedExpenses().map(e=>e.supplier),...ctx.fmScopedInvoices().map(i=>i.supplier)])].map(s=>`<option value="${ctx.escapeHtml(s)}"></option>`).join("")}</datalist>
        <section class="fm-section fm-association" data-fm-association><h4>关联采购订单</h4><p>先确认票面销售方，再选择对应采购单。请核对采购内容，金额一致仅作为参考。勾选后填入本票剩余金额，可修改；一票多单请分别填写归属金额。</p><div class="fm-association-summary" data-fm-link-summary role="status"></div><div class="fm-selected-links" data-fm-selected-links></div><input type="search" class="fm-search" data-fm-link-query placeholder="搜索采购单号、采购内容、采购员或辅费" aria-label="搜索可关联采购单"><div class="fm-list" data-fm-links></div></section>
        <p class="pp-error" role="alert" hidden></p><footer class="pp-dialog-foot"><button class="secondary" type="button" data-fm-cancel>取消</button><button class="primary" type="submit">保存到发票库</button></footer></form>`;
      const form=dialog.querySelector("form"),selection=new Map(draft.links.map(link=>[ctx.fmTarget(link),{...link}]));
      const autoAmounts=new Set(draft.links.filter(link=>!link.amount).map(ctx.fmTarget));
      let scope=`${draft.supplier}\n${draft.purpose}`;
      function renderLinkSummary() {
        const total=ctx.ppCents(form.elements.totalAmount.value),linked=ctx.ppCents(ctx.fmSum([...selection.values()])),remaining=total-linked;
        const summary=form.querySelector("[data-fm-link-summary]");
        summary.classList.toggle("is-error",remaining<0);
        summary.textContent=`已选 ${selection.size} 项 · 本票金额 ${ctx.ppMoney(total/100)} · 已关联 ${ctx.ppMoney(linked/100)} · ${remaining<0?"超出":"待关联"} ${ctx.ppMoney(Math.abs(remaining)/100)}`;
        form.querySelector("[data-fm-selected-links]").innerHTML=[...selection.values()].map(link=>`<div><span>${ctx.escapeHtml(ctx.fmLinkLabel(link))}<strong>本票归属 ${ctx.ppMoney(link.amount)}</strong></span>${used?"":`<button class="pp-link" type="button" data-fm-remove-link="${ctx.escapeHtml(ctx.fmTarget(link))}" aria-label="移除${ctx.escapeHtml(ctx.fmLinkLabel(link))}">移除</button>`}</div>`).join("");
        form.querySelectorAll("[data-fm-remove-link]").forEach(button=>ctx.handle(button, 'onclick', ()=>{selection.delete(button.dataset.fmRemoveLink);autoAmounts.delete(button.dataset.fmRemoveLink);renderLinks();}));
      }
      function renderLinks(reset=false) {
        const issuer=form.elements.supplier.value.trim(),purpose=form.elements.purpose.value,nextScope=`${issuer}\n${purpose}`;
        if(reset&&nextScope!==scope){selection.clear();autoAmounts.clear();scope=nextScope;}
        const total=ctx.ppCents(form.elements.totalAmount.value),targets=ctx.fmOrderOptions(issuer,purpose),query=form.querySelector("[data-fm-link-query]").value;
        targets.sort((a,b)=>Number(ctx.ppCents(ctx.fmLinkCapacity(b,original?.id))===total&&total>0)-Number(ctx.ppCents(ctx.fmLinkCapacity(a,original?.id))===total&&total>0)||a.label.localeCompare(b.label,"zh-CN"));
        form.querySelector("[data-fm-links]").innerHTML=targets.filter(target=>/\d/.test(query)?ctx.normalizeSearchText(target.searchText).includes(ctx.normalizeSearchText(query)):ctx.paymentFuzzyMatches(target.searchText,query)).map(target=>{
          const key=ctx.fmTarget(target),selected=selection.get(key);
          const available=ctx.fmLinkCapacity(target,original?.id),match=total>0&&ctx.ppCents(available)===total;
          return `<div class="fm-choice fm-order-choice ${selected?"is-selected":""}"><input type="checkbox" data-fm-link="${ctx.escapeHtml(key)}" ${selected?"checked":""} ${used||(!selected&&available<=0)?"disabled":""} aria-label="关联${ctx.escapeHtml(target.label)}"><span><strong>${ctx.escapeHtml(target.number)}</strong>${match?'<small class="fm-match">剩余可关联金额与本票一致，请核对采购内容</small>':""}<small>${ctx.escapeHtml(target.name)}</small><small>${ctx.escapeHtml(target.supplier)}${target.buyer?` · 采购员 ${ctx.escapeHtml(target.buyer)}`:""}</small>${target.orderLabels?`<small>归属订单：${ctx.escapeHtml(target.orderLabels)}</small>`:""}<small>${ctx.escapeHtml(target.arrival||"")} · 总额 ${ctx.ppMoney(target.capacity)} · 剩余可关联 ${ctx.ppMoney(available)}</small>${target.kind==="order"?`<button class="pp-link" type="button" data-fm-candidate-order="${ctx.escapeHtml(target.rowKey)}">查看采购单 / 物料</button>`:""}</span><label>本票归属金额<input type="number" min="0.01" max="${available}" step="0.01" data-fm-link-amount="${ctx.escapeHtml(key)}" value="${selected?.amount||""}" ${!selected||used?"disabled":""} aria-label="分摊金额"></label></div>`;
        }).join("")||`<p>${!issuer?"请先填写票面销售方（实际开票方），再选择对应采购单。":targets.length?"没有符合搜索条件的记录；已选订单仍保留在上方。":"该开票方暂无可关联记录。请核对名称；辅费发票须先登记运输、卸货费用。也可先保存为待关联。"}</p>`;
        form.querySelectorAll("[data-fm-link]").forEach(input=>ctx.handle(input, 'onchange', ()=>{
          const target=targets.find(t=>ctx.fmTarget(t)===input.dataset.fmLink);
          const remaining=Math.max(0,total-ctx.ppCents(ctx.fmSum([...selection.values()])));
          if(input.checked){selection.set(input.dataset.fmLink,{kind:target.kind,rowKey:target.rowKey,expenseId:target.expenseId,amount:Math.min(remaining,ctx.ppCents(ctx.fmLinkCapacity(target,original?.id)))/100});if(total<=0)autoAmounts.add(input.dataset.fmLink);}
          else {selection.delete(input.dataset.fmLink);autoAmounts.delete(input.dataset.fmLink);}
          renderLinks();
        }));
        form.querySelectorAll("[data-fm-link-amount]").forEach(input=>ctx.handle(input, 'oninput', ()=>{selection.get(input.dataset.fmLinkAmount).amount=Number(input.value);autoAmounts.delete(input.dataset.fmLinkAmount);renderLinkSummary();}));
        form.querySelectorAll("[data-fm-candidate-order]").forEach(button=>ctx.handle(button, 'onclick', ()=>ctx.fmOpenLinkedOrder(button.dataset.fmCandidateOrder,{fromInvoiceEditor:true})));
        renderLinkSummary();
      }
      renderLinks();ctx.handle(form.querySelector("[data-fm-link-query]"), 'oninput', ()=>renderLinks());
      ctx.handle(form.elements.supplier, 'oninput', ()=>renderLinks(true));ctx.handle(form.elements.supplier, 'onchange', ()=>renderLinks(true));ctx.handle(form.elements.purpose, 'onchange', ()=>renderLinks(true));
      ctx.handle(form.elements.totalAmount, 'oninput', ()=>{
        if(!used&&selection.size===1){const link=[...selection.values()][0],target=ctx.fmOrderOptions(form.elements.supplier.value.trim(),form.elements.purpose.value).find(target=>ctx.fmTarget(target)===ctx.fmTarget(link));if(autoAmounts.has(ctx.fmTarget(link))&&target)link.amount=Math.min(Math.max(0,ctx.ppCents(form.elements.totalAmount.value)),ctx.ppCents(ctx.fmLinkCapacity(target,original?.id)))/100;}
        renderLinks();
      });
      ctx.fmRenderInvoiceSource(form.querySelector("[data-fm-source-preview]"),draft.originalFiles);
      let sourceRevision=0;
      ctx.listen(dialog, "close",()=>{sourceRevision++;form.querySelector("[data-fm-source-preview]").replaceChildren();},{once:true});
      ctx.handle(form.elements.files, 'onchange', async()=>{
        const revision=++sourceRevision;
        const status=form.querySelector("[data-fm-source-status]"),details=form.querySelector("[data-fm-source-details]");
        try {
          const files=form.elements.files.files.length?await ctx.ppReadAttachments(form.elements.files.files):draft.originalFiles;
          if(revision!==sourceRevision)return;
          details.hidden=!files.length;details.open=Boolean(files.length);ctx.fmRenderInvoiceSource(form.querySelector("[data-fm-source-preview]"),files);
          if(form.elements.files.files.length)form.elements.mode.value="upload";
          status.textContent=files.length?"原件已载入，可在下方查看。请核对票面信息，再确认采购订单归属；当前原型尚未自动识别。":"尚未选择原件；手动添加可先保存信息。";
        }catch(error){if(revision!==sourceRevision)return;details.hidden=true;status.textContent=error.message||"原件读取失败，请重新选择。";}
      });
      ctx.handle(form.querySelector("[data-fm-cancel]"), 'onclick', ()=>dialog.close());
      ctx.fmBindInvoiceOrders(dialog);
      ctx.handle(form, 'onsubmit', async event=>{
        event.preventDefault();const button=form.querySelector('[type="submit"]');button.disabled=true;
        try {
          if(owner!==ctx.selectedAccountSet||ctx.isConsolidatedAccountView())throw new Error("帐套已变更，请重新打开。");
          const files=form.elements.files.files.length ? await ctx.ppReadAttachments(form.elements.files.files) : draft.originalFiles;
          if(form.elements.mode.value==="upload"&&!files.length)throw new Error("请选择发票文件，或切换为手动添加。");
          const record={...draft,id:original?.id||ctx.fmId("MJ-JXFP",ctx.purchaseInvoiceRecords),accountSetId:owner,supplier:form.elements.supplier.value.trim(),invoiceNo:form.elements.invoiceNo.value.trim(),invoiceDate:form.elements.invoiceDate.value,taxRate:Number(form.elements.taxRate?.value||0),baseAmount:Math.round(Number(form.elements.totalAmount.value)/(1+Number(form.elements.taxRate?.value||0)/100)*100)/100,taxAmount:Math.round((Number(form.elements.totalAmount.value)-Number(form.elements.totalAmount.value)/(1+Number(form.elements.taxRate?.value||0)/100))*100)/100,totalAmount:Number(form.elements.totalAmount.value),invoiceType:form.elements.invoiceType.value,purpose:form.elements.purpose.value,entryMode:form.elements.mode.value,note:form.elements.note.value.trim(),originalFiles:files,links:[...selection.values()],needsConfirmation:false,createdAt:original?.createdAt||ctx.currentTimeText(),createdBy:original?.createdBy||ctx.currentActorName(),allocations:[]};
          const targets=ctx.fmOrderOptions(record.supplier,record.purpose);
          record.links=record.links.map(link=>{const target=targets.find(target=>ctx.fmTarget(target)===ctx.fmTarget(link));return link.kind==="expense"?link:{...link,orderId:target?.orderId,contractNumber:target?.number,orderName:target?.name};});
          ctx.fmValidateInvoice(record,original ? ctx.fmInvoice(original.id) : null);
          if(owner!==ctx.selectedAccountSet)throw new Error("帐套已变更，请重新打开。");
          if(original)ctx.purchaseInvoiceRecords.splice(ctx.purchaseInvoiceRecords.findIndex(i=>i.id===original.id),1,record);else ctx.purchaseInvoiceRecords.unshift(record);
          if(original&&form.elements.files.files.length)ctx.fmInvalidateInvoiceReview(record.id);
          if(!ctx.persistProcurementPayments())throw new Error("保存失败，记录已撤回。请减少附件大小后重试。");
          dialog.close();if(ctx.activeModule==="invoice")ctx.renderPurchaseInvoiceView();if(ctx.activeModule==="expense")ctx.renderPurchaseExpenseView();
          options.onSaved?.(record);ctx.showToast(`发票已存入 ${record.supplier} 名下${record.links.length?"并关联对应记录":"，待关联采购单或辅费"}。`);
        }catch(error){ctx.fmError(form,error);}finally{button.disabled=false;}
      });
      dialog.showModal();
      if(options.focusLinks){form.querySelector("[data-fm-association]").scrollIntoView({block:"start"});form.querySelector("[data-fm-link-query]").focus({preventScroll:true});}
    };

ctx.fmBindPreview = function fmBindPreview(root) {root.querySelectorAll("[data-fm-preview]").forEach(button=>ctx.handle(button, 'onclick', ()=>ctx.fmPreviewInvoice(button.dataset.fmPreview)));};

ctx.fmBindInvoiceOrders = function fmBindInvoiceOrders(root) {
      root.querySelectorAll("[data-fm-invoice-order-key]").forEach(button=>ctx.handle(button, 'onclick', ()=>ctx.fmOpenLinkedOrder(button.dataset.fmInvoiceOrderKey)));
    };

ctx.renderPurchaseExpensePoolCard = function renderPurchaseExpensePoolCard() {
      const tasks = ctx.purchaseExpensePoolTasks();
      const selectedId = ctx.selectedPurchaseExpenseTask()?.id || "";
      return ctx.renderPurchaseExpenseCard(
        "pool",
        "待分摊费用",
        "采购辅助费用先进入费用池，再按采购订单逐笔或多笔分摊。",
        `${tasks.length} 笔`,
        tasks.length
          ? `<div class="purchase-expense-list">
            ${tasks.map(task => {
              const allocated = ctx.purchaseExpenseAllocatedAmount(task);
              const remaining = ctx.purchaseExpenseRemainingAmount(task);
              return `
                <label class="purchase-expense-task ${selectedId === task.id ? "selected" : ""}">
                  <div class="purchase-expense-task-head">
                    <div>
                      <strong><input type="radio" name="purchaseExpenseTask" data-purchase-expense-task="${ctx.escapeHtml(task.id)}" ${selectedId === task.id ? "checked" : ""}>${ctx.escapeHtml(ctx.purchaseExpenseTaskSummary(task))}</strong>
                      <span>${ctx.escapeHtml(task.supplier || "未指定供应商")} · 登记人 ${ctx.escapeHtml(task.createdBy || "未记录")}</span>
                    </div>
                    <span class="purchase-expense-status ${allocated > 0 ? "partial" : "pool"}">${allocated > 0 ? "部分分摊" : "待分摊"}</span>
                  </div>
                  <div class="purchase-expense-pill-grid">
                    <div class="purchase-expense-pill">费用总额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(task.amount))}</strong></div>
                    <div class="purchase-expense-pill">已分摊<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(allocated))}</strong></div>
                    <div class="purchase-expense-pill">剩余<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(remaining))}</strong></div>
                  </div>
                  ${task.note ? `<span>${ctx.escapeHtml(task.note)}</span>` : ""}
                </label>
              `;
            }).join("")}
          </div>`
          : `<div class="purchase-expense-empty"><strong>暂无待分摊采购辅助费用</strong><span>点击右上角“新增采购辅助费用”登记一笔费用。</span></div>`,
      );
    };

ctx.renderPurchaseExpenseAllocationCard = function renderPurchaseExpenseAllocationCard() {
      const task = ctx.selectedPurchaseExpenseTask();
      if (!task) {
        return ctx.renderPurchaseExpenseCard(
          "allocation",
          "费用分摊操作",
          "选择费用任务后按供应商、采购员和采购订单分摊。",
          "待选择",
          `<div class="purchase-expense-empty"><strong>请先选择费用任务</strong><span>新增费用或从左侧待分摊列表中选择一条记录。</span></div>`,
        );
      }
      if (ctx.purchaseExpenseState.selectedTaskId !== task.id) ctx.purchaseExpenseState.selectedTaskId = task.id;
      const taskRemaining = ctx.purchaseExpenseRemainingAmount(task);
      const rows = ctx.purchaseExpenseEligibleOrders();
      const selectedIds = new Set(ctx.purchaseExpenseState.selectedOrderIds || []);
      const selectedAmount = [...selectedIds].reduce((sum, orderId) => sum + Number(ctx.purchaseExpenseState.allocationAmounts?.[orderId] || 0), 0);
      return ctx.renderPurchaseExpenseCard(
        "allocation",
        "费用分摊操作",
        "可按供应商、采购员筛选订单，并将一笔费用拆分到多个采购订单。",
        selectedAmount > 0 ? `本次 ${ctx.formatPaymentAmount(selectedAmount)}` : "待分摊",
        `
          <div class="purchase-expense-pill-grid">
            <div class="purchase-expense-pill">费用类别<strong>${ctx.escapeHtml(task.category || "采购辅助费用")}</strong></div>
            <div class="purchase-expense-pill">费用总额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(task.amount))}</strong></div>
            <div class="purchase-expense-pill">剩余待分摊<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(taskRemaining))}</strong></div>
          </div>
          <div class="purchase-expense-tools">
            <label class="field">
              <span>采购员</span>
              ${ctx.renderPurchaseExpensePicker("buyer", ctx.purchaseExpenseState.buyerInput || ctx.purchaseExpenseState.buyer, ctx.purchaseExpenseBuyerOptions(), "输入采购员模糊查询")}
            </label>
            <label class="field">
              <span>供应商</span>
              ${ctx.renderPurchaseExpensePicker("supplier", ctx.purchaseExpenseState.supplierInput || ctx.purchaseExpenseState.supplier, ctx.purchaseExpenseSupplierOptions(), "输入供应商模糊查询")}
            </label>
            <label class="field">
              <span>采购订单搜索</span>
              <input type="search" value="${ctx.escapeHtml(ctx.purchaseExpenseState.orderSearch)}" data-purchase-expense-order-search placeholder="订单编号、名称或物料" autocomplete="off">
            </label>
          </div>
          <div class="purchase-expense-head">
            <div>
              <strong>可分摊采购订单 ${rows.length} 笔</strong>
              <span class="muted">勾选订单后填写本次分摊金额，支持同一订单多笔费用。</span>
            </div>
            <button class="primary" type="button" data-purchase-expense-save ${selectedAmount > 0 ? "" : "disabled"}>保存本次分摊</button>
          </div>
          ${rows.length ? `
            <div class="purchase-expense-table-wrap">
              <table class="purchase-expense-table">
                <thead>
                  <tr>
                    <th style="width:52px;">选择</th>
                    <th>采购订单</th>
                    <th style="width:132px;">供应商</th>
                    <th style="width:84px;">采购员</th>
                    <th style="width:116px;">采购金额</th>
                    <th style="width:144px;">本次分摊</th>
                    <th style="width:180px;">已有采购辅助费用</th>
                  </tr>
                </thead>
                <tbody>
                  ${rows.map(order => {
                    const checked = selectedIds.has(order.id);
                    const amount = Number(ctx.purchaseExpenseState.allocationAmounts?.[order.id] || 0);
                    const existing = ctx.purchaseExpenseEntriesOf(order);
                    return `
                      <tr>
                        <td><input type="checkbox" data-purchase-expense-order="${ctx.escapeHtml(order.id)}" ${checked ? "checked" : ""}></td>
                        <td class="order-cell"><strong>${ctx.escapeHtml(order.id)}</strong><span>${ctx.escapeHtml(order.name)} · ${ctx.escapeHtml(order.items)}</span></td>
                        <td>${ctx.escapeHtml(order.supplier || "待定")}</td>
                        <td>${ctx.escapeHtml(order.buyer || "待分配")}</td>
                        <td>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseExpenseOrderTotal(order)))}</td>
                        <td><input type="number" min="0.01" step="0.01" max="${ctx.escapeHtml(taskRemaining)}" value="${checked && amount > 0 ? ctx.escapeHtml(amount) : ""}" data-purchase-expense-amount="${ctx.escapeHtml(order.id)}" ${checked ? "" : "disabled"} placeholder="输入金额"></td>
                        <td>${existing.length ? ctx.escapeHtml(existing.map(item => `${item.subject || "采购辅助费用"} ${ctx.formatPaymentAmount(item.amount)}`).join("；")) : "暂无"}</td>
                      </tr>
                    `;
                  }).join("")}
                </tbody>
              </table>
            </div>
          ` : `<div class="purchase-expense-empty"><strong>当前条件下没有采购订单</strong><span>可以清空供应商或采购员筛选，或者调整订单搜索词。</span></div>`}
          <div class="purchase-expense-hint">本次可分摊上限：${ctx.escapeHtml(ctx.formatPaymentAmount(taskRemaining))}；保存后如果仍有余额，费用会继续留在待分摊费用池。</div>
        `,
      );
    };

ctx.renderPurchaseExpenseDoneCard = function renderPurchaseExpenseDoneCard() {
      const records = ctx.purchaseExpenseFilteredDoneTasks();
      return ctx.renderPurchaseExpenseCard(
        "done",
        "已完成费用记录",
        "查看已经全部分摊完成的采购辅助费用及其采购订单。",
        `${records.length} 笔`,
        `
          <div class="payment-form-grid">
            <label class="payment-field">
              <label>完成时间</label>
              <select data-purchase-expense-done-range>${ctx.paymentRangeOptions(ctx.purchaseExpenseState.doneRange)}</select>
            </label>
            <label class="payment-field">
              <label>模糊查询</label>
              <input type="search" value="${ctx.escapeHtml(ctx.purchaseExpenseState.doneSearch)}" data-purchase-expense-done-search placeholder="费用编号、供应商、订单或类别" autocomplete="off">
            </label>
          </div>
          <div class="purchase-expense-list">
            ${records.length
              ? records.map(task => `
                <div class="purchase-expense-record">
                  <div class="purchase-expense-record-head">
                    <div>
                      <strong>${ctx.escapeHtml(ctx.purchaseExpenseTaskSummary(task))}</strong>
                      <span>${ctx.escapeHtml(task.supplier || "未指定供应商")} · 登记人 ${ctx.escapeHtml(task.createdBy || "未记录")} · 完成 ${ctx.escapeHtml(task.doneAt || "未记录")}</span>
                    </div>
                    <span class="purchase-expense-status done">已分摊完毕</span>
                  </div>
                  <span>${ctx.escapeHtml(ctx.purchaseExpenseAllocationText(task))}</span>
                  ${task.note ? `<span>${ctx.escapeHtml(task.note)}</span>` : ""}
                </div>
              `).join("")
              : `<div class="purchase-expense-empty"><strong>当前条件下暂无完成记录</strong><span>费用全部分摊后会自动进入这里。</span></div>`}
          </div>
        `,
      );
    };

ctx.renderPurchaseExpenseStatsCard = function renderPurchaseExpenseStatsCard() {
      const entries = ctx.purchaseExpenseFilteredStatEntries();
      const total = entries.reduce((sum, item) => sum + item.amount, 0);
      const ordersInvolved = new Set(entries.map(item => item.orderId).filter(Boolean));
      const suppliersInvolved = new Set(entries.map(item => item.supplier).filter(Boolean));
      const grouped = [...entries.reduce((map, item) => {
        const current = map.get(item.category) || { category: item.category, amount: 0, count: 0, orders: new Set() };
        current.amount += item.amount;
        current.count += 1;
        if (item.orderId) current.orders.add(item.orderId);
        map.set(item.category, current);
        return map;
      }, new Map()).values()].sort((a, b) => b.amount - a.amount);
      return ctx.renderPurchaseExpenseCard(
        "stats",
        "费用统计查询",
        "按费用类别、采购员、供应商和时间范围汇总采购辅助费用。",
        ctx.formatPaymentAmount(total),
        `
          <div class="purchase-expense-stat-controls">
            <label class="field">
              <span>费用类别</span>
              <select data-purchase-expense-stat-category>
                <option value="all">全部类别</option>
                ${ctx.appSettings.purchaseExpenseCategories.map(category => `<option value="${ctx.escapeHtml(category)}" ${ctx.purchaseExpenseState.statsCategory === category ? "selected" : ""}>${ctx.escapeHtml(category)}</option>`).join("")}
              </select>
            </label>
            <label class="field">
              <span>采购员</span>
              ${ctx.renderPurchaseExpensePicker("stats_buyer", ctx.purchaseExpenseState.statsBuyerInput || ctx.purchaseExpenseState.statsBuyer, ctx.purchaseExpenseBuyerOptions(), "输入采购员")}
            </label>
            <label class="field">
              <span>供应商</span>
              ${ctx.renderPurchaseExpensePicker("stats_supplier", ctx.purchaseExpenseState.statsSupplierInput || ctx.purchaseExpenseState.statsSupplier, ctx.purchaseExpenseSupplierOptions(), "输入供应商")}
            </label>
            <label class="field">
              <span>时间范围</span>
              <select data-purchase-expense-stat-range>${ctx.paymentRangeOptions(ctx.purchaseExpenseState.statsRange)}</select>
            </label>
          </div>
          <div class="purchase-expense-stat-grid">
            <div class="purchase-expense-pill">费用总额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(total))}</strong></div>
            <div class="purchase-expense-pill">分摊笔数<strong>${ctx.escapeHtml(String(entries.length))}</strong></div>
            <div class="purchase-expense-pill">涉及订单<strong>${ctx.escapeHtml(String(ordersInvolved.size))}</strong></div>
            <div class="purchase-expense-pill">涉及供应商<strong>${ctx.escapeHtml(String(suppliersInvolved.size))}</strong></div>
          </div>
          <div class="purchase-expense-table-wrap">
            <table class="purchase-expense-table">
              <thead><tr><th>费用类别</th><th style="width:132px;">金额合计</th><th style="width:80px;">笔数</th><th style="width:100px;">采购订单</th></tr></thead>
              <tbody>
                ${grouped.length
                  ? grouped.map(item => `
                    <tr>
                      <td><strong>${ctx.escapeHtml(item.category)}</strong></td>
                      <td>${ctx.escapeHtml(ctx.formatPaymentAmount(item.amount))}</td>
                      <td>${ctx.escapeHtml(String(item.count))}</td>
                      <td>${ctx.escapeHtml(String(item.orders.size))}</td>
                    </tr>
                  `).join("")
                  : `<tr><td colspan="4"><span class="muted">当前条件下暂无采购辅助费用统计。</span></td></tr>`}
              </tbody>
            </table>
          </div>
          <div class="purchase-expense-hint">${entries.slice(0, 4).map(item => `${item.date} ${item.supplier || "未指定供应商"} ${item.orderId || ""} ${item.category} ${ctx.formatPaymentAmount(item.amount)}`).join("；") || "可切换费用类别、采购员、供应商和时间范围查看统计结果。"}</div>
        `,
      );
    };

ctx.bindPurchaseExpenseBoard = function bindPurchaseExpenseBoard() {
      ctx.expenseBoard.querySelectorAll("[data-purchase-expense-collapse]").forEach(button => {
        ctx.listen(button, "click", () => {
          const key = button.dataset.purchaseExpenseCollapse;
          const card = button.closest("[data-purchase-expense-card]");
          const body = card?.querySelector("[data-purchase-expense-card-body]");
          if (!card || !body) return;
          const collapsed = !body.hidden;
          ctx.purchaseExpenseCollapsedPanels[collapsed ? "add" : "delete"](key);
          body.hidden = collapsed;
          card.classList.toggle("is-collapsed", collapsed);
          button.textContent = collapsed ? "+" : "−";
          button.setAttribute("aria-expanded", String(!collapsed));
        });
      });
      ctx.listen(ctx.expenseBoard.querySelector("[data-purchase-expense-add]"), "click", ctx.openPurchaseExpenseModal);
      ctx.expenseBoard.querySelectorAll("[data-purchase-expense-task]").forEach(input => {
        ctx.listen(input, "change", () => {
          ctx.purchaseExpenseState.selectedTaskId = input.dataset.purchaseExpenseTask || "";
          const task = ctx.selectedPurchaseExpenseTask();
          ctx.purchaseExpenseState.buyer = "";
          ctx.purchaseExpenseState.buyerInput = "";
          ctx.purchaseExpenseState.supplier = task?.supplier || "";
          ctx.purchaseExpenseState.supplierInput = task?.supplier || "";
          ctx.purchaseExpenseState.orderSearch = "";
          ctx.purchaseExpenseState.selectedOrderIds = [];
          ctx.purchaseExpenseState.allocationAmounts = {};
          ctx.renderPurchaseExpenseView();
        });
      });
      ["buyer", "supplier", "stats_buyer", "stats_supplier"].forEach(ctx.bindPurchaseExpensePicker);
      const orderSearch = ctx.expenseBoard.querySelector("[data-purchase-expense-order-search]");
      ctx.listen(orderSearch, "input", () => {
        ctx.schedulePurchaseExpenseRender(orderSearch, "orderSearch");
      });
      ctx.listen(orderSearch, "keydown", event => {
        if (event.key === "Enter") {
          event.preventDefault();
          ctx.renderPurchaseExpenseView();
        }
      });
      ctx.expenseBoard.querySelectorAll("[data-purchase-expense-order]").forEach(input => {
        ctx.listen(input, "change", () => {
          const orderId = input.dataset.purchaseExpenseOrder;
          const task = ctx.selectedPurchaseExpenseTask();
          if (!task) return;
          ctx.purchaseExpenseState.selectedOrderIds = input.checked
            ? [...new Set([...ctx.purchaseExpenseState.selectedOrderIds, orderId])]
            : ctx.purchaseExpenseState.selectedOrderIds.filter(id => id !== orderId);
          ctx.purchaseExpenseState.allocationAmounts = ctx.purchaseExpenseState.allocationAmounts || {};
          if (input.checked) {
            const currentTotal = ctx.purchaseExpenseState.selectedOrderIds
              .filter(id => id !== orderId)
              .reduce((sum, id) => sum + Number(ctx.purchaseExpenseState.allocationAmounts[id] || 0), 0);
            ctx.purchaseExpenseState.allocationAmounts[orderId] = Math.max(
              0,
              Math.min(ctx.purchaseExpenseRemainingAmount(task) - currentTotal, ctx.purchaseExpenseRemainingAmount(task)),
            );
          } else {
            delete ctx.purchaseExpenseState.allocationAmounts[orderId];
          }
          ctx.renderPurchaseExpenseView();
        });
      });
      ctx.expenseBoard.querySelectorAll("[data-purchase-expense-amount]").forEach(input => {
        ctx.listen(input, "input", () => {
          ctx.purchaseExpenseState.allocationAmounts[input.dataset.purchaseExpenseAmount] = input.value;
          const selectedTotal = ctx.purchaseExpenseState.selectedOrderIds
            .reduce((sum, id) => sum + Number(ctx.purchaseExpenseState.allocationAmounts[id] || 0), 0);
          const save = ctx.expenseBoard.querySelector("[data-purchase-expense-save]");
          if (save) save.disabled = selectedTotal <= 0;
        });
      });
      ctx.listen(ctx.expenseBoard.querySelector("[data-purchase-expense-save]"), "click", ctx.savePurchaseExpenseAllocations);
      ctx.listen(ctx.expenseBoard.querySelector("[data-purchase-expense-done-range]"), "change", event => {
        ctx.purchaseExpenseState.doneRange = event.target.value;
        ctx.renderPurchaseExpenseView();
      });
      const doneSearch = ctx.expenseBoard.querySelector("[data-purchase-expense-done-search]");
      ctx.listen(doneSearch, "input", () => ctx.schedulePurchaseExpenseRender(doneSearch, "doneSearch"));
      ctx.listen(doneSearch, "keydown", event => {
        if (event.key === "Enter") {
          event.preventDefault();
          ctx.renderPurchaseExpenseView();
        }
      });
      ctx.listen(ctx.expenseBoard.querySelector("[data-purchase-expense-stat-category]"), "change", event => {
        ctx.purchaseExpenseState.statsCategory = event.target.value;
        ctx.renderPurchaseExpenseView();
      });
      ctx.listen(ctx.expenseBoard.querySelector("[data-purchase-expense-stat-range]"), "change", event => {
        ctx.purchaseExpenseState.statsRange = event.target.value;
        ctx.renderPurchaseExpenseView();
      });
      ctx.expenseBoard.querySelectorAll("[data-purchase-expense-resizer]").forEach(handle => {
        ctx.listen(handle, "pointerdown", event => {
          event.preventDefault();
          const grid = handle.closest("[data-purchase-expense-grid]");
          if (!grid) return;
          ctx.purchaseExpenseResizeState = {
            grid,
            key: grid.dataset.purchaseExpenseGrid,
          };
          grid.classList.add("is-resizing");
          ctx.document.body.classList.add("is-resizing-purchase-expense");
          handle.setPointerCapture?.(event.pointerId);
          ctx.updatePurchaseExpenseGridResize(event.clientX);
        });
      });
      ctx.expenseBoard.querySelectorAll("[data-purchase-expense-grid]").forEach(grid => {
        ctx.applyPurchaseExpenseGridLayout(grid, grid.dataset.purchaseExpenseGrid);
      });
    };

ctx.fmVisibleExpenses = function fmVisibleExpenses(){return ctx.fmScopedExpenses().filter(e=>(ctx.fmView.expenseStatus==="all"||ctx.fmExpenseStatus(e)===ctx.fmView.expenseStatus)&&ctx.paymentFuzzyMatches([e.id,e.category,e.supplier,e.note,...(e.allocations||[]).map(l=>ctx.fmLinkLabel({kind:"order",...l}))].join(" "),ctx.fmView.expenseQuery)&&ctx.paymentSearchMatches(e.id,e.category,e.supplier,...(e.allocations||[]).map(l=>ctx.fmLinkLabel({kind:"order",...l}))));};
}
