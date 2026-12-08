// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.fmPaymentMetadata = function fmPaymentMetadata(item) {return structuredClone({invoiceIds:item.invoiceIds||[],invoiceUsages:item.invoiceUsages||[],invoiceReview:item.invoiceReview,invoiceSubmittedAt:item.invoiceSubmittedAt,invoiceReviewedAt:item.invoiceReviewedAt,invoiceReviewedBy:item.invoiceReviewedBy,expenseId:item.expenseId,expenseRowKey:item.expenseRowKey,batchId:item.batchId,batchTotal:item.batchTotal,paymentPurpose:item.paymentPurpose,rowKey:item.rowKey,documentRequestId:item.documentRequestId});};

ctx.paymentStatusClass = function paymentStatusClass(status) {
      return status === "done" ? "done" : status === "running" ? "running" : "pool";
    };

ctx.paymentRequestKindLabel = function paymentRequestKindLabel(kind) {
      return kind === "non_order" ? "非采购付款" : "采购单付款";
    };

ctx.paymentOrdersEligible = function paymentOrdersEligible() {
      return ctx.accountScopedOrders().filter(order =>
        ctx.roleCanSee(order)
        && ["payment", "done"].includes(order.stage)
        && ctx.paymentOrderBalance(order) > 0
      );
    };

ctx.paymentOrderPaidAmount = function paymentOrderPaidAmount(orderId) {
      return ctx.paymentOrderRecords(orderId).reduce((sum, record) => sum + Number(record.amount || 0), 0);
    };

ctx.paymentOrderReservedAmount = function paymentOrderReservedAmount(orderId) {
      return ctx.paymentOrderPendingRequests(orderId).reduce((sum, request) => sum + Number(request.amount || 0), 0);
    };

ctx.paymentMatchedOptions = function paymentMatchedOptions(options, term, limit = 8) {
      const keyword = String(term || "").trim();
      return options.filter(option => !keyword || ctx.paymentFuzzyMatches(option, keyword)).slice(0, limit);
    };

ctx.paymentDateInRange = function paymentDateInRange(date, range) {
      if (!date || range === "all") return true;
      const current = ctx.currentDateISO();
      if (range === "month") return String(date).slice(0, 7) === current.slice(0, 7);
      if (range === "year") return String(date).slice(0, 4) === current.slice(0, 4);
      if (range === "quarter") {
        const currentMonth = Number(current.slice(5, 7));
        const dateMonth = Number(String(date).slice(5, 7));
        return String(date).slice(0, 4) === current.slice(0, 4)
          && Math.ceil(currentMonth / 3) === Math.ceil(dateMonth / 3);
      }
      return true;
    };

ctx.paymentGridWidths = function paymentGridWidths(grid, key) {
      const rect = grid.getBoundingClientRect();
      const ratios = ctx.paymentGridRatios[key] || [1, 1, 1];
      const available = Math.max(0, rect.width - 28);
      const total = ratios.reduce((sum, value) => sum + value, 0) || 1;
      return ratios.map(value => available * value / total);
    };

ctx.purchaseInvoiceMatchedOptions = function purchaseInvoiceMatchedOptions(options, value) {
      return options.filter(option => !value || ctx.paymentFuzzyMatches(option, value)).slice(0, 10);
    };

ctx.purchaseInvoiceLineSource = function purchaseInvoiceLineSource(order, line, index) {
      if (Array.isArray(line)) {
        const quantity = String(line[1] || "");
        const unitPrice = String(line[2] || "");
        return {
          lineIndex: index,
          content: String(line[0] || `采购明细 ${index + 1}`),
          quantity,
          unitPrice,
          unit: quantity.replace(/^[\s\d,.]+/, "").trim(),
          status: String(line[3] || "待处理"),
          rawAmount: ctx.parsePaymentAmount(unitPrice) * ctx.parsePaymentAmount(quantity),
        };
      }
      const row = line || {};
      const quantity = String(row.quantity || "");
      const unitPrice = String(row.unitPrice || "");
      const content = String(row.productName || row.model || row.brand || `采购明细 ${index + 1}`);
      const explicitAmount = ctx.parsePaymentAmount(row.amount);
      const calculatedAmount = ctx.parsePaymentAmount(unitPrice) * ctx.parsePaymentAmount(quantity);
      return {
        lineIndex: index,
        content,
        quantity,
        unitPrice,
        unit: String(row.unit || quantity.replace(/^[\s\d,.]+/, "").trim()),
        status: String(row.status || "待处理"),
        rawAmount: explicitAmount > 0 ? explicitAmount : calculatedAmount,
      };
    };

ctx.fmInvoiceSearchValues = function fmInvoiceSearchValues(invoice) {
      const values=[invoice.invoiceNo,invoice.supplier,invoice.note,...(invoice.invoiceItems||[]).map(item=>`${item.name} ${item.specification||""}`)];
      (invoice.links||[]).forEach(link=>{
        values.push(ctx.fmLinkLabel(link));
        if(link.kind==="expense")ctx.fmExpense(link.expenseId)?.allocations.forEach(allocation=>values.push(ctx.fmLinkLabel({kind:"order",...allocation})));
      });
      return values;
    };

ctx.fmInvoiceBelongsToOrder = function fmInvoiceBelongsToOrder(invoice,rowKey) {
      return (invoice.links||[]).some(link=>link.kind==="expense" ? ctx.fmExpense(link.expenseId)?.allocations.some(allocation=>allocation.rowKey===rowKey) : link.rowKey===rowKey);
    };

ctx.purchaseExpenseGlobalSearchMatches = function purchaseExpenseGlobalSearchMatches(...values) {
      const term = String(ctx.searchTerm || "").trim();
      return !term || ctx.paymentFuzzyMatches(values.filter(Boolean).join(" "), term);
    };

ctx.purchaseExpenseMatchedOptions = function purchaseExpenseMatchedOptions(options, value) {
      return options
        .filter(option => !value || ctx.paymentFuzzyMatches(option, value))
        .slice(0, 8);
    };

ctx.purchaseExpenseDoneTasks = function purchaseExpenseDoneTasks() {
      return ctx.purchaseExpenseTasks
        .filter(ctx.purchaseExpenseTaskInCurrentAccount)
        .filter(task => ctx.purchaseExpenseRemainingAmount(task) <= 0.005 && (task.allocations || []).length)
        .filter(task => ctx.purchaseExpenseGlobalSearchMatches(
          task.id,
          task.category,
          task.supplier,
          task.createdBy,
          task.note,
          ctx.purchaseExpenseAllocationText(task),
        ));
    };

ctx.purchaseExpenseDateInRange = function purchaseExpenseDateInRange(date, range) {
      return ctx.paymentDateInRange(date, range);
    };

ctx.purchaseExpenseStatEntries = function purchaseExpenseStatEntries() {
      return ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount).flatMap(task => (task.allocations || []).map(allocation => ({
        task,
        allocation,
        date: String(allocation.time || task.doneAt || task.registeredAt || "").slice(0, 10),
        category: allocation.category || task.category || "采购辅助费用",
        buyer: allocation.buyer || task.buyer || "",
        supplier: allocation.supplier || task.supplier || "",
        orderId: allocation.orderId || "",
        orderName: allocation.orderName || "",
        amount: Number(allocation.amount || 0),
      }))).filter(item => item.amount > 0)
        .filter(item => ctx.purchaseExpenseGlobalSearchMatches(
          item.task.id,
          item.category,
          item.buyer,
          item.supplier,
          item.orderId,
          item.orderName,
        ));
    };

ctx.setPurchaseExpensePicker = function setPurchaseExpensePicker(kind, value) {
      if (kind === "buyer") {
        ctx.purchaseExpenseState.buyer = value;
        ctx.purchaseExpenseState.buyerInput = value;
        ctx.purchaseExpenseState.selectedOrderIds = [];
        ctx.purchaseExpenseState.allocationAmounts = {};
      } else if (kind === "supplier") {
        ctx.purchaseExpenseState.supplier = value;
        ctx.purchaseExpenseState.supplierInput = value;
        ctx.purchaseExpenseState.selectedOrderIds = [];
        ctx.purchaseExpenseState.allocationAmounts = {};
      } else if (kind === "stats_buyer") {
        ctx.purchaseExpenseState.statsBuyer = value;
        ctx.purchaseExpenseState.statsBuyerInput = value;
      } else if (kind === "stats_supplier") {
        ctx.purchaseExpenseState.statsSupplier = value;
        ctx.purchaseExpenseState.statsSupplierInput = value;
      }
      ctx.renderPurchaseExpenseView();
    };

ctx.fmRefreshBatchTotal = function fmRefreshBatchTotal(form,row) {
      const fees=Object.values(ctx.ppDraft.expenseDrafts||{}),goods=Number(ctx.ppDraft.amount)||0,total=(ctx.ppCents(goods)+fees.reduce((sum,e)=>sum+ctx.ppCents(e.amount),0))/100;
      form.querySelector("[data-fm-batch-total]").innerHTML=`货款 ${ctx.ppMoney(goods)} ＋ 辅费 ${ctx.ppMoney(total-goods)} ＝ 本次合计 <strong>${ctx.ppMoney(total)}</strong><br>将按收款方生成 ${Number(goods>0)+fees.length} 条付款明细，财务逐笔处理并回填凭证。`;
    };

ctx.fmValidateBatch = function fmValidateBatch(row,fields) {
      if(!row.canApply)throw new Error(row.blockedReason||"采购订单尚未审批通过。");
      if(!ctx.fmValidDate(fields.dueDate)||fields.dueDate<ctx.currentDateISO()||!fields.note.trim())throw new Error("请填写有效的期望付款日期和付款说明。");
      const amount=Number(fields.amount),expenseEntries=Object.entries(fields.expenseDrafts||{});
      if(!Number.isFinite(amount)||amount<0||Math.abs(amount*100-ctx.ppCents(amount))>0.000001)throw new Error("货款须为非负金额，最多两位小数。");
      if(amount===0&&!expenseEntries.length)throw new Error("请选择货款或辅费，申请金额不能全部为 0。");
      if(amount>0)ctx.ppValidateFields(row,fields);
      const goodsUsages=amount>0&&fields.invoiceIds?.length ? ctx.fmBuildUsages(fields.invoiceIds,row.rowKey,amount) : [];
      if(amount>0&&fields.scenario==="payable"&&!goodsUsages.length)throw new Error("应付货款须从发票库选择采购发票及原件。");
      const expenses=expenseEntries.map(([id,draft])=>{
        const expense=ctx.fmExpense(id),s=expense&&ctx.fmExpenseSummary(expense,row.rowKey);
        if(!expense||!ctx.purchaseRecordInCurrentAccount(expense)||!expense.allocations.some(l=>l.rowKey===row.rowKey)||!ctx.fmValidAmount(draft.amount)||ctx.ppCents(draft.amount)>ctx.ppCents(s.available))throw new Error("辅费金额超过本订单可申请余额，请勿重复申请。");
        if(!draft.account?.trim())throw new Error(`请填写 ${expense.category} 的实际收款账户。`);
        if(!["现付","月结","承兑"].includes(draft.settlement))throw new Error("请选择辅费结算约定。");
        if(draft.settlement==="月结"&&(!Number.isInteger(Number(draft.monthDays))||Number(draft.monthDays)<1||Number(draft.monthDays)>365))throw new Error("辅费月结账期须为 1 至 365 天。");
        if(!draft.invoiceIds?.length&&(!expense.invoiceLater||!expense.invoiceLaterReason||!ctx.fmValidDate(expense.invoiceDue)||!expense.invoiceOwner))throw new Error("辅费先付后票须登记原因、补票日期及责任人，交财务确认。"); const usages=draft.invoiceIds?.length?ctx.fmBuildUsages(draft.invoiceIds,`expense:${id}`,Number(draft.amount)):[];
        return{expense,draft,usages};
      });
      return{goodsUsages,expenses};
    };

ctx.procurementPaymentSummary = function procurementPaymentSummary(key) {
      const source = ctx.document.getElementById("integratedModuleFrame").contentWindow.mjPurchasePaymentSource(key);
      if (ctx.isConsolidatedAccountView()) throw new Error("请切换到具体公司帐套后申请付款。");
      const requests = ctx.paymentState.requests.filter(item => item.sourceType === "integrated-purchase" && item.sourceKey === key);
      if (requests.some(item => item.accountSetId !== ctx.selectedAccountSet)) throw new Error("该采购合同已有其他帐套的付款申请，请切回原付款帐套。");
      const reserved = requests.reduce((sum,item) => sum + Math.round(item.amount * 100), 0);
      return {source, requests:structuredClone(requests), remaining:Math.max(0, Math.round(source.total * 100) - reserved) / 100,
        accountSetId:ctx.selectedAccountSet, accountLabel:ctx.accountLabelById(ctx.selectedAccountSet), paymentMethods:[...(ctx.appSettings.paymentMethods || ctx.defaultAppSettings.paymentMethods)]};
    };

ctx.fmInvoiceAvailable = function fmInvoiceAvailable(invoice,target,exclude="") {
      const used=ctx.fmAllPayments().filter(request=>request.id!==exclude&&request.accountSetId===invoice.accountSetId).reduce((sum,request)=>sum+(request.invoiceUsages||[]).filter(usage=>usage.invoiceId===invoice.id&&usage.target===target).reduce((s,usage)=>s+ctx.ppCents(usage.amount),0),0);
      return Math.max(0,ctx.ppCents(ctx.fmInvoiceAllocated(invoice,target))-used)/100;
    };

ctx.ppRowSearchValues = function ppRowSearchValues(row) {
      return [row.sourceOrderNo,row.sourceOrderName,row.sourceCustomer,row.sourceOriginType,row.sourceCategory,row.sourceDepartment,
        row.contractNumber,row.orderId,row.name,row.supplier,row.buyer];
    };

ctx.paymentOrderRecords = function paymentOrderRecords(orderId) {
      return ctx.paymentState.records
        .filter(ctx.purchaseRecordInCurrentAccount)
        .filter(record => record.kind !== "expense" && (record.orderIds || []).includes(orderId));
    };

ctx.paymentOrderPendingRequests = function paymentOrderPendingRequests(orderId) {
      return ctx.paymentState.requests
        .filter(ctx.purchaseRecordInCurrentAccount)
        .filter(request =>
          request.kind !== "expense" && request.status !== "done" && (request.orderIds || []).includes(orderId)
        );
    };

ctx.saveNodeInvoiceMatch = function saveNodeInvoiceMatch(orderId, root = ctx.nodeOperationModalBody) {
      const order = ctx.orders.find(item => item.id === orderId);
      if (!order) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      const invoiceNo = ctx.nodeInvoiceValue(root, "invoiceNo");
      const invoiceDate = ctx.nodeInvoiceValue(root, "invoiceDate") || ctx.currentDateISO();
      const invoiceType = ctx.nodeInvoiceValue(root, "invoiceType") || (ctx.appSettings.invoiceTypes[0] || "增值税专用发票");
      const supplier = order.supplier || "";
      const note = ctx.nodeInvoiceValue(root, "note");
      const allocations = [];
      root.querySelectorAll("[data-node-invoice-line-amount]").forEach(input => {
        const [targetOrderId, lineIndexText] = String(input.dataset.nodeInvoiceLineAmount || "").split("|");
        if (targetOrderId !== order.id) return;
        const amount = Number(input.value || 0);
        if (amount <= 0) return;
        const line = ctx.purchaseInvoiceOrderLines(order).find(item => Number(item.lineIndex) === Number(lineIndexText));
        if (!line) return;
        const remaining = ctx.purchaseInvoiceLineRemainingAmount(order, line);
        allocations.push({
          orderId: order.id,
          orderName: order.name,
          lineIndex: line.lineIndex,
          lineContent: line.content,
          amount,
          remaining,
          matchedAt: ctx.currentTimeText(),
          by: ctx.currentActorName(),
        });
      });
      const allocationTotal = allocations.reduce((sum, item) => sum + item.amount, 0);
      const totalAmount = Number(ctx.nodeInvoiceValue(root, "invoiceAmount") || allocationTotal);
      if (!invoiceNo || !supplier || totalAmount <= 0) {
        ctx.showToast("请填写发票号码和大于 0 的发票金额。");
        return;
      }
      if (!allocations.length) {
        ctx.showToast("请至少填写一条采购内容的本次匹配金额。");
        return;
      }
      const over = allocations.find(item => item.amount - item.remaining > 0.005);
      if (over) {
        ctx.showToast(`${over.lineContent} 的匹配金额超过剩余可匹配金额。`);
        return;
      }
      if (allocationTotal - totalAmount > 0.005) {
        ctx.showToast("本次匹配金额不能超过发票金额。");
        return;
      }
      if (ctx.guardAccountOperation("node-invoice-match", () => ctx.saveNodeInvoiceMatch(orderId, root))) return;
      const record = {
        id: `MJ-JXFP-${ctx.localDateCompact()}-${String(ctx.purchaseInvoiceRecords.length + 1).padStart(3, "0")}`,
        supplier,
        invoiceNo,
        invoiceType,
        invoiceDate,
        totalAmount,
        accountSetId: order.accountSetId || ctx.selectedAccountSet,
        note,
        createdBy: ctx.currentActorName(),
        allocations,
      };
      ctx.purchaseInvoiceRecords.unshift(record);
      order.invoiceEntries = Array.isArray(order.invoiceEntries) ? order.invoiceEntries : [];
      allocations.forEach(item => {
        order.invoiceEntries.push({
          id: `INV-${record.id}-${item.lineIndex}-${order.invoiceEntries.length + 1}`,
          invoiceId: record.id,
          invoiceNo,
          amount: item.amount,
          lineIndex: item.lineIndex,
          lineContent: item.lineContent,
          by: item.by,
          time: item.matchedAt,
        });
      });
      order.activity.unshift(["刚刚", "匹配进项发票", `${invoiceNo} 已匹配当前采购单 ${ctx.formatPaymentAmount(allocationTotal)}。`]);
      ctx.refreshAfterOperationChange();
      if (ctx.activeModule === "invoice") ctx.renderPurchaseInvoiceView();
      ctx.showToast("当前采购单的进项发票匹配已保存。");
    };

ctx.submitNodePaymentRequest = function submitNodePaymentRequest(orderId, root = ctx.nodeOperationModalBody) {
      const order = ctx.orders.find(item => item.id === orderId);
      if (!order) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      const amount = Number(ctx.nodePaymentValue(root, "amount") || 0);
      const balance = ctx.paymentOrderBalance(order);
      if (amount <= 0) {
        ctx.showToast("请填写大于 0 的付款申请金额。");
        return;
      }
      if (amount - balance > 0.005) {
        ctx.showToast("付款申请金额不能超过当前采购单可付款余额。");
        return;
      }
      if (ctx.guardAccountOperation("payment-submit", () => ctx.submitNodePaymentRequest(orderId, root))) return;
      const request = {
        id: `MJ-FK-${ctx.localDateCompact()}-${String(ctx.paymentState.requests.length + 1).padStart(3, "0")}`,
        kind: "order",
        orderIds: [order.id],
        supplier: order.supplier,
        buyer: order.buyer || ctx.currentActorName(),
        requester: ctx.currentActorName(),
        amount,
        paymentMethod: ctx.nodePaymentValue(root, "paymentMethod") || "银行转账",
        account: ctx.nodePaymentValue(root, "account") || "供应商对公账户",
        accountSetId: order.accountSetId || ctx.selectedAccountSet,
        note: ctx.nodePaymentValue(root, "note") || "采购单付款申请。",
        status: "running",
        requestDate: ctx.currentDateISO(),
        financeDate: "",
        voucher: "",
      };
      ctx.paymentState.requests.unshift(request);
      if (!ctx.paymentState.candidateIds.includes(order.id)) ctx.paymentState.candidateIds.unshift(order.id);
      if (!ctx.paymentState.selectedCandidateIds.includes(order.id)) ctx.paymentState.selectedCandidateIds.unshift(order.id);
      order.activity.unshift(["刚刚", "提交付款申请", `${ctx.currentActorName()} 提交 ${ctx.formatPaymentAmount(amount)} 的采购付款申请。`]);
      ctx.refreshAfterOperationChange();
      if (ctx.activeModule === "payment") ctx.renderPaymentView();
      ctx.showToast("当前采购单的付款申请已提交。");
    };

ctx.saveNodeExpenseAllocation = function saveNodeExpenseAllocation(orderId, root = ctx.nodeOperationModalBody) {
      const order = ctx.orders.find(item => item.id === orderId);
      if (!order) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      const amount = Number(ctx.nodeExpenseValue(root, "amount") || 0);
      const category = ctx.nodeExpenseValue(root, "category") || "采购辅助费用";
      const date = ctx.nodeExpenseValue(root, "date") || ctx.currentDateISO();
      const createdBy = ctx.nodeExpenseValue(root, "createdBy") || ctx.currentActorName();
      const note = ctx.nodeExpenseValue(root, "note");
      if (amount <= 0) {
        ctx.showToast("请填写大于 0 的采购辅助费用金额。");
        return;
      }
      if (ctx.guardAccountOperation("node-expense-save", () => ctx.saveNodeExpenseAllocation(orderId, root))) return;
      const task = {
        id: `MJ-CGFY-${ctx.localDateCompact()}-${String(ctx.purchaseExpenseTasks.length + 1).padStart(3, "0")}`,
        registeredAt: date,
        category,
        amount,
        supplier: order.supplier,
        buyer: order.buyer || "",
        accountSetId: order.accountSetId || ctx.selectedAccountSet,
        createdBy,
        note,
        allocations: [{
          orderId: order.id,
          orderName: order.name,
          supplier: order.supplier,
          buyer: order.buyer || "",
          amount,
          time: ctx.currentTimeText(),
          by: createdBy,
        }],
        doneAt: ctx.currentTimeText(),
      };
      ctx.purchaseExpenseTasks.unshift(task);
      ctx.purchaseExpenseEntriesOf(order).unshift({
        id: `${task.id}-${order.id}`,
        taskId: task.id,
        subject: category,
        category,
        amount,
        supplier: order.supplier,
        buyer: order.buyer || "",
        date,
        time: ctx.currentTimeText(),
        by: createdBy,
        createdBy,
        note,
      });
      order.activity.unshift(["刚刚", "采购辅助费用已分摊", `${category} ${ctx.formatPaymentAmount(amount)} 已分摊到当前采购单。`]);
      ctx.refreshAfterOperationChange();
      if (ctx.activeModule === "expense") ctx.renderPurchaseExpenseView();
      ctx.showToast("当前采购单的采购辅助费用已保存并分摊。");
    };

ctx.renderNodeInvoiceModule = function renderNodeInvoiceModule(order, node, state, options = {}) {
      const editMode = Boolean(options.editMode);
      const disabled = editMode ? "" : "disabled";
      const lines = ctx.purchaseInvoiceOrderLines(order);
      const records = ctx.purchaseInvoiceRecords.filter(record => (record.allocations || []).some(item => item.orderId === order.id));
      const orderMatched = ctx.purchaseInvoiceOrderMatchedAmount(order);
      const orderRemaining = ctx.purchaseInvoiceOrderRemainingAmount(order);
      return `
        <div class="node-linked-module">
          <div class="purchase-invoice-board">
            <div class="payment-card-toolbar">
              <div>
                <strong>进项发票管理 · ${ctx.escapeHtml(order.id)}</strong>
                <div class="payment-board-note">对应左侧“进项发票管理”模块，当前窗口只匹配这张采购订单的采购内容。</div>
              </div>
              ${ctx.nodeModulePermission(editMode)}
            </div>
            <div class="purchase-invoice-grid">
              ${ctx.nodeModuleCard("invoice", "invoice-input", "新增进项发票", "登记供应商发票，再匹配当前采购单内容。", orderRemaining > 0 ? "待匹配" : "已匹配", `
                <div class="purchase-invoice-form">
                  <label class="field"><span>发票日期</span><input type="date" value="${ctx.escapeHtml(ctx.currentDateISO())}" data-node-invoice-field="invoiceDate" ${disabled}></label>
                  <label class="field"><span>发票号码</span><input type="text" value="" data-node-invoice-field="invoiceNo" placeholder="输入发票号码" ${disabled}></label>
                  <label class="field"><span>发票类型</span><select data-node-invoice-field="invoiceType" ${disabled}>${(ctx.appSettings.invoiceTypes || ctx.defaultAppSettings.invoiceTypes).map(type => `<option value="${ctx.escapeHtml(type)}">${ctx.escapeHtml(type)}</option>`).join("")}</select></label>
                  <label class="field"><span>发票金额</span><input type="number" min="0.01" step="0.01" value="${ctx.escapeHtml(orderRemaining || "")}" data-node-invoice-field="invoiceAmount" placeholder="价税合计" ${disabled}></label>
                  <label class="field full"><span>供应商</span><input value="${ctx.escapeHtml(order.supplier || "")}" readonly></label>
                  <label class="field full"><span>发票备注</span><textarea data-node-invoice-field="note" placeholder="填写发票来源、开票内容、补充说明等" ${disabled}></textarea></label>
                </div>
                <div class="purchase-invoice-summary">
                  <div class="purchase-invoice-pill">订单金额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderTotal(order)))}</strong></div>
                  <div class="purchase-invoice-pill">已匹配<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(orderMatched))}</strong></div>
                  <div class="purchase-invoice-pill">待匹配<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(orderRemaining))}</strong></div>
                </div>
              `)}
              ${ctx.nodeModuleCard("invoice", "invoice-order", "供应商采购订单", "这里固定为当前采购订单，逻辑与进项发票管理中的订单选择一致。", "当前订单", `
                <div class="purchase-invoice-table-wrap">
                  <table class="purchase-invoice-table">
                    <thead><tr><th>采购订单</th><th style="width:110px;">采购员</th><th style="width:120px;">订单金额</th><th style="width:120px;">已匹配</th><th style="width:120px;">剩余可匹配</th><th style="width:92px;">阶段</th></tr></thead>
                    <tbody><tr>
                      <td class="order-cell"><strong>${ctx.escapeHtml(order.id)}</strong><span>${ctx.escapeHtml(order.name)} · ${ctx.escapeHtml(order.items)}</span></td>
                      <td>${ctx.escapeHtml(order.buyer || "待分配")}</td>
                      <td>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderTotal(order)))}</td>
                      <td>${ctx.escapeHtml(ctx.formatPaymentAmount(orderMatched))}</td>
                      <td class="invoice-line-amount">${ctx.escapeHtml(ctx.formatPaymentAmount(orderRemaining))}</td>
                      <td><span class="status-pill ${state === "done" ? "done" : "progress"}">${ctx.escapeHtml(order.stageLabel || "执行中")}</span></td>
                    </tr></tbody>
                  </table>
                </div>
              `)}
            </div>
            ${ctx.nodeModuleCard("invoice", "invoice-selection", "选择进项发票匹配内容", "当前采购单内容可以只匹配部分金额，同一内容也可以被多张发票分次匹配。", `剩余 ${ctx.formatPaymentAmount(orderRemaining)}`, `
              <div class="purchase-invoice-head">
                <div>
                  <strong>当前采购单明细</strong>
                  <span class="muted">填写本次匹配金额后保存；金额不能超过对应内容剩余可匹配金额。</span>
                </div>
                <button class="primary" type="button" data-node-invoice-save="${ctx.escapeHtml(order.id)}" ${disabled}>保存本次匹配</button>
              </div>
              <div class="purchase-invoice-table-wrap">
                <table class="purchase-invoice-table purchase-invoice-line-table">
                  <thead><tr><th>采购内容</th><th style="width:116px;">数量/单位</th><th style="width:108px;">含税单价</th><th style="width:120px;">订单内容金额</th><th style="width:120px;">已匹配</th><th style="width:120px;">剩余可匹配</th><th style="width:148px;">本次匹配金额</th></tr></thead>
                  <tbody>${lines.map(line => {
                    const matched = ctx.purchaseInvoiceLineMatchedAmount(order.id, line.lineIndex);
                    const remaining = ctx.purchaseInvoiceLineRemainingAmount(order, line);
                    return `
                      <tr>
                        <td class="order-cell"><strong>${ctx.escapeHtml(line.content)}</strong><span>${ctx.escapeHtml(line.status || "待处理")}</span></td>
                        <td>${ctx.escapeHtml(ctx.purchaseInvoiceQuantityLabel(line))}</td>
                        <td>${ctx.escapeHtml(line.unitPrice || "待报价")}</td>
                        <td>${ctx.escapeHtml(ctx.formatPaymentAmount(line.baseAmount))}</td>
                        <td>${ctx.escapeHtml(ctx.formatPaymentAmount(matched))}</td>
                        <td class="invoice-line-amount">${ctx.escapeHtml(ctx.formatPaymentAmount(remaining))}</td>
                        <td><input type="number" min="0.01" step="0.01" max="${ctx.escapeHtml(remaining)}" data-node-invoice-line-amount="${ctx.escapeHtml(order.id)}|${ctx.escapeHtml(line.lineIndex)}" placeholder="输入匹配金额" ${remaining <= 0.005 || !editMode ? "disabled" : ""}></td>
                      </tr>
                    `;
                  }).join("")}</tbody>
                </table>
              </div>
              <div class="purchase-invoice-hint">保存后会生成进项发票记录，并回写到当前采购订单的进项发票节点。</div>
            `)}
            <div class="purchase-invoice-grid bottom">
              ${ctx.nodeModuleCard("invoice", "invoice-records", "进项发票记录", "当前采购单已匹配过的进项发票。", `${records.length} 笔`, records.length ? `
                <div class="purchase-invoice-records">${records.map(record => {
                  const status = ctx.purchaseInvoiceStatus(record);
                  const matched = (record.allocations || []).filter(item => item.orderId === order.id).reduce((sum, item) => sum + Number(item.amount || 0), 0);
                  return `
                    <div class="purchase-invoice-record">
                      <div class="purchase-invoice-record-head"><div><strong>${ctx.escapeHtml(record.invoiceNo || record.id)}</strong><span>${ctx.escapeHtml(record.supplier)} · ${ctx.escapeHtml(record.invoiceDate || "未填写日期")} · ${ctx.escapeHtml(record.invoiceType || "未填写类型")}</span></div><span class="purchase-invoice-status ${status}">${ctx.escapeHtml(ctx.purchaseInvoiceStatusLabel(status))}</span></div>
                      <span>本订单匹配 ${ctx.escapeHtml(ctx.formatPaymentAmount(matched))} · 发票总额 ${ctx.escapeHtml(ctx.formatPaymentAmount(record.totalAmount))}</span>
                      <span>${ctx.escapeHtml(record.note || "暂无发票备注")}</span>
                    </div>
                  `;
                }).join("")}</div>
              ` : `<div class="purchase-invoice-empty"><strong>当前采购单暂无进项发票记录</strong><span>保存匹配后会显示在这里。</span></div>`)}
              ${ctx.nodeModuleCard("invoice", "invoice-stats", "进项发票统计查询", "当前采购单的发票匹配汇总。", ctx.formatPaymentAmount(orderMatched), `
                <div class="purchase-invoice-stat-grid">
                  <div class="purchase-invoice-pill">订单金额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderTotal(order)))}</strong></div>
                  <div class="purchase-invoice-pill">已匹配金额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(orderMatched))}</strong></div>
                  <div class="purchase-invoice-pill">待匹配金额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(orderRemaining))}</strong></div>
                  <div class="purchase-invoice-pill">发票笔数<strong>${ctx.escapeHtml(String(records.length))}</strong></div>
                </div>
              `)}
            </div>
          </div>
        </div>
      `;
    };
}
