export const activeProductionDispatch = row => ['pending', 'received', 'withdrawing'].includes(row?.status);

export function productionDispatchRows(execution) {
  return execution?.productionDispatches || (execution?.productionSources || []).map(source => source.dispatch).filter(Boolean);
}

export function productionDispatchStatus(execution) {
  const rows = productionDispatchRows(execution), active = rows.filter(activeProductionDispatch);
  if (!active.length) return rows.some(row => row.status === 'withdrawn') ? '已撤回，待下发生产任务' : '';
  if (active.some(row => row.status === 'withdrawing')) return '撤回核验中';
  const count = new Set(active.map(row => row.productionLineId)).size;
  const total = new Set(execution.productionLineIds || []).size;
  const partial = total > count;
  if (active.some(row => row.status === 'pending' && row.error)) return partial ? '部分下发，投递失败待重试' : '投递失败，等待重试';
  if (partial) return `部分下发（${count} / ${total}）`;
  if (active.some(row => row.status === 'pending')) return '排队投递';
  return '已下发，生产端已接收';
}

export const productionDispatchErrors = execution => [...new Set(productionDispatchRows(execution)
  .filter(activeProductionDispatch).map(row => row.error).filter(Boolean))];
