import { quantityUnits } from '../utils/quantities.js';

export function returnLinesError(lines, { stockReturn = false, requireLocation = true, available = null } = {}) {
  const selected = lines.filter(line => line.selected);
  if (!selected.length) return '请至少勾选一条可退明细';
  for (const line of selected) {
    let quantity;
    try { quantity = quantityUnits(line.quantity); }
    catch { return `${line.code}：请填写有效退回数量，最多六位小数`; }
    if (quantity <= 0n) return `${line.code}：退回数量必须大于零`;
    if (available && quantity > available(line)) return `${line.code}：退回数量超过可退数量`;
    if (stockReturn ? !line.balanceId : requireLocation && !line.locationId) return `${line.code}：请选择${stockReturn ? '原批次库存' : '退料库位'}`;
  }
  return '';
}
