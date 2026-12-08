export const PROJECT_TEMPLATE_LIFECYCLE_FILTERS = Object.freeze({
  ALL: "",
});

export function buildProjectListTypes(templateTypes = [], projects = []) {
  const projectTypes = (Array.isArray(projects) ? projects : [])
    .map((project) => String(project?.type || ""))
    .filter((type) => type.trim());
  const typesWithProjects = new Set(projectTypes);
  const orderedTypes = [
    ...(Array.isArray(templateTypes) ? templateTypes : []),
    ...projectTypes,
  ].map((type) => String(type || "")).filter((type) => type.trim());

  return [...new Set(orderedTypes)].filter((type) => typesWithProjects.has(type));
}

export function resolveProjectListType(selectedType = "", projectTypes = []) {
  const types = Array.isArray(projectTypes) ? projectTypes : [];
  const selected = String(selectedType || "");
  return types.includes(selected) ? selected : types[0] || "";
}

function stageName(stage) {
  return String(stage?.name || "").trim();
}

export function currentProjectStage(project = {}) {
  const stages = Array.isArray(project.stages) ? project.stages : [];
  const currentStageId = String(project.currentStageId ?? "").trim();
  if (currentStageId) {
    const linkedStage = stages.find((stage) => String(stage?.id ?? "") === currentStageId);
    if (linkedStage) return linkedStage;
  }

  const stageIndex = Number(project.stageIndex);
  return Number.isInteger(stageIndex) && stageIndex >= 0 ? stages[stageIndex] || null : null;
}

export function currentProjectStageName(project = {}) {
  return stageName(currentProjectStage(project));
}

export function currentProjectLifecyclePeriod(project = {}) {
  return String(currentProjectStage(project)?.lifecyclePeriod || "").trim();
}

export function buildProjectLifecyclePeriodFilterOptions(periods = []) {
  const options = [];
  const seen = new Set();
  (Array.isArray(periods) ? periods : []).forEach((period) => {
    const value = String(period?.value ?? period ?? "").trim();
    const label = String(period?.label ?? value).trim();
    if (!value || seen.has(value)) return;
    seen.add(value);
    options.push({ value, label: label || value });
  });
  return [
    { value: PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL, label: "全部项目周期" },
    ...options,
  ];
}

export function projectLifecyclePeriodFilterValue(selectedPeriod = "", options = []) {
  const period = String(selectedPeriod || "").trim();
  if (!period) return PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL;
  return (Array.isArray(options) ? options : []).some((option) => (
    String(option?.value ?? option).trim() === period
  )) ? period : PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL;
}

export function matchesProjectLifecyclePeriod(project, selectedPeriod = "") {
  const period = String(selectedPeriod || "").trim();
  if (!period || period === PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL) return true;
  return currentProjectLifecyclePeriod(project) === period;
}
