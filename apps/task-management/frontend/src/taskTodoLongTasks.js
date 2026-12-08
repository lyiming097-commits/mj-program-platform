import { calendarDate } from "./taskCalendar.js";
import { taskIncomingSource } from "./taskTodoIncoming.js";
import { normalizeTaskWorkflowState } from "./taskWorkflow.js";

const ENDED_STATES = new Set(["completed", "terminated"]);

export function personalLongTaskGroups(tasks, today, state = {}, userId = "") {
  const categories = new Map((state.categories || []).map((row) => [String(row.id), row]));
  const placements = new Map((state.taskPlacements || []).map((row) => [String(row.taskId), row]));
  const readableTasks = new Map((tasks || []).filter((task) => task?.canViewDetails !== false
    && !task?.detailsRedacted && !task?.isProjectionContext).map((task) => [String(task.id), task]));
  const visibleTasks = new Map();
  for (const task of tasks || []) {
    const id = String(task?.id || "");
    if (!id || visibleTasks.has(id) || task?.planningHorizon !== "long" || task?.isTask === false
      || task?.canViewDetails === false || task?.detailsRedacted || task?.isProjectionContext
      || ENDED_STATES.has(normalizeTaskWorkflowState(task, undefined, today))) continue;
    visibleTasks.set(id, task);
  }

  const pathFor = (id) => {
    const parts = [];
    const seen = new Set();
    let kind = "task";
    let current = id;
    while (current && !seen.has(`${kind}:${current}`)) {
      seen.add(`${kind}:${current}`);
      if (kind === "task") {
        const placement = placements.get(current);
        if (!placement) break;
        if (placement.parentTaskId) {
          const parent = readableTasks.get(String(placement.parentTaskId));
          if (parent) parts.unshift(parent.content || parent.title || "未命名任务");
          current = String(placement.parentTaskId);
        } else if (placement.categoryId) {
          kind = "category";
          current = String(placement.categoryId);
        } else break;
      } else {
        const category = categories.get(current);
        if (!category) break;
        if (category.name) parts.unshift(category.name);
        if (category.parentId) current = String(category.parentId);
        else if (category.parentTaskId) {
          kind = "task";
          current = String(category.parentTaskId);
        } else break;
      }
    }
    return parts.join(" / ");
  };

  const groups = [
    { key: "overdue", title: "逾期", tasks: [] },
    { key: "other", title: "其他长期", tasks: [] },
  ];
  for (const [id, task] of visibleTasks) {
    const dueDate = calendarDate(task.estimatedCompletionDate);
    const source = taskIncomingSource(task, userId);
    const path = pathFor(id) || source?.name || "";
    const group = dueDate && dueDate < today ? groups[0] : groups[1];
    group.tasks.push({ task, path, dueDate });
  }
  for (const group of groups) group.tasks.sort((left, right) => {
    const byId = String(left.task.id).localeCompare(String(right.task.id), undefined, { numeric: true });
    if (!left.dueDate && !right.dueDate) return byId;
    if (!left.dueDate) return 1;
    if (!right.dueDate) return -1;
    return (group.key === "overdue" ? right.dueDate.localeCompare(left.dueDate)
      : left.dueDate.localeCompare(right.dueDate))
      || byId;
  });
  return groups;
}
