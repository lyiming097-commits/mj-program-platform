// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderPaymentNewCard = function renderPaymentNewCard() {
      const kind = ctx.paymentState.tab;
      const isNonOrder = kind === "non_order";
      const supplier = isNonOrder ? ctx.paymentState.nonOrderSupplier : ctx.paymentState.supplier;
      const supplierInput = isNonOrder ? ctx.paymentState.nonOrderSupplierInput : ctx.paymentState.supplierInput;
      const options = ctx.paymentSupplierOptions();
      const ordersForSupplier = isNonOrder ? [] : ctx.paymentSupplierOrders(supplier);
      const selectedOrders = new Set(ctx.paymentState.selectedOrderIds);
      return ctx.renderPaymentCard(
        "new",
        "新增付款",
        isNonOrder ? "登记非采购单付款申请，供应商可模糊输入选择。" : "先选择供应商，再勾选本次需要付款的采购单。",
        supplier ? "已选择" : "待选择",
        `
          <div class="payment-field">
            <label>选择供应商</label>
            ${ctx.renderPaymentPicker(
              isNonOrder ? "non_order_supplier" : "supplier",
              supplierInput,
              options,
              "输入供应商名称，支持模糊查询",
            )}
          </div>
          ${isNonOrder ? `
            <div class="payment-form-grid">
              <label class="payment-field full">
                <label>付款事项</label>
                <input type="text" value="${ctx.escapeHtml(ctx.paymentState.nonOrderSubject)}" data-payment-field="nonOrderSubject" placeholder="例如：押金、服务费、临时采购款">
              </label>
              <label class="payment-field">
                <label>申请金额</label>
                <input type="number" min="0.01" step="0.01" value="${ctx.escapeHtml(ctx.paymentState.nonOrderAmount)}" data-payment-field="nonOrderAmount" placeholder="填写付款金额">
              </label>
              <label class="payment-field">
                <label>付款方式</label>
                <select data-payment-field="nonOrderMethod">
                  ${(ctx.appSettings.paymentMethods || ctx.defaultAppSettings.paymentMethods).map(item => `<option value="${ctx.escapeHtml(item)}" ${ctx.paymentState.nonOrderMethod === item ? "selected" : ""}>${ctx.escapeHtml(item)}</option>`).join("")}
                </select>
              </label>
              <label class="payment-field full">
                <label>收款账户</label>
                <input type="text" value="${ctx.escapeHtml(ctx.paymentState.nonOrderAccount)}" data-payment-field="nonOrderAccount" placeholder="填写供应商收款账户或账户说明">
              </label>
              <label class="payment-field full">
                <label>付款说明</label>
                <textarea data-payment-field="nonOrderNote" placeholder="填写付款原因、合同或审批说明">${ctx.escapeHtml(ctx.paymentState.nonOrderNote)}</textarea>
              </label>
            </div>
          ` : `
            <div class="payment-card-toolbar">
              <strong>${supplier ? `供应商“${ctx.escapeHtml(supplier)}”的可付款采购单` : "当前供应商的采购单"}</strong>
              <span class="muted">${ordersForSupplier.length} 条</span>
            </div>
            ${supplier && ordersForSupplier.length
              ? `<div class="payment-order-list">
                ${ordersForSupplier.map(order => `
                  <label class="payment-order-option">
                    <input type="checkbox" data-payment-order-select="${ctx.escapeHtml(order.id)}" ${selectedOrders.has(order.id) ? "checked" : ""}>
                    <span>
                      <strong>${ctx.escapeHtml(order.id)} · ${ctx.escapeHtml(order.name)}</strong>
                      <span>${ctx.escapeHtml(order.items)} · ${ctx.escapeHtml(order.buyer || "待分配采购员")}</span>
                    </span>
                    <span class="payment-amount">${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderBalance(order)))}</span>
                  </label>
                `).join("")}
              </div>`
              : `<div class="payment-empty"><strong>${supplier ? "该供应商暂无可付款采购单" : "请先选择供应商"}</strong><span>输入关键字后，从候选供应商中点选即可。</span></div>`}
          `}
          ${!isNonOrder && options.length ? `
            <div>
              <span class="muted">供应商快捷选择</span>
              <div class="payment-quick-options">
                ${options.slice(0, 6).map(option => `
                  <button class="ghost-button" type="button" data-payment-quick-supplier="${ctx.escapeHtml(option)}">${ctx.escapeHtml(option)}</button>
                `).join("")}
              </div>
            </div>
          ` : ""}
        `,
      );
    };

ctx.renderPaymentSelectionCard = function renderPaymentSelectionCard() {
      const isNonOrder = ctx.paymentState.tab === "non_order";
      if (isNonOrder) {
        const amount = Number(ctx.paymentState.nonOrderAmount || 0);
        return ctx.renderPaymentCard(
          "selection",
          "选择付款内容",
          "确认供应商、金额、付款方式和收款账户后提交申请。",
          amount > 0 ? ctx.formatPaymentAmount(amount) : "待填写",
          `
            <div class="payment-summary-pills">
              <div class="payment-summary-pill"><span>供应商</span><strong>${ctx.escapeHtml(ctx.paymentState.nonOrderSupplier || "未选择")}</strong></div>
              <div class="payment-summary-pill"><span>付款事项</span><strong>${ctx.escapeHtml(ctx.paymentState.nonOrderSubject || "未填写")}</strong></div>
            </div>
            <div class="payment-card-toolbar">
              <span class="muted">${amount > 0 ? `本次申请 ${ctx.formatPaymentAmount(amount)}` : "请先在中间板块填写付款事项和金额。"}</span>
              <button class="primary" type="button" data-payment-submit="non_order" ${ctx.paymentState.nonOrderSupplier && amount > 0 ? "" : "disabled"}>提交付款申请</button>
            </div>
            <div class="payment-form-grid">
              <label class="payment-field">
                <label>付款方式</label>
                <input type="text" value="${ctx.escapeHtml(ctx.paymentState.nonOrderMethod)}" readonly>
              </label>
              <label class="payment-field">
                <label>收款账户</label>
                <input type="text" value="${ctx.escapeHtml(ctx.paymentState.nonOrderAccount || "未填写")}" readonly>
              </label>
              <label class="payment-field full">
                <label>付款说明</label>
                <textarea readonly>${ctx.escapeHtml(ctx.paymentState.nonOrderNote || "暂无补充说明")}</textarea>
              </label>
            </div>
          `,
        );
      }
      const selectedOrders = ctx.paymentCurrentSelectedOrders();
      const total = selectedOrders.reduce((sum, order) => sum + Number(ctx.paymentState.amountByOrder[order.id] || ctx.paymentOrderBalance(order)), 0);
      return ctx.renderPaymentCard(
        "selection",
        "选择付款内容",
        "支持选择一个或多个采购单，提交后进入财务付款任务。",
        selectedOrders.length ? `${selectedOrders.length} 项 · ${ctx.formatPaymentAmount(total)}` : "待选择",
        selectedOrders.length
          ? `
            <div class="payment-selection">
              ${selectedOrders.map(order => {
                const max = ctx.paymentOrderBalance(order);
                const amount = Number(ctx.paymentState.amountByOrder[order.id] || max);
                return `
                  <div class="payment-selection-row">
                    <div>
                      <strong>${ctx.escapeHtml(order.id)} · ${ctx.escapeHtml(order.supplier)}</strong>
                      <span>${ctx.escapeHtml(order.name)} · 剩余可付款 ${ctx.escapeHtml(ctx.formatPaymentAmount(max))}</span>
                    </div>
                    <input type="number" min="0.01" step="0.01" max="${ctx.escapeHtml(max)}" value="${ctx.escapeHtml(amount)}" data-payment-order-amount="${ctx.escapeHtml(order.id)}" aria-label="${ctx.escapeHtml(order.id)}付款金额">
                  </div>
                `;
              }).join("")}
            </div>
            <div class="payment-form-grid">
              <label class="payment-field">
                <label>付款方式</label>
                <select data-payment-field="paymentMethod">
                ${(ctx.appSettings.paymentMethods || ctx.defaultAppSettings.paymentMethods).map(item => `<option value="${ctx.escapeHtml(item)}" ${ctx.paymentState.paymentMethod === item ? "selected" : ""}>${ctx.escapeHtml(item)}</option>`).join("")}
                </select>
              </label>
              <label class="payment-field">
                <label>收款账户</label>
                <input type="text" value="${ctx.escapeHtml(ctx.paymentState.account)}" data-payment-field="account" placeholder="填写供应商收款账户">
              </label>
              <label class="payment-field full">
                <label>付款说明</label>
                <textarea data-payment-field="note" placeholder="填写对账、入库、合同或付款说明">${ctx.escapeHtml(ctx.paymentState.note)}</textarea>
              </label>
            </div>
            <div class="payment-action-row">
              <button class="secondary" type="button" data-payment-clear-selection>清空选择</button>
              <button class="primary" type="button" data-payment-submit="order" ${total > 0 ? "" : "disabled"}>提交付款申请</button>
            </div>
          `
          : `<div class="payment-empty"><strong>暂无付款内容</strong><span>先在中间板块选择供应商和采购单，内容会显示在这里。</span></div>`,
      );
    };

ctx.renderPaymentTasksCard = function renderPaymentTasksCard() {
      const tasks = ctx.paymentState.requests.filter(request =>
        request.status !== "done"
        && ctx.purchaseRecordInCurrentAccount(request)
        && (request.kind === ctx.paymentState.tab || ctx.paymentState.tab === "order" && request.kind === "expense")
        && ctx.paymentSearchMatches(request.id, request.supplier, request.note, request.requester, ...(request.orderIds || []))
      );
      const poolTasks = tasks.filter(task => task.status === "pool");
      const runningTasks = tasks.filter(task => task.status === "running");
      return ctx.renderPaymentCard(
        "tasks",
        "财务付款任务",
        "待财务审核、付款并回填付款凭证的申请。",
        `${tasks.length} 条`,
        tasks.length
          ? `
            <div class="payment-card-toolbar">
              <span class="muted">待处理 ${poolTasks.length} · 进行中 ${runningTasks.length}</span>
              ${poolTasks.length ? `<button class="secondary" type="button" data-payment-start-selected>开始处理</button>` : ""}
            </div>
            <div class="payment-list compact">
              ${tasks.map(task => ctx.renderPaymentTask(task, task.status === "pool" ? "pool" : "task")).join("")}
            </div>
          `
          : `<div class="payment-empty"><strong>暂无待付款任务</strong><span>采购人员提交付款申请后，任务会显示在这里。</span></div>`,
      );
    };

ctx.renderPaymentDoneCard = function renderPaymentDoneCard() {
      const records = ctx.paymentDoneRecords();
      const supplierOptions = ctx.paymentSupplierOptions();
      return ctx.renderPaymentCard(
        "done",
        "财务已付款",
        "查看已付款记录、付款凭证和付款日期。",
        `${records.length} 笔`,
        `
          <div class="payment-form-grid">
            <label class="payment-field">
              <label>时间范围</label>
              <select data-payment-done-range>${ctx.paymentRangeOptions(ctx.paymentState.doneRange)}</select>
            </label>
            <label class="payment-field">
              <label>供应商</label>
              <input type="search" value="${ctx.escapeHtml(ctx.paymentState.doneSupplier)}" data-payment-done-supplier placeholder="输入供应商名称模糊查询" autocomplete="off">
            </label>
          </div>
          <div class="payment-list compact">
            ${records.length
              ? records.map(record => `
                <div class="payment-record">
                  <div class="payment-record-head">
                    <div>
                      <strong>${ctx.escapeHtml(record.id)} · ${ctx.escapeHtml(record.supplier)}</strong>
                      <span>${ctx.escapeHtml((record.orderIds || []).join("、") || "非采购单")} · ${ctx.escapeHtml(record.paymentDate || "未记录日期")}</span>
                    </div>
                    <span class="payment-status done">${ctx.escapeHtml(ctx.formatPaymentAmount(record.amount))}</span>
                  </div>
                  <span>${ctx.escapeHtml(record.voucher || "未填写付款凭证")} · ${ctx.escapeHtml(record.paymentMethod || "未填写方式")} · ${ctx.escapeHtml(record.account || "未填写账户")}</span>
                  <span>${ctx.escapeHtml(record.note || "暂无付款说明")}</span>
                </div>
              `).join("")
              : `<div class="payment-empty"><strong>当前条件下暂无已付款记录</strong><span>财务完成付款登记后，记录会自动出现在这里。</span></div>`}
          </div>
        `,
      );
    };

ctx.renderPaymentStatsCard = function renderPaymentStatsCard() {
      const records = ctx.paymentQueryRecords();
      const suppliers = new Set(records.map(record => record.supplier).filter(Boolean));
      const ordersInvolved = new Set(records.flatMap(record => record.orderIds || []).filter(Boolean));
      const total = records.reduce((sum, record) => sum + Number(record.amount || 0), 0);
      const buyerOptions = ctx.paymentBuyerOptions();
      const supplierOptions = ctx.paymentSupplierOptions();
      const grouped = [...records.reduce((map, record) => {
        const current = map.get(record.supplier) || { supplier: record.supplier, amount: 0, count: 0, orders: new Set() };
        current.amount += Number(record.amount || 0);
        current.count += 1;
        (record.orderIds || []).forEach(orderId => current.orders.add(orderId));
        map.set(record.supplier, current);
        return map;
      }, new Map()).values()].sort((a, b) => b.amount - a.amount);
      return ctx.renderPaymentCard(
        "stats",
        "付款情况查询",
        "按采购员、供应商和时间范围统计付款情况。",
        `${ctx.formatPaymentAmount(total)}`,
        `
          <div class="payment-query-grid">
            <label class="payment-query-field">
              <label>查询范围</label>
              <select data-payment-query-scope>
                <option value="all" ${ctx.paymentState.queryScope === "all" ? "selected" : ""}>全部</option>
                <option value="personal" ${ctx.paymentState.queryScope === "personal" ? "selected" : ""}>指定采购员</option>
              </select>
            </label>
            <label class="payment-query-field">
              <label>采购员</label>
              ${ctx.renderPaymentPicker("query_buyer", ctx.paymentState.queryBuyerInput || ctx.paymentState.queryBuyer, buyerOptions, "输入采购员姓名模糊查询")}
            </label>
            <label class="payment-query-field">
              <label>供应商选择</label>
              ${ctx.renderPaymentPicker("query_supplier", ctx.paymentState.querySupplierInput || ctx.paymentState.querySupplier, supplierOptions, "输入供应商名称模糊查询")}
            </label>
            <label class="payment-query-field">
              <label>时间范围</label>
              <select data-payment-query-range>${ctx.paymentRangeOptions(ctx.paymentState.queryRange)}</select>
            </label>
          </div>
          <div class="payment-summary-pills">
            <div class="payment-summary-pill"><span>付款金额</span><strong>${ctx.escapeHtml(ctx.formatPaymentAmount(total))}</strong></div>
            <div class="payment-summary-pill"><span>付款笔数</span><strong>${ctx.escapeHtml(String(records.length))}</strong></div>
            <div class="payment-summary-pill"><span>涉及采购单</span><strong>${ctx.escapeHtml(String(ordersInvolved.size))}</strong></div>
            <div class="payment-summary-pill"><span>涉及供应商</span><strong>${ctx.escapeHtml(String(suppliers.size))}</strong></div>
          </div>
          <div class="payment-table-wrap">
            <table class="payment-table">
              <thead><tr><th>供应商</th><th style="width:112px;">付款金额</th><th style="width:70px;">笔数</th><th style="width:80px;">采购单</th></tr></thead>
              <tbody>
                ${grouped.length
                  ? grouped.map(row => `
                    <tr>
                      <td><strong>${ctx.escapeHtml(row.supplier)}</strong><span>${ctx.escapeHtml([...new Set(records.filter(record => record.supplier === row.supplier).map(record => record.buyer).filter(Boolean))].join("、") || "未填写采购员")}</span></td>
                      <td>${ctx.escapeHtml(ctx.formatPaymentAmount(row.amount))}</td>
                      <td>${ctx.escapeHtml(String(row.count))}</td>
                      <td>${ctx.escapeHtml(String(row.orders.size))}</td>
                    </tr>
                  `).join("")
                  : `<tr><td colspan="4"><span class="muted">当前条件下暂无付款统计。</span></td></tr>`}
              </tbody>
            </table>
          </div>
        `,
      );
    };

ctx.bindPaymentBoard = function bindPaymentBoard() {
      ctx.paymentBoard.querySelectorAll("[data-payment-collapse]").forEach(button => {
        ctx.listen(button, "click", () => {
          const key = button.dataset.paymentCollapse;
          const card = button.closest("[data-payment-card]");
          const body = card?.querySelector("[data-payment-card-body]");
          if (!card || !body) return;
          const collapsed = !body.hidden;
          ctx.paymentCollapsedPanels[collapsed ? "add" : "delete"](key);
          body.hidden = collapsed;
          card.classList.toggle("is-collapsed", collapsed);
          button.textContent = collapsed ? "+" : "−";
          button.setAttribute("aria-expanded", String(!collapsed));
        });
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-tab]").forEach(button => {
        ctx.listen(button, "click", () => {
          ctx.paymentState.tab = button.dataset.paymentTab;
          ctx.paymentState.selectedOrderIds = [];
          ctx.renderPaymentView();
        });
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-candidate]").forEach(input => {
        ctx.listen(input, "change", () => {
          const orderId = input.dataset.paymentCandidate;
          ctx.paymentState.selectedCandidateIds = input.checked
            ? [...new Set([...ctx.paymentState.selectedCandidateIds, orderId])]
            : ctx.paymentState.selectedCandidateIds.filter(id => id !== orderId);
          if (input.checked) {
            const order = ctx.orders.find(item => item.id === orderId);
            if (order) {
              ctx.paymentState.supplier = order.supplier;
              ctx.paymentState.supplierInput = order.supplier;
            }
          }
          ctx.renderPaymentView();
        });
      });
      ctx.bindPaymentSupplierPicker("supplier");
      ctx.bindPaymentSupplierPicker("non_order_supplier");
      ctx.bindPaymentSupplierPicker("query_buyer");
      ctx.bindPaymentSupplierPicker("query_supplier");
      ctx.paymentBoard.querySelectorAll("[data-payment-quick-supplier]").forEach(button => {
        ctx.listen(button, "click", () => ctx.applyPaymentSupplier("supplier", button.dataset.paymentQuickSupplier || ""));
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-order-select]").forEach(input => {
        ctx.listen(input, "change", () => {
          const orderId = input.dataset.paymentOrderSelect;
          ctx.paymentState.selectedOrderIds = input.checked
            ? [...new Set([...ctx.paymentState.selectedOrderIds, orderId])]
            : ctx.paymentState.selectedOrderIds.filter(id => id !== orderId);
          const order = ctx.orders.find(item => item.id === orderId);
          if (input.checked && order) ctx.paymentState.amountByOrder[orderId] = ctx.paymentOrderBalance(order);
          ctx.renderPaymentView();
        });
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-field]").forEach(input => {
        ctx.listen(input, "input", () => {
          const field = input.dataset.paymentField;
          if (field in ctx.paymentState) ctx.paymentState[field] = input.value;
          if (field === "nonOrderAmount") {
            const submit = ctx.paymentBoard.querySelector('[data-payment-submit="non_order"]');
            if (submit) {
              submit.disabled = !ctx.paymentState.nonOrderSupplier || Number(ctx.paymentState.nonOrderAmount) <= 0;
            }
          }
        });
        ctx.listen(input, "change", () => {
          const field = input.dataset.paymentField;
          if (field in ctx.paymentState) ctx.paymentState[field] = input.value;
          if (["paymentMethod", "nonOrderMethod"].includes(field)) ctx.renderPaymentView();
        });
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-order-amount]").forEach(input => {
        ctx.listen(input, "input", () => {
          ctx.paymentState.amountByOrder[input.dataset.paymentOrderAmount] = input.value;
        });
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-submit]").forEach(button => {
        ctx.listen(button, "click", () => ctx.submitPaymentRequest(button.dataset.paymentSubmit));
      });
      ctx.listen(ctx.paymentBoard.querySelector("[data-payment-clear-selection]"), "click", () => {
        ctx.paymentState.selectedOrderIds = [];
        ctx.paymentState.amountByOrder = {};
        ctx.renderPaymentView();
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-task-start]").forEach(button => {
        ctx.listen(button, "click", () => ctx.startPaymentTasks([button.dataset.paymentTaskStart]));
      });
      ctx.listen(ctx.paymentBoard.querySelector("[data-payment-start-selected]"), "click", () => ctx.startPaymentTasks([]));
      ctx.paymentBoard.querySelectorAll("[data-payment-task-select]").forEach(input => {
        ctx.listen(input, "change", () => input.closest(".payment-task")?.classList.toggle("selected", input.checked));
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-task-open]").forEach(button => {
        ctx.listen(button, "click", () => ctx.openPaymentTaskModal(button.dataset.paymentTaskOpen));
      });
      ctx.listen(ctx.paymentBoard.querySelector("[data-payment-done-range]"), "change", event => {
        ctx.paymentState.doneRange = event.target.value;
        ctx.renderPaymentView();
      });
      ctx.listen(ctx.paymentBoard.querySelector("[data-payment-done-supplier]"), "input", event => {
        ctx.paymentState.doneSupplier = event.target.value;
      });
      ctx.listen(ctx.paymentBoard.querySelector("[data-payment-done-supplier]"), "keydown", event => {
        if (event.key === "Enter") {
          event.preventDefault();
          ctx.renderPaymentView();
        }
      });
      ctx.listen(ctx.paymentBoard.querySelector("[data-payment-done-supplier]"), "change", () => {
        ctx.renderPaymentView();
      });
      ctx.listen(ctx.paymentBoard.querySelector("[data-payment-query-scope]"), "change", event => {
        ctx.paymentState.queryScope = event.target.value;
        if (ctx.paymentState.queryScope === "all") {
          ctx.paymentState.queryBuyer = "";
          ctx.paymentState.queryBuyerInput = "";
        }
        ctx.renderPaymentView();
      });
      ctx.listen(ctx.paymentBoard.querySelector("[data-payment-query-range]"), "change", event => {
        ctx.paymentState.queryRange = event.target.value;
        ctx.renderPaymentView();
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-resizer]").forEach(handle => {
        ctx.listen(handle, "pointerdown", event => {
          event.preventDefault();
          const grid = handle.closest("[data-payment-grid]");
          if (!grid) return;
          ctx.paymentResizeState = {
            grid,
            key: grid.dataset.paymentGrid,
            dividerIndex: Number(handle.dataset.paymentResizer),
          };
          grid.classList.add("is-resizing");
          ctx.document.body.classList.add("is-resizing-payment");
          handle.setPointerCapture?.(event.pointerId);
          ctx.updatePaymentGridResize(event.clientX);
        });
      });
      ctx.paymentBoard.querySelectorAll("[data-payment-grid]").forEach(grid => ctx.applyPaymentGridLayout(grid, grid.dataset.paymentGrid));
    };

ctx.renderPurchaseInvoiceInputCard = function renderPurchaseInvoiceInputCard() {
      const record = ctx.purchaseInvoiceCurrentRecord();
      const pending = ctx.purchaseInvoicePoolRecords().filter(item => {
        const query = [ctx.purchaseInvoiceState.recordSearch, ctx.searchTerm].filter(Boolean).join(" ");
        return !query || ctx.paymentFuzzyMatches(`${item.invoiceNo} ${item.supplier} ${item.id}`, query);
      });
      const total = ctx.purchaseInvoiceCurrentTotal();
      const matched = ctx.purchaseInvoiceCurrentMatched();
      const remaining = ctx.purchaseInvoiceCurrentRemaining();
      return ctx.renderPurchaseInvoiceCard(
        "input",
        record ? "继续匹配进项发票" : "新增进项发票",
        "先登记供应商发票，再从该供应商采购订单中选择可匹配的订单内容。",
        record ? `${ctx.purchaseInvoiceStatusLabel(ctx.purchaseInvoiceStatus(record))}` : "待登记",
        `
          <div class="purchase-invoice-toolbar">
            <strong>${record ? ctx.escapeHtml(record.invoiceNo) : "当前没有选中的发票"}</strong>
            <button class="secondary" type="button" data-purchase-invoice-new>新增进项发票</button>
          </div>
          ${pending.length ? `
            <div class="purchase-invoice-list">
              ${pending.map(item => {
                const itemStatus = ctx.purchaseInvoiceStatus(item);
                return `
                  <button class="purchase-invoice-list-item ${item.id === ctx.purchaseInvoiceState.selectedInvoiceId ? "active" : ""}" type="button" data-purchase-invoice-record="${ctx.escapeHtml(item.id)}">
                    <div class="purchase-invoice-list-item-head">
                      <div>
                        <strong>${ctx.escapeHtml(item.invoiceNo || item.id)}</strong>
                        <span>${ctx.escapeHtml(item.supplier)} · ${ctx.escapeHtml(item.invoiceDate || "未填写日期")}</span>
                      </div>
                      <span class="purchase-invoice-status ${itemStatus}">${ctx.escapeHtml(ctx.purchaseInvoiceStatusLabel(itemStatus))}</span>
                    </div>
                    <span>总额 ${ctx.escapeHtml(ctx.formatPaymentAmount(item.totalAmount))} · 已匹配 ${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseInvoiceRecordMatchedAmount(item)))} · 余 ${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseInvoiceRecordRemainingAmount(item)))}</span>
                  </button>
                `;
              }).join("")}
            </div>
          ` : `<div class="purchase-invoice-empty" style="min-height:96px;"><strong>暂无待继续匹配发票</strong><span>可以点击“新增进项发票”登记一张新发票。</span></div>`}
          <div class="purchase-invoice-form">
            <label class="field">
              <span>发票日期</span>
              <input type="date" value="${ctx.escapeHtml(record?.invoiceDate || ctx.purchaseInvoiceState.invoiceDate || "")}" data-purchase-invoice-field="invoiceDate" ${record ? "readonly" : ""}>
            </label>
            <label class="field">
              <span>发票号码</span>
              <input type="text" value="${ctx.escapeHtml(record?.invoiceNo || ctx.purchaseInvoiceState.invoiceNo || "")}" data-purchase-invoice-field="invoiceNo" placeholder="输入发票号码" ${record ? "readonly" : ""}>
            </label>
            <label class="field">
              <span>发票类型</span>
              <select data-purchase-invoice-field="invoiceType" ${record ? "disabled" : ""}>
                ${(ctx.appSettings.invoiceTypes || ctx.defaultAppSettings.invoiceTypes).map(type => `<option value="${ctx.escapeHtml(type)}" ${(record?.invoiceType || ctx.purchaseInvoiceState.invoiceType) === type ? "selected" : ""}>${ctx.escapeHtml(type)}</option>`).join("")}
              </select>
            </label>
            <label class="field">
              <span>发票金额</span>
              <input type="number" min="0.01" step="0.01" value="${total > 0 ? ctx.escapeHtml(total) : ""}" data-purchase-invoice-field="invoiceAmount" placeholder="输入价税合计金额" ${record ? "readonly" : ""}>
            </label>
            <label class="field full">
              <span>供应商</span>
              ${ctx.renderPurchaseInvoicePicker("supplier", record?.supplier || ctx.purchaseInvoiceState.supplierInput || ctx.purchaseInvoiceState.supplier, ctx.purchaseInvoiceSupplierOptions(), "输入供应商名称模糊查询并选择", Boolean(record))}
            </label>
            <label class="field full">
              <span>发票备注</span>
              <textarea data-purchase-invoice-field="note" placeholder="填写发票来源、开票内容、补充说明等" ${record ? "readonly" : ""}>${ctx.escapeHtml(record?.note || ctx.purchaseInvoiceState.note || "")}</textarea>
            </label>
          </div>
          <div class="purchase-invoice-summary">
            <div class="purchase-invoice-pill">发票总额<strong data-purchase-invoice-live-total>${ctx.escapeHtml(ctx.formatPaymentAmount(total))}</strong></div>
            <div class="purchase-invoice-pill">已匹配<strong data-purchase-invoice-live-matched>${ctx.escapeHtml(ctx.formatPaymentAmount(matched))}</strong></div>
            <div class="purchase-invoice-pill">待匹配<strong data-purchase-invoice-live-remaining>${ctx.escapeHtml(ctx.formatPaymentAmount(remaining))}</strong></div>
          </div>
          <div class="purchase-invoice-hint">${record ? "当前发票已保存，继续从右侧订单中选择尚未匹配的内容；一张发票可以分多次完成匹配。" : "发票金额可以跨多个采购订单、多个明细分次匹配，保存后未匹配余额会保留在待匹配列表。"} </div>
        `,
      );
    };

ctx.renderPurchaseInvoiceOrderCard = function renderPurchaseInvoiceOrderCard() {
      const rows = ctx.purchaseInvoiceOrdersForSupplier();
      const selectedIds = new Set(ctx.purchaseInvoiceState.selectedOrderIds || []);
      const supplier = ctx.purchaseInvoiceState.supplier || ctx.purchaseInvoiceState.supplierInput;
      return ctx.renderPurchaseInvoiceCard(
        "orders",
        "供应商采购订单",
        "选择供应商后，只显示该供应商仍有可匹配金额的采购订单。",
        supplier ? `${rows.length} 笔可选` : "待选择供应商",
        `
          <div class="purchase-invoice-tools">
            <label class="field full">
              <span>采购订单搜索</span>
              <input type="search" value="${ctx.escapeHtml(ctx.purchaseInvoiceState.orderSearch || "")}" data-purchase-invoice-order-search placeholder="订单编号、订单名称、物料或采购员" autocomplete="off">
            </label>
          </div>
          ${supplier ? rows.length ? `
            <div class="purchase-invoice-table-wrap">
              <table class="purchase-invoice-table">
                <thead>
                  <tr>
                    <th style="width:52px;">选择</th>
                    <th>采购订单</th>
                    <th style="width:120px;">采购员</th>
                    <th style="width:120px;">订单金额</th>
                    <th style="width:120px;">已匹配</th>
                    <th style="width:120px;">剩余可匹配</th>
                    <th style="width:95px;">阶段</th>
                  </tr>
                </thead>
                <tbody>
                  ${rows.map(order => `
                    <tr>
                      <td><input type="checkbox" data-purchase-invoice-order="${ctx.escapeHtml(order.id)}" ${selectedIds.has(order.id) ? "checked" : ""}></td>
                      <td class="order-cell"><strong>${ctx.escapeHtml(order.id)}</strong><span>${ctx.escapeHtml(order.name)} · ${ctx.escapeHtml(order.items)}</span></td>
                      <td>${ctx.escapeHtml(order.buyer || "待分配")}</td>
                      <td>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.paymentOrderTotal(order)))}</td>
                      <td>${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseInvoiceOrderMatchedAmount(order)))}</td>
                      <td class="invoice-line-amount">${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseInvoiceOrderRemainingAmount(order)))}</td>
                      <td><span class="status-pill ${order.stage === "done" ? "done" : "progress"}">${ctx.escapeHtml(order.stageLabel || "执行中")}</span></td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          ` : `<div class="purchase-invoice-empty"><strong>当前条件下暂无可匹配采购订单</strong><span>可以清空搜索词，或先选择另一个供应商。</span></div>` : `<div class="purchase-invoice-empty"><strong>请先选择供应商</strong><span>供应商确定后，系统会自动加载该供应商名下的采购订单。</span></div>`}
        `,
      );
    };
}
