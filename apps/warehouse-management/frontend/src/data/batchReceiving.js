import { receivingEligibility } from "./receivingEligibility.js";
import { receivingWarehouses, receivingLocations } from "./productionReceiving.js";
import { quantityText, quantityUnits } from "../utils/quantities.js";

export function qualityEligibility(state, receipt, { batch = true, version } = {}) {
  const deny = disabledReason => ({ canWork: false, disabledReason });
  if (!state.meta.companyId || state.meta.companyId === "all") return deny("全部公司仅供查看，请先选择具体公司");
  if (!receipt || receipt.companyId !== state.meta.companyId) return deny("收货记录不存在或不属于当前公司");
  if (state.companies?.some(row => row.id === receipt.companyId && row.status === '停用')) return deny('所属公司已停用');
  if (!receipt.purchaseOrderId || receipt.workflowVersion < 2) return deny("仅新流程采购收货可以质检");
  if (receipt.stockPosted || receipt.purchasePosted || !["待质检", "待上架", "待退货"].includes(receipt.status)) return deny("当前状态不能登记质检");
  if ((state.purchaseReturns || []).some(row => String(row.inboundId) === String(receipt.id))) return deny("已生成退货依据，质检结果已锁定");
  if (Array.isArray(receipt.availableActions) && !receipt.availableActions.includes('quality')) return deny(receipt.disabledReason || '当前收货记录不能改写质检结果');
  if (batch && receipt.qualityChecked) return deny("已经质检，请在单据详情中查看或修改");
  if (version !== undefined && receipt.version !== version) return deny("收货记录已变化，请关闭后重新核对");
  return { canWork: true, disabledReason: "" };
}

export function purchaseWarehouses(state, order) {
  return receivingWarehouses(state).filter(row => (order.warehouseIds || []).includes(row.id));
}

export function purchaseReceiptDraft(state, sources) {
  return sources.map(source => {
    const order = state.purchaseOrders.find(row => row.id === source.id) || source;
    const warehouses = purchaseWarehouses(state, order);
    return { orderId: order.id, number: order.number, supplier: order.supplier, revision: order.revision,
      lines: (order.lines || source.items || []).map(line => {
        const material = state.materials.find(row => row.id === line.materialId);
        const warehouse = warehouses.find(row => row.id === material?.defaultWarehouseId)?.id || warehouses[0]?.id || "";
        const remaining = String(line.progress?.remaining ?? "0");
        return { lineId: line.id, code: line.code, name: line.name, spec: line.spec, unit: line.unit,
          selected: quantityUnits(remaining) > 0n, remaining, quantity: remaining, warehouse,
          location: receivingLocations(state, warehouse)[0]?.id || "" };
      }) };
  });
}

export function validatePurchaseBatch(state, draft) {
  if (!draft.orders.length) return "请选择本次收货来源";
  const sourceReason = purchaseBatchSourceReason(state, draft.orders);
  if (sourceReason) return sourceReason;
  if (!draft.date || !draft.ownerName?.trim()) return "请填写收货日期和经办人";
  for (const entry of draft.orders) {
    const order = state.purchaseOrders.find(row => row.id === entry.orderId);
    const eligibility = receivingEligibility(state, "purchase", order);
    if (!eligibility.canWork) return `${entry.number}：${eligibility.disabledReason}`;
    if (entry.revision !== order.revision) return `${entry.number}：来源版本已变化，请重新核对`;
    const selected = entry.lines.filter(row => row.selected);
    if (!selected.length) return `${entry.number}：请至少选择一行物料`;
    for (const line of selected) {
      const original = order.lines.find(row => row.id === line.lineId);
      const material = state.materials.find(row => row.id === original?.materialId);
      if (!material || material.status !== "启用") return `${entry.number} ${line.code}：物料已失效`;
      if (!purchaseWarehouses(state, order).some(row => row.id === line.warehouse)) return `${entry.number} ${line.code}：请选择采购允许范围内的有效仓库`;
      if (!receivingLocations(state, line.warehouse).some(row => row.id === line.location)) return `${entry.number} ${line.code}：没有有效库位，请重新选择`;
      try {
        const quantity = quantityUnits(line.quantity);
        if (quantity <= 0n || quantity > quantityUnits(original.progress?.remaining ?? "0")) return `${entry.number} ${line.code}：数量须大于零且不超过剩余可收数量`;
      } catch { return `${entry.number} ${line.code}：请输入有效数量，最多六位小数`; }
    }
  }
  return draft.confirmed ? "" : "请确认已核对所选物料的实收数量和存放库位";
}

export function purchaseBatchSourceReason(state, orders) {
  for (const entry of orders) {
    const order = state.purchaseOrders.find(row => row.id === entry.orderId);
    const eligibility = receivingEligibility(state, 'purchase', order);
    if (!eligibility.canWork) return `${entry.number}：${eligibility.disabledReason}`;
    if (entry.revision !== order.revision) return `${entry.number}：来源版本已变化，请重新核对`;
  }
  return '';
}

export function rejectedQuantity(line) {
  return quantityText(quantityUnits(line.actualQuantity) - quantityUnits(line.acceptedQuantity));
}

export function validateQualityLines(lines) {
  for (const line of lines) {
    try {
      const actual = quantityUnits(line.actualQuantity), accepted = quantityUnits(line.acceptedQuantity);
      if (actual < 0n || actual > quantityUnits(line.registeredQuantity) || accepted < 0n || accepted > actual) return `${line.code}：合格数量须在零与实收数量之间，实收不能超过登记量`;
      if (actual > accepted && !line.note?.trim()) return `${line.code}：请填写不合格原因`;
    } catch { return `${line.code}：请输入有效数量，最多六位小数`; }
  }
  return lines.length ? "" : "没有可质检明细";
}

export function retainSelection(selected, eligible) {
  const ids = new Set(eligible.map(row => row.id));
  return selected.filter(id => ids.has(id));
}
