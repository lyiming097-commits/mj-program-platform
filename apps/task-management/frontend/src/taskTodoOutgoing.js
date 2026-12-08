import { normalizeTaskWorkflowState } from "./taskWorkflow.js";

export function outgoingTaskGroups(tasks, userId, departmentNames = new Map()) {
  const groups = new Map();
  for (const task of tasks) {
    if (!task || task.isTask === false || task.isDeleted || task.isProjectionContext
      || task.canViewDetails === false || String(task.createdBy || "") !== String(userId || "")) continue;
    const recipients = (task.assignees || []).filter((person) => String(person.userId || "") !== String(userId)
      && person.userId);
    if (!recipients.length) continue;
    const departmentId = String(task.sourceDepartmentId || task.originDepartmentId || "");
    const sources = (task.sourceScope || task.originScope) === "department" && departmentId
      ? [{ key: `department:${departmentId}`, name: departmentNames.get(departmentId)
        || task.originDepartmentName || `部门 ${departmentId}`, type: "department" }]
      : recipients.map((person) => ({ key: `person:${person.userId}`,
        name: person.userName || person.name || person.userId, type: "person" }));
    for (const source of sources) {
      if (!groups.has(source.key)) groups.set(source.key, { ...source, tasks: [] });
      groups.get(source.key).tasks.push(task);
    }
  }
  return [...groups.values()].sort((left, right) => left.type.localeCompare(right.type)
    || left.name.localeCompare(right.name, "zh-CN") || left.key.localeCompare(right.key));
}

export function outgoingUnfinishedCount(groups, today) {
  const ids = new Set();
  for (const group of groups) for (const task of group.tasks) {
    if (!['completed', 'terminated'].includes(normalizeTaskWorkflowState(task, undefined, today))) ids.add(task.id);
  }
  return ids.size;
}
