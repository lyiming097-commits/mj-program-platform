export function projectDetailStageIndex(project, stageId) {
  const stages = Array.isArray(project?.stages) ? project.stages : [];
  if (stageId != null && String(stageId).trim()) {
    const taskStageIndex = stages.findIndex((stage) => (
      stage.id != null && String(stage.id) === String(stageId)
    ));
    if (taskStageIndex >= 0) return taskStageIndex;
  }
  const currentIndex = stages.findIndex((stage) => (
    stage.id != null && project?.currentStageId != null
      && String(stage.id) === String(project.currentStageId)
  ));
  if (currentIndex >= 0) return currentIndex;
  const fallbackIndex = project?.stageIndex;
  return Number.isInteger(fallbackIndex) && fallbackIndex >= 0 && fallbackIndex < stages.length
    ? fallbackIndex : 0;
}

export function projectStageExecutionStatus(project, index, projectWorkflow = {}, stageWorkflow = {}) {
  const currentIndex = projectDetailStageIndex(project);
  if (index === currentIndex && projectWorkflow.pausedStatus && project?.status === projectWorkflow.pausedStatus) {
    return projectWorkflow.pausedStatus;
  }
  const status = project?.stages?.[index]?.status;
  if (status) return status;
  if ((projectWorkflow.completedStatuses || []).includes(project?.status) || index < currentIndex) {
    return stageWorkflow.completedStatus;
  }
  return index === currentIndex ? stageWorkflow.activeStatus : stageWorkflow.pendingStatus;
}
