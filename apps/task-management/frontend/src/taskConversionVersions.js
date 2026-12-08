// Positions and shared content have independent versions. Never silently use
// an empty guard when a selected task is missing from the current snapshot.
export function taskConversionVersions(nodes, tasksById) {
  const versions = {};
  for (const node of nodes) {
    const taskId = String(node?.timelineContentTaskId || node?.taskId
      || (node?.kind === "task" ? node.entityId : "") || "");
    if (!taskId) {
      if (node?.kind === "task") throw new Error("任务信息尚未同步，请刷新后重试");
      continue;
    }
    const task = tasksById.get(taskId);
    if (!task || !Number.isSafeInteger(Number(task.version)) || Number(task.version) < 1) {
      throw new Error("任务信息尚未同步，请刷新后重试");
    }
    versions[taskId] = task.version;
  }
  return versions;
}
