/** View scope stays in the URL; an operation always belongs to a real ledger. */

export function recordLedger(record) {
  return record?.server?.ledgerId || record?.ledgerId || record?.accountId || '';
}

export function requireOperationLedger(state, ledgerId) {
  if (!ledgerId || ledgerId === 'all') throw new Error('请选择本次操作的公司账套。');
  if (!(state.server?.ledgers || []).some(row => row.id === ledgerId && row.enabled !== false)) {
    throw new Error('公司账套已停用或不存在，请维护启用账套后再操作。');
  }
  return ledgerId;
}

export function singleLedger(records) {
  if (!records.length || records.some(row => !recordLedger(row))) throw new Error('无法确认单据所属公司账套，请重新读取详情。');
  const ids = [...new Set(records.map(recordLedger))];
  if (ids.length !== 1) throw new Error('本次操作仅允许同一公司账套，请取消跨账套选择。');
  return ids[0];
}

export function operationState(state, ledgerId) {
  if ((!ledgerId || ledgerId === 'all')) return state;
  const settings = state.server?.businessSettings;
  return { ...state, context: { ...state.context, account: ledgerId },
    server: state.server ? { ...state.server, businessSettings: settings ? { ...settings,
      loadedForLedgerId: settings.loadedForLedgerId ? ledgerId : '' } : settings } : state.server };
}

/** Only authoritative entities already read from the API may supply ownership. */
export function commandLedger(state, kind, payload) {
  const taskId = payload.taskId || (kind === 'saveDemand' ? payload.id : '');
  const task = taskId && state.tasks.find(row => row.id === taskId);
  const ids = payload.purchaseIds?.length ? payload.purchaseIds : payload.purchaseId ? [payload.purchaseId] : [];
  const purchases = ids.map(id => state.purchases.find(row => row.id === id));
  if (ids.length && purchases.some(row => !row)) throw new Error('采购明细尚未读取，请重新打开单据。');
  const orderId = payload.orderId || payload.purchaseOrderId || payload.server?.id;
  const order = orderId && state.purchases.find(row => row.server?.id === orderId);
  const records = [...(task ? [task] : []), ...purchases, ...(order ? [order] : []), ...(payload.reminder ? [payload.reminder] : [])];
  if (taskId && !task) throw new Error('任务归属尚未读取，请重新打开任务。');
  const inherited = records.length ? singleLedger(records) : '';
  if (inherited && payload.ledgerId && payload.ledgerId !== inherited) throw new Error('不能修改已有单据的公司账套。');
  return requireOperationLedger(state, inherited || payload.ledgerId || (state.context.account !== 'all' ? state.context.account : ''));
}
