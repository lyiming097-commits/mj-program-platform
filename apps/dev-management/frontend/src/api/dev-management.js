import { receiveWeeklySummary } from "@/components/product-development/weekly-report-state";
import { apiDelete, apiFetchRaw, apiGet, apiPatch, apiPost, apiUploadWithProgress } from "@/api";
import { normalizeProductCatalogResponse } from "@/data/product-catalog-response";
import { normalizeProductCommentAcceptors } from "@/data/product-comments";
import { normalizeCustomProductTreeType } from "@/data/custom-product-tree-type";
import { ATTACHMENT_UPLOAD_TIMEOUT_MS } from "@/components/product-development/attachment-upload";
import { taskCalendarDate } from "@/components/product-development/task-completion";
import { normalizeVersionLabel } from "@/components/product-development/version-label";
import { projectProducts, projectProductSelections } from "@/components/product-development/project-products";
import { projectCycle } from "@/components/product-development/project-cycle.js";
import {
  developmentPeriodFromParts,
  developmentPeriodPayload,
  UNPLANNED_DEVELOPMENT_PERIOD,
} from "@/components/product-development/requirement-development-period";

const API_ROOT = "/api/dev-management";

export function getDevManagementMetadata() {
  return apiGet(`${API_ROOT}/metadata`);
}

function itemsOf(data) {
  return Array.isArray(data?.items) ? data.items : Array.isArray(data) ? data : [];
}

function itemOf(data) {
  return data?.item ?? data;
}

async function allItems(path, params = {}) {
  const pageSize = Math.min(Number(params.pageSize) || 100, 100);
  const first = await apiGet(path, { pageSize, ...params });
  const items = itemsOf(first);
  const totalPages = Number(first?.totalPages || 1);
  for (let page = 2; page <= totalPages; page += 1) {
    const next = await apiGet(path, { pageSize, ...params, page });
    items.push(...itemsOf(next));
  }
  return items;
}

function mapAttachment(item = {}) {
  return {
    ...item,
    id: item.id,
    name: item.name || item.originalName || "未命名附件",
    originalName: item.originalName || item.name || "未命名附件",
    url: item.url || item.downloadUrl || "",
    downloadUrl: item.downloadUrl || item.url || "",
    previewUrl: item.previewUrl || item.downloadUrl || item.url || "",
    size: Number(item.size ?? item.sizeBytes ?? 0),
    category: item.category || item.metadata?.category || "general",
    createdAt: item.createdAt || item.uploadedAt || "",
    canDelete: item.canDelete !== false,
  };
}

function mapExpiredVersionAttachment(item = {}) {
  return {
    ...item,
    linkId: Number(item.linkId) || null,
    name: item.name || "已删除附件",
    originalName: item.name || "已删除附件",
    contentType: item.contentType || "application/octet-stream",
    size: Number(item.size || 0),
    category: item.category || "general",
    createdAt: item.uploadedAt || "",
    expiredAt: item.expiredAt || "",
    expired: true,
    canDelete: false,
  };
}

function asDate(value) {
  return value ? String(value).slice(0, 10) : "";
}

function extensionOf(value) {
  return value && typeof value === "object" ? value : {};
}

const REQUIREMENT_SCOPE_LEVELS = new Set([
  "productDomain", "categoryA", "categoryB", "levelFour", "product",
  "customDomain", "customDirectory", "customProduct",
]);

function normalizedRequirementScopeLevel(value) {
  return REQUIREMENT_SCOPE_LEVELS.has(value) ? value : "product";
}

function normalizedProductActivity(value) {
  if (value === true) return true;
  if (value === false) return false;
  return null;
}

function mapCustomProductSummary(item) {
  if (!item || typeof item !== "object") return null;
  return {
    ...item,
    id: Number(item.id || item.customProductId) || null,
    customProductId: Number(item.customProductId || item.id) || null,
    customTreeId: Number(item.customTreeId) || null,
    abbr: item.abbr || item.abbreviation || "",
    kingdeeCode: item.kingdeeCode || item.internalCode || "",
    isActive: item.effectiveActive !== false,
    isHistorical: item.effectiveActive === false,
    hasCoverImage: item.hasCover === true || item.hasCoverImage === true,
    coverThumbnailUrl: item.coverThumbnailUrl || "",
    coverPreviewUrl: item.coverPreviewUrl || "",
  };
}

function requirementScopePayload(values = {}) {
  const productScopeLevel = normalizedRequirementScopeLevel(values.productScopeLevel);
  const productSource = values.productSource === "custom" ? "custom" : "archive";
  if (productSource === "custom") {
    return {
      productSource,
      productScopeLevel,
      productArchiveId: null,
      customScopeNodeId: Number(values.customScopeNodeId) || null,
      productDomain: "",
      productCategoryA: "",
      productCategoryB: "",
    };
  }
  return {
    productSource,
    productScopeLevel,
    productArchiveId: productScopeLevel === "product" ? Number(values.productArchiveId) || null : null,
    productDomain: String(values.productDomain || "").trim(),
    productCategoryA: ["categoryA", "categoryB", "levelFour", "product"].includes(productScopeLevel)
      ? String(values.productCategoryA || "").trim()
      : "",
    ...(productScopeLevel === "levelFour" ? { levelFour: String(values.levelFour || "").trim() } : {}),
    productCategoryB: ["categoryB", "levelFour", "product"].includes(productScopeLevel)
      ? String(values.productCategoryB || "").trim()
      : "",
  };
}

function mapRequirementLink(item = {}) {
  return {
    ...item,
    description: item.description ?? item.summary ?? "",
    requirementType: item.requirementType ?? item.source ?? "",
    originApp: item.originApp || "",
    stage: item.stage || "",
    productSource: item.productSource === "custom" ? "custom" : "archive",
    productScopeLevel: normalizedRequirementScopeLevel(item.productScopeLevel),
    productArchiveId: Number(item.productArchiveId) || null,
    customTreeId: Number(item.customTreeId) || null,
    customScopeNodeId: Number(item.customScopeNodeId) || null,
    customProduct: mapCustomProductSummary(item.customProduct),
    productPath: Array.isArray(item.productPath) ? item.productPath : [],
    productIsActive: normalizedProductActivity(item.productIsActive),
    isManual: Boolean(item.isManual),
    isInherited: Boolean(item.isInherited),
    isConversion: Boolean(item.isConversion),
  };
}

export function mapRequirement(item = {}) {
  const softwareRecord = item.recordKind === "software" || Boolean(item.defectNo);
  return {
    ...item,
    id: item.id,
    requirementNo: item.requirementNo || item.defectNo || String(item.id || ""),
    recordKind: softwareRecord ? "software" : "hardware",
    isSoftwareDefect: softwareRecord,
    customer: item.customer || "",
    productSource: item.productSource === "custom" ? "custom" : "archive",
    productScopeLevel: normalizedRequirementScopeLevel(item.productScopeLevel),
    productArchiveId: Number(item.productArchiveId) || null,
    customTreeId: Number(item.customTreeId) || null,
    customScopeNodeId: Number(item.customScopeNodeId) || null,
    customProduct: mapCustomProductSummary(item.customProduct),
    productPath: Array.isArray(item.productPath) ? item.productPath : [],
    productIsActive: normalizedProductActivity(item.productIsActive),
    productDomain: item.productDomain || "",
    productCategoryA: item.productCategoryA || "",
    productCategoryB: item.productCategoryB || "",
    product: item.product || "",
    productKingdeeCode: item.productKingdeeCode || "",
    requirementType: item.requirementType ?? item.defectType ?? item.source ?? "",
    createdByUserId: item.createdByUserId || "",
    originApp: item.originApp || "",
    createdBy: item.createdBy || item.createdByUserId || "",
    submitDate: asDate(item.createdDate || item.createdAt),
    targetMonth: developmentPeriodFromParts(item.devYear, item.devMonth) || item.devMonth || UNPLANNED_DEVELOPMENT_PERIOD,
    description: item.description ?? item.summary ?? "",
    expectedOutcome: item.expectedOutcome ?? item.acceptance ?? "",
    score: item.score ?? 0,
    attachments: (item.attachments || []).map(mapAttachment),
    projects: (item.projects || []).map((project) => ({
      ...project,
      isManual: Boolean(project.isManual),
      isInherited: Boolean(project.isInherited),
      isConversion: Boolean(project.isConversion),
    })),
  };
}

export function mapSoftwareDefect(item = {}) {
  return {
    ...item,
    id: item.id,
    defectNo: item.defectNo || String(item.id || ""),
    requirementNo: item.defectNo || String(item.id || ""),
    recordKind: "software",
    customer: item.customer || "",
    productSource: item.productSource === "archive" ? "archive" : "custom",
    productScopeLevel: normalizedRequirementScopeLevel(item.productScopeLevel),
    productArchiveId: Number(item.productArchiveId) || null,
    customTreeId: Number(item.customTreeId) || null,
    customScopeNodeId: Number(item.customScopeNodeId) || null,
    customProduct: mapCustomProductSummary(item.customProduct),
    productPath: Array.isArray(item.productPath) ? item.productPath : [],
    productIsActive: normalizedProductActivity(item.productIsActive),
    defectType: item.defectType || "",
    requirementType: item.defectType || "",
    createdByUserId: item.createdByUserId || "",
    createdBy: item.createdBy || item.createdByUserId || "",
    submitDate: asDate(item.createdDate || item.createdAt),
    targetMonth: developmentPeriodFromParts(item.devYear, item.devMonth) || item.devMonth || UNPLANNED_DEVELOPMENT_PERIOD,
    description: item.description ?? item.summary ?? "",
    expectedOutcome: item.expectedOutcome ?? item.acceptance ?? "",
    score: item.score ?? 0,
    attachments: (item.attachments || []).map(mapAttachment),
    projects: (item.projects || []).map((project) => ({
      ...project,
      isManual: Boolean(project.isManual),
      isInherited: Boolean(project.isInherited),
      isConversion: Boolean(project.isConversion),
    })),
  };
}

function hasDevelopmentPeriod(values) {
  return ["targetMonth", "devYear", "devMonth"].some((key) => Object.hasOwn(values, key));
}

function requirementDevelopmentPeriodPayload(values) {
  if (Object.hasOwn(values, "targetMonth")) return developmentPeriodPayload(values.targetMonth);
  if (hasDevelopmentPeriod(values)) {
    return {
      ...(Object.hasOwn(values, "devYear") ? { devYear: values.devYear } : {}),
      ...(Object.hasOwn(values, "devMonth") ? { devMonth: values.devMonth } : {}),
    };
  }
  return developmentPeriodPayload(UNPLANNED_DEVELOPMENT_PERIOD);
}

export function softwareDefectPayload(values = {}) {
  return {
    title: String(values.title || "").trim(),
    customerExternalId: values.customerExternalId || "",
    customer: values.customer || "",
    productSource: values.productSource === "archive" ? "archive" : "custom",
    productScopeLevel: normalizedRequirementScopeLevel(values.productScopeLevel),
    productArchiveId: Number(values.productArchiveId) || null,
    customScopeNodeId: Number(values.customScopeNodeId) || null,
    productDomain: values.productDomain || "",
    productCategoryA: values.productCategoryA || "",
    productCategoryB: values.productCategoryB || "",
    defectType: values.defectType || values.requirementType || "",
    ownerUserId: values.ownerUserId || "",
    owner: values.owner || "",
    ...(values.priority ? { priority: values.priority } : {}),
    value: values.value == null || values.value === "" ? null : Number(values.value),
    effort: values.effort == null || values.effort === "" ? null : Number(values.effort),
    risk: values.risk == null || values.risk === "" ? null : Number(values.risk),
    createdDate: values.submitDate || values.createdDate || null,
    targetDate: values.targetDate || null,
    ...requirementDevelopmentPeriodPayload(values),
    summary: values.description ?? values.summary ?? "",
    acceptance: values.expectedOutcome ?? values.acceptance ?? "",
    extension: values.extension || {},
    ...(Array.isArray(values.attachmentIds) ? { attachmentIds: values.attachmentIds } : {}),
  };
}

export function softwareDefectUpdatePayload(values = {}) {
  const payload = softwareDefectPayload(values);
  delete payload.productSource;
  delete payload.productScopeLevel;
  delete payload.productArchiveId;
  delete payload.customScopeNodeId;
  delete payload.productDomain;
  delete payload.productCategoryA;
  delete payload.productCategoryB;
  if (!hasDevelopmentPeriod(values)) {
    delete payload.devYear;
    delete payload.devMonth;
  }
  return payload;
}

export function requirementPayload(values = {}) {
  return {
    title: String(values.title || "").trim(),
    customerExternalId: values.customerExternalId || "",
    customer: values.customer || "",
    ...requirementScopePayload(values),
    requirementType: values.requirementType || "",
    ownerUserId: values.ownerUserId || "",
    owner: values.owner || "",
    ...(values.priority ? { priority: values.priority } : {}),
    value: values.value == null || values.value === "" ? null : Number(values.value),
    effort: values.effort == null || values.effort === "" ? null : Number(values.effort),
    risk: values.risk == null || values.risk === "" ? null : Number(values.risk),
    createdDate: values.submitDate || values.createdDate || null,
    targetDate: values.targetDate || null,
    ...requirementDevelopmentPeriodPayload(values),
    summary: values.description ?? values.summary ?? "",
    acceptance: values.expectedOutcome ?? values.acceptance ?? "",
    extension: values.extension || {},
    ...(Array.isArray(values.attachmentIds) ? { attachmentIds: values.attachmentIds } : {}),
  };
}

export function requirementUpdatePayload(values = {}) {
  const {
    devYear,
    devMonth,
    ...mutableValues
  } = requirementPayload(values);
  return {
    ...mutableValues,
    ...(hasDevelopmentPeriod(values) ? requirementDevelopmentPeriodPayload(values) : {}),
  };
}

export function requirementContentPayload(values = {}) {
  return {
    title: String(values.title || "").trim(),
    customerExternalId: values.customerExternalId || "",
    customer: values.customer || "",
    ...requirementScopePayload(values),
    requirementType: values.requirementType || "",
    ...(values.priority ? { priority: values.priority } : {}),
    summary: values.description ?? values.summary ?? "",
    acceptance: values.expectedOutcome ?? values.acceptance ?? "",
    extension: values.extension || {},
    ...(Array.isArray(values.attachmentIds) ? { attachmentIds: values.attachmentIds } : {}),
  };
}

export function mapStage(stage = {}, index = 0) {
  return {
    ...stage,
    id: stage.id,
    stageKey: stage.stageKey || `stage-${index + 1}`,
    name: stage.name || "",
    sequenceNo: stage.sequenceNo || index + 1,
    lifecyclePeriod: stage.lifecyclePeriod || "early",
    estimatedDays: stage.estimatedDays == null && stage.dueDays == null ? null : Number(stage.estimatedDays ?? stage.dueDays),
    owner: stage.owner || "",
    dueDays: stage.estimatedDays == null && stage.dueDays == null ? null : Number(stage.estimatedDays ?? stage.dueDays),
    gate: stage.gateStatus || "",
    outputs: (stage.outputs || []).map((output) => ({
      ...output,
      required: output.isRequired !== false,
      links: Array.isArray(output.links) ? output.links : [],
      attachments: (output.attachments || []).map(mapAttachment),
    })),
  };
}

function stageIndexOf(project, stages) {
  const currentId = Number(project.currentStageId);
  const byId = stages.findIndex((stage) => Number(stage.id) === currentId);
  if (byId >= 0) return byId;
  const byStatus = stages.findIndex((stage) => stage.name === project.status);
  return byStatus >= 0 ? byStatus : 0;
}

export function mapTask(item = {}, stages = []) {
  const stageId = Number(item.stageId);
  const linkedStageIndex = stages.findIndex((stage) => Number(stage.id) === stageId);
  const explicitStageIndex = Number(item.stageIndex);
  const rawProjectId = item.projectId;
  const numericProjectId = Number(rawProjectId);
  const stageIndex = linkedStageIndex >= 0
    ? linkedStageIndex
    : Number.isInteger(explicitStageIndex) && explicitStageIndex >= 0
      ? explicitStageIndex
      : null;
  return {
    ...item,
    id: item.id,
    taskNo: item.taskNo || String(item.id || ""),
    projectId: Number.isFinite(numericProjectId) ? numericProjectId : rawProjectId,
    stageId: Number.isFinite(stageId) ? stageId : null,
    stageIndex,
    name: item.name || "",
    owner: item.assignee || "",
    detail: item.detail || item.description || "",
    progressText: item.progress || "",
    fixed: Boolean(item.isFixed),
    completedTimestamp: item.completedAt || "",
    completedAt: taskCalendarDate(item.completedAt),
    due: asDate(item.due),
    risk: item.risk || "",
    attachments: (item.attachments || []).map(mapAttachment),
    _attachmentsLoaded: Array.isArray(item.attachments),
  };
}

export function mapProject(item = {}) {
  const extension = extensionOf(item.extension);
  const mappedStages = (item.stages || []).map(mapStage);
  const stageIndex = stageIndexOf(item, mappedStages);
  const tasks = mappedStages.flatMap((stage) => (stage.tasks || []).map((task) => mapTask({
    ...task,
    projectId: item.id,
    stageId: stage.id,
  }, mappedStages)));
  const requirements = (item.requirements || []).map(mapRequirementLink);
  const softwareDefects = (item.softwareDefects || []).map(mapSoftwareDefect);
  return {
    ...item,
    id: item.id,
    projectNo: item.projectNo || String(item.id || ""),
    weeklyReport: receiveWeeklySummary(item.weeklyReport),
    commentSummary: item.commentSummary && {
      count: Math.max(0, Number(item.commentSummary.count) || 0),
      unacknowledgedCount: item.commentSummary.unacknowledgedCount,
      revision: String(item.commentSummary.revision || ""),
    },
    type: item.projectType || "",
    projectType: item.projectType || "",
    priority: item.priority || extension.priority || "",
    cycle: projectCycle({ cycle: item.cycle, extension }),
    customer: item.customer || "",
    productSource: item.productSource || null,
    productArchiveId: Number(item.productArchiveId) || null,
    customTreeId: Number(item.customTreeId) || null,
    customProductId: Number(item.customProductId) || null,
    customProduct: mapCustomProductSummary(item.customProduct),
    productPath: Array.isArray(item.productPath) ? item.productPath : [],
    productIsActive: normalizedProductActivity(item.productIsActive),
    productDomain: item.productDomain || "",
    productCategoryA: item.productCategoryA || "",
    productCategoryB: item.productCategoryB || "",
    product: item.product || "",
    productKingdeeCode: item.productKingdeeCode || "",
    owner: item.owner || "",
    products: projectProducts(item).map((product) => ({
      ...product, customProduct: mapCustomProductSummary(product.customProduct),
      productIsActive: normalizedProductActivity(product.productIsActive),
    })),
    createdByUserId: item.createdByUserId || "",
    createdBy: item.createdBy || item.createdByUserId || "",
    stageIndex,
    status: item.status || mappedStages[stageIndex]?.name || "",
    progress: Number(item.progress || 0),
    risk: item.risk || "",
    projectRiskOverride: item.projectRiskOverride || extension.projectRiskOverride || "",
    extension,
    pausedStatus: extension.pausedStatus || "",
    start: asDate(item.start),
    due: asDate(item.due),
    stages: mappedStages,
    stageDueDates: mappedStages.map((stage) => stage.plannedDue || ""),
    scheduleWarnings: Array.isArray(item.scheduleWarnings) ? item.scheduleWarnings : [],
    gates: mappedStages.map((stage) => stage.gateStatus || ""),
    requirementIds: Array.isArray(item.requirements)
      ? requirements.map((entry) => entry.id)
      : [...(item.requirementIds || [])],
    requirements,
    softwareDefectIds: Array.isArray(item.softwareDefects)
      ? softwareDefects.map((entry) => entry.id)
      : [...(item.softwareDefectIds || [])],
    softwareDefects,
    participants: (item.participants || []).map((participant) => ({
      ...participant,
      userId: String(participant.userId || participant.id || ""),
      name: participant.name || participant.userName || participant.userId || "未命名成员",
      isOwner: Boolean(participant.isOwner),
    })),
    access: {
      canEdit: Boolean(item.access?.canEdit),
      canEditContent: Boolean(item.access?.canEditContent ?? item.access?.canEdit),
      canManage: Boolean(item.access?.canManage),
      canManageLifecycle: Boolean(item.access?.canManageLifecycle),
      canDelete: Boolean(item.access?.canDelete),
      canManageParticipants: Boolean(item.access?.canManageParticipants),
    },
    tasks,
    progressLogs: item.progressLogs || [],
    transitions: item.transitions || [],
  };
}

export function projectPayload(values = {}, { includeEmptyProduct = false, includeProducts = true } = {}) {
  const extension = { ...extensionOf(values.extension) };
  if (values.priority) extension.priority = values.priority;
  if (Object.hasOwn(values, "cycle")) extension.cycle = values.cycle;
  return {
    name: String(values.name || "").trim(),
    projectNo: values.projectNo || undefined,
    ...(values.type || values.projectType ? { projectType: values.type || values.projectType } : {}),
    templateId: values.templateId || null,
    customerExternalId: values.customerExternalId || "",
    customer: values.customer || "",
    ...(!includeProducts ? {} : Array.isArray(values.products)
      ? { products: projectProductSelections(values.products) }
      : values.productSource === "custom"
      ? {
          productSource: "custom",
          productArchiveId: null,
          customProductId: Number(values.customProductId) || null,
        }
      : values.productArchiveId == null || values.productArchiveId === ""
        ? (includeEmptyProduct ? { productSource: null, productArchiveId: null, customProductId: null } : {})
        : { productSource: "archive", productArchiveId: Number(values.productArchiveId) || null, customProductId: null }),
    ownerUserId: values.ownerUserId || "",
    owner: values.owner || "",
    ...(values.status ? { status: values.status } : {}),
    progress: values.progress == null ? 0 : Number(values.progress),
    ...(values.risk ? { risk: values.risk } : {}),
    start: values.start || null,
    due: values.due || null,
    summary: values.summary || "",
    extension,
    ...(Array.isArray(values.stages) ? {
      stages: values.stages.map((stage, index) => ({
        stageKey: stage.stageKey || `stage-${index + 1}`,
        name: String(stage.name || "").trim(),
        sequenceNo: index + 1,
        ...(stage.estimatedDays == null && stage.dueDays == null
          ? {}
          : { estimatedDays: Number(stage.estimatedDays ?? stage.dueDays) }),
        ownerUserId: stage.ownerUserId || "",
        owner: stage.owner || values.owner || "",
        ...(stage.gateStatus || stage.gate ? { gateStatus: stage.gateStatus || stage.gate } : {}),
        plannedStart: stage.plannedStart || null,
        plannedDue: stage.plannedDue || null,
        ...(Array.isArray(stage.tasks) ? {
          tasks: stage.tasks.map((task, taskIndex) => ({
            taskKey: task.taskKey || task.templateKey || `stage-${index + 1}-task-${taskIndex + 1}`,
            name: String(task.name || "").trim(),
            description: task.description || "",
            detail: task.detail || task.description || "",
            isFixed: task.isFixed ?? (task.required !== false),
            sortOrder: Number(task.sortOrder ?? taskIndex),
            assigneeUserId: task.assigneeUserId || "",
            assignee: task.assignee || task.owner || stage.owner || values.owner || "",
            ...(task.status ? { status: task.status } : {}),
            ...(task.risk ? { risk: task.risk } : {}),
            progress: task.progress || task.progressText || "",
            due: task.due || null,
          })),
        } : {}),
        ...(Array.isArray(stage.outputs) ? {
          outputs: stage.outputs.map((output, outputIndex) => ({
            outputKey: output.outputKey || `stage-${index + 1}-output-${outputIndex + 1}`,
            name: String(output.name || "").trim(),
            isRequired: output.isRequired ?? (output.required !== false),
            resultText: output.resultText || "",
          })),
        } : {}),
      })),
    } : {}),
    ...(Array.isArray(values.requirementIds) ? { requirementIds: values.requirementIds.map(Number) } : {}),
    ...(Array.isArray(values.softwareDefectIds)
      ? { softwareDefectIds: values.softwareDefectIds.map(Number) }
      : {}),
  };
}

export function projectContentPayload(values = {}) {
  const extension = { ...extensionOf(values.extension) };
  if (values.priority) extension.priority = values.priority;
  if (Object.hasOwn(values, "cycle")) extension.cycle = values.cycle;
  return {
    name: String(values.name || "").trim(),
    customerExternalId: values.customerExternalId || "",
    customer: values.customer || "",
    progress: values.progress == null ? 0 : Number(values.progress),
    ...(values.risk ? { risk: values.risk } : {}),
    start: values.start || null,
    due: values.due || null,
    summary: values.summary || "",
    extension,
  };
}

export function taskPayload(values = {}) {
  return {
    projectId: Number(values.projectId),
    stageId: values.stageId ? Number(values.stageId) : undefined,
    templateKey: values.templateKey || "",
    name: String(values.name || "").trim(),
    description: values.description || "",
    detail: values.detail || values.description || "",
    isFixed: Boolean(values.fixed ?? values.isFixed),
    sortOrder: Number(values.sortOrder || 0),
    assigneeUserId: values.assigneeUserId || "",
    assignee: values.owner || values.assignee || "",
    ...(values.status ? { status: values.status } : {}),
    ...(values.risk ? { risk: values.risk } : {}),
    progress: values.progressText || values.progress || "",
    due: values.due || null,
    ...(Array.isArray(values.requirementIds) ? { requirementIds: values.requirementIds.map(Number) } : {}),
    ...(Array.isArray(values.attachmentIds) ? { attachmentIds: values.attachmentIds.map(Number) } : {}),
  };
}

export function mapVersion(item = {}, branches = []) {
  const branch = branches.find((entry) => Number(entry.id) === Number(item.branchId));
  const requirements = (item.requirements || []).map(mapRequirementLink);
  const versionItem = { ...item };
  delete versionItem.status;
  return {
    ...versionItem,
    id: item.id,
    version: normalizeVersionLabel(item.version),
    type: item.versionType || "",
    date: asDate(item.releaseDate),
    branch: branch?.name || "",
    branchId: item.branchId,
    branchType: branch?.branchType || "",
    productSource: item.productSource || branch?.productSource || "archive",
    productArchiveId: Number(item.productArchiveId || branch?.productArchiveId) || null,
    customTreeId: Number(item.customTreeId || branch?.customTreeId) || null,
    customProductId: Number(item.customProductId || branch?.customProductId) || null,
    customProduct: mapCustomProductSummary(item.customProduct || branch?.customProduct),
    productPath: Array.isArray(item.productPath)
      ? item.productPath
      : Array.isArray(branch?.productPath) ? branch.productPath : [],
    productIsActive: normalizedProductActivity(item.productIsActive ?? branch?.productIsActive),
    productDomain: item.productDomain || branch?.productDomain || "",
    productCategoryA: item.productCategoryA || branch?.productCategoryA || "",
    productCategoryB: item.productCategoryB || branch?.productCategoryB || "",
    product: item.product || branch?.product || "",
    productKingdeeCode: item.productKingdeeCode || branch?.productKingdeeCode || "",
    title: item.initialRequirement || item.title || normalizeVersionLabel(item.version),
    content: item.updates || "",
    author: item.author || "",
    requirementIds: requirements.filter((entry) => entry.kind !== "software").map((entry) => Number(entry.id)),
    softwareDefectIds: requirements.filter((entry) => entry.kind === "software").map((entry) => Number(entry.id)),
    requirements,
    attachments: (item.attachments || []).map(mapAttachment),
    expiredAttachments: (item.expiredAttachments || []).map(mapExpiredVersionAttachment),
    verificationRevision: Number(item.verificationRevision) || 0,
    verifications: ["procurement", "production", "test"].map((kind) => {
      const row = (item.verifications || []).find((entry) => entry.kind === kind);
      return { kind, verified: row?.verified === true, userId: row?.userId || "", userName: row?.userName || "", verifiedAt: row?.verifiedAt || null };
    }),
  };
}

export function versionPayload(values = {}) {
  return {
    branchId: values.branchId || null,
    ...(values.materialArea ? { materialArea: values.materialArea } : {}),
    version: normalizeVersionLabel(values.version),
    author: values.author || "",
    releaseDate: values.date || null,
    customerExternalId: values.customerExternalId || "",
    customer: values.customer || "",
    initialRequirement: values.title || "",
    updates: values.content || "",
    ...(Array.isArray(values.requirementIds) ? { requirementIds: values.requirementIds.map(Number) } : {}),
    ...(Array.isArray(values.softwareDefectIds) ? { softwareDefectIds: values.softwareDefectIds.map(Number) } : {}),
  };
}

export function mapTemplate(item = {}) {
  return {
    ...item,
    id: item.id,
    key: item.templateKey || String(item.id || ""),
    type: item.projectType || "",
    description: item.description || "",
    revision: item.revision,
    stages: (item.stages || []).map((stage, index) => ({
      ...stage,
      stageKey: stage.stageKey || `stage-${index + 1}`,
      name: stage.name || "",
      lifecyclePeriod: stage.lifecyclePeriod || "early",
      owner: stage.owner || "",
      dueDays: stage.estimatedDays == null && stage.dueDays == null ? null : Number(stage.estimatedDays ?? stage.dueDays),
      tasks: (stage.tasks || []).map((task) => ({
        ...task,
        name: task.name || "",
        required: task.isFixed !== false,
      })),
      outputs: (stage.outputs || []).map((output) => ({
        ...output,
        name: output.name || "",
        required: output.isRequired !== false,
      })),
    })),
  };
}

function templateItemKeys(items, keyField, prefix) {
  const reserved = new Set(items.map((item) => item[keyField]).filter(Boolean));
  return items.map((item, index) => {
    if (item[keyField]) return item[keyField];
    const base = `${prefix}-${index + 1}`;
    let key = base;
    let suffix = 1;
    while (reserved.has(key)) key = `${base}-${suffix++}`;
    reserved.add(key);
    return key;
  });
}

export function templatePayload(template = {}) {
  return {
    templateKey: template.key || template.templateKey || String(template.type || "template").replace(/\s+/g, "-").toLowerCase(),
    projectType: template.type || template.projectType || "",
    description: template.description || "",
    isActive: template.isActive !== false,
    stages: (template.stages || []).map((stage, index) => {
      const taskKeys = templateItemKeys(stage.tasks || [], "taskKey", `task-${index + 1}`);
      const outputKeys = templateItemKeys(stage.outputs || [], "outputKey", `output-${index + 1}`);
      return {
        stageKey: stage.stageKey || `stage-${index + 1}`,
        name: String(stage.name || "").trim(),
        sequenceNo: index + 1,
        lifecyclePeriod: stage.lifecyclePeriod || "early",
        ...(stage.dueDays == null && stage.estimatedDays == null
          ? {}
          : { estimatedDays: Number(stage.dueDays ?? stage.estimatedDays) }),
        isActive: true,
        tasks: (stage.tasks || []).map((task, taskIndex) => ({
          taskKey: taskKeys[taskIndex],
          name: task.name || "",
          description: "",
          isFixed: true,
          sortOrder: taskIndex,
        })),
        outputs: (stage.outputs || []).map((output, outputIndex) => ({
          outputKey: outputKeys[outputIndex],
          name: output.name || "",
          isRequired: true,
          sortOrder: outputIndex,
        })),
      };
    }),
  };
}

export async function listRequirements(params = {}) {
  return (await allItems(`${API_ROOT}/requirements`, params)).map(mapRequirement);
}

function mallStatisticsQuery(params) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    for (const item of Array.isArray(value) ? value : [value]) {
      if (item !== undefined && item !== null && item !== "") query.append(key, String(item));
    }
  }
  return query;
}

export async function listMallStatistics(params = {}) {
  return apiGet(`${API_ROOT}/requirements/mall-statistics?${mallStatisticsQuery(params)}`);
}

export function deleteMallStatistics(id) {
  return apiDelete(`${API_ROOT}/requirements/mall-statistics/${id}`);
}

export async function exportMallStatistics({ page, pageSize, ...filters } = {}) {
  return apiFetchRaw(`${API_ROOT}/requirements/mall-statistics/export?${mallStatisticsQuery(filters)}`, {}, null, { timeoutMs: 60000 });
}

export async function getRequirement(id) {
  return mapRequirement(await apiGet(`${API_ROOT}/requirements/${id}`));
}

export async function changeRequirementProduct(kind, id, values) {
  const path = kind === "software" ? "software-defects" : "requirements";
  const result = await apiPost(`${API_ROOT}/${path}/${id}/change-product`, values);
  return { ...result, item: result.kind === "software" ? mapSoftwareDefect(result.item) : mapRequirement(result.item) };
}

export async function createRequirement(values) {
  return mapRequirement(await apiPost(`${API_ROOT}/requirements`, requirementPayload(values)));
}

export async function updateRequirement(id, values) {
  return mapRequirement(await apiPatch(`${API_ROOT}/requirements/${id}`, requirementUpdatePayload(values)));
}

export async function updateRequirementPriority(id, priority) {
  return mapRequirement(await apiPatch(`${API_ROOT}/requirements/${id}`, { priority }));
}

export async function updateRequirementMonth(id, targetMonth) {
  const { devYear, devMonth } = developmentPeriodPayload(targetMonth);
  return mapRequirement(await apiPatch(`${API_ROOT}/requirements/${id}`, { devYear, devMonth }));
}

export async function updateRequirementType(id, requirementType) {
  return mapRequirement(await apiPatch(`${API_ROOT}/requirements/${id}`, { requirementType }));
}

export async function bulkUpdateRequirements(values) {
  const data = await apiPost(`${API_ROOT}/requirements/bulk-update`, values);
  return itemsOf(data).map(mapRequirement);
}

export async function updateOwnRequirement(id, values) {
  return mapRequirement(await apiPatch(`${API_ROOT}/requirements/${id}`, requirementContentPayload(values)));
}

export async function deleteRequirement(id) {
  return apiDelete(`${API_ROOT}/requirements/${id}`);
}

export async function transitionRequirement(id, values) {
  return mapRequirement(await apiPost(`${API_ROOT}/requirements/${id}/transition`, values));
}

export async function directProcessRequirement(id, stage) {
  return mapRequirement(await apiPost(
    `${API_ROOT}/requirements/${id}/direct-process`,
    { stage },
  ));
}

export async function reviewMallRequirement(id, values) {
  const payload = values.decision === "reject"
    ? { decision: "reject", reason: String(values.reason || "").trim() }
    : (() => {
      const decision = {
        decision: "approve",
        ...(values.approvalMode ? { approvalMode: values.approvalMode } : {}),
      };
      // A quick approval preserves all existing content and planning fields.
      if (values.approvalMode === "approveOnly" && !Object.hasOwn(values, "title")) return decision;
      return {
        ...decision,
        title: String(values.title || "").trim(),
        ...requirementScopePayload(values),
        requirementType: values.requirementType || "",
        priority: values.priority || "",
        ownerUserId: values.ownerUserId || "",
        owner: values.owner || "",
        ...(hasDevelopmentPeriod(values) ? requirementDevelopmentPeriodPayload(values) : {}),
        summary: values.description ?? "",
        acceptance: values.expectedOutcome ?? "",
      };
    })();
  return mapRequirement(await apiPost(`${API_ROOT}/requirements/${id}/review`, payload));
}

export async function convertRequirement(id, values) {
  return mapProject(await apiPost(`${API_ROOT}/requirements/${id}/convert`, values));
}

export async function listSoftwareDefects(params = {}) {
  return (await allItems(`${API_ROOT}/software-defects`, params)).map(mapSoftwareDefect);
}

export async function getSoftwareDefect(id) {
  return mapSoftwareDefect(await apiGet(`${API_ROOT}/software-defects/${id}`));
}

export async function createSoftwareDefect(values) {
  return mapSoftwareDefect(await apiPost(
    `${API_ROOT}/software-defects`, softwareDefectPayload(values),
  ));
}

export async function updateSoftwareDefect(id, values) {
  return mapSoftwareDefect(await apiPatch(
    `${API_ROOT}/software-defects/${id}`, softwareDefectUpdatePayload(values),
  ));
}

export async function updateSoftwareDefectPriority(id, priority) {
  return mapSoftwareDefect(await apiPatch(`${API_ROOT}/software-defects/${id}`, { priority }));
}

export async function updateSoftwareDefectMonth(id, targetMonth) {
  return mapSoftwareDefect(await apiPatch(
    `${API_ROOT}/software-defects/${id}`, developmentPeriodPayload(targetMonth),
  ));
}

export async function updateSoftwareDefectType(id, defectType) {
  return mapSoftwareDefect(await apiPatch(`${API_ROOT}/software-defects/${id}`, { defectType }));
}

export async function bulkUpdateSoftwareDefects(values) {
  const data = await apiPost(`${API_ROOT}/software-defects/bulk-update`, values);
  return itemsOf(data).map(mapSoftwareDefect);
}

export async function deleteSoftwareDefect(id) {
  return apiDelete(`${API_ROOT}/software-defects/${id}`);
}

export async function transitionSoftwareDefect(id, values) {
  return mapSoftwareDefect(await apiPost(
    `${API_ROOT}/software-defects/${id}/transition`, values,
  ));
}

export async function directProcessSoftwareDefect(id, stage) {
  return mapSoftwareDefect(await apiPost(
    `${API_ROOT}/software-defects/${id}/direct-process`,
    { stage },
  ));
}

export async function convertSoftwareDefect(id, values) {
  return mapProject(await apiPost(`${API_ROOT}/software-defects/${id}/convert`, values));
}

export async function listProjects(params = {}, { details = true } = {}) {
  const list = await allItems(`${API_ROOT}/projects`, details ? { ...params, include: "details" } : params);
  return list.map(mapProject);
}

export async function listScheduleProjects(params = {}) {
  return (await allItems(`${API_ROOT}/projects`, { ...params, include: "schedule" }))
    .map((item) => ({ ...mapProject(item), _scheduleSummary: true }));
}

export async function listProjectCards(params = {}) {
  return (await allItems(`${API_ROOT}/projects`, { ...params, include: "cards" }))
    .map((item) => ({ ...mapProject(item), _cardSummary: true }));
}

export async function getProject(id) {
  return mapProject(await apiGet(`${API_ROOT}/projects/${id}`));
}

export async function listProjectRequirementLinks(id) {
  return itemsOf(await apiGet(`${API_ROOT}/projects/${id}/requirements`));
}

export async function listProjectSoftwareDefectLinks(id) {
  return itemsOf(await apiGet(`${API_ROOT}/projects/${id}/software-defects`));
}

export async function getProjectRequirementManagement(id, kind) {
  const segment = kind === "software" ? "software-defects" : "requirements";
  const data = await apiGet(`${API_ROOT}/projects/${id}/${segment}`, { includeManagement: "true" });
  return { items: itemsOf(data), management: data.management || null };
}

export async function createProjectRequirement(id, kind, values) {
  const software = kind === "software";
  const data = await apiPost(`${API_ROOT}/projects/${id}/${software ? "software-defects" : "requirements"}/create`,
    software ? softwareDefectPayload(values) : requirementPayload(values));
  if (!data?.item?.id || !data?.project?.id) throw new Error("创建结果不明确，请刷新核对后再操作");
  return { item: software ? mapSoftwareDefect(data.item) : mapRequirement(data.item), project: mapProject(data.project) };
}

export async function createProject(values) {
  return mapProject(await apiPost(`${API_ROOT}/projects`, projectPayload(values)));
}

export async function updateProject(id, values) {
  return mapProject(await apiPatch(
    `${API_ROOT}/projects/${id}`,
    projectPayload(values, { includeProducts: false }),
  ));
}

export async function updateProjectProducts(id, products) {
  return mapProject(await apiPatch(`${API_ROOT}/projects/${id}`, { products: projectProductSelections(products) }));
}

export async function updateProjectContent(id, values) {
  return mapProject(await apiPatch(`${API_ROOT}/projects/${id}`, projectContentPayload(values)));
}

export async function autoScheduleProject(id, { overwriteManual = false } = {}) {
  return mapProject(await apiPost(`${API_ROOT}/projects/${id}/auto-schedule`, { overwriteManual }));
}

export async function listEmployeeDirectory({ includeExternal = false, includeDepartments = false, purpose = "" } = {}) {
  const data = await apiGet(`${API_ROOT}/directory/employees`, {
    ...(includeExternal ? { includeExternal: true } : {}),
    ...(includeDepartments ? { includeDepartments: true } : {}),
    ...(purpose ? { purpose } : {}),
  });
  return {
    items: itemsOf(data),
    orgRevision: Number(data?.orgRevision || 0),
    ...(includeDepartments ? { departments: data?.departments } : {}),
  };
}

export async function replaceProjectParticipants(id, userIds, orgRevision) {
  return mapProject(await apiPost(`${API_ROOT}/projects/${id}/participants`, {
    userIds: [...new Set((userIds || []).map((userId) => String(userId || "").trim()).filter(Boolean))],
    orgRevision: Number(orgRevision || 0),
  }));
}

export function listExternalPeople(params = {}) {
  return apiGet(`${API_ROOT}/external-people`, params);
}

export async function getExternalPerson(id) {
  return itemOf(await apiGet(`${API_ROOT}/external-people/${id}`));
}

export async function saveExternalPerson(id, values) {
  const payload = { name: values.name, phone: values.phone, technicalResources: values.technicalResources };
  return itemOf(await (id ? apiPatch(`${API_ROOT}/external-people/${id}`, payload) : apiPost(`${API_ROOT}/external-people`, payload)));
}

export function deleteExternalPerson(id) {
  return apiDelete(`${API_ROOT}/external-people/${id}`);
}

export async function updateProjectStage(projectId, stageId, values) {
  return mapStage(await apiPatch(`${API_ROOT}/projects/${projectId}/stages/${stageId}`, {
    ...(values.name !== undefined ? { name: values.name } : {}),
    ...(values.owner !== undefined ? { owner: values.owner, ownerUserId: values.ownerUserId || "" } : {}),
    ...(values.ownerUserId !== undefined ? { ownerUserId: values.ownerUserId } : {}),
    ...(values.plannedStart !== undefined ? { plannedStart: values.plannedStart || null } : {}),
    ...(values.plannedDue !== undefined ? { plannedDue: values.plannedDue || null } : {}),
    ...(values.status !== undefined ? { status: values.status } : {}),
    ...(values.gateStatus !== undefined ? { gateStatus: values.gateStatus } : {}),
    ...(values.gateNote !== undefined ? { gateNote: values.gateNote } : {}),
  }));
}

export async function deleteProject(id) {
  return apiDelete(`${API_ROOT}/projects/${id}`);
}

export async function linkProjectRequirements(id, requirementIds, { mode } = {}) {
  return mapProject(await apiPost(`${API_ROOT}/projects/${id}/requirements`, {
    requirementIds: requirementIds.map(Number), ...(mode ? { mode } : {}),
  }));
}

export async function unlinkProjectRequirement(projectId, requirementId) {
  return mapProject(await apiDelete(`${API_ROOT}/projects/${projectId}/requirements/${requirementId}`));
}

export async function linkProjectSoftwareDefects(id, softwareDefectIds, { mode } = {}) {
  return mapProject(await apiPost(
    `${API_ROOT}/projects/${id}/software-defects`,
    { softwareDefectIds: softwareDefectIds.map(Number), ...(mode ? { mode } : {}) },
  ));
}

export async function unlinkProjectSoftwareDefect(projectId, defectId) {
  return mapProject(await apiDelete(
    `${API_ROOT}/projects/${projectId}/software-defects/${defectId}`,
  ));
}

export async function advanceProject(id, reason = "") {
  return mapProject(itemOf(await apiPost(`${API_ROOT}/projects/${id}/advance`, { reason })));
}

export async function setProjectPaused(id, paused = true) {
  return mapProject(itemOf(await apiPost(`${API_ROOT}/projects/${id}/pause`, { paused })));
}

export async function rollbackProject(id, reason = "", targetStageId = null) {
  return mapProject(itemOf(await apiPost(`${API_ROOT}/projects/${id}/rollback`, {
    reason,
    ...(targetStageId !== null && targetStageId !== undefined ? { targetStageId: Number(targetStageId) } : {}),
  })));
}

export async function createProjectTask(values, stages = []) {
  return mapTask(await apiPost(`${API_ROOT}/tasks`, taskPayload(values)), stages);
}

export async function updateTask(id, values, stages = []) {
  return mapTask(await apiPatch(`${API_ROOT}/tasks/${id}`, taskPayload(values)), stages);
}

export async function updateTaskTitle(id, name, stages = []) {
  return mapTask(await apiPatch(`${API_ROOT}/tasks/${id}`, { name: String(name || "").trim() }), stages);
}

export async function reorderProjectStageTasks(projectId, stageId, taskIds, stages = [], completedTaskIds) {
  const payload = { taskIds: taskIds.map(Number) };
  if (completedTaskIds !== undefined) payload.completedTaskIds = completedTaskIds.map(Number);
  const response = await apiPost(
    `${API_ROOT}/projects/${projectId}/stages/${stageId}/tasks/reorder`,
    payload,
  );
  return itemsOf(response).map((item) => mapTask({
    ...item,
    ...(response.taskLayoutVersion ? { taskLayoutVersion: response.taskLayoutVersion } : {}),
  }, stages));
}

export async function projectStageTaskGroups(projectId, stageId, { method = "GET", groupId = null, ...payload } = {}, stages = []) {
  const path = `${API_ROOT}/projects/${projectId}/stages/${stageId}/task-groups${groupId == null ? "" : `/${groupId}`}`;
  const response = method === "GET" ? await apiGet(path)
    : method === "DELETE" ? await apiDelete(path, { body: payload })
      : method === "PATCH" ? await apiPatch(path, payload) : await apiPost(path, payload);
  return { ...response, items: itemsOf(response).map(item => mapTask(item, stages)) };
}

export async function saveProjectStageTaskLayout(projectId, stageId, layoutVersion, taskGroups, stages = []) {
  const response = await apiPost(`${API_ROOT}/projects/${projectId}/stages/${stageId}/tasks/reorder`, { layoutVersion, taskGroups });
  return { ...response, items: itemsOf(response).map(item => mapTask(item, stages)) };
}

export async function updateTaskDetail(id, detail, stages = []) {
  return mapTask(await apiPatch(`${API_ROOT}/tasks/${id}`, { detail: String(detail || "") }), stages);
}

export async function updateTaskExecution(id, values, stages = []) {
  const payload = {};
  if (Object.prototype.hasOwnProperty.call(values, "status")) payload.status = values.status;
  if (Object.prototype.hasOwnProperty.call(values, "risk")) payload.risk = values.risk;
  if (Object.prototype.hasOwnProperty.call(values, "progress")) payload.progress = values.progress;
  return mapTask(await apiPatch(`${API_ROOT}/tasks/${id}`, payload), stages);
}

export async function getTask(id, stages = []) {
  return mapTask(await apiGet(`${API_ROOT}/tasks/${id}`), stages);
}

export async function deleteTask(id) {
  return apiDelete(`${API_ROOT}/tasks/${id}`);
}

export async function listTasks(params = {}) {
  return (await allItems(`${API_ROOT}/tasks`, params)).map((item) => mapTask(item));
}

export async function listTemplates(params = {}) {
  return (await allItems(`${API_ROOT}/templates`, params)).map(mapTemplate);
}

export async function listProjectTemplateSummaries(params = {}) {
  return (await allItems(`${API_ROOT}/templates`, { ...params, include: "summary" })).map(mapTemplate);
}

export async function createTemplate(values) {
  return mapTemplate(await apiPost(`${API_ROOT}/templates`, templatePayload(values)));
}

export async function updateTemplate(id, values) {
  return mapTemplate(await apiPatch(`${API_ROOT}/templates/${id}`, templatePayload(values)));
}

export async function getTemplate(id, params = {}) {
  return mapTemplate(await apiGet(`${API_ROOT}/templates/${id}`, params));
}

export async function previewProjectTemplateSync(projectId, templateId, templateVersion = "") {
  return apiPost(`${API_ROOT}/projects/${projectId}/template-sync/preview`, {
    templateId: Number(templateId), ...(templateVersion ? { templateVersion } : {}),
  });
}

export async function syncProjectTemplate(projectId, templateId, previewToken, templateVersion) {
  const result = await apiPost(`${API_ROOT}/projects/${projectId}/template-sync`, {
    templateId: Number(templateId), previewToken, templateVersion,
  });
  return { ...result, project: mapProject(result.project) };
}

export async function updateTemplateMetadata(id, values = {}) {
  return mapTemplate(await apiPatch(`${API_ROOT}/templates/${id}`, {
    projectType: String(values.projectType ?? values.type ?? "").trim(),
    description: String(values.description || "").trim(),
  }));
}

export async function deleteTemplate(id) {
  return apiDelete(`${API_ROOT}/templates/${id}`);
}

export async function getProductCatalog(params = {}) {
  return normalizeProductCatalogResponse(await apiGet(`${API_ROOT}/product-catalog/products`, params));
}

export async function getProductCatalogMeta() {
  return normalizeCatalogMeta(await apiGet(`${API_ROOT}/product-catalog/meta`));
}

function normalizeCatalogMeta(data = {}) {
  return {
    source: data?.source || "product-archive",
    fetchedAt: String(data?.fetchedAt || ""),
    generation: String(data?.generation || ""),
    classificationRevision: String(data?.classificationRevision || ""),
    softwareRequirementScopes: Array.isArray(data?.softwareRequirementScopes) ? data.softwareRequirementScopes : [],
    total: Number(data?.total || 0),
    refreshStatus: {
      status: String(data?.refreshStatus?.status || "idle"),
      lastAttemptAt: String(data?.refreshStatus?.lastAttemptAt || ""),
      lastSuccessAt: String(data?.refreshStatus?.lastSuccessAt || ""),
      lastError: String(data?.refreshStatus?.lastError || ""),
    },
  };
}

export async function getProductCatalogNodes(params = {}) {
  const data = await apiGet(`${API_ROOT}/product-catalog/nodes`, params);
  return {
    ...normalizeCatalogMeta(data),
    level: String(data?.level || params.level || ""),
    count: Number(data?.count || 0),
    items: (Array.isArray(data?.items) ? data.items : []).map((item) => ({
      ...item,
      productArchiveId: item?.productArchiveId == null ? null : Number(item.productArchiveId),
      productCount: Number(item?.productCount || 0),
      isActive: item?.level === "product" ? item?.isActive === true : item?.isActive,
    })),
  };
}

export async function refreshProductCatalog() {
  const data = await apiPost(`${API_ROOT}/product-catalog/refresh`, {}, { timeoutMs: 110000 });
  return normalizeCatalogMeta(data);
}

export function mapCustomProductNode(item = {}) {
  return {
    ...item,
    id: Number(item.id),
    treeId: Number(item.treeId),
    parentId: item.parentId == null ? null : Number(item.parentId),
    depth: Number(item.depth || 0),
    sortOrder: Number(item.sortOrder || 0),
    active: item.active !== false,
    effectiveActive: item.effectiveActive !== false,
    path: Array.isArray(item.path) ? item.path : [],
    directRequirementCount: Number(item.directRequirementCount || 0),
    subtreeRequirementCount: Number(item.subtreeRequirementCount || 0),
    directSoftwareDefectCount: Number(item.directSoftwareDefectCount || 0),
    subtreeSoftwareDefectCount: Number(item.subtreeSoftwareDefectCount || 0),
    directChildCount: Number(item.directChildCount || 0),
    subtreeProductCount: Number(item.subtreeProductCount || 0),
    hasCover: item.hasCover === true,
  };
}

export function mapCustomProductTree(item = {}) {
  return {
    ...item,
    id: Number(item.id),
    productType: normalizeCustomProductTreeType(item.productType),
    sortOrder: Number(item.sortOrder || 0),
    active: item.active !== false,
    nodeCount: Number(item.nodeCount || 0),
    productCount: Number(item.productCount || 0),
    requirementCount: Number(item.requirementCount || 0),
    softwareDefectCount: Number(item.softwareDefectCount || 0),
    nodes: (item.nodes || []).map(mapCustomProductNode),
  };
}

export async function listCustomProductTrees(params = {}) {
  const data = await apiGet(`${API_ROOT}/custom-product-trees`, params);
  return itemsOf(data).map(mapCustomProductTree);
}

export async function getCustomProductTree(id) {
  return mapCustomProductTree(await apiGet(`${API_ROOT}/custom-product-trees/${id}`));
}

export async function listSoftwareProductArchiveRequirements(treeId) {
  return (await allItems(`${API_ROOT}/custom-product-trees/${treeId}/archive-requirements`)).map(mapRequirement);
}

export async function reorderCustomProductNodes(treeId, values) {
  return itemsOf(await apiPost(`${API_ROOT}/custom-product-trees/${treeId}/nodes/reorder`, values));
}

export async function createCustomProductTree(values) {
  return mapCustomProductTree(await apiPost(`${API_ROOT}/custom-product-trees`, values));
}

export async function updateCustomProductTree(id, values) {
  return mapCustomProductTree(await apiPatch(`${API_ROOT}/custom-product-trees/${id}`, values));
}

export async function reorderCustomProductTreeList(treeIds, expectedTreeIds) {
  const data = await apiPost(`${API_ROOT}/custom-product-trees/reorder`, {
    treeIds: treeIds.map(Number),
    expectedTreeIds: expectedTreeIds.map(Number),
  });
  return itemsOf(data).map(mapCustomProductTree);
}

export async function deleteCustomProductTree(id) {
  return apiDelete(`${API_ROOT}/custom-product-trees/${id}`);
}

export async function setCustomProductTreeActive(id, active) {
  return mapCustomProductTree(await apiPost(
    `${API_ROOT}/custom-product-trees/${id}/${active ? "reactivate" : "deactivate"}`,
    {},
  ));
}

export async function createCustomProductNode(treeId, values) {
  return mapCustomProductNode(await apiPost(`${API_ROOT}/custom-product-trees/${treeId}/nodes`, values));
}

export async function updateCustomProductNode(id, values) {
  return mapCustomProductNode(await apiPatch(`${API_ROOT}/custom-product-nodes/${id}`, values));
}

export async function moveCustomProductNode(id, values) {
  return mapCustomProductNode(await apiPost(`${API_ROOT}/custom-product-nodes/${id}/move`, values));
}

export async function deleteCustomProductNode(id) {
  return apiDelete(`${API_ROOT}/custom-product-nodes/${id}`);
}

export async function setCustomProductNodeActive(id, active) {
  return mapCustomProductNode(await apiPost(
    `${API_ROOT}/custom-product-nodes/${id}/${active ? "reactivate" : "deactivate"}`,
    {},
  ));
}

export async function replaceCustomProductCover(id, file) {
  const formData = new FormData();
  formData.append("file", file);
  const response = await apiFetchRaw(`${API_ROOT}/custom-product-nodes/${id}/cover`, {
    method: "PUT",
    body: formData,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body?.error || "封面上传失败");
  }
  return mapCustomProductNode(await response.json());
}

export async function deleteCustomProductCover(id) {
  return mapCustomProductNode(await apiDelete(`${API_ROOT}/custom-product-nodes/${id}/cover`));
}

export function mapProductComment(item = {}) {
  const acceptors = normalizeProductCommentAcceptors(item);
  const firstAcceptor = acceptors[0] || null;
  return {
    ...item,
    id: Number(item.id),
    productSource: item.productSource === "custom" ? "custom" : "archive",
    productId: Number(item.productId),
    productName: String(item.productName || ""),
    content: String(item.content || ""),
    authorUserId: String(item.authorUserId || ""),
    authorName: String(item.authorName || item.authorUserId || "未知留言人"),
    createdAt: String(item.createdAt || ""),
    status: acceptors.length || item.status === "accepted" ? "accepted" : "pending",
    acceptors,
    acceptedByUserId: String(item.acceptedByUserId || firstAcceptor?.userId || ""),
    acceptedByName: String(item.acceptedByName || firstAcceptor?.name || ""),
    acceptedAt: String(item.acceptedAt || firstAcceptor?.acceptedAt || ""),
    acceptedByMe: item.acceptedByMe === true,
    canAccept: item.canAccept === true,
    canComplete: item.canComplete === true,
    canDelete: item.canDelete === true,
    isOwn: item.isOwn === true,
  };
}

export async function getProductCommentCounts({ search = "" } = {}) {
  const data = await apiGet(`${API_ROOT}/product-comments/counts`, search.trim() ? { search: search.trim() } : {});
  return {
    items: itemsOf(data).map((item) => ({
      productSource: item.productSource === "custom" ? "custom" : "archive",
      productId: Number(item.productId),
      count: Math.max(0, Number(item.count) || 0),
      matchedCount: Math.max(0, Number(item.matchedCount ?? item.count) || 0),
      revision: String(item.revision || ""),
    })),
    refreshedAt: String(data?.refreshedAt || ""),
  };
}

export async function listProductComments(productSource, productId, params = {}) {
  const data = await apiGet(`${API_ROOT}/product-comments`, {
    productSource,
    productId: Number(productId),
    page: Math.max(1, Number(params.page) || 1),
    pageSize: Math.min(50, Math.max(1, Number(params.pageSize) || 50)),
    ...(params.search?.trim() ? { search: params.search.trim() } : {}),
  });
  return {
    items: itemsOf(data).map(mapProductComment),
    page: Number(data?.page || 1),
    pageSize: Number(data?.pageSize || 50),
    total: Math.max(0, Number(data?.total) || 0),
    commentCount: Math.max(0, Number(data?.commentCount ?? data?.total) || 0),
    totalPages: Math.max(1, Number(data?.totalPages) || 1),
    revision: String(data?.revision || ""),
  };
}

export async function createProductComment(productSource, productId, content) {
  const data = await apiPost(`${API_ROOT}/product-comments`, {
    productSource,
    productId: Number(productId),
    content,
  });
  return {
    item: mapProductComment(itemOf(data)),
    count: Math.max(0, Number(data?.commentCount) || 0),
    revision: String(data?.revision || ""),
  };
}

export async function deleteProductComment(id) {
  const data = await apiDelete(`${API_ROOT}/product-comments/${Number(id)}`);
  return {
    count: Math.max(0, Number(data?.commentCount) || 0),
    revision: String(data?.revision || ""),
  };
}

export async function acceptProductComment(id) {
  const data = await apiPost(`${API_ROOT}/product-comments/${Number(id)}/accept`, {});
  return {
    item: mapProductComment(itemOf(data)),
    count: Math.max(0, Number(data?.commentCount) || 0),
    revision: String(data?.revision || ""),
    changed: data?.changed === true,
  };
}

export async function completeProductComment(id) {
  const data = await apiPost(`${API_ROOT}/product-comments/${Number(id)}/complete`, {});
  return {
    count: Math.max(0, Number(data?.commentCount) || 0),
    revision: String(data?.revision || ""),
  };
}

export async function listAuditLogs(params = {}) {
  return apiGet(`${API_ROOT}/audit`, params);
}

export async function getAuditLog(id) {
  return apiGet(`${API_ROOT}/audit/${id}`);
}

export async function getGeneralConfiguration() {
  return apiGet(`${API_ROOT}/settings/general`);
}

export async function updateGeneralConfiguration(values) {
  return apiPatch(`${API_ROOT}/settings/general`, values);
}

export async function getCanvasPreference() {
  return apiGet(`${API_ROOT}/settings/canvas-preference`);
}

export async function updateCanvasPreference(values) {
  return apiPatch(`${API_ROOT}/settings/canvas-preference`, values);
}

export async function getRequirementTreePreference() {
  return apiGet(`${API_ROOT}/settings/requirement-tree-preference`);
}

export async function updateRequirementTreePreference(values) {
  return apiPatch(`${API_ROOT}/settings/requirement-tree-preference`, values);
}

export async function listBranches(params = {}) {
  const branches = await allItems(`${API_ROOT}/versions/branches`, params);
  return branches.map(mapVersionBranch);
}

export function mapVersionBranch(branch = {}) {
  return {
    ...branch,
    baseVersion: branch.baseVersion
      ? { ...branch.baseVersion, version: normalizeVersionLabel(branch.baseVersion.version) }
      : branch.baseVersion,
  };
}

export async function createBranch(values) {
  return mapVersionBranch(itemOf(await apiPost(`${API_ROOT}/versions/branches`, values)));
}

export async function updateBranch(id, values) {
  return mapVersionBranch(itemOf(await apiPatch(`${API_ROOT}/versions/branches/${id}`, values)));
}

export async function reactivateBranch(id, scope = {}) {
  return mapVersionBranch(itemOf(await apiPost(`${API_ROOT}/versions/branches/${id}/reactivate`, scope)));
}

export async function deleteBranch(id, scope = {}) {
  return apiDelete(`${API_ROOT}/versions/branches/${id}`, Object.keys(scope).length ? { body: scope } : {});
}

export async function deleteMainBranch(id, scope = {}) {
  return apiPost(`${API_ROOT}/versions/branches/${id}/delete`, scope);
}

export async function deleteVersionBranch(id, scope = {}) {
  return apiPost(`${API_ROOT}/versions/branches/${id}/delete`, scope);
}

export async function listVersions(params = {}) {
  const [branches, versions] = await Promise.all([
    listBranches(params),
    allItems(`${API_ROOT}/versions`, params),
  ]);
  return { branches, versions: versions.map((item) => mapVersion(item, branches)) };
}

export async function listVersionProductSummaries(params = {}) {
  return itemsOf(await apiGet(`${API_ROOT}/versions/product-summaries`, params));
}

export async function createVersion(values, branches = []) {
  return mapVersion(await apiPost(`${API_ROOT}/versions`, versionPayload(values, branches)), branches);
}

export async function updateVersion(id, values, branches = []) {
  return mapVersion(await apiPatch(`${API_ROOT}/versions/${id}`, versionPayload(values, branches)), branches);
}

export async function getVersion(id, branches = [], scope = {}) {
  return mapVersion(await apiGet(`${API_ROOT}/versions/${id}`, scope), branches);
}

export async function verifyVersion(id, { kind, verified, expectedRevision, materialArea }, branches = []) {
  return mapVersion(await apiPost(`${API_ROOT}/versions/${id}/verification`, {
    kind, verified, expectedRevision, ...(materialArea ? { materialArea } : {}),
  }), branches);
}

export async function deleteVersion(id, scope = {}) {
  return apiDelete(`${API_ROOT}/versions/${id}`, Object.keys(scope).length ? { body: scope } : {});
}

export async function renameBranch(id, name, scope = {}) {
  return updateBranch(id, { name, ...scope });
}

export async function listAttachments(params = {}) {
  return (await allItems(`${API_ROOT}/attachments`, params)).map(mapAttachment);
}

export async function uploadAttachment(entityType, entityId, file, category = "general", requestOptions = {}) {
  const formData = new FormData();
  formData.append("entityType", entityType);
  formData.append("entityId", String(entityId));
  formData.append("category", category);
  formData.append("file", file, file.name);
  const { formFields = {}, ...uploadOptions } = requestOptions;
  for (const [key, value] of Object.entries(formFields)) formData.append(key, String(value));
  return mapAttachment(await apiUploadWithProgress(
    `${API_ROOT}/attachments`,
    formData,
    { timeoutMs: ATTACHMENT_UPLOAD_TIMEOUT_MS, ...uploadOptions },
  ));
}

export function fetchAttachmentPreview(url) {
  return apiFetchRaw(url, {}, null, { timeoutMs: 60000 });
}

export async function listProgressLogs(projectId) {
  return itemsOf(await apiGet(`${API_ROOT}/projects/${projectId}/progress_logs`));
}

export async function createProgressLog(projectId, values) {
  return itemOf(await apiPost(`${API_ROOT}/projects/${projectId}/progress_logs`, values));
}

export async function listStageOutputs(projectId, stageId) {
  return itemsOf(await apiGet(`${API_ROOT}/projects/${projectId}/stages/${stageId}/outputs`));
}

export async function createStageOutput(projectId, stageId, values) {
  return itemOf(await apiPost(`${API_ROOT}/projects/${projectId}/stages/${stageId}/outputs`, values));
}

export async function updateStageOutput(projectId, stageId, outputId, values) {
  return itemOf(await apiPatch(`${API_ROOT}/projects/${projectId}/stages/${stageId}/outputs/${outputId}`, values));
}

export async function deleteStageOutput(projectId, stageId, outputId) {
  return apiDelete(`${API_ROOT}/projects/${projectId}/stages/${stageId}/outputs/${outputId}`);
}

export async function listStageOutputLinks(projectId, stageId, outputId) {
  return itemsOf(await apiGet(`${API_ROOT}/projects/${projectId}/stages/${stageId}/outputs/${outputId}/links`));
}

export async function createStageOutputLink(projectId, stageId, outputId, values) {
  return itemOf(await apiPost(`${API_ROOT}/projects/${projectId}/stages/${stageId}/outputs/${outputId}/links`, values));
}

export async function updateStageOutputLink(projectId, stageId, outputId, linkId, values) {
  return itemOf(await apiPatch(`${API_ROOT}/projects/${projectId}/stages/${stageId}/outputs/${outputId}/links/${linkId}`, values));
}

export async function deleteStageOutputLink(projectId, stageId, outputId, linkId) {
  return apiDelete(`${API_ROOT}/projects/${projectId}/stages/${stageId}/outputs/${outputId}/links/${linkId}`);
}

export async function linkAttachment(id, entityType, entityId) {
  return apiPost(`${API_ROOT}/attachments/${id}/link`, { entityType, entityId });
}

export async function unlinkAttachment(id, entityType, entityId) {
  return apiDelete(`${API_ROOT}/attachments/${id}/link`, { body: { entityType, entityId } });
}

export async function listDevelopmentMaterials(params = {}) {
  const data = await apiGet(`${API_ROOT}/development-materials`, params);
  return {
    ...data,
    folders: (data?.folders || []).map((folder) => ({
      ...folder,
      files: (folder.files || []).map(mapAttachment),
    })),
  };
}

export async function createDevelopmentMaterialFolder(values) {
  const data = await apiPost(`${API_ROOT}/development-materials/folders`, values);
  return { ...data, files: (data.files || []).map(mapAttachment) };
}

export async function updateDevelopmentMaterialFolder(id, values) {
  const data = await apiPatch(`${API_ROOT}/development-materials/folders/${id}`, values);
  return { ...data, files: (data.files || []).map(mapAttachment) };
}

export function toErrorMessage(error, fallback = "请求失败，请稍后重试") {
  return String(error?.message || fallback);
}


export const listDevelopmentMaterialEntries = (params) => apiGet(`${API_ROOT}/development-materials/entries`, params);
export const runDevelopmentMaterialBatch = (values) => apiPost(`${API_ROOT}/development-materials/batch`, values);
export const ensureDevelopmentMaterialDirectories = (values) => apiPost(`${API_ROOT}/development-materials/directories`, values);
export const renameDevelopmentMaterialFile = (id, values) => apiPatch(`${API_ROOT}/development-materials/files/${id}`, values);
export function uploadDevelopmentMaterialFile(file, values, options = {}) {
  const form = new FormData();
  form.append("file", file);
  for (const [key, value] of Object.entries(values)) if (value != null) form.append(key, String(value));
  return apiUploadWithProgress(`${API_ROOT}/development-materials/files`, form, { timeoutMs: ATTACHMENT_UPLOAD_TIMEOUT_MS, ...options });
}

export const listMaterialCollections = (params) => apiGet(`${API_ROOT}/material-collections`, params);
export const listMaterialUploadRecords = (params) => apiGet(`${API_ROOT}/material-upload-records`, params);
export const createMaterialCollection = (values) => apiPost(`${API_ROOT}/material-collections`, values);
export const renameMaterialCollection = (id, values) => apiPatch(`${API_ROOT}/material-collections/${id}`, values);
export const deleteMaterialCollection = (id, values) => apiDelete(`${API_ROOT}/material-collections/${id}`, { body: values });
