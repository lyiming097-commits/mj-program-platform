import { richTextToPlainText, sanitizeRichHtml } from "@platform-ui";

export { richTextToPlainText, sanitizeRichHtml };

export const FEEDBACK_WORKFLOW_STAGES = [
  { value: "review", label: "任务池" },
  { value: "processing", label: "处理中" },
  { value: "completed", label: "完成待确认" },
  { value: "archived", label: "已完成" },
  { value: "leader_intervention", label: "领导介入" },
  { value: "aborted", label: "终止放弃" },
];
export const FEEDBACK_WORKFLOW_STATES = [
  ...FEEDBACK_WORKFLOW_STAGES.slice(0, -2),
  { value: "pending_abort", label: "放弃待确认" },
  FEEDBACK_WORKFLOW_STAGES.at(-2),
  FEEDBACK_WORKFLOW_STAGES.at(-1),
];
export const FEEDBACK_ABORTED_STATE = FEEDBACK_WORKFLOW_STATES.find((item) => item.value === "aborted");

const FEEDBACK_WORKFLOW_STAGE_VALUES = new Set(FEEDBACK_WORKFLOW_STAGES.map((item) => item.value));
const FEEDBACK_WORKFLOW_STATE_VALUES = new Set(FEEDBACK_WORKFLOW_STATES.map((item) => item.value));
const FEEDBACK_WORKFLOW_LABELS = Object.fromEntries(FEEDBACK_WORKFLOW_STATES.map((item) => [item.value, item.label]));

function normalizedText(value) {
  return String(value ?? "").trim();
}

export function normalizeFeedbackAttachment(item = {}) {
  const rawId = Number(item?.id || 0);
  const id = Number.isFinite(rawId) && rawId > 0 ? rawId : 0;
  const attachmentType = normalizedText(item?.attachmentType ?? item?.attachment_type ?? item?.type) || "video";
  const originalName = normalizedText(
    item?.originalName
      ?? item?.original_name
      ?? item?.filename
      ?? item?.name,
  );
  const rawSize = Number(item?.size || 0);
  const size = Number.isFinite(rawSize) && rawSize > 0 ? rawSize : 0;
  return {
    id,
    attachmentType,
    attachmentTypeLabel: normalizedText(item?.attachmentTypeLabel ?? item?.attachment_type_label) || attachmentType,
    originalName,
    mimeType: normalizedText(item?.mimeType ?? item?.mime_type ?? item?.contentType ?? item?.content_type),
    size,
    contentUrl: normalizedText(item?.contentUrl ?? item?.content_url),
    downloadUrl: normalizedText(item?.downloadUrl ?? item?.download_url),
    uploadedBy: normalizedText(item?.uploadedBy ?? item?.uploaded_by),
    createdAt: normalizedText(item?.createdAt ?? item?.created_at),
    canDelete: item?.canDelete !== false,
  };
}

export function normalizeFeedbackAttachments(value) {
  return (Array.isArray(value) ? value : [])
    .map(normalizeFeedbackAttachment)
    .filter((attachment) => attachment.id || attachment.originalName);
}

function attachmentArray(value) {
  if (Array.isArray(value)) return value;
  return value && typeof value === "object" ? [value] : [];
}

export function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  const pad = (number) => String(number).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function formatElapsedDays(value, now = Date.now()) {
  if (!value) return "-";
  const timestamp = new Date(value).getTime();
  if (!Number.isFinite(timestamp) || !Number.isFinite(now)) return "-";
  const millisecondsPerDay = 24 * 60 * 60 * 1000;
  return `${(Math.max(0, now - timestamp) / millisecondsPerDay).toFixed(1)}天`;
}

function parseDateOnly(value) {
  const text = String(value ?? "").trim();
  const match = text.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (!match) return null;
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  return { year: Number(match[1]), month, day };
}

export function formatDate(value) {
  if (!value) return "-";
  const dateOnly = parseDateOnly(value);
  const pad = (number) => String(number).padStart(2, "0");
  if (dateOnly) return `${dateOnly.year}-${pad(dateOnly.month)}-${pad(dateOnly.day)}`;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function formatShortDateTime(value) {
  if (!value) return "-";
  const dateOnly = parseDateOnly(value);
  const pad = (number) => String(number).padStart(2, "0");
  if (dateOnly) return `${pad(dateOnly.month)}-${pad(dateOnly.day)} 00:00`;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function formatShortDate(value) {
  if (!value) return "-";
  const dateOnly = parseDateOnly(value);
  const pad = (number) => String(number).padStart(2, "0");
  if (dateOnly) return `${pad(dateOnly.month)}-${pad(dateOnly.day)}`;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function completionDateDay(value) {
  if (!/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(String(value || ""))) return null;
  const parsed = new Date(`${value}T00:00:00.000Z`);
  if (Number(value.slice(0, 4)) < 1 || Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== value) return null;
  return parsed.getTime() / 86400000;
}

export function estimatedCompletionDelayDays(estimated, expected) {
  const estimatedDay = completionDateDay(estimated);
  const expectedDay = completionDateDay(expected);
  return estimatedDay === null || expectedDay === null ? null : Math.max(0, estimatedDay - expectedDay);
}

export function normalizeFeedbackItem(item = {}) {
  const rawWorkflowStage = FEEDBACK_WORKFLOW_STAGE_VALUES.has(normalizedText(item.workflowStage))
    ? normalizedText(item.workflowStage)
    : "review";
  const workflowStage = normalizedText(item.workflowStatus) === FEEDBACK_ABORTED_STATE.value
    ? FEEDBACK_ABORTED_STATE.value
    : rawWorkflowStage;
  const workflowStatus = workflowStage === FEEDBACK_ABORTED_STATE.value
    ? FEEDBACK_ABORTED_STATE.value
    : "active";
  const rawWorkflowState = normalizedText(item.workflowState);
  const workflowState = item.hasPendingAbortRequest === true
    ? "pending_abort"
    : FEEDBACK_WORKFLOW_STATE_VALUES.has(rawWorkflowState) ? rawWorkflowState : workflowStage;
  const attachmentValues = attachmentArray(item.attachments);
  const legacyAttachmentValues = attachmentArray(item.videoAttachments);
  const normalizedAttachmentValues = attachmentValues.length
    ? attachmentValues
    : legacyAttachmentValues.length ? legacyAttachmentValues : attachmentArray(item.videoAttachment);
  return {
    id: Number(item.id || 0),
    title: normalizedText(item.title),
    categoryId: normalizedText(item.categoryId),
    categoryName: normalizedText(item.categoryName),
    detailText: normalizedText(item.detailText),
    detailHtml: String(item.detailHtml || ""),
    isProcessed: item.isProcessed === true,
    processingResultHtml: String(item.processingResultHtml || ""),
    assigneeUserId: normalizedText(item.assigneeUserId),
    assigneeName: normalizedText(item.assigneeName) || normalizedText(item.assigneeUserId),
    assigneeAvatarUrl: normalizedText(item.assigneeAvatarUrl),
    interventionUserId: normalizedText(item.interventionUserId),
    interventionName: normalizedText(item.interventionName),
    interventionRequest: item.interventionRequest ? normalizeFeedbackProcessRecord(item.interventionRequest) : null,
    executorUsers: (Array.isArray(item.executorUsers) ? item.executorUsers : [])
      .map(normalizeEmployee)
      .filter((employee) => employee.userId),
    expectedCompletionDate: normalizedText(item.expectedCompletionDate),
    estimatedCompletionDate: normalizedText(item.estimatedCompletionDate),
    estimatedDelayDays: Number.isInteger(item.estimatedDelayDays) && item.estimatedDelayDays >= 0 ? item.estimatedDelayDays : null,
    supportsEstimatedCompletionDate: item.supportsEstimatedCompletionDate === true
      || (item.supportsEstimatedCompletionDate !== false && Object.hasOwn(item, "estimatedCompletionDate")),
    actualCompletionAt: normalizedText(item.actualCompletionAt),
    acceptedAt: normalizedText(item.acceptedAt),
    // The detail API exposes the collection as `attachments` and keeps
    // `videoAttachment` as a convenience for older consumers. Normalize both
    // shapes so every screen renders the same attachment model.
    attachments: normalizeFeedbackAttachments(normalizedAttachmentValues),
    workflowStage,
    workflowStatus,
    workflowState,
    workflowStageLabel: FEEDBACK_WORKFLOW_LABELS[workflowStage] || normalizedText(item.workflowStageLabel),
    workflowStateLabel: FEEDBACK_WORKFLOW_LABELS[workflowState] || normalizedText(item.workflowStateLabel),
    workflowStatusReason: normalizedText(item.workflowStatusReason),
    creatorUserId: normalizedText(item.creatorUserId),
    creatorName: normalizedText(item.creatorName) || normalizedText(item.creatorUserId),
    createdAt: normalizedText(item.createdAt),
    updatedAt: normalizedText(item.updatedAt),
    lastActionAt: normalizedText(item.lastActionAt) || normalizedText(item.createdAt),
    deleted: Boolean(item.deleted),
    deletedAt: normalizedText(item.deletedAt),
    canEdit: item.canEdit === true,
    canDelete: item.canDelete === true,
    canProcess: item.canProcess === true,
    canRestore: item.canRestore === true,
    canPurge: item.canPurge === true,
    hasPendingAbortRequest: item.hasPendingAbortRequest === true,
    availableProcessActions: (Array.isArray(item.availableProcessActions) ? item.availableProcessActions : [])
      .map(normalizedText)
      .filter(Boolean),
    pendingAbortRequest: item.pendingAbortRequest && typeof item.pendingAbortRequest === "object"
      ? {
          id: Number(item.pendingAbortRequest.id || 0),
          fromStage: normalizedText(item.pendingAbortRequest.fromStage),
          requestedByUserId: normalizedText(item.pendingAbortRequest.requestedByUserId),
          requestedByName: normalizedText(item.pendingAbortRequest.requestedByName),
          reasonHtml: String(item.pendingAbortRequest.reasonHtml || ""),
          reasonText: normalizedText(item.pendingAbortRequest.reasonText),
          requestedAt: normalizedText(item.pendingAbortRequest.requestedAt),
        }
      : null,
  };
}

export function normalizeFeedbackProcessRecord(item = {}) {
  return {
    id: Number(item.id || 0),
    itemId: Number(item.itemId || 0),
    action: normalizedText(item.action),
    actionLabel: normalizedText(item.actionLabel),
    fromStage: normalizedText(item.fromStage),
    fromStageLabel: normalizedText(item.fromStageLabel),
    toStage: normalizedText(item.toStage),
    toStageLabel: normalizedText(item.toStageLabel),
    contentHtml: String(item.contentHtml || ""),
    contentText: normalizedText(item.contentText),
    actorUserId: normalizedText(item.actorUserId),
    actorName: normalizedText(item.actorName) || normalizedText(item.actorUserId),
    targetUserId: normalizedText(item.targetUserId),
    targetName: normalizedText(item.targetName),
    createdAt: normalizedText(item.createdAt),
  };
}

export function normalizeFeedbackCategory(item = {}) {
  return {
    id: Number(item.id || 0),
    name: normalizedText(item.name),
    sortOrder: Math.max(0, Number(item.sortOrder || 0)),
    usageCount: Math.max(0, Number(item.usageCount || 0)),
    createdAt: normalizedText(item.createdAt),
    updatedAt: normalizedText(item.updatedAt),
  };
}

export function normalizeEmployee(item = {}) {
  const userId = normalizedText(item.userId ?? item.user_id ?? item.id);
  const departments = (Array.isArray(item.departments) ? item.departments : [])
    .map((department) => ({
      id: normalizedText(department?.deptId ?? department?.id),
      name: normalizedText(department?.name),
      pinyinInitials: normalizedText(department?.pinyinInitials).toLowerCase(),
      departmentPathText: normalizedText(department?.departmentPathText),
    }))
    .filter((department) => department.id || department.name);
  const name = normalizedText(item.name ?? item.rawName) || userId;
  return {
    userId,
    name,
    avatarUrl: normalizedText(item.avatarUrl ?? item.avatar_url),
    pinyinInitials: normalizedText(item.pinyinInitials).toLowerCase(),
    departments,
    departmentText: departments.map((department) => department.name || department.id).filter(Boolean).join(" / ") || "未分配部门",
  };
}
