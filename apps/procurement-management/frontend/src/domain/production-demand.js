import { decimal, scaled } from '../data/server/decimals.js';

const quantity = value => scaled(value ?? '0');
const ratio = (amount, numerator, denominator) => (amount * numerator + denominator - 1n) / denominator;

/** Production input totals include an existing plan's reserve. The editable
 * order demand excludes its own reserve, but inherits its parent's full inputs.
 */
export function productionDemand(line, current, planningQuantity, index) {
  const parent = index ? index.linesById.get(line.parentLineId) : current.lines.find(row => row.id === line.parentLineId);
  const inherited = parent && current.inventory?.demands?.[parent.id];
  if (inherited == null || !quantity(parent.quantity)) {
    return decimal(ratio(quantity(line.quantity), quantity(planningQuantity), quantity(current.productQuantity)));
  }
  let demand = quantity(inherited);
  const stock = index ? index.stockByLine.get(parent.id) : current.inventory?.rows?.find(row => row.lineId === parent.id);
  const source = parent.dispositionSourceKey || stock?.dispositionSourceKey;
  const action = parent.sourceType === 'outsource' ? 'outsource' : 'production';
  const disposition = (index ? index.dispositionsFor(parent, source) : current.dispositions).find(row => row.action === action
    && (row.bomRunLineId === parent.id || source && row.sourceKey === source));
  const extra = quantity(disposition?.extraStockQuantity);
  if (parent.sourceType === 'outsource') {
    const reserved = quantity(stock?.suggestedStockQuantity ?? stock?.reservedQuantity);
    demand = (demand > reserved ? demand - reserved : 0n) + extra;
  } else if (parent.sourceType === 'make') {
    const byId = index?.linesById || new Map(current.lines.map(row => [row.id, row]));
    const seen = new Set();
    for (let ancestor = parent; ancestor && !seen.has(ancestor.id); ancestor = byId.get(ancestor.parentLineId)) {
      seen.add(ancestor.id);
      if (ancestor.sourceType === 'outsource') { demand += extra; break; }
    }
  }
  return decimal(ratio(demand, quantity(line.quantity), quantity(parent.quantity)));
}
