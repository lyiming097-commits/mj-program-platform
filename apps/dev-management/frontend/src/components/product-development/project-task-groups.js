import { isTaskCompleted } from "./task-completion.js";
import { sortProjectDetailTasks } from "./project-task-order.js";

export function projectTaskGroups(tasks, groups = [], workflow = {}) {
  const rows = [{ id: null, name: "未分组", tasks: [] }, ...[...groups]
    .sort((a, b) => a.sortOrder - b.sortOrder || a.id - b.id).map(group => ({ ...group, tasks: [] }))];
  const byId = new Map(rows.map(group => [String(group.id ?? ""), group]));
  for (const task of tasks) (byId.get(String(task.taskGroupId ?? "")) || rows[0]).tasks.push(task);
  return rows.map(group => ({ ...group, tasks: sortProjectDetailTasks(group.tasks, workflow) }));
}

export function taskGroupLayout(groups, workflow = {}) {
  return groups.map(group => ({
    id: group.id,
    taskIds: group.tasks.map(task => task.id),
    completedTaskIds: group.tasks.filter(task => isTaskCompleted(task, workflow)).map(task => task.id),
  }));
}

export function moveTaskToGroup(groups, taskId, groupId, workflow = {}, targetId = null, placement = "after") {
  const next = groups.map(group => ({ ...group, tasks: [...group.tasks] }));
  const source = next.find(group => group.tasks.some(task => String(task.id) === String(taskId)));
  const target = next.find(group => String(group.id ?? "") === String(groupId ?? ""));
  if (!source || !target || String(taskId) === String(targetId)) return groups;
  const index = source.tasks.findIndex(task => String(task.id) === String(taskId));
  const [moved] = source.tasks.splice(index, 1);
  const done = isTaskCompleted(moved, workflow);
  const targetIndex = target.tasks.findIndex(task => String(task.id) === String(targetId));
  if (targetIndex >= 0 && isTaskCompleted(target.tasks[targetIndex], workflow) === done) {
    target.tasks.splice(targetIndex + (placement === "after" ? 1 : 0), 0, moved);
  } else {
    const firstDone = target.tasks.findIndex(task => isTaskCompleted(task, workflow));
    target.tasks.splice(done || firstDone < 0 ? target.tasks.length : firstDone, 0, moved);
  }
  return next;
}

export function moveTasksToGroup(groups, taskIds, groupId, workflow = {}) {
  if (!groups.some(group => String(group.id ?? "") === String(groupId ?? ""))) return groups;
  let next = groups;
  const uniqueIds = [...new Set((Array.isArray(taskIds) ? taskIds : []).map(id => String(id)))];
  for (const taskId of uniqueIds) {
    const source = next.find(group => group.tasks.some(task => String(task.id) === taskId));
    if (!source || String(source.id ?? "") === String(groupId ?? "")) continue;
    next = moveTaskToGroup(next, taskId, groupId, workflow);
  }
  return next;
}
