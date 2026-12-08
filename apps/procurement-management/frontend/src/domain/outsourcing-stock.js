import { decimal, scaled } from '../data/server/decimals.js';
import { partsStockPlan } from './parts-stock.js';

const positive = value => /^\d+(?:\.\d{1,6})?$/.test(String(value)) ? scaled(value) : 0n;
const gap = (total, covered) => decimal(positive(total) > positive(covered) ? positive(total) - positive(covered) : 0n);

/** A receipt fulfils the contract; only unassigned demand can take new stock. */
export function outsourcingStockPlan(parts) {
  const rows = parts.filter(part => part.action === 'outsource').map(part => ({ ...part,
    quantity: gap(gap(part.quantity, part.committedQuantity), part.fixedStockQuantity),
    reserveQuantity: gap(part.reserveQuantity, part.savedOutsourceExtraQuantity),
    ...(positive(part.fixedStockQuantity) > 0n ? { locked: true, ownPlannedQuantity: '0',
      plannedPurchaseQuantity: decimal(positive(gap(gap(part.quantity, part.committedQuantity), part.fixedStockQuantity))
        + positive(gap(part.reserveQuantity, part.savedOutsourceExtraQuantity))) } : {}),
  }));
  const result = partsStockPlan(rows);
  for (const part of parts) {
    const plan = result.get(part.id);
    if (plan) plan.stock = decimal(positive(plan.stock) + positive(part.fixedStockQuantity));
  }
  return result;
}

export function isOutsourcePlanSaved(part) {
  return part.action === 'outsource' && positive(part.quantity) > 0n
    && positive(part.prePurchase?.taskQuantity) + positive(part.committedQuantity) - positive(part.prePurchase?.orderedTaskQuantity) + positive(part.savedStockQuantity) >= positive(part.quantity)
    && positive(part.reserveQuantity) <= positive(part.savedOutsourceExtraQuantity);
}

export function outsourcingQuantity(part, plan) {
  if (plan) return plan.purchase;
  if (part.suggestedOutsourceQuantity != null) {
    return decimal(positive(part.suggestedOutsourceQuantity) + positive(gap(part.reserveQuantity, part.savedOutsourceExtraQuantity)));
  }
  return decimal(positive(part.quantity) + positive(part.reserveQuantity));
}

export function supplyStockDependencies(run, parts) {
  if (!run?.inventory) return [];
  const lines = new Map(run.lines.map(line => [line.id, line]));
  const dependencies = new Set();
  for (const part of parts.filter(row => row.selected && !row.locked)) {
    let parent = lines.get(lines.get(part.id)?.parentLineId);
    const seen = new Set();
    while (parent && !seen.has(parent.id)) {
      seen.add(parent.id);
      if (parent.sourceType === 'outsource') dependencies.add(parent.id);
      parent = lines.get(parent.parentLineId);
    }
  }
  return run.inventory.rows.filter(row => dependencies.has(row.lineId) && positive(row.suggestedStockQuantity) > 0n)
    .map(row => ({ ...lines.get(row.lineId), stock: row.suggestedStockQuantity }));
}
