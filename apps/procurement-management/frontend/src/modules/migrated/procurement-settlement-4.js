// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderPurchaseInvoiceSelectionCard = function renderPurchaseInvoiceSelectionCard() {
      const selectedOrders = (ctx.purchaseInvoiceState.selectedOrderIds || [])
        .map(orderId => ctx.orders.find(order => order.id === orderId))
        .filter(order => order && order.supplier === ctx.purchaseInvoiceState.supplier && ctx.purchaseInvoiceOrderRemainingAmount(order) > 0.005);
      const selectedAmount = ctx.purchaseInvoiceDraftAmount();
      const invoiceRemaining = ctx.purchaseInvoiceCurrentRemaining();
      return ctx.renderPurchaseInvoiceCard(
        "selection",
        "选择进项发票匹配内容",
        "订单内容可以只匹配部分金额，同一内容也可以被多张发票分次匹配。",
        selectedAmount > 0 ? `本次 ${ctx.formatPaymentAmount(selectedAmount)}` : "待选择明细",
        `
          <div class="purchase-invoice-head">
            <div>
              <strong>已选 ${ctx.escapeHtml(String(selectedOrders.length))} 个采购订单</strong>
              <span class="muted">本张发票剩余可匹配 ${ctx.escapeHtml(ctx.formatPaymentAmount(invoiceRemaining))}；勾选明细后填写本次匹配金额。</span>
            </div>
            <button class="primary" type="button" data-purchase-invoice-save ${selectedAmount > 0 && invoiceRemaining > 0.005 ? "" : "disabled"}>保存本次匹配</button>
          </div>
          ${selectedOrders.length ? `
            <div>
              ${selectedOrders.map(order => {
                const lines = ctx.purchaseInvoiceOrderLines(order);
                const open = (ctx.purchaseInvoiceState.expandedOrderIds || []).includes(order.id);
                return `
                  <details class="purchase-invoice-order" ${open ? "open" : ""}>
                    <summary>
                      <span>${ctx.escapeHtml(order.id)} · ${ctx.escapeHtml(order.name)}</span>
                      <span class="muted">剩余 ${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseInvoiceOrderRemainingAmount(order)))}</span>
                    </summary>
                    <div class="purchase-invoice-table-wrap">
                      <table class="purchase-invoice-table purchase-invoice-line-table">
                        <thead>
                          <tr>
                            <th style="width:52px;">选择</th>
                            <th>采购内容</th>
                            <th style="width:116px;">数量/单位</th>
                            <th style="width:108px;">含税单价</th>
                            <th style="width:120px;">订单内容金额</th>
                            <th style="width:120px;">已匹配</th>
                            <th style="width:120px;">剩余可匹配</th>
                            <th style="width:148px;">本次匹配金额</th>
                          </tr>
                        </thead>
                        <tbody>
                          ${lines.map(line => {
                            const matched = ctx.purchaseInvoiceLineMatchedAmount(order.id, line.lineIndex);
                            const remaining = ctx.purchaseInvoiceLineRemainingAmount(order, line);
                            const selected = (ctx.purchaseInvoiceState.selectedLineKeys || []).includes(line.key);
                            const amount = ctx.purchaseInvoiceState.allocationAmounts?.[line.key] || "";
                            return `
                              <tr>
                                <td><input type="checkbox" data-purchase-invoice-line="${ctx.escapeHtml(line.key)}" ${selected ? "checked" : ""} ${remaining <= 0.005 ? "disabled" : ""}></td>
                                <td class="order-cell"><strong>${ctx.escapeHtml(line.content)}</strong><span>${ctx.escapeHtml(line.status || "待处理")}</span></td>
                                <td>${ctx.escapeHtml(ctx.purchaseInvoiceQuantityLabel(line))}</td>
                                <td>${ctx.escapeHtml(line.unitPrice || "待报价")}</td>
                                <td>${ctx.escapeHtml(ctx.formatPaymentAmount(line.baseAmount))}</td>
                                <td>${ctx.escapeHtml(ctx.formatPaymentAmount(matched))}</td>
                                <td class="invoice-line-amount">${ctx.escapeHtml(ctx.formatPaymentAmount(remaining))}</td>
                                <td><input type="number" min="0.01" step="0.01" max="${ctx.escapeHtml(remaining)}" value="${selected && amount ? ctx.escapeHtml(amount) : ""}" data-purchase-invoice-amount="${ctx.escapeHtml(line.key)}" ${selected && remaining > 0.005 ? "" : "disabled"} placeholder="输入匹配金额"></td>
                              </tr>
                            `;
                          }).join("")}
                        </tbody>
                      </table>
                    </div>
                  </details>
                `;
              }).join("")}
            </div>
          ` : `<div class="purchase-invoice-empty"><strong>请先在上方选择采购订单</strong><span>选择订单后，这里会展开该订单的具体采购内容。</span></div>`}
          <div class="purchase-invoice-hint">校验规则：本次匹配金额不能超过发票剩余金额，也不能超过订单内容剩余金额；保存后可以继续选择其他订单或内容。</div>
        `,
      );
    };

ctx.renderPurchaseInvoiceRecordsCard = function renderPurchaseInvoiceRecordsCard() {
      const records = ctx.purchaseInvoiceFilteredRecords();
      return ctx.renderPurchaseInvoiceCard(
        "records",
        "进项发票记录",
        "查看未匹配、部分匹配和已全部匹配的进项发票，点击记录可以继续匹配。",
        `${records.length} 笔`,
        `
          <div class="task-tabs">
            ${[
              ["all", "全部"],
              ["unmatched", "待匹配"],
              ["partial", "部分匹配"],
              ["matched", "已匹配"],
            ].map(([value, label]) => `<button class="tab-button ${ctx.purchaseInvoiceState.recordStatus === value ? "active" : ""}" type="button" data-purchase-invoice-status="${value}">${label}</button>`).join("")}
          </div>
          <label class="field">
            <span class="muted">模糊查询</span>
            <input type="search" value="${ctx.escapeHtml(ctx.purchaseInvoiceState.recordSearch || "")}" data-purchase-invoice-record-search placeholder="发票号码、供应商或发票备注" autocomplete="off">
          </label>
          <div class="purchase-invoice-records">
            ${records.length ? records.map(record => {
              const status = ctx.purchaseInvoiceStatus(record);
              return `
                <button class="purchase-invoice-record ${record.id === ctx.purchaseInvoiceState.selectedInvoiceId ? "active" : ""}" type="button" data-purchase-invoice-record="${ctx.escapeHtml(record.id)}">
                  <div class="purchase-invoice-record-head">
                    <div>
                      <strong>${ctx.escapeHtml(record.invoiceNo || record.id)}</strong>
                      <span>${ctx.escapeHtml(record.supplier)} · ${ctx.escapeHtml(record.invoiceDate || "未填写日期")} · ${ctx.escapeHtml(record.invoiceType || "未填写类型")}</span>
                    </div>
                    <span class="purchase-invoice-status ${status}">${ctx.escapeHtml(ctx.purchaseInvoiceStatusLabel(status))}</span>
                  </div>
                  <span>发票总额 ${ctx.escapeHtml(ctx.formatPaymentAmount(record.totalAmount))} · 已匹配 ${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseInvoiceRecordMatchedAmount(record)))} · 待匹配 ${ctx.escapeHtml(ctx.formatPaymentAmount(ctx.purchaseInvoiceRecordRemainingAmount(record)))}</span>
                  <span>${ctx.escapeHtml(record.note || "暂无发票备注")}</span>
                </button>
              `;
            }).join("") : `<div class="purchase-invoice-empty"><strong>当前条件下暂无进项发票记录</strong><span>登记一张供应商进项发票后，记录会显示在这里。</span></div>`}
          </div>
        `,
      );
    };

ctx.renderPurchaseInvoiceStatsCard = function renderPurchaseInvoiceStatsCard() {
      const records = ctx.purchaseInvoiceStatsRecords();
      const invoiceTotal = records.reduce((sum, record) => sum + Number(record.totalAmount || 0), 0);
      const matchedTotal = records.reduce((sum, record) => sum + ctx.purchaseInvoiceRecordMatchedAmount(record), 0);
      const remainingTotal = records.reduce((sum, record) => sum + ctx.purchaseInvoiceRecordRemainingAmount(record), 0);
      const allocationCount = records.reduce((sum, record) => sum + (record.allocations || []).length, 0);
      const grouped = [...records.reduce((map, record) => {
        const current = map.get(record.supplier) || { supplier: record.supplier, invoiceTotal: 0, matched: 0, remaining: 0, count: 0 };
        current.invoiceTotal += Number(record.totalAmount || 0);
        current.matched += ctx.purchaseInvoiceRecordMatchedAmount(record);
        current.remaining += ctx.purchaseInvoiceRecordRemainingAmount(record);
        current.count += 1;
        map.set(record.supplier, current);
        return map;
      }, new Map()).values()].sort((a, b) => b.invoiceTotal - a.invoiceTotal);
      return ctx.renderPurchaseInvoiceCard(
        "stats",
        "进项发票统计查询",
        "按供应商和时间范围汇总发票总额、已匹配金额和待匹配金额。",
        ctx.formatPaymentAmount(invoiceTotal),
        `
          <div class="purchase-invoice-stat-controls">
            <label class="field">
              <span>供应商</span>
              ${ctx.renderPurchaseInvoicePicker("stats_supplier", ctx.purchaseInvoiceState.statsSupplierInput || ctx.purchaseInvoiceState.statsSupplier, ctx.purchaseInvoiceSupplierOptions(), "输入供应商模糊查询")}
            </label>
            <label class="field">
              <span>时间范围</span>
              <select data-purchase-invoice-stat-range>${ctx.paymentRangeOptions(ctx.purchaseInvoiceState.statsRange)}</select>
            </label>
            <label class="field">
              <span>状态筛选</span>
              <select data-purchase-invoice-stat-status>
                <option value="all" ${ctx.purchaseInvoiceState.statsStatus === "all" ? "selected" : ""}>全部状态</option>
                <option value="unmatched" ${ctx.purchaseInvoiceState.statsStatus === "unmatched" ? "selected" : ""}>待匹配</option>
                <option value="partial" ${ctx.purchaseInvoiceState.statsStatus === "partial" ? "selected" : ""}>部分匹配</option>
                <option value="matched" ${ctx.purchaseInvoiceState.statsStatus === "matched" ? "selected" : ""}>已匹配</option>
              </select>
            </label>
          </div>
          <div class="purchase-invoice-stat-grid">
            <div class="purchase-invoice-pill">发票总额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(invoiceTotal))}</strong></div>
            <div class="purchase-invoice-pill">已匹配金额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(matchedTotal))}</strong></div>
            <div class="purchase-invoice-pill">待匹配金额<strong>${ctx.escapeHtml(ctx.formatPaymentAmount(remainingTotal))}</strong></div>
            <div class="purchase-invoice-pill">发票笔数<strong>${ctx.escapeHtml(String(records.length))}</strong></div>
          </div>
          <div class="purchase-invoice-table-wrap">
            <table class="purchase-invoice-table">
              <thead><tr><th>供应商</th><th style="width:120px;">发票总额</th><th style="width:120px;">已匹配</th><th style="width:120px;">待匹配</th><th style="width:80px;">笔数</th></tr></thead>
              <tbody>
                ${grouped.length ? grouped.map(row => `
                  <tr>
                    <td><strong>${ctx.escapeHtml(row.supplier)}</strong></td>
                    <td>${ctx.escapeHtml(ctx.formatPaymentAmount(row.invoiceTotal))}</td>
                    <td>${ctx.escapeHtml(ctx.formatPaymentAmount(row.matched))}</td>
                    <td>${ctx.escapeHtml(ctx.formatPaymentAmount(row.remaining))}</td>
                    <td>${ctx.escapeHtml(String(row.count))}</td>
                  </tr>
                `).join("") : `<tr><td colspan="5"><span class="muted">当前条件下暂无统计数据。</span></td></tr>`}
              </tbody>
            </table>
          </div>
          <div class="purchase-invoice-hint">当前统计包含 ${ctx.escapeHtml(String(allocationCount))} 条订单内容匹配记录。发票可以跨多个采购订单分次核销。</div>
        `,
      );
    };

ctx.bindPurchaseInvoiceBoard = function bindPurchaseInvoiceBoard() {
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-collapse]").forEach(button => {
        ctx.listen(button, "click", () => {
          const key = button.dataset.purchaseInvoiceCollapse;
          const card = button.closest("[data-purchase-invoice-card]");
          const body = card?.querySelector("[data-purchase-invoice-card-body]");
          if (!card || !body) return;
          const collapsed = !body.hidden;
          ctx.purchaseInvoiceCollapsedPanels[collapsed ? "add" : "delete"](key);
          body.hidden = collapsed;
          card.classList.toggle("is-collapsed", collapsed);
          button.textContent = collapsed ? "+" : "−";
          button.setAttribute("aria-expanded", String(!collapsed));
        });
      });
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-new]").forEach(button => {
        ctx.listen(button, "click", ctx.startNewPurchaseInvoice);
      });
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-record]").forEach(button => {
        ctx.listen(button, "click", () => ctx.selectPurchaseInvoiceRecord(button.dataset.purchaseInvoiceRecord));
      });
      ctx.bindPurchaseInvoicePicker("supplier");
      ctx.bindPurchaseInvoicePicker("stats_supplier");
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-field]").forEach(input => {
        const field = input.dataset.purchaseInvoiceField;
        ctx.listen(input, "input", () => {
          if (field === "invoiceAmount") ctx.purchaseInvoiceState.invoiceAmount = input.value;
          else if (field === "invoiceNo") ctx.purchaseInvoiceState.invoiceNo = input.value;
          else if (field === "note") ctx.purchaseInvoiceState.note = input.value;
        });
        ctx.listen(input, "change", () => {
          if (field === "invoiceDate") ctx.purchaseInvoiceState.invoiceDate = input.value;
          if (field === "invoiceType") ctx.purchaseInvoiceState.invoiceType = input.value;
          if (field === "invoiceAmount") {
            ctx.purchaseInvoiceState.invoiceAmount = input.value;
            ctx.renderPurchaseInvoiceView();
          }
        });
      });
      const orderSearch = ctx.invoiceBoard.querySelector("[data-purchase-invoice-order-search]");
      ctx.listen(orderSearch, "input", () => ctx.schedulePurchaseInvoiceRender(orderSearch, "orderSearch", "[data-purchase-invoice-order-search]"));
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-order]").forEach(input => {
        ctx.listen(input, "change", () => {
          const orderId = input.dataset.purchaseInvoiceOrder;
          ctx.purchaseInvoiceState.selectedOrderIds = input.checked
            ? [...new Set([...ctx.purchaseInvoiceState.selectedOrderIds, orderId])]
            : ctx.purchaseInvoiceState.selectedOrderIds.filter(id => id !== orderId);
          ctx.purchaseInvoiceState.expandedOrderIds = input.checked
            ? [...new Set([...ctx.purchaseInvoiceState.expandedOrderIds, orderId])]
            : ctx.purchaseInvoiceState.expandedOrderIds.filter(id => id !== orderId);
          const removedKeys = ctx.purchaseInvoiceState.selectedLineKeys.filter(key => key.startsWith(`${orderId}|`));
          if (!input.checked) {
            removedKeys.forEach(key => delete ctx.purchaseInvoiceState.allocationAmounts[key]);
            ctx.purchaseInvoiceState.selectedLineKeys = ctx.purchaseInvoiceState.selectedLineKeys.filter(key => !key.startsWith(`${orderId}|`));
          }
          ctx.renderPurchaseInvoiceView();
        });
      });
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-line]").forEach(input => {
        ctx.listen(input, "change", () => {
          const key = input.dataset.purchaseInvoiceLine;
          if (input.checked) {
            const [orderId, lineIndexText] = key.split("|");
            const order = ctx.orders.find(item => item.id === orderId);
            const line = ctx.purchaseInvoiceOrderLines(order).find(item => Number(item.lineIndex) === Number(lineIndexText));
            const defaultAmount = Math.min(
              ctx.purchaseInvoiceLineRemainingAmount(order, line),
              ctx.purchaseInvoiceDraftRemaining(),
            );
            ctx.purchaseInvoiceState.selectedLineKeys = [...new Set([...ctx.purchaseInvoiceState.selectedLineKeys, key])];
            if (!ctx.purchaseInvoiceState.allocationAmounts[key] && defaultAmount > 0) {
              ctx.purchaseInvoiceState.allocationAmounts[key] = defaultAmount.toFixed(2);
            }
          } else {
            ctx.purchaseInvoiceState.selectedLineKeys = ctx.purchaseInvoiceState.selectedLineKeys.filter(item => item !== key);
            delete ctx.purchaseInvoiceState.allocationAmounts[key];
          }
          ctx.renderPurchaseInvoiceView();
        });
      });
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-amount]").forEach(input => {
        ctx.listen(input, "input", () => {
          ctx.purchaseInvoiceState.allocationAmounts[input.dataset.purchaseInvoiceAmount] = input.value;
          const save = ctx.invoiceBoard.querySelector("[data-purchase-invoice-save]");
          if (save) save.disabled = ctx.purchaseInvoiceDraftAmount() <= 0 || ctx.purchaseInvoiceCurrentRemaining() <= 0.005;
        });
      });
      ctx.listen(ctx.invoiceBoard.querySelector("[data-purchase-invoice-save]"), "click", ctx.savePurchaseInvoiceMatch);
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-status]").forEach(button => {
        ctx.listen(button, "click", () => {
          ctx.purchaseInvoiceState.recordStatus = button.dataset.purchaseInvoiceStatus || "all";
          ctx.renderPurchaseInvoiceView();
        });
      });
      const recordSearch = ctx.invoiceBoard.querySelector("[data-purchase-invoice-record-search]");
      ctx.listen(recordSearch, "input", () => ctx.schedulePurchaseInvoiceRender(recordSearch, "recordSearch", "[data-purchase-invoice-record-search]"));
      ctx.listen(ctx.invoiceBoard.querySelector("[data-purchase-invoice-stat-range]"), "change", event => {
        ctx.purchaseInvoiceState.statsRange = event.target.value;
        ctx.renderPurchaseInvoiceView();
      });
      ctx.listen(ctx.invoiceBoard.querySelector("[data-purchase-invoice-stat-status]"), "change", event => {
        ctx.purchaseInvoiceState.statsStatus = event.target.value;
        ctx.renderPurchaseInvoiceView();
      });
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-resizer]").forEach(handle => {
        ctx.listen(handle, "pointerdown", event => {
          event.preventDefault();
          const grid = handle.closest("[data-purchase-invoice-grid]");
          if (!grid) return;
          ctx.purchaseInvoiceResizeState = {
            grid,
            key: grid.dataset.purchaseInvoiceGrid,
          };
          grid.classList.add("is-resizing");
          ctx.document.body.classList.add("is-resizing-purchase-invoice");
          handle.setPointerCapture?.(event.pointerId);
          ctx.updatePurchaseInvoiceGridResize(event.clientX);
        });
      });
      ctx.invoiceBoard.querySelectorAll("[data-purchase-invoice-grid]").forEach(grid => {
        ctx.applyPurchaseInvoiceGridLayout(grid, grid.dataset.purchaseInvoiceGrid);
      });
    };

ctx.fmVisibleInvoices = function fmVisibleInvoices() {
      return ctx.fmScopedInvoices().filter(invoice=>(!ctx.fmView.supplier||invoice.supplier===ctx.fmView.supplier)
        && (ctx.fmView.invoiceStatus==="all"||ctx.fmInvoiceStatus(invoice)===ctx.fmView.invoiceStatus)
        && ctx.fmInvoiceMatches(invoice,ctx.fmView.invoiceQuery)
        && ctx.fmInvoiceMatches(invoice,ctx.searchTerm)).sort((a,b)=>a.supplier.localeCompare(b.supplier,"zh-CN")||String(b.createdAt).localeCompare(String(a.createdAt)));
    };

ctx.fmInvoiceLinksHtml = function fmInvoiceLinksHtml(invoice) {
      return (invoice.links||[]).map(link=>{
        if(link.kind!=="expense")return ctx.fmOrderLinkHtml(link);
        const expense=ctx.fmExpense(link.expenseId);
        return `<div class="fm-invoice-expense"><small>${ctx.escapeHtml(expense?.category||"辅费")} · 发票关联 ${ctx.ppMoney(link.amount)}</small>${expense?.allocations?.length ? expense.allocations.map(allocation=>ctx.fmOrderLinkHtml(allocation,"本订单辅费分摊")).join("") : `<small>待确定订单 · ${ctx.escapeHtml(link.expenseId)}</small>`}</div>`;
      }).join("")||'<span class="pp-badge pending">待关联采购订单</span>';
    };

ctx.ppBadge = function ppBadge(text, type = "") { return `<span class="pp-badge ${type}">${ctx.escapeHtml(text)}</span>`; };

ctx.fmInvoiceStatus = function fmInvoiceStatus(invoice) {
      if(invoice.needsConfirmation)return "待确认信息";
      if(!invoice.links?.length)return "待关联";
      if(!invoice.originalFiles?.length)return "待补原件";
      return ctx.ppCents(ctx.fmSum(invoice.links))<ctx.ppCents(invoice.totalAmount) ? "部分关联" : "已关联";
    };

ctx.fmInvoiceReady = function fmInvoiceReady(invoice) {return Boolean(invoice?.originalFiles?.length && !invoice.needsConfirmation && ctx.fmValidDate(invoice.invoiceDate));};

ctx.fmInvoiceAudit = function fmInvoiceAudit(invoice) {
      if(invoice.status==="rejected")return "财务退回待处理";
      if(invoice.status==="verified")return "财务已核对";
      const used=ctx.fmAllPayments().filter(item=>item.invoiceIds?.includes(invoice.id));
      if(!used.length)return "尚未提交财务";
      if(used.some(item=>item.invoiceReview==="returned"))return "财务退回待处理";
      return used.every(item=>item.invoiceReview==="verified") ? "财务已核对" : "待财务核对";
    };

ctx.fmBindSearch = function fmBindSearch(root,selector,field,renderFn) {ctx.handle(root.querySelector(selector), 'oninput', e=>{const caret=e.target.selectionStart;ctx.fmView[field]=e.target.value;renderFn();const next=root.querySelector(selector);next.focus();next.setSelectionRange(caret,caret);});};
}
