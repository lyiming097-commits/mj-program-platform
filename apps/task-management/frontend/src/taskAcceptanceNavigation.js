// Use the receiver's saved occurrence, which may already live in a dated map.
// Never substitute the task's original/source position for an acceptance target.
export function taskAcceptanceLocation(task, placement, currentUserId = "") {
  const nodeId = Array.isArray(placement?.nodeIds) ? placement.nodeIds.find(id => typeof id === "string" && id) : "";
  if (!task?.id || !placement?.mapId || !nodeId) return null;
  const context = placement.mapContext || {};
  const departmentId = context.departmentId || task.assigneeDepartmentId || "";
  const department = context.scope ? context.scope === "department" : Boolean(departmentId);
  const userId = context.ownerUserId || task.assigneeUserId || currentUserId;
  const date = !department && context.kind === "daily" ? context.effectiveDate : "";
  return {
    nodeId: `map:${placement.mapId}:${nodeId}`, taskId: String(task.id),
    targetView: department ? "department" : "personal",
    targetProjectionKey: department ? "department" : `personal:${userId}`,
    treeScope: department ? "department" : "person", treeDepartmentId: department ? departmentId : "",
    treeUserId: department ? "" : userId, master: !department && !date, canNavigate: true,
    ...(date ? { timeline: true, timelineDate: date, timelineMonthKey: date.slice(0, 7) } : {}),
    acceptancePosition: { mapId: placement.mapId, nodeId },
  };
}
