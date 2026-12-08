import { isLabelNode } from "./taskNodePresentation.js";
import { taskWorkflowDisplayState, TASK_WORKFLOW_DISPLAY_STATES as TASK_WORKFLOW_STATES } from "./taskWorkflow.js";

// Consume the exact, unfolded personal-work projection used by the mind map.
// Calendar filtering, carried branches and whole-branch archiving stay upstream.
export function personalBoardTasks(root, group = "") {
  const tasks = new Map();
  const visit = (node) => {
    if (node.timelineTaskGroupRoot && group && node.timelineTaskGroup !== group) return;
    const id = String(node.taskId || node.entityId || "");
    if (id && node.kind === "task" && !isLabelNode(node) && !node.quickCreate
      && !node.isProjectionContext && !node.detailsRedacted && node.canViewDetails !== false) {
      if (!tasks.has(id)) tasks.set(id, node);
    }
    (node.children || []).forEach(visit);
  };
  if (root) visit(root);
  return [...tasks.values()];
}

export function personalBoardStages(tasks, today) {
  const stages = TASK_WORKFLOW_STATES.map((stage) => ({ ...stage, tasks: [] }));
  const byState = new Map(stages.map((stage) => [stage.value, stage]));
  for (const task of tasks) byState.get(taskWorkflowDisplayState(task, today))?.tasks.push(task);
  return stages;
}
