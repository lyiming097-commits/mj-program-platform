// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.restoreCloseoutFinance = function restoreCloseoutFinance() {
  if(typeof ctx.fmSnapshot==='function')return;
  try {
    const saved = JSON.parse(ctx.localStorage.getItem(ctx.closeoutFinanceStorageKey) || 'null');
    if (!saved || !Array.isArray(saved.expenses) || !Array.isArray(saved.invoices)) return;
    for (const [target,rows] of [[ctx.purchaseExpenseTasks,saved.expenses],[ctx.purchaseInvoiceRecords,saved.invoices]]) {
      const existing = new Set(target.map(record => record.id));
      target.unshift(...rows.filter(record => record.sourceType === ctx.closeoutFinanceSource && !existing.has(record.id)));
    }
  } catch (_) {}
};

ctx.escapeHtml = function escapeHtml(value) {
      return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
    };

ctx.currentDateISO = function currentDateISO() {
      return new Date().toISOString().slice(0, 10);
    };

ctx.currentProcurementNodeIndex = function currentProcurementNodeIndex(order) {
      if (order.stage === "done") return ctx.procurementNodes.length - 1;
      const index = ctx.procurementNodes.findIndex(node => node.stageIds.includes(order.stage));
      return index === -1 ? 0 : index;
    };

ctx.openNodeOperationView = function openNodeOperationView(payload, context = "detail") {
      const [orderId, nodeId] = String(payload || "").split("|");
      const order = ctx.orders.find(item => item.id === orderId);
      const node = ctx.procurementNodes.find(item => item.id === nodeId);
      if (!order || !node) return;
      if (!ctx.orderInCurrentAccount(order)) {
        ctx.showToast(`该采购单属于“${ctx.accountLabelById(order.accountSetId)}”，请切换到对应帐套后查看。`);
        return;
      }
      if (!ctx.canViewNodeOperation(node)) {
        ctx.showToast(`当前角色暂无查看“${node.name}”节点具体操作内容的权限。`);
        return;
      }
      ctx.nodeOperationState = { orderId: order.id, nodeId: node.id, context };
      ctx.renderNodeOperationModalBody();
      ctx.nodeOperationModal.classList.add("show");
      ctx.window.setTimeout(() => ctx.nodeOperationModal.querySelector(".modal-head")?.focus?.(), 0);
    };

ctx.bindCollapsiblePanels = function bindCollapsiblePanels(root = ctx.detailBody) {
      root.querySelectorAll("[data-collapse-toggle]").forEach(toggle => {
        const target = ctx.document.getElementById(toggle.dataset.collapseTarget);
        if (!target) return;
        ctx.listen(toggle, "click", () => {
          const collapsed = !target.hidden;
          const host = toggle.closest(".detail-section, .node-content");
          const key = toggle.dataset.collapseKey;
          target.hidden = collapsed;
          toggle.setAttribute("aria-expanded", String(!collapsed));
          host?.classList.toggle("is-collapsed", collapsed);
          if (collapsed) {
            ctx.collapsedPanels.add(key);
            ctx.expandedPanels.delete(key);
          } else {
            ctx.collapsedPanels.delete(key);
            ctx.expandedPanels.add(key);
          }
        });
      });
    };

ctx.exportCsvRows = function exportCsvRows(header, body, filename, message) {
      const csv = [header, ...body]
        .map(line => line.map(cell => `"${String(cell ?? "").replaceAll('"', '""')}"`).join(","))
        .join("\n");
      const blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = ctx.document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      URL.revokeObjectURL(url);
      ctx.showToast(message);
    };

ctx.roundMaterialQty = function roundMaterialQty(value) {
      const number = Number(value || 0);
      if (!Number.isFinite(number)) return 0;
      return Number(number.toFixed(4));
    };

ctx.bomMaterialCategory = function bomMaterialCategory(attribute, code) {
      if (attribute === "自制") return "半成品";
      if (attribute === "委外") return "委外件";
      if (String(code || "").startsWith("4.")) return "组件";
      return "原材料";
    };

ctx.renderFilters = function renderFilters() {
      const scopedOrders = ctx.accountScopedOrders();
      const suppliers = [...new Set(scopedOrders.map(order => order.supplier).filter(Boolean))];
      const buyers = [...new Set(scopedOrders.map(order => order.buyer).filter(Boolean))];
      const supplierOptions = [
        { value: "all", label: "全部供应商" },
        ...suppliers.map(value => ({ value, label: value })),
      ];
      const buyerOptions = [
        { value: "all", label: "全部采购员" },
        ...ctx.buyerOptionList(),
      ];
      const typeOptions = (ctx.appSettings.orderTypes || ctx.defaultAppSettings.orderTypes)
        .map(value => ({ value, label: value }));
      const departmentOptions = ctx.requestDepartmentOptionList();
      const department = ctx.getComboboxValue(ctx.requestDepartment, departmentOptions[0]?.value || "");
      const peopleForDepartment = ctx.requesterOptions.filter(person => person.department === department);
      const personOptions = (peopleForDepartment.length ? peopleForDepartment : ctx.requesterOptions)
        .map(person => ({ value: person.value, label: person.label }));
      const templateOptions = ctx.appSettings.templates.map(template => ({ value: template.id, label: template.name }));
      const templateValue = ctx.getComboboxValue(ctx.requestTemplate, ctx.requestTemplateId) || templateOptions[0]?.value || "";
      const manualDemandTypes = ctx.appSettings.demandTypes.filter(value => !/销售任务单|销售订单/.test(value));
      const demandTypeValue = manualDemandTypes.includes(ctx.getComboboxValue(ctx.requestDemandType, ""))
        ? ctx.getComboboxValue(ctx.requestDemandType, "")
        : manualDemandTypes[0] || "";
      ctx.requestTemplateId = templateValue;
      ctx.setComboboxOptions("requestDepartment", departmentOptions, ctx.getComboboxValue(ctx.requestDepartment, departmentOptions[0]?.value || ""));
      ctx.setComboboxOptions("requestPerson", personOptions, ctx.getComboboxValue(ctx.requestPerson, personOptions[0]?.value || ""));
      ctx.setComboboxOptions("requestDemandType", manualDemandTypes.map(value => ({ value, label: value })), demandTypeValue);
      ctx.setComboboxOptions("requestSupplier", suppliers.map(value => ({ value, label: value })), ctx.getComboboxValue(ctx.requestSupplier, ""));
      ctx.setComboboxOptions("requestBuyer", [{ value: "__pool__", label: "不指定（进入采购任务池）" }, ...ctx.buyerOptionList()], ctx.getComboboxValue(ctx.requestBuyer, "__pool__"));
      ctx.setComboboxOptions("requestType", typeOptions, ctx.requestType.value || typeOptions[0]?.value || "");
      ctx.setComboboxOptions("requestTemplate", templateOptions, ctx.requestTemplateId, ctx.appSettings.templates.find(template => template.id === ctx.requestTemplateId)?.name || "");
      ctx.setComboboxOptions("assignBuyer", [{ value: "__pool__", label: "不指定（进入采购任务池）" }, ...ctx.buyerOptionList()], ctx.getComboboxValue(ctx.assignBuyer, "__pool__"));
      const settingsTemplateId = ctx.getComboboxValue(ctx.settingsTemplate, ctx.appSettings.templates[0]?.id || "");
      const settingsTemplateOption = ctx.appSettings.templates.find(template => template.id === settingsTemplateId) || ctx.appSettings.templates[0];
      ctx.setComboboxOptions("settingsTemplate", templateOptions, settingsTemplateOption?.id || "", settingsTemplateOption?.name || "");
      ctx.renderRequestLineEditor();
      ctx.renderSettingsDemandTypes();
      ctx.renderSettingsPurchaseExpenseCategories();
      ctx.renderSettingsTemplateEditor();
    };

ctx.currentTimeText = function currentTimeText() {
      const now = new Date();
      return `${ctx.currentDateISO()} ${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    };

ctx.ensureOrderWritable = function ensureOrderWritable(order, label = "该采购单") {
      if (!order || !ctx.ensureSpecificAccountForWrite(label)) return false;
      if (order.accountSetId && order.accountSetId !== ctx.selectedAccountSet) {
        ctx.showToast(`${label}属于“${ctx.accountLabelById(order.accountSetId)}”，当前为“${ctx.accountLabelById(ctx.selectedAccountSet)}”。请先切回对应帐套再操作。`);
        return false;
      }
      return true;
    };

ctx.ensureSpecificAccountForWrite = function ensureSpecificAccountForWrite(label = "该操作") {
      if (!ctx.isConsolidatedAccountView()) return true;
      ctx.showToast(`${label}不能在全部帐套汇总视图中执行。请先切换到具体公司帐套。`);
      return false;
    };

ctx.localDateCompact = function localDateCompact() {
      return ctx.currentDateISO().replaceAll("-", "");
    };

ctx.currentActorName = function currentActorName() {
      return {
        buyer: "张敏",
        leader: "李强",
        warehouse: "周工",
        finance: "王会计",
        manager: "陈总",
      }[ctx.selectedRole] || "系统用户";
    };

ctx.accountLabelById = function accountLabelById(id) {
      if (id === "all") return "全部帐套汇总";
      return ctx.accountSets.find(item => item.id === id)?.name || "未选择帐套";
    };

ctx.isConsolidatedAccountView = function isConsolidatedAccountView() {
      return ctx.selectedAccountSet === "all";
    };

ctx.purchaseRecordInCurrentAccount = function purchaseRecordInCurrentAccount(record) {
      if (ctx.isConsolidatedAccountView()) return true;
      if (record?.accountSetId) return record.accountSetId === ctx.selectedAccountSet;
      const linkedOrder = (record?.orderIds || [])
        .map(orderId => ctx.orders.find(order => order.id === orderId))
        .find(Boolean);
      return linkedOrder ? ctx.orderInCurrentAccount(linkedOrder) : true;
    };

ctx.normalizeSearchText = function normalizeSearchText(value) {
      return String(value ?? "")
        .trim()
        .toLocaleLowerCase()
        .replace(/\s+/g, "");
    };

ctx.normalizePurchaseOrderLine = function normalizePurchaseOrderLine(order, line, index) {
      const objectLine = line && !Array.isArray(line) && typeof line === "object" ? line : null;
      const name = objectLine
        ? (objectLine.name || objectLine.productName || objectLine.model || `采购明细 ${index + 1}`)
        : ctx.orderLineField(line, "name", 0, `采购明细 ${index + 1}`);
      const quantity = objectLine
        ? (objectLine.quantity || "")
        : ctx.orderLineField(line, "quantity", 1, "");
      const unitPrice = objectLine
        ? (objectLine.unitPrice || objectLine.price || "")
        : ctx.orderLineField(line, "unitPrice", 2, "");
      const status = objectLine
        ? (objectLine.status || objectLine.note || order.stageLabel || "待处理")
        : ctx.orderLineField(line, "status", 3, order.stageLabel || "待处理");
      const rawAmount = objectLine ? objectLine.amount : ctx.orderLineField(line, "amount", 4, "");
      const arrivalDate = objectLine
        ? (objectLine.arrivalDate || objectLine.requiredDate || order.due || "")
        : ctx.orderLineField(line, "arrivalDate", 5, order.due || "");
      const computedAmount = ctx.parsePaymentAmount(quantity) && ctx.parsePaymentAmount(unitPrice)
        ? ctx.parsePaymentAmount(quantity) * ctx.parsePaymentAmount(unitPrice)
        : 0;
      const amount = computedAmount
        ? ctx.formatPaymentAmount(computedAmount)
        : rawAmount
          ? (String(rawAmount).includes("¥") ? String(rawAmount) : ctx.formatPaymentAmount(ctx.parsePaymentAmount(rawAmount)))
          : "";
      return {
        name,
        quantity,
        unitPrice,
        status,
        arrivalDate,
        amount,
        supplier: objectLine?.supplier || order.supplier || "待定供应商",
        brand: objectLine?.brand || order.supplierShort || order.supplier || "待定",
        model: objectLine?.model || objectLine?.code || "",
        unit: objectLine?.unit || ctx.quantityUnitFromText(quantity),
        productCode: objectLine?.productCode || "",
        materialAttribute: objectLine?.materialAttribute || "",
      };
    };

ctx.quantityUnitFromText = function quantityUnitFromText(value) {
      const unit = String(value || "").replace(/[0-9.,\s-]/g, "").trim();
      return unit || "";
    };

ctx.currentAccountSet = function currentAccountSet() {
      return ctx.accountSets.find(item => item.id === ctx.selectedAccountSet) || ctx.accountSets[0];
    };

ctx.accountScopedOrders = function accountScopedOrders() {
      return ctx.orders.filter(ctx.orderInCurrentAccount);
    };

ctx.roleCanSee = function roleCanSee(order) {
      if (ctx.selectedRole === "manager" || ctx.selectedRole === "leader") return true;
      if (ctx.selectedRole === "buyer") return order.buyer === "张敏" || order.owner === "李强";
      if (ctx.selectedRole === "warehouse") return ["arrival", "inspect", "warehouse", "payment", "invoice", "expense", "done"].includes(order.stage);
      if (ctx.selectedRole === "finance") return ["payment", "invoice", "expense", "done"].includes(order.stage);
      return true;
    };

ctx.orderInCurrentAccount = function orderInCurrentAccount(order) {
      if (!order) return false;
      return ctx.isConsolidatedAccountView() || !order.accountSetId || order.accountSetId === ctx.selectedAccountSet;
    };

ctx.canViewNodeOperation = function canViewNodeOperation(node) {
      return Boolean(node);
    };

ctx.renderNodeOperationModalBody = function renderNodeOperationModalBody() {
      const order = ctx.orders.find(item => item.id === ctx.nodeOperationState.orderId);
      const node = ctx.procurementNodes.find(item => item.id === ctx.nodeOperationState.nodeId);
      if (!order || !node) {
        ctx.closeNodeOperationModal();
        return;
      }
      const { state, content } = ctx.nodeOperationRenderContext(order, node);
      const editMode = ctx.canEditNodeOperation(node);
      ctx.nodeOperationModalTitle.textContent = `${node.name}操作窗口`;
      ctx.nodeOperationModalSubtitle.textContent = `${order.id} · ${order.name}`;
      ctx.nodeOperationFooterNote.textContent = editMode
        ? "当前角色拥有该节点编辑权限，修改后请点击保存。"
        : "当前角色没有该节点编辑权限，本窗口仅供查看。";
      const selfManagedNode = ["order", "inspection", "warehouse", "invoice", "payment", "expense"].includes(node.id);
      ctx.nodeOperationSave.hidden = !editMode || selfManagedNode;
      ctx.nodeOperationSave.disabled = !editMode || selfManagedNode;
      ctx.nodeOperationModalBody.innerHTML = ctx.renderNodeOperationView(order, node, state, content, { editMode });
      ctx.bindPurchaseOrderOperationControls(ctx.nodeOperationModalBody, { modal: true });
      ctx.bindNodeLinkedModuleControls(ctx.nodeOperationModalBody);
    };

ctx.fuzzyMatches = function fuzzyMatches(value, query) {
      const needle = ctx.normalizeSearchText(query);
      return !needle || ctx.normalizeSearchText(value).includes(needle);
    };

ctx.bomForProductCode = function bomForProductCode(productCode) {
      return ctx.productBomCatalog[String(productCode || "").trim()] || null;
    };

ctx.buyerOptionList = function buyerOptionList(includeTaskPool = false) {
      const buyers = [...new Set([
        "张敏",
        "赵倩",
        "刘洋",
        ...ctx.accountScopedOrders().map(order => order.buyer).filter(Boolean),
      ])];
      const options = buyers.map(value => ({ value, label: value }));
      return includeTaskPool
        ? [{ value: "__pool__", label: "不指定（进入采购任务池）" }, ...options]
        : options;
    };

ctx.requestDepartmentOptionList = function requestDepartmentOptionList() {
      return (ctx.appSettings.departments || ctx.requestDepartmentOptions.map(item => item.value))
        .map(value => ({ value, label: value }));
    };

ctx.renderRequestLineEditor = function renderRequestLineEditor() {
      if (!ctx.requestLineEditor) return;
      const template = ctx.currentRequestTemplate();
      if (!ctx.requestLineRows.length) ctx.requestLineRows = [ctx.emptyLineRow(template)];
      ctx.requestLineRows = ctx.requestLineRows.map(row => {
        const next = { ...ctx.emptyLineRow(template), ...row };
        next.amount = ctx.calculateLineAmount(next) || next.amount || "";
        return next;
      });
      ctx.requestLineEditor.innerHTML = `
        <div class="detail-editor-head">
          <div>
            <strong>${ctx.escapeHtml(template.name)}</strong>
            <span>已配置 ${template.columns.length} 个字段</span>
          </div>
          <button class="secondary" type="button" id="requestAddLine">新增一行</button>
        </div>
        <div class="detail-editor-table-wrap">
          <table class="detail-editor-table">
            <thead>
              <tr>
                ${template.columns.map(key => {
                  const column = ctx.lineColumnCatalog.find(item => item.key === key);
                  return `<th>${ctx.escapeHtml(column?.label || key)}</th>`;
                }).join("")}
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              ${ctx.requestLineRows.map((row, rowIndex) => `
                <tr data-line-row="${rowIndex}">
                  ${template.columns.map(key => {
                    const column = ctx.lineColumnCatalog.find(item => item.key === key);
                    const numeric = ["unitPrice", "quantity"].includes(key);
                    const date = key === "arrivalDate";
                    const amount = key === "amount";
                    return `
                      <td>
                        <input
                          ${amount ? "class=\"amount-cell\" readonly" : ""}
                          ${numeric ? 'inputmode="decimal"' : ""}
                          type="${date ? "date" : numeric ? "number" : "text"}"
                          ${numeric ? 'step="any"' : ""}
                          data-line-key="${ctx.escapeHtml(key)}"
                          value="${ctx.escapeHtml(row[key] || "")}"
                          placeholder="${ctx.escapeHtml(column?.label || "")}">
                      </td>
                    `;
                  }).join("")}
                  <td><button class="secondary" type="button" data-remove-line="${rowIndex}" title="删除这一行">删除</button></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      `;
      ctx.requestLineEditor.querySelectorAll("[data-line-key]").forEach(input => {
        ctx.listen(input, "input", () => {
          const row = ctx.requestLineRows[Number(input.closest("tr")?.dataset.lineRow)];
          if (!row) return;
          row[input.dataset.lineKey] = input.value;
          if (input.dataset.lineKey === "unitPrice" || input.dataset.lineKey === "quantity") {
            row.amount = ctx.calculateLineAmount(row);
            const amountInput = input.closest("tr")?.querySelector('[data-line-key="amount"]');
            if (amountInput) amountInput.value = row.amount;
          }
        });
      });
      ctx.listen(ctx.requestLineEditor.querySelector("#requestAddLine"), "click", () => {
        ctx.requestLineRows.push(ctx.emptyLineRow(template));
        ctx.renderRequestLineEditor();
      });
      ctx.requestLineEditor.querySelectorAll("[data-remove-line]").forEach(button => {
        ctx.listen(button, "click", () => {
          ctx.requestLineRows.splice(Number(button.dataset.removeLine), 1);
          if (!ctx.requestLineRows.length) ctx.requestLineRows.push(ctx.emptyLineRow(template));
          ctx.renderRequestLineEditor();
        });
      });
    };

ctx.accountSetFromOrderIds = function accountSetFromOrderIds(orderIds = [], fallback = ctx.selectedAccountSet) {
      const linkedOrder = (orderIds || [])
        .map(orderId => ctx.orders.find(order => order.id === orderId))
        .find(order => order?.accountSetId);
      return linkedOrder?.accountSetId || fallback;
    };

ctx.accountShortLabelById = function accountShortLabelById(id = ctx.selectedAccountSet) {
      if (id === "all") return "集团汇总";
      const item = ctx.accountSets.find(row => row.id === id);
      return item?.shortName || item?.name || "未选择";
    };

ctx.ensureRecordWritable = function ensureRecordWritable(record, label = "该记录") {
      if (!record || !ctx.ensureSpecificAccountForWrite(label)) return false;
      const accountId = record.accountSetId || ctx.accountSetFromOrderIds(ctx.recordOrderIds(record), "");
      if (accountId && accountId !== ctx.selectedAccountSet) {
        ctx.showToast(`${label}属于“${ctx.accountLabelById(accountId)}”，当前为“${ctx.accountLabelById(ctx.selectedAccountSet)}”。请先切回对应帐套再操作。`);
        return false;
      }
      return true;
    };

ctx.orderLineField = function orderLineField(line, key, index, fallback = "") {
      if (line && !Array.isArray(line) && typeof line === "object") {
        return line[key] ?? fallback;
      }
      return Array.isArray(line) ? (line[index] ?? fallback) : fallback;
    };

ctx.nodeState = function nodeState(order, index, currentIndex) {
      if (order.stage === "done" || index < currentIndex) return "done";
      if (index === currentIndex) return "current";
      return "pending";
    };

ctx.nodeStatusLabel = function nodeStatusLabel(state) {
      return {
        done: "已完成",
        current: "当前节点",
        pending: "待处理",
      }[state] || "待处理";
    };

ctx.renderNodeContent = function renderNodeContent(order, node, state) {
      const content = ctx.nodeContentData(order, node, state);
      const statusClass = state === "done" ? "done" : state === "current" ? "progress" : "waiting";
      const panelKey = ctx.collapsePanelKey(order.id, `node-${node.id}`);
      const bodyId = `node-content-body-${node.id}`;
      const collapsed = ctx.collapsedPanels.has(panelKey);
      return `
        <div class="node-content ${collapsed ? "is-collapsed" : ""}" id="node-content-${ctx.escapeHtml(node.id)}" role="tabpanel">
          <div class="node-content-head">
            <button
              class="node-content-toggle"
              type="button"
              data-collapse-toggle
              data-collapse-key="${ctx.escapeHtml(panelKey)}"
              data-collapse-target="${ctx.escapeHtml(bodyId)}"
              aria-expanded="${!collapsed}"
              aria-controls="${ctx.escapeHtml(bodyId)}"
              aria-label="${ctx.escapeHtml(node.name)}，展开或折叠">
              <span class="collapse-icon" aria-hidden="true"></span>
              <span>
                <h4>${ctx.escapeHtml(node.name)}</h4>
                <p>${ctx.escapeHtml(node.role)} · ${ctx.escapeHtml(node.requirement)}</p>
              </span>
            </button>
            <div class="node-content-actions">
              <button class="node-view-button" type="button" data-node-operation-view="${ctx.escapeHtml(order.id)}|${ctx.escapeHtml(node.id)}">去查看</button>
              <span class="status-pill ${statusClass}">${ctx.nodeStatusLabel(state)}</span>
            </div>
          </div>
          <div class="node-content-body" id="${ctx.escapeHtml(bodyId)}" ${collapsed ? "hidden" : ""}>
            <div class="detail-grid">
              ${content.fields.map(([label, value]) => `
                <div class="detail-field">
                  <label>${ctx.escapeHtml(label)}</label>
                  <strong>${ctx.escapeHtml(value)}</strong>
                </div>
              `).join("")}
            </div>
            <div class="node-note">${ctx.escapeHtml(content.note)}</div>
          </div>
        </div>
      `;
    };

ctx.renderOrderLineTable = function renderOrderLineTable(order) {
      if (order.detailMode === "table" && Array.isArray(order.lineColumns) && order.lineColumns.length) {
        const detailColumns = order.lineColumns.includes("arrivalDate")
          ? order.lineColumns
          : [...order.lineColumns, "arrivalDate"];
        const columns = detailColumns
          .map(key => ctx.lineColumnCatalog.find(column => column.key === key))
          .filter(Boolean);
        return `
          <div class="table-wrap">
            <table class="line-table">
              <thead><tr>${columns.map(column => `<th>${ctx.escapeHtml(column.label)}</th>`).join("")}</tr></thead>
              <tbody>${(order.lines || []).map((row, index) => {
                const normalized = ctx.normalizePurchaseOrderLine(order, row, index);
                const fallbackByKey = {
                  brand: normalized.brand,
                  productName: normalized.name,
                  model: row?.model || "",
                  unitPrice: normalized.unitPrice,
                  unit: row?.unit || "",
                  quantity: normalized.quantity,
                  arrivalDate: normalized.arrivalDate,
                  amount: normalized.amount,
                  supplierContact: row?.supplierContact || normalized.supplier,
                  note: row?.note || normalized.status,
                };
                return `<tr>${columns.map(column => `<td class="${column.key === "amount" ? "muted" : ""}">${ctx.escapeHtml(row?.[column.key] || fallbackByKey[column.key] || "")}</td>`).join("")}</tr>`;
              }).join("")}</tbody>
            </table>
          </div>
        `;
      }
      return `
        <div class="table-wrap">
          <table class="line-table">
            <thead><tr><th>物料</th><th>数量</th><th>含税单价</th><th>到货时间</th><th>状态</th></tr></thead>
            <tbody>${(order.lines || []).map((line, index) => {
              const normalized = ctx.normalizePurchaseOrderLine(order, line, index);
              return `
                <tr>
                  <td>${ctx.escapeHtml(normalized.name)}</td>
                  <td>${ctx.escapeHtml(normalized.quantity || "待填写")}</td>
                  <td>${ctx.escapeHtml(normalized.unitPrice || "待确认")}</td>
                  <td>${ctx.escapeHtml(ctx.dateInputValue(normalized.arrivalDate) || order.due || "待设置")}</td>
                  <td class="muted">${ctx.escapeHtml(normalized.status || "待处理")}</td>
                </tr>
              `;
            }).join("")}</tbody>
          </table>
        </div>
      `;
    };

ctx.closeNodeOperationModal = function closeNodeOperationModal() {
      ctx.nodeOperationModal.classList.remove("show");
      ctx.nodeOperationState = { orderId: "", nodeId: "", context: "detail" };
    };

ctx.nodeOperationRenderContext = function nodeOperationRenderContext(order, node) {
      const nodeIndex = ctx.procurementNodes.findIndex(item => item.id === node.id);
      const currentIndex = ctx.currentProcurementNodeIndex(order);
      const state = ctx.nodeState(order, nodeIndex, currentIndex);
      return {
        state,
        content: ctx.nodeContentData(order, node, state),
      };
    };

ctx.canEditNodeOperation = function canEditNodeOperation(node) {
      if (!node) return false;
      if (["manager", "leader"].includes(ctx.selectedRole)) return true;
      const scope = `${node.role || ""} ${node.name || ""}`;
      if (ctx.selectedRole === "buyer") return /采购员|计划采购|采购\/仓库|采购\/财务|采购需求|销售任务单|BOM|合同|订单|归档/.test(scope);
      if (ctx.selectedRole === "warehouse") return /仓库|到货|检验|入库/.test(scope);
      if (ctx.selectedRole === "finance") return /财务|进项发票|采购付款|采购辅助费用|费用/.test(scope);
      return false;
    };

ctx.renderNodeOperationView = function renderNodeOperationView(order, node, state, content, options = {}) {
      const editMode = Boolean(options.editMode);
      const linkedModule = ctx.renderNodeLinkedModuleView(order, node, state, content, options);
      if (linkedModule) return linkedModule;
      const rows = ctx.nodeOperationRows(order, node, state);
      const recentRecords = (order.activity || []).slice(0, 4);
      const statusOptions = ["已完成", "处理中", "待处理", "未到节点"];
      const permissionClass = editMode ? "" : "readonly";
      const permissionText = editMode ? "当前角色可编辑" : "当前角色仅可查看";
      return `
        <div class="node-operation-view">
          <div class="node-operation-top">
            <div>
              <h5>${ctx.escapeHtml(node.name)}具体操作内容</h5>
              <p>${ctx.escapeHtml(node.role)} · ${ctx.escapeHtml(node.requirement)}</p>
            </div>
            <div class="node-operation-actions">
              <span class="node-operation-permission ${permissionClass}">${permissionText}</span>
              <span class="status-pill ${state === "done" ? "done" : state === "current" ? "progress" : "waiting"}">${ctx.nodeStatusLabel(state)}</span>
            </div>
          </div>
          <div class="node-operation-grid">
            <div class="node-operation-card"><span>采购单编号</span><strong>${ctx.escapeHtml(order.id)}</strong></div>
            <div class="node-operation-card"><span>节点负责人</span><strong>${ctx.escapeHtml(ctx.nodeOperationOwner(order, node))}</strong></div>
            <div class="node-operation-card"><span>当前阶段</span><strong>${ctx.escapeHtml(order.stageLabel || node.name)}</strong></div>
          </div>
          ${node.id === "order" ? ctx.renderPurchaseOrderOperationPanel(order, { readOnly: !editMode }) : `
            <div class="node-operation-table-wrap">
              <table class="node-operation-table">
                <thead><tr><th>操作内容</th><th>负责人</th><th>结果/对象</th><th>状态</th><th>说明</th></tr></thead>
                <tbody>${rows.map((row, index) => {
                  const stateClass = row.status === "已完成" ? "done" : row.status === "处理中" ? "progress" : "waiting";
                  const statusChoices = [...new Set([row.status, ...statusOptions].filter(Boolean))];
                  return `
                    <tr>
                      <td><strong>${ctx.escapeHtml(row.action)}</strong></td>
                      <td>${editMode
                        ? `<input class="operation-input" type="text" value="${ctx.escapeHtml(row.owner)}" data-node-op-owner="${index}" autocomplete="off">`
                        : ctx.escapeHtml(row.owner)}</td>
                      <td>${editMode
                        ? `<input class="operation-input" type="text" value="${ctx.escapeHtml(row.result)}" data-node-op-result="${index}" autocomplete="off">`
                        : ctx.escapeHtml(row.result)}</td>
                      <td>${editMode
                        ? `<select class="operation-select" data-node-op-status="${index}">${statusChoices.map(option => `<option value="${ctx.escapeHtml(option)}" ${option === row.status ? "selected" : ""}>${ctx.escapeHtml(option)}</option>`).join("")}</select>`
                        : `<span class="status-pill ${stateClass}">${ctx.escapeHtml(row.status)}</span>`}</td>
                      <td>${editMode
                        ? `<textarea class="operation-textarea" data-node-op-note="${index}">${ctx.escapeHtml(row.note)}</textarea>`
                        : ctx.escapeHtml(row.note)}</td>
                    </tr>
                  `;
                }).join("")}</tbody>
              </table>
            </div>
            ${ctx.renderNodeOperationExtra(order, node)}
          `}
          <div class="node-operation-records">
            <strong>相关记录</strong>
            ${recentRecords.length
              ? `<div class="activity-list">${recentRecords.map(item => `<div class="activity"><div class="activity-dot"></div><div><strong>${ctx.escapeHtml(item[0])} · ${ctx.escapeHtml(item[1])}</strong><span>${ctx.escapeHtml(item[2])}</span></div></div>`).join("")}</div>`
              : `<div class="empty-state" style="min-height:90px; padding:12px;">暂无相关记录。</div>`}
          </div>
          <div class="node-note">${ctx.escapeHtml(content.note)}</div>
        </div>
      `;
    };

ctx.bindPurchaseOrderOperationControls = function bindPurchaseOrderOperationControls(root = ctx.detailBody) {
      root.querySelectorAll("[data-purchase-line-field]").forEach(input => {
        ctx.listen(input, "input", () => {
          ctx.updatePurchaseOrderLinePreview(input.closest("[data-purchase-line-row]"));
          ctx.updatePurchaseOrderSupplierPreview(input.closest("[data-purchase-line-row]"));
        });
        ctx.listen(input, "change", () => {
          ctx.applyPurchaseOrderSupplierSuggestion(input.closest("[data-purchase-line-row]"), input);
          ctx.updatePurchaseOrderLinePreview(input.closest("[data-purchase-line-row]"));
        });
      });
      root.querySelectorAll("[data-purchase-order-save]").forEach(button => {
        ctx.listen(button, "click", () => ctx.savePurchaseOrderDraft(button.dataset.purchaseOrderSave, root));
      });
      root.querySelectorAll("[data-purchase-line-add]").forEach(button => {
        ctx.listen(button, "click", () => ctx.addPurchaseOrderLine(button.dataset.purchaseLineAdd, root));
      });
      root.querySelectorAll("[data-purchase-line-remove]").forEach(button => {
        ctx.listen(button, "click", () => ctx.removePurchaseOrderLine(button.dataset.purchaseLineRemove, root));
      });
      root.querySelectorAll("[data-purchase-line-action]").forEach(button => {
        ctx.listen(button, "click", () => ctx.handlePurchaseOrderLineAction(button.dataset.purchaseLineAction, root));
      });
      root.querySelectorAll("[data-purchase-order-action]").forEach(input => {
        ctx.listen(input, "change", () => ctx.updatePurchaseOrderAction(input.dataset.purchaseOrderAction, input.checked));
      });
      root.querySelectorAll("[data-purchase-order-record-save]").forEach(button => {
        ctx.listen(button, "click", () => ctx.savePurchaseOrderRecord(button.dataset.purchaseOrderRecordSave, root));
      });
      root.querySelectorAll("[data-purchase-order-complete]").forEach(button => {
        ctx.listen(button, "click", () => ctx.completePurchaseOrderOperation(button.dataset.purchaseOrderComplete, root));
      });
      root.querySelectorAll("[data-purchase-order-urge]").forEach(button => {
        ctx.listen(button, "click", () => ctx.openProcurementTaskModal({
          mode: "new",
          orderId: button.dataset.purchaseOrderUrge,
          stepId: "order",
        }));
      });
      root.querySelectorAll("[data-purchase-order-urges]").forEach(button => {
        ctx.listen(button, "click", () => ctx.openPurchaseOrderTaskScope(button.dataset.purchaseOrderUrges));
      });
    };
}
