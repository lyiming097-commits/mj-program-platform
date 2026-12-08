import { costError } from './inventoryCosts.js';
import { quantityText, quantityUnits } from "../utils/quantities.js";
import { transferSourceRestriction, transferRestriction, transferDestinationLocations } from "./warehouseTransferRules.js";
import { availableQuantityUnits } from './stockAvailability.js';

export function blankMovementLine() {
  return { key: globalThis.crypto.randomUUID(), materialId: "", stockId: "", code: "", name: "", unit: "", batch: "", unitCost: "", quantity: "1", location: "" };
}

export function batchRowCount(value) {
  if (!/^\d+$/.test(String(value)) || Number(value) < 1 || Number(value) > 100) throw new Error("请输入 1–100 的整数行数");
  return Number(value);
}

export function availableUnits(stock) {
  return availableQuantityUnits(stock);
}

export function transferChoices(state, from, query = "") {
  const needle = query.trim().toLocaleLowerCase();
  return state.stock.filter(row => row.companyId === state.meta.companyId && row.warehouseId === from && !transferSourceRestriction(state, row)
    && [row.code, row.name, row.batch, row.location].join(" ").toLocaleLowerCase().includes(needle));
}

export function selectTransferStock(items, stocks, toLocation = "") {
  const selected = new Set(items.map(row => row.stockId));
  const added = stocks.filter(row => !selected.has(row.id)).map(row => ({ stockId: row.id,
    quantity: quantityText(availableUnits(row) < 1_000_000n ? availableUnits(row) : 1_000_000n), toLocation }));
  return [...items, ...added];
}

export function validateManualLines(state, draft) {
  if (!draft.items?.length) return "请至少添加一行物料";
  const totals = new Map();
  for (const [index, line] of draft.items.entries()) {
    const prefix = `第 ${index + 1} 行：`;
    let quantity;
    try { quantity = quantityUnits(line.quantity); } catch { return prefix + "请输入有效数量，最多六位小数"; }
    if (quantity <= 0n) return prefix + "数量必须大于零";
    if (draft.kind === "outbound") {
      const stock = state.stock.find(row => row.id === line.stockId);
      if (!stock || stock.companyId !== state.meta.companyId || stock.warehouseId !== draft.warehouse || transferSourceRestriction(state, stock)) return prefix + "请选择有效库存批次";
      const total = (totals.get(stock.id) || 0n) + quantity;
      if (total > availableUnits(stock)) return prefix + "同一库位 / 批次的合计数量超过可用库存";
      totals.set(stock.id, total);
    } else {
      if (!state.materials.some(row => row.id === line.materialId && row.status === "启用")) return prefix + "请选择有效物料";
      if (!state.locations.some(row => row.id === line.location && row.warehouseId === draft.warehouse && ["在用", "预警"].includes(row.status))) return prefix + "请选择所属仓库的有效库位";
      if (costError(line.unitCost)) return prefix + costError(line.unitCost);
    }
  }
  return "";
}

export function validateTransferLines(state, draft) {
  if (!draft.items?.length) return "请至少选择一项调拨库存";
  state = {...state, stock:state.stock||[],warehouses:[...(state.warehouses||[]),...(draft.toWarehouseRecord?[draft.toWarehouseRecord]:[])],
    locations:[...(state.locations||[]),...draft.items.map(line=>line.toLocationRecord).filter(Boolean)]};
  const target = state.warehouses.find(row => row.id === draft.to), seen = new Set();
  if(!target || (draft.toCompanyId && target.companyId!==draft.toCompanyId))return '请选择调入公司所属的有效仓库';
  for (const entry of draft.items) {
    const stock = state.stock.find(row => row.id === entry.stockId);
    if (!stock || stock.warehouseId !== draft.from || stock.companyId !== state.meta.companyId) return "来源库存不存在或不属于当前仓库";
    const restriction = transferRestriction(state, stock, target);
    if (restriction) return restriction;
    if(entry.toMaterialId && entry.toMaterialId!==stock.materialId)return '调拨必须沿用来源的全局物料';
    if(!stock.unit)return '物料基本单位不能为空';
    if (!transferDestinationLocations(state, draft.to).some(row => row.id === entry.toLocation)) return "请选择目标仓库的有效接收库位";
    if (seen.has(stock.id)) return "同一库存位置 / 批次不能重复选择";
    seen.add(stock.id);
    try { const value = quantityUnits(entry.quantity); if (value <= 0n || value > availableUnits(stock)) return "调拨数量须大于零且不能超过可用数量"; }
    catch { return "请输入有效调拨数量，最多六位小数"; }
  }
  return "";
}
