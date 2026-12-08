import { isTaskWorkflowTerminal, normalizeTaskWorkflowState, taskAllowedProcessActions,
  TASK_INTERVENTION_DECISIONS, TASK_INTERVENTION_REPLY, taskWorkflowActionMeta } from "./taskWorkflow.js";
import { taskPermissionsMatchMode } from "./taskAdministratorMode.js";

export const taskCardAssignmentKey = Symbol("task-card-assignment");
export const taskCardViewerKey = Symbol("task-card-viewer");

// Structural identity always uses nodeId. Presentation never changes keys,
// selection, children or the clipboard's reference to an occurrence.
export function isLabelNode(node) {
  return node?.kind === "category" || node?.displayType === "label";
}

export function visualNodeKind(node) {
  return isLabelNode(node) ? "category" : node?.kind || "task";
}

export function isUnassignedTask(task) {
  // Assignment has no calendar dependency. Avoid computing today's date for
  // every ordinary card while preserving review/terminal-state precedence.
  const candidate = (task?.acceptanceState ?? task?.acceptance_state) === "unassigned"
    || (task?.workflowState ?? task?.workflow_state) === "unassigned";
  return candidate && normalizeTaskWorkflowState(task, undefined, "") === "unassigned";
}

export function canAcceptTaskFromCard(task, { busy = false, editing = false } = {}) {
  return Boolean(task && !busy && !editing && !isLabelNode(task) && task.isTask !== false
    && !task.cardActionsSuppressed
    && task.independentAcceptanceSupported === true && task.deadlineWorkflowSupported === true
    && task.acceptanceState === "pending_acceptance" && task.workflowStage === "processing"
    && taskAllowedProcessActions(task).includes("accepted")
    && task.canViewDetails !== false
    && !task.personalWorkReadOnly && !task.detailsRedacted && !task.isDeleted
    && !task.quickCreate && !task.quickCreatePending && !task.optimisticPending
    && !task.isProjectionContext && !task.manualArchive && !task.timelineUnavailable);
}

const transferableStates = new Set(["unassigned", "pending_acceptance", "not_started", "processing", "pending_confirmation", "leader_intervention"]);

export function canTransferTaskFromCard(task) {
  return Boolean(task && !isLabelNode(task) && task.isTask !== false
    && taskPermissionsMatchMode(task)
    && !isTaskWorkflowTerminal(task)
    && !task.cardActionsSuppressed
    && (task.canTransferTask === true || (task.canTransferTask == null && !isUnassignedTask(task)
      && task.canEditTask === true && task.canEdit !== false)) && task.canViewDetails !== false
    && transferableStates.has(String(task.workflowState || task.workflowStage || ""))
    && !task.personalWorkReadOnly && !task.detailsRedacted && !task.isDeleted
    && !task.quickCreate && !task.quickCreatePending && !task.optimisticPending
    && !task.isProjectionContext && !task.manualArchive && !task.timelineUnavailable);
}

// Short card labels share the existing workflow action keys. Never infer a
// permission from a task's displayed stage; the server supplies the actions.
const cardActionLabels = Object.freeze({
  accepted: "接收", completed: "完成", returned: "退回", archived: "确认",
  restarted: "重启", abort_requested: "申请终止", abort_approved: "同意", abort_rejected: "拒绝",
  task_archived: "归档", task_unarchived: "取消归档",
  aborted_by_creator: "终止", completed_directly: "完成", withdrawn: "撤回", extension_withdrawn: "撤回延期",
  extension_requested: "申请延期", extension_approved: "批准",
  extension_rejected: "驳回", intervention_requested: "领导介入",
  [TASK_INTERVENTION_REPLY]: taskWorkflowActionMeta(TASK_INTERVENTION_REPLY).label,
});

function cardActionsAllowed(task) {
  return Boolean(task && !task.cardActionsSuppressed && !isLabelNode(task) && task.isTask !== false && !task.personalWorkReadOnly
    && !task.detailsRedacted && task.canViewDetails !== false && !task.isDeleted
    && !task.quickCreate && !task.quickCreatePending && !task.optimisticPending
    && !task.isProjectionContext && !task.manualArchive && !task.timelineUnavailable);
}

// Registration is independent from assignment and the workflow drawer. The
// server's progress capability remains authoritative, including ended tasks.
export function canRegisterTaskFromCard(task) {
  return cardActionsAllowed(task) && taskAllowedProcessActions(task).includes("progress");
}

export function taskCardActions(task) {
  if (!cardActionsAllowed(task)) return [];
  if (isUnassignedTask(task) && task.canTransferTask == null) return [];
  const actions = [];
  if (canTransferTaskFromCard(task)) actions.push({ action: "transfer", label: isUnassignedTask(task) ? "分配" : "转交" });
  const available = new Set(taskAllowedProcessActions(task));
  if (TASK_INTERVENTION_DECISIONS.some(action => available.has(action))) available.add(TASK_INTERVENTION_REPLY);
  for (const [action, label] of Object.entries(cardActionLabels)) {
    // Deadline approvals are handled in the workbench's detail workflow. Map
    // cards still allow requesting/withdrawing an extension, but not reviewing it.
    if (action === "extension_approved" || action === "extension_rejected") continue;
    if (!available.has(action) || (action === "accepted" && !canAcceptTaskFromCard(task))) continue;
    if (/^(extension|intervention)_/.test(action) && task.deadlineWorkflowSupported !== true) continue;
    actions.push({ action, label });
  }
  return actions;
}

const primaryActionLabels = Object.freeze({
  accepted: "接收任务", completed: "完成", archived: "确认完成", abort_approved: "确认终止",
  restarted: "重启", withdrawn: "撤回", extension_withdrawn: "撤回延期",
  task_archived: "归档", task_unarchived: "取消归档",
});
const withdrawalPrimaryActions = ["withdrawn", "extension_withdrawn"];

// Keep authorization and dispatch based on the full action list. Only their
// placement changes: the common action stays beside the source on the card.
export function taskCardPrimaryAction(task, viewerUserId = "") {
  const actions = taskCardActions(task);
  if (isUnassignedTask(task)) return actions.find(item => item.action === "transfer") || null;
  const viewer = String(viewerUserId || "").trim();
  const assignedToViewer = viewer && !task?.assigneeDepartmentId
    && [task?.assigneeUserId, ...(task?.assigneeUserIds || [])].some(id => String(id || "") === viewer);
  const item = actions.find(item => item.action === TASK_INTERVENTION_REPLY)
    || actions.find(item => Object.hasOwn(primaryActionLabels, item.action)
      || item.action === "completed_directly" && assignedToViewer);
  return item ? { ...item, label: primaryActionLabels[item.action] || item.label } : null;
}

export function taskCardPrimaryActions(task, viewerUserId = "") {
  const primary = taskCardPrimaryAction(task, viewerUserId);
  if (!primary) return [];
  const actions = taskCardActions(task);
  if (isTaskWorkflowTerminal(task)) return actions.filter(item => ["restarted", "task_archived", "task_unarchived"].includes(item.action));
  const withdrawals = actions.filter(item => withdrawalPrimaryActions.includes(item.action));
  const precedingAction = primary.action === "archived" ? "returned"
    : primary.action === "abort_approved" ? "abort_rejected" : "";
  const preceding = precedingAction ? actions.find(item => item.action === precedingAction) : null;
  return [...withdrawals, ...(preceding ? [preceding] : []),
    ...(withdrawalPrimaryActions.includes(primary.action) ? [] : [primary])];
}

export function taskCardDrawerActions(task, viewerUserId = "") {
  const inline = new Set(taskCardPrimaryActions(task, viewerUserId).map(item => item.action));
  const order = action => action === "intervention_requested" ? 0
    : ["aborted_by_creator", "abort_requested"].includes(action) ? 1
    : action === "transfer" ? 2 : action === "extension_requested" ? 3 : 4;
  return taskCardActions(task).filter(item => !inline.has(item.action))
    .sort((left, right) => order(left.action) - order(right.action));
}
