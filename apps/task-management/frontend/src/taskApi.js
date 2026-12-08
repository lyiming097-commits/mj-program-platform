import { apiDelete, apiFetchRaw, apiGet, apiPatch, apiPost, apiUpload } from "@/api";
import { isPersonalFallbackRole } from "./taskPersonalFallback.js";
import { materializeWorkspace, parseMapPosition, adaptMapResponse } from "./taskMapDocument.js";
import { normalizeTaskTitle } from "@/taskData";
import { normalizeProcessReadState } from "@/taskProcessReadState";
import {
  normalizePendingAbandonRequest,
  normalizeTaskAcceptanceState,
  normalizeTaskPendingAction,
  normalizeTaskProcessActions,
  normalizeTaskProcessRecord,
  normalizeTaskWorkflowStage,
  normalizeTaskWorkflowState,
  taskWorkflowActionsForState,
  taskWorkflowStateMeta,
  taskAcceptanceSupported,
  taskScheduleState,
  taskAllowedProcessActions,
} from "@/taskWorkflow";

/**
 * The task app deliberately keeps its API surface in one module.  Views can
 * then be mounted from App.vue without knowing URL details or backend naming
 * conventions.
 */
export const TASK_API_ROOT = "/api/task-management";

function endpoint(path = "") {
  const normalized = String(path).replace(/^\/+|\/+$/g, "");
  return normalized ? `${TASK_API_ROOT}/${normalized}` : TASK_API_ROOT;
}

function id(value) {
  return String(value ?? "").trim();
}

export function normalizeTodoVersions(versions) {
  return (versions || []).map((version) => ({
    effectiveDate: id(version.effectiveDate), dateOnly: version.dateOnly === true,
    sharedTree: version.sharedTree === true, version: finiteNumber(version.version, 0),
    dailyArrangement: version.dailyArrangement === true,
    categories: collection(version, ["categories"]).map(normalizeTodoCategory),
    taskCategories: collection(version, ["taskCategories"]).map(normalizeTodoTaskCategory),
    taskPlacements: collection(version, ["taskPlacements"]).map((item) => ({
      taskId: id(item.taskId), parentTaskId: id(item.parentTaskId), categoryId: id(item.categoryId),
      sortOrder: finiteNumber(item.sortOrder, 0),
      ...(item.inDay === true ? { inDay: true } : {}),
      ...(item.hidden === true ? { hidden: true } : {}),
      ...(typeof item.isOriginal === "boolean" ? { isOriginal: item.isOriginal } : {}),
      ...(item.retainInOther === true ? { retainInOther: true, otherSortOrder: finiteNumber(item.otherSortOrder, 0) } : {}),
    })),
  }));
}

function firstDateOnly(...values) {
  for (const value of values) {
    const match = id(value).match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})/);
    if (!match) continue;
    return `${match[1]}-${String(match[2]).padStart(2, "0")}-${String(match[3]).padStart(2, "0")}`;
  }
  return "";
}

function bool(value, fallback = false) {
  if (value === undefined || value === null) return fallback;
  if (typeof value === "boolean") return value;
  const normalized = String(value).trim().toLowerCase();
  if (["1", "true", "yes", "y", "on"].includes(normalized)) return true;
  if (["0", "false", "no", "n", "off"].includes(normalized)) return false;
  return fallback;
}

function finiteNumber(value, fallback = 0) {
  if (value === undefined || value === null || value === "") return fallback;
  const normalized = Number(value);
  return Number.isFinite(normalized) ? normalized : fallback;
}

/**
 * Keep scope values stable across the current API and older task payloads.
 * The backend persists `person`, while early clients used `personal` or
 * `employee`; treating those aliases as company would put private tasks in
 * the wrong projection.
 */
function normalizeOriginScope(value) {
  const normalized = id(value).toLowerCase();
  if (["department", "dept", "部门"].includes(normalized)) return "department";
  if (["person", "personal", "employee", "user", "individual", "个人"].includes(normalized)) {
    return "person";
  }
  return "company";
}

export function normalizeTreeScope(value) {
  const normalized = id(value).toLowerCase();
  if (["department", "dept", "部门"].includes(normalized)) return "department";
  if (["person", "personal", "employee", "user", "individual", "个人"].includes(normalized)) {
    return "person";
  }
  return normalized === "company" || normalized === "公司" ? "company" : "";
}

export function projectionRootIdForScope(value) {
  const scope = normalizeTreeScope(value);
  if (scope === "person") return "scope-root:personal";
  return scope ? `scope-root:${scope}` : "";
}

export function taskTreeKey(value = {}) {
  if (typeof value === "string") {
    const explicitKey = id(value);
    const normalizedKey = explicitKey.toLowerCase();
    if (normalizedKey === "company") return "company";
    if (normalizedKey === "department") return "department";
    if (normalizedKey.startsWith("department:")) return `department:${explicitKey.slice(explicitKey.indexOf(":") + 1)}`;
    if (normalizedKey === "person" || normalizedKey === "personal") return "person";
    if (normalizedKey.startsWith("person:") || normalizedKey.startsWith("personal:")) {
      return `person:${explicitKey.slice(explicitKey.indexOf(":") + 1)}`;
    }
  }
  const scope = normalizeTreeScope(
    typeof value === "string"
      ? value
      : value.treeScope ?? value.tree_scope ?? value.scope,
  ) || "company";
  if (scope === "department") {
    const departmentId = id(value?.treeDepartmentId ?? value?.tree_department_id ?? value?.departmentId ?? value?.department_id);
    return departmentId ? `department:${departmentId}` : "department";
  }
  if (scope === "person") {
    const userId = id(value?.treeUserId ?? value?.tree_user_id ?? value?.userId ?? value?.user_id);
    const viewId = id(value?.treeViewId ?? value?.tree_view_id);
    return userId ? `person:${userId}${viewId ? `:view:${viewId}` : ""}` : "person";
  }
  return "company";
}

function collection(payload, keys = []) {
  if (Array.isArray(payload)) return payload;
  let emptyArray = null;
  for (const key of keys) {
    if (!Array.isArray(payload?.[key])) continue;
    // Compatible deployments may include an empty nested-tree field beside
    // a populated flat `*Items` field. Prefer the populated representation so
    // an empty transport hint cannot hide valid records.
    if (payload[key].length) return payload[key];
    emptyArray ||= payload[key];
  }
  if (Array.isArray(payload?.data) && payload.data.length) return payload.data;
  if (Array.isArray(payload?.results) && payload.results.length) return payload.results;
  if (Array.isArray(payload?.data)) return payload.data;
  if (Array.isArray(payload?.results)) return payload.results;
  return emptyArray || [];
}

function arrayContract(sources, keys = []) {
  let emptyArray = null;
  let found = false;
  for (const source of sources) {
    if (!source || typeof source !== "object") continue;
    for (const key of keys) {
      if (!Object.prototype.hasOwnProperty.call(source, key) || !Array.isArray(source[key])) continue;
      found = true;
      if (source[key].length) return { found, items: source[key] };
      emptyArray ||= source[key];
    }
  }
  return { found, items: emptyArray || [] };
}

/**
 * Keep optimistic-concurrency fields on every mutating request.  Empty
 * values are omitted so a not-yet-loaded workspace can still render the
 * read-only surface without sending misleading revision zeroes.
 */
export function writeContext(context = {}) {
  const result = {};
  for (const key of ["revision", "version", "orgRevision"]) {
    const value = context?.[key];
    if (value !== undefined && value !== null && String(value).trim() !== "") {
      result[key] = value;
    }
  }
  if (context.documentStorageVersion) Object.assign(result, {
    documentStorageVersion: context.documentStorageVersion, mapVersions: context.mapVersions,
    taskVersions: context.taskVersions,
  });
  return result;
}

/**
 * Render a calendar date without leaking the timestamp portion of an API
 * value. ISO date prefixes are handled before Date parsing so a UTC timestamp
 * cannot shift the displayed day in the browser's local timezone.
 */
export function formatDateOnly(value, fallback = "未设置日期") {
  const raw = String(value ?? "").trim();
  if (!raw) return fallback;
  const match = raw.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})/);
  if (match) {
    return `${match[1]}/${String(match[2]).padStart(2, "0")}/${String(match[3]).padStart(2, "0")}`;
  }
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return fallback;
  return `${parsed.getFullYear()}/${String(parsed.getMonth() + 1).padStart(2, "0")}/${String(parsed.getDate()).padStart(2, "0")}`;
}

export function normalizeRecipient(item = {}) {
  const type = id(item.type ?? item.recipientType ?? item.recipient_type)
    .toLowerCase()
    .replace("employee", "person");
  return {
    type: type === "department" || type === "dept" ? "department" : "employee",
    id: id(item.id ?? item.targetId ?? item.target_id ?? item.userId ?? item.user_id ?? item.departmentId ?? item.department_id),
    name: id(item.name ?? item.targetName ?? item.target_name) || "未命名对象",
    departmentId: id(item.departmentId ?? item.department_id),
  };
}

function attachmentDownloadUrl(contentUrl) {
  if (!contentUrl) return "";
  return `${contentUrl}${contentUrl.includes("?") ? "&" : "?"}download=1`;
}

export function normalizeTaskAttachment(item = {}) {
  const attachmentId = id(item.id ?? item.attachmentId ?? item.attachment_id);
  const contentUrl = id(item.contentUrl ?? item.content_url ?? item.url)
    || (attachmentId ? endpoint(`attachments/${encodeURIComponent(attachmentId)}/content`) : "");
  return {
    id: attachmentId,
    taskId: id(item.taskId ?? item.task_id),
    originalName: id(
      item.originalName
        ?? item.original_name
        ?? item.filename
        ?? item.name,
    ) || "未命名附件",
    mimeType: id(item.mimeType ?? item.mime_type ?? item.contentType ?? item.content_type),
    size: Math.max(0, Number(item.size ?? item.fileSize ?? item.file_size) || 0),
    uploadedByUserId: id(
      item.uploadedByUserId
        ?? item.uploaded_by_user_id
        ?? item.createdByUserId
        ?? item.created_by_user_id,
    ),
    uploadedByName: id(
      item.uploadedByName
        ?? item.uploaded_by_name
        ?? item.createdByName
        ?? item.created_by_name
        ?? item.uploadedBy
        ?? item.uploaded_by,
    ),
    createdAt: item.createdAt ?? item.created_at ?? "",
    contentUrl,
    downloadUrl: id(item.downloadUrl ?? item.download_url) || attachmentDownloadUrl(contentUrl),
    canDelete: bool(item.canDelete ?? item.can_delete, true),
  };
}

export function normalizeTaskAttachments(value) {
  return (Array.isArray(value) ? value : [])
    .filter((attachment) => attachment && typeof attachment === "object")
    .map(normalizeTaskAttachment)
    .filter((attachment) => attachment.id || attachment.originalName !== "未命名附件");
}

function normalizeViewScopes(value) {
  if (!Array.isArray(value)) return null;
  return [...new Set(value.map((scope) => {
    const normalized = id(scope).toLowerCase();
    return ["person", "personal", "employee", "user", "individual", "个人"].includes(normalized)
      ? "personal"
      : normalized === "dept" || normalized === "部门" ? "department" : normalized;
  }).filter((scope) => ["company", "department", "others", "personal"].includes(scope)))];
}

function normalizeTaskAssignees(item = {}) {
  const rawIds = Array.isArray(item.assigneeUserIds ?? item.assignee_user_ids)
    ? (item.assigneeUserIds ?? item.assignee_user_ids)
    : [];
  const rawNames = Array.isArray(item.assigneeUserNames ?? item.assignee_user_names)
    ? (item.assigneeUserNames ?? item.assignee_user_names)
    : [];
  const hasMultiAssigneeContract = Array.isArray(item.assignees)
    || Array.isArray(item.assigneeUserIds ?? item.assignee_user_ids);
  const rawAssignees = Array.isArray(item.assignees) ? item.assignees : rawIds;
  const legacyUserId = id(
    item.assigneeUserId
      ?? item.assignee_user_id
      ?? item.assigneeId
      ?? item.assignee_id,
  );
  const legacyUserName = id(
    item.assigneeUserName
      ?? item.assignee_user_name
      ?? item.assigneeName
      ?? item.assignee_name,
  );
  const byUserId = new Map();

  rawAssignees.forEach((assignee, index) => {
    const isObject = assignee && typeof assignee === "object";
    const userId = id(isObject
      ? assignee.userId ?? assignee.user_id ?? assignee.id ?? assignee.targetId ?? assignee.target_id
      : assignee);
    if (!userId) return;
    const userName = id(isObject
      ? assignee.userName ?? assignee.user_name ?? assignee.name ?? assignee.targetName ?? assignee.target_name
      : rawNames[index]);
    const existing = byUserId.get(userId);
    if (!existing || (!existing.userName && userName)) byUserId.set(userId, { userId, userName });
  });

  if (!hasMultiAssigneeContract && legacyUserId) {
    byUserId.set(legacyUserId, { userId: legacyUserId, userName: legacyUserName });
  } else if (legacyUserId && byUserId.has(legacyUserId) && !byUserId.get(legacyUserId).userName) {
    byUserId.set(legacyUserId, { userId: legacyUserId, userName: legacyUserName });
  }
  return [...byUserId.values()];
}

function normalizeTaskPermissionScope(value) {
  const normalized = id(value).toLowerCase();
  if (["department", "dept"].includes(normalized)) return "department";
  if (["employee", "person", "personal", "user"].includes(normalized)) return "employee";
  return "";
}

/**
 * A permission row describes who may operate one task occurrence and where
 * that authority originated. It is display metadata only; structural and
 * business actions continue to rely on the explicit `can*` capabilities.
 */
export function normalizeTaskNodePermission(item = {}) {
  if (!item || typeof item !== "object") return null;
  const scopeType = normalizeTaskPermissionScope(
    item.scopeType ?? item.scope_type ?? item.type ?? item.targetType ?? item.target_type,
  );
  const permissionLevel = id(
    item.permissionLevel ?? item.permission_level ?? item.level,
  ).toLowerCase();
  const targetId = id(
    item.targetId
      ?? item.target_id
      ?? item.userId
      ?? item.user_id
      ?? item.departmentId
      ?? item.department_id
      ?? item.id,
  );
  if (!targetId || !scopeType || !["view", "manage"].includes(permissionLevel)) return null;

  const rawSourceKind = id(item.sourceKind ?? item.source_kind).toLowerCase();
  const sourceKind = ["task", "task_node", "tasknode"].includes(rawSourceKind)
    ? "task"
    : ["category", "category_node", "categorynode"].includes(rawSourceKind)
      ? "category"
      : "";
  return {
    id: id(item.id) || `${scopeType}:${targetId}:${permissionLevel}`,
    permissionLevel,
    scopeType,
    targetId,
    targetName: id(item.targetName ?? item.target_name ?? item.name) || targetId,
    inherited: bool(item.inherited ?? item.isInherited ?? item.is_inherited, false),
    sourceNodeId: id(item.sourceNodeId ?? item.source_node_id),
    sourceTaskId: id(item.sourceTaskId ?? item.source_task_id),
    sourceName: id(item.sourceName ?? item.source_name),
    sourceKind,
    role: id(item.role ?? item.permissionRole ?? item.permission_role).toLowerCase(),
  };
}

export function normalizeTask(item = {}) {
  const recipients = collection(item, ["recipients", "targets"])
    .map(normalizeRecipient)
    .filter((recipient) => recipient.id);
  const assignees = normalizeTaskAssignees(item);
  const participants = normalizeTaskAssignees({
    assignees: item.participants,
    assigneeUserIds: item.participantUserIds,
  });
  const originScope = normalizeOriginScope(
    item.originScope ?? item.origin_scope ?? item.senderScope ?? item.sender_scope,
  );
  const rawTagIds = Array.isArray(item.tagIds ?? item.tag_ids)
    ? (item.tagIds ?? item.tag_ids).map(id).filter(Boolean)
    : [];
  const tagId = id(item.tagId ?? item.tag_id) || rawTagIds[0] || "";
  const viewScopes = normalizeViewScopes(item.viewScopes ?? item.view_scopes);
  const directViewScopes = normalizeViewScopes(item.directViewScopes ?? item.direct_view_scopes);
  const ancestorViewScopes = normalizeViewScopes(item.ancestorViewScopes ?? item.ancestor_view_scopes);
  const rawProjectionRole = id(item.projectionRole ?? item.projection_role).toLowerCase();
  const isProjectionAncestor = bool(
    item.isProjectionAncestor ?? item.is_projection_ancestor,
    rawProjectionRole === "context",
  );
  const detailsRedacted = bool(
    item.detailsRedacted ?? item.details_redacted,
    isProjectionAncestor,
  );
  const categoryId = id(item.categoryId ?? item.category_id);
  const hasCategory = bool(item.hasCategory ?? item.has_category, Boolean(categoryId));
  const treeScope = normalizeTreeScope(
    item.treeScope ?? item.tree_scope ?? item.sourceScope ?? item.source_scope,
  );
  const nodeIds = [...new Set((Array.isArray(item.nodeIds ?? item.node_ids)
    ? (item.nodeIds ?? item.node_ids)
    : []).map(id).filter(Boolean))];
  const rawLocationCount = item.locationCount ?? item.location_count;
  const locationCount = rawLocationCount === undefined
    || rawLocationCount === null
    || rawLocationCount === ""
    ? nodeIds.length
    : Math.max(0, Number(rawLocationCount) || 0);
  const rawDeletionLocationCount = item.deletionLocationCount ?? item.deletion_location_count;
  const deletionLocationCount = rawDeletionLocationCount === undefined
    || rawDeletionLocationCount === null
    || rawDeletionLocationCount === ""
    ? 0
    : Math.max(0, Number(rawDeletionLocationCount) || 0);
  const workflowStage = normalizeTaskWorkflowStage(item);
  const pendingAction = normalizeTaskPendingAction(item.pendingAction ?? item.pending_action);
  const pendingAbandonRequest = normalizePendingAbandonRequest(
    item.pendingAbandonRequest
      ?? item.pending_abandon_request
      ?? item.pendingAbortRequest
      ?? item.pending_abort_request,
  );
  const hasPendingAbandonRequest = bool(
    item.hasPendingAbandonRequest
      ?? item.has_pending_abandon_request
      ?? item.hasPendingAbortRequest
      ?? item.has_pending_abort_request,
    Boolean(pendingAbandonRequest),
  );
  const workflowState = normalizeTaskWorkflowState({
    ...item,
    pendingAction,
    hasPendingAbandonRequest,
  }, workflowStage);
  const isArchived = (item.isArchived ?? item.is_archived) === true && ["completed", "terminated"].includes(workflowState);
  const workflowStateLabel = isArchived ? "归档" : taskWorkflowStateMeta(workflowState).label;
  const acceptanceSupported = taskAcceptanceSupported(item);
  const rawAvailableProcessActions = item.availableProcessActions ?? item.available_process_actions;
  const processActions = Array.isArray(rawAvailableProcessActions)
    ? normalizeTaskProcessActions(rawAvailableProcessActions)
    : acceptanceSupported ? [] : taskWorkflowActionsForState(workflowState);
  const availableProcessActions = taskAllowedProcessActions({ ...item, workflowStage, workflowState,
    availableProcessActions: processActions }).filter((action) => action !== "accepted"
    || (acceptanceSupported && item.deadlineWorkflowSupported === true && item.independentAcceptanceSupported === true));
  const hasStartDateContract = Object.prototype.hasOwnProperty.call(item, "startDate")
    || Object.prototype.hasOwnProperty.call(item, "start_date");
  const hasEstimatedCompletionDateContract = Object.prototype.hasOwnProperty.call(item, "estimatedCompletionDate")
    || Object.prototype.hasOwnProperty.call(item, "estimated_completion_date");
  const hasLegacyCompletionDateContract = [
    "dueDate",
    "due_date",
    "requiredCompletionDate",
    "required_completion_date",
    "planEndDate",
    "plan_end_date",
  ].some((key) => Object.prototype.hasOwnProperty.call(item, key));
  const startDate = hasStartDateContract
    ? firstDateOnly(item.startDate, item.start_date)
    : firstDateOnly(item.createdAt, item.created_at);
  const estimatedCompletionDate = hasEstimatedCompletionDateContract
    ? firstDateOnly(
      item.estimatedCompletionDate,
      item.estimated_completion_date,
      item.estimatedEndDate,
      item.estimated_end_date,
    )
    : hasLegacyCompletionDateContract
      ? firstDateOnly(
        item.dueDate,
        item.due_date,
        item.requiredCompletionDate,
        item.required_completion_date,
        item.planEndDate,
        item.plan_end_date,
      )
      : firstDateOnly(item.createdAt, item.created_at);
  return {
    id: id(item.id ?? item.taskId ?? item.task_id),
    isTask: bool(item.isTask ?? item.is_task, true),
    recordOrigin: id(item.recordOrigin ?? item.record_origin) || (item.external ? "external" : "local"),
    external: item.external ?? null,
    personalWorkReadOnly: item.personalWorkReadOnly === true,
    sourceScope: id(item.sourceScope),
    sourceDepartmentId: id(item.sourceDepartmentId),
    sourceUserId: id(item.sourceUserId),
    sourceViewId: id(item.sourceViewId),
    sourceViewKey: id(item.sourceViewKey),
    originalNodeId: id(item.originalNodeId),
    originalPosition: item.originalPosition || null,
    originalDocumentId: id(item.originalDocumentId),
    originalDocumentNodeId: id(item.originalDocumentNodeId),
    originalTodoCategoryId: id(item.originalTodoCategoryId),
    content: normalizeTaskTitle(item.content ?? item.title ?? item.name).trim(),
    detailHtml: String(item.detailHtml ?? item.detail_html ?? ""),
    detailText: String(item.detailText ?? item.detail_text ?? "").trim(),
    attachments: normalizeTaskAttachments(
      item.attachments ?? item.taskAttachments ?? item.task_attachments,
    ),
    assignees,
    participants,
    participantUserIds: participants.map((person) => person.userId),
    isFollowed: item.isFollowed === true,
    processReadState: normalizeProcessReadState(item.processReadState),
    assigneeUserIds: assignees.map((assignee) => assignee.userId),
    assigneeUserNames: assignees.map((assignee) => assignee.userName).filter(Boolean),
    // Keep the singular fields available while older cached frontend bundles
    // and API clients are still in circulation.
    assigneeUserId: assignees[0]?.userId || "",
    assigneeUserName: assignees[0]?.userName || "",
    assigneeDepartmentId: id(item.assigneeDepartmentId),
    assigneeDepartmentName: String(item.assigneeDepartmentName || ""),
    assigneeAssignedAt: item.assigneeAssignedAt ?? item.assignee_assigned_at ?? "",
    startDate,
    // Keep the legacy API name for the initiator's required deadline. The
    // recipient's promise is independent and must never drive overdue rules.
    estimatedCompletionDate,
    requiredCompletionDate: estimatedCompletionDate,
    promisedCompletionDate: firstDateOnly(item.promisedCompletionDate, item.promised_completion_date),
    deadlineWorkflowSupported: item.deadlineWorkflowSupported === true,
    independentAcceptanceSupported: item.independentAcceptanceSupported === true,
    taskAdministratorMode: typeof item.taskAdministratorMode === "boolean" ? item.taskAdministratorMode : undefined,
    ...(item.taskAdministratorScope ? { taskAdministratorScope: item.taskAdministratorScope,
      taskAdministratorGeneration: item.taskAdministratorGeneration } : {}),
    withdrawal: item.withdrawal && typeof item.withdrawal === "object" && !Array.isArray(item.withdrawal)
      ? item.withdrawal : null,
    canTransferTask: typeof item.canTransferTask === "boolean" ? item.canTransferTask : undefined,
    deadlineExtension: item.deadlineExtension && typeof item.deadlineExtension === "object"
      && !Array.isArray(item.deadlineExtension) ? item.deadlineExtension : null,
    leaderIntervention: (item.leaderIntervention ?? item.leader_intervention)
      && typeof (item.leaderIntervention ?? item.leader_intervention) === "object"
      && !Array.isArray(item.leaderIntervention ?? item.leader_intervention)
      ? (item.leaderIntervention ?? item.leader_intervention) : null,
    leaderInterventionName: String(item.leaderInterventionName ?? item.leader_intervention_name ?? ""),
    canEditRequiredCompletionDate: item.canEditRequiredCompletionDate !== false,
    taskLabels: Array.isArray(item.taskLabels) ? [...item.taskLabels] : [],
    taskLabelsSupported: item.taskLabelsSupported !== false && Array.isArray(item.taskLabels),
    planningHorizon: (item.planningHorizon ?? item.planning_horizon) === "long" ? "long" : "short",
    planningHorizonManual: bool(item.planningHorizonManual ?? item.planning_horizon_manual, false),
    planningHorizonAutoApplied: bool(item.planningHorizonAutoApplied ?? item.planning_horizon_auto_applied,
      Boolean(item.planningHorizonChangedAt ?? item.planning_horizon_changed_at)),
    planningHorizonFirstDueChecked: bool(item.planningHorizonFirstDueChecked ?? item.planning_horizon_first_due_checked, false),
    planningHorizonChangedAt: item.planningHorizonChangedAt ?? item.planning_horizon_changed_at ?? "",
    estimatedCompletionSetAt: item.estimatedCompletionSetAt ?? item.estimated_completion_set_at ?? "",
    completionConfirmationRequired: bool(
      item.completionConfirmationRequired
        ?? item.completion_confirmation_required,
      false,
    ),
    completionRequiresReview: bool(
      item.completionRequiresReview
        ?? item.completion_requires_review,
      false,
    ),
    parentId: id(item.parentId ?? item.parent_id),
    sortOrder: Number(item.sortOrder ?? item.sort_order) || 0,
    categoryId,
    categoryName: id(item.categoryName ?? item.category_name),
    hasCategory,
    categoryHidden: bool(
      item.categoryHidden ?? item.category_hidden,
      hasCategory && !categoryId,
    ),
    tagId,
    tagIds: rawTagIds.length ? rawTagIds : (tagId ? [tagId] : []),
    tagName: id(item.tagName ?? item.tag_name),
    originScope: ["company", "department", "person"].includes(originScope) ? originScope : "company",
    originDepartmentId: id(item.originDepartmentId ?? item.origin_department_id ?? item.senderDepartmentId ?? item.sender_department_id),
    originDepartmentName: id(item.originDepartmentName ?? item.origin_department_name ?? item.senderDepartmentName ?? item.sender_department_name),
    originUserId: id(item.originUserId ?? item.origin_user_id ?? item.senderUserId ?? item.sender_user_id),
    originUserName: id(item.originUserName ?? item.origin_user_name ?? item.senderUserName ?? item.sender_user_name),
    treeScope,
    treeDepartmentId: id(
      item.treeDepartmentId
        ?? item.tree_department_id
        ?? item.sourceDepartmentId
        ?? item.source_department_id,
    ),
    treeUserId: id(
      item.treeUserId
        ?? item.tree_user_id
        ?? item.sourceUserId
        ?? item.source_user_id,
    ),
    treeViewId: id(item.treeViewId ?? item.tree_view_id),
    projectionRootId: id(item.projectionRootId ?? item.projection_root_id)
      || projectionRootIdForScope(treeScope),
    createdAt: item.createdAt ?? item.created_at ?? "",
    updatedAt: item.updatedAt ?? item.updated_at ?? "",
    timelineEndDate: id(item.timelineEndDate),
    timelinePeriods: Array.isArray(item.timelinePeriods) ? item.timelinePeriods : [],
    createdBy: id(item.createdBy ?? item.created_by ?? item.createdByUserId ?? item.created_by_user_id),
    createdByName: id(item.createdByName ?? item.created_by_name),
    personalWorkOwnerId: id(item.personalWorkOwnerId ?? item.personal_work_owner_id),
    updatedBy: id(item.updatedBy ?? item.updated_by ?? item.updatedByUserId ?? item.updated_by_user_id),
    version: finiteNumber(item.version ?? item.taskVersion ?? item.task_version, 1),
    isDeleted: bool(item.isDeleted ?? item.is_deleted, false),
    nodeIds,
    locationCount,
    hasLinkedNodes: bool(
      item.hasLinkedNodes ?? item.has_linked_nodes,
      locationCount > 1,
    ),
    deletionLocationCount,
    recipients,
    viewScopes,
    directViewScopes,
    ancestorViewScopes,
    projectionRole: rawProjectionRole === "direct"
      ? "direct"
      : rawProjectionRole === "context" || isProjectionAncestor ? "context" : "direct",
    isProjectionAncestor,
    detailsRedacted,
    canViewDetails: bool(item.canViewDetails ?? item.can_view_details, !detailsRedacted),
    canEdit: bool(item.canEdit ?? item.can_edit, true),
    canEditTask: bool(item.canEditTask ?? item.can_edit_task ?? item.canEdit ?? item.can_edit, true),
    canEditCompletionConfirmation: bool(
      item.canEditCompletionConfirmation
        ?? item.can_edit_completion_confirmation,
      false,
    ),
    // Global deletion is intentionally fail-closed. The generic `canDelete`
    // field is a legacy/node capability and must never authorize task-wide
    // deletion across every occurrence.
    canDeleteTask: bool(item.canDeleteTask ?? item.can_delete_task, false),
    canMove: bool(item.canMove ?? item.can_move, true),
    canDelete: bool(item.canDelete ?? item.can_delete, true),
    structureOnly: bool(item.structureOnly ?? item.structure_only, detailsRedacted),
    workflowStage,
    workflowStageLabel: taskWorkflowStateMeta(workflowStage).label,
    workflowState,
    workflowStateLabel,
    isArchived,
    acceptanceSupported,
    acceptanceState: normalizeTaskAcceptanceState(item),
    acceptedAt: item.acceptedAt ?? item.accepted_at ?? "",
    acceptedByUserId: id(item.acceptedByUserId ?? item.accepted_by_user_id),
    acceptedByName: id(item.acceptedByName ?? item.accepted_by_name),
    scheduleState: taskScheduleState(item),
    pendingAction,
    availableProcessActions,
    hasPendingAbandonRequest,
    pendingAbandonRequest,
    // Keep the abort aliases during the rollout because older cached bundles
    // and compatible API deployments still use that wording.
    hasPendingAbortRequest: hasPendingAbandonRequest,
    pendingAbortRequest: pendingAbandonRequest,
    status: id(item.status) || "todo",
  };
}

export function normalizeTaskNode(item = {}) {
  const embeddedTask = item.task ?? item.taskItem ?? item.task_item ?? {};
  const rawPermissions = (
    (item.permissions && typeof item.permissions === "object" && !Array.isArray(item.permissions))
      ? item.permissions
      : (item.capabilities && typeof item.capabilities === "object" && !Array.isArray(item.capabilities))
        ? item.capabilities
        : {}
  );
  // A real TaskTreeNode contract must state structural capabilities
  // explicitly. Missing flags are treated as denied so a partial/rolling API
  // response cannot expose move, remove, or child-create controls. The legacy
  // workspace adapter below supplies its old task capabilities explicitly.
  const permission = (camelKey, snakeKey, legacyValue, fallback = false) => bool(
    item[camelKey]
      ?? item[snakeKey]
      ?? rawPermissions[camelKey]
      ?? rawPermissions[snakeKey]
      ?? legacyValue,
    fallback,
  );
  const treeScope = normalizeTreeScope(
    item.treeScope
      ?? item.tree_scope
      ?? item.sourceScope
      ?? item.source_scope
      ?? embeddedTask.treeScope
      ?? embeddedTask.tree_scope,
  );
  const nodeId = id(item.nodeId ?? item.node_id ?? item.id);
  const taskId = id(item.taskId ?? item.task_id ?? embeddedTask.id);
  const parentNodeId = id(
    item.parentNodeId
      ?? item.parent_node_id
      ?? item.parentId
      ?? item.parent_id,
  );
  const categoryId = id(item.categoryId ?? item.category_id);
  const viewScopes = normalizeViewScopes(item.viewScopes ?? item.view_scopes);
  const directViewScopes = normalizeViewScopes(item.directViewScopes ?? item.direct_view_scopes);
  const ancestorViewScopes = normalizeViewScopes(item.ancestorViewScopes ?? item.ancestor_view_scopes);
  const rawProjectionRole = id(item.projectionRole ?? item.projection_role).toLowerCase();
  const isProjectionAncestor = bool(
    item.isProjectionAncestor ?? item.is_projection_ancestor,
    rawProjectionRole === "context",
  );
  const detailsRedacted = bool(
    item.detailsRedacted ?? item.details_redacted,
    isProjectionAncestor,
  );
  const directPermissionContract = arrayContract(
    [item, rawPermissions],
    ["directPermissions", "direct_permissions", "permissionRules", "permission_rules", "permissions"],
  );
  const effectivePermissionContract = arrayContract(
    [item, rawPermissions],
    ["effectivePermissions", "effective_permissions"],
  );
  const rawAclVisible = item.aclVisible
    ?? item.acl_visible
    ?? rawPermissions.aclVisible
    ?? rawPermissions.acl_visible;
  const aclVisible = rawAclVisible === undefined || rawAclVisible === null
    ? null
    : bool(rawAclVisible, false);
  const directPermissions = aclVisible === true
    ? directPermissionContract.items.map(normalizeTaskNodePermission).filter(Boolean)
    : [];
  const effectivePermissions = aclVisible === true
    ? (effectivePermissionContract.found
      ? effectivePermissionContract.items
      : directPermissionContract.items)
      .map(normalizeTaskNodePermission)
      .filter(Boolean)
    : [];
  const rawPermissionLevel = id(
    item.permissionLevel
      ?? item.permission_level
      ?? rawPermissions.permissionLevel
      ?? rawPermissions.permission_level,
  ).toLowerCase();
  const permissionLevel = ["view", "manage"].includes(rawPermissionLevel)
    ? rawPermissionLevel
    : "none";
  const canEditTask = permission("canEditTask", "can_edit_task");
  const canMoveNode = permission("canMoveNode", "can_move_node");
  const canRemoveNode = permission("canRemoveNode", "can_remove_node");
  const canCreateNode = permission("canCreateNode", "can_create_node");
  const isLegacyNode = bool(
    item.isLegacyNode
      ?? item.is_legacy_node
      ?? item.legacyNode
      ?? item.legacy_node
      ?? item.legacy,
    false,
  );
  const node = {
    id: nodeId,
    nodeId,
    taskId,
    displayType: item.displayType === "label" ? "label" : "task",
    isReference: item.isReference === true,
    isOriginal: item.isOriginal === true,
    legacyCategoryId: id(item.legacyCategoryId),
    canConvertNode: bool(item.canConvertNode, false),
    canDeleteBranch: item.canDeleteBranch !== false,
    removalBlockedReason: String(item.removalBlockedReason || ""),
    deleteBranchBlockedReason: String(item.deleteBranchBlockedReason || ""),
    parentNodeId,
    // These aliases let old layout code consume a composed node during the
    // transition. They always point to node/category structure, never TaskItem.
    parentId: parentNodeId,
    categoryId,
    categoryName: id(item.categoryName ?? item.category_name),
    hasCategory: bool(item.hasCategory ?? item.has_category, Boolean(categoryId)),
    categoryHidden: bool(
      item.categoryHidden ?? item.category_hidden,
      bool(item.hasCategory ?? item.has_category, false) && !categoryId,
    ),
    treeScope,
    treeDepartmentId: id(
      item.treeDepartmentId
        ?? item.tree_department_id
        ?? item.sourceDepartmentId
        ?? item.source_department_id,
    ),
    treeDepartmentName: id(item.treeDepartmentName ?? item.tree_department_name),
    treeUserId: id(
      item.treeUserId
        ?? item.tree_user_id
        ?? item.sourceUserId
        ?? item.source_user_id,
    ),
    treeUserName: id(item.treeUserName ?? item.tree_user_name),
    treeViewId: id(item.treeViewId ?? item.tree_view_id),
    treeViewKey: id(item.treeViewKey),
    projectionRootId: id(item.projectionRootId ?? item.projection_root_id)
      || projectionRootIdForScope(treeScope),
    sortOrder: Number(item.sortOrder ?? item.sort_order) || 0,
    version: finiteNumber(item.nodeVersion ?? item.node_version ?? item.version, 1),
    isDeleted: bool(item.isDeleted ?? item.is_deleted, false),
    createdBy: id(item.createdBy ?? item.created_by ?? item.createdByUserId ?? item.created_by_user_id),
    updatedBy: id(item.updatedBy ?? item.updated_by ?? item.updatedByUserId ?? item.updated_by_user_id),
    createdAt: item.createdAt ?? item.created_at ?? "",
    updatedAt: item.updatedAt ?? item.updated_at ?? "",
    positionLabel: id(item.positionLabel ?? item.position_label),
    pathText: id(item.pathText ?? item.path_text ?? item.positionPath ?? item.position_path),
    pathLabels: Array.isArray(item.pathLabels ?? item.path_labels ?? item.path)
      ? (item.pathLabels ?? item.path_labels ?? item.path)
      : [],
    viewScopes,
    directViewScopes,
    ancestorViewScopes,
    projectionRole: rawProjectionRole === "direct"
      ? "direct"
      : rawProjectionRole === "context" || isProjectionAncestor ? "context" : "direct",
    isProjectionAncestor,
    detailsRedacted,
    structureOnly: bool(item.structureOnly ?? item.structure_only, detailsRedacted),
    canViewDetails: permission("canViewDetails", "can_view_details", null, !detailsRedacted),
    canEditTask,
    canMoveNode,
    canRemoveNode,
    canCreateNode,
    permissionLevel,
    aclVisible,
    directPermissions,
    effectivePermissions,
    capabilities: {
      canEditTask,
      canMoveNode,
      canRemoveNode,
      canCreateNode,
    },
    permissions: {
      canEditTask,
      canMoveNode,
      canRemoveNode,
      canCreateNode,
      permissionLevel,
      aclVisible,
      directPermissions,
      effectivePermissions,
    },
    isLegacyNode,
    legacyNode: isLegacyNode,
    legacy: isLegacyNode,
  };
  return {
    ...node,
    treeKey: taskTreeKey(node),
  };
}

export function taskNodeContainerKey(node = {}) {
  const parentNodeId = id(node.parentNodeId ?? node.parent_node_id ?? node.parentId ?? node.parent_id);
  if (parentNodeId) return `node:${parentNodeId}`;
  const categoryId = id(node.categoryId ?? node.category_id);
  const treeKey = id(node.treeKey) || taskTreeKey(node);
  if (categoryId) return `tree:${treeKey}:category:${categoryId}`;
  return `tree:${treeKey}:root`;
}

function valuesOf(items) {
  if (items instanceof Map) return [...items.values()];
  if (Array.isArray(items)) return items;
  if (items && typeof items === "object") return Object.values(items);
  return [];
}

function compareTaskNodes(left, right) {
  return left.sortOrder - right.sortOrder
    || String(left.createdAt || "").localeCompare(String(right.createdAt || ""))
    || left.id.localeCompare(right.id, undefined, { numeric: true });
}

/**
 * Build identity-safe lookup tables for the canvas. A task can occur at many
 * node IDs, so only business edits should resolve through tasksById.
 */
export function buildTaskTreeIndexes(tasks = [], nodes = []) {
  const tasksById = new Map();
  valuesOf(tasks).forEach((task) => {
    const taskId = id(task?.id ?? task?.taskId ?? task?.task_id);
    if (!taskId) return;
    tasksById.set(taskId, task.id === taskId ? task : { ...task, id: taskId });
  });

  const nodesById = new Map();
  valuesOf(nodes).forEach((node) => {
    const nodeId = id(node?.id ?? node?.nodeId ?? node?.node_id);
    const taskId = id(
      node?.taskId
        ?? node?.task_id
        ?? node?.task?.id
        ?? node?.taskItem?.id
        ?? node?.task_item?.id,
    );
    if (!nodeId || !taskId) return;
    nodesById.set(nodeId, (
      node.id === nodeId && node.taskId === taskId
        ? node
        : { ...node, id: nodeId, nodeId, taskId }
    ));
  });

  const childrenByContainer = new Map();
  const nodeIdsByTaskId = new Map();
  nodesById.forEach((node) => {
    const containerKey = taskNodeContainerKey(node);
    if (!childrenByContainer.has(containerKey)) childrenByContainer.set(containerKey, []);
    childrenByContainer.get(containerKey).push(node.id);

    if (!nodeIdsByTaskId.has(node.taskId)) nodeIdsByTaskId.set(node.taskId, []);
    nodeIdsByTaskId.get(node.taskId).push(node.id);
  });
  childrenByContainer.forEach((nodeIds) => {
    nodeIds.sort((leftId, rightId) => compareTaskNodes(
      nodesById.get(leftId),
      nodesById.get(rightId),
    ));
  });

  const locationCountByTaskId = new Map(
    [...tasksById.keys()].map((taskId) => [
      taskId,
      Math.max(
        Number(tasksById.get(taskId)?.locationCount) || 0,
        nodeIdsByTaskId.get(taskId)?.length || 0,
      ),
    ]),
  );
  const unplacedTaskIds = [...tasksById.keys()]
    .filter((taskId) => locationCountByTaskId.get(taskId) === 0);
  const missingTaskNodeIds = [...nodesById.values()]
    .filter((node) => !tasksById.has(node.taskId))
    .map((node) => node.id);
  return {
    tasksById,
    nodesById,
    childrenByContainer,
    nodeIdsByTaskId,
    locationCountByTaskId,
    unplacedTaskIds,
    missingTaskNodeIds,
  };
}

export function normalizeMember(item = {}) {
  if (typeof item === "string" || typeof item === "number") {
    const memberId = id(item);
    return { id: memberId, name: memberId, avatarUrl: "", departments: [], departmentIds: [] };
  }
  const memberId = id(item.id ?? item.userId ?? item.user_id);
  const departments = collection(item, ["departments"])
    .map((department) => {
      const departmentId = id(department?.id ?? department?.deptId ?? department?.dept_id);
      if (!departmentId) return null;
      return {
        id: departmentId,
        name: id(department?.name ?? department?.departmentName ?? department?.department_name) || departmentId,
        path: id(department?.departmentPathText ?? department?.department_path_text),
      };
    })
    .filter(Boolean);
  const rawDepartmentIds = item.departmentIds ?? item.department_ids ?? item.deptIds ?? item.dept_ids;
  const departmentIds = [...new Set([
    ...departments.map((department) => department.id),
    ...(Array.isArray(rawDepartmentIds)
      ? rawDepartmentIds.map(id)
      : []),
  ].filter(Boolean))];
  return {
    id: memberId,
    name: id(item.name ?? item.userName ?? item.user_name) || memberId,
    role: id(item.role),
    pinyin: id(item.pinyin),
    pinyinInitials: id(item.pinyinInitials),
    avatarUrl: id(item.avatarUrl ?? item.avatar_url),
    departments,
    departmentIds,
    status: id(item.status),
    accountStatus: id(item.accountStatus ?? item.account_status),
  };
}

// Business grouping uses the task-local department projection. ACL/settings
// keep normalizeMember and the authoritative departments unchanged.
export function normalizeTaskMember(item = {}) {
  if (!Array.isArray(item?.taskDepartments)) return normalizeMember(item);
  return normalizeMember({ ...item, departments: item.taskDepartments,
    departmentIds: [], department_ids: [], deptIds: [], dept_ids: [] });
}

export function normalizeDepartmentSource(item = {}) {
  const type = id(item.type ?? item.sourceType ?? item.source_type).toLowerCase();
  const targetId = id(item.targetId ?? item.target_id ?? item.departmentId ?? item.department_id ?? item.userId ?? item.user_id);
  if (!targetId || !["department", "employee"].includes(type)) return null;
  return {
    id: id(item.id) || `${type}:${targetId}`,
    type,
    targetId,
    targetName: id(item.targetName ?? item.target_name ?? item.name),
    includeSubDepartments: type === "department"
      ? bool(item.includeSubDepartments ?? item.include_sub_departments, false)
      : false,
  };
}

export function normalizeDepartment(item = {}) {
  const rawMembers = collection(item, ["members", "employees", "users"]);
  const members = (rawMembers.length ? rawMembers : (Array.isArray(item.memberIds) ? item.memberIds : []))
    .map(normalizeMember)
    .filter((member) => member.id);
  const rawSources = item.sources ?? item.memberSources ?? item.member_sources;
  const hasSourceContract = Array.isArray(rawSources);
  const sources = (hasSourceContract ? rawSources : members.map((member) => ({
    type: "employee",
    targetId: member.id,
    targetName: member.name,
  })))
    .map(normalizeDepartmentSource)
    .filter(Boolean);
  const departmentId = id(item.id ?? item.departmentId ?? item.department_id);
  return {
    id: departmentId,
    name: id(item.name ?? item.departmentName ?? item.department_name) || departmentId,
    authDepartmentId: id(item.authDepartmentId),
    selectable: bool(item.isSelectable ?? item.selectable, true),
    pinyin: id(item.pinyin),
    pinyinInitials: id(item.pinyinInitials),
    parentId: id(item.parentId ?? item.parent_id ?? item.parentDepartmentId ?? item.parent_department_id),
    managerUserId: id(item.managerUserId ?? item.manager_user_id),
    managerName: id(item.managerName ?? item.manager_name),
    members,
    memberIds: members.map((member) => member.id),
    sources,
    excludedUserIds: [...new Set((Array.isArray(item.excludedUserIds ?? item.excluded_user_ids)
      ? (item.excludedUserIds ?? item.excluded_user_ids)
      : []).map(id).filter(Boolean))],
    // The settings endpoints expose both a flat `items` list and a nested
    // `tree`. Preserve children when the tree form is used so department
    // views and parent selectors keep the task-system hierarchy intact.
    children: collection(item, ["children"]).map((child) => normalizeDepartment(child)),
    sortOrder: Number(item.sortOrder ?? item.sort_order) || 0,
    enabled: bool(item.enabled ?? item.isActive ?? item.is_active, true),
  };
}

export function normalizeManager(item = {}) {
  const type = id(item.type ?? item.scopeType ?? item.scope_type).toLowerCase();
  return {
    type: type === "department" || type === "dept" ? "department" : "employee",
    id: id(item.id ?? item.targetId ?? item.target_id ?? item.userId ?? item.user_id ?? item.departmentId ?? item.department_id),
    name: id(item.name ?? item.targetName ?? item.target_name) || "未命名对象",
  };
}

export function normalizeCategory(item = {}) {
  const canManageValue = item.canManage ?? item.can_manage;
  const canViewValue = item.canView ?? item.can_view;
  const categoryId = id(item.id ?? item.categoryId ?? item.category_id);
  const parentId = id(item.parentId ?? item.parent_id);
  const parentNodeId = id(item.parentNodeId ?? item.parent_node_id);
  const hasParent = bool(item.hasParent ?? item.has_parent, Boolean(parentId || parentNodeId));
  const viewScopes = normalizeViewScopes(item.viewScopes ?? item.view_scopes);
  const directViewScopes = normalizeViewScopes(item.directViewScopes ?? item.direct_view_scopes);
  const ancestorViewScopes = normalizeViewScopes(item.ancestorViewScopes ?? item.ancestor_view_scopes);
  const rawProjectionRole = id(item.projectionRole ?? item.projection_role).toLowerCase();
  const treeScope = normalizeTreeScope(
    item.treeScope ?? item.tree_scope ?? item.sourceScope ?? item.source_scope,
  );
  const isProjectionAncestor = bool(
    item.isProjectionAncestor ?? item.is_projection_ancestor,
    rawProjectionRole === "context",
  );
  return {
    id: categoryId,
    name: id(item.name ?? item.categoryName ?? item.category_name ?? categoryId),
    parentId,
    parentNodeId,
    hasParent,
    parentHidden: bool(
      item.parentHidden ?? item.parent_hidden,
      hasParent && !parentId && !parentNodeId,
    ),
    sortOrder: Number(item.sortOrder ?? item.sort_order) || 0,
    enabled: bool(item.enabled ?? item.isActive ?? item.is_active, true),
    canView: bool(canViewValue, true),
    canManage: bool(canManageValue),
    viewScopes,
    directViewScopes,
    ancestorViewScopes,
    projectionRole: rawProjectionRole === "direct"
      ? "direct"
      : rawProjectionRole === "context" || isProjectionAncestor ? "context" : "direct",
    isProjectionAncestor,
    treeScope,
    treeDepartmentId: id(
      item.treeDepartmentId
        ?? item.tree_department_id
        ?? item.sourceDepartmentId
        ?? item.source_department_id,
    ),
    treeUserId: id(
      item.treeUserId
        ?? item.tree_user_id
        ?? item.sourceUserId
        ?? item.source_user_id,
    ),
    treeViewId: id(item.treeViewId ?? item.tree_view_id),
    projectionRootId: id(item.projectionRootId ?? item.projection_root_id)
      || projectionRootIdForScope(treeScope),
    children: collection(item, ["children"]).map(normalizeCategory),
  };
}

export function normalizeProjectionRoot(item = {}) {
  const treeScope = normalizeTreeScope(
    item.treeScope ?? item.tree_scope ?? item.scope ?? item.sourceScope ?? item.source_scope,
  );
  const rootId = id(item.id ?? item.rootId ?? item.root_id) || projectionRootIdForScope(treeScope);
  return {
    id: rootId,
    treeScope,
    scope: treeScope,
    title: rootId === projectionRootIdForScope("department") && ["应用部门", "应用部门任务"].includes(id(item.title ?? item.name))
      ? id(item.title ?? item.name).replace("应用部门", "部门")
      : id(item.title ?? item.name) || (
        treeScope === "department" ? "部门" : treeScope === "person" ? "个人" : "公司"
      ),
    meta: id(item.meta ?? item.description),
    treeDepartmentId: id(
      item.treeDepartmentId
        ?? item.tree_department_id
        ?? item.sourceDepartmentId
        ?? item.source_department_id,
    ),
    treeUserId: id(
      item.treeUserId
        ?? item.tree_user_id
        ?? item.sourceUserId
        ?? item.source_user_id,
    ),
    treeViewId: id(item.treeViewId ?? item.tree_view_id),
    renameViewId: id(item.renameViewId ?? item.rename_view_id),
    canRenameRoot: bool(item.canRenameRoot ?? item.can_rename_root),
    canCreateCategory: bool(item.canCreateCategory ?? item.can_create_category),
    canCreateTask: bool(item.canCreateTask ?? item.can_create_task),
    canAcceptDrop: bool(
      item.canAcceptDrop
        ?? item.can_accept_drop
        ?? item.canDrop
        ?? item.can_drop,
    ),
  };
}

export function normalizeDepartmentRoot(item = {}) {
  return {
    layoutParentNodeId: id(item.layoutParentNodeId),
    layoutParentCategoryId: id(item.layoutParentCategoryId),
    layoutParentDepartmentId: id(item.layoutParentDepartmentId),
    layoutIndex: Number.isInteger(item.layoutIndex) && item.layoutIndex >= 0 ? item.layoutIndex : null,
    layoutVersion: Number(item.layoutVersion || 1),
    id: id(item.id ?? item.departmentId ?? item.department_id),
    name: id(item.name ?? item.departmentName ?? item.department_name),
    hidden: bool(item.hidden),
    sortOrder: Number(item.sortOrder || 0),
    permissionLevel: id(item.permissionLevel),
    canManagePermissions: bool(item.canManagePermissions),
    canCreateCategory: bool(item.canCreateCategory ?? item.can_create_category),
    canCreateTask: bool(item.canCreateTask ?? item.can_create_task),
    canAcceptDrop: bool(item.canAcceptDrop ?? item.can_accept_drop ?? item.canDrop ?? item.can_drop),
  };
}

function normalizeCategoryTree(items = []) {
  const byId = new Map();

  function collectItem(item) {
    const category = normalizeCategory(item);
    if (!category.id || category.canView === false) return;
    const existing = byId.get(category.id);
    byId.set(category.id, {
      ...(existing || {}),
      ...category,
      children: [],
    });
    collection(item, ["children"]).forEach(collectItem);
  }

  (items || []).forEach(collectItem);
  const roots = [];
  [...byId.values()]
    .sort((left, right) => left.sortOrder - right.sortOrder || left.name.localeCompare(right.name, "zh-CN"))
    .forEach((category) => {
      const parent = byId.get(category.parentId);
      if (parent && parent.id !== category.id) parent.children.push(category);
      else roots.push(category);
    });
  return roots;
}

export function normalizeTag(item = {}) {
  // A non-admin workspace response intentionally exposes the tag tree but
  // redacts ACL identities.  Keep this guard on the client as well so an
  // older/partially upgraded backend cannot accidentally rehydrate a hidden
  // root owner into ``directManagers``.
  const aclVisible = item.aclVisible ?? item.acl_visible;
  const canReadAcl = aclVisible !== false;
  const rawDirectManagers = canReadAcl ? collection(item, ["permissions", "managerRules"]) : [];
  const rawEffectiveManagers = canReadAcl ? collection(item, ["managers"]) : [];
  const ownerId = canReadAcl ? id(item.ownerUserId ?? item.owner_user_id) : "";
  const directSource = rawDirectManagers.length
    ? rawDirectManagers
    : (!id(item.parentId ?? item.parent_id) && ownerId
      ? [{ type: "employee", id: ownerId, name: id(item.ownerName ?? item.owner_name) }]
      : []);
  const directManagers = directSource
    .map(normalizeManager)
    .filter((manager) => manager.id);
  const effectiveManagers = (rawEffectiveManagers.length ? rawEffectiveManagers : directManagers)
    .map(normalizeManager)
    .filter((manager) => manager.id);
  const tagId = id(item.id ?? item.tagId ?? item.tag_id);
  const canManageValue = item.canManage
    ?? item.can_manage
    ?? item.canEdit
    ?? item.can_edit;
  return {
    id: tagId,
    name: id(item.name ?? item.tagName ?? item.tag_name) || tagId,
    parentId: id(item.parentId ?? item.parent_id),
    ownerUserId: ownerId,
    ownerName: canReadAcl ? id(item.ownerName ?? item.owner_name) : "",
    aclVisible: canReadAcl,
    managers: effectiveManagers,
    directManagers,
    effectiveManagers,
    // `null` distinguishes older responses that did not expose a per-tag
    // capability from an explicit denial.  The workspace uses a conservative
    // fallback for the former so a save cannot be sent only to be rejected.
    canManage: canManageValue === undefined || canManageValue === null
      ? null
      : bool(canManageValue),
    children: collection(item, ["children"]).map(normalizeTag),
    enabled: bool(item.enabled ?? item.isActive ?? item.is_active, true),
  };
}

function normalizeTodoCategory(item = {}, index = 0) {
  const categoryId = id(item.id ?? item.categoryId ?? item.category_id);
  return {
    id: categoryId,
    parentId: id(item.parentId ?? item.parent_id),
    parentTaskId: id(item.parentTaskId ?? item.parent_task_id),
    parentOther: item.parentOther === true,
    ...(isPersonalFallbackRole(item.defaultRole) || item.defaultRole === "memo" ? { defaultRole: item.defaultRole } : {}),
    ...(item.legacyMemoNodeId ? { legacyMemoNodeId: id(item.legacyMemoNodeId) } : {}),
    ...(typeof item.isOriginal === "boolean" ? { isOriginal: item.isOriginal } : {}),
    ...(item.rolledFromDate ? { rolledFromDate: id(item.rolledFromDate) } : {}),
    ...(typeof item.keepVisible === "boolean" ? { keepVisible: item.keepVisible } : {}),
    ...(item.keepSubtree === true ? { keepSubtree: true } : {}),
    ...(item.startDate ? { startDate: id(item.startDate) } : {}),
    ...(item.contentTaskId ? { contentTaskId: id(item.contentTaskId),
      displayType: item.displayType === "task" ? "task" : "label",
      ...(item.labelBeforeStart === true ? { labelBeforeStart: true } : {}) } : {}),
    name: id(item.name ?? item.categoryName ?? item.category_name ?? categoryId),
    sortOrder: finiteNumber(item.sortOrder ?? item.sort_order, index),
  };
}

function normalizeTodoTaskCategory(item = {}) {
  return {
    taskId: id(item.taskId ?? item.task_id),
    categoryId: id(item.categoryId ?? item.category_id),
  };
}

export function normalizeWorkspace(payload = {}, fallbackUser = {}) {
  payload = materializeWorkspace(payload);
  const envelope = payload?.data && typeof payload.data === "object" && !Array.isArray(payload.data)
    ? payload.data
    : payload;
  const workspaceNode = (envelope?.workspace && typeof envelope.workspace === "object")
    ? envelope.workspace
    : ((payload?.workspace && typeof payload.workspace === "object") ? payload.workspace : {});
  const source = { ...envelope, ...workspaceNode };
  const rawPersonalPlan = source.personalPlan;
  const personalPlan = rawPersonalPlan && typeof rawPersonalPlan === "object"
    && !Array.isArray(rawPersonalPlan)
    && ["calendar", "collection", "history", "location"].includes(rawPersonalPlan.mode)
    && Array.isArray(rawPersonalPlan.ranges) && rawPersonalPlan.ranges.length === 2
    && rawPersonalPlan.ranges.every((range) => Array.isArray(range) && range.length === 2
      && range.every((day) => /^\d{4}-\d{2}-\d{2}$/.test(String(day || "")))
      && range[0] <= range[1])
    ? { mode: rawPersonalPlan.mode, ranges: rawPersonalPlan.ranges.map((range) => [...range]),
      selectedDate: /^\d{4}-\d{2}-\d{2}$/.test(String(rawPersonalPlan.selectedDate || ""))
        ? String(rawPersonalPlan.selectedDate) : "",
      history: rawPersonalPlan.history === true, collection: rawPersonalPlan.collection === true }
    : null;
  const unifiedNodes = Number(source.nodeContentVersion || 0) >= 2;
  const rawUser = envelope.user || envelope.currentUser || workspaceNode.user || source.user || {};
  const departments = collection(source, ["departments", "departmentList", "departmentItems"]).map(normalizeDepartment);
  const tags = collection(source, ["tags", "tagTree", "tagItems"]).map(normalizeTag);
  const todoCategories = collection(source, [
    "todoCategories",
    "todo_categories",
  ]).map(normalizeTodoCategory).filter((category) => category.id);
  const todoTaskCategories = collection(source, [
    "todoTaskCategories",
    "todo_task_categories",
  ]).map(normalizeTodoTaskCategory).filter((assignment) => assignment.taskId && assignment.categoryId);
  const categories = normalizeCategoryTree(collection(source, ["categories", "categoryTree", "categoryItems"]));
  const taskContract = arrayContract(
    [workspaceNode, envelope, payload],
    ["tasks", "taskItems", "task_items", "items"],
  );
  const rawTaskItems = taskContract.items;
  const nodeContract = arrayContract(
    [workspaceNode, envelope, payload],
    ["nodes", "taskNodes", "task_nodes", "nodeItems", "node_items"],
  );
  const embeddedTaskItems = nodeContract.items
    .map((node) => node?.task ?? node?.taskItem ?? node?.task_item)
    .filter((task) => task && typeof task === "object");
  const tasksById = new Map();
  [...embeddedTaskItems, ...rawTaskItems].forEach((item) => {
    const task = normalizeTask(item);
    if (task.id && !task.isDeleted) tasksById.set(task.id, task);
  });
  const tasks = [...tasksById.values()];

  let nodes;
  if (nodeContract.found) {
    nodes = nodeContract.items
      .map(normalizeTaskNode)
      .filter((node) => node.id && node.taskId && !node.isDeleted);
  } else {
    // A legacy workspace stored tree structure directly on each task. Keep
    // its task ID as the first node ID so older selection state remains valid.
    const usedNodeIds = new Set();
    nodes = rawTaskItems.flatMap((item, index) => {
      const task = normalizeTask(item);
      if (!task.id || task.isDeleted) return [];
      const requestedNodeId = id(item.nodeId ?? item.node_id ?? item.treeNodeId ?? item.tree_node_id)
        || task.id;
      let nodeId = requestedNodeId;
      let duplicateIndex = index + 1;
      while (usedNodeIds.has(nodeId)) {
        nodeId = `legacy:${task.id}:${duplicateIndex}`;
        duplicateIndex += 1;
      }
      usedNodeIds.add(nodeId);
      return [normalizeTaskNode({
        ...item,
        id: nodeId,
        nodeId,
        taskId: task.id,
        parentNodeId: task.parentId,
        categoryId: task.categoryId,
        treeScope: task.treeScope,
        treeDepartmentId: task.treeDepartmentId,
        treeUserId: task.treeUserId,
        projectionRootId: task.projectionRootId,
        canEditTask: task.canEditTask,
        canMoveNode: task.canMove,
        canRemoveNode: task.canDelete,
        canCreateNode: task.canMove,
        isLegacyNode: true,
      })];
    });
  }
  const treeIndexes = buildTaskTreeIndexes(tasks, nodes);
  const projectionRoots = collection(source, ["projectionRoots", "projection_roots"])
    .map(normalizeProjectionRoot)
    .filter((root) => root.id && root.treeScope);
  const departmentRoots = collection(source, ["departmentRoots", "department_roots"])
    .map(normalizeDepartmentRoot)
    .filter((root) => root.id);
  const employees = collection(source, ["employees", "users", "directory"])
    .map(normalizeTaskMember)
    .filter((member) => member.id);
  const userId = id(rawUser.id ?? rawUser.userId ?? rawUser.user_id ?? fallbackUser.userId ?? fallbackUser.id);
  const userName = id(rawUser.name ?? rawUser.nick ?? rawUser.userName ?? fallbackUser.nick ?? fallbackUser.name) || "当前用户";
  const rawCapabilities = envelope.capabilities || workspaceNode.capabilities || {};
  const capabilities = {
    taskAdministratorModeSupported: rawCapabilities.taskAdministratorModeSupported === true,
    canEditTaskLabels: bool(rawCapabilities.canEditTaskLabels),
    departmentAssignment: bool(rawCapabilities.departmentAssignment),
    interdepartmentAssignment: bool(rawCapabilities.interdepartmentAssignment),
    isCompanyAdmin: bool(rawCapabilities.isCompanyAdmin ?? rawCapabilities.is_company_admin),
    canManageCompanyPermissions: bool(rawCapabilities.canManageCompanyPermissions),
    canManageDepartments: bool(rawCapabilities.canManageDepartments ?? rawCapabilities.can_manage_departments),
    canManageTags: bool(rawCapabilities.canManageTags ?? rawCapabilities.can_manage_tags),
    canManageCategories: bool(
      rawCapabilities.canManageCategories
        ?? rawCapabilities.can_manage_categories
        ?? rawCapabilities.isCompanyAdmin
        ?? rawCapabilities.is_company_admin,
    ),
    canCreateRootCategory: bool(
      rawCapabilities.canCreateRootCategory
        ?? rawCapabilities.can_create_root_category
        ?? rawCapabilities.isCompanyAdmin
        ?? rawCapabilities.is_company_admin,
    ),
    canCreateCompanyTask: bool(rawCapabilities.canCreateCompanyTask ?? rawCapabilities.can_create_company_task),
    canCreateDepartmentTask: bool(rawCapabilities.canCreateDepartmentTask ?? rawCapabilities.can_create_department_task),
    canCreatePersonalTask: bool(rawCapabilities.canCreatePersonalTask ?? rawCapabilities.can_create_personal_task),
  };
  const rawView = id(envelope.view ?? workspaceNode.view).toLowerCase();
  const view = ["person", "personal", "employee", "personal_work"].includes(rawView)
    ? "personal"
    : ["company", "department", "others", "all"].includes(rawView) ? rawView : "";
  const responseTreeUserId = view === "personal"
    ? (
      id(envelope.treeUserId)
      || id(envelope.tree_user_id)
      || id(workspaceNode.treeUserId)
      || id(workspaceNode.tree_user_id)
      || id(envelope.userId)
      || id(envelope.user_id)
      // Legacy workspaces only expose the signed-in user's own personal tree.
      || userId
    )
    : "";
  return {
    user: { id: userId, name: userName },
    documentStorageVersion: source.documentStorageVersion || 0,
    independentAcceptanceSupported: source.independentAcceptanceSupported === true,
    taskMapLocalEdits: source.taskMapLocalEdits === true,
    taskDeletionPreservesReferences: source.taskDeletionPreservesReferences === true,
    taskMapDocuments: source.taskMapDocuments || [],
    capabilities,
    workspace: {
      id: id(workspaceNode.id) || "default-workspace",
      name: id(workspaceNode.name) || "任务工作区",
      ownerUserId: id(workspaceNode.ownerUserId ?? workspaceNode.owner_user_id),
      ownerName: id(workspaceNode.ownerName ?? workspaceNode.owner_name),
    },
    tasks,
    nodes,
    taskNodes: nodes,
    hasTaskNodeContract: nodeContract.found,
    unifiedNodes,
    ...treeIndexes,
    departments,
    permissionDepartments: Array.isArray(source.permissionDepartments) ? source.permissionDepartments.map(normalizeDepartment) : null,
    departmentDisplayIds: source.departmentDisplayIds || {},
    employees,
    tags,
    todoCategories,
    todoTaskCategories,
    todoTimelineVersions: normalizeTodoVersions(collection(source, ["todoTimelineVersions"])),
    personalCollectionVersions: normalizeTodoVersions(collection(source, ["personalCollectionVersions", "todoTimelineVersions"])),
    personalWork: source.personalWork === true,
    personalMasterTree: source.personalMasterTree === true,
    personalUnifiedTree: source.personalUnifiedTree === true,
    personalPlan,
    personalPlanSupported: Boolean(personalPlan),
    personalPlanYears: collection(source, ["personalPlanYears"]).map(Number)
      .filter((year) => Number.isInteger(year) && year >= 1900 && year <= 9998),
    personalDailyArrangements: source.personalDailyArrangements === true,
    crossViewReferences: source.crossViewReferences === true,
    dailyIncomingReferences: source.dailyIncomingReferences === true,
    taskPool: source.taskPool === true,
    departmentWork: source.departmentWork === true,
    taskReminders: source.taskReminders === true,
    queuedTreeOperations: source.queuedTreeOperations === true,
    scopedNodeRemoval: source.scopedNodeRemoval === true,
    personalWorkReadOnly: source.personalWorkReadOnly === true,
    personalWorkPeople: collection(source, ["personalWorkPeople"]).map((person) => ({
      id: id(person.userId ?? person.id), name: id(person.name),
      pinyin: id(person.pinyin), pinyinInitials: id(person.pinyinInitials),
      departmentName: id(person.departmentName), departmentPath: id(person.departmentPath),
    })).filter((person) => person.id),
    memoViewId: id(source.memoViewId),
    todoTaskIds: collection(source, ["todoTaskIds"]).map(id),
    outgoingTaskIds: collection(source, ["outgoingTaskIds"]).map(id),
    categories,
    projectionRoots,
    departmentRoots,
    view,
    // This identifies the requested personal tree. `user` above remains the
    // signed-in actor and must not change while inspecting another person.
    treeUserId: responseTreeUserId,
    treeViewId: id(envelope.treeViewId ?? envelope.tree_view_id ?? workspaceNode.treeViewId),
    userId: responseTreeUserId,
    departmentId: id(
      envelope.departmentId
        ?? envelope.department_id
        ?? workspaceNode.departmentId
        ?? workspaceNode.department_id,
    ),
    orgRevision: id(envelope.orgRevision ?? envelope.org_revision ?? workspaceNode.orgRevision ?? workspaceNode.org_revision),
    revision: id(envelope.revision ?? workspaceNode.revision),
  };
}

function withQuery(path, params = {}) {
  const query = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value === "" || value === null || value === undefined) return;
    if (Array.isArray(value)) {
      value.filter(Boolean).forEach((item) => query.append(key, String(item)));
      return;
    }
    query.set(key, String(value));
  });
  const suffix = query.toString();
  return suffix ? `${endpoint(path)}?${suffix}` : endpoint(path);
}

export function taskNodePlacementPayload(target = {}) {
  const normalizedTarget = typeof target === "string"
    ? { parentNodeId: target || null }
    : (target || {});
  const placement = ["before", "after"].includes(normalizedTarget.placement)
    ? normalizedTarget.placement
    : "inside";
  const targetType = id(normalizedTarget.targetType ?? normalizedTarget.target_type).toLowerCase();
  const targetId = id(normalizedTarget.targetId ?? normalizedTarget.target_id);
  const payload = {
    placement,
    ...(normalizedTarget.destinationNodeVersions !== undefined
      ? { destinationNodeVersions: normalizedTarget.destinationNodeVersions } : {}),
    parentNodeId: id(normalizedTarget.parentNodeId ?? normalizedTarget.parent_node_id ?? normalizedTarget.parentId)
      || null,
    categoryId: id(normalizedTarget.categoryId ?? normalizedTarget.category_id) || null,
    targetNodeId: id(
      normalizedTarget.targetNodeId
        ?? normalizedTarget.target_node_id
        ?? (normalizedTarget.targetType === "task" ? normalizedTarget.targetId : ""),
    ) || null,
    targetType: ["task", "category"].includes(targetType) ? targetType : null,
    targetId: targetId || null,
    treeScope: normalizeTreeScope(normalizedTarget.treeScope ?? normalizedTarget.tree_scope) || undefined,
    treeDepartmentId: id(
      normalizedTarget.treeDepartmentId
        ?? normalizedTarget.tree_department_id,
    ) || null,
    treeUserId: id(normalizedTarget.treeUserId ?? normalizedTarget.tree_user_id) || null,
    treeViewId: id(normalizedTarget.treeViewId ?? normalizedTarget.tree_view_id) || null,
  };
  const rawSortOrder = normalizedTarget.sortOrder ?? normalizedTarget.sort_order;
  if (rawSortOrder !== undefined && rawSortOrder !== null && rawSortOrder !== "") {
    const sortOrder = Number(rawSortOrder);
    if (Number.isFinite(sortOrder)) payload.sortOrder = sortOrder;
  }
  return payload;
}

function nodeWriteContext(context = {}) {
  return writeContext({
    ...context,
    version: context.nodeVersion ?? context.node_version ?? context.version,
  });
}

function taskNodeCreationPayload(payload = {}, context = {}) {
  const sourceNodeVersion = payload.sourceNodeVersion ?? payload.source_node_version;
  return {
    taskId: id(payload.taskId ?? payload.task_id),
    sourceNodeId: id(payload.sourceNodeId ?? payload.source_node_id) || null,
    sourceNodeVersion: sourceNodeVersion === undefined || sourceNodeVersion === null || sourceNodeVersion === ""
      ? null
      : sourceNodeVersion,
    sourceTreeKey: id(payload.sourceTreeKey ?? payload.source_tree_key) || null,
    includeDescendants: bool(payload.includeDescendants ?? payload.include_descendants, false),
    ...taskNodePlacementPayload(payload),
    ...writeContext(context),
  };
}

function postTaskNode(payload = {}, context = {}, post = apiPost) {
  return post(endpoint("task-nodes"), taskNodeCreationPayload(payload, context));
}

function postCategoryCopy(categoryId, payload = {}, context = {}, post = apiPost) {
  const requestedScope = id(payload.copyScope ?? payload.copy_scope ?? payload.copyMode ?? payload.copy_mode)
    .toLowerCase();
  const includeDescendants = requestedScope === "subtree"
    || (requestedScope !== "current" && bool(payload.includeDescendants ?? payload.include_descendants, false));
  const treeScope = normalizeTreeScope(payload.treeScope ?? payload.tree_scope);
  const placement = ["before", "after"].includes(payload.placement)
    ? payload.placement
    : "inside";
  return post(endpoint(`categories/${encodeURIComponent(categoryId)}/copy`), {
    sourceTreeKey: id(payload.sourceTreeKey ?? payload.source_tree_key),
    includeDescendants,
    copyMode: includeDescendants ? "subtree" : "current",
    placement,
    parentId: id(payload.parentId ?? payload.parent_id) || null,
    parentNodeId: id(payload.parentNodeId ?? payload.parent_node_id) || null,
    targetType: id(payload.targetType ?? payload.target_type) || null,
    targetCategoryId: id(payload.targetCategoryId ?? payload.target_category_id) || null,
    targetNodeId: id(payload.targetNodeId ?? payload.target_node_id) || null,
    targetId: id(payload.targetId ?? payload.target_id) || null,
    treeScope: treeScope || undefined,
    treeDepartmentId: id(payload.treeDepartmentId ?? payload.tree_department_id) || null,
    treeUserId: id(payload.treeUserId ?? payload.tree_user_id) || null,
    treeViewId: id(payload.treeViewId ?? payload.tree_view_id) || null,
    ...writeContext(context),
  });
}

export function treeNodesBatchTransferPayload(payload = {}, context = {}) {
  const sources = Array.isArray(payload.sources)
    ? payload.sources.map((source = {}) => ({
      kind: id(source.kind).toLowerCase(),
      id: id(source.id ?? source.nodeId ?? source.node_id),
      sourceTreeKey: id(source.sourceTreeKey ?? source.source_tree_key),
      nodeVersion: source.nodeVersion ?? source.node_version ?? null,
    }))
    : [];
  return {
    mode: id(payload.mode).toLowerCase() === "copy" ? "copy" : "move",
    ...(payload.copyBehavior ? { copyBehavior: payload.copyBehavior } : {}),
    ...(typeof payload.includeDescendants === "boolean" ? { includeDescendants: payload.includeDescendants } : {}),
    sources,
    ...taskNodePlacementPayload(payload),
    ...(Array.isArray(payload.departmentPositions) ? {
      departmentPositions: payload.departmentPositions.map((position) => ({
        id: id(position.id),
        layoutIndex: position.layoutIndex,
        layoutVersion: position.layoutVersion,
      })),
    } : {}),
    targetCategoryId: id(
      payload.targetCategoryId
        ?? payload.target_category_id
        ?? (payload.targetType === "category" ? payload.targetId : ""),
    ) || null,
    ...writeContext(context),
  };
}

function postTreeNodesBatchTransfer(payload = {}, context = {}, post = apiPost) {
  return post(
    endpoint("tree-nodes/batch-transfer"),
    treeNodesBatchTransferPayload(payload, context),
  );
}

function deleteTaskNode(nodeId, context = {}, remove = apiDelete) {
  return remove(endpoint(`task-nodes/${encodeURIComponent(nodeId)}`), {
    body: { ...nodeWriteContext(context),
      ...(context.removalToken ? { removalToken: context.removalToken } : {}) },
  });
}

// Reuse the same serializers as the synchronous API. This transport only adds
// a receipt; validation, permissions, versions and domain rules stay server-side.
export function treeOperationRequest(method, args) {
  const [first, second = {}, third = {}] = args;
  if (method === "changeTaskPool") return { route: "task-pool", payload: { ...first, ...writeContext(second) } };
  if (["createTaskNode", "createTaskReference"].includes(method) && first?.sourceNodeId) {
    return { route: "task-nodes", payload: taskNodeCreationPayload(first, second) };
  }
  if (method === "batchTransferTreeNodes") return { route: "tree-nodes/batch-transfer", payload: treeNodesBatchTransferPayload(first, second) };
  if (method === "referenceAcrossViews") return { route: "tree-nodes/batch-transfer",
    payload: { ...first, mode: "copy", copyBehavior: "reference", ...writeContext(second) } };
  if (method === "moveTaskNode") return { route: `task-nodes/${encodeURIComponent(first)}/move`,
    payload: { ...taskNodePlacementPayload(second), ...nodeWriteContext(third) } };
  if (method === "updateDepartmentTreeLayout") return { route: `department-trees/${encodeURIComponent(first)}/layout`, payload: second };
  if (method === "moveTodoTimelineNodes") return { route: "todo-timeline/nodes/move", payload: first };
  if (method === "actOnTodoTimelineNodes" && ["copy", "reference"].includes(first?.action)) {
    return { route: "todo-timeline/nodes/actions", payload: first };
  }
  return null;
}

function normalizeTaskMutationPayload(payload = {}) {
  const normalized = { ...(payload || {}) };
  if (Object.prototype.hasOwnProperty.call(normalized, "content")) {
    normalized.content = normalizeTaskTitle(normalized.content);
  }
  return normalized;
}

function normalizeViewLabels(response) {
  // The fixed view keeps its existing ID and preferences, including on older APIs.
  const normalize = (view) => {
    const label = view?.id === "personal" ? "工作计划" : view?.id === "department" ? "部门任务" : "";
    return label ? { ...view, name: label, label, tabLabel: label } : view;
  };
  return { ...response,
    ...(Array.isArray(response?.items) ? { items: response.items.map(normalize) } : {}),
    ...(response?.item ? { item: normalize(response.item) } : {}),
  };
}

export function createTaskApi(transport = { apiDelete, apiFetchRaw, apiGet, apiPatch, apiPost, apiUpload }) {
const { apiDelete, apiFetchRaw, apiGet, apiPatch, apiPost, apiUpload } = transport;
return {
  getTaskMap: mapId => apiGet(endpoint(`task-maps/${encodeURIComponent(mapId)}`)),
  runMapCommand: payload => apiPost(endpoint("task-maps/operations"), payload),
  getDashboard: ({ section, search, page } = {}) => apiGet(withQuery("dashboard", { section, search, page })),
  getPersonalArchive: userId => apiGet(withQuery("personal-archive", { userId, immutableSnapshots: "1" })),
  changePersonalArchive: payload => apiPost(withQuery("personal-archive", { immutableSnapshots: "1" }), payload),
  getPersonalArchiveRecord: (recordId, userId) => apiGet(withQuery(
    `personal-archive/records/${encodeURIComponent(recordId)}`, { userId })),
  downloadArchiveAttachment: (recordId, assetId, userId) => apiFetchRaw(withQuery(
    `personal-archive/records/${encodeURIComponent(recordId)}/attachments/${encodeURIComponent(assetId)}`,
    { userId })).then(response => response.blob()),
  listTaskRelations: (taskId, { personalWorkUserId } = {}) => apiGet(withQuery(
    `tasks/${encodeURIComponent(taskId)}/relations`, { personalWorkUserId })),
  searchTaskRelationCandidates: (taskId, { q, after } = {}) => apiGet(withQuery(
    `tasks/${encodeURIComponent(taskId)}/relation-candidates`, { q, after })),
  changeTaskRelation: (taskId, payload) => apiPost(endpoint(`tasks/${encodeURIComponent(taskId)}/relations`), payload),
  getTaskReminders: (userId, { before, search, dailyBoard, presentation } = {}) => apiGet(withQuery("task-reminders", { userId, before, search, dailyBoard, presentation })),
  getExternalSources: () => apiGet(endpoint("external-task-sources")),
  syncExternalSource: (appId) => apiPost(endpoint(`external-task-sources/${encodeURIComponent(appId)}/sync`), {}),
  renewExternalSource: (appId, after = "0") => apiPost(endpoint(`external-task-sources/${encodeURIComponent(appId)}/renew`), { after }),
  lookupExternalTasks: (appId, ids) => apiPost(endpoint(`external-task-sources/${encodeURIComponent(appId)}/lookup`), { ids }),
  executeExternalTask: (taskId, payload) => apiPost(endpoint(`external-tasks/${encodeURIComponent(taskId)}/commands`), payload),
  refreshExternalOperation: (id) => apiPost(endpoint(`external-task-operations/${encodeURIComponent(id)}/refresh`), {}),
  getExternalOperations: (taskId) => apiGet(endpoint(`external-tasks/${encodeURIComponent(taskId)}/operations`)),
  locateExternalTask: (taskId) => apiPost(endpoint(`external-tasks/${encodeURIComponent(taskId)}/locate`), {}),
  changeTaskReminder: (payload) => apiPost(endpoint("task-reminders"), payload),
  getTaskPool: (userId) => apiGet(withQuery("task-pool", { userId })),
  getDepartmentWork: (departmentIds, date) => apiGet(withQuery("department-work", { departmentIds: departmentIds.join(","), date })),
  changeTaskPool: (payload, context = {}) => apiPost(endpoint("task-pool"), { ...payload, ...writeContext(context) }),
  runTreeOperation: (request) => apiPost(endpoint("tree-operations"), request),
  referenceAcrossViews: (payload, context = {}) => apiPost(endpoint("tree-nodes/batch-transfer"), {
    ...payload, mode: "copy", copyBehavior: "reference", ...writeContext(context),
  }),
  setNodePresentation: (nodeId, displayType, context = {}) => apiPatch(
    endpoint(`task-nodes/${encodeURIComponent(nodeId)}/presentation`),
    { displayType, ...nodeWriteContext(context),
      ...(context.taskVersions !== undefined ? { taskVersions: context.taskVersions } : {}) },
  ),
  getWorkspace: (params = {}) => apiGet(withQuery("workspace", {
    ...params, ...(["personal_work", "all"].includes(params.view) ? { dailyArrangements: "1" } : {}),
    ...(params.view === "personal_work" ? { unifiedPersonalTree: "1" } : {}),
  })),
  listViews: () => apiGet(endpoint("views")).then(normalizeViewLabels),
  createView: (name) => apiPost(endpoint("views"), { name }).then(normalizeViewLabels),
  updateView: (viewId, payload) => apiPatch(endpoint(`views/${encodeURIComponent(viewId)}`), payload).then(normalizeViewLabels),
  getDepartmentTreePermissions: (departmentId) => apiGet(endpoint(`department-trees/${encodeURIComponent(departmentId)}/permissions`)),
  getCompanyTreePermissions: () => apiGet(endpoint("company-tree/permissions")),
  updateCompanyTreePermissions: (payload) => apiPatch(endpoint("company-tree/permissions"), payload),
  updateDepartmentTreePermissions: (departmentId, payload) => apiPatch(endpoint(`department-trees/${encodeURIComponent(departmentId)}/permissions`), payload),
  updateDepartmentTreePreferences: (items) => apiPatch(endpoint("department-trees/preferences"), { items }),
  updateDepartmentTreeLayout: (departmentId, payload) => apiPatch(endpoint(`department-trees/${encodeURIComponent(departmentId)}/layout`), payload),
  orderViews: (ids) => apiPatch(endpoint("views"), { ids }).then(normalizeViewLabels),
  deleteView: (viewId, payload = {}) => apiDelete(endpoint(`views/${encodeURIComponent(viewId)}`), { body: payload }),
  previewViewDeletion: (viewId) => apiGet(endpoint(`views/${encodeURIComponent(viewId)}/deletion-preview`)),
  undoLastOperation: (token, context = {}) => apiPost(endpoint("undo"), {
    token: id(token),
    ...writeContext(context),
    ...(context.continuationTokens ? { continuationTokens: context.continuationTokens } : {}),
  }),
  getTask: (taskId, params = {}) => parseMapPosition(taskId)
    ? apiGet(endpoint(`task-maps/${parseMapPosition(taskId).mapId}`)).then(response => adaptMapResponse({
      ...response, item: undefined, mapId: parseMapPosition(taskId).mapId, nodeIds: [parseMapPosition(taskId).nodeId],
      mapVersions: { [response.item.id]: response.item.revision }, taskMapDocuments: [response.item] }, "updateTask", [taskId]))
    : apiGet(withQuery(`tasks/${encodeURIComponent(taskId)}`, {
    personalWorkUserId: params.personalWorkUserId,
  })),
  setTaskFollow: (taskId, followed) => apiPatch(endpoint(`tasks/${encodeURIComponent(taskId)}/follow`), { followed }),
  getTaskMutationReceipt: (taskId, operationId) => parseMapPosition(taskId) ? Promise.resolve(null)
    : apiGet(withQuery(`tasks/${encodeURIComponent(taskId)}`, { operationId })),
  listHistory: (kind, targetId, params = {}) => apiGet(withQuery(
    `history/${encodeURIComponent(id(kind).toLowerCase())}/${encodeURIComponent(id(targetId))}`,
    {
      nodeId: id(params.nodeId ?? params.node_id) || undefined,
      personalWorkUserId: params.personalWorkUserId,
      page: params.page,
      pageSize: params.pageSize ?? params.page_size,
      includeProcess: params.includeProcess || undefined,
      snapshot: params.snapshot || undefined,
    },
  )),
  createTask: (payload, context = {}) => apiPost(endpoint("tasks"), {
    ...normalizeTaskMutationPayload(payload),
    ...writeContext(context),
  }),
  createTodoCategory: (name, placement = {}) => apiPost(endpoint("todo-timeline/categories"), { ...placement, name }),
  updateTodoCategory: (categoryId, payload = {}) => apiPatch(
    endpoint(`todo-timeline/categories/${encodeURIComponent(categoryId)}`),
    payload,
  ),
  deleteTodoCategory: (categoryId, effectiveDate, revision = {}) => apiDelete(
    endpoint(`todo-timeline/categories/${encodeURIComponent(categoryId)}`),
    { body: { effectiveDate, ...revision } },
  ),
  moveTodoTimelineNodes: (payload) => apiPost(endpoint("todo-timeline/nodes/move"), payload),
  actOnTodoTimelineNodes: (payload) => apiPost(endpoint("todo-timeline/nodes/actions"), payload),
  setTaskTodoCategory: (taskId, categoryId = null, effectiveDate, revision = {}) => apiPatch(
    endpoint(`tasks/${encodeURIComponent(taskId)}/todo-category`),
    { categoryId: categoryId || null, effectiveDate, ...revision },
  ),
  updateTask: (taskId, payload, context = {}) => parseMapPosition(taskId)
    ? apiPost(endpoint("task-maps/operations"), { operationId: crypto.randomUUID(), method: "updateTask",
      args: [taskId, payload], context, orgRevision: context.orgRevision }).then(response => adaptMapResponse(response, "updateTask", [taskId, payload]))
    : apiPatch(endpoint(`tasks/${encodeURIComponent(taskId)}`), {
    ...normalizeTaskMutationPayload(payload),
    ...writeContext(context),
    ...(context.operationId ? { operationId: context.operationId } : {}),
  }),
  moveTask: (taskId, target = {}, context = {}) => {
    const normalizedTarget = typeof target === "string"
      ? { parentId: target || null, targetType: target ? "task" : null, targetId: target || null }
      : target;
    const placement = ["before", "after"].includes(normalizedTarget.placement)
      ? normalizedTarget.placement
      : "inside";
    const payload = {
      placement,
      parentId: normalizedTarget.parentId || null,
      targetType: normalizedTarget.targetType || null,
      targetId: normalizedTarget.targetId || null,
      treeScope: normalizeTreeScope(normalizedTarget.treeScope) || undefined,
      treeDepartmentId: normalizedTarget.treeDepartmentId || null,
      treeUserId: normalizedTarget.treeUserId || null,
      treeViewId: normalizedTarget.treeViewId || null,
      projectionRootId: normalizedTarget.projectionRootId || undefined,
      ...writeContext(context),
    };
    // Inside a task, category inheritance is derived from that parent. For a
    // relative move, keep the resolved container fields in the request as a
    // compatibility hint while targetType/targetId remain the ordering anchor.
    if (placement !== "inside" || normalizedTarget.targetType !== "task") {
      payload.categoryId = normalizedTarget.categoryId || null;
    }
    return apiPost(endpoint(`tasks/${encodeURIComponent(taskId)}/move`), payload);
  },
  deleteTask: (taskId, context = {}) => apiDelete(endpoint(`tasks/${encodeURIComponent(taskId)}`), {
    body: { ...writeContext(context),
      ...(context.sourceNodeId ? { sourceNodeId: String(context.sourceNodeId) } : {}),
      ...(context.todoPosition ? { todoPosition: context.todoPosition } : {}),
    },
  }),
  createTaskNode: (payload, context) => postTaskNode(payload, context, apiPost),
  createTaskReference: (payload, context) => postTaskNode(payload, context, apiPost),
  batchTransferTreeNodes: (payload, context) => postTreeNodesBatchTransfer(payload, context, apiPost),
  updateSelectedTasks: (tasks, changes, context = {}) => apiPost(endpoint("tasks/batch-update"), {
    tasks, changes, ...writeContext(context),
  }),
  groupSelectedNodes: (sources, name, context = {}, displayType = "label") => apiPost(endpoint("tree-nodes/group"), {
    sources, name, displayType, ...writeContext(context),
  }),
  convertSelectedNodes: (sources, displayType, context = {}) => apiPost(endpoint("tree-nodes/batch-presentation"), {
    sources, displayType, ...writeContext(context),
    ...(context.taskVersions !== undefined ? { taskVersions: context.taskVersions } : {}),
  }),
  removeTaskNodes: (sources, context = {}) => apiPost(endpoint("task-nodes/batch-remove"), {
    sources, ...writeContext(context),
    ...(context.removalToken ? { removalToken: context.removalToken } : {}),
  }),
  previewNodeRemoval: (sources, context = {}) => apiPost(endpoint("task-nodes/removal-preview"), {
    sources, ...writeContext(context),
  }),
  deleteSelectedNodes: (sources, context = {}) => apiPost(endpoint("tree-nodes/batch-delete"), {
    sources, ...writeContext(context),
  }),
  moveTaskNode: (nodeId, target = {}, context = {}) => apiPost(
    endpoint(`task-nodes/${encodeURIComponent(nodeId)}/move`),
    {
      ...taskNodePlacementPayload(target),
      ...nodeWriteContext(context),
    },
  ),
  removeTaskNode: (nodeId, context) => deleteTaskNode(nodeId, context, apiDelete),
  deleteTaskNode: (nodeId, context) => deleteTaskNode(nodeId, context, apiDelete),
  listTaskAttachments: (taskId, params = {}) => apiGet(withQuery(`tasks/${encodeURIComponent(taskId)}/attachments`, {
    personalWorkUserId: params.personalWorkUserId,
  })),
  uploadTaskAttachment: (taskId, fileOrFiles, context = {}) => {
    const formData = new FormData();
    // The backend accepts repeated `file` parts, so a multi-select is saved in
    // one revision instead of racing a sequence of per-file task versions.
    const files = Array.isArray(fileOrFiles) ? fileOrFiles : [fileOrFiles];
    files.filter(Boolean).forEach((file) => formData.append("file", file));
    Object.entries(writeContext(context)).forEach(([key, value]) => {
      formData.append(key, String(value));
    });
    return apiUpload(endpoint(`tasks/${encodeURIComponent(taskId)}/attachments`), formData);
  },
  deleteTaskAttachment: (attachmentId, context = {}) => apiDelete(
    endpoint(`attachments/${encodeURIComponent(attachmentId)}`),
    { body: writeContext(context) },
  ),
  listTaskProcessRecords: (taskId, params = {}) => apiGet(withQuery(
    `tasks/${encodeURIComponent(taskId)}/process-records`,
    {
      page: params.page,
      pageSize: params.pageSize ?? params.page_size,
      personalWorkUserId: params.personalWorkUserId,
      contentOnly: params.contentOnly || undefined,
      snapshot: params.snapshot || undefined,
    },
  )),
  markTaskProcessRead: (taskId, cutoff) => apiPatch(
    endpoint(`tasks/${encodeURIComponent(taskId)}/process-read`), cutoff,
  ),
  createTaskProcessRecord: (taskId, payload = {}, context = {}) => apiPost(
    endpoint(`tasks/${encodeURIComponent(taskId)}/process-records`),
    {
      ...(payload || {}),
      ...writeContext(context),
    },
  ),

  listDepartments: () => apiGet(endpoint("settings/departments")),
  getDepartmentScope: () => apiGet(endpoint("settings/department-scope")),
  getCustomDepartments: () => apiGet(endpoint("settings/custom-departments")),
  saveCustomDepartments: (payload) => apiPost(endpoint("settings/custom-departments"), payload),
  previewDepartmentScope: (payload) => apiPost(endpoint("settings/department-scope/preview"), payload),
  saveDepartmentScope: (payload) => apiPost(endpoint("settings/department-scope"), payload),
  getDirectory: (params = {}) => apiGet(withQuery("settings/departments/directory", params)),
  searchEmployees: (keyword = "") => apiGet(withQuery("directory/employees", { keyword })),

  listCategories: () => apiGet(endpoint("settings/categories")),
  getCategory: (categoryId) => apiGet(endpoint(`settings/categories/${encodeURIComponent(categoryId)}`)),
  copyCategory: (categoryId, payload, context) => postCategoryCopy(categoryId, payload, context, apiPost),
  convertCategoryToTask: (categoryId, context = {}) => apiPost(
    endpoint(`categories/${encodeURIComponent(categoryId)}/convert-to-task`),
    writeContext(context),
  ),
  createCategory: (payload, context = {}) => apiPost(endpoint("settings/categories"), {
    ...(payload || {}),
    ...writeContext(context),
  }),
  updateCategory: (categoryId, payload, context = {}) => apiPatch(endpoint(`settings/categories/${encodeURIComponent(categoryId)}`), {
    ...(payload || {}),
    ...writeContext(context),
  }),
  deleteCategory: (categoryId, context = {}) => apiDelete(endpoint(`settings/categories/${encodeURIComponent(categoryId)}`), {
    body: writeContext(context),
  }),
};

}
export const taskApi = createTaskApi();

export async function updateTaskWithDirectoryRetry(taskId, payload, context = {}, {
  client = taskApi,
  shouldRetry = () => true,
} = {}) {
  try {
    return await client.updateTask(taskId, payload, context);
  } catch (reason) {
    if (reason?.code !== "ORG_REVISION_CONFLICT") {
      throw reason;
    }

    if (!shouldRetry()) throw reason;
    const response = await client.getTask(taskId);
    if (!shouldRetry()) throw reason;
    const task = response?.item ?? response?.task;
    if (!task || id(task.id) !== id(taskId) || context.version == null) throw reason;
    if (id(task.version) !== id(context.version)) {
      const conflict = new Error("任务已被其他人修改，请刷新后重试");
      conflict.code = "TASK_VERSION_CONFLICT";
      conflict.status = 409;
      throw conflict;
    }
    const assignmentOnly = Object.keys(payload).every(key => ["assigneeUserId", "assigneeUserIds", "assigneeDepartmentId"].includes(key));
    if (task.canEditTask !== true && !(assignmentOnly && task.canTransferTask === true)) {
      const forbidden = new Error("当前任务的编辑权限已变化，请刷新后重试");
      forbidden.code = "TASK_EDIT_FORBIDDEN";
      forbidden.status = 403;
      throw forbidden;
    }

    const refreshedContext = writeContext({
      ...context,
      revision: response.revision,
      orgRevision: response.orgRevision,
      ...(context.documentStorageVersion && response.mapVersions ? {
        mapVersions: { ...context.mapVersions, ...response.mapVersions },
      } : {}),
    });
    if (["revision", "orgRevision"].some(
      (key) => refreshedContext[key] === undefined,
    )) throw reason;
    return client.updateTask(taskId, payload, { ...refreshedContext,
      ...(context.operationId ? { operationId: context.operationId } : {}) });
  }
}

export async function updateCategoryWithDirectoryRetry(categoryId, payload, context = {}, {
  client = taskApi,
  shouldRetry = () => true,
  isUnchanged = () => true,
} = {}) {
  try {
    return await client.updateCategory(categoryId, payload, context);
  } catch (reason) {
    if (reason?.code !== "ORG_REVISION_CONFLICT") {
      throw reason;
    }

    if (!shouldRetry()) throw reason;
    const response = await client.getCategory(categoryId);
    if (!shouldRetry()) throw reason;
    const category = response?.item;
    if (!category || id(category.id) !== id(categoryId) || context.revision == null) throw reason;
    if (category.canManage !== true) {
      const forbidden = new Error("当前视图的结构操作权限已变化，请刷新后重试");
      forbidden.code = "CATEGORY_MANAGE_FORBIDDEN";
      forbidden.status = 403;
      throw forbidden;
    }
    if (id(response.revision) !== id(context.revision) || !isUnchanged(category)) {
      const conflict = new Error("标签已被其他人修改，请刷新后重试");
      conflict.code = "REVISION_CONFLICT";
      conflict.status = 409;
      throw conflict;
    }

    const refreshedContext = writeContext({
      ...context,
      revision: response.revision,
      orgRevision: response.orgRevision,
    });
    if (["revision", "orgRevision"].some(
      (key) => refreshedContext[key] === undefined,
    )) throw reason;
    return client.updateCategory(categoryId, payload, refreshedContext);
  }
}

export { normalizeTaskProcessRecord };

export default taskApi;
