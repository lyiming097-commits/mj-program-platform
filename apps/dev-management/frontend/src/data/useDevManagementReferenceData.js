import { reactive, ref } from "vue";

import { getDevManagementMetadata, listTemplates, listProjectTemplateSummaries } from "@/api/dev-management";

const metadata = ref(null);
const templates = ref([]);
const metadataLoading = ref(false);
const templatesLoading = ref(false);
const templatesLoaded = ref(false);
const metadataError = ref("");
const templatesError = ref("");
let metadataRequest = null;
let templatesRequest = null;
const templateSummaries = ref([]);
const templateSummariesLoaded = ref(false);
const templateSummariesLoading = ref(false);
const templateSummariesError = ref("");
let templateSummariesRequest = null;

export const referenceOptions = reactive({
  requirementViews: [],
  softwareDefectViews: [],
  priorityOptions: [],
  monthOptions: [],
  requirementStageOptions: [],
  requirementTypeOptions: [],
  softwareDefectStageOptions: [],
  softwareDefectTypeOptions: [],
  projectStatusOptions: [],
  lifecyclePeriodOptions: [],
  riskOptions: [],
  taskStatusOptions: [],
  permissionRoles: [],
  permissionScopeTypes: [],
  auditObjectTypes: [],
  auditActions: [],
});

export const referenceDefaults = reactive({
  requirement: {},
  softwareDefect: {},
  project: {},
  projectStage: {},
  task: {},
  version: {},
});

export const referenceWorkflows = reactive({
  requirement: {},
  softwareDefect: {},
  project: {},
  projectStage: {},
  task: {},
  version: {},
});

export const projectTemplates = reactive({});
export const projectTypeOptions = reactive([]);

function values(items) {
  return (Array.isArray(items) ? items : []).map((item) => item.value);
}

function replaceArray(target, items) {
  target.splice(0, target.length, ...items);
}

function replaceObject(target, values) {
  for (const key of Object.keys(target)) delete target[key];
  Object.assign(target, values || {});
}

function applyMetadata(data) {
  metadata.value = data;
  replaceArray(referenceOptions.requirementViews, (data?.requirements?.groupingModes || []).map((item) => ({
    id: item.value,
    label: item.label,
  })));
  replaceArray(referenceOptions.softwareDefectViews, (data?.softwareDefects?.groupingModes || []).map((item) => ({
    id: item.value,
    label: item.label,
  })));
  replaceArray(referenceOptions.priorityOptions, ["全部优先级", ...values(data?.requirements?.priorities)]);
  replaceArray(referenceOptions.monthOptions, ["全部月份", ...values(data?.requirements?.months)]);
  replaceArray(referenceOptions.requirementStageOptions, ["全部阶段", ...values(data?.requirements?.stages)]);
  replaceArray(
    referenceOptions.requirementTypeOptions,
    values(data?.requirements?.types || data?.requirements?.sources),
  );
  replaceArray(referenceOptions.softwareDefectStageOptions, [
    "全部阶段", ...values(data?.softwareDefects?.stages),
  ]);
  replaceArray(referenceOptions.softwareDefectTypeOptions, values(data?.softwareDefects?.types));
  replaceArray(referenceOptions.projectStatusOptions, ["全部状态", ...values(data?.projects?.statuses)]);
  replaceArray(referenceOptions.lifecyclePeriodOptions, data?.projectStages?.lifecyclePeriods || []);
  replaceArray(referenceOptions.riskOptions, ["全部风险", ...values(data?.projects?.risks)]);
  replaceArray(referenceOptions.taskStatusOptions, ["全部状态", ...values(data?.tasks?.statuses)]);
  replaceArray(referenceOptions.permissionRoles, data?.permissions?.roles || []);
  replaceArray(referenceOptions.permissionScopeTypes, data?.permissions?.scopeTypes || []);
  replaceArray(referenceOptions.auditObjectTypes, data?.audit?.objectTypes || []);
  replaceArray(referenceOptions.auditActions, data?.audit?.actions || []);
  replaceObject(referenceDefaults.requirement, data?.requirements?.defaults);
  replaceObject(referenceDefaults.softwareDefect, data?.softwareDefects?.defaults);
  replaceObject(referenceDefaults.project, data?.projects?.defaults);
  replaceObject(referenceDefaults.projectStage, data?.projectStages?.defaults);
  replaceObject(referenceDefaults.task, data?.tasks?.defaults);
  replaceObject(referenceDefaults.version, data?.versions?.defaults);
  replaceObject(referenceWorkflows.requirement, data?.requirements?.workflow);
  replaceObject(referenceWorkflows.softwareDefect, data?.softwareDefects?.workflow);
  replaceObject(referenceWorkflows.project, data?.projects?.workflow);
  replaceObject(referenceWorkflows.projectStage, data?.projectStages?.workflow);
  replaceObject(referenceWorkflows.task, data?.tasks?.workflow);
  replaceObject(referenceWorkflows.version, data?.versions?.workflow);
}

function applyTemplates(items) {
  templates.value = Array.isArray(items) ? items : [];
  for (const key of Object.keys(projectTemplates)) delete projectTemplates[key];
  for (const template of templates.value) {
    if (template?.type) projectTemplates[template.type] = template;
  }
  replaceArray(projectTypeOptions, templates.value
    .filter((template) => Array.isArray(template?.stages) && template.stages.length > 0)
    .map((template) => template.type));
}

async function loadMetadata({ force = false } = {}) {
  if (metadataRequest && !force) return metadataRequest;
  if (metadata.value && !force) return metadata.value;
  metadataLoading.value = true;
  metadataError.value = "";
  metadataRequest = getDevManagementMetadata()
    .then((data) => {
      applyMetadata(data);
      return data;
    })
    .catch((error) => {
      metadataError.value = error instanceof Error ? error.message : "业务选项加载失败";
      throw error;
    })
    .finally(() => {
      metadataLoading.value = false;
      metadataRequest = null;
    });
  return metadataRequest;
}

async function loadProjectTemplates({ force = false } = {}) {
  if (templatesRequest) return templatesRequest;
  if (templatesLoaded.value && !force) return templates.value;
  templatesLoading.value = true;
  templatesError.value = "";
  templatesRequest = listTemplates({ active: "true" })
    .then((items) => {
      applyTemplates(items);
      templatesLoaded.value = true;
      return templates.value;
    })
    .catch((error) => {
      templatesError.value = error instanceof Error ? error.message : "项目模板加载失败";
      throw error;
    })
    .finally(() => {
      templatesLoading.value = false;
      templatesRequest = null;
    });
  return templatesRequest;
}

async function loadProjectTemplateSummaries({ force = false } = {}) {
  if (templateSummariesRequest) return templateSummariesRequest;
  if (templateSummariesLoaded.value && !force) return templateSummaries.value;
  templateSummariesLoading.value = true;
  templateSummariesError.value = "";
  templateSummariesRequest = listProjectTemplateSummaries({ active: "true" })
    .then((items) => {
      templateSummaries.value = items;
      templateSummariesLoaded.value = true;
      return items;
    })
    .catch((error) => {
      templateSummariesError.value = error instanceof Error ? error.message : "项目模板摘要加载失败";
      throw error;
    })
    .finally(() => {
      templateSummariesLoading.value = false;
      templateSummariesRequest = null;
    });
  return templateSummariesRequest;
}

export function setProjectTemplates(items) {
  applyTemplates(items);
  templatesLoaded.value = true;
}

export function useDevManagementReferenceData() {
  return {
    templateSummaries,
    templateSummariesLoaded,
    templateSummariesLoading,
    templateSummariesError,
    loadProjectTemplateSummaries,
    metadata,
    templates,
    metadataLoading,
    templatesLoading,
    templatesLoaded,
    metadataError,
    templatesError,
    options: referenceOptions,
    defaults: referenceDefaults,
    workflows: referenceWorkflows,
    projectTemplates,
    projectTypeOptions,
    loadMetadata,
    loadProjectTemplates,
  };
}
