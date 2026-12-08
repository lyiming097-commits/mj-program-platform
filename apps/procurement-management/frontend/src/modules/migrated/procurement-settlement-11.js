// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderNodePaymentModule = function renderNodePaymentModule(order, node, state, options = {}) {
      const editMode = Boolean(options.editMode);
      const disabled = editMode ? "" : "disabled";
      const pending = ctx.paymentOrderPendingRequests(order.id);
      const records = ctx.paymentOrderRecords(order.id);
      const balance = ctx.paymentOrderBalance(order);
      const defaultAmount = balance || ctx.paymentOrderTotal(order);
      return `
        <div class="node-linked-module">
          <div class="payment-board">
            <div class="payment-card-toolbar">
              <div>
                <strong>付款管理 · ${ctx.escapeHtml(order.id)}</strong>
                <div class="payment-board-note">对应左侧“付款管理”模块，当前窗口只显示并处理这张采购订单的付款申请和付款记录。</div>
              </div>
              ${ctx.nodeModulePermission(editMode)}
            </div>
            <div class="payment-tabs" role="tablist" aria-label="付款管理类型">
              <button class="payment-tab active" type="button" role="tab" aria-selected="true">采购单付款</button>
              <button class="payment-tab" type="button" role="tab" aria-selected="false" disabled>非采购单付款</button>
            </div>
            <div class="payment-board-note">采购人员发起付款申请，财务审核付款后回填付款凭证。</div>
            <div class="payment-grid">
              ${ctx.nodeModuleCard("payment", "payment-pool", "待付款申请池", "当前采购单的可付款余额和待处理申请。", pending.length ? `${pending.length} 条申请` : "当前订单", `
                <div class="payment-list">
                  <div class="payment-list-row">
                    <div class="payment-list-row-main">
                      <div>
                        <strong>${ctx.escapeHtml(order.id)} · ${ctx.escapeHtml(order.name)}</strong>
                        <span>${ctx.escapeHtml(order.supplier)} · ${ctx.escapeHtml(order.buyer || "待分配采购员")} · ${ctx.escapeHtml(order.items)}</span>
                        <span>采购单金额 ${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderTotal(order)))} · 已付 ${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderPaidAmount(order.id)))} · 可申请 ${ctx.escapeHtml(ctx.formatPaymentAmount(balance))}</span>
                      </div>
                    </div>
                  </div>
                </div>
              `)}
              ${ctx.nodeModuleCard("payment", "payment-new", "新增付款", "当前供应商和采购单已锁定，可直接填写付款方式、账户和说明。", balance > 0 ? "可申请" : "无余额", `
                <div class="payment-form-grid">
                  <label class="payment-field"><label>供应商</label><input value="${ctx.escapeHtml(order.supplier || "")}" readonly></label>
                  <label class="payment-field"><label>采购订单</label><input value="${ctx.escapeHtml(order.id)}" readonly></label>
                  <label class="payment-field"><label>申请金额</label><input type="number" min="0.01" step="0.01" max="${ctx.escapeHtml(balance)}" value="${ctx.escapeHtml(defaultAmount || "")}" data-node-payment-field="amount" ${disabled}></label>
                  <label class="payment-field"><label>付款方式</label><select data-node-payment-field="paymentMethod" ${disabled}>${(ctx.appSettings.paymentMethods || ctx.defaultAppSettings.paymentMethods).map(item => `<option value="${ctx.escapeHtml(item)}">${ctx.escapeHtml(item)}</option>`).join("")}</select></label>
                  <label class="payment-field full"><label>收款账户</label><input value="供应商对公账户" data-node-payment-field="account" placeholder="填写供应商收款账户" ${disabled}></label>
                  <label class="payment-field full"><label>付款说明</label><textarea data-node-payment-field="note" placeholder="填写对账、入库、合同或付款说明" ${disabled}>当前采购单付款申请。</textarea></label>
                </div>
              `)}
              ${ctx.nodeModuleCard("payment", "payment-selection", "选择付款内容", "当前窗口固定为本采购单，可修改本次付款金额后提交申请。", ctx.formatPaymentAmount(defaultAmount), `
                <div class="payment-selection">
                  <div class="payment-selection-row">
                    <div>
                      <strong>${ctx.escapeHtml(order.id)} · ${ctx.escapeHtml(order.supplier)}</strong>
                      <span>${ctx.escapeHtml(order.name)} · 剩余可付款 ${ctx.escapeHtml(ctx.formatPaymentAmount(balance))}</span>
                    </div>
                    <span class="payment-amount">${ctx.escapeHtml(ctx.formatPaymentAmount(defaultAmount))}</span>
                  </div>
                </div>
                <div class="payment-action-row">
                  <button class="primary" type="button" data-node-payment-submit="${ctx.escapeHtml(order.id)}" ${disabled || balance <= 0 ? "disabled" : ""}>提交付款申请</button>
                </div>
              `)}
            </div>
            <div class="payment-grid bottom">
              ${ctx.nodeModuleCard("payment", "payment-tasks", "财务付款任务", "待财务审核、付款并回填付款凭证的申请。", `${pending.length} 条`, pending.length ? `<div class="payment-list compact">${pending.map(task => ctx.renderPaymentTask(task, task.status === "pool" ? "pool" : "task")).join("")}</div>` : `<div class="payment-empty"><strong>当前采购单暂无待付款任务</strong><span>提交付款申请后会显示在这里。</span></div>`)}
              ${ctx.nodeModuleCard("payment", "payment-done", "财务已付款", "当前采购单已付款记录、付款凭证和付款日期。", `${records.length} 笔`, records.length ? `<div class="payment-list compact">${records.map(record => `
                <div class="payment-record">
                  <div class="payment-record-head"><div><strong>${ctx.escapeHtml(record.id)} · ${ctx.escapeHtml(record.supplier)}</strong><span>${ctx.escapeHtml(record.paymentDate || "未记录日期")}</span></div><span class="payment-status done">${ctx.escapeHtml(ctx.formatPaymentAmount(record.amount))}</span></div>
                  <span>${ctx.escapeHtml(record.voucher || "未填写付款凭证")} · ${ctx.escapeHtml(record.paymentMethod || "未填写方式")} · ${ctx.escapeHtml(record.account || "未填写账户")}</span>
                  <span>${ctx.escapeHtml(record.note || "暂无付款说明")}</span>
                </div>
              `).join("")}</div>` : `<div class="payment-empty"><strong>当前采购单暂无已付款记录</strong><span>财务完成付款登记后会显示在这里。</span></div>`)}
              ${ctx.nodeModuleCard("payment", "payment-stats", "付款情况查询", "当前采购单付款汇总。", ctx.formatPaymentAmount(ctx.paymentOrderPaidAmount(order.id)), `
                <div class="payment-summary-pills">
                  <div class="payment-summary-pill"><span>订单金额</span><strong>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderTotal(order)))}</strong></div>
                  <div class="payment-summary-pill"><span>已付款</span><strong>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderPaidAmount(order.id)))}</strong></div>
                  <div class="payment-summary-pill"><span>待付款</span><strong>${ctx.escapeHtml(ctx.formatPaymentAmount(balance))}</strong></div>
                  <div class="payment-summary-pill"><span>付款申请</span><strong>${ctx.escapeHtml(String(pending.length))}</strong></div>
                </div>
              `)}
            </div>
          </div>
        </div>
      `;
    };

ctx.renderNodeExpenseModule = function renderNodeExpenseModule(order, node, state, options = {}) {
      const editMode = Boolean(options.editMode);
      const disabled = editMode ? "" : "disabled";
      const entries = ctx.purchaseExpenseEntriesOf(order);
      const total = ctx.purchaseExpenseOrderExpenseTotal(order);
      const poolTasks = ctx.purchaseExpenseTasks.filter(task => ctx.purchaseExpenseRemainingAmount(task) > 0.005 && (!task.supplier || task.supplier === order.supplier));
      return `
        <div class="node-linked-module">
          <div class="purchase-expense-board">
            <div class="payment-card-toolbar">
              <div>
                <strong>采购辅助费用管理 · ${ctx.escapeHtml(order.id)}</strong>
                <div class="payment-board-note">对应左侧“采购辅助费用”模块，当前窗口只登记和查看这张采购订单的辅助费用。</div>
              </div>
              ${ctx.nodeModulePermission(editMode)}
            </div>
            <div class="purchase-expense-grid">
              ${ctx.nodeModuleCard("expense", "expense-pool", "待分摊费用", "显示可分摊到当前供应商/采购单的费用池记录。", `${poolTasks.length} 笔`, poolTasks.length ? `<div class="purchase-expense-list">${poolTasks.slice(0, 4).map(task => `
                <div class="purchase-expense-task">
                  <div class="purchase-expense-task-head"><div><strong>${ctx.escapeHtml(ctx.purchaseExpenseTaskSummary(task))}</strong><span>${ctx.escapeHtml(task.supplier || "未指定供应商")} · 登记人 ${ctx.escapeHtml(task.createdBy || "未记录")}</span></div><span class="purchase-expense-status pool">待分摊</span></div>
                  <div class="purchase-expense-pill-grid"><div class="purchase-expense-pill">费用总额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(task.amount))}</strong></div><div class="purchase-expense-pill">剩余<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseExpenseRemainingAmount(task)))}</strong></div></div>
                </div>
              `).join("")}</div>` : `<div class="purchase-expense-empty"><strong>暂无待分摊费用</strong><span>可在右侧直接为当前采购单新增费用。</span></div>`)}
              ${ctx.nodeModuleCard("expense", "expense-allocation", "费用分摊操作", "新增一笔采购辅助费用并直接分摊到当前采购订单。", "当前订单", `
                <div class="purchase-expense-tools">
                  <label class="field"><span>费用日期</span><input type="date" value="${ctx.escapeHtml(ctx.currentDateISO())}" data-node-expense-field="date" ${disabled}></label>
                  <label class="field"><span>费用类别</span><select data-node-expense-field="category" ${disabled}>${ctx.appSettings.purchaseExpenseCategories.map(category => `<option value="${ctx.escapeHtml(category)}">${ctx.escapeHtml(category)}</option>`).join("")}</select></label>
                  <label class="field"><span>费用金额</span><input type="number" min="0.01" step="0.01" data-node-expense-field="amount" placeholder="输入金额" ${disabled}></label>
                  <label class="field"><span>登记人</span><input value="${ctx.escapeHtml(ctx.currentActorName())}" data-node-expense-field="createdBy" ${disabled}></label>
                  <label class="field full"><span>费用说明</span><input data-node-expense-field="note" placeholder="填写运输、搬运、检测等费用说明" ${disabled}></label>
                </div>
                <div class="purchase-expense-head">
                  <div><strong>${ctx.escapeHtml(order.id)} · ${ctx.escapeHtml(order.name)}</strong><span class="muted">${ctx.escapeHtml(order.supplier)} · 当前已有采购辅助费用 ${ctx.escapeHtml(ctx.formatPaymentAmount(total))}</span></div>
                  <button class="primary" type="button" data-node-expense-save="${ctx.escapeHtml(order.id)}" ${disabled}>保存本次分摊</button>
                </div>
              `)}
            </div>
            <div class="purchase-expense-grid bottom">
              ${ctx.nodeModuleCard("expense", "expense-done", "已完成费用记录", "当前采购单已经登记/分摊的采购辅助费用。", `${entries.length} 笔`, entries.length ? `<div class="purchase-expense-list">${entries.map(entry => `
                <div class="purchase-expense-record">
                  <div class="purchase-expense-record-head"><div><strong>${ctx.escapeHtml(entry.subject || entry.category || "采购辅助费用")} · ${ctx.escapeHtml(ctx.formatPaymentAmount(entry.amount))}</strong><span>${ctx.escapeHtml(entry.time || entry.date || "未记录日期")} · ${ctx.escapeHtml(entry.by || entry.createdBy || "未记录")}</span></div><span class="purchase-expense-status done">已分摊</span></div>
                  <span>${ctx.escapeHtml(entry.note || "暂无说明")}</span>
                </div>
              `).join("")}</div>` : `<div class="purchase-expense-empty"><strong>当前采购单暂无采购辅助费用</strong><span>保存费用后会显示在这里。</span></div>`)}
              ${ctx.nodeModuleCard("expense", "expense-stats", "费用统计查询", "当前采购单采购辅助费用汇总。", ctx.formatPaymentAmount(total), `
                <div class="purchase-expense-stat-grid">
                  <div class="purchase-expense-pill">采购金额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseExpenseOrderTotal(order)))}</strong></div>
                  <div class="purchase-expense-pill">费用总额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(total))}</strong></div>
                  <div class="purchase-expense-pill">费用笔数<strong>${ctx.escapeHtml(String(entries.length))}</strong></div>
                  <div class="purchase-expense-pill">供应商<strong>${ctx.escapeHtml(order.supplier || "待定")}</strong></div>
                </div>
              `)}
            </div>
          </div>
        </div>
      `;
    };

ctx.purchaseExpenseOrderExpenseTotal = function purchaseExpenseOrderExpenseTotal(order) {
      return ctx.purchaseExpenseEntriesOf(order).reduce((sum, item) => sum + Number(item.amount || 0), 0);
    };

ctx.nodeInvoiceValue = function nodeInvoiceValue(root, field) {
      return root.querySelector(`[data-node-invoice-field="${field}"]`)?.value.trim() || "";
    };

ctx.nodePaymentValue = function nodePaymentValue(root, field) {
      return root.querySelector(`[data-node-payment-field="${field}"]`)?.value.trim() || "";
    };

ctx.nodeExpenseValue = function nodeExpenseValue(root, field) {
      return root.querySelector(`[data-node-expense-field="${field}"]`)?.value.trim() || "";
    };

ctx.savePaymentTask = function savePaymentTask(event) {
      event.preventDefault();
      const task = ctx.paymentState.requests.find(request => request.id === ctx.activePaymentTaskId);
      if (!task) return;
      if (["integrated-purchase", "procurement-table", "procurement-expense"].includes(task.sourceType) && !["finance","manager"].includes(ctx.selectedRole)) {
        ctx.showToast("采购付款申请由财务人员登记付款。");
        return;
      }
      if (!ctx.ensureRecordWritable(task, "该付款任务")) return;
      const voucher = ctx.document.getElementById("paymentVoucher")?.value.trim();
      const paymentDate = ctx.document.getElementById("paymentDate")?.value;
      if (!voucher || !paymentDate) {
        ctx.showToast("请填写付款凭证号和付款日期。");
        return;
      }
      if (ctx.guardAccountOperation("payment-register", () => ctx.savePaymentTask(event))) return;
      if (task.status === "done" || ctx.paymentState.records.some(item => item.id === task.id)) { ctx.showToast("该申请已登记付款，请勿重复登记。"); return; }
      task.status = "done";
      task.voucher = voucher;
      task.financeDate = paymentDate;
      task.paymentMethod = ctx.document.getElementById("paymentTaskMethod")?.value || task.paymentMethod;
      task.account = ctx.document.getElementById("paymentTaskAccount")?.value.trim() || task.account;
      task.note = ctx.document.getElementById("paymentTaskNote")?.value.trim() || task.note;
      ctx.paymentState.records.unshift({
        id: task.id,
        ...ctx.fmPaymentMetadata(task),
        ...(["integrated-purchase", "procurement-table", "procurement-expense"].includes(task.sourceType) ? {sourceType:task.sourceType,sourceKey:task.sourceKey,sourceSnapshot:task.sourceSnapshot,bank:task.bank,scenario:task.scenario,installment:task.installment,settlement:task.settlement,monthDays:task.monthDays,contractNumber:task.contractNumber,invoiceNo:task.invoiceNo,invoiceRequiredLater:task.invoiceRequiredLater,invoiceDue:task.invoiceDue,warehouseNo:task.warehouseNo,attachmentData:task.attachmentData,dueDate:task.dueDate,requestDate:task.requestDate} : {}),
        kind: task.kind,
        orderIds: [...(task.orderIds || [])],
        supplier: task.supplier,
        buyer: task.buyer,
        amount: task.amount,
        paymentMethod: task.paymentMethod,
        account: task.account,
        accountSetId: task.accountSetId || ctx.accountSetFromOrderIds(task.orderIds || []),
        note: task.note,
        paymentDate,
        voucher,
      });
      if (["integrated-purchase", "procurement-table", "procurement-expense"].includes(task.sourceType) && !ctx.persistProcurementPayments()) return;
      (task.kind === "expense" ? [] : task.orderIds || []).forEach(orderId => {
        const order = ctx.orders.find(item => item.id === orderId);
        if (!order) return;
        order.activity.unshift(["刚刚", "财务完成付款", `付款凭证 ${voucher} 已回填，金额 ${ctx.formatPaymentAmount(task.amount)}。`]);
        if (["payment", "invoice", "done"].includes(order.stage) && ctx.paymentOrderPaidAmount(order.id) >= ctx.paymentOrderTotal(order)) {
          order.stage = "done";
          order.stageLabel = "已完成";
          order.progress = 100;
          order.tone = "done";
          order.action = "查看归档";
        }
      });
      ctx.closePaymentTaskModal();
      ctx.showToast(`${task.id} 已登记付款并回填付款凭证。`);
      ctx.render();
    };

ctx.fmEvidenceAttachments = function fmEvidenceAttachments(item) {return item.attachmentData?.evidence?.length ? item.attachmentData.evidence : ctx.fmAllPayments().find(r=>r.id===item.documentRequestId)?.attachmentData?.evidence||[];};

ctx.closePaymentTaskModal = function closePaymentTaskModal() {
      ctx.paymentTaskModal.classList.remove("show");
      ctx.activePaymentTaskId = "";
    };
}
