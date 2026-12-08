// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.fmOpenLinkedOrder = function fmOpenLinkedOrder(rowKey,options={}) {
      const row=ctx.ppAllRows().find(item=>item.rowKey===rowKey);
      if(!row){ctx.showToast("当前帐套或权限下找不到该采购单，请在对应采购帐套查看。");return;}
      if(row.isDemo){ctx.showToast("采购任务示例数据不可关联发票，请先创建正式采购单。");return;}
      const invoices=ctx.fmScopedInvoices().filter(invoice=>ctx.fmInvoiceBelongsToOrder(invoice,rowKey)),expenses=ctx.fmScopedExpenses().filter(expense=>expense.allocations.some(link=>link.rowKey===rowKey)),summary=ctx.ppSummary(row);
      const dialog=ctx.fmDialog("financeLinkedOrder","关联采购订单",`${row.contractNumber} · ${row.supplier}`);
      const legacy=ctx.orders.find(order=>`order:${order.id}`===rowKey);
      dialog.querySelector(".pp-dialog-body").innerHTML=`<div class="pp-facts">${[["采购订单编号",row.contractNumber],["采购内容",row.name],["供应商",row.supplier],["采购员",row.buyer],["采购金额",ctx.ppMoney(row.total)],["到货情况",row.arrival]].map(([label,value])=>`<div><small>${label}</small><strong>${ctx.escapeHtml(value)}</strong></div>`).join("")}</div>${legacy?.lines?.length?`<section class="fm-section"><h4>采购单物料</h4><div class="fm-item-scroll"><table class="fm-item-table"><thead><tr><th>采购内容 / 规格</th><th>数量</th><th>单价</th><th>状态</th></tr></thead><tbody>${legacy.lines.map(line=>`<tr>${line.map(value=>`<td>${ctx.escapeHtml(value)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></section>`:""}<section class="fm-section"><h4>本采购订单下的发票 · ${invoices.length} 张</h4><p>货款发票直接关联采购单；辅费发票通过该订单的运输、卸货费用关联。</p>${invoices.map(invoice=>`<article class="fm-audit"><strong>${ctx.escapeHtml(invoice.invoiceNo)} · ${invoice.purpose==="expense"?"辅费发票":"货款发票"}</strong><small>${ctx.escapeHtml(invoice.supplier)} · ${ctx.ppMoney(invoice.totalAmount)} · ${ctx.escapeHtml(ctx.fmInvoiceStatus(invoice))}</small><div class="fm-file-links"><button class="pp-link" type="button" data-fm-order-invoice="${ctx.escapeHtml(invoice.id)}">查看发票详情</button>${invoice.originalFiles?.length?`<button class="pp-link" type="button" data-fm-preview="${ctx.escapeHtml(invoice.id)}">原件预览 / 下载</button>`:""}</div></article>`).join("")||"暂无关联发票"}</section><div class="fm-batch-total">货款已支付 ${ctx.ppMoney(summary.paid)} · 申请中 ${ctx.ppMoney(summary.reserved)}<br>本单辅费 ${ctx.ppMoney(expenses.reduce((sum,expense)=>sum+ctx.ppCents(ctx.fmExpenseSummary(expense,rowKey).total),0)/100)}</div>`;
      dialog.querySelectorAll("[data-fm-order-invoice]").forEach(button=>ctx.handle(button, 'onclick', ()=>{dialog.close();ctx.fmOpenInvoiceEditor({id:button.dataset.fmOrderInvoice});}));
      if(options.fromInvoiceEditor)dialog.querySelectorAll("[data-fm-order-invoice]").forEach(button=>button.remove());
      else {
        const upload=ctx.document.createElement("button");upload.type="button";upload.className="primary";upload.dataset.fmUploadForOrder=rowKey;upload.textContent="上传本单货款发票";
        ctx.handle(upload, 'onclick', ()=>{dialog.close();ctx.fmOpenInvoiceEditor({supplier:row.supplier,rowKey,purpose:"goods",mode:"upload"});});
        dialog.querySelector(".pp-dialog-body").append(upload);
      }
      ctx.fmBindPreview(dialog);dialog.showModal();
    };

ctx.ppReadAttachments = function ppReadAttachments(files) {
      const list = [...files];
      if (list.reduce((sum,file) => sum + file.size,0) > 2 * 1024 * 1024) return Promise.reject(new Error("单次附件合计请控制在 2MB 内，以便在当前原型保存。"));
      return Promise.all(list.map(file => new Promise((resolve,reject) => { const reader = new FileReader(); ctx.handle(reader, 'onload', () => resolve({name:file.name,type:file.type,size:file.size,data:reader.result})); ctx.handle(reader, 'onerror', () => reject(new Error("附件读取失败，请重新选择。"))); reader.readAsDataURL(file); })));
    };

ctx.fmPreviewInvoice = function fmPreviewInvoice(id) {
      const invoice=ctx.fmInvoice(id);if(!invoice||!ctx.purchaseInvoiceRecordInCurrentAccount(invoice))return;
      const dialog=ctx.fmDialog("financeInvoicePreview","发票原件",`${invoice.invoiceNo} · ${invoice.supplier}`),body=dialog.querySelector(".pp-dialog-body");
      ctx.fmRenderInvoiceSource(body,invoice.originalFiles||[]);dialog.showModal();
    };

ctx.purchaseExpensePoolTasks = function purchaseExpensePoolTasks() {
      return ctx.purchaseExpenseTasks
        .filter(ctx.purchaseExpenseTaskInCurrentAccount)
        .filter(task => ctx.purchaseExpenseRemainingAmount(task) > 0.005)
        .filter(task => ctx.purchaseExpenseGlobalSearchMatches(
          task.id,
          task.category,
          task.supplier,
          task.createdBy,
          task.note,
          ctx.purchaseExpenseAllocationText(task),
        ));
    };

ctx.selectedPurchaseExpenseTask = function selectedPurchaseExpenseTask() {
      const pool = ctx.purchaseExpensePoolTasks();
      return pool.find(task => task.id === ctx.purchaseExpenseState.selectedTaskId) || pool[0] || null;
    };

ctx.renderPurchaseExpenseCard = function renderPurchaseExpenseCard(key, title, description, meta, body) {
      const collapsed = ctx.purchaseExpenseCollapsedPanels.has(key);
      return `
        <section class="purchase-expense-card ${collapsed ? "is-collapsed" : ""}" data-purchase-expense-card="${ctx.escapeHtml(key)}">
          <div class="purchase-expense-card-head">
            <div class="purchase-expense-card-title">
              <button
                class="purchase-expense-collapse"
                type="button"
                data-purchase-expense-collapse="${ctx.escapeHtml(key)}"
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
            <span class="purchase-expense-card-meta">${ctx.escapeHtml(meta || "")}</span>
          </div>
          <div class="purchase-expense-card-body" data-purchase-expense-card-body ${collapsed ? "hidden" : ""}>
            ${body}
          </div>
        </section>
      `;
    };

ctx.purchaseExpenseAllocatedAmount = function purchaseExpenseAllocatedAmount(task) {
      return (task?.allocations || []).reduce((sum, item) => sum + Number(item.amount || 0), 0);
    };

ctx.purchaseExpenseRemainingAmount = function purchaseExpenseRemainingAmount(task) {
      return Math.max(0, Number(task?.amount || 0) - ctx.purchaseExpenseAllocatedAmount(task));
    };

ctx.purchaseExpenseTaskSummary = function purchaseExpenseTaskSummary(task) {
      return `${task.registeredAt || "未记录日期"} · ${task.category || "采购辅助费用"} · ${ctx.formatPaymentAmount(task.amount)}`;
    };

ctx.purchaseExpenseEligibleOrders = function purchaseExpenseEligibleOrders() {
      const buyer = String(ctx.purchaseExpenseState.buyer || ctx.purchaseExpenseState.buyerInput || "").trim();
      const supplier = String(ctx.purchaseExpenseState.supplier || ctx.purchaseExpenseState.supplierInput || "").trim();
      const term = String(ctx.purchaseExpenseState.orderSearch || "").trim();
      return ctx.accountScopedOrders()
        .filter(ctx.roleCanSee)
        .filter(order => !buyer || ctx.paymentFuzzyMatches(order.buyer, buyer))
        .filter(order => !supplier || ctx.paymentFuzzyMatches(order.supplier, supplier))
        .filter(order => !term || ctx.paymentFuzzyMatches(
          [order.id, order.name, order.supplier, order.buyer, order.items].join(" "),
          term,
        ));
    };

ctx.renderPurchaseExpensePicker = function renderPurchaseExpensePicker(kind, value, options, placeholder) {
      const matches = ctx.purchaseExpenseMatchedOptions(options, value);
      return `
        <div class="payment-pick-shell">
          <input
            type="search"
            value="${ctx.escapeHtml(value || "")}"
            data-purchase-expense-picker="${ctx.escapeHtml(kind)}"
            placeholder="${ctx.escapeHtml(placeholder)}"
            autocomplete="off">
          <div class="payment-pick-results" data-purchase-expense-picker-results="${ctx.escapeHtml(kind)}">
            ${matches.length
              ? matches.map(option => `
                <button class="payment-pick-result ${option === value ? "selected" : ""}" type="button" data-purchase-expense-picker-option="${ctx.escapeHtml(kind)}" data-value="${ctx.escapeHtml(option)}">
                  ${ctx.escapeHtml(option)}
                </button>
              `).join("")
              : `<span class="muted">暂无匹配项</span>`}
          </div>
        </div>
      `;
    };

ctx.purchaseExpenseBuyerOptions = function purchaseExpenseBuyerOptions() {
      return [...new Set([
        ...ctx.accountScopedOrders().map(order => order.buyer).filter(Boolean),
        ...ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount).map(task => task.buyer).filter(Boolean),
        ...ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount).flatMap(task => (task.allocations || []).map(item => item.buyer)).filter(Boolean),
      ])].sort();
    };

ctx.purchaseExpenseEntriesOf = function purchaseExpenseEntriesOf(order) {
      if (!order) return [];
      if (!Array.isArray(order.expenseEntries)) order.expenseEntries = [];
      return order.expenseEntries;
    };

ctx.purchaseExpenseOrderTotal = function purchaseExpenseOrderTotal(order) {
      return ctx.parsePaymentAmount(order?.amount);
    };

ctx.purchaseExpenseFilteredDoneTasks = function purchaseExpenseFilteredDoneTasks() {
      const term = ctx.normalizeSearchText(ctx.purchaseExpenseState.doneSearch);
      return ctx.purchaseExpenseDoneTasks().filter(task => {
        if (!ctx.purchaseExpenseDateInRange(task.doneAt || task.registeredAt, ctx.purchaseExpenseState.doneRange)) return false;
        if (!term) return true;
        return ctx.paymentFuzzyMatches(
          [
            task.id,
            task.category,
            task.supplier,
            task.createdBy,
            task.note,
            ctx.purchaseExpenseAllocationText(task),
          ].join(" "),
          term,
        );
      });
    };

ctx.purchaseExpenseAllocationText = function purchaseExpenseAllocationText(task) {
      const allocations = task?.allocations || [];
      if (!allocations.length) return "暂无分摊记录";
      return allocations.map(item =>
        `${item.orderId || "未关联订单"} ${item.orderName || ""} ${ctx.formatPaymentAmount(item.amount)}`,
      ).join("；");
    };

ctx.purchaseExpenseFilteredStatEntries = function purchaseExpenseFilteredStatEntries() {
      const category = ctx.purchaseExpenseState.statsCategory || "all";
      const buyer = String(ctx.purchaseExpenseState.statsBuyer || ctx.purchaseExpenseState.statsBuyerInput || "").trim();
      const supplier = String(ctx.purchaseExpenseState.statsSupplier || ctx.purchaseExpenseState.statsSupplierInput || "").trim();
      return ctx.purchaseExpenseStatEntries().filter(item => {
        if (ctx.purchaseExpenseState.statsRange !== "all" && !ctx.purchaseExpenseDateInRange(item.date, ctx.purchaseExpenseState.statsRange)) return false;
        if (category !== "all" && item.category !== category) return false;
        if (buyer && !ctx.paymentFuzzyMatches(item.buyer, buyer)) return false;
        if (supplier && !ctx.paymentFuzzyMatches(item.supplier, supplier)) return false;
        return true;
      });
    };

ctx.openPurchaseExpenseModal = function openPurchaseExpenseModal(){ctx.fmOpenExpenseEditor();};

ctx.bindPurchaseExpensePicker = function bindPurchaseExpensePicker(kind) {
      const input = ctx.expenseBoard.querySelector(`[data-purchase-expense-picker="${kind}"]`);
      const results = ctx.expenseBoard.querySelector(`[data-purchase-expense-picker-results="${kind}"]`);
      if (!input) return;
      const options = kind.includes("buyer") ? ctx.purchaseExpenseBuyerOptions() : ctx.purchaseExpenseSupplierOptions();
      const inputState = {
        buyer: "buyerInput",
        supplier: "supplierInput",
        stats_buyer: "statsBuyerInput",
        stats_supplier: "statsSupplierInput",
      }[kind];
      ctx.listen(input, "input", () => {
        ctx.purchaseExpenseState[inputState] = input.value;
        if (kind === "buyer") ctx.purchaseExpenseState.buyer = "";
        if (kind === "supplier") ctx.purchaseExpenseState.supplier = "";
        if (kind === "stats_buyer") ctx.purchaseExpenseState.statsBuyer = "";
        if (kind === "stats_supplier") ctx.purchaseExpenseState.statsSupplier = "";
        const matches = ctx.purchaseExpenseMatchedOptions(options, input.value);
        if (results) {
          results.innerHTML = matches.length
            ? matches.map(option => `<button class="payment-pick-result" type="button" data-purchase-expense-picker-option="${ctx.escapeHtml(kind)}" data-value="${ctx.escapeHtml(option)}">${ctx.escapeHtml(option)}</button>`).join("")
            : `<span class="muted">暂无匹配项</span>`;
        }
        if (kind === "buyer" || kind === "supplier") {
          ctx.purchaseExpenseState.selectedOrderIds = [];
          ctx.purchaseExpenseState.allocationAmounts = {};
          ctx.renderPurchaseExpenseView();
          ctx.expenseBoard.querySelector(`[data-purchase-expense-picker="${kind}"]`)?.focus();
        }
      });
      ctx.listen(input, "keydown", event => {
        if (event.key !== "Enter") return;
        event.preventDefault();
        const first = ctx.purchaseExpenseMatchedOptions(options, input.value, 1)[0];
        if (first) ctx.setPurchaseExpensePicker(kind, first);
      });
      ctx.listen(results, "click", event => {
        const button = event.target.closest("[data-purchase-expense-picker-option]");
        if (!button) return;
        ctx.setPurchaseExpensePicker(kind, button.dataset.value || "");
      });
    };

ctx.schedulePurchaseExpenseRender = function schedulePurchaseExpenseRender(input, stateKey) {
      ctx.window.clearTimeout(ctx.schedulePurchaseExpenseRender.timer);
      ctx.purchaseExpenseState[stateKey] = input.value;
      ctx.schedulePurchaseExpenseRender.timer = ctx.window.setTimeout(() => {
        ctx.renderPurchaseExpenseView();
        const attribute = {
          orderSearch: "order-search",
          doneSearch: "done-search",
        }[stateKey] || stateKey;
        const next = ctx.expenseBoard.querySelector(`[data-purchase-expense-${attribute}]`);
        if (next) {
          next.focus();
          next.setSelectionRange?.(next.value.length, next.value.length);
        }
      }, 120);
    };

ctx.savePurchaseExpenseAllocations = function savePurchaseExpenseAllocations() {
      const task = ctx.selectedPurchaseExpenseTask();
      if (!task) {
        ctx.showToast("请先选择待分摊采购辅助费用。");
        return;
      }
      if (!ctx.ensureRecordWritable(task, "该采购辅助费用")) return;
      const remaining = ctx.purchaseExpenseRemainingAmount(task);
      const items = (ctx.purchaseExpenseState.selectedOrderIds || [])
        .map(orderId => ctx.accountScopedOrders().find(order => order.id === orderId))
        .filter(Boolean)
        .map(order => ({
          order,
          amount: Number(ctx.purchaseExpenseState.allocationAmounts?.[order.id] || 0),
        }))
        .filter(item => item.amount > 0);
      const total = items.reduce((sum, item) => sum + item.amount, 0);
      if (!items.length) {
        ctx.showToast("请勾选采购订单并填写本次分摊金额。");
        return;
      }
      if (total - remaining > 0.005) {
        ctx.showToast("本次分摊金额不能超过该费用剩余金额。");
        return;
      }
      if (!ctx.appSettings.businessRules.allowExpenseMultipleAllocation && (task.allocations || []).length) {
        ctx.showToast("当前设置不允许同一笔采购辅助费用多次分摊。");
        return;
      }
      if (ctx.guardAccountOperation("expense-allocation", () => ctx.savePurchaseExpenseAllocations())) return;
      const actor = ctx.currentActorName();
      items.forEach(({ order, amount }) => {
        const time = ctx.currentTimeText();
        const entry = {
          id: `EXP-${task.id}-${order.id}-${ctx.purchaseExpenseEntriesOf(order).length + 1}`,
          taskId: task.id,
          subject: task.category,
          amount,
          time,
          by: actor,
          note: task.note || "",
        };
        ctx.purchaseExpenseEntriesOf(order).push(entry);
        task.allocations = task.allocations || [];
        task.allocations.push({
          orderId: order.id,
          orderName: order.name,
          supplier: order.supplier,
          buyer: order.buyer,
          category: task.category,
          amount,
          time,
          by: actor,
        });
        order.activity.unshift([
          "刚刚",
          "分摊采购辅助费用",
          `${task.category} ${ctx.formatPaymentAmount(amount)} 已分摊到采购订单 ${order.id}。`,
        ]);
      });
      const rest = ctx.purchaseExpenseRemainingAmount(task);
      ctx.purchaseExpenseState.selectedOrderIds = [];
      ctx.purchaseExpenseState.allocationAmounts = {};
      ctx.purchaseExpenseState.orderSearch = "";
      ctx.purchaseExpenseState.buyer = "";
      ctx.purchaseExpenseState.buyerInput = "";
      ctx.purchaseExpenseState.supplier = rest > 0.005 ? (task.supplier || "") : "";
      ctx.purchaseExpenseState.supplierInput = ctx.purchaseExpenseState.supplier;
      if (rest <= 0.005) {
        task.doneAt = ctx.currentDateISO();
        task.doneBy = actor;
        ctx.purchaseExpenseState.selectedTaskId = ctx.purchaseExpensePoolTasks()[0]?.id || "";
        ctx.showToast(`采购辅助费用已全部分摊，本次完成 ${ctx.formatPaymentAmount(total)}。`);
      } else {
        ctx.showToast(`本次已分摊 ${ctx.formatPaymentAmount(total)}，剩余 ${ctx.formatPaymentAmount(rest)}。`);
      }
      ctx.render();
    };

ctx.updatePurchaseExpenseGridResize = function updatePurchaseExpenseGridResize(clientX) {
      if (!ctx.purchaseExpenseResizeState) return;
      const { grid, key } = ctx.purchaseExpenseResizeState;
      const rect = grid.getBoundingClientRect();
      const available = Math.max(0, rect.width - 14);
      const minimum = Math.min(360, Math.max(260, available * .25));
      const first = Math.min(available - minimum, Math.max(minimum, clientX - rect.left));
      const second = Math.max(minimum, available - first);
      ctx.purchaseExpenseGridRatios[key] = [first, second];
      grid.style.gridTemplateColumns = `${first}px 14px ${second}px`;
    };

ctx.applyPurchaseExpenseGridLayout = function applyPurchaseExpenseGridLayout(grid, key) {
      if (ctx.window.innerWidth <= 1200) {
        grid.style.gridTemplateColumns = "1fr";
        return;
      }
      const ratios = ctx.purchaseExpenseGridRatios[key] || [1, 1];
      grid.style.gridTemplateColumns = `${ratios[0]}fr 14px ${ratios[1]}fr`;
    };

ctx.fmExpenseCoverage = function fmExpenseCoverage(expense) {return ctx.fmScopedInvoices().filter(ctx.fmInvoiceReady).reduce((s,i)=>s+ctx.ppCents(ctx.fmInvoiceAllocated(i,`expense:${expense.id}`)),0)/100;};

ctx.fmInvoiceAllocated = function fmInvoiceAllocated(invoice,target) {return ctx.fmSum((invoice.links||[]).filter(link=>ctx.fmTarget(link)===target));};

ctx.ppDialog = function ppDialog(title, subtitle) {
      let dialog = ctx.document.getElementById("purchasePaymentDialog");
      if (!dialog) {
        dialog = ctx.document.createElement("dialog"); dialog.id = "purchasePaymentDialog"; dialog.setAttribute("aria-labelledby", "ppDialogTitle"); ctx.document.body.appendChild(dialog);
        ctx.listen(dialog, "click", event => { if (event.target === dialog) { const rect = dialog.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close(); } });
      }
      dialog.innerHTML = `<header class="pp-dialog-head"><div><h3 id="ppDialogTitle">${ctx.escapeHtml(title)}</h3><p>${ctx.escapeHtml(subtitle)}</p></div><button type="button" class="secondary" data-pp-close aria-label="关闭">×</button></header><div class="pp-dialog-body"></div>`;
      ctx.listen(dialog.querySelector("[data-pp-close]"), "click", () => dialog.close());
      return dialog;
    };

ctx.ppSettlement = function ppSettlement(row) {
      return /承兑/.test(row.settlement || "") ? "承兑" : /月结/.test(row.settlement || "") ? "月结" : "现付";
    };

ctx.ppApplicationBlockedReason = function ppApplicationBlockedReason(row) {
      if (ctx.isConsolidatedAccountView()) return "当前为全部帐套汇总，只能查看。请切换到具体公司帐套后提交付款申请。";
      if (!row) return "当前采购单已不存在或不属于所选帐套，请重新选择采购单。";
      if (row.isDemo) return row.blockedReason || "当前为采购任务示例数据，请先生成正式采购单。";
      if (row.accountSetId && row.accountSetId !== ctx.selectedAccountSet) return `本采购单属于“${ctx.accountLabelById(row.accountSetId)}”，请切换到对应帐套后提交。`;
      if (!row.canApply) return row.blockedReason || "采购订单审批通过后可申请付款。";
      const summary = ctx.ppSummary(row);
      if (summary.available <= 0 && !ctx.fmScopedExpenses().some(e=>ctx.fmExpenseSummary(e,row.rowKey).available>0)) return summary.paidFull ? "本采购单货款和关联辅费已付清，无需再次申请付款。" : "本采购单的剩余金额已在申请中，请先查看财务处理进度。";
      return "";
    };

ctx.fmPaymentEvidenceHtml = function fmPaymentEvidenceHtml(row) {
      const drafts=ctx.ppDraft.expenseDrafts||{},expenses=ctx.fmScopedExpenses().filter(e=>e.allocations.some(l=>l.rowKey===row.rowKey));
      return `<section class="fm-section" data-fm-goods-invoices><h4>采购发票${ctx.ppDraft.scenario==="payable"?"（货款付款必选）":"（可先付款后补票）"}</h4><p>从发票管理检索已关联本采购单的发票，原件随引用提供给财务。</p>${ctx.fmInvoicePickerHtml(row.rowKey,ctx.ppDraft.invoiceIds||[])}<button type="button" class="pp-link" data-fm-quick-goods-invoice>＋ 新增发票并存入发票库</button></section>
        <section class="fm-section"><h4>一并申请辅费付款</h4><p>辅费分别支付给实际收款方，须提供对应发票。可只申请辅费，将货款金额填 0。</p>${expenses.map(expense=>{const s=ctx.fmExpenseSummary(expense,row.rowKey),draft=drafts[expense.id];return `<div class="fm-fee" data-fm-fee="${ctx.escapeHtml(expense.id)}"><div class="fm-fee-head"><input type="checkbox" data-fm-fee-select="${ctx.escapeHtml(expense.id)}" ${draft?"checked":""} ${s.available>0?"":"disabled"} aria-label="一并申请${ctx.escapeHtml(expense.category)}"><strong>${ctx.escapeHtml(expense.category)} · ${ctx.escapeHtml(expense.supplier)}</strong></div><small>本订单分摊 ${ctx.ppMoney(s.total)} · 已付 ${ctx.ppMoney(s.paid)} · 申请中 ${ctx.ppMoney(s.reserved)} · 可申请 ${ctx.ppMoney(s.available)} · ${ctx.escapeHtml(ctx.fmExpenseStatus(expense))}</small>${draft?`<div class="pp-form"><label>辅费申请金额 *<input type="number" min="0.01" max="${s.available}" step="0.01" data-fm-fee-field="amount" value="${draft.amount}" required></label><label>辅费收款账户 *<input data-fm-fee-field="account" value="${ctx.escapeHtml(draft.account)}" required></label><label>辅费开户银行<input data-fm-fee-field="bank" value="${ctx.escapeHtml(draft.bank)}"></label><label>辅费结算约定<select data-fm-fee-field="settlement">${["现付","月结","承兑"].map(v=>`<option ${draft.settlement===v?"selected":""}>${v}</option>`).join("")}</select></label><label>月结账期（天）<input type="number" min="1" max="365" data-fm-fee-field="monthDays" value="${draft.monthDays||30}"></label><label>辅费支付方式<select data-fm-fee-field="paymentMethod">${(ctx.appSettings.paymentMethods||ctx.defaultAppSettings.paymentMethods).map(v=>`<option ${draft.paymentMethod===v?"selected":""}>${ctx.escapeHtml(v)}</option>`).join("")}</select></label></div><div data-fm-fee-invoices>${ctx.fmInvoicePickerHtml(`expense:${expense.id}`,draft.invoiceIds||[])}</div>`:""}</div>`;}).join("")||"<p>本采购单暂无辅费，先到采购辅助费用登记并关联订单。</p>"}</section><div class="fm-batch-total" data-fm-batch-total></div>`;
    };

ctx.fmBindApplication = function fmBindApplication(form,row) {
      ctx.fmBindPicker(form.querySelector("[data-fm-goods-invoices]"),ids=>{ctx.ppDraft.invoiceIds=ids;});
      ctx.handle(form.querySelector("[data-fm-quick-goods-invoice]"), 'onclick', ()=>ctx.fmOpenInvoiceEditor({supplier:row.supplier,rowKey:row.rowKey,purpose:"goods",onSaved:invoice=>{if(invoice.links.some(l=>ctx.fmTarget(l)===row.rowKey)&&ctx.fmInvoiceReady(invoice))ctx.ppDraft.invoiceIds.push(invoice.id);ctx.ppRenderApplication();}}));
      form.querySelectorAll("[data-fm-fee-select]").forEach(input=>ctx.handle(input, 'onchange', ()=>{const expense=ctx.fmExpense(input.dataset.fmFeeSelect);if(input.checked)ctx.ppDraft.expenseDrafts[expense.id]={amount:ctx.fmExpenseSummary(expense,row.rowKey).available,account:expense.account,bank:expense.bank,settlement:expense.settlement,monthDays:expense.monthDays||30,paymentMethod:expense.paymentMethod,invoiceIds:ctx.fmInvoicesFor(`expense:${expense.id}`).filter(ctx.fmInvoiceReady).map(i=>i.id)};else delete ctx.ppDraft.expenseDrafts[expense.id];ctx.ppRenderApplication();}));
      form.querySelectorAll("[data-fm-fee]").forEach(root=>{
        const draft=ctx.ppDraft.expenseDrafts[root.dataset.fmFee];if(!draft)return;
        root.querySelectorAll("[data-fm-fee-field]").forEach(input=>ctx.handle(input, 'oninput', ()=>{draft[input.dataset.fmFeeField]=input.value;ctx.fmRefreshBatchTotal(form,row);}));
        ctx.fmBindPicker(root.querySelector("[data-fm-fee-invoices]"),ids=>draft.invoiceIds=ids);
      });
      ctx.listen(form.elements.amount, "input",()=>ctx.fmRefreshBatchTotal(form,row));ctx.fmRefreshBatchTotal(form,row);
    };

ctx.ppSubmitApplication = function ppSubmitApplication(event) {
      event.preventDefault();
      const form = event.currentTarget, errorBox = form.querySelector(".pp-error");
      try {
        const row = ctx.ppAllRows().find(item => item.rowKey === ctx.ppDraft.rowKey); if (!row) throw new Error("采购单已变更，请重新打开申请。");
        if (row.sourceKey && row.contractVersion !== ctx.ppDraft.contractVersion) throw new Error("采购单版本已变更，请重新打开申请。");
        if (row.accountSetId !== ctx.selectedAccountSet || !ctx.ensureSpecificAccountForWrite("付款申请")) throw new Error("帐套已变更，请重新打开申请。");
        const validated = ctx.fmValidateBatch(row, ctx.ppDraft);
        if (ctx.guardAccountOperation("payment-submit", () => ctx.ppSubmitApplication({preventDefault() {}, currentTarget:form}))) { ctx.document.getElementById("purchasePaymentDialog").close(); return; }
        const fields = { ...ctx.ppDraft, accountSetId: ctx.selectedAccountSet, contractNumber:row.contractNumber, contractVersion:row.contractVersion,
          paymentMethod: ctx.ppDraft.settlement === "承兑" ? "承兑汇票" : ctx.ppDraft.paymentMethod };
        const batch = ctx.fmSubmitBatch(row, fields, validated);
        ctx.document.getElementById("purchasePaymentDialog").close(); ctx.renderNav(); ctx.renderPaymentView();
        ctx.showToast(`${batch.batchId} 已提交：${batch.requests.length} 条付款明细，合计 ${ctx.ppMoney(batch.batchTotal)}，可查看财务处理进度。`);
      } catch(error) { errorBox.textContent = error.message; errorBox.hidden = false; const dialog=ctx.document.getElementById("purchasePaymentDialog"); if(!dialog.open)dialog.showModal(); }
    };

ctx.purchaseExpenseTaskInCurrentAccount = function purchaseExpenseTaskInCurrentAccount(task) {
      if (ctx.isConsolidatedAccountView()) return true;
      if (task?.accountSetId) return task.accountSetId === ctx.selectedAccountSet;
      const linkedOrder = (task?.allocations || [])
        .map(allocation => ctx.orders.find(order => order.id === allocation.orderId))
        .find(Boolean);
      return linkedOrder ? ctx.orderInCurrentAccount(linkedOrder) : true;
    };

ctx.parsePaymentAmount = function parsePaymentAmount(value) {
      const amount = Number.parseFloat(String(value ?? "").replace(/[^\d.-]/g, ""));
      return Number.isFinite(amount) ? amount : 0;
    };

ctx.renderSettingsPurchaseExpenseCategories = function renderSettingsPurchaseExpenseCategories() {
      if (!ctx.settingsPurchaseExpenseCategories) return;
      const categories = ctx.appSettings.purchaseExpenseCategories || [];
      ctx.settingsPurchaseExpenseCategories.innerHTML = categories.map((category, index) => `
        <div class="settings-list-row">
          <span>${ctx.escapeHtml(category)}</span>
          <button type="button" data-remove-purchase-expense-category="${index}" ${categories.length <= 1 ? "disabled" : ""}>删除</button>
        </div>
      `).join("");
      ctx.settingsPurchaseExpenseCategories.querySelectorAll("[data-remove-purchase-expense-category]").forEach(button => {
        ctx.listen(button, "click", () => {
          const index = Number(button.dataset.removePurchaseExpenseCategory);
          if (categories.length <= 1) return;
          const removeCategory = () => {
            categories.splice(index, 1);
            ctx.saveAppSettings();
            ctx.renderFilters();
            if (ctx.activeModule === "expense") ctx.renderPurchaseExpenseView();
            ctx.showToast("采购辅助费用类别已删除。");
          };
          if (ctx.guardAccountOperation("settings-save", removeCategory)) return;
          removeCategory();
        });
      });
    };

ctx.prepareProcurementPayment = function prepareProcurementPayment(key, fields) {
      const summary = ctx.procurementPaymentSummary(key), source = summary.source, amount = Number(fields.amount);
      if ((fields.contractNumber !== undefined && fields.contractNumber !== source.contractNumber) || (fields.contractVersion !== undefined && fields.contractVersion !== source.contractVersion)) throw new Error("采购单版本已变更，请重新打开付款申请。");
      if (fields.accountSetId !== ctx.selectedAccountSet) throw new Error("付款帐套已变更，请重新打开申请。");
      if (!Number.isFinite(amount) || amount <= 0 || Math.abs(amount * 100 - Math.round(amount * 100)) > 0.000001) throw new Error("申请金额须大于 0，最多保留两位小数。");
      if (Math.round(amount * 100) > Math.round(summary.remaining * 100)) throw new Error("申请金额超过可申请余额，请勿重复申请。");
      if (!summary.paymentMethods.includes(fields.paymentMethod) || !String(fields.account || "").trim() || !String(fields.note || "").trim()) throw new Error("请填写付款方式、收款账户和付款说明。");
      if (!/^\d{4}-\d{2}-\d{2}$/.test(fields.dueDate || "") || !Number.isFinite(Date.parse(fields.dueDate)) || new Date(fields.dueDate).toISOString().slice(0,10) !== fields.dueDate || fields.dueDate < ctx.currentDateISO()) throw new Error("请填写有效的期望付款日期，不能早于今天。");
      return {kind:"order",sourceType:"integrated-purchase",sourceKey:key,sourceSnapshot:source,
        orderIds:[source.orderId],supplier:source.supplier,buyer:source.requester,requester:source.requester,amount,
        paymentMethod:fields.paymentMethod,account:String(fields.account).trim(),bank:String(fields.bank || "").trim(),accountSetId:ctx.selectedAccountSet,
        note:`采购合同 ${source.contractNumber} · ${source.materialName}；${String(fields.note).trim()}`,dueDate:fields.dueDate,status:"pool",requestDate:ctx.currentDateISO(),financeDate:"",voucher:""};
    };

ctx.fmEvidenceFields = function fmEvidenceFields(usages) {return{invoiceIds:[...new Set(usages.map(u=>u.invoiceId))],invoiceUsages:usages,invoiceNo:[...new Set(usages.map(u=>ctx.fmInvoice(u.invoiceId)?.invoiceNo))].join("、"),invoiceReview:usages.length?"pending":"missing",invoiceSubmittedAt:usages.length?ctx.currentDateISO():""};};

ctx.ppNextId = function ppNextId() {
      const prefix = `MJ-FK-${ctx.currentDateISO().replaceAll("-", "")}-`, ids = new Set([...ctx.paymentState.requests,...ctx.paymentState.records].map(item=>item.id));
      let serial = 1; while (ids.has(`${prefix}${String(serial).padStart(3,"0")}`)) serial++;
      return `${prefix}${String(serial).padStart(3,"0")}`;
    };

ctx.ppLegacyOrigin = function ppLegacyOrigin(order) {
      const target=ctx.purchaseTargetDateInfo(order),sales=Boolean(order.salesOrderNo)||target.sourceType==="销售任务单";
      const linked=ctx.linkedSalesOrders.find(item=>item.orderNo===order.salesOrderNo||item.orderNo===target.sourceNo||item.displayNo===target.sourceNo);
      return {sourceOriginType:target.sourceType,sourceOriginKind:sales?"sales":target.sourceType,
        sourceOrderNo:order.salesOrderNo||linked?.orderNo||target.sourceNo||order.id,sourceOrderName:target.sourceName,
        sourceCustomer:sales?(order.salesOrderCustomer||order.customerName||order.customer||linked?.customerName||""):"",
        sourceDepartment:order.requestDepartment||"",sourceOwner:order.requester||order.owner||"",sourceCategory:""};
    };

ctx.fmInvoicePickerHtml = function fmInvoicePickerHtml(target,ids=[],exclude="") {
      const candidates=ctx.fmInvoicesFor(target);
      return `<input type="search" class="fm-search" data-fm-picker-search placeholder="搜索发票号、开票方"><div class="fm-list">${candidates.map(invoice=>{const available=ctx.fmInvoiceAvailable(invoice,target,exclude),ready=ctx.fmInvoiceReady(invoice);return `<div class="fm-choice" data-fm-picker-text="${ctx.escapeHtml(`${invoice.invoiceNo} ${invoice.supplier}`)}"><input type="checkbox" data-fm-pick-invoice="${ctx.escapeHtml(invoice.id)}" ${ids.includes(invoice.id)?"checked":""} ${ready&&available>0?"":"disabled"} aria-label="选取${ctx.escapeHtml(invoice.invoiceNo)}"><span>${ctx.escapeHtml(invoice.invoiceNo)} · ${ctx.escapeHtml(invoice.supplier)}<small>关联 ${ctx.ppMoney(ctx.fmInvoiceAllocated(invoice,target))} · 可提供 ${ctx.ppMoney(available)} · ${ready?"原件已存":ctx.fmInvoiceStatus(invoice)}</small></span><button type="button" class="pp-link" data-fm-preview="${ctx.escapeHtml(invoice.id)}">预览 / 下载</button></div>`;}).join("")||'<p>暂无关联发票。请新增，或到发票管理关联本采购单 / 辅费。</p>'}</div>`;
    };

ctx.fmBindPicker = function fmBindPicker(root,onChange) {
      ctx.handle(root.querySelector("[data-fm-picker-search]"), 'oninput', e=>root.querySelectorAll("[data-fm-picker-text]").forEach(row=>row.hidden=!ctx.paymentFuzzyMatches(row.dataset.fmPickerText,e.target.value)));
      root.querySelectorAll("[data-fm-pick-invoice]").forEach(input=>ctx.handle(input, 'onchange', ()=>onChange([...root.querySelectorAll("[data-fm-pick-invoice]:checked")].map(i=>i.dataset.fmPickInvoice))));
      ctx.fmBindPreview(root);
    };

ctx.fmBuildUsages = function fmBuildUsages(ids,target,amount,exclude="") {
      let remaining=ctx.ppCents(amount);const usages=[];
      [...new Set(ids)].forEach(id=>{
        const invoice=ctx.fmInvoice(id);if(!invoice||!ctx.purchaseInvoiceRecordInCurrentAccount(invoice)||!ctx.fmInvoiceReady(invoice)||ctx.fmInvoiceAllocated(invoice,target)<=0)throw new Error("所选发票的开票方、关联或原件不完整，请重新选择。");
        const cents=Math.min(remaining,ctx.ppCents(ctx.fmInvoiceAvailable(invoice,target,exclude)));
        if(cents>0){usages.push({invoiceId:id,target,amount:cents/100});remaining-=cents;}
      });
      if(remaining>0)throw new Error(`所选发票可提供金额不足，尚差 ${ctx.ppMoney(remaining/100)}，请补齐关联金额或原件。`);
      return usages;
    };

ctx.ppRowMatchesQuery = function ppRowMatchesQuery(row,query) {
      if(!String(query||"").trim())return true;
      const values=ctx.ppRowSearchValues(row);
      return /\d/.test(query)?values.some(value=>ctx.normalizeSearchText(value).includes(ctx.normalizeSearchText(query))):ctx.paymentFuzzyMatches(values.join(" "),query);
    };

ctx.ppSourceGroupKey = function ppSourceGroupKey(row) {
      return JSON.stringify([row.accountSetId,row.sourceOriginKind||row.sourceOriginType||"unknown",row.sourceOrderNo||row.orderId||row.rowKey]);
    };
}
