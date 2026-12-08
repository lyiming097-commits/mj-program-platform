import { quantityUnits } from "../utils/quantities.js";
import { productionLineProgress } from "./receivingProgress.js";
import { productionTaskReleased } from "./productionFeedingEligibility.js";
import { upstreamEligibility } from './sourceAdmission.js';

// These are the existing register_receiving service's source conditions.
export function receivingEligibility(state, sourceType, source) {
  const denied = disabledReason => ({canWork: false, disabledReason});
  const companyId = state.meta?.companyId;
  if (!companyId || companyId === "all") return denied("全部公司仅供查看，请先选择具体公司再办理");
  if (!source) return denied("来源单据不存在或已变化，请重新加载");
  if (state.companies?.some(row => row.id === source.companyId && row.status === '停用')) return denied('所属公司已停用，不能登记收货');
  if (String(source.companyId) !== String(companyId)) return denied("来源不属于当前公司，请切换公司后办理");
  const server = source.warehouseEligibility?.inbound;
  if (server) return {canWork:server.canWork === true, disabledReason:server.disabledReason || ''};
  const upstream = upstreamEligibility(sourceType, source, 'inbound');
  if (!upstream.canWork) return denied(upstream.disabledReason);
  if (source.sourceValid !== true) return denied("来源已失效，仅可查看历史记录");
  if (source.closedDate || source.sourceClosedFlag) return denied(sourceType === "production" ? "生产任务已结案，仅可查看历史记录" : "来源已关闭，仅可查看历史记录");
  if (sourceType === "production" && !productionTaskReleased(source)) return denied("生产任务尚未有效下达，不能登记完工");
  const remaining = (source.lines || []).some(line => quantityUnits(sourceType === "production"
    ? productionLineProgress(state, source, line).remaining : (line.progress?.remaining ?? line.quantity ?? "0")) > 0n);
  if (!remaining) return denied("来源额度已用完；待质检、待上架数量也占用额度，请在关联记录中继续办理");
  return {canWork: true, disabledReason: ""};
}
