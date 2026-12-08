import { taskPermissionsMatchMode } from "./taskAdministratorMode.js";

const text = (value) => String(value ?? "").trim();

export const TASK_WORKFLOW_STAGES = Object.freeze([
  { value: "processing", label: "进行中", tone: "primary", cardTone: "processing" },
  { value: "pending_confirmation", label: "待确认", tone: "warning", cardTone: "completion" },
  { value: "completed", label: "已完成", tone: "success", cardTone: "completed" },
  { value: "terminated", label: "已终止", tone: "danger", cardTone: "terminated" },
]);

export const TASK_WORKFLOW_STATES = Object.freeze([
  { value: "unassigned", label: "未分配", tone: "neutral", cardTone: "unassigned" },
  { value: "pending_acceptance", label: "待接收", tone: "warning", cardTone: "acceptance" },
  { value: "not_started", label: "待开始", tone: "neutral", cardTone: "pending" },
  ...TASK_WORKFLOW_STAGES.flatMap(stage => stage.value === "completed"
    ? [{ value: "leader_intervention", label: "领导介入", tone: "intervention", cardTone: "intervention" }, stage]
    : [stage]),
]);

// Confirmation remains one persisted stage; display choices distinguish the
// submission without changing API transitions or the authorized actions.
export const TASK_WORKFLOW_DISPLAY_STATES = Object.freeze([...TASK_WORKFLOW_STATES.flatMap(state => (
  state.value === "pending_confirmation" ? [
    { ...state, value: "completion_confirmation", label: "完成待确认", tone: "success" },
    { ...state, value: "termination_confirmation", label: "终止待确认", tone: "danger", cardTone: "abandon" },
  ] : [state]
)), { value: "archived", label: "已归档", tone: "neutral", cardTone: "archived" }]);

export function expandTaskWorkflowDisplayStates(values = []) {
  return [...new Set(values.flatMap(value => value === "pending_confirmation"
    ? ["completion_confirmation", "termination_confirmation"] : [value]))];
}

export const TASK_INTERVENTION_REPLY = "intervention_reply";
export const TASK_INTERVENTION_DECISIONS = Object.freeze(["intervention_continued", "intervention_abandoned"]);
const interventionReplyMeta = Object.freeze({ label: "批复意见", fieldLabel: "处理意见", contentRequired: true });

export const TASK_WORKFLOW_ACTIONS = Object.freeze({
  accepted: {
    label: "接收任务",
    fieldLabel: "接收说明",
    submitLabel: "确认接收",
    successLabel: "任务已接收",
    tone: "primary",
  },
  progress: {
    label: "登记处理",
    fieldLabel: "处理进展",
    submitLabel: "提交登记",
    successLabel: "处理记录已保存",
    tone: "secondary",
  },
  completed: {
    label: "提交完成",
    fieldLabel: "完成说明",
    submitLabel: "提交完成",
    successLabel: "任务已提交确认",
    tone: "primary",
    buttonTone: "success",
  },
  completed_directly: {
    label: "完成", fieldLabel: "完成说明", submitLabel: "完成",
    successLabel: "任务已完成", tone: "primary", buttonTone: "success",
  },
  withdrawn: {
    label: "撤回", fieldLabel: "撤回说明", submitLabel: "确认撤回",
    successLabel: "本次提交已撤回", tone: "secondary",
  },
  extension_withdrawn: {
    label: "撤回延期", fieldLabel: "撤回说明", submitLabel: "确认撤回",
    successLabel: "延期申请已撤回", tone: "secondary",
  },
  returned: {
    label: "退回处理",
    fieldLabel: "退回原因",
    submitLabel: "确认退回",
    successLabel: "任务已退回处理",
    tone: "secondary",
    buttonTone: "warning",
  },
  archived: {
    label: "确认完成",
    fieldLabel: "确认说明",
    submitLabel: "确认完成",
    successLabel: "任务已完成",
    tone: "primary",
    buttonTone: "success",
  },
  restarted: {
    label: "重启任务",
    fieldLabel: "重启说明",
    submitLabel: "重启任务",
    successLabel: "任务已重启",
    tone: "primary",
    buttonTone: "warning",
  },
  task_archived: {
    label: "归档", submitLabel: "归档", successLabel: "任务已归档", tone: "warning",
  },
  task_unarchived: {
    label: "取消归档", submitLabel: "取消归档", successLabel: "任务已取消归档", tone: "warning",
  },
  abort_requested: {
    label: "申请终止",
    fieldLabel: "申请原因",
    submitLabel: "提交申请",
    successLabel: "终止申请已提交",
    tone: "danger",
    buttonTone: "warning",
  },
  abort_approved: {
    label: "确认终止",
    fieldLabel: "确认意见",
    submitLabel: "确认终止",
    successLabel: "任务已终止",
    tone: "danger",
  },
  abort_rejected: {
    label: "拒绝",
    fieldLabel: "拒绝原因",
    submitLabel: "拒绝终止",
    successLabel: "终止申请已拒绝",
    tone: "secondary",
    buttonTone: "warning",
  },
  aborted_by_creator: {
    label: "终止任务",
    fieldLabel: "终止原因",
    submitLabel: "确认终止",
    successLabel: "任务已终止",
    tone: "danger",
  },
  extension_requested: {
    label: "申请延期", fieldLabel: "延期说明", submitLabel: "提交延期申请",
    successLabel: "延期申请已提交", tone: "secondary", requiresDate: true,
  },
  extension_approved: {
    label: "同意延期", fieldLabel: "审批意见", submitLabel: "同意延期",
    successLabel: "延期申请已同意", tone: "primary",
  },
  extension_rejected: {
    label: "拒绝延期", fieldLabel: "拒绝原因", submitLabel: "拒绝延期",
    successLabel: "延期申请已拒绝", tone: "danger", contentRequired: true,
  },
  intervention_requested: {
    label: "申请领导介入", fieldLabel: "介入说明", submitLabel: "申请介入",
    successLabel: "领导介入申请已提交", tone: "secondary", contentRequired: true,
  },
  intervention_continued: {
    label: "支持继续", fieldLabel: "处理意见", submitLabel: "支持继续",
    successLabel: "继续处理意见已记录", tone: "primary", contentRequired: true,
  },
  intervention_abandoned: {
    label: "支持终止", fieldLabel: "处理意见", submitLabel: "支持终止",
    successLabel: "终止处理意见已记录", tone: "danger", contentRequired: true,
  },
});

const WORKFLOW_STATE_ALIASES = Object.freeze({
  review: "pending_confirmation",
  pending: "pending_confirmation",
  todo: "processing",
  pending_start: "not_started",
  not_started: "not_started",
  doing: "processing",
  in_progress: "processing",
  completion_pending: "pending_confirmation",
  completed_pending: "pending_confirmation",
  pending_completion: "pending_confirmation",
  archived: "completed",
  done: "completed",
  aborted: "terminated",
  pending_abandon: "pending_confirmation",
  pending_abort: "pending_confirmation",
  abandon_pending: "pending_confirmation",
});

const STATE_BY_VALUE = new Map(TASK_WORKFLOW_STATES.map((state) => [state.value, state]));
const STAGE_BY_VALUE = new Map(TASK_WORKFLOW_STAGES.map((stage) => [stage.value, stage]));
const ACTION_VALUES = new Set(Object.keys(TASK_WORKFLOW_ACTIONS));
const ACTIONS_BY_STATE = Object.freeze({
  unassigned: Object.freeze(["progress", "aborted_by_creator"]),
  pending_acceptance: Object.freeze(["accepted", "progress", "abort_requested", "aborted_by_creator"]),
  not_started: Object.freeze(["completed", "progress", "abort_requested", "aborted_by_creator"]),
  processing: Object.freeze([
    "completed",
    "progress",
    "abort_requested",
    "aborted_by_creator",
  ]),
  pending_confirmation: Object.freeze([
    "returned",
    "archived",
    "abort_approved",
    "abort_rejected",
    "progress",
    "abort_requested",
    "aborted_by_creator",
  ]),
  // The display state does not confer the leader's decision permissions.
  // Current services supply the original stage's authorized action list.
  leader_intervention: Object.freeze(["progress"]),
  completed: Object.freeze(["restarted"]),
  terminated: Object.freeze(["restarted"]),
});

const DATE_ONLY_PATTERN = /^\d{4}-(0[1-9]|1[0-2])-([0-2]\d|3[01])$/;
let businessDateFormatter;

export function taskWorkflowTodayDateOnly(now = new Date()) {
  try {
    businessDateFormatter ||= new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
    const parts = businessDateFormatter.formatToParts(now);
    const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
    if (values.year && values.month && values.day) {
      return `${values.year}-${values.month}-${values.day}`;
    }
  } catch {
    // Older embedded browsers may not expose IANA time zones. Their local
    // calendar date is still safer than blocking workflow rendering.
  }
  return [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0"),
  ].join("-");
}

function dateOnly(value) {
  const normalized = text(value).slice(0, 10);
  return DATE_ONLY_PATTERN.test(normalized) ? normalized : "";
}

export function normalizeTaskPendingAction(value) {
  const normalized = text(value).toLowerCase();
  return ["complete", "terminate"].includes(normalized) ? normalized : "";
}

export function normalizeTaskWorkflowValue(value, fallback = "processing") {
  const rawValue = text(value).toLowerCase();
  const normalized = WORKFLOW_STATE_ALIASES[rawValue] || rawValue;
  return STATE_BY_VALUE.has(normalized) ? normalized : fallback;
}

export function normalizeTaskWorkflowStage(item = {}) {
  const rawStage = item.workflowStage
    ?? item.workflow_stage
    ?? item.status;
  const normalized = normalizeTaskWorkflowValue(rawStage);
  if (normalized === "not_started") return "processing";
  return STAGE_BY_VALUE.has(normalized) ? normalized : "processing";
}

export function hasExternalWorkflow(item) {
  return (item?.recordOrigin ?? item?.record_origin) === "external" || Boolean(item?.external);
}

export function taskAcceptanceSupported(item = {}) {
  if (item.acceptanceSupported === false || hasExternalWorkflow(item) || item.archiveSnapshot) return false;
  return ["pending_acceptance", "accepted", "unassigned"].includes(
    text(item.acceptanceState ?? item.acceptance_state),
  );
}

export function taskDeadlineWorkflowSupported(item = {}) {
  return item.deadlineWorkflowSupported === true && !hasExternalWorkflow(item) && !item.archiveSnapshot;
}

export function taskCompletionDateDay(value) {
  const normalized = text(value);
  if (!DATE_ONLY_PATTERN.test(normalized)) return null;
  const [year, month, day] = normalized.split("-").map(Number);
  if (year < 1) return null;
  const parsed = new Date(0);
  parsed.setUTCFullYear(year, month - 1, day);
  parsed.setUTCHours(0, 0, 0, 0);
  if (parsed.getUTCFullYear() !== year || parsed.getUTCMonth() !== month - 1 || parsed.getUTCDate() !== day) return null;
  return parsed.getTime() / 86400000;
}

export function taskCompletionDelayDays(promised, required) {
  const promisedDay = taskCompletionDateDay(promised), requiredDay = taskCompletionDateDay(required);
  return promisedDay === null || requiredDay === null ? null : Math.max(0, promisedDay - requiredDay);
}

export function normalizeTaskAcceptanceState(item = {}) {
  // A missing contract belongs to an older service. It must not create a new
  // acceptance obligation or expose an action the service cannot persist.
  return taskAcceptanceSupported(item) ? text(item.acceptanceState ?? item.acceptance_state) : "accepted";
}

export function taskScheduleState(item = {}, today = taskWorkflowTodayDateOnly()) {
  const startDate = dateOnly(item.startDate ?? item.start_date);
  const comparisonDate = dateOnly(today) || taskWorkflowTodayDateOnly();
  return !startDate || startDate > comparisonDate ? "not_started" : "processing";
}

export function normalizeTaskWorkflowState(
  item = {},
  workflowStage = normalizeTaskWorkflowStage(item),
  today = taskWorkflowTodayDateOnly(),
) {
  const hasPendingRequest = item.hasPendingAbandonRequest
    ?? item.has_pending_abandon_request
    ?? item.hasPendingAbortRequest
    ?? item.has_pending_abort_request;
  const pendingAction = normalizeTaskPendingAction(item.pendingAction ?? item.pending_action);
  const rawState = text(item.workflowState ?? item.workflow_state).toLowerCase();
  const normalizedState = normalizeTaskWorkflowValue(rawState, workflowStage);

  // Archive records keep their saved state, independent of today's rules.
  if (item.archiveSnapshot) return normalizedState;
  if (hasExternalWorkflow(item)) {
    return normalizeTaskWorkflowValue(rawState || item.external?.status || item.status, workflowStage);
  }

  // Terminal stages are authoritative even if a rolling deployment leaves a
  // stale confirmation marker in the payload.
  if (["completed", "terminated"].includes(normalizedState)) return normalizedState;
  if (["completed", "terminated"].includes(workflowStage)) return workflowStage;

  const intervention = item.leaderIntervention ?? item.leader_intervention;
  const hasInterventionContract = intervention && typeof intervention === "object" && !Array.isArray(intervention);
  const request = hasInterventionContract ? intervention.pending : null;
  const taskId = text(item.taskId ?? item.task_id ?? item.entityId ?? item.id);
  const requestTaskId = text(request?.taskId ?? request?.task_id);
  const pendingIntervention = request && typeof request === "object" && !Array.isArray(request)
    && text(request.id ?? request.requestId ?? request.request_id)
    && (!text(request.status) || text(request.status).toLowerCase() === "pending")
    && (!requestTaskId || !taskId || requestTaskId === taskId);
  // Old full payloads imply pending through this slot; current summaries can
  // supply only the derived state. An explicit cleared/resolved slot wins over
  // a stale display state so the original workflow stage becomes visible again.
  if (pendingIntervention || (!hasInterventionContract && normalizedState === "leader_intervention")) {
    return "leader_intervention";
  }

  if (
    hasPendingRequest === true
    || pendingAction
    || ["completion_pending", "completed_pending", "pending_completion", "pending_abandon", "pending_abort", "abandon_pending"].includes(rawState)
  ) return "pending_confirmation";

  if (workflowStage === "pending_confirmation") {
    // During a rolling deployment, the retired initial stage can still arrive
    // with the old accepted action. Treat it as an active task and derive its
    // display stage from the start date.
    const actions = item.availableProcessActions ?? item.available_process_actions;
    if (!Array.isArray(actions) || !actions.includes("accepted")) return "pending_confirmation";
  } else if (normalizedState === "pending_confirmation") {
    return normalizedState;
  }

  const acceptanceState = normalizeTaskAcceptanceState(item);
  if (acceptanceState !== "accepted") return acceptanceState;
  return taskScheduleState(item, today);
}

export function taskWorkflowStateMeta(value) {
  const display = TASK_WORKFLOW_DISPLAY_STATES.find(state => state.value === value);
  if (display) return display;
  const normalized = normalizeTaskWorkflowValue(value);
  return STATE_BY_VALUE.get(normalized) || STATE_BY_VALUE.get("processing");
}

export function taskWorkflowDisplayState(item = {}, today = taskWorkflowTodayDateOnly()) {
  const state = normalizeTaskWorkflowState(item, undefined, today);
  if (isTaskArchived(item) && ["completed", "terminated"].includes(state)) return "archived";
  if (state !== "pending_confirmation") return state;
  const action = normalizeTaskPendingAction(item.pendingAction ?? item.pending_action);
  const raw = text(item.workflowState ?? item.workflow_state).toLowerCase();
  const terminating = action === "terminate" || (!action && (item.hasPendingAbandonRequest === true
    || item.has_pending_abandon_request === true || item.hasPendingAbortRequest === true
    || item.has_pending_abort_request === true || ["pending_abandon", "pending_abort", "abandon_pending"].includes(raw)));
  return terminating ? "termination_confirmation" : "completion_confirmation";
}

export function taskWorkflowDisplayLabel(item = {}, today = taskWorkflowTodayDateOnly()) {
  const state = taskWorkflowDisplayState(item, today);
  if (state === "archived") return "归档";
  const label = taskWorkflowStateMeta(state).label;
  if (state === "leader_intervention") {
    const pending = (item.leaderIntervention ?? item.leader_intervention)?.pending;
    const leaderName = text(pending?.interventionName ?? pending?.intervention_name
      ?? item.leaderInterventionName ?? item.leader_intervention_name);
    if (leaderName) return `${label} · ${leaderName}`;
  }
  return label;
}

export function isTaskArchived(item = {}) {
  return (item.isArchived ?? item.is_archived) === true && isTaskWorkflowTerminal(item);
}

// Filtering groups archived tasks together; their visual style keeps the
// original terminal outcome, including the title, checkmark and completion date.
export function taskWorkflowCardMeta(item = {}, today = taskWorkflowTodayDateOnly()) {
  const state = taskWorkflowDisplayState(item, today);
  return state === "archived"
    ? { ...taskWorkflowStateMeta(normalizeTaskWorkflowState(item, undefined, today)), value: state, label: "归档" }
    : taskWorkflowStateMeta(state);
}

export function taskWorkflowActionMeta(action) {
  const normalized = text(action).toLowerCase();
  return normalized === TASK_INTERVENTION_REPLY ? interventionReplyMeta : TASK_WORKFLOW_ACTIONS[normalized] || null;
}

export function taskWorkflowActionColor(action) {
  const normalized = text(action).toLowerCase();
  if (normalized === "transfer") return "transfer";
  if (["completed", "completed_directly", "archived"].includes(normalized)) return "completion";
  if (["extension_approved", "intervention_continued"].includes(normalized)) return "positive";
  if (["abort_requested", "abort_approved", "aborted_by_creator", "extension_rejected", "intervention_abandoned"].includes(normalized)) return "danger";
  if (normalized.startsWith("extension_") || ["returned", "withdrawn", "task_archived", "task_unarchived"].includes(normalized)) return "extension";
  if (normalized.startsWith("intervention_")) return "intervention";
  return "default";
}

export function taskWorkflowActionRequiresDialog(action, task = {}) {
  const normalizedAction = text(action).toLowerCase();
  if (["withdrawn", "extension_withdrawn", "task_archived", "task_unarchived"].includes(normalizedAction)) return false;
  if (["progress", "accepted"].includes(normalizedAction)) return true;
  if (normalizedAction.startsWith("extension_") || normalizedAction.startsWith("intervention_")) return true;
  return normalizedAction === "completed" && task?.completionRequiresReview === true;
}

export function normalizeTaskProcessActions(value) {
  if (!Array.isArray(value)) return [];
  return [...new Set(value
    .map((action) => text(action).toLowerCase())
    .filter((action) => ACTION_VALUES.has(action)))];
}

export function isTaskWorkflowTerminal(task = {}) {
  const state = normalizeTaskWorkflowValue(task?.workflowState ?? task?.workflow_state, "");
  const stage = normalizeTaskWorkflowStage(task || {});
  return ["completed", "terminated"].includes(state) || ["completed", "terminated"].includes(stage);
}

// Older service responses can retain permissions that no longer apply to a
// task's state. This only narrows supplied capabilities; it never grants an action.
export function taskAllowedProcessActions(task = {}) {
  if (!taskPermissionsMatchMode(task)) return [];
  const actions = normalizeTaskProcessActions(task?.availableProcessActions ?? task?.available_process_actions);
  if (isTaskWorkflowTerminal(task)) return actions.filter(action => action === "restarted" || action === "progress"
    || action === (isTaskArchived(task) ? "task_unarchived" : "task_archived"));
  const unassigned = normalizeTaskAcceptanceState(task || {}) === "unassigned"
    || normalizeTaskWorkflowValue(task?.workflowState ?? task?.workflow_state, "") === "unassigned";
  return actions.filter(action => !["task_archived", "task_unarchived"].includes(action)
    && (!unassigned || action !== "intervention_requested"));
}

export function taskWorkflowActionsForState(value) {
  const state = normalizeTaskWorkflowValue(value);
  return [...(ACTIONS_BY_STATE[state] || [])];
}

export function normalizePendingAbandonRequest(item = {}) {
  if (!item || typeof item !== "object" || Array.isArray(item)) return null;
  const requestId = text(item.id ?? item.requestId ?? item.request_id);
  if (!requestId) return null;
  return {
    id: requestId,
    taskId: text(item.taskId ?? item.task_id),
    requestedByUserId: text(
      item.requestedByUserId
        ?? item.requested_by_user_id
        ?? item.actorUserId
        ?? item.actor_user_id,
    ),
    requestedByName: text(
      item.requestedByName
        ?? item.requested_by_name
        ?? item.actorName
        ?? item.actor_name,
    ) || "负责人",
    requestedAt: text(item.requestedAt ?? item.requested_at ?? item.createdAt ?? item.created_at),
    reasonHtml: String(
      item.reasonHtml
        ?? item.reason_html
        ?? item.contentHtml
        ?? item.content_html
        ?? "",
    ),
    reasonText: text(
      item.reasonText
        ?? item.reason_text
        ?? item.contentText
        ?? item.content_text,
    ),
  };
}

export function normalizeTaskProcessRecord(item = {}) {
  // "archived" was historically an alias for completed in task payloads;
  // new history explicitly records the separate global archive transition.
  const historyState = (value, fallback) => value === "archived" ? value : normalizeTaskWorkflowValue(value, fallback);
  const fromStage = historyState(
    item.fromStage ?? item.from_stage,
    "",
  );
  const toStage = historyState(
    item.toStage ?? item.to_stage,
    "",
  );
  const fromState = historyState(
    item.fromState ?? item.from_state ?? fromStage,
    fromStage,
  );
  const toState = historyState(
    item.toState ?? item.to_state ?? toStage,
    toStage,
  );
  return {
    id: text(item.id ?? item.recordId ?? item.record_id),
    taskId: text(item.taskId ?? item.task_id),
    action: text(item.action).toLowerCase(),
    actionLabel: text(item.actionLabel ?? item.action_label),
    fromStage,
    fromStageLabel: fromStage ? taskWorkflowStateMeta(fromStage).label : "阶段未记录",
    toStage,
    toStageLabel: toStage ? taskWorkflowStateMeta(toStage).label : "阶段未记录",
    fromState,
    fromStateLabel: fromState ? taskWorkflowStateMeta(fromState).label : "阶段未记录",
    toState,
    toStateLabel: toState ? taskWorkflowStateMeta(toState).label : "阶段未记录",
    contentHtml: String(item.contentHtml ?? item.content_html ?? ""),
    contentText: text(item.contentText ?? item.content_text),
    actorUserId: text(item.actorUserId ?? item.actor_user_id),
    actorName: text(item.actorName ?? item.actor_name ?? item.actorUserId ?? item.actor_user_id) || "系统",
    createdAt: text(item.createdAt ?? item.created_at),
    taskVersion: Number(item.taskVersion ?? item.task_version ?? 0) || 0,
  };
}
