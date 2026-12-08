// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.paymentQueryRecords = function paymentQueryRecords() {
      const buyerTerm = ctx.paymentState.queryScope === "personal"
        ? String(ctx.paymentState.queryBuyer || ctx.paymentState.queryBuyerInput || "").trim()
        : "";
      const supplierTerm = String(ctx.paymentState.querySupplier || ctx.paymentState.querySupplierInput || "").trim();
      return ctx.paymentState.records
        .filter(record => record.kind === ctx.paymentState.tab)
        .filter(record => ctx.paymentDateInRange(record.paymentDate, ctx.paymentState.queryRange))
        .filter(record => !buyerTerm || ctx.paymentFuzzyMatches(record.buyer, buyerTerm))
        .filter(record => !supplierTerm || ctx.paymentFuzzyMatches(record.supplier, supplierTerm))
        .filter(record => ctx.paymentSearchMatches(record.id, record.supplier, record.buyer, record.voucher, ...(record.orderIds || [])));
    };

ctx.paymentBuyerOptions = function paymentBuyerOptions() {
      return [...new Set([
        ...ctx.accountScopedOrders().map(order => order.buyer).filter(Boolean),
        ...ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount).map(request => request.buyer).filter(Boolean),
        ...ctx.paymentState.records.filter(ctx.purchaseRecordInCurrentAccount).map(record => record.buyer).filter(Boolean),
      ])].sort();
    };

ctx.submitPaymentRequest = function submitPaymentRequest(kind) {
      if (kind === "non_order") {
        const amount = Number(ctx.paymentState.nonOrderAmount || 0);
        if (!ctx.paymentState.nonOrderSupplier) {
          ctx.showToast("请先选择供应商。");
          return;
        }
        if (!amount || amount <= 0) {
          ctx.showToast("付款金额必须大于 0。");
          return;
        }
        if (ctx.guardAccountOperation("payment-submit", () => ctx.submitPaymentRequest(kind))) return;
        const request = {
          id: `MJ-FK-${ctx.currentDateISO().replaceAll("-", "")}-${String(ctx.paymentState.requests.length + 1).padStart(3, "0")}`,
          kind,
          orderIds: [],
          supplier: ctx.paymentState.nonOrderSupplier,
          buyer: ctx.selectedRole === "buyer" ? "张敏" : "李强",
          requester: ctx.selectedRole === "buyer" ? "张敏" : "李强",
          amount,
          paymentMethod: ctx.paymentState.nonOrderMethod,
          account: ctx.paymentState.nonOrderAccount,
          accountSetId: ctx.selectedAccountSet,
          note: ctx.paymentState.nonOrderNote || ctx.paymentState.nonOrderSubject,
          subject: ctx.paymentState.nonOrderSubject,
          status: "pool",
          requestDate: ctx.currentDateISO(),
          financeDate: "",
          voucher: "",
        };
        ctx.paymentState.requests.unshift(request);
        ctx.paymentState.nonOrderSupplier = "";
        ctx.paymentState.nonOrderSupplierInput = "";
        ctx.paymentState.nonOrderAmount = "";
        ctx.paymentState.nonOrderNote = "";
        ctx.showToast(`${request.id} 已提交到待付款申请池。`);
        ctx.renderPaymentView();
        return;
      }
      const domSelectedOrderIds = [...ctx.paymentBoard.querySelectorAll("[data-payment-order-select]:checked")]
        .map(input => input.dataset.paymentOrderSelect)
        .filter(Boolean);
      const selectedOrderIds = [...new Set([...ctx.paymentState.selectedOrderIds, ...domSelectedOrderIds])];
      const selectedOrders = ctx.accountScopedOrders().filter(order =>
        selectedOrderIds.includes(order.id)
        && ctx.roleCanSee(order)
        && ["payment", "done"].includes(order.stage)
      );
      if (!selectedOrders.length) {
        ctx.showToast("请先选择需要付款的采购单。");
        return;
      }
      const items = selectedOrders.map(order => ({
        order,
        amountInput: [...ctx.paymentBoard.querySelectorAll("[data-payment-order-amount]")]
          .find(input => input.dataset.paymentOrderAmount === order.id)?.value,
        amount: Math.min(
          ctx.paymentOrderBalance(order),
          Math.max(0, Number(
            [...ctx.paymentBoard.querySelectorAll("[data-payment-order-amount]")]
              .find(input => input.dataset.paymentOrderAmount === order.id)?.value
            || ctx.paymentState.amountByOrder[order.id]
            || ctx.paymentOrderBalance(order)
          )),
        ),
      }));
      const invalid = items.find(item => !item.amount || item.amount <= 0);
      if (invalid) {
        ctx.showToast(`${invalid.order.id} 的付款金额必须大于 0。`);
        return;
      }
      if (ctx.guardAccountOperation("payment-submit", () => ctx.submitPaymentRequest(kind))) return;
      const supplier = selectedOrders[0]?.supplier || ctx.paymentState.supplier;
      const request = {
        id: `MJ-FK-${ctx.currentDateISO().replaceAll("-", "")}-${String(ctx.paymentState.requests.length + 1).padStart(3, "0")}`,
        kind,
        orderIds: selectedOrders.map(order => order.id),
        supplier,
        buyer: [...new Set(selectedOrders.map(order => order.buyer).filter(Boolean))].join("、"),
        requester: ctx.selectedRole === "buyer" ? "张敏" : ctx.selectedRole === "finance" ? "王会计" : "李强",
        amount: items.reduce((sum, item) => sum + item.amount, 0),
        paymentMethod: ctx.paymentState.paymentMethod,
        account: ctx.paymentState.account,
        accountSetId: ctx.accountSetFromOrderIds(selectedOrders.map(order => order.id)),
        note: ctx.paymentState.note || "已完成采购对账，申请财务付款。",
        status: "pool",
        requestDate: ctx.currentDateISO(),
        financeDate: "",
        voucher: "",
      };
      ctx.paymentState.requests.unshift(request);
      selectedOrders.forEach(order => {
        order.activity.unshift(["刚刚", "提交付款申请", `已提交付款申请 ${request.id}，金额 ${ctx.formatPaymentAmount(request.amount)}。`]);
      });
      const remainingCandidates = selectedOrders
        .filter(order => ctx.paymentOrderBalance(order) > 0)
        .map(order => order.id);
      ctx.paymentState.candidateIds = ctx.paymentState.candidateIds.filter(id => !selectedOrders.some(order => order.id === id));
      ctx.paymentState.candidateIds.push(...remainingCandidates);
      ctx.paymentState.selectedCandidateIds = ctx.paymentState.selectedCandidateIds.filter(id => !selectedOrders.some(order => order.id === id));
      ctx.paymentState.selectedOrderIds = [];
      ctx.paymentState.amountByOrder = {};
      ctx.paymentState.note = "";
      ctx.showToast(`${request.id} 已提交到财务付款任务。`);
      ctx.renderPaymentView();
    };

ctx.startPaymentTasks = function startPaymentTasks(taskIds) {
      const ids = taskIds.length
        ? taskIds
        : [...ctx.paymentBoard.querySelectorAll("[data-payment-task-select]:checked")].map(input => input.dataset.paymentTaskSelect);
      if (!ids.length) {
        ctx.showToast("请先勾选需要开始处理的付款任务。");
        return;
      }
      const tasks = ctx.paymentState.requests.filter(request => ids.includes(request.id));
      if (tasks.some(task => ["integrated-purchase", "procurement-table", "procurement-expense"].includes(task.sourceType)) && !["finance","manager"].includes(ctx.selectedRole)) {
        ctx.showToast("采购付款申请由财务人员处理。");
        return;
      }
      if (!tasks.every(task => ctx.ensureRecordWritable(task, "该付款任务"))) return;
      if (ctx.guardAccountOperation("payment-task-start", () => ctx.startPaymentTasks(taskIds))) return;
      ctx.paymentState.requests.forEach(request => {
        if (ids.includes(request.id) && request.status === "pool") request.status = "running";
      });
      if (tasks.some(task => ["integrated-purchase", "procurement-table", "procurement-expense"].includes(task.sourceType)) && !ctx.persistProcurementPayments()) return;
      ctx.showToast(`已将 ${ids.length} 条付款任务移入财务处理中。`);
      ctx.renderPaymentView();
    };

ctx.updatePaymentGridResize = function updatePaymentGridResize(clientX) {
      if (!ctx.paymentResizeState) return;
      const { grid, key, dividerIndex } = ctx.paymentResizeState;
      const rect = grid.getBoundingClientRect();
      const available = Math.max(0, rect.width - 28);
      const widths = ctx.paymentGridWidths(grid, key);
      const minimum = Math.min(220, Math.max(120, available / 5));
      const x = clientX - rect.left;
      if (dividerIndex === 0) {
        const first = Math.min(available - minimum * 2, Math.max(minimum, x));
        const rest = Math.max(minimum * 2, available - first);
        const tail = widths[1] + widths[2] || 1;
        widths[0] = first;
        widths[1] = rest * widths[1] / tail;
        widths[2] = rest * widths[2] / tail;
      } else {
        const first = widths[0];
        const middle = Math.min(available - first - minimum, Math.max(minimum, x - first - 14));
        widths[1] = middle;
        widths[2] = Math.max(minimum, available - first - middle);
      }
      ctx.paymentGridRatios[key] = widths;
      grid.style.gridTemplateColumns = `${widths[0]}px 14px ${widths[1]}px 14px ${widths[2]}px`;
    };

ctx.applyPaymentGridLayout = function applyPaymentGridLayout(grid, key) {
      if (ctx.window.innerWidth <= 1200) {
        grid.style.gridTemplateColumns = "1fr";
        return;
      }
      const ratios = ctx.paymentGridRatios[key] || [1, 1, 1];
      grid.style.gridTemplateColumns = `${ratios[0]}fr 14px ${ratios[1]}fr 14px ${ratios[2]}fr`;
    };

ctx.purchaseInvoiceCurrentRecord = function purchaseInvoiceCurrentRecord() {
      return ctx.purchaseInvoiceRecords.filter(ctx.purchaseInvoiceRecordInCurrentAccount).find(record => record.id === ctx.purchaseInvoiceState.selectedInvoiceId) || null;
    };

ctx.purchaseInvoicePoolRecords = function purchaseInvoicePoolRecords() {
      return ctx.purchaseInvoiceRecords
        .filter(ctx.purchaseInvoiceRecordInCurrentAccount)
        .filter(record => ctx.purchaseInvoiceRecordRemainingAmount(record) > 0.005);
    };

ctx.paymentFuzzyMatches = function paymentFuzzyMatches(value, query) {
      const source = ctx.normalizeSearchText(value);
      const needle = ctx.normalizeSearchText(query);
      if (!needle) return true;
      if (!source) return false;
      if (source.includes(needle)) return true;
      let cursor = 0;
      return [...needle].every(char => {
        const index = source.indexOf(char, cursor);
        if (index < 0) return false;
        cursor = index + 1;
        return true;
      });
    };

ctx.purchaseInvoiceCurrentTotal = function purchaseInvoiceCurrentTotal() {
      const record = ctx.purchaseInvoiceCurrentRecord();
      return record ? Number(record.totalAmount || 0) : Number(ctx.purchaseInvoiceState.invoiceAmount || 0);
    };

ctx.purchaseInvoiceCurrentMatched = function purchaseInvoiceCurrentMatched() {
      return ctx.purchaseInvoiceRecordMatchedAmount(ctx.purchaseInvoiceCurrentRecord());
    };

ctx.purchaseInvoiceCurrentRemaining = function purchaseInvoiceCurrentRemaining() {
      return Math.max(0, ctx.purchaseInvoiceCurrentTotal() - ctx.purchaseInvoiceCurrentMatched());
    };

ctx.renderPurchaseInvoiceCard = function renderPurchaseInvoiceCard(key, title, description, meta, body) {
      const collapsed = ctx.purchaseInvoiceCollapsedPanels.has(key);
      return `
        <section class="purchase-invoice-card ${collapsed ? "is-collapsed" : ""}" data-purchase-invoice-card="${ctx.escapeHtml(key)}">
          <div class="purchase-invoice-card-head">
            <div class="purchase-invoice-card-title">
              <button
                class="purchase-invoice-collapse"
                type="button"
                data-purchase-invoice-collapse="${ctx.escapeHtml(key)}"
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
            <span class="purchase-invoice-card-meta">${ctx.escapeHtml(meta || "")}</span>
          </div>
          <div class="purchase-invoice-card-body" data-purchase-invoice-card-body ${collapsed ? "hidden" : ""}>
            ${body}
          </div>
        </section>
      `;
    };

ctx.purchaseInvoiceStatusLabel = function purchaseInvoiceStatusLabel(status) {
      return {
        unmatched: "待匹配",
        partial: "部分匹配",
        matched: "已匹配",
      }[status] || "待匹配";
    };

ctx.purchaseInvoiceStatus = function purchaseInvoiceStatus(record) {
      const matched = ctx.purchaseInvoiceRecordMatchedAmount(record);
      const total = Number(record?.totalAmount || 0);
      if (matched <= 0) return "unmatched";
      if (matched + 0.005 >= total) return "matched";
      return "partial";
    };

ctx.purchaseInvoiceRecordMatchedAmount = function purchaseInvoiceRecordMatchedAmount(record) {
      return (record?.allocations || []).reduce((sum, allocation) => sum + Number(allocation.amount || 0), 0);
    };

ctx.purchaseInvoiceRecordRemainingAmount = function purchaseInvoiceRecordRemainingAmount(record) {
      return Math.max(0, Number(record?.totalAmount || 0) - ctx.purchaseInvoiceRecordMatchedAmount(record));
    };

ctx.renderPurchaseInvoicePicker = function renderPurchaseInvoicePicker(kind, value, options, placeholder, disabled = false) {
      const matches = ctx.purchaseInvoiceMatchedOptions(options, value);
      return `
        <div class="purchase-invoice-picker">
          <input
            type="search"
            value="${ctx.escapeHtml(value || "")}"
            data-purchase-invoice-picker="${ctx.escapeHtml(kind)}"
            placeholder="${ctx.escapeHtml(placeholder)}"
            autocomplete="off"
            ${disabled ? "readonly" : ""}>
          <div class="purchase-invoice-picker-results" data-purchase-invoice-picker-results="${ctx.escapeHtml(kind)}">
            ${disabled ? "" : matches.length
              ? matches.map(option => `
                <button class="purchase-invoice-picker-result ${option === value ? "selected" : ""}" type="button" data-purchase-invoice-picker-option="${ctx.escapeHtml(kind)}" data-value="${ctx.escapeHtml(option)}">
                  ${ctx.escapeHtml(option)}
                </button>
              `).join("")
              : `<span class="muted">暂无匹配项</span>`}
          </div>
        </div>
      `;
    };

ctx.purchaseInvoiceOrderMatchedAmount = function purchaseInvoiceOrderMatchedAmount(order) {
      return ctx.purchaseInvoiceRecords.reduce((sum, record) => sum + (record.allocations || [])
        .filter(allocation => allocation.orderId === order.id)
        .reduce((orderSum, allocation) => orderSum + Number(allocation.amount || 0), 0), 0);
    };

ctx.purchaseInvoiceOrderRemainingAmount = function purchaseInvoiceOrderRemainingAmount(order) {
      return Math.max(0, ctx.paymentOrderTotal(order) - ctx.purchaseInvoiceOrderMatchedAmount(order));
    };

ctx.purchaseInvoiceDraftAmount = function purchaseInvoiceDraftAmount() {
      return (ctx.purchaseInvoiceState.selectedLineKeys || []).reduce((sum, key) => sum + Number(ctx.purchaseInvoiceState.allocationAmounts?.[key] || 0), 0);
    };

ctx.purchaseInvoiceOrderLines = function purchaseInvoiceOrderLines(order) {
      const source = Array.isArray(order?.lines) ? order.lines : [];
      const rows = source.map((line, index) => ctx.purchaseInvoiceLineSource(order, line, index));
      if (!rows.length) {
        return [{
          lineIndex: 0,
          content: order?.items || "采购明细",
          quantity: order?.itemCount || "待补充",
          unitPrice: "",
          unit: "",
          status: order?.stageLabel || "待处理",
          rawAmount: ctx.paymentOrderTotal(order),
        }];
      }
      const targetAmount = ctx.paymentOrderTotal(order);
      const rawTotal = rows.reduce((sum, row) => sum + Number(row.rawAmount || 0), 0);
      let remainingBase = targetAmount;
      return rows.map((row, index) => {
        const baseAmount = index === rows.length - 1
          ? Math.max(0, remainingBase)
          : rawTotal > 0
            ? Math.max(0, targetAmount * Number(row.rawAmount || 0) / rawTotal)
            : rows.length
              ? targetAmount / rows.length
              : 0;
        remainingBase -= baseAmount;
        return {
          ...row,
          baseAmount: Math.max(0, Number(baseAmount || 0)),
          key: `${order.id}|${row.lineIndex}`,
        };
      });
    };

ctx.purchaseInvoiceLineMatchedAmount = function purchaseInvoiceLineMatchedAmount(orderId, lineIndex) {
      return ctx.purchaseInvoiceRecords.reduce((sum, record) => sum + (record.allocations || [])
        .filter(allocation => allocation.orderId === orderId && Number(allocation.lineIndex) === Number(lineIndex))
        .reduce((lineSum, allocation) => lineSum + Number(allocation.amount || 0), 0), 0);
    };

ctx.purchaseInvoiceLineRemainingAmount = function purchaseInvoiceLineRemainingAmount(order, line) {
      return Math.max(0, Number(line?.baseAmount || 0) - ctx.purchaseInvoiceLineMatchedAmount(order.id, line.lineIndex));
    };

ctx.purchaseInvoiceQuantityLabel = function purchaseInvoiceQuantityLabel(line) {
      const quantity = String(line?.quantity || "").trim();
      const unit = String(line?.unit || "").trim();
      if (!quantity) return unit || "待补充";
      if (!unit || quantity.includes(unit)) return quantity;
      return `${quantity} ${unit}`;
    };

ctx.purchaseInvoiceFilteredRecords = function purchaseInvoiceFilteredRecords() {
      const query = [ctx.purchaseInvoiceState.recordSearch, ctx.searchTerm].filter(Boolean).join(" ");
      return ctx.purchaseInvoiceRecords
        .filter(ctx.purchaseInvoiceRecordInCurrentAccount)
        .filter(record => ctx.purchaseInvoiceState.recordStatus === "all" || ctx.purchaseInvoiceStatus(record) === ctx.purchaseInvoiceState.recordStatus)
        .filter(record => !query || ctx.paymentFuzzyMatches([
          record.id,
          record.invoiceNo,
          record.supplier,
          record.invoiceType,
          record.note,
        ].join(" "), query))
        .sort((a, b) => String(b.invoiceDate || "").localeCompare(String(a.invoiceDate || "")));
    };

ctx.purchaseInvoiceStatsRecords = function purchaseInvoiceStatsRecords() {
      const supplier = String(ctx.purchaseInvoiceState.statsSupplier || "").trim();
      return ctx.purchaseInvoiceRecords.filter(ctx.purchaseInvoiceRecordInCurrentAccount).filter(record => {
        if (supplier && record.supplier !== supplier) return false;
        if (ctx.purchaseInvoiceState.statsRange !== "all" && !ctx.paymentDateInRange(record.invoiceDate, ctx.purchaseInvoiceState.statsRange)) return false;
        if (ctx.purchaseInvoiceState.statsStatus !== "all" && ctx.purchaseInvoiceStatus(record) !== ctx.purchaseInvoiceState.statsStatus) return false;
        return true;
      });
    };

ctx.startNewPurchaseInvoice = function startNewPurchaseInvoice() {ctx.fmOpenInvoiceEditor({mode:"upload"});};

ctx.selectPurchaseInvoiceRecord = function selectPurchaseInvoiceRecord(recordId) {
      const record = ctx.purchaseInvoiceRecords.filter(ctx.purchaseInvoiceRecordInCurrentAccount).find(item => item.id === recordId);
      if (!record) return;
      ctx.purchaseInvoiceState.selectedInvoiceId = record.id;
      ctx.purchaseInvoiceState.supplier = record.supplier || "";
      ctx.purchaseInvoiceState.supplierInput = record.supplier || "";
      ctx.purchaseInvoiceState.invoiceType = record.invoiceType || ctx.appSettings.invoiceTypes[0] || "增值税专用发票";
      ctx.purchaseInvoiceState.invoiceNo = record.invoiceNo || "";
      ctx.purchaseInvoiceState.invoiceDate = record.invoiceDate || "";
      ctx.purchaseInvoiceState.invoiceAmount = String(record.totalAmount || "");
      ctx.purchaseInvoiceState.note = record.note || "";
      ctx.purchaseInvoiceState.orderSearch = "";
      ctx.purchaseInvoiceState.selectedOrderIds = [...new Set((record.allocations || []).map(item => item.orderId))];
      ctx.purchaseInvoiceState.expandedOrderIds = [...ctx.purchaseInvoiceState.selectedOrderIds];
      ctx.purchaseInvoiceState.selectedLineKeys = [];
      ctx.purchaseInvoiceState.allocationAmounts = {};
      ctx.renderPurchaseInvoiceView();
    };

ctx.bindPurchaseInvoicePicker = function bindPurchaseInvoicePicker(kind) {
      const input = ctx.invoiceBoard.querySelector(`[data-purchase-invoice-picker="${kind}"]`);
      const results = ctx.invoiceBoard.querySelector(`[data-purchase-invoice-picker-results="${kind}"]`);
      if (!input || input.readOnly) return;
      const options = ctx.purchaseInvoiceSupplierOptions();
      const inputState = kind === "stats_supplier" ? "statsSupplierInput" : "supplierInput";
      ctx.listen(input, "input", () => {
        ctx.purchaseInvoiceState[inputState] = input.value;
        if (kind === "stats_supplier") {
          ctx.purchaseInvoiceState.statsSupplier = "";
        } else {
          ctx.purchaseInvoiceState.supplier = "";
          ctx.purchaseInvoiceState.selectedOrderIds = [];
          ctx.purchaseInvoiceState.expandedOrderIds = [];
          ctx.purchaseInvoiceState.selectedLineKeys = [];
          ctx.purchaseInvoiceState.allocationAmounts = {};
        }
        if (results) {
          const matches = ctx.purchaseInvoiceMatchedOptions(options, input.value);
          results.innerHTML = matches.length
            ? matches.map(option => `<button class="purchase-invoice-picker-result" type="button" data-purchase-invoice-picker-option="${ctx.escapeHtml(kind)}" data-value="${ctx.escapeHtml(option)}">${ctx.escapeHtml(option)}</button>`).join("")
            : `<span class="muted">暂无匹配项</span>`;
        }
        if (kind !== "stats_supplier") {
          ctx.renderPurchaseInvoiceView();
          ctx.invoiceBoard.querySelector(`[data-purchase-invoice-picker="${kind}"]`)?.focus();
        }
      });
      ctx.listen(input, "keydown", event => {
        if (event.key !== "Enter") return;
        event.preventDefault();
        const first = ctx.purchaseInvoiceMatchedOptions(options, input.value, 1)[0];
        if (first) {
          if (kind === "stats_supplier") ctx.setPurchaseInvoiceStatsSupplier(first);
          else ctx.setPurchaseInvoiceSupplier(first);
        }
      });
      ctx.listen(results, "click", event => {
        const button = event.target.closest("[data-purchase-invoice-picker-option]");
        if (!button) return;
        if (kind === "stats_supplier") ctx.setPurchaseInvoiceStatsSupplier(button.dataset.value || "");
        else ctx.setPurchaseInvoiceSupplier(button.dataset.value || "");
      });
    };

ctx.schedulePurchaseInvoiceRender = function schedulePurchaseInvoiceRender(input, stateKey, selector) {
      const cursorStart = input.selectionStart;
      const cursorEnd = input.selectionEnd;
      ctx.window.clearTimeout(ctx.schedulePurchaseInvoiceRender.timer);
      ctx.purchaseInvoiceState[stateKey] = input.value;
      ctx.schedulePurchaseInvoiceRender.timer = ctx.window.setTimeout(() => {
        ctx.renderPurchaseInvoiceView();
        const nextInput = ctx.invoiceBoard.querySelector(selector);
        if (!nextInput) return;
        nextInput.focus();
        if (typeof cursorStart === "number") nextInput.setSelectionRange(cursorStart, cursorEnd);
      }, 140);
    };

ctx.purchaseInvoiceDraftRemaining = function purchaseInvoiceDraftRemaining() {
      return Math.max(0, ctx.purchaseInvoiceCurrentRemaining() - ctx.purchaseInvoiceDraftAmount());
    };

ctx.savePurchaseInvoiceMatch = function savePurchaseInvoiceMatch() {
      const record = ctx.purchaseInvoiceCurrentRecord();
      const supplier = record?.supplier || String(ctx.purchaseInvoiceState.supplier || "").trim();
      const invoiceNo = record?.invoiceNo || String(ctx.purchaseInvoiceState.invoiceNo || "").trim();
      const invoiceDate = record?.invoiceDate || ctx.purchaseInvoiceState.invoiceDate;
      const invoiceType = record?.invoiceType || ctx.purchaseInvoiceState.invoiceType;
      const totalAmount = record ? Number(record.totalAmount || 0) : Number(ctx.purchaseInvoiceState.invoiceAmount || 0);
      const invoiceRemaining = ctx.purchaseInvoiceCurrentRemaining();
      const items = (ctx.purchaseInvoiceState.selectedLineKeys || []).map(key => {
        const [orderId, lineIndexText] = key.split("|");
        const order = ctx.accountScopedOrders().find(item => item.id === orderId);
        const line = ctx.purchaseInvoiceOrderLines(order).find(item => Number(item.lineIndex) === Number(lineIndexText));
        return {
          key,
          order,
          line,
          amount: Number(ctx.purchaseInvoiceState.allocationAmounts?.[key] || 0),
          remaining: order && line ? ctx.purchaseInvoiceLineRemainingAmount(order, line) : 0,
        };
      });
      const total = items.reduce((sum, item) => sum + item.amount, 0);
      if (!supplier || !invoiceNo || !invoiceDate || totalAmount <= 0) {
        ctx.showToast("请先填写发票日期、号码、供应商和大于 0 的发票金额。");
        return;
      }
      if (!ctx.purchaseInvoiceSupplierOptions().includes(supplier)) {
        ctx.showToast("请选择下拉候选中的供应商，避免供应商名称不一致。");
        return;
      }
      if (!items.length || items.some(item => !item.order || !item.line || item.amount <= 0 || item.amount - item.remaining > 0.005)) {
        ctx.showToast("请勾选采购内容，并确保每行匹配金额大于 0 且不超过该内容剩余金额。");
        return;
      }
      if (!ctx.appSettings.businessRules.allowInvoicePartialMatch
        && items.some(item => Math.abs(item.amount - item.remaining) > 0.005)) {
        ctx.showToast("当前设置不允许部分金额匹配，请填写该采购内容的全部剩余金额。");
        return;
      }
      if (total - invoiceRemaining > 0.005) {
        ctx.showToast("本次匹配金额不能超过该发票剩余金额。");
        return;
      }
      if (record && !ctx.ensureRecordWritable(record, "该进项发票")) return;
      if (ctx.guardAccountOperation("invoice-match", () => ctx.savePurchaseInvoiceMatch())) return;
      let target = record;
      if (!target) {
        target = {
          id: `MJ-JXFP-${ctx.localDateCompact()}-${String(ctx.purchaseInvoiceRecords.length + 1).padStart(3, "0")}`,
          invoiceNo,
          supplier,
          invoiceType,
          invoiceDate,
          totalAmount,
          accountSetId: ctx.selectedAccountSet,
          note: ctx.purchaseInvoiceState.note.trim(),
          createdAt: ctx.currentTimeText(),
          createdBy: ctx.currentActorName(),
          allocations: [],
        };
        ctx.purchaseInvoiceRecords.unshift(target);
        ctx.purchaseInvoiceState.selectedInvoiceId = target.id;
      }
      items.forEach(item => {
        const matchedAt = ctx.currentTimeText();
        const allocation = {
          orderId: item.order.id,
          orderName: item.order.name,
          supplier: item.order.supplier,
          lineIndex: item.line.lineIndex,
          content: item.line.content,
          amount: item.amount,
          matchedAt,
          matchedBy: ctx.currentActorName(),
        };
        target.allocations.push(allocation);
        item.order.invoiceEntries = Array.isArray(item.order.invoiceEntries) ? item.order.invoiceEntries : [];
        item.order.invoiceEntries.push({
          id: `INV-${target.id}-${item.order.id}-${item.line.lineIndex}-${item.order.invoiceEntries.length + 1}`,
          invoiceId: target.id,
          invoiceNo: target.invoiceNo,
          supplier: target.supplier,
          amount: item.amount,
          lineIndex: item.line.lineIndex,
          time: matchedAt,
          by: ctx.currentActorName(),
          note: target.note || "",
        });
      });
      const grouped = items.reduce((map, item) => {
        const current = map.get(item.order.id) || { order: item.order, amount: 0, count: 0 };
        current.amount += item.amount;
        current.count += 1;
        map.set(item.order.id, current);
        return map;
      }, new Map());
      grouped.forEach(({ order, amount, count }) => {
        order.activity = Array.isArray(order.activity) ? order.activity : [];
        order.activity.unshift([
          "刚刚",
          "匹配进项发票",
          `${target.invoiceNo} 已匹配 ${count} 项采购内容，金额 ${ctx.formatPaymentAmount(amount)}。`,
        ]);
      });
      const nextRemaining = ctx.purchaseInvoiceRecordRemainingAmount(target);
      ctx.purchaseInvoiceState.selectedLineKeys = [];
      ctx.purchaseInvoiceState.allocationAmounts = {};
      ctx.purchaseInvoiceState.selectedOrderIds = [...new Set(items.map(item => item.order.id))];
      ctx.purchaseInvoiceState.expandedOrderIds = [...ctx.purchaseInvoiceState.selectedOrderIds];
      if (nextRemaining <= 0.005) {
        const finishedInvoiceNo = target.invoiceNo;
        ctx.purchaseInvoiceState.selectedInvoiceId = "";
        ctx.purchaseInvoiceState.supplier = "";
        ctx.purchaseInvoiceState.supplierInput = "";
        ctx.purchaseInvoiceState.invoiceNo = "";
        ctx.purchaseInvoiceState.invoiceAmount = "";
        ctx.purchaseInvoiceState.note = "";
        ctx.purchaseInvoiceState.selectedOrderIds = [];
        ctx.purchaseInvoiceState.expandedOrderIds = [];
        ctx.showToast(`${finishedInvoiceNo} 已完成全部进项发票匹配。`);
      } else {
        ctx.purchaseInvoiceState.supplier = target.supplier;
        ctx.purchaseInvoiceState.supplierInput = target.supplier;
        ctx.showToast(`本次已匹配 ${ctx.formatPaymentAmount(total)}，发票还剩 ${ctx.formatPaymentAmount(nextRemaining)} 待匹配。`);
      }
      ctx.render();
    };

ctx.updatePurchaseInvoiceGridResize = function updatePurchaseInvoiceGridResize(clientX) {
      if (!ctx.purchaseInvoiceResizeState) return;
      const { grid, key } = ctx.purchaseInvoiceResizeState;
      const rect = grid.getBoundingClientRect();
      const available = Math.max(0, rect.width - 14);
      const minimum = Math.min(360, Math.max(260, available * .25));
      const first = Math.min(available - minimum, Math.max(minimum, clientX - rect.left));
      const second = Math.max(minimum, available - first);
      ctx.purchaseInvoiceGridRatios[key] = [first, second];
      grid.style.gridTemplateColumns = `${first}px 14px ${second}px`;
    };

ctx.applyPurchaseInvoiceGridLayout = function applyPurchaseInvoiceGridLayout(grid, key) {
      if (ctx.window.innerWidth <= 1200) {
        grid.style.gridTemplateColumns = "1fr";
        return;
      }
      const ratios = ctx.purchaseInvoiceGridRatios[key] || [1, 1];
      grid.style.gridTemplateColumns = `${ratios[0]}fr 14px ${ratios[1]}fr`;
    };

ctx.fmInvoiceMatches = function fmInvoiceMatches(invoice,query) {
      if(!String(query||"").trim())return true;
      const needle=ctx.normalizeSearchText(query);
      return ctx.fmInvoiceSearchValues(invoice).some(value=>/\d/.test(query) ? ctx.normalizeSearchText(value).includes(needle) : ctx.paymentFuzzyMatches(value,query));
    };

ctx.fmOrderLinkHtml = function fmOrderLinkHtml(link,caption="本票归属金额") {
      const row=ctx.ppAllRows().find(item=>item.rowKey===link.rowKey);
      const number=row?.contractNumber||link.contractNumber||link.orderId||link.rowKey;
      return `<div class="fm-invoice-order"><button class="pp-link" type="button" data-fm-invoice-order-key="${ctx.escapeHtml(link.rowKey)}"><strong>${ctx.escapeHtml(number)}</strong></button><small>${ctx.escapeHtml(row?.name||link.orderName||"采购订单")}</small><small>${ctx.escapeHtml(caption)} ${ctx.ppMoney(link.amount)}</small></div>`;
    };

ctx.fmInvoiceFaceHtml = function fmInvoiceFaceHtml(invoice) {
      if(!invoice.invoiceItems?.length)return "";
      return `<section class="fm-section"><h4>票面采购内容${invoice.isDemo?" · 示例 / 参考录入":""}</h4><div class="fm-invoice-parties"><div><small>购买方</small><strong>${ctx.escapeHtml(invoice.buyerName||"未录入")}</strong><small>税号 ${ctx.escapeHtml(invoice.buyerTaxId||"未录入")}</small></div><div><small>销售方</small><strong>${ctx.escapeHtml(invoice.supplier)}</strong><small>税号 ${ctx.escapeHtml(invoice.supplierTaxId||"未录入")}</small></div></div><div class="fm-item-scroll"><table class="fm-item-table"><thead><tr><th>项目名称</th><th>规格型号</th><th>数量 / 单位</th><th>不含税金额</th><th>税率</th><th>税额</th><th>含税金额</th></tr></thead><tbody>${invoice.invoiceItems.map(item=>`<tr><td>${ctx.escapeHtml(item.name)}</td><td>${ctx.escapeHtml(item.specification||"—")}</td><td>${ctx.escapeHtml(item.quantity)} ${ctx.escapeHtml(item.unit)}</td><td>${ctx.ppMoney(item.netAmount)}</td><td>${ctx.escapeHtml(item.taxRate)}%</td><td>${ctx.ppMoney(item.taxAmount)}</td><td>${ctx.ppMoney(item.grossAmount)}</td></tr>`).join("")}</tbody></table></div><div class="fm-invoice-amounts"><span>不含税合计 ${ctx.ppMoney(invoice.netAmount)}</span><span>税额 ${ctx.ppMoney(invoice.taxAmount)}</span><strong>价税合计 ${ctx.ppMoney(invoice.totalAmount)}</strong></div></section>`;
    };

ctx.fmOrderOptions = function fmOrderOptions(issuer="",purpose="goods") {
      const options=purpose!=="expense" ? ctx.ppAllRows().filter(row=>!row.isDemo&&row.supplier===issuer).map(row=>{
        const material=ctx.orders.find(order=>`order:${order.id}`===row.rowKey)?.lines?.map(line=>line.join(" ")).join(" ")||"";
        return {kind:"order",rowKey:row.rowKey,orderId:row.orderId,sourceKey:row.sourceKey,label:`${row.contractNumber} · ${row.name}`,number:row.contractNumber,name:row.name,supplier:row.supplier,buyer:row.buyer,arrival:row.arrival,searchText:`${row.contractNumber} ${row.name} ${row.supplier} ${row.buyer} ${material}`,capacity:row.total};
      }) : [];
      if(purpose!=="goods")ctx.fmScopedExpenses().filter(expense=>expense.supplier===issuer).forEach(expense=>{
        const orderLabels=expense.allocations.map(link=>ctx.fmLinkLabel({kind:"order",...link})).join("；");
        options.push({kind:"expense",expenseId:expense.id,label:`${expense.category} · ${expense.id}`,number:expense.id,name:expense.category,supplier:expense.supplier,orderLabels,searchText:`${expense.category} ${expense.id} ${expense.supplier} ${orderLabels}`,capacity:expense.amount});
      });
      return options;
    };

ctx.fmLinkCapacity = function fmLinkCapacity(target,excludeId="") {
      const other=ctx.fmScopedInvoices().filter(invoice=>invoice.id!==excludeId).reduce((sum,invoice)=>sum+ctx.ppCents(ctx.fmInvoiceAllocated(invoice,ctx.fmTarget(target))),0);
      return Math.max(0,ctx.ppCents(target.capacity)-other)/100;
    };
}
