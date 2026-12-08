import { buildTaskTodoTimelineProjection } from "./taskTodoTimelineProjection.js";
import { personalTaskMembership } from "./taskPersonalTaskMembership.js";
import { isPersonalFallbackNode } from "./taskPersonalFallback.js";

// Count each collection using the same placement rules as its tree. Project
// only one day, independently of calendar navigation and folding.
export function personalTaskUnfinishedCounts(tasks, today, options = {}) {
  const projection = buildTaskTodoTimelineProjection(tasks, today, {
    ...options,
    fullTree: true,
    collectionMode: "all",
    fullTreeDate: today,
    includeIncoming: true,
    activeMonth: today.slice(0, 7),
    calendarRange: { start: today, end: today },
  });
  const day = projection.years.flatMap((year) => year.months)
    .flatMap((month) => month.weeks).flatMap((week) => week.days)
    .find((item) => item.date === today);
  const result = {};
  const childrenOf = (node) => [...(node.children || node.categories || []), ...(node.entries || [])];
  const unfinished = (entry) => entry && entry.task.isTask !== false && !entry.task.isProjectionContext
    && entry.task.canViewDetails !== false && !["completed", "terminated"].includes(entry.workflowState);
  for (const mode of ["all", "incoming", "outgoing", ...(options.masterTree ? ["master"] : []), ...(options.separateMemo ? ["memo"] : [])]) {
    const ids = new Set();
    const visit = (node, carried = false) => {
      if (options.separateMemo && mode === "master" && node.defaultRole === "memo") return false;
      if (mode === "memo" && isPersonalFallbackNode(node)) return false;
      if (mode === "memo" && node.defaultRole === "memo") carried = true;
      const entry = node.task ? node : node.taskEntry;
      const seed = mode !== "memo" && entry && (personalTaskMembership(entry.task, mode, options.currentUserId)
        || (mode === "master" && entry.legacyMemoNodeId));
      const matches = childrenOf(node).map((child) => visit(child, carried || seed)).some(Boolean);
      if ((carried || seed || matches) && unfinished(entry)) ids.add(entry.id);
      return Boolean(seed || matches);
    };
    for (const node of [...(day?.categories || []), ...(day?.rootEntries || [])]) {
      // Old APIs keep intake beside memo; it is no longer shown in either entry.
      const legacyIntake = options.separateMemo && options.legacyMemo
        && isPersonalFallbackNode(node);
      if (mode === "master" && legacyIntake) continue;
      visit(node);
    }
    result[mode] = ids.size;
  }
  return result;
}
