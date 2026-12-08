import { normalizeTaskWorkflowState } from "./taskWorkflow.js";
import { taskResponsibleId } from "./taskPersonalTaskMembership.js";
import { reminderRequiresProgress } from "./taskReminderProgress.js";

const fixed = { kind: "map", virtual: true, fixedRoot: true, minimalRoot: true,
  canMove: false, canMoveNode: false, canRemoveNode: false, canCreateNode: false,
  canCreateCategory: false, canCreateTask: false, canAcceptDrop: false, canRenameRoot: false,
  canInlineRename: false, canDeleteTask: false, relativeDropDisabled: true, dailyWorkGroup: true };

export function workHub({ id, direction = "incoming", collaboration = [],
  busy = false, status = "", reload = false } = {}) {
  const options = [["incoming", "他人交办我的"], ["outgoing", "我交办他人的"]].map(([value, label]) => ({
    value, label, count: collaboration.find(group => group.id.endsWith(`:${value}`))?.children.length || 0,
    unit: "项提醒",
  }));
  if (!options.some(option => option.value === direction)) direction = "incoming";
  return { ...fixed, id, title: "交办提醒", dailyWorkSelector: true,
    collapsible: true, dailyWorkDirection: direction,
    dailyWorkBusy: busy, dailyWorkDirections: options, summaryCount: options.reduce((sum, option) => sum + option.count, 0),
    children: [{ ...fixed, id: `${id}:board`, collapsible: false,
      title: "交办提醒看板", outgoingBoard: true, dailyWorkBoard: true,
      dailyWorkDirection: direction, dailyWorkStatus: status, dailyWorkReload: reload, children: collaboration }] };
}

export const departmentDispatchDirections = [
  ["incoming", "公司交办部门的"], ["dept_incoming", "其他部门交办本部门的"],
  ["outgoing", "部门交办个人的"], ["dept_outgoing", "本部门交办给其他部门的"],
];

// Personal reporting is an actionable checkpoint queue, not the broader daily
// collaboration board. A task may have several unanswered checkpoints; render
// it once and respond to the oldest one without dismissing any other receipt.
export function personalProgressGroups({ tasks = [], reminders = [], userId, today, readOnly = false } = {}) {
  const current = new Map(tasks.map(task => [String(task.id), task]));
  for (const { task } of reminders) {
    if (task && (!current.has(String(task.id)) || Number(task.version) >= Number(current.get(String(task.id)).version))) {
      current.set(String(task.id), task);
    }
  }
  const rows = new Map();
  const seenEvents = new Set();
  for (const reminder of reminders) {
    if (!reminder.task || reminder.dismissedAt || !["progress", "deadline"].includes(reminder.kind)
      || (reminder.needsResponse ?? reminder.canRespond) !== true
      || (!readOnly && reminder.canRespond !== true)) continue;
    if (seenEvents.has(String(reminder.id))) continue;
    seenEvents.add(String(reminder.id));
    const task = current.get(String(reminder.task.id));
    if (!userId || taskResponsibleId(task) !== String(userId) || task.assigneeDepartmentId
      || task.isTask === false || task.isDeleted || task.isProjectionContext || task.detailsRedacted
      || task.canViewDetails === false || !["not_started", "processing", "pending_confirmation", "leader_intervention"]
        .includes(normalizeTaskWorkflowState(task, undefined, today))) continue;
    const id = String(task.id), row = rows.get(id) || { task, reminders: [] };
    if (Number(task.version) > Number(row.task.version)) row.task = task;
    row.reminders.push(reminder);
    rows.set(id, row);
  }
  const children = [...rows.values()].map(({ task, reminders: events }) => {
    events.sort((a, b) => (a.milestoneDate || a.createdAt || "").localeCompare(b.milestoneDate || b.createdAt || "")
      || String(a.id).localeCompare(String(b.id), undefined, { numeric: true }));
    const event = events[0], id = `personal-progress:${userId}:${task.id}`;
    const owner = task.assignees?.[0]?.userName || task.assigneeUserName || taskResponsibleId(task);
    return { ...task, ...fixed, id, sourceId: id, taskId: String(task.id), entityId: String(task.id),
      kind: "task", title: task.content || task.title, owner, person: owner, ownerType: "employee",
      isOriginal: false, isReference: true, source: event.source || task.source,
      dailyWorkTask: true, dailyWorkReasons: event.reason ? [event.reason] : [],
      dailyWorkActions: readOnly ? [] : [{ id: event.id, action: "progress", label: "确认进度", reason: event.reason || "待登记进度" }],
      progressRequired: reminderRequiresProgress(event), progressRecorded: false,
      pendingProgressCount: events.length, personalWorkReadOnly: readOnly,
      availableProcessActions: [], children: [] };
  }).sort((a, b) => (a.estimatedCompletionDate || "9999").localeCompare(b.estimatedCompletionDate || "9999")
    || String(a.taskId).localeCompare(String(b.taskId), undefined, { numeric: true }));
  return [{ id: "personal-progress", title: "待登记进度", children }];
}

export function departmentCollaborationBranches(data, today) {
  return departmentDispatchDirections.map(([direction, title]) => ({ title,
    id: `department-work:${data.departmentId}:${direction}`,
    progressHistory: data.progressHistory?.filter(row => row.relationship === direction).map(row =>
      departmentTaskNode(data.departmentId, { ...row, progressRequired: false, progressRecorded: true }, direction, today, data.date)),
    children: (data.items || []).filter(row => row.relationship === direction)
      .map(row => departmentTaskNode(data.departmentId, row, direction, today, data.date))
      .sort((a, b) => Number(Boolean(b.progressRequired && !b.progressRecorded)) - Number(Boolean(a.progressRequired && !a.progressRecorded))
        || (a.estimatedCompletionDate || "9999").localeCompare(b.estimatedCompletionDate || "9999")
        || String(a.taskId).localeCompare(String(b.taskId), undefined, { numeric: true })) }));
}

function departmentTaskNode(departmentId, row, direction, today, reminderDate = today) {
  const task = row.task;
  const owner = task.assigneeDepartmentId ? task.assigneeDepartmentName
    : task.assignees?.[0]?.userName || task.assigneeUserName || "";
  const id = row.progressRecordId ? `department-progress:${departmentId}:record:${row.progressRecordId}`
    : `department-work:${departmentId}:${direction}:task:${task.id}`;
  return { ...task, id, sourceId: id, entityId: task.id, taskId: task.id,
    kind: "task", title: task.content, isOriginal: false, isReference: true,
    owner: owner || "待分配", person: owner, ownerType: task.assigneeDepartmentId ? "department" : "employee",
    canMove: false, canRemoveNode: false, canCreateNode: false, canCreateTask: false, canCreateCategory: false,
    canDeleteTask: false, canInlineRename: false, canAcceptDrop: false, relativeDropDisabled: true,
    dailyWorkTask: true, dailyWorkRelationship: direction, dailyWorkReasons: row.reasons || [],
    remainingDays: row.remainingDays, progressRequired: row.progressRequired, progressRecorded: row.progressRecorded,
    checkpointRemainingDays: row.checkpointRemainingDays,
    needsResponse: row.needsResponse ?? (row.progressRequired && !row.progressRecorded),
    canRespond: row.canRespond ?? task.availableProcessActions?.includes("progress"),
    departmentReminderGroupId: String(departmentId),
    reminderContext: { kind: "department", departmentId: String(task.assigneeDepartmentId || departmentId), date: reminderDate || today },
    progressRecordId: row.progressRecordId || "", progressRecordedAt: row.progressRecordedAt || "",
    workflowState: normalizeTaskWorkflowState(task, undefined, today), children: [] };
}

// Keep the original relationship/node IDs for detail and process actions. Only
// the department dialog merges the two receiving directions.
export function departmentDispatchGroups(groups = []) {
  const incoming = groups.filter(group => /:(incoming|dept_incoming)$/.test(group.id));
  const pending = incoming.flatMap(group => group.children)
    .filter(task => task.needsResponse && !task.progressRecorded);
  // Older APIs only return today's recorded cards; do not invent record times.
  const recorded = incoming.flatMap(group => group.progressHistory ?? group.children.filter(task => task.progressRecorded));
  const seen = new Set();
  return [{ id: "progress", title: "待登记进度", children: [...pending, ...recorded].filter(task => {
    const key = task.progressRecordId ? `record:${task.progressRecordId}` : `${Boolean(task.progressRecorded)}:${task.taskId}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).sort((a, b) => Number(Boolean(a.progressRecorded)) - Number(Boolean(b.progressRecorded))
    || (a.progressRecorded && b.progressRecorded
      ? (b.progressRecordedAt || "").localeCompare(a.progressRecordedAt || "") : 0)
    || (a.estimatedCompletionDate || "9999").localeCompare(b.estimatedCompletionDate || "9999")
    || String(b.progressRecordId || "").localeCompare(String(a.progressRecordId || ""), undefined, { numeric: true })
    || String(a.taskId).localeCompare(String(b.taskId), undefined, { numeric: true })) },
  ...groups.filter(group => !incoming.includes(group))];
}
