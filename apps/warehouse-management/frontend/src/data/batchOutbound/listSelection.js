// A source ID identifies an order/task; it is never a shipment/requisition ID.
export function outboundListType(row, actual = false) {
  if (!actual) return row.sourceType;
  if (row.transferOrderId || row.kind === 'transfer') return 'transfer';
  if (row.salesRequestId) return 'sales';
  if (row.productionTaskId) return 'production';
  return 'other';
}

export const outboundListKey = row => row.sourceKey || row.recordKey || `${row.sourceType || row.kind}:${row.id}`;

export function outboundListScope(rows, actual = false, stage) {
  if (!rows.length) return null;
  const type = outboundListType(rows[0], actual);
  if (rows.some(row => outboundListType(row, actual) !== type)) throw new Error('同一批只能处理一种出库类型');
  const ids = [...new Set(rows.map(row => String(actual && type === 'transfer' ? row.transferOrderId || row.id : row.id)))];
  return { type, count: rows.length, actual,
    stage: stage || (actual ? (type === 'transfer' ? 'arrive' : 'archive') : (type === 'production' ? 'create' : 'approve')),
    params: { [actual ? 'ids' : 'sourceIds']: ids.join(',') } };
}

export function outboundListCandidates(row, candidates, actual = false) {
  const type = outboundListType(row, actual);
  const id = String(actual && type === 'transfer' ? row.transferOrderId || row.id : row.id);
  return candidates.filter(candidate => String(actual ? candidate.id : candidate.sourceId) === id);
}

export function outboundBatchSizeReason(candidates) {
  const lines = candidates.reduce((sum, row) => sum + (row.record.feedingLines || row.record.lines || []).length, 0);
  return candidates.length > 200 || lines > 2000 ? '每批最多 200 张单据、2000 行明细，请缩小选择范围' : '';
}
