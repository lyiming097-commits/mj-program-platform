// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.renderNodeOperationExtra = function renderNodeOperationExtra(order, node) {
      if (node.id === "bom" && Array.isArray(order.quoteComparisons) && order.quoteComparisons.length) {
        return `
          <div class="node-operation-table-wrap">
            <table class="node-operation-table">
              <thead><tr><th>供应商</th><th>报价</th><th>交期</th><th>结论</th></tr></thead>
              <tbody>${order.quoteComparisons.map(item => `
                <tr>
                  <td>${ctx.escapeHtml(item.supplier || "")}</td>
                  <td>${ctx.escapeHtml(item.amount || "")}</td>
                  <td>${ctx.escapeHtml(item.delivery || "")}</td>
                  <td>${ctx.escapeHtml(item.result || item.note || "")}</td>
                </tr>
              `).join("")}</tbody>
            </table>
          </div>
        `;
      }
      if (node.id === "order" && Array.isArray(order.lines) && order.lines.length) {
        return `
          <div class="node-operation-table-wrap">
            <table class="node-operation-table">
              <thead><tr><th>采购明细</th><th>数量</th><th>含税单价</th><th>当前状态</th></tr></thead>
              <tbody>${order.lines.map((line, index) => {
                const normalized = ctx.normalizePurchaseOrderLine(order, line, index);
                return `
                  <tr>
                    <td>${ctx.escapeHtml(normalized.name)}</td>
                    <td>${ctx.escapeHtml(normalized.quantity || "待填写")}</td>
                    <td>${ctx.escapeHtml(normalized.unitPrice || "待确认")}</td>
                    <td>${ctx.escapeHtml(normalized.status || "待下单")}</td>
                  </tr>
                `;
              }).join("")}</tbody>
            </table>
          </div>
        `;
      }
      if (node.id === "invoice" && (order.invoiceEntries || []).length) {
        return `
          <div class="node-operation-table-wrap">
            <table class="node-operation-table">
              <thead><tr><th>发票号码</th><th>匹配金额</th><th>登记人</th><th>时间</th></tr></thead>
              <tbody>${order.invoiceEntries.map(entry => `
                <tr>
                  <td>${ctx.escapeHtml(entry.invoiceNo || entry.invoiceId || "")}</td>
                  <td>${ctx.escapeHtml(ctx.formatPaymentAmount(entry.amount || 0))}</td>
                  <td>${ctx.escapeHtml(entry.by || "")}</td>
                  <td>${ctx.escapeHtml(entry.time || "")}</td>
                </tr>
              `).join("")}</tbody>
            </table>
          </div>
        `;
      }
      if (node.id === "expense" && ctx.purchaseExpenseEntriesOf(order).length) {
        return `
          <div class="node-operation-table-wrap">
            <table class="node-operation-table">
              <thead><tr><th>费用类型</th><th>金额</th><th>登记人</th><th>说明</th></tr></thead>
              <tbody>${ctx.purchaseExpenseEntriesOf(order).map(entry => `
                <tr>
                  <td>${ctx.escapeHtml(entry.category || "")}</td>
                  <td>${ctx.escapeHtml(ctx.formatPaymentAmount(entry.amount || 0))}</td>
                  <td>${ctx.escapeHtml(entry.createdBy || "")}</td>
                  <td>${ctx.escapeHtml(entry.note || "")}</td>
                </tr>
              `).join("")}</tbody>
            </table>
          </div>
        `;
      }
      return `<div class="node-note">该节点暂无额外明细表，以上操作项为当前节点需要查看和处理的主要内容。</div>`;
    };

ctx.updatePurchaseOrderLinePreview = function updatePurchaseOrderLinePreview(row) {
      if (!row) return;
      const qty = ctx.parsePaymentAmount(ctx.purchaseOrderLineFieldValue(row, "quantity"));
      const price = ctx.parsePaymentAmount(ctx.purchaseOrderLineFieldValue(row, "unitPrice"));
      const amount = qty && price ? qty * price : 0;
      const [, indexText] = String(row.dataset.purchaseLineRow || "").split("|");
      const amountCell = row.querySelector(`[data-purchase-line-amount="${indexText}"]`);
      if (amountCell) amountCell.textContent = amount ? ctx.formatPaymentAmount(amount) : "待确认";
      const panel = row.closest(".purchase-order-operation-panel");
      if (!panel) return;
      const rows = [...panel.querySelectorAll("[data-purchase-line-row]")];
      let total = 0;
      let quantityTotal = 0;
      rows.forEach(item => {
        const rowQty = ctx.parsePaymentAmount(ctx.purchaseOrderLineFieldValue(item, "quantity"));
        const rowPrice = ctx.parsePaymentAmount(ctx.purchaseOrderLineFieldValue(item, "unitPrice"));
        total += rowQty && rowPrice ? rowQty * rowPrice : 0;
        quantityTotal += rowQty || 0;
      });
      const units = [...new Set(rows.map(item => ctx.purchaseOrderLineFieldValue(item, "unit")).filter(Boolean))];
      const unitText = units.length === 1 ? units[0] : units.length > 1 ? "多单位" : "件";
      const orderId = String(row.dataset.purchaseLineRow || "").split("|")[0];
      const totalEl = panel.querySelector(`[data-purchase-order-total="${orderId}"]`);
      const summaryEl = panel.querySelector(`[data-purchase-order-line-summary="${orderId}"]`);
      if (totalEl) totalEl.textContent = total ? ctx.formatPaymentAmount(total) : "待确认";
      if (summaryEl) summaryEl.textContent = quantityTotal ? `${rows.length} 类物料 · ${quantityTotal} ${unitText}` : `${rows.length} 行明细`;
    };

ctx.savePurchaseOrderDraft = function savePurchaseOrderDraft(orderId, root = ctx.detailBody) {
      const order = ctx.orders.find(item => item.id === orderId);
      if (!order) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      if (ctx.guardAccountOperation("purchase-order-save", () => ctx.savePurchaseOrderDraft(orderId, root))) return;
      if (!ctx.commitPurchaseOrderDraft(orderId, root, { validate: true, record: true })) return;
      ctx.showToast("采购订单明细已保存。");
    };

ctx.addPurchaseOrderLine = function addPurchaseOrderLine(orderId, root = ctx.detailBody) {
      const order = ctx.orders.find(item => item.id === orderId);
      if (!order) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      if (ctx.guardAccountOperation("purchase-order-save", () => ctx.addPurchaseOrderLine(orderId, root))) return;
      ctx.commitPurchaseOrderDraft(orderId, root, { validate: false, render: false });
      order.lines = Array.isArray(order.lines) ? order.lines : [];
      order.lines.push({
        id: `${order.id}-line-${order.lines.length + 1}`,
        name: "",
        productName: "",
        brand: "",
        model: "",
        supplier: order.supplier === "待定供应商" ? "" : order.supplier || "",
        supplierContact: "",
        quantity: "",
        unit: "件",
        unitPrice: "",
        amount: "",
        status: "待下单",
        arrivalDate: order.due || ctx.currentDateISO(),
        note: "",
      });
      ctx.ensurePurchaseOrderOperation(order);
      ctx.refreshAfterOperationChange();
      ctx.showToast("已新增一条采购产品明细。");
    };

ctx.removePurchaseOrderLine = function removePurchaseOrderLine(payload, root = ctx.detailBody) {
      const [orderId, indexText] = String(payload || "").split("|");
      const order = ctx.orders.find(item => item.id === orderId);
      const index = Number(indexText);
      if (!order || !Number.isInteger(index)) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      if (ctx.guardAccountOperation("purchase-order-save", () => ctx.removePurchaseOrderLine(payload, root))) return;
      ctx.commitPurchaseOrderDraft(orderId, root, { validate: false, render: false });
      order.lines = Array.isArray(order.lines) ? order.lines : [];
      order.lines.splice(index, 1);
      if (Array.isArray(order.purchaseOrderOperation)) order.purchaseOrderOperation.splice(index, 1);
      ctx.ensurePurchaseOrderOperation(order);
      order.items = ctx.purchaseOrderItemsSummary(order.lines.map((line, lineIndex) => ctx.purchaseOrderLineObject(order, line, lineIndex)));
      order.itemCount = ctx.purchaseOrderItemCountSummary(order.lines.map((line, lineIndex) => ctx.purchaseOrderLineObject(order, line, lineIndex)));
      order.amount = ctx.purchaseOrderOperationTotal(order.lines.map((line, lineIndex) => ctx.purchaseOrderLineObject(order, line, lineIndex)))
        ? ctx.formatPaymentAmount(ctx.purchaseOrderOperationTotal(order.lines.map((line, lineIndex) => ctx.purchaseOrderLineObject(order, line, lineIndex))))
        : "待确认";
      ctx.refreshAfterOperationChange();
      ctx.showToast("已删除该采购产品明细。");
    };

ctx.handlePurchaseOrderLineAction = function handlePurchaseOrderLineAction(payload, root = ctx.detailBody) {
      const [orderId, indexText, action] = String(payload || "").split("|");
      const order = ctx.orders.find(item => item.id === orderId);
      const index = Number(indexText);
      if (!order || !Number.isInteger(index)) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      if (ctx.guardAccountOperation("purchase-order-save", () => ctx.handlePurchaseOrderLineAction(payload, root))) return;
      if (!ctx.commitPurchaseOrderDraft(orderId, root, { validate: true, render: false })) return;
      const state = ctx.ensurePurchaseOrderOperation(order)[index];
      if (!state || !Object.prototype.hasOwnProperty.call(state, action)) return;
      ctx.updatePurchaseOrderAction(payload, !state[action]);
    };

ctx.updatePurchaseOrderAction = function updatePurchaseOrderAction(payload, checked) {
      const [orderId, indexText, action] = String(payload || "").split("|");
      const order = ctx.orders.find(item => item.id === orderId);
      const index = Number(indexText);
      if (!order || !Number.isInteger(index)) return;
      const states = ctx.ensurePurchaseOrderOperation(order);
      const state = states[index];
      if (!state || !Object.prototype.hasOwnProperty.call(state, action)) return;
      state[action] = checked;
      if (checked) {
        if (action === "poGenerated") state.priceConfirmed = true;
        if (action === "sentSupplier") {
          state.priceConfirmed = true;
          state.poGenerated = true;
        }
        if (action === "supplierConfirmed") {
          state.priceConfirmed = true;
          state.poGenerated = true;
          state.sentSupplier = true;
        }
      } else {
        if (action === "priceConfirmed") {
          state.poGenerated = false;
          state.sentSupplier = false;
          state.supplierConfirmed = false;
        }
        if (action === "poGenerated") {
          state.sentSupplier = false;
          state.supplierConfirmed = false;
        }
        if (action === "sentSupplier") state.supplierConfirmed = false;
      }
      ctx.setOrderLineStatus(order, index, ctx.purchaseOrderStateLabel(state));
      const normalized = ctx.normalizePurchaseOrderLine(order, order.lines?.[index], index);
      order.purchaseOrderOperationRecords.unshift({
        time: ctx.currentTimeText(),
        by: ctx.currentActorName(),
        text: `${normalized.name}：${ctx.purchaseOrderOperationActions.find(item => item.key === action)?.label || action}${checked ? "已勾选" : "已取消"}。`,
      });
      ctx.refreshAfterOperationChange();
    };

ctx.savePurchaseOrderRecord = function savePurchaseOrderRecord(orderId, root = ctx.detailBody) {
      const order = ctx.orders.find(item => item.id === orderId);
      if (!order) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      if (ctx.guardAccountOperation("purchase-record-save", () => ctx.savePurchaseOrderRecord(orderId, root))) return;
      ctx.commitPurchaseOrderDraft(orderId, root, { validate: false, render: false });
      ctx.ensurePurchaseOrderOperation(order);
      const textarea = root.querySelector(`[data-purchase-order-note="${orderId}"]`);
      const text = textarea?.value.trim() || "";
      if (!text) {
        ctx.showToast("请先填写下单操作记录。");
        textarea?.focus();
        return;
      }
      order.purchaseOrderOperationRecords.unshift({
        time: ctx.currentTimeText(),
        by: ctx.currentActorName(),
        text,
      });
      order.activity.unshift(["刚刚", "采购下单操作", text]);
      ctx.refreshAfterOperationChange();
      ctx.showToast("下单操作记录已保存。");
    };

ctx.completePurchaseOrderOperation = function completePurchaseOrderOperation(orderId, root = ctx.detailBody) {
      const order = ctx.orders.find(item => item.id === orderId);
      if (!order) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      if (ctx.guardAccountOperation("purchase-order-complete", () => ctx.completePurchaseOrderOperation(orderId, root))) return;
      if (!ctx.commitPurchaseOrderDraft(orderId, root, { validate: true, render: false })) return;
      const states = ctx.ensurePurchaseOrderOperation(order);
      const ready = states.length && states.every(state => state.exception || (state.poGenerated && state.sentSupplier));
      if (!ready) {
        ctx.showToast("请先完成每条明细的“生成采购单”和“发送供应商”，异常行请勾选异常协调。");
        return;
      }
      states.forEach((state, index) => {
        if (!state.exception) {
          state.priceConfirmed = true;
          state.poGenerated = true;
          state.sentSupplier = true;
        }
        ctx.setOrderLineStatus(order, index, state.exception ? "异常待协调" : "已下单");
      });
      order.purchaseOrderOperationRecords.unshift({
        time: ctx.currentTimeText(),
        by: ctx.currentActorName(),
        text: "正式采购订单已生成并发送供应商，采购任务进入已下单跟进。",
      });
      order.activity.unshift(["刚刚", "采购订单已下达", "正式采购订单已生成并发送供应商，进入已下单跟进。"]);
      ctx.applyOrderStageAdvance(order, {
        auto: true,
        reason: "识别到全部采购明细已生成采购单并发送供应商",
        selectStage: true,
      });
      ctx.render();
      ctx.selectOrder(order.id);
      if (ctx.nodeOperationModal.classList.contains("show") && ctx.nodeOperationState.orderId === order.id) {
        ctx.renderNodeOperationModalBody();
      }
    };

ctx.saveNodeWarehouseOperation = function saveNodeWarehouseOperation(orderId, root = ctx.nodeOperationModalBody) {
      const order = ctx.orders.find(item => item.id === orderId);
      if (!order) return;
      if (!ctx.ensureOrderWritable(order, "该采购单")) return;
      if (ctx.guardAccountOperation("warehouse-save", () => ctx.saveNodeWarehouseOperation(orderId, root))) return;
      const inboundQty = ctx.nodeWarehouseValue(root, "inboundQty");
      const arrivalQty = ctx.nodeWarehouseValue(root, "arrivalQty");
      const inspectionResult = ctx.nodeWarehouseValue(root, "inspectionResult");
      const inboundNo = ctx.nodeWarehouseValue(root, "inboundNo") || `RK-${order.id.slice(-6)}`;
      order.warehouseOperation = {
        logisticsNo: ctx.nodeWarehouseValue(root, "logisticsNo"),
        arrivalDate: ctx.nodeWarehouseValue(root, "arrivalDate"),
        arrivalQty,
        arrivalNote: ctx.nodeWarehouseValue(root, "arrivalNote"),
        inspectionResult,
        inspector: ctx.nodeWarehouseValue(root, "inspector"),
        inspectionNote: ctx.nodeWarehouseValue(root, "inspectionNote"),
        inboundNo,
        location: ctx.nodeWarehouseValue(root, "location"),
        inboundQty,
        inboundNote: ctx.nodeWarehouseValue(root, "inboundNote"),
        completedQty: inboundQty || arrivalQty,
        inboundStatus: inboundQty ? "已登记入库" : "待入库",
        arrivalStatus: arrivalQty ? "已登记到货" : "待到货",
      };
      order.warehouseRecords = Array.isArray(order.warehouseRecords) ? order.warehouseRecords : [];
      order.warehouseRecords.unshift({
        time: ctx.currentTimeText(),
        by: ctx.currentActorName(),
        inboundNo,
        logisticsNo: order.warehouseOperation.logisticsNo,
        status: inboundQty ? "入库已登记" : "到货已登记",
        note: order.warehouseOperation.inboundNote || order.warehouseOperation.inspectionNote || order.warehouseOperation.arrivalNote || "到货入库信息已保存。",
      });
      order.activity.unshift(["刚刚", "到货入库信息已保存", `${ctx.currentActorName()} 更新了 ${inboundNo} 的到货、验收和入库记录。`]);
      ctx.refreshAfterOperationChange();
      ctx.showToast("当前采购单的到货入库记录已保存。");
    };

ctx.currentProcurementNode = function currentProcurementNode(order) {
      return ctx.procurementNodes[ctx.currentProcurementNodeIndex(order)] || ctx.procurementNodes[0];
    };

ctx.selectOrder = function selectOrder(orderId, options = {}) {
      if (ctx.selectedOrderId !== orderId) ctx.activeDetailTab = "summary";
      ctx.selectedOrderId = orderId;
      const order = ctx.orders.find(item => item.id === orderId);
      if (order) ctx.selectedNodeId = ctx.currentProcurementNode(order).id;
      ctx.detailOpen = options.open !== false;
      ctx.renderDetail();
      ctx.renderBreadcrumbTrail();
    };

ctx.demandSourceTypeFor = function demandSourceTypeFor(orderOrDemandType, department = "") {
      const demandType = typeof orderOrDemandType === "string"
        ? orderOrDemandType
        : orderOrDemandType?.demandType || "";
      const dept = typeof orderOrDemandType === "string"
        ? department
        : orderOrDemandType?.requestDepartment || department || "";
      if (/销售任务单|销售订单/.test(demandType)) return "销售任务单";
      if (/备库|库存/.test(demandType)) return "备库需求";
      if (/研发/.test(demandType)) return "研发项目";
      if (/生产/.test(demandType) && /耗材|常备|补充/.test(demandType)) return "备库需求";
      if (/行政|办公|零星|耗材/.test(demandType) || dept) return "部门零星采购";
      return "采购需求";
    };

ctx.demandSourcePrefix = function demandSourcePrefix(sourceType) {
      if (sourceType === "销售任务单") return "ST";
      if (sourceType === "备库需求") return "BK";
      if (sourceType === "研发项目") return "RD";
      if (sourceType === "部门零星采购") return "LS";
      return "REQ";
    };

ctx.shiftDateISO = function shiftDateISO(value, dayOffset = 0) {
      const text = String(value || "").slice(0, 10);
      const match = text.match(/^(\d{4})-(\d{2})-(\d{2})$/);
      if (!match) return "";
      const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
      if (Number.isNaN(date.getTime())) return "";
      date.setDate(date.getDate() + Number(dayOffset || 0));
      const year = date.getFullYear();
      const month = String(date.getMonth() + 1).padStart(2, "0");
      const day = String(date.getDate()).padStart(2, "0");
      return `${year}-${month}-${day}`;
    };

ctx.orderFulfillmentSummary = function orderFulfillmentSummary(order) {
      const plan = ctx.orderMaterialPlan(order);
      const shortageLines = plan.filter(line => line.shortage > 0);
      const externalCount = plan.filter(line => line.attribute === "外采").length;
      const makeCount = plan.filter(line => line.attribute === "内产").length;
      const outsourceCount = plan.filter(line => line.attribute === "委外").length;
      const fulfilledCount = plan.filter(line => line.shortage <= 0).length;
      const kitRate = plan.length ? Math.round((fulfilledCount / plan.length) * 100) : 100;
      const riskLevel = order.stage === "done"
        ? "已关闭"
        : shortageLines.length >= 3
          ? "高风险"
          : shortageLines.length > 0
            ? "有缺料"
            : "已齐套";
      return {
        plan,
        shortageLines,
        externalCount,
        makeCount,
        outsourceCount,
        fulfilledCount,
        kitRate,
        riskLevel,
      };
    };

ctx.formatAmount = function formatAmount(value) {
      return String(value).replace("¥", "¥ ");
    };

ctx.purchaseOrderNo = function purchaseOrderNo(order) {
      return order.purchaseOrderNo || `PO-${String(order.id || "").replace(/^MJ-CG-/, "")}`;
    };

ctx.orderMaterialPlan = function orderMaterialPlan(order) {
      const lines = Array.isArray(order.lines) ? order.lines : [];
      const bomPlan = lines.flatMap((line, lineIndex) => {
        const normalized = ctx.normalizePurchaseOrderLine(order, line, lineIndex);
        const bom = ctx.bomForProductCode(normalized.productCode);
        if (!bom) return [];
        const productQty = ctx.parsePaymentAmount(normalized.quantity) || 1;
        return bom.materials.map((material, materialIndex) => {
          const [level, code, name, model, rawAttribute, unit, baseQty] = material;
          const demandQty = ctx.roundMaterialQty(Number(baseQty || 0) * productQty);
          const attribute = ctx.normalizedMaterialAttribute(rawAttribute, name);
          const materialLine = { ...normalized, code, productCode: normalized.productCode, name, materialAttribute: attribute };
          const inventory = ctx.inventoryProfileFor(order, materialLine, lineIndex * 100 + materialIndex, demandQty);
          const handling = inventory.shortage <= 0
            ? "库存占用"
            : attribute === "内产"
              ? "下发生产任务单"
              : attribute === "委外"
                ? "生成委外任务"
                : "制作采购合同";
          const kitStatus = inventory.shortage <= 0 ? "已满足" : `缺 ${inventory.shortage} ${unit}`;
          return {
            code,
            name,
            model,
            attribute,
            unit,
            demandQty,
            supplier: normalized.supplier,
            stockA: inventory.stockA,
            stockB: inventory.stockB,
            occupied: inventory.occupied,
            pendingInspection: inventory.pendingInspection,
            available: inventory.available,
            shortage: inventory.shortage,
            suggestedPurchaseQty: attribute === "内产" || attribute === "委外" ? 0 : inventory.shortage,
            handling,
            kitStatus,
            status: normalized.status,
            level,
            sourceProductCode: normalized.productCode,
            sourceProductName: normalized.name || bom.productName,
            sourceProductModel: normalized.model || bom.model,
            bomVersion: bom.version,
          };
        });
      });
      const fallbackPlan = lines
        .filter((line, index) => {
          const normalized = ctx.normalizePurchaseOrderLine(order, line, index);
          return !ctx.bomForProductCode(normalized.productCode);
        })
        .map((line, index) => {
        const normalized = ctx.normalizePurchaseOrderLine(order, line, index);
        const demandQty = Math.max(1, Math.ceil(ctx.parsePaymentAmount(normalized.quantity) || 1));
        const unit = normalized.unit || ctx.quantityUnitFromText(normalized.quantity) || "件";
        const attribute = ctx.materialAttributeFor(order, normalized, index);
        const code = ctx.materialCodeFrom(order, normalized, index);
        const inventory = ctx.inventoryProfileFor(order, { ...normalized, code }, index, demandQty);
        const handling = inventory.shortage <= 0
          ? "库存占用"
          : attribute === "内产"
            ? "下发生产任务单"
            : attribute === "委外"
              ? "生成委外任务"
              : "制作采购合同";
        const kitStatus = inventory.shortage <= 0 ? "已满足" : `缺 ${inventory.shortage} ${unit}`;
        return {
          code,
          name: normalized.name,
          attribute,
          unit,
          demandQty,
          supplier: normalized.supplier,
          stockA: inventory.stockA,
          stockB: inventory.stockB,
          occupied: inventory.occupied,
          pendingInspection: inventory.pendingInspection,
          available: inventory.available,
          shortage: inventory.shortage,
          suggestedPurchaseQty: attribute === "内产" || attribute === "委外" ? 0 : inventory.shortage,
          handling,
          kitStatus,
          status: normalized.status,
          sourceProductCode: normalized.productCode || "",
          sourceProductName: normalized.productCode ? normalized.name : "",
          bomVersion: ctx.bomForProductCode(normalized.productCode)?.version || "BOM待确认",
        };
      });
      return bomPlan.length ? [...bomPlan, ...fallbackPlan] : fallbackPlan;
    };

ctx.renderNodeWarehouseModule = function renderNodeWarehouseModule(order, node, state, options = {}) {
      const editMode = Boolean(options.editMode);
      const disabled = editMode ? "" : "disabled";
      const lines = ctx.purchaseInvoiceOrderLines(order);
      const saved = order.warehouseOperation || {};
      const totalQty = (order.lines || []).reduce((sum, line, index) => {
        const normalized = ctx.purchaseOrderLineObject(order, line, index);
        return sum + ctx.parsePaymentAmount(normalized.quantity);
      }, 0);
      const completedQty = Number(saved.completedQty || saved.inboundQty || 0);
      const inboundNo = saved.inboundNo || `RK-${order.id.slice(-6)}`;
      const location = saved.location || (order.warehouse === "余杭仓" ? "A-03-02" : order.warehouse === "临平仓" ? "B-02-08" : "待确认");
      const records = order.warehouseRecords || [];
      return `
        <div class="node-linked-module">
          <div class="payment-board">
            <div class="payment-card-toolbar">
              <div>
                <strong>到货入库管理 · ${ctx.escapeHtml(order.id)}</strong>
                <div class="payment-board-note">对应左侧“到货入库”模块，只显示并处理当前采购订单的到货、验收和入库信息。</div>
              </div>
              ${ctx.nodeModulePermission(editMode)}
            </div>
            <div class="payment-grid">
              ${ctx.nodeModuleCard("payment", "warehouse-arrival", "到货登记", "登记供应商发货、物流、实到数量和到货批次。", saved.arrivalStatus || (state === "done" ? "已到货" : "待登记"), `
                <div class="payment-form-grid">
                  <label class="payment-field"><label>供应商</label><input value="${ctx.escapeHtml(order.supplier || "")}" readonly></label>
                  <label class="payment-field"><label>物流单号</label><input value="${ctx.escapeHtml(saved.logisticsNo || "")}" data-node-warehouse-field="logisticsNo" placeholder="填写物流单号" ${disabled}></label>
                  <label class="payment-field"><label>到货日期</label><input type="date" value="${ctx.escapeHtml(ctx.dateInputValue(saved.arrivalDate || ctx.currentDateISO()))}" data-node-warehouse-field="arrivalDate" ${disabled}></label>
                  <label class="payment-field"><label>本次到货数量</label><input type="number" min="0" step="1" value="${ctx.escapeHtml(saved.arrivalQty || "")}" data-node-warehouse-field="arrivalQty" placeholder="${ctx.escapeHtml(totalQty || "填写数量")}" ${disabled}></label>
                  <label class="payment-field full"><label>到货说明</label><textarea data-node-warehouse-field="arrivalNote" placeholder="填写包装、物流、短缺或破损情况" ${disabled}>${ctx.escapeHtml(saved.arrivalNote || "")}</textarea></label>
                </div>
              `)}
              ${ctx.nodeModuleCard("payment", "warehouse-inspection", "验收操作", "核对数量、规格、外观、质量和异常处理。", saved.inspectionResult || "待验收", `
                <div class="payment-form-grid">
                  <label class="payment-field"><label>验收结果</label><select data-node-warehouse-field="inspectionResult" ${disabled}>
                    ${["待验收", "验收通过", "部分异常", "验收不通过"].map(item => `<option value="${ctx.escapeHtml(item)}" ${(saved.inspectionResult || "待验收") === item ? "selected" : ""}>${ctx.escapeHtml(item)}</option>`).join("")}
                  </select></label>
                  <label class="payment-field"><label>验收人</label><input value="${ctx.escapeHtml(saved.inspector || ctx.nodeOperationOwner(order, node))}" data-node-warehouse-field="inspector" ${disabled}></label>
                  <label class="payment-field full"><label>验收说明</label><textarea data-node-warehouse-field="inspectionNote" placeholder="填写规格、外观、质量、异常和处理意见" ${disabled}>${ctx.escapeHtml(saved.inspectionNote || "")}</textarea></label>
                </div>
              `)}
              ${ctx.nodeModuleCard("payment", "warehouse-inbound", "采购入库", "登记入库单号、仓库库位、入库数量和附件信息。", saved.inboundStatus || (state === "done" ? "已入库" : "待入库"), `
                <div class="payment-form-grid">
                  <label class="payment-field"><label>入库单号</label><input value="${ctx.escapeHtml(inboundNo)}" data-node-warehouse-field="inboundNo" ${disabled}></label>
                  <label class="payment-field"><label>入库仓库</label><input value="${ctx.escapeHtml(order.warehouse || "")}" readonly></label>
                  <label class="payment-field"><label>目标库位</label><input value="${ctx.escapeHtml(location)}" data-node-warehouse-field="location" placeholder="填写库位" ${disabled}></label>
                  <label class="payment-field"><label>本次入库数量</label><input type="number" min="0" step="1" value="${ctx.escapeHtml(saved.inboundQty || "")}" data-node-warehouse-field="inboundQty" placeholder="${ctx.escapeHtml(totalQty || "填写数量")}" ${disabled}></label>
                  <label class="payment-field full"><label>入库备注/附件</label><textarea data-node-warehouse-field="inboundNote" placeholder="填写入库附件、批次、库位或异常说明" ${disabled}>${ctx.escapeHtml(saved.inboundNote || "")}</textarea></label>
                </div>
                <div class="payment-action-row">
                  <button class="primary" type="button" data-node-warehouse-save="${ctx.escapeHtml(order.id)}" ${disabled}>保存到货入库记录</button>
                </div>
              `)}
            </div>
            ${ctx.nodeModuleCard("payment", "warehouse-lines", "采购明细入库状态", "当前采购单的产品明细和可入库金额/数量。", `${lines.length} 项`, `
              <div class="module-table-scroll">
                <table class="payment-table">
                  <thead><tr><th>采购内容</th><th style="width:120px;">数量/单位</th><th style="width:120px;">订单金额</th><th style="width:120px;">入库状态</th></tr></thead>
                  <tbody>${lines.map(line => `
                    <tr>
                      <td><strong>${ctx.escapeHtml(line.content)}</strong><span>${ctx.escapeHtml(line.status || "待处理")}</span></td>
                      <td>${ctx.escapeHtml(ctx.purchaseInvoiceQuantityLabel(line))}</td>
                      <td>${ctx.escapeHtml(ctx.formatPaymentAmount(line.baseAmount))}</td>
                      <td>${ctx.escapeHtml(completedQty ? completedQty >= totalQty ? "已入库" : "部分入库" : "待入库")}</td>
                    </tr>
                  `).join("")}</tbody>
                </table>
              </div>
            `)}
            ${ctx.nodeModuleCard("payment", "warehouse-records", "入库记录", "当前采购单历史到货、验收和入库操作记录。", `${records.length} 条`, records.length
              ? `<div class="payment-list compact">${records.map(record => `
                <div class="payment-record">
                  <div class="payment-record-head"><div><strong>${ctx.escapeHtml(record.time || "")} · ${ctx.escapeHtml(record.by || "")}</strong><span>${ctx.escapeHtml(record.inboundNo || record.logisticsNo || "")}</span></div><span class="payment-status done">${ctx.escapeHtml(record.status || "已登记")}</span></div>
                  <span>${ctx.escapeHtml(record.note || "")}</span>
                </div>
              `).join("")}</div>`
              : `<div class="payment-empty"><strong>暂无当前订单入库记录</strong><span>保存到货入库记录后会显示在这里。</span></div>`)}
          </div>
        </div>
      `;
    };

ctx.nodeOperationStatusForRow = function nodeOperationStatusForRow(state, index) {
      if (state === "done") return "已完成";
      if (state === "pending") return "未到节点";
      return index === 0 ? "处理中" : "待处理";
    };

ctx.ensurePurchaseOrderOperation = function ensurePurchaseOrderOperation(order) {
      order.purchaseOrderOperation = Array.isArray(order.purchaseOrderOperation)
        ? order.purchaseOrderOperation
        : [];
      const lineCount = Array.isArray(order.lines) ? order.lines.length : 0;
      for (let index = 0; index < lineCount; index += 1) {
        const normalized = ctx.normalizePurchaseOrderLine(order, order.lines[index], index);
        if (!order.purchaseOrderOperation[index]) {
          order.purchaseOrderOperation[index] = {
            priceConfirmed: order.stage !== "order",
            poGenerated: order.stage !== "order" && ["placed", "arrival", "inspect", "warehouse", "payment", "done"].includes(order.stage),
            sentSupplier: ["placed", "arrival", "inspect", "warehouse", "payment", "done"].includes(order.stage),
            supplierConfirmed: ["arrival", "inspect", "warehouse", "payment", "done"].includes(order.stage),
            exception: false,
            note: "",
          };
        }
        order.purchaseOrderOperation[index].name = normalized.name;
      }
      order.purchaseOrderOperation = order.purchaseOrderOperation.slice(0, lineCount);
      order.purchaseOrderOperationRecords = Array.isArray(order.purchaseOrderOperationRecords)
        ? order.purchaseOrderOperationRecords
        : [];
      return order.purchaseOrderOperation;
    };

ctx.purchaseOrderLineObject = function purchaseOrderLineObject(order, line, index) {
      const normalized = ctx.normalizePurchaseOrderLine(order, line, index);
      const source = line && !Array.isArray(line) && typeof line === "object" ? line : {};
      const amount = ctx.purchaseOrderLineAmount(normalized) || ctx.parsePaymentAmount(source.amount);
      const quantityUnit = source.unit || source.quantityUnit || ctx.quantityUnitFromText(normalized.quantity);
      return {
        id: source.id || `${order.id}-line-${index + 1}`,
        name: normalized.name,
        productName: normalized.name,
        model: normalized.model || source.model || source.code || "",
        supplier: normalized.supplier,
        quantity: normalized.quantity,
        unit: quantityUnit,
        unitPrice: normalized.unitPrice,
        amount: amount || "",
        status: normalized.status,
        arrivalDate: source.arrivalDate || source.requiredDate || order.due || "",
        actualArrivalAt: source.actualArrivalAt || source.actualArrivalDate || "",
        arrivalQty: source.arrivalQty || source.actualArrivalQty || "",
        completedQty: source.completedQty || "",
        note: source.note || "",
        brand: normalized.brand,
        supplierContact: source.supplierContact || "",
      };
    };

ctx.purchaseOrderOperationTotal = function purchaseOrderOperationTotal(lines) {
      return lines.reduce((sum, line) => sum + ctx.purchaseOrderLineAmount(line), 0);
    };

ctx.renderPurchaseOrderDataLists = function renderPurchaseOrderDataLists(order) {
      const productOptions = ctx.purchaseOrderProductNames().map(name => `<option value="${ctx.escapeHtml(name)}"></option>`).join("");
      const supplierOptions = ctx.purchaseOrderSupplierNames().map(name => `<option value="${ctx.escapeHtml(name)}"></option>`).join("");
      return `
        <datalist id="purchaseProductOptions-${ctx.escapeHtml(order.id)}">${productOptions}</datalist>
        <datalist id="purchaseSupplierOptions-${ctx.escapeHtml(order.id)}">${supplierOptions}</datalist>
        <datalist id="purchaseStatusOptions-${ctx.escapeHtml(order.id)}">
          <option value="待报价"></option>
          <option value="已询价"></option>
          <option value="比价中"></option>
          <option value="待下单"></option>
          <option value="价格已确认"></option>
          <option value="采购单已生成"></option>
          <option value="已发供应商"></option>
          <option value="供应商已确认"></option>
          <option value="异常待协调"></option>
          <option value="已下单"></option>
        </datalist>
      `;
    };
}
