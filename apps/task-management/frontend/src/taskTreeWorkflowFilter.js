import { taskWorkflowDisplayState, taskWorkflowTodayDateOnly } from "./taskWorkflow.js";

export function isTaskWorkflowColorEnabled(
  node,
  selectedStageValues = [],
  today = taskWorkflowTodayDateOnly(),
) {
  // Structural and unsaved draft nodes have no persisted task stage to mute.
  if (!node || node.kind !== "task" || node.displayType === "label" || node.quickCreate === true
    || node.dailyWorkTask === true) return true;
  const workflowState = taskWorkflowDisplayState(node, today);
  return Array.isArray(selectedStageValues)
    && (selectedStageValues.includes(workflowState)
      || (workflowState.endsWith("_confirmation") && selectedStageValues.includes("pending_confirmation")));
}

// This is a display-only stage filter, applied after business membership/date
// rules. Selected tasks do not automatically retain unselected descendants.
export function filterTaskTreeByWorkflowStages(root, selectedStageValues = [], today = taskWorkflowTodayDateOnly(), revealNodeId = "", stagesForRoot = null) {
  if (!root) return root;
  const project = (node, inheritedStages) => {
    const stages = stagesForRoot?.(node) ?? inheritedStages;
    const childResults = (node.children || []).map(child => project(child, stages)).filter(result => result.node);
    const children = childResults.map(result => result.node);
    const isTask = node.kind === "task" && node.displayType !== "label";
    const matches = !isTask || node.id === revealNodeId || isTaskWorkflowColorEnabled(node, stages, today);
    const hasRequiredTask = childResults.some(result => result.hasRequiredTask);
    // Automatic assignee groups have no standalone content. Ordinary labels,
    // archive folders and fixed entry roots still survive an empty result.
    if (node.personalSummaryAssignee && !hasRequiredTask) return { node: null, hasRequiredTask: false };
    if (isTask && !matches && !hasRequiredTask) return { node: null, hasRequiredTask: false };
    const context = isTask && !matches;
    const unchanged = children.length === (node.children || []).length
      && children.every((child, index) => child === node.children[index])
      && Boolean(node.workflowFilterContext) === context
      && (!node.personalSummaryAssignee || node.summaryCount === children.length);
    return { node: unchanged ? node : { ...node, children, workflowFilterContext: context,
      ...(node.personalSummaryAssignee ? { summaryCount: children.length, meta: `${children.length}项` } : {}) },
      hasRequiredTask: (isTask && matches) || hasRequiredTask };
  };
  return project(root, selectedStageValues).node;
}
