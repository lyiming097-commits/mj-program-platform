import { decimal, scaled } from '../data/server/decimals.js';

export function batchProductionSources(row) {
  return (row.part.execution.productionSources || []).filter(source => source.canBatchHandle === true);
}

export function batchProductionQuantity(row) {
  return decimal(batchProductionSources(row).reduce((sum, source) => sum + scaled(source.quantity), 0n));
}

// A route may span products and orders, but every source must belong to this task.
export function productionSelectionRow(rows, ids) {
  const scope = new Set(ids);
  const known = new Set(rows.flatMap(row => row.part.execution.productionLineIds || []));
  if (!scope.size || scope.size > 1000 || ids.length !== scope.size || ids.some(id => !known.has(id))) return null;
  return { id: ids.join(','), canView: true, batch: true, sheetWorkshops: ['sheet', 'wood'],
    part: { name: `已选 ${scope.size} 条生产明细`, code: '', execution: { productionLineIds: ids } } };
}

export function exactProductionSheets(documents, ids) {
  const scope = new Set(ids);
  return documents.filter(sheet => {
    const saved = new Set(sheet.lines.map(line => line.productionLineId));
    return saved.size === scope.size && [...saved].every(id => scope.has(id));
  }).sort((a, b) => String(b.updatedAt || b.createdAt || '').localeCompare(String(a.updatedAt || a.createdAt || '')));
}
