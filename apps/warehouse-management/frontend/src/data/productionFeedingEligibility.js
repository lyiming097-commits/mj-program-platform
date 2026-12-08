import { quantityText, quantityUnits } from "../utils/quantities.js";
import { productionTaskReleased, upstreamEligibility } from './sourceAdmission.js';
export { productionTaskReleased } from './sourceAdmission.js';

const ACTIVE_STATES = {
  草稿: ["save", "prepare", "defer"],
  待补领: ["save", "prepare", "defer"],
  待实领: ["post", "reopen", "defer"],
};

// Prefer server facts. The fallback only counts posted issues, never output receipts.
export function feedingDemandProgress(state, task, line) {
  if (line.progress) return { issued: line.progress.issued ?? "0", remaining: line.progress.remaining ?? "0" };
  const issued = (state.outbound || [])
    .filter(row => row.productionTaskId === task.id && row.stockPosted)
    .flatMap(row => row.items || [])
    .filter(row => row.feedingLineId === line.id)
    .reduce((sum, row) => sum + quantityUnits(row.quantity), 0n);
  const remaining = quantityUnits(line.quantity) - issued;
  return { issued: quantityText(issued), remaining: quantityText(remaining > 0n ? remaining : 0n) };
}

export function productionFeedingEligibility(state, task, { requisition, lineIds, action } = {}) {
  const denied = disabledReason => ({ canWork: false, disabledReason });
  const companyId = state.meta?.companyId;
  if (!companyId || companyId === "all") return denied("全部公司仅供查看，请先选择具体公司再办理");
  if (!task) return denied("生产任务不存在或已变化，请重新加载");
  if (String(task.companyId) !== String(companyId)) return denied("来源不属于当前公司，请切换公司后办理");
  if (state.companies?.some(row => String(row.id) === String(companyId) && row.status !== "启用")) return denied("所属公司已停用，不能办理领料");
  const upstream = upstreamEligibility('production', task, 'outbound');
  if (!upstream.canWork && !(requisition && upstream.reasonCode === 'QUOTA_EXHAUSTED')) return denied(upstream.disabledReason);
  if (task.sourceValid !== true) return denied("来源已失效，仅可查看历史记录");
  if (task.feedingSourceValid === false) return denied("生产投料来源已失效，请核对采购任务");
  if (task.closedDate || task.sourceClosedFlag) return denied("生产任务已结案，仅可查看历史记录");
  if (!productionTaskReleased(task)) return denied("生产任务尚未有效下达，不能办理领料");

  if (requisition) {
    if (String(requisition.taskId) !== String(task.id) || String(requisition.companyId) !== String(companyId)) return denied("领料单与来源或公司不一致，请重新加载");
    // Current task responses do not always expose their revision. In that
    // contract the server's availableActions remains the version authority.
    if (requisition.sourceRevision != null && task.revision != null && String(requisition.sourceRevision) !== String(task.revision)) return denied("生产任务版本已变化，请重新核对来源；原草稿保留");
    const permitted = ACTIVE_STATES[requisition.status] || [];
    const actions = (requisition.availableActions || []).filter(value => permitted.includes(value));
    if (!(action ? actions.includes(action) : actions.length)) return denied("当前领料单不可推进，请重新核对来源及可用操作；原草稿保留");
  } else {
    // The paged source list has no requisition cache. Permit opening the source;
    // manual generation stays blocked after its related documents are loaded.
    if (task.feedingManaged && lineIds !== undefined && !activeProductionRequisition(state, task.id)) return denied('采购材料预留正在等待关联库存，领料单将自动生成；请等待补领');
    const lines = task.feedingLines || [];
    const selected = lineIds === undefined ? lines : lines.filter(line => lineIds.includes(line.id));
    if (!selected.length) return denied("请选择具有剩余需求的生产投料明细");
    if (lineIds !== undefined && (new Set(lineIds).size !== selected.length || selected.some(line => quantityUnits(feedingDemandProgress(state, task, line).remaining) <= 0n))) return denied("所选投料明细已变化或无剩余需求，请重新核对");
    if (!selected.some(line => quantityUnits(feedingDemandProgress(state, task, line).remaining) > 0n)) return denied("投料已无剩余需求，请查看领料历史记录");
  }
  return { canWork: true, disabledReason: "" };
}

export function activeProductionRequisition(state, taskId) {
  return (state.productionRequisitions || []).find(row => row.taskId === taskId && Object.hasOwn(ACTIVE_STATES, row.status));
}
