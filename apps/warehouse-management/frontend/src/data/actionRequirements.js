import { quantityUnits } from '../utils/quantities.js';
import { validateManualLines, validateTransferLines } from './batchEditing.js';

// Only inputs used by the current action participate. Optional snapshots and
// convenience controls must not prevent a valid workflow from continuing.
export function actionInputError(state, action, draft, record) {
  if (['inbound', 'outbound', 'other-inbound', 'other-outbound', 'transfer-outbound'].includes(action)) return validateManualLines(state, draft);
  if (action === 'transfer') return validateTransferLines(state, draft);
  if (action === 'scan') return String(draft.barcodeText || '').trim() ? '' : '请输入或扫描条码';
  if (action === 'count') return draft.warehouse ? '' : '请选择盘点仓库';
  if (action === 'adjust') {
    if (!draft.stockId) return '请选择库存位置与批次';
    try { return quantityUnits(draft.quantity) === 0n ? '请填写非零调整数量' : ''; }
    catch { return '请填写有效的调整数量，最多六位小数'; }
  }
  if (action === 'putaway') return record?.items?.some(line => !draft.locations?.[line.id || line.code]) ? '请逐行选择上架库位' : '';
  if (action === 'arrival') {
    for (const line of record?.items || []) {
      const id = line.id || line.code;
      try { if (!String(draft.quantities?.[id] ?? '').trim() || quantityUnits(draft.quantities[id]) < 0n) return '请逐行填写非负实到数量（无到货填 0）'; }
      catch { return '实到数量须为最多六位小数的有效数值'; }
      if (!String(draft.batches?.[id] || '').trim()) return '请逐行填写实际批次';
    }
    return '';
  }
  if (action === 'purchase' || ['production-inbound', 'production-outbound', 'sales-outbound', 'outsourced-inbound', 'return-inbound'].includes(action)) {
    if (!(action === 'purchase' ? draft.orderId : draft.sourceId)) return '请选择来源单据';
    if (!draft.warehouse) return '请选择办理仓库';
    const lines = action === 'purchase' ? (draft.lines || []).filter(line => line.selected) : draft.items || [];
    if (!lines.length) return '请至少选择一条可办理明细';
    for (const line of lines) {
      try { if (quantityUnits(line.quantity) <= 0n) return '请填写大于零的办理数量'; }
      catch { return '办理数量须为最多六位小数的有效数值'; }
      if (action.endsWith('outbound') ? !line.stockId : !line.location) return '请逐行选择库存批次或上架库位';
    }
  }
  return '';
}
