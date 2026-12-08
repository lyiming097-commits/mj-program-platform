// Generated from V2.3 by scripts/migrate-module-functions.mjs.
export function install(ctx) {
ctx.bindNodeLinkedModuleControls = function bindNodeLinkedModuleControls(root = ctx.nodeOperationModalBody) {
      root.querySelectorAll("[data-node-module-collapse]").forEach(button => {
        ctx.listen(button, "click", () => {
          const card = button.closest("[data-node-module-card]");
          const body = card?.querySelector("[data-node-module-card-body]");
          if (!card || !body) return;
          const collapsed = !body.hidden;
          body.hidden = collapsed;
          card.classList.toggle("is-collapsed", collapsed);
          button.textContent = collapsed ? "+" : "−";
          button.setAttribute("aria-expanded", String(!collapsed));
        });
      });
      root.querySelectorAll("[data-node-warehouse-save]").forEach(button => {
        ctx.listen(button, "click", () => ctx.saveNodeWarehouseOperation(button.dataset.nodeWarehouseSave, root));
      });
      root.querySelectorAll("[data-node-invoice-save]").forEach(button => {
        ctx.listen(button, "click", () => ctx.saveNodeInvoiceMatch(button.dataset.nodeInvoiceSave, root));
      });
      root.querySelectorAll("[data-node-payment-submit]").forEach(button => {
        ctx.listen(button, "click", () => ctx.submitNodePaymentRequest(button.dataset.nodePaymentSubmit, root));
      });
      root.querySelectorAll("[data-node-expense-save]").forEach(button => {
        ctx.listen(button, "click", () => ctx.saveNodeExpenseAllocation(button.dataset.nodeExpenseSave, root));
      });
    };

ctx.emptyLineRow = function emptyLineRow(template = ctx.currentRequestTemplate()) {
      return Object.fromEntries(template.columns.map(key => [key, ""]));
    };

ctx.calculateLineAmount = function calculateLineAmount(row) {
      const unitPrice = Number.parseFloat(row.unitPrice);
      const quantity = Number.parseFloat(row.quantity);
      if (!Number.isFinite(unitPrice) || !Number.isFinite(quantity)) return "";
      return (unitPrice * quantity).toFixed(2);
    };

ctx.purchaseTargetDateInfo = function purchaseTargetDateInfo(order) {
      const rules = ctx.appSettings.targetDateRules || ctx.defaultAppSettings.targetDateRules;
      const sourceType = order.sourceType || ctx.demandSourceTypeFor(order);
      const sourceNo = order.sourceNo || `${ctx.demandSourcePrefix(sourceType)}-${String(order.id || "").replace(/^MJ-CG-/, "")}`;
      const sourceName = order.sourceName || order.name || "采购需求";
      const reserveFromOrder = Number(order.reserveDays);
      if (sourceType === "销售任务单") {
        const shipmentDate = order.shipmentDate || order.sourceDueDate || order.due || "";
        const productionDays = Number.isFinite(Number(order.productionLeadDays))
          ? Number(order.productionLeadDays)
          : Number(rules.salesProductionDays || 0);
        const reserveDays = Number.isFinite(reserveFromOrder) && reserveFromOrder > 0
          ? reserveFromOrder
          : Number(rules.salesReserveDays || 0);
        const targetDate = ctx.shiftDateISO(shipmentDate, -(productionDays + reserveDays)) || order.due || "";
        return {
          sourceType,
          sourceNo,
          sourceName,
          baseDate: shipmentDate,
          baseLabel: "任务交付日期",
          targetDate,
          formula: `任务交付日期 ${shipmentDate || "未设置"} - 生产时间 ${productionDays} 天 - 预留时间 ${reserveDays} 天`,
        };
      }
      const reserveDays = Number.isFinite(reserveFromOrder) && reserveFromOrder > 0
        ? reserveFromOrder
        : sourceType === "备库需求"
          ? Number(rules.stockReserveDays || 0)
          : sourceType === "研发项目"
            ? Number(rules.rdReserveDays || 0)
            : Number(rules.departmentReserveDays || 0);
      const baseDate = order.sourceDueDate || order.due || "";
      const targetDate = ctx.shiftDateISO(baseDate, -reserveDays) || order.due || "";
      const baseLabel = sourceType === "备库需求"
        ? "备库要求日期"
        : sourceType === "研发项目"
          ? "研发需求日期"
          : "需求使用日期";
      return {
        sourceType,
        sourceNo,
        sourceName,
        baseDate,
        baseLabel,
        targetDate,
        formula: `${baseLabel} ${baseDate || "未设置"} - 预留时间 ${reserveDays} 天`,
      };
    };

ctx.recordOrderIds = function recordOrderIds(record) {
      return [
        ...(record?.orderIds || []),
        ...(record?.allocations || []).map(allocation => allocation.orderId),
      ].filter(Boolean);
    };

ctx.nodeContentData = function nodeContentData(order, node, state) {
      const completed = state === "done";
      const active = state === "current";
      const pending = state === "pending";
      const statusText = completed ? "已完成" : active ? "处理中" : "待处理";
      const invoiceNumber = completed ? "INV-202609-018" : active ? "待登记" : "未到节点";
      const archiveDate = completed ? "2026-09-09" : "待处理";
      const warehouseLocation = completed ? "A-03-02" : active ? "待确认" : "未分配";
      const invoiceEntries = (order.invoiceEntries || []);
      const invoiceMatched = invoiceEntries.reduce((sum, entry) => sum + Number(entry.amount || 0), 0);
      const invoiceRecordNumbers = [...new Set(invoiceEntries.map(entry => entry.invoiceNo).filter(Boolean))];
      const quoteComparisons = Array.isArray(order.quoteComparisons) ? order.quoteComparisons : [];
      const recommendedQuote = quoteComparisons.find(item => item.recommended)
        || quoteComparisons.find(item => `${item.result || ""}${item.note || ""}`.includes("推荐"))
        || null;
      const productCodes = [...new Set((order.lines || []).map((line, index) => ctx.normalizePurchaseOrderLine(order, line, index).productCode).filter(Boolean))];
      const matchedBomCodes = productCodes.filter(code => ctx.bomForProductCode(code));
      const bomMatchText = productCodes.length
        ? `${matchedBomCodes.length}/${productCodes.length} 已匹配：${matchedBomCodes.join("、") || "暂无"}`
        : "无产品代码";

      const content = {
        request: {
          fields: [
            ["需求来源", `${ctx.purchaseTargetDateInfo(order).sourceType} · ${order.sourceNo || order.id}`],
            ["需求名称", order.sourceName || order.name],
            ["提出人员", order.requester || "未填写"],
            ["需求类型", order.demandType || "未分类"],
            ["产品/项目", order.items || "表格明细"],
            ["需求数量", order.itemCount],
            ["需求交付日期", ctx.purchaseTargetDateInfo(order).baseDate || order.due],
            ["目标到货日期", ctx.purchaseTargetDateInfo(order).targetDate || order.due],
            ["当前状态", statusText],
          ],
          note: completed
            ? "采购需求已确认，系统已基于需求产品进入 BOM 查询和材料分流。"
            : "确认采购需求来源、产品、数量、交期和定制要求后进入 BOM 拆料。",
        },
        bom: {
          fields: [
            ["BOM 来源", "销售任务单产品 BOM"],
            ["产品代码/BOM匹配", bomMatchText],
            ["拆料物料", order.items || "表格明细"],
            ["材料分类", `外采 ${ctx.orderFulfillmentSummary(order).externalCount} / 内产 ${ctx.orderFulfillmentSummary(order).makeCount} / 委外 ${ctx.orderFulfillmentSummary(order).outsourceCount}`],
            ["缺料项", `${ctx.orderFulfillmentSummary(order).shortageLines.length} 项`],
            ["推荐供应商", recommendedQuote?.supplier || order.supplier || "待确认"],
            ["采购合同触发", ctx.orderFulfillmentSummary(order).plan.some(line => line.suggestedPurchaseQty > 0) ? "外采材料不足，需制作采购合同" : "暂无外采缺料"],
            ["内产任务", ctx.orderFulfillmentSummary(order).plan.some(line => line.attribute === "内产") ? "需下发生产任务单" : "暂无内产材料"],
            ["BOM 状态", statusText],
          ],
          note: completed
            ? "BOM 拆料已完成，材料已按外采、内产、委外分流。"
            : "根据销售任务单查询 BOM，判断库存是否足够；不足的外采材料制作采购合同，内产材料下发生产任务单，委外材料进入委外加工。",
        },
        order: {
          fields: [
            ["采购员", order.buyer || "待分配"],
            ["供应商", order.supplier || "待询价"],
            ["合同金额", ctx.formatAmount(order.amount)],
            ["计划到货", order.due],
            ["采购合同", order.purchaseOrderNo || ctx.purchaseOrderNo(order)],
            ["合同状态", order.stage === "placed" ? "待订单审批" : statusText],
            ["交付仓库", order.warehouse],
          ],
          note: completed
            ? "采购合同已生成，后续节点保留审批、交付和采购资料记录。"
            : "材料不足时制作采购合同，确认供应商、价格、数量、交期和付款条款。",
        },
        placed: {
          fields: [
            ["供应商", order.supplier || "待确认"],
            ["采购合同", order.purchaseOrderNo || ctx.purchaseOrderNo(order)],
            ["订单金额", ctx.formatAmount(order.amount)],
            ["计划到货", order.due],
            ["采购员", order.buyer || "待分配"],
            ["审批状态", statusText],
          ],
          note: "采购主管审批采购订单的供应商、价格、数量、金额、交期和付款规则；审批通过后进入到货检验。",
        },
        production: {
          fields: [
            ["任务来源", order.sourceNo || order.id],
            ["内产材料", ctx.orderMaterialPlan(order).filter(line => line.attribute === "内产").map(line => line.name).join("、") || "暂无"],
            ["下发车间", "木作车间 / 装配车间 / 电气车间"],
            ["生产任务单", `MO-${String(order.id).replace(/^MJ-CG-/, "")}`],
            ["半成品入库", "完成后入半成品仓"],
            ["任务状态", statusText],
          ],
          note: "内产材料不走采购合同，直接下发生产任务单；车间加工完成后半成品入库，再流转到后续车间组装。",
        },
        outsourcing: {
          fields: [
            ["委外材料", ctx.orderMaterialPlan(order).filter(line => line.attribute === "委外").map(line => line.name).join("、") || "暂无"],
            ["委外供应商", order.supplier || "待确认"],
            ["技术附件", "图纸 / 工艺要求 / 检验标准"],
            ["回收方式", "加工完成后回收入库"],
            ["委外状态", statusText],
          ],
          note: "委外材料需要记录发出、加工、回收、检验和入库，委外回收后可作为半成品进入车间组装。",
        },
        inspection: {
          fields: [
            ["到货仓库", order.warehouse],
            ["到货物料", order.items],
            ["到货数量", order.itemCount],
            ["验收负责人", order.owner],
            ["物流状态", order.stage === "arrival" ? "分批到货" : completed ? "已验收" : "数量已到齐"],
            ["验收状态", order.stage === "inspect" ? "抽检中" : statusText],
          ],
          note: order.stage === "inspect"
            ? "按检验标准核对外采材料、委外回收件或内产半成品，异常需同步采购、技术和车间。"
            : "登记到货并完成数量、规格、外观和质量检验，合格后进入采购入库。",
        },
        warehouse: {
          fields: [
            ["入库仓库", order.warehouse],
            ["目标库位", warehouseLocation],
            ["入库数量", order.itemCount],
            ["入库单号", completed ? "RK2026091108" : active ? "待生成" : "未生成"],
            ["入库操作人", order.owner],
            ["入库状态", statusText],
          ],
          note: completed
            ? "材料或半成品已完成入库，入库单和销售任务单/采购合同已建立关联。"
            : "到货检验通过后登记入库数量、库位和入库单号，形成采购入库记录。",
        },
        assembly: {
          fields: [
            ["领料来源", "原料仓 / 半成品仓"],
            ["生产车间", "木作车间 / 电气车间 / 装配车间"],
            ["组装对象", order.name],
            ["齐套状态", ctx.orderFulfillmentSummary(order).riskLevel],
            ["成品入库", order.stage === "done" ? "已入库" : "待组装完成"],
            ["组装状态", statusText],
          ],
          note: "材料和半成品入库后，不同车间按生产任务领取并完成生产组装，最终成品入库或进入发货条件判断。",
        },
        invoice: {
          fields: [
            ["供应商", order.supplier],
            ["发票类型", invoiceEntries.length ? "供应商进项发票" : "待登记"],
            ["发票号码", invoiceRecordNumbers.join("、") || invoiceNumber],
            ["订单金额", ctx.formatAmount(order.amount)],
            ["已匹配金额", ctx.formatPaymentAmount(invoiceMatched)],
            ["待匹配金额", ctx.formatPaymentAmount(Math.max(0, ctx.parsePaymentAmount(order.amount) - invoiceMatched))],
            ["匹配状态", invoiceEntries.length ? "已登记匹配" : active ? "待收票" : "未开始"],
          ],
          note: completed
            ? "进项发票已登记并与采购内容建立匹配，可从进项发票管理继续追溯。"
            : "收集供应商进项发票，登记号码后选择采购订单内容进行金额匹配。",
        },
        payment: {
          fields: [
            ["收款方", order.supplier],
            ["应付金额", ctx.formatAmount(order.amount)],
            ["付款方式", "银行转账"],
            ["付款状态", completed ? "已付款" : active ? "待付款" : "待申请"],
            ["付款依据", completed ? "已核对" : active ? "待核对入库与合同" : "未开始"],
            ["付款负责人", order.owner],
          ],
          note: completed
            ? "采购款已支付完成，付款凭证已回填并准备归档。"
            : "核对采购合同、订单审批和采购入库记录后，发起采购付款申请并回填付款凭证。",
        },
        expense: {
          fields: [
            ["运输费", completed ? "¥ 860" : "待登记"],
            ["搬运费", completed ? "¥ 320" : "待登记"],
            ["检测费", completed ? "¥ 480" : "待登记"],
            ["辅助费用归属", order.name],
            ["辅助费用登记人", order.buyer],
            ["辅助费用状态", statusText],
          ],
          note: completed
            ? "采购辅助费用已登记，可按采购单和项目维度追溯。"
            : "补充采购执行过程中产生的运输、搬运、检测等采购辅助费用，形成完整采购成本。",
        },
        archive: {
          fields: [
            ["采购单编号", order.id],
            ["资料完整度", completed ? "100%" : "待整理"],
            ["归档资料", "报价单 / 合同 / 验收记录 / 入库单 / 发票 / 付款凭证"],
            ["归档人", order.owner],
            ["归档时间", archiveDate],
            ["归档状态", completed ? "已归档" : pending ? "待归档" : "整理中"],
          ],
          note: completed
            ? "采购订单资料已归档，后续可从订单详情追溯完整采购链路。"
            : "整理报价、合同、验收、入库、发票和付款凭证，完成采购订单闭环。",
        },
      };
      return content[node.id] || {
        fields: [["节点状态", statusText]],
        note: node.requirement,
      };
    };

ctx.collapsePanelKey = function collapsePanelKey(orderId, panelId) {
      return `${orderId}::${panelId}`;
    };

ctx.dateInputValue = function dateInputValue(value) {
      return String(value || "").slice(0, 10);
    };

ctx.renderNodeLinkedModuleView = function renderNodeLinkedModuleView(order, node, state, content, options = {}) {
      if (node.id === "warehouse" || node.id === "inspection") return ctx.renderNodeWarehouseModule(order, node, state, options);
      if (node.id === "invoice") return ctx.renderNodeInvoiceModule(order, node, state, options);
      if (node.id === "payment") return ctx.renderNodePaymentModule(order, node, state, options);
      if (node.id === "expense") return ctx.renderNodeExpenseModule(order, node, state, options);
      return "";
    };

ctx.nodeOperationRows = function nodeOperationRows(order, node, state) {
      const quoteCount = Array.isArray(order.quoteComparisons) ? order.quoteComparisons.length : 0;
      const invoiceMatched = (order.invoiceEntries || []).reduce((sum, entry) => sum + Number(entry.amount || 0), 0);
      const expenseTotal = ctx.purchaseExpenseOrderExpenseTotal(order);
      const definitions = {
        request: [
          ["采购需求确认", order.requester || "商务/销售", order.sourceNo || order.id, "确认需求来源、产品、数量、交期和定制要求。"],
          ["产品与交期确认", order.requestDepartment || "销售部", order.items || "任务产品", "采购需求确认后进入 BOM 查询。"],
          ["计划采购接收", order.owner || "计划采购", order.buyer || "待分配", "计划采购接收采购需求并准备 BOM 拆料。"],
        ],
        bom: [
          ["BOM 查询", "计划采购", order.items || "待查询", "根据销售任务单产品和数量展开 BOM 清单。"],
          ["材料分流", "计划采购/技术", `外采 ${ctx.orderFulfillmentSummary(order).externalCount} / 内产 ${ctx.orderFulfillmentSummary(order).makeCount} / 委外 ${ctx.orderFulfillmentSummary(order).outsourceCount}`, "将材料分成外采、内产、委外和库存可用。"],
          ["库存判断", "仓库/计划采购", ctx.orderFulfillmentSummary(order).shortageLines.length ? `缺料 ${ctx.orderFulfillmentSummary(order).shortageLines.length} 项` : "已齐套", "库存不足的外采材料进入采购合同，内产材料进入生产任务单。"],
        ],
        order: [
          ["制作采购合同", order.buyer || "采购员", ctx.formatAmount(order.amount), "外采材料库存不足时制作采购合同。"],
          ["合同条款确认", order.buyer || "采购员", order.supplier || "待确认供应商", "确认价格、数量、交期、付款规则和发票要求。"],
          ["提交订单审批", order.buyer || "采购员", order.stage === "order" ? "待提交" : "已提交", "采购合同确认后提交采购订单审批。"],
        ],
        placed: [
          ["订单审批", "采购主管", order.stage === "placed" ? "待审批" : "已审批", "审批供应商、价格、数量、金额和付款规则。"],
          ["审批意见", order.owner || "采购主管", order.due, "确认是否允许下发供应商并进入到货检验。"],
          ["异常协调", order.buyer || "采购员", order.stageLabel || "订单审批", "处理价格、交期、付款规则或供应商异常。"],
        ],
        production: [
          ["下发生产任务单", "计划采购/车间", `MO-${String(order.id).replace(/^MJ-CG-/, "")}`, "内产材料直接下发生产任务单。"],
          ["车间领料生产", "车间", "木作/电气/装配车间", "不同车间按任务领料加工。"],
          ["半成品入库", "仓库/车间", "半成品仓", "加工完成后半成品入库，供后续车间组装。"],
        ],
        outsourcing: [
          ["委外任务生成", order.buyer || "采购员", order.supplier || "委外供应商", "委外材料生成委外加工任务。"],
          ["委外发出", "仓库/采购", "待记录", "记录发出数量、加工要求和预计回收日期。"],
          ["委外回收", "仓库/质检", "待回收", "委外加工完成后回收检验并入库。"],
        ],
        inspection: [
          ["到货登记", "采购/仓库", order.warehouse, "登记供应商到货、委外回收或内产半成品。"],
          ["数量核对", "仓库", order.itemCount, "核对 BOM 需求、任务单和实到数量。"],
          ["检验确认", "仓库/质检", order.stage === "inspect" ? "检验中" : "待检验", "核对规格、外观、质量和异常情况。"],
        ],
        warehouse: [
          ["采购入库", "仓库", order.warehouse, "到货检验通过后生成采购入库单。"],
          ["库位确认", "仓库", "原料仓/半成品仓", "确认库位、批次和可用库存。"],
          ["库存可用", "仓库/车间", "待领料", "入库后形成可用库存，供生产或后续领料。"],
        ],
        assembly: [
          ["车间领料", "车间", "原料/半成品", "按生产任务单领取材料和半成品。"],
          ["生产组装", "车间", order.name, "在不同车间进行生产组装。"],
          ["成品入库", "仓库/车间", order.stage === "done" ? "已完成" : "待完成", "组装完成后成品入库或进入发货。"],
        ],
        invoice: [
          ["收票登记", "财务", (order.invoiceEntries || []).length ? "已登记" : "待收票", "登记供应商进项发票号码、税率和开票金额。"],
          ["订单内容匹配", "财务", ctx.formatPaymentAmount(invoiceMatched), "按采购订单内容分配发票金额。"],
          ["认证归档", "财务", "待认证", "完成发票认证并进入付款核对。"],
        ],
        payment: [
          ["对账确认", "财务", ctx.formatAmount(order.amount), "核对采购单、入库、发票和供应商对账单。"],
          ["付款申请", "财务", order.stage === "payment" ? "待申请" : "未到节点", "按合同和账期发起付款申请。"],
          ["付款凭证", "财务", "待回填", "付款完成后上传付款凭证。"],
        ],
        expense: [
          ["辅助费用登记", "采购/财务", ctx.formatPaymentAmount(expenseTotal), "登记运输、搬运、检测等采购辅助费用。"],
          ["费用分摊", "采购/财务", order.id, "将费用分摊到对应采购订单。"],
          ["成本归集", "财务", expenseTotal ? "已产生费用" : "暂无费用", "形成采购总成本追溯。"],
        ],
        archive: [
          ["资料收集", "采购员", "报价/合同/验收/入库/发票/付款", "整理采购链路资料。"],
          ["完整度检查", "采购主管", order.stage === "done" ? "100%" : "待整理", "检查资料是否齐全。"],
          ["归档确认", "采购员", order.stage === "done" ? "已归档" : "待归档", "归档后保留完整采购追溯。"],
        ],
      };
      const rows = (definitions[node.id] || [["节点操作", node.role, node.name, node.requirement]]).map((row, index) => ({
        action: row[0],
        owner: row[1],
        result: row[2],
        note: row[3],
        status: ctx.nodeOperationStatusForRow(state, index),
      }));
      const edits = order.nodeOperationEdits?.[node.id] || [];
      return rows.map((row, index) => ({ ...row, ...(edits[index] || {}) }));
    };

ctx.nodeOperationOwner = function nodeOperationOwner(order, node) {
      if (node.id === "request") return order.requester || order.requestDepartment || "商务/销售";
      if (node.id === "bom") return "技术/计划采购";
      if (node.id === "warehouse" || node.id === "inspection") return order.owner || "仓库";
      if (node.id === "production" || node.id === "assembly") return "车间负责人";
      if (node.id === "outsourcing") return order.buyer || "采购/技术";
      if (node.id === "invoice" || node.id === "payment" || node.id === "expense") return "王会计";
      return order.buyer || order.owner || "待分配";
    };

ctx.renderPurchaseOrderOperationPanel = function renderPurchaseOrderOperationPanel(order, options = {}) {
      const readOnly = Boolean(options.readOnly);
      const states = ctx.ensurePurchaseOrderOperation(order);
      const lines = Array.isArray(order.lines)
        ? order.lines.map((line, index) => ctx.purchaseOrderLineObject(order, line, index))
        : [];
      const disabled = readOnly ? "disabled" : "";
      const total = ctx.purchaseOrderOperationTotal(lines);
      const coreReady = states.length && states.every(state => state.poGenerated && state.sentSupplier);
      return `
        <div class="purchase-order-operation-panel ${readOnly ? "is-readonly" : ""}" id="purchaseOrderOperationPanel">
          ${ctx.renderPurchaseOrderDataLists(order)}
          <div class="purchase-order-operation-note">
            ${readOnly
              ? "当前角色没有该节点编辑权限，可以查看采购订单明细、下单动作、完成状态和历史记录。"
              : "按生产系统“备料操作”的方式维护采购订单：可增减产品、编辑采购内容、选择或新增供应商、修改单价数量，并逐行确认价格、生成采购单和发送供应商。"}
          </div>
          <div class="purchase-order-operation-head">
            <div class="field">
              <label>采购单编号</label>
              <input class="purchase-order-line-input" value="${ctx.escapeHtml(ctx.purchaseOrderNo(order))}" readonly>
            </div>
            <div class="field">
              <label>采购经办人</label>
              <input class="purchase-order-line-input" list="personNameOptions" value="${ctx.escapeHtml(order.buyer || ctx.currentActorName())}" data-purchase-order-field="${ctx.escapeHtml(order.id)}|buyer" ${disabled}>
            </div>
            <div class="field">
              <label>默认供应商</label>
              <input class="purchase-order-line-input" list="purchaseSupplierOptions-${ctx.escapeHtml(order.id)}" value="${ctx.escapeHtml(order.supplier || "")}" data-purchase-order-field="${ctx.escapeHtml(order.id)}|supplier" placeholder="选择历史供应商或新增" ${disabled}>
            </div>
            <div class="field">
              <label>要求到货时间</label>
              <input class="purchase-order-line-input" type="date" value="${ctx.escapeHtml(order.due || ctx.currentDateISO())}" data-purchase-order-field="${ctx.escapeHtml(order.id)}|due" ${disabled}>
            </div>
          </div>
          <div class="purchase-order-operation-editor-head">
            <div>
              <strong>采购订单明细</strong>
              <span>明细可直接编辑；供应商、产品和状态支持模糊输入选择，也可以录入新增内容。</span>
            </div>
            <div class="purchase-order-row-actions">
              <button class="secondary" type="button" data-purchase-line-add="${ctx.escapeHtml(order.id)}" ${disabled}>增加产品</button>
              <button class="primary" type="button" data-purchase-order-save="${ctx.escapeHtml(order.id)}" ${disabled}>保存采购单</button>
            </div>
          </div>
          ${lines.length ? `
            <div class="purchase-order-operation-table-wrap">
              <table class="purchase-order-operation-table">
                <thead>
                  <tr>
                    <th style="width:300px;">采购内容</th>
                    <th style="width:210px;">采购单位/供应商</th>
                    <th style="width:150px;">采购数量</th>
                    <th style="width:115px;">含税单价</th>
                    <th style="width:110px;">采购金额</th>
                    <th style="width:130px;">要求到货</th>
                    <th style="width:130px;">实际到货</th>
                    <th style="width:155px;">到货进度</th>
                    <th style="width:120px;">当前状态</th>
                    <th style="width:210px;">本阶段操作</th>
                  </tr>
                </thead>
                <tbody>
                  ${lines.map((line, index) => {
                    const state = states[index] || {};
                    const status = ctx.purchaseOrderOperationStatus(state);
                    const amount = ctx.purchaseOrderLineAmount(line);
                    const priceValue = ctx.purchaseOrderPriceValue(line.unitPrice);
                    const quantityValue = ctx.purchaseOrderQuantityValue(line.quantity);
                    const completedQty = line.completedQty || line.arrivalQty || "";
                    return `
                      <tr data-purchase-line-row="${ctx.escapeHtml(order.id)}|${index}">
                        <td>
                          <input class="purchase-order-line-input" list="purchaseProductOptions-${ctx.escapeHtml(order.id)}" value="${ctx.escapeHtml(line.name || "")}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|name" placeholder="产品/物料名称" ${disabled}>
                          <div class="purchase-order-line-meta">
                            <input class="purchase-order-line-input compact" value="${ctx.escapeHtml(line.brand || "")}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|brand" placeholder="品牌" ${disabled}>
                            <input class="purchase-order-line-input compact" value="${ctx.escapeHtml(line.model || "")}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|model" placeholder="型号/编码" ${disabled}>
                          </div>
                          <input class="purchase-order-line-input compact purchase-order-line-note" value="${ctx.escapeHtml(line.note || "")}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|note" placeholder="备注/特殊要求" ${disabled}>
                        </td>
                        <td>
                          <div class="purchase-order-supplier-cell">
                            <input class="purchase-order-line-input" list="purchaseSupplierOptions-${ctx.escapeHtml(order.id)}" value="${ctx.escapeHtml(line.supplier || "")}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|supplier" placeholder="选择历史供应商或新增" ${disabled}>
                            <input class="purchase-order-line-input compact" value="${ctx.escapeHtml(line.supplierContact || "")}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|supplierContact" placeholder="联系方式" ${disabled}>
                            ${ctx.renderPurchaseOrderSupplierHint(line, index)}
                          </div>
                        </td>
                        <td>
                          <div class="purchase-order-qty-grid">
                            <input class="purchase-order-line-input" type="number" min="0" step="1" value="${ctx.escapeHtml(quantityValue)}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|quantity" placeholder="数量" ${disabled}>
                            <input class="purchase-order-line-input" value="${ctx.escapeHtml(line.unit || ctx.quantityUnitFromText(line.quantity) || "件")}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|unit" placeholder="单位" ${disabled}>
                          </div>
                        </td>
                        <td>
                          <input class="purchase-order-line-input" type="number" min="0" step="0.01" value="${ctx.escapeHtml(priceValue)}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|unitPrice" placeholder="单价" ${disabled}>
                        </td>
                        <td>
                          <span class="purchase-order-amount-cell" data-purchase-line-amount="${index}">${ctx.escapeHtml(amount ? ctx.formatPaymentAmount(amount) : "待确认")}</span>
                        </td>
                        <td>
                          <input class="purchase-order-line-input" type="date" value="${ctx.escapeHtml(ctx.dateInputValue(line.arrivalDate || order.due))}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|arrivalDate" ${disabled}>
                          <div class="purchase-order-date-hint">${ctx.escapeHtml(ctx.renderArrivalCountdown(line.arrivalDate || order.due))}</div>
                        </td>
                        <td>
                          <input class="purchase-order-line-input" type="date" value="${ctx.escapeHtml(ctx.dateInputValue(line.actualArrivalAt))}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|actualArrivalAt" ${disabled}>
                        </td>
                        <td>
                          <div class="purchase-order-progress-cell">
                            <input class="purchase-order-line-input" type="number" min="0" step="1" value="${ctx.escapeHtml(completedQty)}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|completedQty" placeholder="累计到货" ${disabled}>
                            <span class="purchase-order-date-hint">${ctx.escapeHtml(ctx.purchaseOrderArrivalSummary({ ...line, completedQty }))}</span>
                          </div>
                        </td>
                        <td>
                          <input class="purchase-order-line-input compact" list="purchaseStatusOptions-${ctx.escapeHtml(order.id)}" value="${ctx.escapeHtml(line.status || ctx.purchaseOrderStateLabel(state))}" data-purchase-line-field="${ctx.escapeHtml(order.id)}|${index}|status" ${disabled}>
                          <span class="operation-status-pill ${ctx.escapeHtml(status.className)}" style="margin-top:6px;">${ctx.escapeHtml(status.label)}</span>
                        </td>
                        <td>
                          <div class="purchase-order-action-buttons">
                            ${ctx.purchaseOrderOperationActions.map(action => `
                              <button class="secondary ${state[action.key] ? "is-selected" : ""}" type="button" data-purchase-line-action="${ctx.escapeHtml(order.id)}|${index}|${ctx.escapeHtml(action.key)}" ${disabled}>
                                ${state[action.key] ? "已" : ""}${ctx.escapeHtml(action.label)}
                              </button>
                            `).join("")}
                            <button class="danger" type="button" data-purchase-line-remove="${ctx.escapeHtml(order.id)}|${index}" ${disabled}>删除</button>
                          </div>
                        </td>
                      </tr>
                    `;
                  }).join("")}
                </tbody>
              </table>
            </div>
            <div class="purchase-order-total-bar">
              <span data-purchase-order-line-summary="${ctx.escapeHtml(order.id)}">${ctx.escapeHtml(ctx.purchaseOrderItemCountSummary(lines))}</span>
              <strong>采购金额合计：<span data-purchase-order-total="${ctx.escapeHtml(order.id)}">${ctx.escapeHtml(total ? ctx.formatPaymentAmount(total) : "待确认")}</span></strong>
            </div>
          ` : `
            <div class="empty-state" style="min-height:120px; padding:16px;">
              该采购订单暂无可下单明细。${readOnly ? "" : "点击“增加产品”后可录入采购内容、供应商、数量和价格。"}
            </div>
          `}
          <div class="purchase-order-record-box">
            <div class="section-title" style="margin-bottom:0;">
              <div>
                <h4>下单操作记录</h4>
                <span class="muted">记录采购单生成、供应商确认、异常沟通和附件说明。</span>
              </div>
              <span class="operation-status-pill ${coreReady ? "done" : "running"}">${coreReady ? "可进入已下单" : "下单处理中"}</span>
            </div>
            ${order.purchaseOrderOperationRecords.length
              ? `<div class="activity-list">${order.purchaseOrderOperationRecords.map(record => `<div class="activity"><div class="activity-dot"></div><div><strong>${ctx.escapeHtml(record.time)} · ${ctx.escapeHtml(record.by)}</strong><span>${ctx.escapeHtml(record.text)}</span></div></div>`).join("")}</div>`
              : `<div class="empty-state" style="min-height:86px; padding:12px;">暂无下单操作记录。</div>`}
            <textarea data-purchase-order-note="${ctx.escapeHtml(order.id)}" ${readOnly ? "disabled" : ""} placeholder="输入下单沟通内容，例如：已生成 PO-202609-003，供应商确认 09-22 前到货。"></textarea>
            <div class="purchase-order-operation-toolbar">
              <button class="danger" type="button" data-purchase-order-urge="${ctx.escapeHtml(order.id)}" ${readOnly ? "disabled" : ""}>发起催办</button>
              <button class="secondary" type="button" data-purchase-order-urges="sent" ${readOnly ? "disabled" : ""}>我的催办 <span class="urge-badge">${ctx.procurementTaskTickets.filter(ticket => ticket.from === ctx.currentActorName() && ticket.status === "open").length}</span></button>
              <button class="secondary" type="button" data-purchase-order-urges="received" ${readOnly ? "disabled" : ""}>别人催我的 <span class="urge-badge">${ctx.procurementTaskTickets.filter(ticket => ticket.to === ctx.currentActorName() && ticket.status === "open").length}</span></button>
              <button class="secondary" type="button" data-purchase-order-record-save="${ctx.escapeHtml(order.id)}" ${readOnly ? "disabled" : ""}>保存记录</button>
              <button class="primary" type="button" data-purchase-order-complete="${ctx.escapeHtml(order.id)}" ${readOnly ? "disabled" : ""}>生成采购订单并进入已下单</button>
            </div>
          </div>
        </div>
      `;
    };
}
