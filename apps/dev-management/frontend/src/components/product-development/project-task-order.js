import { isTaskCompleted } from "./task-completion.js";

function taskKey(item) {
  return String(item?.id ?? "");
}

function baseOrder(left, right) {
  return Number(left.sortOrder ?? 0) - Number(right.sortOrder ?? 0)
    || Number(left.id ?? 0) - Number(right.id ?? 0);
}

function manualOrder(task) {
  return Number.isInteger(task.completedSortOrder) && task.completedSortOrder >= 0
    ? task.completedSortOrder : null;
}

function completionTime(task) {
  const time = Date.parse(task.completedTimestamp || task.completedAt || "");
  return Number.isFinite(time) ? time : -Infinity;
}

export function sortProjectDetailTasks(items, workflow = {}, completionGroups = true) {
  return [...(items || [])].sort((left, right) => {
    if (!completionGroups) return baseOrder(left, right);
    const leftDone = isTaskCompleted(left, workflow);
    const rightDone = isTaskCompleted(right, workflow);
    if (leftDone !== rightDone) return Number(leftDone) - Number(rightDone);
    if (!leftDone) return baseOrder(left, right);
    const leftOrder = manualOrder(left);
    const rightOrder = manualOrder(right);
    if ((leftOrder === null) !== (rightOrder === null)) return leftOrder === null ? 1 : -1;
    return (leftOrder !== null ? leftOrder - rightOrder : 0)
      || (completionTime(left) - completionTime(right) || 0)
      || baseOrder(left, right);
  });
}

export function projectTasksShareOrderGroup(left, right, workflow = {}, completionGroups = true) {
  return Boolean(left && right)
    && (!completionGroups || isTaskCompleted(left, workflow) === isTaskCompleted(right, workflow));
}

export function reorderProjectTasks(items, sourceId, targetId, placement = "before") {
  const tasks = Array.isArray(items) ? [...items] : [];
  const sourceKey = String(sourceId ?? "");
  const targetKey = String(targetId ?? "");
  const sourceIndex = tasks.findIndex((item) => taskKey(item) === sourceKey);
  const targetIndex = tasks.findIndex((item) => taskKey(item) === targetKey);
  if (
    !sourceKey
    || !targetKey
    || sourceIndex < 0
    || targetIndex < 0
    || sourceIndex === targetIndex
    || !["before", "after"].includes(placement)
  ) return tasks;

  let insertionIndex = targetIndex + (placement === "after" ? 1 : 0);
  const [moved] = tasks.splice(sourceIndex, 1);
  if (sourceIndex < insertionIndex) insertionIndex -= 1;
  tasks.splice(Math.max(0, Math.min(insertionIndex, tasks.length)), 0, moved);
  return tasks;
}
