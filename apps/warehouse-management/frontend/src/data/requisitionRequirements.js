import { quantityUnits } from '../utils/quantities.js';
import { feedingDemandProgress } from './productionFeedingEligibility.js';
import { outboundBatchErrors } from './batchOutbound/validation.js';
import { availableUnits } from './batchEditing.js';

export function requisitionStockRequired(line) {
  try { return quantityUnits(line.preparedQuantity) > quantityUnits(line.actualIssuedQuantity); }
  catch { return false; }
}

function rowsWithRemaining(state, task, draft) {
  return draft.lines.map(line => {
    const feeding = task?.feedingLines?.find(row => row.id === line.feedingLineId);
    return { ...line, balanceId: line.stockId, remainingQuantity: feeding ? feedingDemandProgress(state, task, feeding).remaining : line.quantity };
  });
}

export function requisitionInputError(state, task, draft, action) {
  if (!['save', 'prepare', 'post'].includes(action)) return '';
  const lines = rowsWithRemaining(state, task, draft);
  const group = { number: draft.number, confirmed: true, warehouseId: draft.warehouse, receiverName: draft.receiver || '', lines };
  const error = outboundBatchErrors(state, 'production', action === 'post' ? 'post' : 'save', [group])[0]?.message;
  if (error) return error;
  if (action !== 'prepare') return '';
  let total = 0n;
  const positions = new Map();
  const credits = new Map();
  for (const line of lines) {
    const pending = quantityUnits(line.preparedQuantity) - quantityUnits(line.actualIssuedQuantity);
    total += pending;
    if (draft.procurementGenerated && pending > quantityUnits(line.reservationQuantity || '0')) return '备货超过本单关联的材料预留，请等待补领或刷新核对';
    if (pending > 0n) positions.set(line.balanceId, (positions.get(line.balanceId) || 0n) + pending);
    if (draft.procurementGenerated) credits.set(line.balanceId, (credits.get(line.balanceId) || 0n) + quantityUnits(line.reservationQuantity || '0'));
  }
  if (total <= 0n) return '请填写本次可实领的备货数量；无货时可保存待补领';
  for (const [id, quantity] of positions) {
    const stock = state.stock.find(row => row.id === id);
    if (stock && (!['正常'].includes(stock.status) || quantity > availableUnits(stock) + (credits.get(id) || 0n))) return '备货批次已锁定或合计备货超过可用库存，请调整批次和数量';
  }
  return '';
}

// A split demand needs one reason, rather than one mandatory reason per batch.
export function requisitionReasonRequired(lines, line, remaining) {
  const related = lines.filter(row => row.feedingLineId === line.feedingLineId);
  if (related[0] !== line || related.some(row => row !== line && String(row.unissuedReason || '').trim())) return false;
  try { return related.reduce((sum, row) => sum + quantityUnits(row.actualQuantity), 0n) < quantityUnits(remaining); }
  catch { return false; }
}
