export const PROJECT_PROGRESS_FILTERS = Object.freeze({
  ALL: "all",
  NORMAL: "normal",
  RISK: "risk",
  PAUSED: "paused",
  COMPLETED: "completed",
});

export const PROJECT_PROGRESS_FILTER_OPTIONS = Object.freeze([
  { value: PROJECT_PROGRESS_FILTERS.ALL, label: "全部项目" },
  { value: PROJECT_PROGRESS_FILTERS.NORMAL, label: "正常" },
  { value: PROJECT_PROGRESS_FILTERS.RISK, label: "风险" },
  { value: PROJECT_PROGRESS_FILTERS.PAUSED, label: "暂停" },
  { value: PROJECT_PROGRESS_FILTERS.COMPLETED, label: "已完成" },
]);

const progressFilterByHealth = Object.freeze({
  正常: PROJECT_PROGRESS_FILTERS.NORMAL,
  风险: PROJECT_PROGRESS_FILTERS.RISK,
  暂停: PROJECT_PROGRESS_FILTERS.PAUSED,
  完结: PROJECT_PROGRESS_FILTERS.COMPLETED,
});

function validCalendarDay(value) {
  const match = typeof value === "string" && value.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return "";
  const [, year, month, day] = match.map(Number);
  const check = new Date(0);
  check.setUTCFullYear(year, month - 1, day);
  return year > 0 && check.getUTCFullYear() === year
    && check.getUTCMonth() === month - 1 && check.getUTCDate() === day ? value : "";
}

export function projectRiskLevel(project, today, projectWorkflow = {}, stageWorkflow = {}) {
  if (!validCalendarDay(today)) throw new TypeError("A valid current calendar day is required");

  const projectDue = validCalendarDay(project?.due);
  if (projectDue && projectDue < today) return "逾期";
  if ((projectWorkflow.completedStatuses || []).includes(project?.status)) return "正常";
  if (projectWorkflow.pausedStatus && project?.status === projectWorkflow.pausedStatus) return "正常";
  const manualRisk = project?.projectRiskOverride || project?.extension?.projectRiskOverride;
  if (manualRisk === "正常" || manualRisk === "风险") return manualRisk;

  const completedStageStatus = stageWorkflow.completedStatus || "已完成";
  const currentIndex = Number.isInteger(project?.stageIndex)
    ? project.stageIndex
    : Math.max(0, (project?.stages || []).findIndex((stage) => (
      stage?.id != null && project?.currentStageId != null
      && String(stage.id) === String(project.currentStageId)
    )));
  const stages = Array.isArray(project?.stages) ? project.stages : [];
  const hasLateOpenStage = stages.some((stage, index) => {
    if (index < currentIndex || stage?.status === completedStageStatus) return false;
    const plannedDue = validCalendarDay(stage?.plannedDue || project?.stageDueDates?.[index]);
    return Boolean(plannedDue && plannedDue < today);
  });

  return hasLateOpenStage ? "风险" : "正常";
}

export function projectHealthLabel(project, today, workflow = {}, stageWorkflow = {}) {
  const riskLevel = projectRiskLevel(project, today, workflow, stageWorkflow);
  if (riskLevel === "逾期") return riskLevel;
  if ((workflow.completedStatuses || []).includes(project?.status)) return "完结";
  if (project?.status === workflow.pausedStatus) return "暂停";
  return riskLevel;
}

export function projectHealthTone(project, today, workflow = {}, stageWorkflow = {}) {
  const riskLevel = projectRiskLevel(project, today, workflow, stageWorkflow);
  if (riskLevel === "逾期") return "danger";
  if (riskLevel === "风险" || project?.status === workflow.pausedStatus) return "warn";
  return "normal";
}

export function projectProgressFilterValue(project, today, workflow = {}, stageWorkflow = {}) {
  const health = projectHealthLabel(project, today, workflow, stageWorkflow);
  if (health !== "逾期") return progressFilterByHealth[health] ?? null;
  // Keep overdue cards in the progress filters while preserving their overdue label and group.
  if ((workflow.completedStatuses || []).includes(project?.status)) return PROJECT_PROGRESS_FILTERS.COMPLETED;
  if (workflow.pausedStatus && project?.status === workflow.pausedStatus) return PROJECT_PROGRESS_FILTERS.PAUSED;
  return PROJECT_PROGRESS_FILTERS.RISK;
}

export function matchesProjectProgress(project, selectedProgress, today, workflow = {}, stageWorkflow = {}) {
  if (Array.isArray(selectedProgress)) {
    return !selectedProgress.length || selectedProgress.includes(PROJECT_PROGRESS_FILTERS.ALL)
      || selectedProgress.includes(projectProgressFilterValue(project, today, workflow, stageWorkflow));
  }
  if (!selectedProgress || selectedProgress === PROJECT_PROGRESS_FILTERS.ALL) return true;
  return projectProgressFilterValue(project, today, workflow, stageWorkflow) === selectedProgress;
}
