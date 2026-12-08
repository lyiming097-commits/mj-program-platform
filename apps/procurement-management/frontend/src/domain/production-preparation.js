import { formatDecimal } from './stock-quantity.js';
import { decimal, scaled } from '../data/server/decimals.js';
import { outsourcingQuantity, isOutsourcePlanSaved } from './outsourcing-stock.js';
import { activeProductionDispatch, productionDispatchRows, productionDispatchStatus } from './production-dispatch.js';

const valid = value => /^\d+(?:\.\d{1,6})?$/.test(String(value)) ? scaled(value) : 0n;
export const productionFormat = value => formatDecimal(value, '0', { grouped: true });
export const productionPendingIssue = (part, execution) => execution?.executionAuthority !== 'scheduling'
  && !(execution?.productionLineIds?.length && execution.productionLineIds.every(id =>
    productionDispatchRows(execution).some(row => row.productionLineId === id && activeProductionDispatch(row))))
  && Boolean(part.productionId && !part.locked && !execution?.workshops?.length);
export const productionQuantity = (part, plan) => part.action === 'outsource'
  ? outsourcingQuantity(part, plan) : decimal(valid(part.quantity) + valid(part.reserveQuantity));
export function isProductionPlanSaved(part) {
  if (part.action !== 'production' || !part.productionId) return false;
  try {
    return scaled(part.quantity) > 0n && scaled(part.quantity) === scaled(part.savedProductionQuantity)
      && scaled(part.reserveQuantity) === scaled(part.savedProductionReserveQuantity);
  } catch {
    return false;
  }
}
export const productionRemaining = (part, execution) => {
  const total = part.action === 'outsource' && part.purchaseId
    ? valid(part.committedQuantity) + valid(part.savedOutsourceExtraQuantity) : valid(productionQuantity(part));
  const remaining = total - valid(execution?.completedQuantity);
  return decimal(remaining > 0n ? remaining : 0n);
};

export function productionExecution(executions, part) {
  const matches = executions.filter(row => row.taskProductId === part.taskProductId && row.splitKey === part.splitKey
    && row.sourceKey === part.sourceKey && row.itemId === part.itemId);
  // A refreshed BOM may have a new line ID. Retain facts from its existing execution.
  return matches.find(row => row.lineId === part.id && row.statuses.length)
    || matches.find(row => row.statuses.length) || executions.find(row => row.lineId === part.id) || null;
}

export function productionStatus(part, execution) {
  const total = part.sourceType === 'outsource' && part.purchaseId && part.committedQuantity != null
    ? valid(part.committedQuantity) + valid(part.savedOutsourceExtraQuantity) : valid(productionQuantity(part));
  const completed = valid(execution?.completedQuantity);
  const workshops = execution?.workshops || [], statuses = execution?.statuses || [];
  if (part.sourceType === 'outsource') {
    if (!part.purchaseId && !valid(part.committedQuantity) && part.suggestedOutsourceQuantity != null
      && !valid(productionQuantity(part))) return isOutsourcePlanSaved(part) ? '库存计划已保存' : '库存可覆盖';
    if (total > 0n && completed >= total) return '加工完成';
    if (completed > 0n) return '部分加工完成';
    if (statuses.includes('ordered')) return '已下发';
    if (statuses.includes('approved')) return '审批通过，待下发';
    if (statuses.includes('pending')) return '合同审批中';
    return part.purchaseId ? '委外合同待提交' : part.prePurchase ? '已登记，待制委外单' : '待登记委外';
  }
  const dispatchStatus = productionDispatchStatus(execution);
  if (dispatchStatus === '撤回核验中') return dispatchStatus;
  if (valid(execution?.manualCompletedQuantity) > 0n) return total > 0n && completed >= total ? '已确认完工' : '部分完工（人工登记）';
  if (workshops.some(row => row.cycle > 1 && !['done', 'handed_off'].includes(row.status))) return '不合格返工';
  if (workshops.length && workshops.every(row => row.status === 'handed_off')) return '交接完成';
  if (total > 0n && completed >= total) return '生产完成，等待交接';
  if (completed > 0n) return '部分完成';
  if (statuses.includes('running')) return '生产中';
  if (statuses.includes('scheduled')) return '待生产';
  if (dispatchStatus && dispatchStatus !== '已下发，生产端已接收') return dispatchStatus;
  if (workshops.length) return '已下发，待生产';
  if (dispatchStatus) return dispatchStatus;
  return part.productionId || execution?.productionOrderIds?.length ? '待下发生产任务' : '未开始生产';
}

export function productionProcess(part, execution) {
  const workshops = [...new Set((execution?.workshops || []).map(row => row.workshopName))];
  return (workshops.length ? workshops : part.workshopProcess || []).join('、') || '未配置';
}
