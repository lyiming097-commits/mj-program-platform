import { quantityUnits } from '../utils/quantities.js';

const WITHHELD_PRODUCTION = new Set([
  '计划', '草稿', '未下达', '待下达', '待审核', '未审核', '待批准', '未批准',
  '撤回', '已撤回', '撤销', '已撤销', '撤销下达', '已撤销下达', '已撤回下达',
  '取消', '已取消', '取消下达', '已取消下达', '作废', '已作废',
  '关闭', '已关闭', '结案', '已结案', '驳回', '已驳回', '审核不通过', '审批不通过',
]);

export function productionTaskReleased(task) {
  return Boolean(task && !WITHHELD_PRODUCTION.has(task.sourceDocumentStatus)
    && (task.releasedDate || ['下达', '已下达'].includes(task.sourceDocumentStatus)));
}

export function upstreamEligibility(type, source, direction) {
  const server = source?.warehouseEligibility?.[direction];
  if (server) return server;
  let disabledReason = '';
  if (source?.sourceValid !== true) disabledReason = '来源已失效，仅可查看历史记录';
  else if (source.closedDate || source.sourceClosedFlag) disabledReason = '来源已关闭或生产任务已结案，仅可查看历史记录';
  else if (['purchase', 'outsourced'].includes(type) && source.sourceApprovalFlag == null) disabledReason = '来源审批信息缺失，不能登记收货';
  else if (['purchase', 'outsourced'].includes(type) && source.sourceApprovalFlag !== true) disabledReason = '来源尚未审批通过，不能登记收货';
  else if (type === 'production' && !productionTaskReleased(source)) disabledReason = '生产任务尚未有效下达或已撤销下达';
  else if (type === 'sales' && (source.approvalStatus !== '已通过' || !source.deliveryPushes?.some(push => push.sourceValid === true && String(push.sourceRevision) === String(source.revision)))) disabledReason = '销售来源未审批通过或等待当前版本有效下推';
  return { canWork: !disabledReason, disabledReason };
}

// The API is authoritative. This fallback supports existing in-memory projections
// of already loaded records without creating a second runtime source repository.
export function sourceVisible(state, type, source, direction) {
  const server = source.warehouseEligibility?.[direction];
  if (server) return server.visible === true;
  if (upstreamEligibility(type, source, direction).canWork) return true;
  const relation = {purchase:'purchaseOrderId', outsourced:'outsourcedOrderId', production:'productionTaskId', sales:'salesRequestId'}[type];
  const hasHistory = (state[direction] || []).some(row => String(row[relation]) === String(source.id));
  if (hasHistory) return true;
  if (type === 'production' && direction === 'outbound' && state.productionRequisitions?.some(row => String(row.taskId) === String(source.id))) return true;
  if (type === 'sales' && source.deliveryPushes?.length) return true;
  const lines = direction === 'outbound' && type === 'production' ? source.feedingLines : source.lines;
  const hasHistoricalProgress = (lines || []).some(line => [line.historicalReceived, line.progress?.received, line.progress?.issued,
    line.progress?.registered, line.progress?.pending].some(value => quantityUnits(value ?? '0') > 0n));
  if (hasHistoricalProgress) return true;
  return false;
}

export function salesEligibility(state, source, push) {
  const denied = disabledReason => ({canWork:false, disabledReason});
  if (!state.meta?.companyId || state.meta.companyId === 'all') return denied('全部公司仅供查看，请先选择具体公司再办理');
  if (!source || String(source.companyId) !== String(state.meta.companyId)) return denied('来源不属于当前公司或已变化');
  if (state.companies?.some(row => String(row.id) === String(source.companyId) && row.status !== '启用')) return denied('所属公司已停用');
  const eligibility = upstreamEligibility('sales', source, 'outbound');
  if (!eligibility.canWork) return denied(eligibility.disabledReason);
  if (push && (push.sourceValid !== true || String(push.sourceRevision) !== String(source.revision)
    || ['已出库', '已完成'].includes(push.status))) return denied('下推已撤回、版本已变化或已完成，仅可查看记录');
  return {canWork:true, disabledReason:''};
}
