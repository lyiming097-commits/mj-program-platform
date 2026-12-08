// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.purchaseOrderOperationStatus = function purchaseOrderOperationStatus(state) {
      if (state.exception) return { label: "异常待协调", className: "warn" };
      if (state.priceConfirmed && state.poGenerated && state.sentSupplier && state.supplierConfirmed) {
        return { label: "下单确认完成", className: "done" };
      }
      if (state.priceConfirmed && state.poGenerated && state.sentSupplier) {
        return { label: "已发送待确认", className: "running" };
      }
      if (state.priceConfirmed || state.poGenerated || state.sentSupplier || state.supplierConfirmed) {
        return { label: "下单处理中", className: "running" };
      }
      return { label: "待下单", className: "" };
    };

ctx.purchaseOrderLineAmount = function purchaseOrderLineAmount(line) {
      const quantity = ctx.parsePaymentAmount(line.quantity);
      const price = ctx.parsePaymentAmount(line.unitPrice);
      if (quantity && price) return quantity * price;
      return ctx.parsePaymentAmount(line.amount);
    };

ctx.purchaseOrderPriceValue = function purchaseOrderPriceValue(value) {
      const amount = ctx.parsePaymentAmount(value);
      return amount ? amount : "";
    };

ctx.purchaseOrderQuantityValue = function purchaseOrderQuantityValue(value) {
      const amount = ctx.parsePaymentAmount(value);
      return amount ? amount : "";
    };

ctx.renderArrivalCountdown = function renderArrivalCountdown(value) {
      const dateText = ctx.dateInputValue(value);
      if (!dateText) return "未设置到货时间";
      const target = new Date(`${dateText}T00:00:00`);
      const today = new Date(`${ctx.currentDateISO()}T00:00:00`);
      const diff = Math.ceil((target - today) / 86400000);
      if (!Number.isFinite(diff)) return "未设置到货时间";
      if (diff > 0) return `距离要求到货 ${diff} 天`;
      if (diff === 0) return "今天要求到货";
      return `已逾期 ${Math.abs(diff)} 天`;
    };

ctx.purchaseOrderArrivalSummary = function purchaseOrderArrivalSummary(line) {
      const total = ctx.parsePaymentAmount(line.quantity);
      const completed = ctx.parsePaymentAmount(line.completedQty || line.arrivalQty);
      if (!total || !completed) return "未登记到货";
      const remaining = Math.max(0, total - completed);
      return remaining ? `已到 ${completed}${line.unit || ""}，剩余 ${remaining}${line.unit || ""}` : "到货完成";
    };

ctx.purchaseOrderStateLabel = function purchaseOrderStateLabel(state) {
      if (state.exception) return "异常待协调";
      if (state.supplierConfirmed) return "供应商已确认";
      if (state.sentSupplier) return "已发供应商";
      if (state.poGenerated) return "采购单已生成";
      if (state.priceConfirmed) return "价格已确认";
      return "待下单";
    };

ctx.purchaseOrderItemCountSummary = function purchaseOrderItemCountSummary(lines) {
      const total = lines.reduce((sum, line) => sum + ctx.parsePaymentAmount(line.quantity), 0);
      const units = [...new Set(lines.map(line => line.unit || ctx.quantityUnitFromText(line.quantity)).filter(Boolean))];
      const unitText = units.length === 1 ? units[0] : units.length > 1 ? "多单位" : "件";
      return total ? `${lines.length} 类物料 · ${total} ${unitText}` : `${lines.length} 行明细`;
    };

ctx.purchaseOrderLineFieldValue = function purchaseOrderLineFieldValue(row, field) {
      return ctx.purchaseOrderLineField(row, field)?.value.trim() || "";
    };

ctx.purchaseOrderLineField = function purchaseOrderLineField(row, field) {
      if (!row) return null;
      return [...row.querySelectorAll("[data-purchase-line-field]")]
        .find(input => String(input.dataset.purchaseLineField || "").split("|")[2] === field) || null;
    };

ctx.commitPurchaseOrderDraft = function commitPurchaseOrderDraft(orderId, root = ctx.detailBody, options = {}) {
      const order = ctx.orders.find(item => item.id === orderId);
      if (!order) return false;
      const { lines, invalidInput, invalidMessage } = ctx.collectPurchaseOrderLineDrafts(order, root, options);
      if (invalidInput) {
        ctx.showToast(invalidMessage || "请补充采购明细后再保存。");
        invalidInput.focus();
        return false;
      }
      const header = ctx.purchaseOrderHeaderFields(orderId, root);
      if (Object.prototype.hasOwnProperty.call(header, "buyer")) {
        order.buyer = header.buyer || "";
        order.owner = order.buyer || "采购任务池";
        order.assignmentStatus = order.buyer ? "已指定采购员" : "待主管分配";
        order.taskPool = !order.buyer;
      }
      if (Object.prototype.hasOwnProperty.call(header, "due")) {
        order.due = header.due || order.due;
      }
      order.lines = lines;
      const firstSupplier = lines.find(line => line.supplier)?.supplier || "";
      if (Object.prototype.hasOwnProperty.call(header, "supplier") || firstSupplier) {
        order.supplier = header.supplier || firstSupplier || order.supplier || "待定供应商";
        order.supplierShort = order.supplier;
      }
      order.purchaseOrderNo = ctx.purchaseOrderNo(order);
      ctx.ensurePurchaseOrderOperation(order);
      order.items = ctx.purchaseOrderItemsSummary(lines);
      order.itemCount = ctx.purchaseOrderItemCountSummary(lines);
      const total = ctx.purchaseOrderOperationTotal(lines);
      order.amount = total ? ctx.formatPaymentAmount(total) : "待确认";
      if (options.record) {
        order.purchaseOrderOperationRecords.unshift({
          time: ctx.currentTimeText(),
          by: ctx.currentActorName(),
          text: "采购订单明细已保存，包含产品、供应商、数量、单价、到货时间和状态信息。",
        });
        order.activity.unshift(["刚刚", "采购订单明细已保存", `${ctx.currentActorName()} 更新了采购下单操作窗口中的订单明细。`]);
      }
      if (options.render !== false) ctx.refreshAfterOperationChange();
      return true;
    };

ctx.refreshAfterOperationChange = function refreshAfterOperationChange() {
      ctx.renderDetail();
      if (ctx.activeModule === "supplier") ctx.renderSupplierRelationView();
      if (ctx.nodeOperationModal.classList.contains("show") && ctx.nodeOperationState.orderId) {
        ctx.renderNodeOperationModalBody();
      }
    };

ctx.purchaseOrderItemsSummary = function purchaseOrderItemsSummary(lines) {
      return lines.map(line => line.name || line.productName).filter(Boolean).join("、") || "采购明细待补充";
    };

ctx.setOrderLineStatus = function setOrderLineStatus(order, index, status) {
      if (!Array.isArray(order.lines) || !order.lines[index]) return;
      if (Array.isArray(order.lines[index])) {
        order.lines[index][3] = status;
      } else if (typeof order.lines[index] === "object") {
        order.lines[index].status = status;
      }
    };

ctx.applyOrderStageAdvance = function applyOrderStageAdvance(order, options = {}) {
      const stepInfo = ctx.nextProcessStep(order);
      if (!stepInfo) {
        ctx.showToast(`${order.id} 已经完成当前采购流程。`);
        ctx.selectOrder(order.id);
        return false;
      }
      const previousLabel = order.stageLabel || stepInfo.current.name;
      const nextStage = stepInfo.next.id === "archive" ? "done" : stepInfo.next.id;
      order.stage = nextStage;
      order.stageLabel = nextStage === "done" ? "已完成" : (ctx.stageById[nextStage]?.label || stepInfo.next.name);
      order.progress = ctx.orderProgressForStage(nextStage, order.progress);
      order.tone = nextStage === "done" ? "done" : nextStage === "request" || nextStage === "quote" ? "waiting" : "progress";
      order.action = ctx.orderActionLabel(nextStage);
      ctx.purchaseOrderOperationOpenId = "";
      ctx.selectedNodeId = ctx.currentProcurementNode(order).id;
      const source = options.auto ? "自动节点推进" : options.manual ? "手工节点推进" : "推进采购流程";
      const reasonText = options.reason ? `${options.reason}，` : "";
      order.activity.unshift(["刚刚", source, `${reasonText}已将订单从“${previousLabel}”推进至“${order.stageLabel}”。`]);
      if (options.selectStage && ctx.selectedStage === stepInfo.current.id) ctx.selectedStage = nextStage;
      ctx.showToast(`${order.id} 已${options.auto ? "自动" : options.manual ? "手工" : ""}推进至“${order.stageLabel}”。`);
      return true;
    };

ctx.nodeWarehouseValue = function nodeWarehouseValue(root, field) {
      return root.querySelector(`[data-node-warehouse-field="${field}"]`)?.value.trim() || "";
    };

ctx.renderBreadcrumbTrail = function renderBreadcrumbTrail() {
      if (!ctx.breadcrumbTrail) return;
      const labels = { bom: "BOM清单", demand_pool: "采购需求来源池",
        inventory: "合并库存", tech_review: "技术评估", production: "生产任务",
        payment: "付款管理", invoice: "进项发票管理", expense: "采购辅助费用", supplier: "供应商往来",
        task: "任务系统", settings: "设置" };
      ctx.breadcrumbTrail.textContent = labels[ctx.activeModule] || "订单管理";
    };

ctx.normalizedMaterialAttribute = function normalizedMaterialAttribute(value, name = "") {
      const text = `${value || ""} ${name || ""}`;
      if (/委外|外协|喷塑|电镀|表面处理/.test(text)) return "委外";
      if (/自制|内产|生产/.test(text)) return "内产";
      if (/库存/.test(text)) return "库存件";
      return "外采";
    };

ctx.inventoryProfileFor = function inventoryProfileFor(order, line, index, demandQty) {
      const catalog = ctx.materialInventoryCatalog[line?.code || line?.productCode || ""];
      if (catalog) {
        const stockA = ctx.roundMaterialQty(catalog.stockA || 0);
        const stockB = ctx.roundMaterialQty(catalog.stockB || 0);
        const occupied = ctx.roundMaterialQty(catalog.occupied || 0);
        const pendingInspection = ctx.roundMaterialQty(catalog.pendingInspection || 0);
        const available = ctx.roundMaterialQty(Math.max(0, stockA + stockB - occupied - pendingInspection));
        const shortage = ctx.roundMaterialQty(Math.max(0, Number(demandQty || 0) - available));
        return { stockA, stockB, occupied, pendingInspection, available, shortage };
      }
      const seed = ctx.parsePaymentAmount(order.id) + index * 17 + Math.round(ctx.parsePaymentAmount(order.amount) / 1000);
      const stockA = Math.max(0, Math.floor(demandQty * ((seed % 4) / 6)));
      const stockB = Math.max(0, Math.floor(demandQty * (((seed + 2) % 5) / 8)));
      const occupied = Math.max(0, Math.floor((stockA + stockB) * ((seed % 3) / 10)));
      const pendingInspection = ["arrival", "inspect", "warehouse"].includes(order.stage)
        ? Math.max(0, Math.floor(demandQty * .18))
        : 0;
      const available = Math.max(0, stockA + stockB - occupied - pendingInspection);
      const shortage = Math.max(0, demandQty - available);
      return { stockA, stockB, occupied, pendingInspection, available, shortage };
    };

ctx.materialAttributeFor = function materialAttributeFor(order, line, index) {
      if (line?.materialAttribute) return ctx.normalizedMaterialAttribute(line.materialAttribute, line.name);
      const status = String(line.status || "");
      const type = String(order.type || "");
      if (type.includes("外协") || /加工|表面处理|折弯|开孔|焊接/.test(line.name || "")) return "委外";
      if (/装配|生产|车间|内产|自制|半成品/.test(order.name || "") || status.includes("生产")) return "内产";
      if (/库存|已入库|已完成/.test(status)) return "库存件";
      return "外采";
    };

ctx.materialCodeFrom = function materialCodeFrom(order, line, index) {
      if (line?.productCode) return line.productCode;
      const typePrefix = order.type?.includes("外协")
        ? "WX"
        : order.type?.includes("原材料")
          ? "YL"
          : order.type?.includes("办公")
            ? "HC"
            : "WL";
      const base = String(order.id || "MJ-CG").replace(/[^\d]/g, "").slice(-4) || "0000";
      return `${typePrefix}-${base}-${String(index + 1).padStart(3, "0")}`;
    };

ctx.nodeModulePermission = function nodeModulePermission(editMode) {
      return editMode
        ? `<span class="node-operation-permission">当前角色可编辑</span>`
        : `<span class="node-operation-permission readonly">当前角色仅可查看</span>`;
    };

ctx.nodeModuleCard = function nodeModuleCard(style, key, title, description, meta, body) {
      const config = {
        payment: {
          card: "payment-card",
          head: "payment-card-head",
          title: "payment-card-title",
          collapse: "payment-collapse",
          meta: "payment-card-meta",
          body: "payment-card-body",
        },
        invoice: {
          card: "purchase-invoice-card",
          head: "purchase-invoice-card-head",
          title: "purchase-invoice-card-title",
          collapse: "purchase-invoice-collapse",
          meta: "purchase-invoice-card-meta",
          body: "purchase-invoice-card-body",
        },
        expense: {
          card: "purchase-expense-card",
          head: "purchase-expense-card-head",
          title: "purchase-expense-card-title",
          collapse: "purchase-expense-collapse",
          meta: "purchase-expense-card-meta",
          body: "purchase-expense-card-body",
        },
      }[style] || {};
      return `
        <section class="${config.card}" data-node-module-card="${ctx.escapeHtml(key)}">
          <div class="${config.head}">
            <div class="${config.title}">
              <button class="${config.collapse}" type="button" data-node-module-collapse="${ctx.escapeHtml(key)}" aria-expanded="true" aria-label="${ctx.escapeHtml(title)}，展开或折叠" title="展开或折叠">−</button>
              <div>
                <h3>${ctx.escapeHtml(title)}</h3>
                <p>${ctx.escapeHtml(description)}</p>
              </div>
            </div>
            <span class="${config.meta}">${ctx.escapeHtml(meta || "")}</span>
          </div>
          <div class="${config.body}" data-node-module-card-body>
            ${body}
          </div>
        </section>
      `;
    };

ctx.purchaseOrderProductNames = function purchaseOrderProductNames() {
      return [...new Set([
        ...ctx.purchaseOrderHistory.map(item => item.name),
        ...ctx.accountScopedOrders().flatMap(order => (order.lines || []).map((line, index) => ctx.normalizePurchaseOrderLine(order, line, index).name)),
      ].filter(Boolean))];
    };

ctx.collectPurchaseOrderLineDrafts = function collectPurchaseOrderLineDrafts(order, root, options = {}) {
      const rows = ctx.purchaseOrderRowsForRoot(order.id, root);
      const lines = [];
      let invalidInput = null;
      let invalidMessage = "";
      rows.forEach((row, rowIndex) => {
        const fields = {};
        row.querySelectorAll("[data-purchase-line-field]").forEach(input => {
          const [targetOrderId, , field] = String(input.dataset.purchaseLineField || "").split("|");
          if (targetOrderId === order.id && field) fields[field] = input.value.trim();
        });
        const hasAnyValue = Object.values(fields).some(Boolean);
        if (!hasAnyValue) return;
        if (options.validate && !fields.name) {
          invalidInput = invalidInput || ctx.purchaseOrderLineField(row, "name");
          invalidMessage = "请填写采购内容名称。";
          return;
        }
        const unit = fields.unit || ctx.quantityUnitFromText(fields.quantity) || "件";
        const quantityValue = ctx.parsePaymentAmount(fields.quantity);
        const priceValue = ctx.parsePaymentAmount(fields.unitPrice);
        const amount = quantityValue && priceValue ? quantityValue * priceValue : ctx.parsePaymentAmount(fields.amount);
        const quantityText = fields.quantity
          ? String(fields.quantity).includes(unit) ? fields.quantity : `${fields.quantity} ${unit}`.trim()
          : "";
        const unitPriceText = priceValue
          ? `${ctx.formatPaymentAmount(priceValue)}/${unit}`
          : fields.unitPrice || "";
        const previous = Array.isArray(order.lines) ? order.lines[rowIndex] : null;
        const previousObject = previous && !Array.isArray(previous) && typeof previous === "object" ? previous : {};
        const status = fields.status || previousObject.status || "待下单";
        lines.push({
          id: previousObject.id || `${order.id}-line-${lines.length + 1}`,
          name: fields.name || `采购明细 ${lines.length + 1}`,
          productName: fields.name || `采购明细 ${lines.length + 1}`,
          brand: fields.brand || "",
          model: fields.model || "",
          supplier: fields.supplier || "",
          supplierContact: fields.supplierContact || "",
          quantity: quantityText,
          unit,
          unitPrice: unitPriceText,
          price: priceValue || "",
          amount: amount || "",
          status,
          arrivalDate: fields.arrivalDate || order.due || "",
          requiredDate: fields.arrivalDate || order.due || "",
          actualArrivalAt: fields.actualArrivalAt || "",
          completedQty: fields.completedQty || "",
          arrivalQty: fields.completedQty || "",
          note: fields.note || "",
        });
      });
      return { lines, invalidInput, invalidMessage };
    };

ctx.purchaseOrderHeaderFields = function purchaseOrderHeaderFields(orderId, root) {
      const fields = {};
      root.querySelectorAll("[data-purchase-order-field]").forEach(input => {
        const [targetOrderId, field] = String(input.dataset.purchaseOrderField || "").split("|");
        if (targetOrderId === orderId && field) fields[field] = input.value.trim();
      });
      return fields;
    };

ctx.nextProcessStep = function nextProcessStep(order) {
      const index = ctx.processStepIndexForStage(order.stage);
      if (order.stage === "done" || index === -1 || index >= ctx.processSteps.length - 1) {
        return null;
      }
      return {
        index,
        current: ctx.processSteps[index],
        next: ctx.processSteps[index + 1],
      };
    };

ctx.orderProgressForStage = function orderProgressForStage(stage, currentProgress = 0) {
      const progressMap = {
        request: 12,
        quote: 22,
        order: 34,
        placed: 45,
        arrival: 58,
        inspect: 58,
        warehouse: 70,
        payment: 80,
        invoice: 88,
        expense: 94,
        done: 100,
      };
      return Math.max(currentProgress || 0, progressMap[stage] || Math.min(100, (currentProgress || 0) + 13));
    };

ctx.orderActionLabel = function orderActionLabel(stage) {
      return {
        request: "去询价",
        quote: "查看比价",
        order: "制作合同",
        placed: "订单审批",
        arrival: "到货检验",
        inspect: "到货检验",
        warehouse: "采购入库",
        payment: "去付款",
        invoice: "登记发票",
        expense: "登记辅费",
        done: "查看归档",
      }[stage] || "查看节点";
    };

ctx.purchaseOrderRowsForRoot = function purchaseOrderRowsForRoot(orderId, root) {
      return [...root.querySelectorAll("[data-purchase-line-row]")]
        .filter(row => String(row.dataset.purchaseLineRow || "").split("|")[0] === orderId);
    };

ctx.processStepIndexForStage = function processStepIndexForStage(stage) {
      return ctx.processSteps.findIndex(step => {
        if (step.id === stage) return true;
        const node = ctx.procurementNodes.find(item => item.id === step.nodeId);
        return Boolean(node?.stageIds?.includes(stage));
      });
    };
}
