import { isOwnUnifiedMemoTask } from "./taskPersonalTaskMembership.js";

// Original identity follows the task across daily rollover, never the number
// of visible cards or their present parent labels.
export function isOriginalTimelineTask(task, ownerId, categoryId = "", incoming = false) {
  if (incoming || !ownerId || (task?.createdByUserId && String(task.createdByUserId) !== String(ownerId))
    || (String(task?.personalWorkOwnerId || "") !== String(ownerId) && !isOwnUnifiedMemoTask(task, ownerId))) return false;
  const original = String(task.originalTodoCategoryId || "");
  return original ? original === String(categoryId) : !categoryId;
}

export function personalTaskPositionCount(taskId, version) {
  const id = String(taskId);
  return (version?.categories || []).filter((row) => String(row.contentTaskId || "") === id && row.displayType !== "label").length
    + (version?.taskPlacements || []).filter((row) => String(row.taskId) === id && !row.hidden).length;
}
