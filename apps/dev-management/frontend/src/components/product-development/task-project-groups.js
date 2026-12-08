import { isTaskCompleted } from "./task-completion.js";

// The input already carries the active view's filtering and task order.
export function groupTasksByProject(tasks, projects, {
  keyPrefix,
  completedStatus,
  completedStatuses,
} = {}) {
  const projectById = new Map(projects.map((project) => [String(project.id), project]));
  const groups = new Map();
  for (const task of tasks) {
    const projectId = String(task.projectId);
    const project = projectById.get(projectId);
    if (!groups.has(projectId)) {
      groups.set(projectId, {
        key: `${keyPrefix}|project:${projectId}`,
        label: project?.name || task.projectName,
        items: [],
      });
    }
    const group = groups.get(projectId);
    group.items.push(task);
  }
  const openCount = (items) => items.filter((task) => !isTaskCompleted(task, { completedStatus, completedStatuses })).length;
  return [...groups.values()].map((group, index) => ({
    ...group,
    sequenceNo: index + 1,
    openCount: openCount(group.items),
  }));
}
