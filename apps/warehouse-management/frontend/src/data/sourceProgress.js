import { quantityUnits, quantityText, sumQuantities } from '../utils/quantities.js';

// Responses already include the full-source totals. Never round their six-place
// decimals to Number or derive completion from an exhausted registration quota.
export function purchaseLineProgress(state, order, line) {
  if (line.progress) return Object.fromEntries(['received', 'remaining', 'pending', 'registered'].map(key =>
    [key, quantityText(quantityUnits(line.progress[key] ?? '0'))]));
  const entries = (state.inbound || []).filter(row => row.purchaseOrderId === order.id);
  const values = posted => entries.filter(row => Boolean(row.stockPosted) === posted)
    .flatMap(row => row.items || []).filter(row => row.purchaseLineId === line.id).map(row => row.quantity || '0');
  const received = sumQuantities([line.historicalReceived || '0', ...values(true)]);
  const pending = sumQuantities(values(false));
  const remaining = quantityUnits(line.quantity) - quantityUnits(received) - quantityUnits(pending);
  return { received, pending, registered: sumQuantities([...values(true), ...values(false)]), remaining: quantityText(remaining > 0n ? remaining : 0n) };
}

export function purchaseOrderStatus(state, order) {
  const progress = (order.lines || []).map(line => ({...purchaseLineProgress(state, order, line), planned:line.quantity}));
  if (progress.some(row => quantityUnits(row.pending) > 0n)) return '收货待办理';
  if (progress.length && progress.every(row => quantityUnits(row.received) >= quantityUnits(row.planned))) return '已完成';
  return progress.some(row => quantityUnits(row.received) > 0n) ? '部分入库' : '待入库';
}

export function feedingLineProgress(state, task, line) {
  return issueProgress(state, task, line, 'productionTaskId', 'feedingLineId');
}

export function salesLineProgress(state, request, line) {
  return issueProgress(state, request, line, 'salesRequestId', 'salesLineId');
}

function issueProgress(state, source, line, relation, lineRelation) {
  if (line.progress) return {issued:quantityText(quantityUnits(line.progress.issued ?? '0')), remaining:quantityText(quantityUnits(line.progress.remaining ?? '0'))};
  const issued = sumQuantities((state.outbound || []).filter(row => row[relation] === source.id && row.stockPosted)
    .flatMap(row => row.items || []).filter(row => row[lineRelation] === line.id).map(row => row.quantity || '0'));
  const remaining = quantityUnits(line.quantity) - quantityUnits(issued);
  return {issued, remaining:quantityText(remaining > 0n ? remaining : 0n)};
}
