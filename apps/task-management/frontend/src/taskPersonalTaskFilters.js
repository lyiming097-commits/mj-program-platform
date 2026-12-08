import { isLabelNode } from "./taskNodePresentation.js";
import { isTaskNotStarted } from "./taskTimelineProjection.js";
import { personalTaskBranchIsArchived } from "./taskPersonalTaskGroups.js";
import { personalTaskMembership } from "./taskPersonalTaskMembership.js";
import { countPersonalTaskHorizons, filterPersonalTasksByHorizon } from "./taskPersonalHorizonGroups.js";

export const PERSONAL_TASK_STATUSES = Object.freeze([
  { value: "all", label: "全部" }, { value: "not_started", label: "未开始" },
  { value: "active", label: "进行中" }, { value: "archived", label: "已归档" },
]);
export const PERSONAL_TASK_HORIZONS = Object.freeze([
  { value: "all", label: "全部" }, { value: "short", label: "短期" }, { value: "long", label: "长期" },
]);

const isTask = (node) => node.kind === "task" && !isLabelNode(node) && node.isTask !== false
  && !node.quickCreate && !node.isProjectionContext && !node.detailsRedacted && node.canViewDetails !== false;
function isNotStarted(node, today) {
  return isTaskNotStarted(node, today);
}

// Filter seeds only. A matching task keeps its complete subtree; a matching
// descendant keeps just its ancestor path. Never change occurrence identity,
// reference identity, task horizon, or the saved relationship while filtering.
export function filterPersonalTaskTree(root, { status = "active", horizon = "all", today,
  mode = root.personalCollectionMode, userId = root.personalCollectionOwner } = {}) {
  if (!mode && status === "all" && horizon === "all") return root;
  const taskPresence = new WeakMap();
  const hasTask = (node) => {
    if (!taskPresence.has(node)) taskPresence.set(node, isTask(node) || (node.children || []).some(hasTask));
    return taskPresence.get(node);
  };
  const project = (node, archived, underTask = false) => {
    if (node.quickCreate) return node;
    if ((!mode || mode === "all" || mode === "master") && !underTask && !archived && !hasTask(node) && ["all", "active"].includes(status) && horizon !== "long") return node;
    if (isTask(node) && (!mode || (mode === "master" && node.timelineLegacyMemoNodeId)
      || (node.personalCollectionSeed !== false && personalTaskMembership(node, mode, userId)))) {
      const statusMatches = status === "all" || (status === "archived" ? archived
        : !archived && (status === "not_started" ? isNotStarted(node, today) : !isNotStarted(node, today)));
      const horizonMatches = horizon === "all" || (node.planningHorizon === "long" ? "long" : "short") === horizon;
      if (statusMatches && horizonMatches) return node;
    }
    const children = (node.children || []).map((child) => project(child, archived, underTask || isTask(node))).filter(Boolean);
    return children.length ? { ...node, children } : null;
  };
  // Source directories are presentation groups. Archive each business branch
  // inside them independently, so one active task cannot hide archived peers.
  if (root.timelineIncomingGroup && root.timelinePersonalTaskRoot) {
    return { ...root, children: (root.children || []).map((source) =>
      filterPersonalTaskTree(source, { status, horizon, today, mode, userId })).filter((source) => source.children.length) };
  }
  return { ...root, children: (root.children || []).map((branch) => {
    return project(branch, branch.personalCollectionArchived ?? personalTaskBranchIsArchived(branch, today));
  }).filter(Boolean) };
}

function countTasks(root) {
  const ids = new Set();
  const visit = (node) => {
    if (isTask(node)) ids.add(String(node.taskId || node.entityId || node.id));
    (node.children || []).forEach(visit);
  };
  visit(root);
  return ids.size;
}

// This runs only for the complete collection selections. Date/week projections
// pass through unchanged, including the calendar's original task counts.
export function selectPersonalTaskFilters(root, filters, today) {
  if (!root) return root;
  if (root.timelineCalendar && root.children?.[0]?.personalSummary) return root;
  if (root.timelineCalendar && root.timelineMasterSelected) {
    const complete = root.children[0];
    if (!complete) return root;
    const horizon = ["all", "short", "long"].includes(filters.horizon) ? filters.horizon : "short";
    const available = filterPersonalTaskTree(complete, { status: "all", horizon: "all", today });
    return { ...root, timelinePlanHorizon: horizon,
      children: [{ ...filterPersonalTasksByHorizon(available, horizon), timelinePlanHorizon: horizon,
        timelinePlanHorizonCounts: countPersonalTaskHorizons(available) }, ...root.children.slice(1)] };
  }
  if (root.timelineCalendar && (root.timelineAllSelected || root.timelineIncomingSelected)) {
    filters = { ...filters, horizon: "all" };
    const complete = root.children[0];
    if (!complete) return root;
    const statuses = PERSONAL_TASK_STATUSES.map((option) => ({ ...option,
      count: countTasks(filterPersonalTaskTree(complete, { ...filters, status: option.value, today })) }));
    const controls = { ...filters, label: complete.title || "我的任务", statuses, horizons: PERSONAL_TASK_HORIZONS };
    return { ...root, timelinePersonalTaskFilters: controls,
      children: [{ ...filterPersonalTaskTree(complete, { ...filters, today }), personalTaskFilters: controls },
        ...root.children.slice(1)] };
  }
  return { ...root, children: (root.children || []).map((child) => selectPersonalTaskFilters(child, filters, today)) };
}
