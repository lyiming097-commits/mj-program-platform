import { sourceCost, costError } from './inventoryCosts.js';
import { quantityText, quantityUnits } from "../utils/quantities.js";
import { productionLineProgress } from "./receivingProgress.js";

export function receivingWarehouses(state) {
  return state.warehouses.filter(row => row.status === "在用" && row.companyId === state.meta.companyId);
}

export function receivingLocations(state, warehouseId) {
  return state.locations.filter(row => row.warehouseId === warehouseId && ["在用", "预警"].includes(row.status));
}

export function receiptDestination(state, warehouseId, locationId) {
  const warehouse = receivingWarehouses(state).find(row => row.id === warehouseId)?.id || "";
  const locations = receivingLocations(state, warehouse);
  return {warehouse, location: locations.find(row => row.id === locationId)?.id || locations[0]?.id || ""};
}

export function productionReceiptLines(state, task) {
  const warehouses = receivingWarehouses(state);
  return task.lines.map(line => {
    const material = state.materials.find(row => row.id === line.materialId);
    const warehouse = warehouses.find(row => row.id === material?.defaultWarehouseId)?.id || warehouses[0]?.id || "";
    const remaining = productionLineProgress(state, task, line).remaining;
    return {lineId: line.id, unitCost: sourceCost(line), selected: quantityUnits(remaining) > 0n, quantity: remaining, ...receiptDestination(state, warehouse)};
  });
}

export function validateProductionReceipt(state, task, lines) {
  const lineErrors = {}, items = [];
  for (const entry of lines.filter(row => row.selected)) {
    const errors = {};
    if (costError(entry.unitCost)) errors.unitCost = costError(entry.unitCost);
    const line = task?.lines.find(row => row.id === entry.lineId);
    const material = state.materials.find(row => row.id === line?.materialId);
    if (!line || !material || material.status !== "启用") errors.material = "物料不存在或已停用";
    if (!receivingWarehouses(state).some(row => row.id === entry.warehouse)) errors.warehouse = "请选择当前公司有效仓库";
    if (!receivingLocations(state, entry.warehouse).some(row => row.id === entry.location)) errors.location = "所选仓库没有有效库位或库位已失效，请重新选择";
    try {
      const quantity = quantityUnits(entry.quantity);
      if (quantity <= 0n) errors.quantity = "本次数量必须大于零";
      else if (line && quantity > quantityUnits(productionLineProgress(state, task, line).remaining)) errors.quantity = "本次数量不能超过剩余可登记数量";
      items.push({lineId: entry.lineId, unitCost: entry.unitCost, warehouse: entry.warehouse, location: entry.location, quantity: quantityText(quantity)});
    } catch { errors.quantity = "请输入有效数量，最多六位小数"; }
    if (Object.keys(errors).length) lineErrors[entry.lineId] = errors;
  }
  return {items, lineErrors, message: Object.keys(lineErrors).length ? "请修正所选物料的数量、库存单位成本、仓库或库位" : items.length ? "" : "请选择本次登记的物料"};
}
