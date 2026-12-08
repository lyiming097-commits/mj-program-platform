import { scheduleProjectSummary } from "./schedule-loading.js";

const STAGE_CARD_FIELDS = [
  "id", "stageKey", "name", "sequenceNo", "lifecyclePeriod",
  "estimatedDays", "dueDays", "status", "plannedDue", "actualEnd",
];

// Project cards never retain a detail draft or its task/attachment graph.
export function projectCardSummary(project) {
  const { _scheduleSummary, ...base } = scheduleProjectSummary(project);
  return {
    ...base,
    weeklyReport: project.weeklyReport ? { ...project.weeklyReport } : null,
    commentSummary: project.commentSummary ? { ...project.commentSummary } : null,
    priority: project.priority || project.extension?.priority || "",
    customerExternalId: project.customerExternalId || "",
    customer: project.customer || "",
    stageIndex: project.stageIndex,
    access: { ...project.access },
    stages: (project.stages || []).map((stage) => Object.fromEntries(
      STAGE_CARD_FIELDS.map((key) => [key, stage[key]]),
    )),
    _cardSummary: true,
  };
}

export function isProjectSummary(project) {
  return Boolean(project?._cardSummary || project?._scheduleSummary);
}
