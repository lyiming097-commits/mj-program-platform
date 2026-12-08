import { scaled, decimal } from '../data/server/decimals.js';

const compare = (left, right) => String(left || '').localeCompare(String(right || ''), 'zh-CN', { numeric: true });
export const productionLineIds = value => [...new Set(String(value || '').split(',').map(id => id.trim()).filter(Boolean))];
export const productionSheetStatus = line => ({pending:'排队投递',received:'生产端已接收',withdrawing:'撤回核验中'}[line.dispatchStatus] || ({ draft: '未下发', issued: '已下发', pending: '待生产',
  scheduled: '待生产', running: '生产中', done: '生产完成', handed_off: '交接完毕', cancelled: '已取消',
})[line.productionStatus] || '状态未记录');

export function sheetGroups(lines) {
  const groups = new Map(), seen = new Set();
  for (const line of lines) {
    if (seen.has(line.productionLineId)) continue;
    seen.add(line.productionLineId);
    const products = line.sourceProducts || [];
    const product = products.length === 1 ? products[0] : null;
    const key = product?.id || (products.length ? 'shared' : 'unlinked');
    if (!groups.has(key)) groups.set(key, { key, product,
      name: product?.name || (products.length ? '共享生产明细' : '未关联产品'), lines: [] });
    groups.get(key).lines.push(line);
  }
  return [...groups.values()].sort((a, b) => {
    if (Boolean(a.product) !== Boolean(b.product)) return a.product ? -1 : 1;
    return (a.product?.lineNo || 0) - (b.product?.lineNo || 0) || compare(a.key, b.key);
  }).map(group => ({ ...group, lines: group.lines.sort((a, b) => compare(a.levelPath, b.levelPath)
    || compare(a.productionNumber, b.productionNumber) || (a.lineNo || 0) - (b.lineNo || 0)
    || compare(a.productionLineId, b.productionLineId)) }));
}

export function sheetTotals(lines, selectedLines = []) {
  const selected = new Map(selectedLines.map(line => [line.productionLineId, line]));
  const totals = new Map(), seen = new Set();
  for (const original of lines) {
    if (seen.has(original.productionLineId)) continue;
    seen.add(original.productionLineId);
    const line = { ...original, ...selected.get(original.productionLineId) };
    const key = JSON.stringify([line.itemId || line.itemCode || line.productionLineId,
      line.model || '', line.unit, line.dueDate || '', line.processKey || '']);
    if (!totals.has(key)) totals.set(key, { key, itemCode: line.itemCode, itemName: line.itemName,
      model: line.model, unit: line.unit, dueDate: line.dueDate,
      processName: line.processName || '工艺未确定', candidate: 0n, selected: 0n });
    const total = totals.get(key), value = scaled(line.quantity);
    total.candidate += value;
    if (selected.has(line.productionLineId)) total.selected += value;
  }
  return [...totals.values()].map(({ candidate, selected, ...row }) => ({ ...row,
    candidateQuantity: decimal(candidate), selectedQuantity: decimal(selected) }));
}

export function matchingSheets(documents, ids) {
  return documents.filter(sheet => !ids.length || sheet.lines.some(line => ids.includes(line.productionLineId)))
    .sort((a, b) => compare(b.updatedAt || b.createdAt, a.updatedAt || a.createdAt) || compare(b.id, a.id));
}
