import { isLabelNode } from "./taskNodePresentation.js";

const isTask = (node) => node.kind === "task" && !isLabelNode(node) && node.isTask !== false && !node.quickCreate;
const isHorizonTask = (node) => isTask(node) && node.canViewDetails !== false
  && !node.detailsRedacted && !node.isProjectionContext;

// Count each task's own cycle, never the extra context carried by a filter.
export function countPersonalTaskHorizons(root) {
  const counts = { all: 0, short: 0, long: 0 }, seen = new Set();
  const visit = (node) => {
    const id = String(node.taskId || node.entityId || node.id);
    if (isHorizonTask(node) && !seen.has(id)) {
      seen.add(id);
      counts.all += 1;
      counts[node.planningHorizon === "long" ? "long" : "short"] += 1;
    }
    (node.children || []).forEach(visit);
  };
  if (root) visit(root);
  return counts;
}

// These are projections of saved positions. Never write the grouping as a
// parent, duplicate a task, or re-filter descendants carried by a matching task.
export function filterPersonalTasksByHorizon(root, horizon = "short") {
  if (horizon === "all") return root;
  const taskPresence = new WeakMap();
  const hasTask = (node) => {
    if (!taskPresence.has(node)) taskPresence.set(node, isTask(node) || (node.children || []).some(hasTask));
    return taskPresence.get(node);
  };
  const select = (node) => {
    if (node.quickCreate) return node;
    if (isHorizonTask(node)
      && (node.planningHorizon === "long" ? "long" : "short") === horizon) return node;
    const children = (node.children || []).map(select).filter(Boolean);
    return children.length ? { ...node, children } : null;
  };
  return { ...root, children: (root.children || []).map(branch => select(branch)
    || (horizon === "short" && !hasTask(branch) ? branch : null)).filter(Boolean) };
}
