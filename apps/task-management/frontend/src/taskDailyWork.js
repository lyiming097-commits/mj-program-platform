import { taskCreatorId, taskResponsibleId } from "./taskPersonalTaskMembership.js";
import { normalizeTaskWorkflowState } from "./taskWorkflow.js";

const reviewActions = new Set(["archived", "returned", "abort_approved", "abort_rejected"]);
const fixed = { virtual: true, personalSummary: true, timelineProjection: true,
  timelineMoveEnabled: false, canMove: false, canMoveNode: false, canRemoveNode: false,
  canCreateNode: false, canCreateCategory: false, canCreateTask: false, canAcceptDrop: false,
  canRenameRoot: false, canInlineRename: false, canDeleteTask: false, relativeDropDisabled: true };
const readable = task => task?.isTask !== false && !task?.isDeleted && !task?.isProjectionContext
  && !task?.detailsRedacted && task?.canViewDetails !== false;

export function dailyWorkRelationship(task, owner) {
  if (!owner) return "";
  const creator = taskCreatorId(task), responsible = taskResponsibleId(task);
  if (creator === String(owner) && responsible && responsible !== String(owner)) return "outgoing";
  if (creator && creator !== String(owner) && responsible === String(owner)) return "incoming";
  return "";
}

// These are live, independent summaries, not saved daily occurrences. Ordinary
// plan positions and their complete branches are left untouched.
export function dailyCollaborationBranches({ tasks = [], reminders = [], dailyBoard, userId, today, readOnly = false,
  getReadState = task => task.processReadState } = {}) {
  const rows = new Map(tasks.map(task => [String(task.id), { task, reminders: [] }]));
  const admitted = new Map();
  if (dailyBoard?.date === today) for (const entry of dailyBoard.items || []) {
    if (!entry.task) continue;
    const id = String(entry.task.id), row = rows.get(id);
    if (!row || Number(entry.task.version) > Number(row.task.version)) {
      rows.set(id, { task: entry.task, reminders: [] });
    }
    admitted.set(id, entry);
  }
  for (const reminder of reminders) {
    if (!reminder.task || reminder.dismissedAt) continue;
    const id = String(reminder.task.id);
    const row = rows.get(id) || { task: reminder.task, reminders: [] };
    if (Number(reminder.task.version) > Number(row.task.version)) row.task = reminder.task;
    row.reminders.push(reminder);
    rows.set(id, row);
  }
  const groups = { outgoing: [], incoming: [] };
  for (const { task, reminders: events } of rows.values()) {
    if (!readable(task)) continue;
    const relationship = dailyWorkRelationship(task, userId);
    if (!relationship) continue;
    const admission = admitted.get(String(task.id));
    // A supported server admits unfinished cards before they can be acted on.
    // Pending reads and old-day results cannot expose unrecorded new cards.
    if (dailyBoard !== undefined && admission?.relationship !== relationship) continue;
    const state = normalizeTaskWorkflowState(task, undefined, today);
    const unfinished = ["unassigned", "pending_acceptance", "not_started", "processing", "pending_confirmation", "leader_intervention"].includes(state);
    const retained = ["completed", "terminated"].includes(state) && admission?.admitted === true;
    if (!unfinished && !retained) continue;
    const due = task.estimatedCompletionDate;
    const reasons = [];
    const dueNow = unfinished && due && due <= today;
    if (unfinished && due === today) reasons.push("今天到期");
    if (state === "pending_confirmation" && task.availableProcessActions?.some(action => reviewActions.has(action))) reasons.push("待我确认");
    const unread = Number(getReadState(task)?.unreadCount || 0);
    if (unread > 0) reasons.push(`${unread} 条未读处理内容`);
    if (unfinished) for (const event of events) if (event.reason && !reasons.includes(event.reason)) reasons.push(event.reason);
    if (!retained && state !== "pending_confirmation" && !dueNow && !reasons.length && !events.length) continue;
    const id = `daily-work:${userId}:${today}:${relationship}:${task.id}`;
    const reminderActions = [];
    // Pending progress/confirmation events take priority over ordinary overdue
    // work. Keep subject priority in delegated views without enabling actions.
    const needsResponse = unfinished && events.some(event => ["progress", "deadline"].includes(event.kind)
      && (event.needsResponse ?? event.canRespond) === true);
    if (!readOnly && unfinished) for (const event of events) {
      const actions = event.canRespond ? [["progress", "确认进度"]]
        : event.canDismiss ? [["dismiss", "处理完毕"]] : [];
      for (const [action, label] of actions) reminderActions.push({ id: event.id, action, label, reason: event.reason || "任务提醒" });
    }
    const owner = task.assignees?.[0]?.userName || task.assigneeUserName || taskResponsibleId(task);
    groups[relationship].push({ ...task, ...fixed, id, sourceId: id, nodeId: id,
      taskId: String(task.id), entityId: String(task.id), kind: "task", title: task.content || task.title,
      owner, person: owner, ownerType: "employee", isOriginal: false, isReference: true,
      dailyWorkTask: true, dailyWorkRelationship: relationship, dailyWorkReasons: reasons, dailyWorkActions: reminderActions,
      dailyWorkNeedsResponse: needsResponse,
      timelineType: "daily-collaboration-task", timelineDate: today, workflowState: state,
      ...(readOnly ? { personalWorkReadOnly: true, canEdit: false, canEditTask: false,
        canProcessTask: false, availableProcessActions: [] } : {}), children: [] });
  }
  return [ ["outgoing", "我交办他人的"], ["incoming", "他人交办给我的"] ].map(([key, title]) => {
    // Unanswered checkpoints first, nearest current deadline first. Remaining
    // tasks keep most-overdue/nearest-future ordering; undated tasks go last
    // within their priority tier. IDs break ties stably.
    const children = groups[key].sort((a, b) => Number(b.dailyWorkNeedsResponse) - Number(a.dailyWorkNeedsResponse)
      || (a.estimatedCompletionDate || "9999").localeCompare(b.estimatedCompletionDate || "9999")
      || String(a.taskId).localeCompare(String(b.taskId), undefined, { numeric: true }));
    return { ...fixed, id: `daily-work:${userId}:${today}:${key}`, kind: "map", fixedRoot: true,
      minimalRoot: true, dailyWorkGroup: true, title, summaryCount: children.length, children };
  });
}

export function dailyWorkDayBranches(day) {
  // The plan is the original actionable day, not a child of a second date root.
  // Keep its identity and descendants for create/paste/drop and source paths.
  const plan = { ...day, title: "我的工作计划", dailyWorkPlan: true,
    subtitle: `${day.title} ${Number(day.timelineDate.slice(5, 7))}月${Number(day.timelineDate.slice(8, 10))}日`,
    fixedRoot: true, minimalRoot: true, canRenameRoot: false };
  // Reminders belong to the shared dispatch dialog, never to a saved day or
  // the zoomable plan tree. Historical and future plans keep the same shape.
  return [plan];
}
