const text = value => String(value ?? "").trim();

export function isPendingPoolTask(task, recipient) {
  if (!task || task.isTask !== true || task.isDeleted || task.acceptanceSupported === false
    || task.recordOrigin === "external" || task.record_origin === "external" || task.external
    || text(task.workflowStage ?? task.workflow_stage) !== "processing"
    || text(task.acceptanceState ?? task.acceptance_state) !== "pending_acceptance") return false;
  if (!recipient) return true;
  return recipient.kind === "department"
    ? text(task.assigneeDepartmentId) === text(recipient.id)
    : !text(task.assigneeDepartmentId)
      && text(task.assignees?.[0]?.userId || task.assigneeUserId) === text(recipient.id);
}

export function isPlaceablePoolItem(item, recipient) {
  const task = item?.task;
  if (text(task?.recordOrigin || task?.record_origin) !== "external") return isPendingPoolTask(task, recipient);
  if (!task || task.isTask !== true || task.isDeleted || Number(item.scheduledCount || 0) > 0
    || !["external"].includes(text(task.recordOrigin || task.record_origin))
    || ["completed", "terminated"].includes(text(task.workflowStage || task.workflow_stage))) return false;
  return !recipient || (recipient.kind === "department"
    ? text(task.assigneeDepartmentId) === text(recipient.id)
    : !text(task.assigneeDepartmentId) && text(task.assignees?.[0]?.userId || task.assigneeUserId) === text(recipient.id));
}

export function poolReferenceSupported(pool, item) {
  return text(item?.task?.recordOrigin || item?.task?.record_origin) === "external"
    ? item?.placementAction === "reference" && pool?.acceptanceSupported === true
    : pool?.independentAcceptanceSupported === true;
}

// Reassignment can leave an old visible reference. Pool membership is the
// current recipient's acceptance state, independent of saved tree positions.
export function pendingPoolItems(items = [], recipient) {
  const byTask = new Map();
  for (const item of items) {
    const id = text(item.task?.id);
    if (!id) continue;
    const previous = byTask.get(id);
    if (!previous || Number(item.task.version || 0) > Number(previous.task.version || 0)) byTask.set(id, item);
  }
  return [...byTask.values()].filter(item => isPlaceablePoolItem(item, recipient));
}
