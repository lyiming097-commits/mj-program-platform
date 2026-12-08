import { normalizeTaskWorkflowValue, TASK_WORKFLOW_STATES, taskWorkflowStateMeta } from "./taskWorkflow.js";

// Match the server's human-content filter, including historical workflow notes.
const HUMAN_ACTIONS = new Set([
  "progress", "accepted", "completed", "returned", "archived", "abort_requested",
  "abort_approved", "abort_rejected", "aborted_by_creator", "restarted",
  "extension_requested", "extension_approved", "extension_rejected",
  "intervention_requested", "intervention_continued", "intervention_abandoned",
  "completed_directly", "withdrawn", "extension_withdrawn", "task_archived", "task_unarchived",
]);

export function isHumanProcessRecord(record) {
  return HUMAN_ACTIONS.has(record?.action)
    && /[^\s\u0085\u00a0\u1680\u2000-\u200f\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]/u.test(record?.contentText || "");
}

const recordTimeFormatter = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});

export function formatRecordTime(value) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return "—";
  return recordTimeFormatter.format(date).replaceAll("/", "-");
}

export function taskRecordActionClass(action) {
  if (["abort_requested", "abort_approved", "aborted_by_creator", "intervention_abandoned"].includes(action)) return "is-danger";
  if (["abort_rejected", "extension_rejected"].includes(action)) return "is-warning";
  if (["completed", "archived"].includes(action)) return "is-success";
  if (action === "progress") return "is-neutral";
  return "is-primary";
}

const historyStateLabels = new Map(TASK_WORKFLOW_STATES.map(state => [state.label, state.value]));
historyStateLabels.set("完成待确认", "pending_confirmation");
historyStateLabels.set("放弃待确认", "pending_confirmation");
historyStateLabels.set("已归档", "archived");
historyStateLabels.set("归档", "archived");
historyStateLabels.set("archived", "archived");

export function taskHistoryStage(item) {
  const details = item?.details || {};
  const change = item?.changes?.find(row => ["workflowState", "workflowStage", "workflow_state", "workflow_stage"].includes(row.field));
  const candidates = [
    item?.processRecord?.toState, item?.processRecord?.toStage,
    change?.after, details.after?.workflowState, details.after?.workflow_state,
    details.after?.workflowStage, details.after?.workflow_stage,
    details.workflowState, details.workflow_state, details.workflowStage, details.workflow_stage,
    details.before?.workflowState, details.before?.workflow_state,
    details.before?.workflowStage, details.before?.workflow_stage,
  ];
  for (const candidate of candidates) {
    const value = historyStateLabels.get(String(candidate || "").trim()) || normalizeTaskWorkflowValue(candidate, "");
    if (value) return taskWorkflowStateMeta(value);
  }
  // Missing history must not be assigned the task's present-day state.
  return { value: "unknown", label: "阶段未记录", tone: "neutral" };
}
