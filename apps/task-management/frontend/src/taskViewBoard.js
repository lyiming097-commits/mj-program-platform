import { isLabelNode } from "./taskNodePresentation.js";
import { taskCreatorId, taskResponsibleId } from "./taskPersonalTaskMembership.js";
import { expandTaskWorkflowDisplayStates, normalizeTaskWorkflowState } from "./taskWorkflow.js";

const STORAGE_PREFIX = "mj-program-platform:page-state:v1:task-management:root-display:";
const names = new Intl.Collator("zh-CN-u-co-pinyin", { numeric: true, sensitivity: "base" });

export const TASK_VIEW_RELATIONSHIPS = Object.freeze([
  { value: "all", label: "全部" },
  { value: "initiated", label: "我发起的" },
  { value: "responsible", label: "我负责的" },
  { value: "other", label: "其他" },
]);

export function viewBoardRelationship(value) {
  return TASK_VIEW_RELATIONSHIPS.some(option => option.value === value) ? value : "responsible";
}

export function viewBoardInitiatorId(task) {
  // Use the task's own source, never the location of a reference or the
  // employee who happened to create a task on behalf of a company/department.
  const scope = task?.sourceScope || task?.originScope;
  if (scope === "company") return "company";
  if (scope === "department") {
    const department = task.sourceDepartmentId || task.originDepartmentId;
    return department ? `department:${department}` : "unassigned";
  }
  const creator = taskCreatorId(task);
  return creator ? `employee:${creator}` : "unassigned";
}

export function matchesViewBoardRelationship(task, relationship, subject) {
  if (!task || task.detailsRedacted || task.canViewDetails === false) return false;
  if (relationship === "all") return true;
  const value = typeof subject === "string" ? (subject ? `employee:${subject}` : "") : subject?.value;
  if (!value) return false;
  const initiated = viewBoardInitiatorId(task) === value;
  const responsible = viewBoardAssigneeId(task) === value;
  if (relationship === "initiated") return initiated;
  if (relationship === "responsible") return responsible;
  return relationship === "other" && !initiated && !responsible;
}

export function viewBoardPersonId(task, relationship) {
  if (relationship !== "responsible") return viewBoardAssigneeId(task);
  return viewBoardInitiatorId(task);
}

export function viewBoardWorkflowFilters(state, defaults) {
  const relationship = viewBoardRelationship(state?.relationship);
  return expandTaskWorkflowDisplayStates(defaults)
    .filter(value => relationship !== "responsible" || value !== "unassigned");
}

export function isTaskViewRoot(node, view) {
  return node?.fixedRoot === true && ((view === "company" && node.id === "scope-root:company")
    || (view === "department" && node.departmentGroup === true)
    || (view === "personal" && node.timelineSelectionRoot === true
      && !node.timelineTaskArchiveRoot && !node.personalSummary
      && (node.timelineType === "day" || node.timelineMemoRoot === true || node.id === "scope-root:memo")));
}

// The date selection and the complete plan can share a real root ID. Store
// their display choices independently, including when viewing another person.
export function taskViewModeKey(node, view, personalOwner = "") {
  if (view !== "personal") return node?.id || "";
  const kind = node?.timelinePlanHorizon ? "master"
    : node?.timelineMemoRoot || node?.id === "scope-root:memo" ? "memo"
      : `date:${node?.timelineDate || ""}`;
  return `personal-root:${encodeURIComponent(personalOwner)}:${kind}`;
}

// A board is only a rendering container. Its children retain the real positions
// for search, counts and actions; no document or task data is rewritten.
export function taskViewBoardTree(root, modes, view, personalOwner = "", personalOwnerName = "") {
  if (!root || !["company", "department", "personal"].includes(view)) return root;
  if (isTaskViewRoot(root, view)) {
    const key = taskViewModeKey(root, view, personalOwner);
    const mode = modes[key] === "list" ? "list" : "mindmap";
    const viewSubject = view === "company" ? { value: "company", label: root.title || "公司", group: "company" }
      : view === "department" ? { value: `department:${root.treeDepartmentId || root.id.slice("department-projection:".length)}`,
        label: root.title, group: "department" }
        : { value: personalOwner ? `employee:${personalOwner}` : "", label: personalOwnerName, group: "member" };
    return { ...root, taskViewMode: mode, children: mode === "list" ? [{
      id: `view-board:${root.id}`, title: root.title, kind: "map", virtual: true,
      fixedRoot: true, collapsible: false, outgoingBoard: true, viewTaskBoard: true,
      viewStateKey: `view-board:${key}`,
      viewSubject,
      canMove: false, canAcceptDrop: false, children: root.children || [], viewTasks: viewBoardTasks(root),
    }] : root.children };
  }
  if (!root.children?.length) return root;
  const children = root.children.map(node => taskViewBoardTree(node, modes, view, personalOwner, personalOwnerName));
  return children.some((node, index) => node !== root.children[index]) ? { ...root, children } : root;
}

export function viewBoardTasks(root) {
  // Stage-filtered ancestor shells provide context, not independent list cards.
  const tasks = new Map(), pending = root ? [root] : [];
  while (pending.length) {
    const node = pending.pop(), id = String(node.taskId || node.entityId || "");
    if (id && node.kind === "task" && node.isTask !== false && !isLabelNode(node) && !node.quickCreate
      && !node.workflowFilterContext && !node.isProjectionContext && !node.detailsRedacted && node.canViewDetails !== false) {
      const existing = tasks.get(id);
      if (existing) existing.viewOccurrenceIds.push(node.id);
      else tasks.set(id, { ...node, viewOccurrenceIds: [node.id] });
    }
    for (let i = (node.children?.length || 0) - 1; i >= 0; i--) pending.push(node.children[i]);
  }
  return [...tasks.values()];
}

export function viewBoardAssigneeId(task) {
  return task.assigneeDepartmentId ? `department:${task.assigneeDepartmentId}`
    : taskResponsibleId(task) ? `employee:${taskResponsibleId(task)}` : "unassigned";
}

export function viewBoardAssigneeOptions(tasks, today, employees = [], departments = [],
  { relationship = "initiated", subject = null, currentUserId = "", currentUserName = "" } = {}) {
  const people = new Map(employees.map(person => [String(person.userId || person.id), person]));
  const teams = new Map(departments.map(team => [String(team.id), team]));
  const groups = new Map();
  for (const task of tasks) {
    const value = viewBoardPersonId(task, relationship);
    if (!groups.has(value)) {
      const team = value.startsWith("department:") && teams.get(value.slice("department:".length));
      const person = value.startsWith("employee:") && people.get(value.slice("employee:".length));
      groups.set(value, { value, label: value === "company" ? "公司" : value === "unassigned" ? "未分配"
        : team?.name || person?.name || (relationship === "responsible"
          ? (value.startsWith("department:") ? task.sourceDepartmentName || task.originDepartmentName || "部门"
            : task.createdByName || task.createdByUserName || task.creatorName || "未知发起人")
          : task.person || task.assigneeDepartmentName || task.assigneeUserName || "未分配"),
      pinyin: team?.pinyin || person?.pinyin, pinyinInitials: team?.pinyinInitials || person?.pinyinInitials,
      group: value === "company" ? "company" : value.startsWith("department:") ? "department" : value.startsWith("employee:") ? "member" : "summary",
      count: 0, total: 0 });
    }
    const group = groups.get(value);
    group.total++;
    if (["unassigned", "pending_acceptance", "not_started", "processing"].includes(normalizeTaskWorkflowState(task, undefined, today))) group.count++;
  }
  const pinned = subject || (currentUserId ? { value: `employee:${currentUserId}`, label: currentUserName, group: "member" } : null);
  if (pinned?.value) {
    const value = pinned.value, directory = value.startsWith("department:") ? teams.get(value.slice("department:".length))
      : value.startsWith("employee:") ? people.get(value.slice("employee:".length)) : null;
    const own = groups.get(value) || { value, group: pinned.group, count: 0, total: 0,
      pinyin: directory?.pinyin, pinyinInitials: directory?.pinyinInitials };
    const label = pinned.label || directory?.name || own.label || (value === "company" ? "公司" : value.split(":").slice(1).join(":"));
    groups.set(value, { ...own, label, name: label, isCurrentSubject: true });
  }
  const order = { summary: 0, company: 1, department: 2, member: 3 };
  const options = [...groups.values()].sort((a, b) => Number(Boolean(b.isCurrentSubject)) - Number(Boolean(a.isCurrentSubject))
    || order[a.group] - order[b.group]
    || b.count - a.count || names.compare(a.label, b.label) || names.compare(a.value, b.value));
  const count = options.reduce((sum, group) => sum + group.count, 0);
  return [{ value: "all", label: "全部", group: "summary", count, total: tasks.length },
    ...options.filter(option => option.value !== "unassigned")]
    .map(option => ({ ...option, description: `${option.total}项任务，待开始和进行中共${option.count}项` }));
}

export function loadTaskViewModes(owner) {
  if (!owner) return {};
  try {
    const saved = JSON.parse(window.localStorage.getItem(`${STORAGE_PREFIX}${encodeURIComponent(owner)}`) || "{}");
    return Object.fromEntries(Object.entries(saved).filter(([id, mode]) =>
      (id === "scope-root:company" || /^department-projection:[\w-]+$/.test(id)
        || /^personal-root:[^:]*:(?:master|memo|date:\d{4}-\d{2}-\d{2})$/.test(id)) && mode === "list"));
  } catch { return {}; }
}

export function saveTaskViewMode(owner, rootId, mode) {
  const modes = { ...loadTaskViewModes(owner) };
  if (mode === "list") modes[rootId] = "list";
  else delete modes[rootId];
  if (owner) {
    try { window.localStorage.setItem(`${STORAGE_PREFIX}${encodeURIComponent(owner)}`, JSON.stringify(modes)); }
    catch { /* Display choices remain usable when browser storage is unavailable. */ }
  }
  return modes;
}

function modeBelongsToView(key, view, personalOwner) {
  if (view === "company") return key === "scope-root:company";
  if (view === "department") return /^department-projection:[\w-]+$/.test(key);
  return view === "personal" && key.startsWith(`personal-root:${encodeURIComponent(personalOwner)}:`);
}

// A pane snapshot is authoritative for its entire view, including default
// mind-map choices that have no stored key. Merging would revive another
// pane's list mode for an unvisited date or a temporarily absent department.
export function restoreTaskViewModes(current, snapshot, view, personalOwner = "") {
  return {
    ...Object.fromEntries(Object.entries(current || {}).filter(([key]) => !modeBelongsToView(key, view, personalOwner))),
    ...Object.fromEntries(Object.entries(snapshot || {}).filter(([key, mode]) => modeBelongsToView(key, view, personalOwner)
      && ["mindmap", "list"].includes(mode))),
  };
}

export function saveTaskViewModeSnapshot(owner, snapshot, view, personalOwner = "") {
  const modes = restoreTaskViewModes(loadTaskViewModes(owner), snapshot, view, personalOwner);
  if (owner) {
    try { window.localStorage.setItem(`${STORAGE_PREFIX}${encodeURIComponent(owner)}`,
      JSON.stringify(Object.fromEntries(Object.entries(modes).filter(([, mode]) => mode === "list")))); }
    catch { /* The pane's in-memory choices remain available. */ }
  }
  return modes;
}
