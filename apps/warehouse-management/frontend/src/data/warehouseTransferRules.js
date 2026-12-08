import { availableQuantity } from "./warehouseSelectors.js";

export function transferDestinationLocations(state, warehouseName) {
  const warehouse = state.warehouses.find(row => row.id === warehouseName);
  const allowed = ["在用", "预警"];
  if (["封存库", "隔离库"].includes(warehouse?.type)) allowed.push("锁定");
  return state.locations.filter(row => row.warehouseId === warehouseName && allowed.includes(row.status));
}

export function transferSourceRestriction(state, stock) {
  if (stock.businessUsable === false) return stock.blockedReason || '物料当前不可用于新业务，请核对产品档案';
  if (state.companies?.find(row => row.id === stock.companyId)?.status === "停用") return "所属公司已停用";
  if (!state.warehouses.some(row => row.id === stock.warehouseId && row.status === "在用")) return "来源仓库已停用";
  const materialStatus=stock.materialStatus ?? state.materials.find(row=>row.id===stock.materialId)?.status;
  if (materialStatus !== "启用") return "物料已停用";
  const locationStatus=stock.locationStatus ?? state.locations.find(row=>row.warehouseId===stock.warehouseId && row.id===stock.locationId)?.status;
  if (!["在用", "预警"].includes(locationStatus)) return "来源库位不可用";
  if (availableQuantity(stock) <= 0 || !["正常"].includes(stock.status)) return "库存锁定或无可用数量";
  return "";
}

export function transferRestriction(state, stock, target) {
  if (target && state.companies?.some(row=>row.id===target.companyId && row.status!=='启用')) return "调入公司已停用";
  if (!target || target.status !== "在用") return "目标仓库不可用";
  if (target.id === stock.warehouseId) return "已在目标仓库";
  const sourceRestriction = transferSourceRestriction(state, stock);
  if (sourceRestriction) return sourceRestriction;
  if (!transferDestinationLocations(state, target.id).length) return "目标仓库没有有效库位";
  return "";
}
