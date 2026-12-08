export const TASK_PLANNING_HORIZONS = Object.freeze([
  { value: "short", label: "短期" },
  { value: "long", label: "长期" },
]);

// Mirrors TaskItem.save date normalization. Short/long is a manual task field;
// legacy event timestamps remain metadata and never create calendar positions.
export function projectTaskPlanningChange(task, changes, changedAt) {
  const next = { ...task, ...changes };
  if (next.startDate && next.estimatedCompletionDate && next.startDate > next.estimatedCompletionDate) {
    next.estimatedCompletionDate = "";
  }
  if ("planningHorizon" in changes) {
    next.planningHorizonManual = true;
    if (changes.planningHorizon === "long" && task.planningHorizon !== "long") next.planningHorizonChangedAt = changedAt;
  }
  const due = next.estimatedCompletionDate || "";
  const dueChanged = due !== (task.estimatedCompletionDate || "");
  if (dueChanged && due && !task.estimatedCompletionDate) next.estimatedCompletionSetAt = changedAt;
  if (!due) next.estimatedCompletionSetAt = "";
  return next;
}
