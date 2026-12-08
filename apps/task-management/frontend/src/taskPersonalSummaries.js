import { normalizeTaskWorkflowState } from "./taskWorkflow.js";
import { taskCreatorId, taskResponsibleId } from "./taskPersonalTaskMembership.js";

const readable = task => task && !task.isDeleted && !task.isProjectionContext
  && !task.detailsRedacted && task.canViewDetails !== false;
const taskId = node => node.kind === "task" ? String(node.taskId) : "";
const visit = (node, fn) => {
  const pending = [node];
  while (pending.length) {
    const current = pending.pop();
    fn(current);
    for (let index = current.children.length - 1; index >= 0; index--) pending.push(current.children[index]);
  }
};
function decorateSummaryBranches(nodes, namespace) {
  const result = [], pending = [...nodes].reverse().map(node => ({ node, siblings: result }));
  while (pending.length) {
    const { node, siblings } = pending.pop();
    const copy = { ...node, id: `${node.id}:${namespace}`, sourceId: `${node.sourceId}:${namespace}`,
      nodeId: `${node.nodeId}:${namespace}`, children: [] };
    siblings.push(copy);
    for (let index = node.children.length - 1; index >= 0; index--) {
      pending.push({ node: node.children[index], siblings: copy.children });
    }
  }
  return result;
}

// Summaries are read projections, never saved positions. Keep their namespace
// separate so copying, moving or removing cannot target an invented occurrence.
export function buildPersonalTaskSummaries({ tasks = [], userId, today, readOnly = false } = {}) {
  const byId = new Map(tasks.filter(readable).map(task => [String(task.id), task]));
  const fixed = { virtual: true, personalSummary: true, timelineProjection: true,
    timelineOutgoingEntry: true, timelineMoveEnabled: false, canMove: false, canMoveNode: false,
    canRemoveNode: false, canCreateNode: false, canCreateCategory: false, canCreateTask: false,
    canAcceptDrop: false, canRenameRoot: false, canDeleteTask: false, canInlineRename: false };
  const makeNode = (key, task, title) => {
    const nodeId = `personal-summary:${key}`;
    const person = task?.assignees?.[0]?.userName || task?.assigneeUserName || "待分配";
    return { ...(task || {}), ...fixed, id: task ? `task:${nodeId}` : nodeId, sourceId: task ? `task:${nodeId}` : nodeId,
      nodeId, entityId: task?.id || key, taskId: task?.id || "", kind: task ? "task" : "category",
      title: task?.content || title, owner: person, person, ownerType: "employee",
      isOriginal: false, isReference: false, legacyNode: true, timelineDate: "",
      workflowState: task ? normalizeTaskWorkflowState(task, undefined, today) : "",
      ...(readOnly ? { canEdit: false, canEditTask: false, canProcessTask: false, availableProcessActions: [] } : {}),
      children: [] };
  };
  // This fixed summary groups task records directly. Calendar/collection
  // positions, memo branches and carried relatives do not define membership.
  const outgoingTasks = [...byId.values()].filter(task => task.isTask !== false
    && Boolean(userId) && taskCreatorId(task) === String(userId)
    && Boolean(taskResponsibleId(task)) && taskResponsibleId(task) !== String(userId));
  const groups = new Map();
  for (const task of outgoingTasks) {
    const person = taskResponsibleId(task);
    if (!groups.has(person)) groups.set(person, { person,
      name: task.assignees?.[0]?.userName || task.assigneeUserName || person,
      ids: new Set() });
    groups.get(person).ids.add(String(task.id));
  }
  const groupRoots = [...groups.values()].sort((a, b) => a.name.localeCompare(b.name, "zh-CN")
    || a.person.localeCompare(b.person)).map(group => {
    const root = makeNode(`assignee:${group.person}`, null, group.name);
    return { ...root, personalSummaryAssignee: true, summaryCount: group.ids.size, meta: `${group.ids.size}项`,
      children: [...group.ids].map(id => makeNode(`outgoing-task:${id}`, byId.get(id))) };
  });
  const root = (mode, title, children, count) => ({ ...makeNode(mode, null, title),
    id: `todo-timeline:${mode}`, sourceId: `todo-timeline:${mode}`, kind: "map", fixedRoot: true,
    minimalRoot: true, timelinePersonalTaskRoot: true, timelineType: mode,
    summaryCount: count, meta: `${count}项`, children: decorateSummaryBranches(children, mode) });
  const outgoing = root("outgoing", "我交办他人的", groupRoots, outgoingTasks.length);
  // Manual archive references have their own document. Keep only an empty
  // compatibility root here; completed plan tasks never become archive entries.
  const archive = root("archived", "任务归档", [], 0);
  const placements = [];
  visit(outgoing, child => { if (taskId(child)) placements.push({ ...child, id: child.taskId }); });
  return { outgoing, archived: archive, placements };
}
