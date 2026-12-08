import { isOwnUnifiedMemoTask, personalTaskMembership, taskCreatorId } from "./taskPersonalTaskMembership.js";

export const personalFallbackNames = Object.freeze({
  "external-created": "其他视图（我创建的）",
  incoming: "他人交办我的",
});

export function isPersonalFallbackRole(role) {
  return Object.hasOwn(personalFallbackNames, role);
}

export function isPersonalFallbackNode(node) {
  return isPersonalFallbackRole(node?.timelineDefaultRole || node?.defaultRole)
    && !node.timelineContentTaskId && !node.contentTaskId;
}

// Memo is a manual workspace. Keep automatic intake in storage for the task
// pool, but omit its complete branches from memo presentation and lookup.
export function withoutAutomaticMemoBranches(root, insideMemo = false) {
  if (!root) return root;
  if (insideMemo && isPersonalFallbackNode(root)) return null;
  const memo = insideMemo || root.timelineMemoRoot || root.defaultRole === "memo" || root.id === "scope-root:memo";
  const before = root.children || [];
  const children = before.map((child) => withoutAutomaticMemoBranches(child, memo)).filter(Boolean);
  return children.length === before.length && children.every((child, index) => child === before[index])
    ? root : { ...root, children };
}

export function personalFallbackRole(task, ownerId) {
  if (!personalTaskMembership(task, "master", ownerId)) return "";
  if (personalTaskMembership(task, "incoming", ownerId)) return "incoming";
  if (isOwnUnifiedMemoTask(task, ownerId)) return "";
  if (taskCreatorId(task) === String(ownerId)
    && String(task.personalWorkOwnerId || "") !== String(ownerId)) return "external-created";
  return "";
}
