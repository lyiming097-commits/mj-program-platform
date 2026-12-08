function taskStageIndex(task, stages, indices, names) {
  const linkedIndex = task.stageId == null ? -1 : indices.get(Number(task.stageId)) ?? -1;
  if (linkedIndex >= 0) return linkedIndex;
  if (typeof task.stageIndex === "string") {
    const namedIndex = names.get(task.stageIndex) ?? -1;
    if (namedIndex >= 0) return namedIndex;
  }
  if (task.stageIndex == null || task.stageIndex === "") return -1;
  const numericIndex = Number(task.stageIndex);
  return Number.isInteger(numericIndex) && numericIndex >= 0 && numericIndex < stages.length
    ? numericIndex : -1;
}

export function taskRowsForStartedStages(project) {
  const stages = project.stages || [];
  const indices = new Map();
  const names = new Map();
  stages.forEach((stage, index) => {
    if (stage.id != null && !indices.has(Number(stage.id))) indices.set(Number(stage.id), index);
    if (!names.has(stage.name)) names.set(stage.name, index);
  });
  const linkedCurrentIndex = project.currentStageId == null ? -1 : indices.get(Number(project.currentStageId)) ?? -1;
  const fallbackIndex = project.stageIndex;
  const currentIndex = linkedCurrentIndex >= 0 ? linkedCurrentIndex
    : Number.isInteger(fallbackIndex) && fallbackIndex >= 0 && fallbackIndex < stages.length
      ? fallbackIndex : -1;

  return (project.tasks || []).flatMap((task, taskIndex) => {
    const stageIndex = taskStageIndex(task, stages, indices, names);
    if (stageIndex >= 0 && currentIndex >= 0 && stageIndex > currentIndex && task.isModified !== true) return [];
    return [{
      ...task,
      projectId: project.id,
      projectName: project.name,
      projectType: project.type,
      taskIndex,
      stageIndex,
      stage: stages[stageIndex]?.name || "未指定节点",
    }];
  });
}
