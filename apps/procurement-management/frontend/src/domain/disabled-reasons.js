
import { taskResponsibilityReason } from './task-responsibility.js';
/** A read-only view must explain its scope without guessing a missing role. */
export function readOnlyReason(state) {
  const account = state?.context?.account;
  if (account === "all" && false) return "全部账套仅供汇总查看，请先选择具体账套。";
  if (state && !account) return "请先选择有效账套，再执行此操作。";
  if (state?.server && state.server.businessSettings?.loadedForLedgerId !== account) {
    return "采购设置尚未加载完成，请等待或重新加载采购设置。";
  }
  return "当前页面为只读状态，无法执行此操作。";
}

/** Shared task restrictions; product-specific action reasons stay with the product. */
export function taskEditReason(state, task, detail, nodeId, writable) {
  if (!writable) return readOnlyReason(state);
  if (nodeId === "purchase" && taskResponsibilityReason(state)) return taskResponsibilityReason(state);
  const archive = detail?.taskFlow?.archive;
  if (archive?.archivedAt || archive?.status === "completed" || task?.stage === "completed") {
    return "任务已归档，不能再修改执行记录。";
  }
  if (!task?.receivedAt) return "请先接收待办理的产品，再办理此节点。";
  const node = detail?.taskFlow?.nodes?.find(row => row.id === nodeId)
    || detail?.nodes?.find(row => row.id === nodeId);
  return `当前账号没有${node?.label || node?.title || "该"}节点的办理权限。`;
}
