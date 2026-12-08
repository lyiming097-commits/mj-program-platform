// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.fmValidateInvoice = function fmValidateInvoice(record,original) {
      if(!record.supplier||!record.invoiceNo||!ctx.fmValidAmount(record.totalAmount))throw new Error("请填写开票方、发票号码和有效金额（最多两位小数）。");
      if(!ctx.fmValidDate(record.invoiceDate)||record.invoiceDate>ctx.currentDateISO())throw new Error("请填写有效的开票日期，不能晚于今天。");
      if(ctx.purchaseInvoiceRecords.some(i=>i.id!==record.id&&i.accountSetId===record.accountSetId&&i.invoiceNo===record.invoiceNo&&i.supplier===record.supplier))throw new Error("该开票方的发票号码已存在，请打开原记录补充资料。");
      if(ctx.ppCents(ctx.fmSum(record.links))>ctx.ppCents(record.totalAmount))throw new Error("关联分摊合计超过发票金额。");
      const options=ctx.fmOrderOptions(record.supplier,record.purpose),seen=new Set();
      record.links.forEach(link=>{
        const target=ctx.fmTarget(link),option=options.find(item=>ctx.fmTarget(item)===target);
        if(!option||seen.has(target)||!ctx.fmValidAmount(link.amount))throw new Error("请选择当前帐套、开票方一致的关联记录，并填写有效分摊金额。");
        seen.add(target);
        const other=ctx.fmScopedInvoices().filter(i=>i.id!==record.id).reduce((s,i)=>s+ctx.ppCents(ctx.fmInvoiceAllocated(i,target)),0);
        if(other+ctx.ppCents(link.amount)>ctx.ppCents(option.capacity))throw new Error("分摊金额超过该采购单或辅费剩余可关联金额。");
      });
      if(original&&!original.needsConfirmation&&ctx.fmAllPayments().some(item=>item.invoiceIds?.includes(original.id))) {
        for(const key of ["supplier","invoiceNo","invoiceDate","totalAmount","purpose"]){if(record[key]!==original[key])throw new Error("已用于付款的发票信息不能变更，可补充原件。");}
        const signature=links=>JSON.stringify(links.map(l=>[ctx.fmTarget(l),ctx.ppCents(l.amount)]).sort((a,b)=>a[0].localeCompare(b[0])));
        if(signature(record.links)!==signature(original.links))throw new Error("已用于付款的发票关联不能变更。");
      }
    };

ctx.ppOpenHistory = function ppOpenHistory(rowKey) {
      const row = ctx.ppAllRows().find(item => item.rowKey === rowKey); if (!row) return;
      const s = ctx.ppSummary(row), dialog = ctx.ppDialog("付款进度", `${row.contractNumber} · ${row.supplier} · ${row.buyer}`);
      const requests = [...s.requests, ...s.records.filter(record => !s.requests.some(request => request.id === record.id))];
      dialog.querySelector(".pp-dialog-body").innerHTML = `<div class="pp-facts">${[["采购金额",row.total],["已支付",s.paid],["可申请金额",s.available]].map(([label,amount])=>`<div><small>${label}</small><strong>${ctx.ppMoney(amount)}</strong></div>`).join("")}</div><div class="pp-history">${requests.map(item=>`<article><header><strong>${ctx.escapeHtml(item.id)}</strong>${ctx.ppBadge(ctx.paymentStatusLabel(item.status || "done"),item.status === "done" || !item.status ? "paid" : "processing")}</header>
        <p>${ctx.escapeHtml(ctx.ppScenarios[item.scenario]?.label || "付款申请")}${item.installment ? ` · ${item.installment === "deposit" ? "定金" : "尾款"}` : ""} · ${ctx.ppMoney(ctx.ppAllocatedAmount(item,row))} · ${ctx.escapeHtml(item.settlement || item.paymentMethod || "")}</p>
        <p>申请日期 ${ctx.escapeHtml(item.requestDate || "—")} · 期望付款 ${ctx.escapeHtml(item.dueDate || "—")}<br>付款日期 ${ctx.escapeHtml(item.financeDate || item.paymentDate || "待财务回填")} · 付款凭证 ${ctx.escapeHtml(item.voucher || "待财务回填")}</p>
        <p>采购订单 ${ctx.escapeHtml(item.contractNumber || row.contractNumber)}${item.warehouseNo ? ` · 外购入库单 ${ctx.escapeHtml(item.warehouseNo)}` : ""}<br>发票 ${ctx.escapeHtml(item.invoiceNo || (item.invoiceRequiredLater ? "待补交" : "未登记"))}${item.invoiceDue ? ` · 预计补交 ${ctx.escapeHtml(item.invoiceDue)}` : ""}</p><p>${ctx.escapeHtml(item.note || "")}</p>
        ${(item.attachmentData?.evidence || []).map((file,index)=>`<button type="button" class="pp-link" data-pp-download="${ctx.escapeHtml(item.id)}|evidence|${index}">下载 ${ctx.escapeHtml(file.name)}</button>`).join(" ")}
        ${(item.attachmentData?.invoice || []).map((file,index)=>`<button type="button" class="pp-link" data-pp-download="${ctx.escapeHtml(item.id)}|invoice|${index}">下载 ${ctx.escapeHtml(file.name)}</button>`).join(" ")}</article>`).join("") || `<div class="pp-empty">暂无付款申请。您可以从采购单发起申请。</div>`}</div>`;
      dialog.querySelectorAll("[data-pp-download]").forEach(button=>ctx.listen(button, "click",()=>{const [id,kind,index]=button.dataset.ppDownload.split("|"); const item=requests.find(item=>item.id===id),file=item?.attachmentData?.[kind]?.[Number(index)]; if(!file)return; const link=ctx.document.createElement("a");link.href=file.data;link.download=file.name;link.click();}));
      if (!dialog.open) dialog.showModal();
    };

ctx.ppRequests = function ppRequests(row) {
      return ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount).filter(item => item.kind === "order" && (row.sourceKey
        ? item.sourceType === "integrated-purchase" && item.sourceKey === row.sourceKey
        : item.sourceType !== "integrated-purchase" && (item.orderIds || []).includes(row.orderId)));
    };

ctx.ppRecords = function ppRecords(row) {
      return ctx.paymentState.records.filter(ctx.purchaseRecordInCurrentAccount).filter(item => item.kind === "order" && (row.sourceKey
        ? item.sourceType === "integrated-purchase" && item.sourceKey === row.sourceKey
        : item.sourceType !== "integrated-purchase" && (item.orderIds || []).includes(row.orderId)));
    };

ctx.ppAllocatedAmount = function ppAllocatedAmount(item, row) {
      if (row.sourceKey || (item.orderIds || []).length <= 1) return Number(item.amount || 0);
      if (item.amountByOrder?.[row.orderId] !== undefined) return Number(item.amountByOrder[row.orderId]);
      const linked = (item.orderIds || []).map(id => ctx.orders.find(order => order.id === id)).filter(Boolean);
      const total = linked.reduce((sum, order) => sum + ctx.ppCents(ctx.paymentOrderTotal(order)), 0);
      if (!total) return 0;
      const allocations = linked.map(order => Math.floor(ctx.ppCents(item.amount) * ctx.ppCents(ctx.paymentOrderTotal(order)) / total));
      allocations[allocations.length - 1] += ctx.ppCents(item.amount) - allocations.reduce((sum, amount) => sum + amount, 0);
      return (allocations[linked.findIndex(order => order.id === row.orderId)] || 0) / 100;
    };

ctx.fmPaymentInvoiceStatus = function fmPaymentInvoiceStatus(item) {if(!item.invoiceIds?.length||ctx.ppCents(ctx.fmSum(item.invoiceUsages||[]))<ctx.ppCents(item.amount))return "待补发票";return item.invoiceReview==="verified"?"财务已核对":item.invoiceReview==="returned"?"财务退回待处理":"已提供 · 待财务核对";};

ctx.paymentStatusLabel = function paymentStatusLabel(status) {
      return {
        pool: "待财务审核",
        running: "财务处理中",
        done: "已付款",
      }[status] || "待处理";
    };

ctx.ppAllRows = function ppAllRows() {
      let integrated = [];
      try { integrated = ctx.document.getElementById("integratedModuleFrame").contentWindow.mjPurchasePaymentRows?.() || []; } catch (_) {}
      integrated = integrated.map(row => {
        const existing = ctx.paymentState.requests.find(item => item.sourceType === "integrated-purchase" && item.sourceKey === row.sourceKey);
        let origin = null;
        try { origin = ctx.document.getElementById("integratedModuleFrame").contentWindow.mjPurchasePaymentOrigin?.(row.orderId); } catch (_) {}
        return { ...row, ...origin, accountSetId: existing?.accountSetId || row.accountSetId || "mj" };
      }).filter(row => ctx.isConsolidatedAccountView() || row.accountSetId === ctx.selectedAccountSet);
      let taskExamples = [];
      try { taskExamples = ctx.document.getElementById("integratedModuleFrame").contentWindow.mjPurchasePaymentTaskExamples?.() || []; } catch (_) {}
      const existingSourceNumbers = new Set(integrated.map(row => row.sourceOrderNo).filter(Boolean));
      taskExamples = taskExamples
        .filter(row => ctx.isConsolidatedAccountView() || row.accountSetId === ctx.selectedAccountSet)
        .filter(row => !existingSourceNumbers.has(row.sourceOrderNo));
      const legacy = ctx.accountScopedOrders().map(order => {
        const profile = ctx.supplierPaymentRuleProfile(order.supplier, [order]);
        const invoices = ctx.purchaseInvoiceRecords.filter(ctx.purchaseInvoiceRecordInCurrentAccount).filter(item => item.allocations?.some(line => line.orderId === order.id));
        const arrived = ["inspect", "warehouse", "payment", "invoice", "expense", "done"].includes(order.stage);
        return { ...ctx.ppLegacyOrigin(order), rowKey: `order:${order.id}`, orderId: order.id, contractNumber: order.contractNumber || order.id,
          name: order.name, supplier: order.supplier, buyer: order.buyer || "未指定", total: ctx.paymentOrderTotal(order),
          accountSetId: order.accountSetId, canApply: ["placed", "arrival", "inspect", "warehouse", "payment", "invoice", "expense", "done"].includes(order.stage),
          blockedReason: "采购订单审批通过后可申请付款", arrival: arrived ? "已到货" : "未到货", arrived,
          settlement: profile.settlement, paymentMethod: profile.paymentMethod, supplierAccount: "", supplierBank: "",
          warehouseNo: (order.warehouseEntries || []).find(item => item.warehouseNo || item.no)?.warehouseNo || "",
          invoiceNo: invoices[0]?.invoiceNo || "", due: order.due || "", sourceType: "procurement-table" };
      });
      const legacySourceNumbers = new Set(legacy.map(row => row.sourceOrderNo).filter(Boolean));
      taskExamples = taskExamples.filter(row => !legacySourceNumbers.has(row.sourceOrderNo));
      return [...integrated, ...taskExamples, ...legacy];
    };

ctx.ppSummary = function ppSummary(row) {
      const records = ctx.ppRecords(row), requests = ctx.ppRequests(row);
      const paid = records.reduce((sum, item) => sum + ctx.ppCents(ctx.ppAllocatedAmount(item, row)), 0);
      const reserved = requests.filter(item => item.status !== "done").reduce((sum, item) => sum + ctx.ppCents(ctx.ppAllocatedAmount(item, row)), 0);
      const total = ctx.ppCents(row.total);
      const invoicePending = ctx.fmRowRequests(row).filter(item => ctx.fmPaymentInvoiceStatus(item) === "待补发票" || item.invoiceReview === "returned");
      return { paid: paid / 100, reserved: reserved / 100, unpaid: Math.max(0, total - paid) / 100,
        available: Math.max(0, total - paid - reserved) / 100, paidFull: total > 0 && paid >= total, requests, records, invoicePending };
    };

ctx.fmId = function fmId(prefix,list) {
      const start=`${prefix}-${ctx.currentDateISO().replaceAll("-","")}-`; let serial=1;
      while(list.some(item=>item.id===`${start}${String(serial).padStart(3,"0")}`))serial++;
      return `${start}${String(serial).padStart(3,"0")}`;
    };

ctx.openPaymentTaskModal = function openPaymentTaskModal(taskId) {
      const task = ctx.paymentState.requests.find(request => request.id === taskId);
      if (!task) return;
      ctx.activePaymentTaskId = taskId;
      ctx.paymentTaskTitle.textContent = "付款登记";
      ctx.paymentTaskSubtitle.textContent = `${task.id} · ${task.supplier} · ${task.scenario ? (ctx.ppScenarios[task.scenario]?.label || "辅费") : "付款"}${task.installment ? task.installment === "deposit" ? " · 定金" : " · 尾款" : ""} · 财务完成付款后回填凭证。`;
      ctx.paymentTaskBody.innerHTML = `
        <div class="form-grid">
          <div class="field">
            <label>付款凭证号</label>
            <input id="paymentVoucher" value="${ctx.escapeHtml(task.voucher || "")}" placeholder="填写银行流水号或付款凭证号" required>
          </div>
          <div class="field">
            <label>付款日期</label>
            <input id="paymentDate" type="date" value="${ctx.escapeHtml(task.financeDate || ctx.currentDateISO())}" required>
          </div>
          <div class="field">
            <label>付款金额</label>
            <input id="paymentTaskAmount" type="number" value="${ctx.escapeHtml(task.amount)}" readonly>
          </div>
          <div class="field">
            <label>付款方式</label>
            <select id="paymentTaskMethod">
              ${(ctx.appSettings.paymentMethods || ctx.defaultAppSettings.paymentMethods).map(item => `<option value="${ctx.escapeHtml(item)}" ${task.paymentMethod === item ? "selected" : ""}>${ctx.escapeHtml(item)}</option>`).join("")}
            </select>
          </div>
          <div class="field full">
            <label>收款账户</label>
            <input id="paymentTaskAccount" value="${ctx.escapeHtml(task.account || "")}" placeholder="填写实际收款账户">
          </div>
          <div class="field full">
            <label>付款说明</label>
            <textarea id="paymentTaskNote" placeholder="填写付款完成说明或异常">${ctx.escapeHtml(task.note || "")}</textarea>
          </div>
          <div class="field full">
            <div class="form-hint">本次申请内容：${ctx.escapeHtml((task.orderIds || []).join("、") || task.subject || "非采购付款")} · ${ctx.escapeHtml(ctx.formatPaymentAmount(task.amount))}${task.sourceSnapshot ? `<br>采购合同 ${ctx.escapeHtml(task.sourceSnapshot.contractNumber)} · ${ctx.escapeHtml(task.sourceSnapshot.materialName)} · ${ctx.escapeHtml(task.sourceSnapshot.customer)}<br>期望付款日期 ${ctx.escapeHtml(task.dueDate)} · 开户银行 ${ctx.escapeHtml(task.bank || "未填写")}` : ""}</div>
          </div>
        </div>
      `;
      if (task.scenario) {
        const evidence = ctx.document.createElement("div");
        evidence.className = "pp-guidance";
        evidence.innerHTML = `采购订单 ${ctx.escapeHtml(task.contractNumber || "—")} · ${ctx.escapeHtml(task.settlement || "")}<br>采购发票 ${ctx.escapeHtml(task.invoiceNo || (task.invoiceRequiredLater ? "待采购补交" : "—"))} · 外购入库单 ${ctx.escapeHtml(task.warehouseNo || "—")}<br>附件：${ctx.escapeHtml((task.attachmentData?.evidence || []).map(file => file.name).join("、") || "已关联采购订单快照")}`;
        ctx.paymentTaskBody.prepend(evidence);
      }
      ctx.paymentTaskModal.classList.add("show");
      ctx.document.getElementById("paymentVoucher")?.focus();
    };

ctx.fmDialog = function fmDialog(id,title,subtitle) {
      let dialog=ctx.document.getElementById(id);
      if(!dialog){dialog=ctx.document.createElement("dialog");dialog.id=id;dialog.className="fm-dialog";ctx.document.body.appendChild(dialog);}
      dialog.setAttribute("aria-label",title);
      dialog.innerHTML=`<header class="pp-dialog-head"><div><h3>${ctx.escapeHtml(title)}</h3><p>${ctx.escapeHtml(subtitle)}</p></div><button type="button" class="secondary" data-fm-close aria-label="关闭">×</button></header><div class="pp-dialog-body"></div>`;
      ctx.handle(dialog.querySelector("[data-fm-close]"), 'onclick', ()=>dialog.close());
      return dialog;
    };

ctx.ppOpenInvoice = function ppOpenInvoice(rowKey,requestId="") {
      if(!ctx.ensureSpecificAccountForWrite("补交发票"))return;
      const row=ctx.ppAllRows().find(r=>r.rowKey===rowKey);if(!row)return;
      const candidates=[...ctx.ppRequests(row),...ctx.fmAllPayments().filter(item=>item.kind==="expense"&&item.expenseRowKey===rowKey&&ctx.purchaseRecordInCurrentAccount(item))].filter(item=>ctx.fmPaymentInvoiceStatus(item)!=="财务已核对");if(!candidates.length)return;
      const owner=ctx.selectedAccountSet,dialog=ctx.ppDialog("补交采购发票",`${row.contractNumber} · 从发票库选取，提交后等待财务核对`);
      dialog.querySelector(".pp-dialog-body").innerHTML=`<form id="fmSupplementForm"><div class="pp-form"><label class="full">关联付款申请<select name="requestId">${candidates.map(item=>`<option value="${ctx.escapeHtml(item.id)}" ${item.id===requestId?"selected":""}>${ctx.escapeHtml(item.id)} · ${item.kind==="expense"?"辅费":"货款"} · ${ctx.escapeHtml(item.supplier)} · ${ctx.ppMoney(item.amount)} · ${ctx.escapeHtml(ctx.fmPaymentInvoiceStatus(item))}</option>`).join("")}</select></label></div><section class="fm-section" data-fm-supplement-picker></section><p class="pp-error" role="alert" hidden></p><footer class="pp-dialog-foot"><button type="button" class="secondary" data-fm-supplement-new>新增发票</button><button type="submit" class="primary">提供给财务</button></footer></form>`;
      const form=dialog.querySelector("form");let ids=[];
      function picker(){const request=candidates.find(r=>r.id===form.elements.requestId.value);ids=[...(request.invoiceIds||[])];const root=form.querySelector("[data-fm-supplement-picker]");root.innerHTML=ctx.fmInvoicePickerHtml(request.kind==="expense"?`expense:${request.expenseId}`:row.rowKey,ids,request.id);ctx.fmBindPicker(root,next=>ids=next);}
      picker();ctx.handle(form.elements.requestId, 'onchange', picker);
      ctx.handle(form.querySelector("[data-fm-supplement-new]"), 'onclick', ()=>{const request=candidates.find(r=>r.id===form.elements.requestId.value);ctx.fmOpenInvoiceEditor({supplier:request.supplier,rowKey:request.kind==="expense"?undefined:row.rowKey,expenseId:request.expenseId,purpose:request.kind==="expense"?"expense":"goods",onSaved:picker});});
      ctx.handle(form, 'onsubmit', event=>{event.preventDefault();try{
        const request=ctx.paymentState.requests.find(r=>r.id===form.elements.requestId.value);
        if(owner!==ctx.selectedAccountSet||!request||!ctx.purchaseRecordInCurrentAccount(request))throw new Error("帐套或付款申请已变更，请重新打开。");
        const usages=ctx.fmBuildUsages(ids,request.kind==="expense"?`expense:${request.expenseId}`:row.rowKey,Number(request.amount),request.id),evidence=ctx.fmEvidenceFields(usages);
        Object.assign(request,evidence,{invoiceRequiredLater:false});const record=ctx.paymentState.records.find(r=>r.id===request.id);if(record)Object.assign(record,evidence,{invoiceRequiredLater:false});
        if(!ctx.persistProcurementPayments())throw new Error("补票保存失败，变更已撤回。");dialog.close();ctx.renderPaymentView();ctx.showToast("发票已提供给财务，当前为待核对状态。");
      }catch(error){ctx.fmError(form,error);}});if(!dialog.open)dialog.showModal();
    };

ctx.fmRenderInvoiceSource = function fmRenderInvoiceSource(body,files) {
      body.innerHTML=`<div class="fm-file-links">${files.map((file,index)=>`<button type="button" class="pp-link" data-fm-file="${index}">预览 ${ctx.escapeHtml(file.name)}</button><button type="button" class="pp-link" data-fm-download="${index}">下载</button>`).join("")||"尚未上传原件"}</div><div data-fm-preview-body></div>`;
      function preview(index){const file=files[index],root=body.querySelector("[data-fm-preview-body]");root.innerHTML="";if(!file)return; if(/^data:image\/(png|jpeg|webp);base64,/.test(file.data)){const img=ctx.document.createElement("img");img.className="fm-preview-image";img.src=file.data;img.alt=file.name;root.append(img);}else if(/^data:application\/pdf;base64,/.test(file.data)){const frame=ctx.document.createElement("iframe");frame.className="fm-preview-frame";frame.title=file.name;frame.src=file.data;root.append(frame);}else root.textContent="此文件请下载后查看。";}
      body.querySelectorAll("[data-fm-file]").forEach(b=>ctx.handle(b, 'onclick', ()=>preview(Number(b.dataset.fmFile))));
      body.querySelectorAll("[data-fm-download]").forEach(b=>ctx.handle(b, 'onclick', ()=>{const file=files[Number(b.dataset.fmDownload)],a=ctx.document.createElement("a");a.href=file.data;a.download=file.name;a.click();}));
      preview(0);
    };

ctx.fmInvalidateInvoiceReview = function fmInvalidateInvoiceReview(id) {
      [...ctx.paymentState.requests,...ctx.paymentState.records].filter(item=>item.invoiceIds?.includes(id)).forEach(item=>Object.assign(item,{invoiceReview:"pending",invoiceReviewedAt:"",invoiceReviewedBy:""}));
    };

ctx.ppVisibleRows = function ppVisibleRows(ignoreStatus = false) {
      return ctx.ppAllRows().filter(row => {
        const summary = ctx.ppSummary(row);
        return (ignoreStatus || ctx.ppView.status === "all" || (ctx.ppView.status === "paid" ? summary.paidFull : !summary.paidFull))
          && (!ctx.ppView.buyer || row.buyer === ctx.ppView.buyer)
          && ctx.paymentFuzzyMatches(row.buyer, ctx.ppView.buyerQuery)
          && (!ctx.ppView.invoiceOnly || summary.invoicePending.length > 0)
          && ctx.ppRowMatchesQuery(row,ctx.ppView.query)
          && ctx.ppRowMatchesQuery(row,ctx.searchTerm);
      });
    };

ctx.ppGroupRows = function ppGroupRows(rows) {
      const groups=new Map();
      rows.forEach(row=>{const key=ctx.ppSourceGroupKey(row);if(!groups.has(key))groups.set(key,{key,origin:row,rows:[]});groups.get(key).rows.push(row);});
      return [...groups.values()];
    };

ctx.ppPaymentRowHtml = function ppPaymentRowHtml(row, index, groupRows) {
      const s=ctx.ppSummary(row),last=s.requests[0];
      const progress=last?`${ctx.ppScenarios[last.scenario]?.label||"付款申请"}${last.installment?` · ${last.installment==="deposit"?"定金":"尾款"}`:""} · ${ctx.paymentStatusLabel(last.status)}`:"尚未申请付款";
      const customer=row.sourceOriginKind==="sales"?row.sourceCustomer||"待补充客户信息":"内部需求";
      const sourceCells = index === 0 ? `<td rowspan="${groupRows.length}" class="pp-source-number-cell pp-pinned-number"><strong data-pp-source-number>${ctx.escapeHtml(row.sourceOrderNo||row.orderId)}</strong><small>${ctx.escapeHtml(row.sourceOriginType||"采购需求")}${ctx.isConsolidatedAccountView()?` · ${ctx.escapeHtml(ctx.accountShortLabelById(row.accountSetId))}`:""}</small></td>
        <td rowspan="${groupRows.length}" class="pp-source-customer-cell"><strong data-pp-source-customer>${ctx.escapeHtml(customer)}</strong>${row.sourceOriginKind!=="sales"?`<small>${ctx.escapeHtml(row.sourceDepartment||row.sourceOwner||row.sourceOrderName||"内部采购")}</small>`:""}</td>` : "";
      return `<tr data-pp-row="${ctx.escapeHtml(row.rowKey)}">${sourceCells}
        <td><strong>${ctx.escapeHtml(row.contractNumber)}</strong><small>${ctx.escapeHtml(row.name)}${row.isDemo ? ` · 任务物料 ${ctx.escapeHtml(row.taskMaterialCode||"未编码")} · ${ctx.escapeHtml(row.taskMaterialQuantity)} ${ctx.escapeHtml(row.taskMaterialUnit)}` : ""}</small>${row.isDemo?'<small><span class="pp-badge">采购任务示例</span></small>':""}</td>
        <td><strong>${ctx.escapeHtml(row.supplier||"待确定供应商")}</strong><small>${ctx.escapeHtml(row.settlement||"按供应商约定")}</small></td><td>${ctx.escapeHtml(row.buyer)}</td><td>${ctx.ppBadge(row.arrival,row.arrived?"paid":"")}</td>
        <td class="pp-money">${ctx.ppMoney(row.total)}</td><td class="pp-money">${ctx.ppMoney(s.paid)}</td><td class="pp-money">${ctx.ppMoney(s.reserved)}</td><td class="pp-money"><strong>${ctx.ppMoney(s.available)}</strong></td>
        <td>${ctx.ppBadge(s.paidFull?"已支付":s.paid>0?"待支付 · 部分已付":"待支付",s.paidFull?"paid":"pending")}</td>
        <td><small style="margin-top:0">${ctx.escapeHtml(progress)}</small><small>${s.invoicePending.length?ctx.ppBadge("待补发票","pending"):last?ctx.ppBadge(ctx.fmPaymentInvoiceStatus(last),last.invoiceReview==="verified"?"paid":"pending"):"未提供发票"}</small><small>辅费 ${ctx.ppMoney(ctx.fmScopedExpenses().reduce((sum,expense)=>sum+ctx.ppCents(ctx.fmExpenseSummary(expense,row.rowKey).total),0)/100)}</small></td>
        <td><div class="pp-actions"><button type="button" class="pp-link" data-pp-apply="${ctx.escapeHtml(row.rowKey)}" title="${ctx.escapeHtml(ctx.ppApplicationBlockedReason(row)||"申请付款")}">申请付款</button>
        <button type="button" class="pp-link" data-pp-history="${ctx.escapeHtml(row.rowKey)}">查看进度</button>${ctx.fmRowRequests(row).some(item=>item.invoiceReview!=="verified")?`<button type="button" class="pp-link" data-pp-invoice="${ctx.escapeHtml(row.rowKey)}">提供 / 补发票</button>`:""}</div></td></tr>`;
    };

ctx.fmRenderInvoiceReviews = function fmRenderInvoiceReviews() {
      if(ctx.selectedRole!=="finance")return "";
      const tasks=ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount).filter(item=>ctx.fmSources.includes(item.sourceType)&&item.invoiceIds?.length&&item.invoiceReview!=="verified");
      return `<section class="pp-panel fm-section"><h4>财务发票核对 · ${tasks.length} 条</h4><p>付款登记和发票核对分别记录；预付已付款后仍可核对补交发票。</p>${tasks.map(task=>`<div class="fm-audit"><strong>${ctx.escapeHtml(task.id)} · ${ctx.escapeHtml(task.supplier)} · ${ctx.ppMoney(task.amount)}</strong><br>${ctx.escapeHtml(ctx.fmPaymentInvoiceStatus(task))}<div class="fm-file-links">${task.invoiceIds.map(id=>`<button type="button" class="pp-link" data-fm-preview="${ctx.escapeHtml(id)}">${ctx.escapeHtml(ctx.fmInvoice(id)?.invoiceNo||id)} · 查看原件</button>`).join("")}<button type="button" class="pp-link" data-fm-review="${ctx.escapeHtml(task.id)}">核对通过</button><button type="button" class="pp-link" data-fm-return="${ctx.escapeHtml(task.id)}">退回补充</button></div></div>`).join("")||"暂无待核对发票"}</section>`;
    };

ctx.ppBindBuyerPicker = function ppBindBuyerPicker(buyers) {
      const root = ctx.paymentBoard.querySelector("[data-pp-buyer-picker]"), input = root.querySelector("input"), menu = root.querySelector("[role=listbox]");
      let options = [], activeIndex = 0;
      function markActive() {
        menu.querySelectorAll("[data-pp-buyer-option]").forEach((button, index) => button.classList.toggle("active", index === activeIndex));
        input.setAttribute("aria-activedescendant", `ppBuyerOption${activeIndex}`);
      }
      function openMenu() {
        const query = ctx.ppView.buyer ? "" : input.value;
        const matches = buyers.filter(name => ctx.paymentFuzzyMatches(name, query));
        options = [{ value:"", label:"全部采购人员" }, ...matches.map(name => ({ value:name, label:name }))];
        activeIndex = ctx.ppView.buyer ? Math.max(0, options.findIndex(option => option.value === ctx.ppView.buyer)) : query && matches.length ? 1 : 0;
        menu.innerHTML = options.map((option, index) => `<button class="combobox-option" id="ppBuyerOption${index}" type="button" role="option" aria-selected="${option.value === ctx.ppView.buyer && !ctx.ppView.buyerQuery}" data-pp-buyer-option="${index}">${ctx.escapeHtml(option.label)}</button>`).join("") + (matches.length ? "" : `<div class="combobox-empty">没有匹配的采购人员</div>`);
        menu.hidden = false; root.classList.add("is-open"); input.setAttribute("aria-expanded", "true"); markActive();
      }
      function closeMenu() { menu.hidden = true; root.classList.remove("is-open"); input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); }
      function selectOption(option) {
        if (!option) return;
        ctx.ppView.buyer = option.value; ctx.ppView.buyerQuery = "";
        ctx.renderProcurementPaymentTable({ buyerFocus:true, buyerMenu:false, caret:option.value.length });
      }
      ctx.listen(input, "focus", openMenu);
      ctx.listen(input, "click", openMenu);
      ctx.listen(input, "input", () => {
        ctx.ppView.buyer = ""; ctx.ppView.buyerQuery = input.value;
        ctx.renderProcurementPaymentTable({ buyerFocus:true, buyerMenu:true, caret:input.selectionStart });
      });
      ctx.listen(input, "keydown", event => {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          if (menu.hidden) openMenu(); else { activeIndex = (activeIndex + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length; markActive(); }
          menu.querySelector(`#ppBuyerOption${activeIndex}`)?.scrollIntoView({block:"nearest"});
        } else if (event.key === "Enter" && !menu.hidden) { event.preventDefault(); selectOption(options[activeIndex]); }
        else if (event.key === "Escape") { event.preventDefault(); closeMenu(); }
        else if (event.key === "Tab") closeMenu();
      });
      ctx.listen(root.querySelector("[data-pp-buyer-toggle]"), "click", () => {
        const wasOpen = !menu.hidden; input.focus(); if (wasOpen) closeMenu(); else openMenu();
      });
      ctx.listen(menu, "pointerdown", event => {
        const button = event.target.closest("[data-pp-buyer-option]");
        if (!button) return;
        event.preventDefault(); selectOption(options[Number(button.dataset.ppBuyerOption)]);
      });
      ctx.listen(root, "focusout", event => { if (!root.contains(event.relatedTarget)) closeMenu(); });
      return { input, closeMenu };
    };

ctx.fmBindPaymentExtras = function fmBindPaymentExtras() {
      ctx.fmBindPreview(ctx.paymentBoard);
      for(const [selector,status] of [["[data-fm-review]","verified"],["[data-fm-return]","returned"]])ctx.paymentBoard.querySelectorAll(selector).forEach(button=>ctx.handle(button, 'onclick', ()=>{
        const id=button.dataset.fmReview||button.dataset.fmReturn,task=ctx.paymentState.requests.find(r=>r.id===id);
        if(ctx.selectedRole!=="finance"||!task||!ctx.purchaseRecordInCurrentAccount(task)||!ctx.ensureSpecificAccountForWrite("发票核对"))return;
        try{
          if(status==="verified"){if(!task.invoiceIds.every(id=>ctx.fmInvoiceReady(ctx.fmInvoice(id)))||ctx.ppCents(ctx.fmSum(task.invoiceUsages||[]))<ctx.ppCents(task.amount))throw new Error("发票原件或覆盖金额不完整，请退回补充。");}
          Object.assign(task,{invoiceReview:status,invoiceReviewedAt:ctx.currentTimeText(),invoiceReviewedBy:ctx.currentActorName()});const record=ctx.paymentState.records.find(r=>r.id===id);if(record)Object.assign(record,ctx.fmPaymentMetadata(task));
          if(!ctx.persistProcurementPayments())throw new Error("核对结果保存失败。");ctx.renderPaymentView();ctx.showToast(status==="verified"?"发票已完成财务核对。":"发票已退回，采购可补充后再次提供。");
        }catch(error){ctx.showToast(error.message);}
      }));
    };

ctx.paymentSearchMatches = function paymentSearchMatches(...values) {
      const term = ctx.searchTerm.trim();
      return !term || ctx.paymentFuzzyMatches(values.filter(Boolean).join(" "), term);
    };

ctx.renderPaymentCard = function renderPaymentCard(key, title, description, meta, body, extraClass = "") {
      const collapsed = ctx.paymentCollapsedPanels.has(key);
      return `
        <section class="payment-card ${collapsed ? "is-collapsed" : ""} ${extraClass}" data-payment-card="${ctx.escapeHtml(key)}">
          <div class="payment-card-head">
            <div class="payment-card-title">
              <button
                class="payment-collapse"
                type="button"
                data-payment-collapse="${ctx.escapeHtml(key)}"
                aria-expanded="${!collapsed}"
                aria-label="${ctx.escapeHtml(title)}，展开或折叠"
                title="展开或折叠">
                ${collapsed ? "+" : "−"}
              </button>
              <div>
                <h3>${ctx.escapeHtml(title)}</h3>
                <p>${ctx.escapeHtml(description)}</p>
              </div>
            </div>
            <span class="payment-card-meta">${ctx.escapeHtml(meta || "")}</span>
          </div>
          <div class="payment-card-body" data-payment-card-body ${collapsed ? "hidden" : ""}>
            ${body}
          </div>
        </section>
      `;
    };

ctx.renderPaymentTask = function renderPaymentTask(task, mode = "task") {
      const orderText = (task.orderIds || []).join("、") || "非采购单";
      const action = mode === "pool"
        ? `<input type="checkbox" data-payment-task-select="${ctx.escapeHtml(task.id)}" aria-label="选择${ctx.escapeHtml(task.id)}">`
        : task.status === "running"
          ? `<button class="primary" type="button" data-payment-task-open="${ctx.escapeHtml(task.id)}">去付款</button>`
          : `<span class="payment-status ${ctx.paymentStatusClass(task.status)}">${ctx.escapeHtml(ctx.paymentStatusLabel(task.status))}</span>`;
      return `
        <div class="payment-task">
          <div class="payment-task-head">
            <div>
              <strong>${ctx.escapeHtml(task.id)} · ${ctx.escapeHtml(task.supplier)}</strong>
              <span>${ctx.escapeHtml(ctx.paymentRequestKindLabel(task.kind))} · ${ctx.escapeHtml(orderText)} · ${ctx.escapeHtml(task.requestDate || "未记录日期")}</span>
            </div>
            ${action}
          </div>
          <span>${ctx.escapeHtml(task.note || "暂无付款说明")}</span>
          <span>付款金额 ${ctx.escapeHtml(ctx.formatPaymentAmount(task.amount))} · ${ctx.escapeHtml(task.paymentMethod || "未填写方式")} · ${ctx.escapeHtml(task.account || "未填写账户")}</span>
          ${mode === "pool" ? `
            <div class="payment-task-actions">
              <button class="secondary" type="button" data-payment-task-start="${ctx.escapeHtml(task.id)}">开始处理</button>
            </div>
          ` : ""}
        </div>
      `;
    };

ctx.paymentPoolOrders = function paymentPoolOrders() {
      const available = new Map(ctx.paymentOrdersEligible().map(order => [order.id, order]));
      ctx.paymentState.candidateIds = ctx.paymentState.candidateIds.filter(orderId => available.has(orderId));
      ctx.paymentState.selectedCandidateIds = ctx.paymentState.selectedCandidateIds.filter(orderId => available.has(orderId));
      return ctx.paymentState.candidateIds
        .map(orderId => available.get(orderId))
        .filter(Boolean)
        .filter(order => ctx.paymentSearchMatches(order.id, order.name, order.supplier, order.items, order.buyer));
    };

ctx.paymentOrderBalance = function paymentOrderBalance(order) {
      return Math.max(0, ctx.paymentOrderTotal(order) - ctx.paymentOrderPaidAmount(order.id) - ctx.paymentOrderReservedAmount(order.id));
    };

ctx.renderPaymentPicker = function renderPaymentPicker(kind, value, options, placeholder) {
      const matches = ctx.paymentMatchedOptions(options, value);
      return `
        <div class="payment-pick-shell">
          <input
            type="search"
            value="${ctx.escapeHtml(value || "")}"
            data-payment-picker="${ctx.escapeHtml(kind)}"
            placeholder="${ctx.escapeHtml(placeholder)}"
            autocomplete="off">
          <div class="payment-pick-results" data-payment-picker-results="${ctx.escapeHtml(kind)}">
            ${matches.length
              ? matches.map(option => `
                <button class="payment-pick-result ${option === value ? "selected" : ""}" type="button" data-payment-picker-option="${ctx.escapeHtml(kind)}" data-value="${ctx.escapeHtml(option)}">
                  ${ctx.escapeHtml(option)}
                </button>
              `).join("")
              : `<span class="muted">暂无匹配项</span>`}
          </div>
        </div>
      `;
    };

ctx.paymentCurrentSelectedOrders = function paymentCurrentSelectedOrders() {
      const selected = new Set(ctx.paymentState.selectedOrderIds);
      return ctx.paymentOrdersEligible().filter(order => selected.has(order.id));
    };

ctx.paymentDoneRecords = function paymentDoneRecords() {
      return ctx.paymentState.records
        .filter(record => record.kind === ctx.paymentState.tab)
        .filter(record => ctx.paymentDateInRange(record.paymentDate, ctx.paymentState.doneRange))
        .filter(record => !ctx.paymentState.doneSupplier || ctx.paymentFuzzyMatches(record.supplier, ctx.paymentState.doneSupplier))
        .filter(record => ctx.paymentSearchMatches(record.id, record.supplier, record.voucher, record.note, ...(record.orderIds || [])));
    };

ctx.paymentRangeOptions = function paymentRangeOptions(selected) {
      return `
        <option value="month" ${selected === "month" ? "selected" : ""}>本月</option>
        <option value="quarter" ${selected === "quarter" ? "selected" : ""}>本季度</option>
        <option value="year" ${selected === "year" ? "selected" : ""}>本年度</option>
        <option value="all" ${selected === "all" ? "selected" : ""}>全部</option>
      `;
    };
}
