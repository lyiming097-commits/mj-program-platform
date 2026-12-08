import { scaled, decimal } from '../data/server/decimals.js';

// The persisted disposition and its current hold must still match this demand.
// A released/partial plan or additional stock purchase needs a new confirmation.
export function isStockPlanSaved(part) {
  if (part.purchaseId) return false;
  try {
    const demand = scaled(part.quantity || '0');
    return demand > 0n && scaled(part.savedStockQuantity || '0') === demand
      && scaled(part.ownPlannedQuantity || '0') === demand && scaled(part.reserveQuantity) === 0n;
  } catch {
    return false;
  }
}

// Share each item's exact allocatable budget across selected BOM rows once.
export function partsStockPlan(parts) {
  const budgets = new Map(), result = new Map();
  const editable = parts.filter(part => part.selected && !part.locked && !isStockPlanSaved(part));
  for (const part of editable) {
    if (!budgets.has(part.itemId)) budgets.set(part.itemId, scaled(part.freeQuantity || '0'));
    budgets.set(part.itemId, budgets.get(part.itemId) + scaled(part.ownPlannedQuantity || '0'));
  }
  for (const part of parts) {
    if (isStockPlanSaved(part)) {
      result.set(part.id, { stock: decimal(scaled(part.quantity)), shortage: '0.0000', purchase: '0.0000' });
      continue;
    }
    if (part.locked) {
      result.set(part.id, { stock: part.ownPlannedQuantity || '0', shortage: '0', purchase: part.plannedPurchaseQuantity || '0' });
      continue;
    }
    const demand = scaled(part.quantity || '0');
    const budget = part.selected && !part.locked ? budgets.get(part.itemId)
      : scaled(part.freeQuantity || '0') + scaled(part.ownPlannedQuantity || '0');
    const stock = demand < budget ? demand : budget;
    if (part.selected && !part.locked) budgets.set(part.itemId, budget - stock);
    const extra = /^\d+(?:\.\d{1,6})?$/.test(String(part.reserveQuantity)) ? scaled(part.reserveQuantity) : 0n;
    result.set(part.id, { stock: decimal(stock), shortage: decimal(demand - stock), purchase: decimal(demand - stock + extra) });
  }
  return result;
}
