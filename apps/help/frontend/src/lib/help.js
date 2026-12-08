import { richTextToPlainText, sanitizeRichHtml } from "@platform-ui";

export { richTextToPlainText, sanitizeRichHtml };

export const HELP_WORKFLOW_STAGES = [
  { value: "requested", label: "求助池" },
  { value: "helping", label: "帮助中" },
  { value: "resolution_pending", label: "解决待确认" },
  { value: "resolved", label: "已解决" },
  { value: "cancelled", label: "已取消" },
];
export const HELP_WORKFLOW_STATES = [
  ...HELP_WORKFLOW_STAGES.slice(0, -1),
  { value: "cancel_pending", label: "取消待确认" },
  HELP_WORKFLOW_STAGES.at(-1),
];
export const HELP_CANCELLED_STATE = HELP_WORKFLOW_STATES.find((item) => item.value === "cancelled");

const HELP_WORKFLOW_STAGE_VALUES = new Set(HELP_WORKFLOW_STAGES.map((item) => item.value));
const HELP_WORKFLOW_STATE_VALUES = new Set(HELP_WORKFLOW_STATES.map((item) => item.value));
const HELP_WORKFLOW_LABELS = Object.fromEntries(HELP_WORKFLOW_STATES.map((item) => [item.value, item.label]));

function normalizedText(value) {
  return String(value ?? "").trim();
}

export function normalizeHelpAttachment(item = {}) {
  const rawId = Number(item?.id || 0);
  const id = Number.isFinite(rawId) && rawId > 0 ? rawId : 0;
  const attachmentType = normalizedText(item?.attachmentType) || "video";
  const originalName = normalizedText(item?.originalName);
  const rawSize = Number(item?.size || 0);
  const size = Number.isFinite(rawSize) && rawSize > 0 ? rawSize : 0;
  return {
    id,
    attachmentType,
    attachmentTypeLabel: normalizedText(item?.attachmentTypeLabel) || attachmentType,
    originalName,
    mimeType: normalizedText(item?.mimeType),
    size,
    contentUrl: normalizedText(item?.contentUrl),
    downloadUrl: normalizedText(item?.downloadUrl),
    uploadedBy: normalizedText(item?.uploadedBy),
    createdAt: normalizedText(item?.createdAt),
    canDelete: item?.canDelete !== false,
  };
}

export function normalizeHelpAttachments(value) {
  return (Array.isArray(value) ? value : [])
    .map(normalizeHelpAttachment)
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

export function normalizeHelpItem(item = {}) {
  const workflowStage = HELP_WORKFLOW_STAGE_VALUES.has(normalizedText(item.workflowStage))
    ? normalizedText(item.workflowStage)
    : "requested";
  const rawWorkflowState = normalizedText(item.workflowState);
  const workflowState = item.hasPendingCancelRequest === true
    ? "cancel_pending"
    : HELP_WORKFLOW_STATE_VALUES.has(rawWorkflowState) ? rawWorkflowState : workflowStage;
  const attachmentValues = attachmentArray(item.attachments);
  return {
    id: Number(item.id || 0),
    title: normalizedText(item.title),
    categoryId: normalizedText(item.categoryId),
    categoryName: normalizedText(item.categoryName),
    detailText: normalizedText(item.detailText),
    detailHtml: String(item.detailHtml || ""),
    helperUserId: normalizedText(item.helperUserId),
    helperName: normalizedText(item.helperName) || normalizedText(item.helperUserId),
    helperAvatarUrl: normalizedText(item.helperAvatarUrl),
    collaboratorUsers: (Array.isArray(item.collaboratorUsers) ? item.collaboratorUsers : [])
      .map(normalizeEmployee)
      .filter((employee) => employee.userId),
    expectedResolutionDate: normalizedText(item.expectedResolutionDate),
    actualResolutionAt: normalizedText(item.actualResolutionAt),
    attachments: normalizeHelpAttachments(attachmentValues),
    workflowStage,
    workflowState,
    workflowStageLabel: HELP_WORKFLOW_LABELS[workflowStage] || normalizedText(item.workflowStageLabel),
    workflowStateLabel: HELP_WORKFLOW_LABELS[workflowState] || normalizedText(item.workflowStateLabel),
    cancellationReason: normalizedText(item.cancellationReason),
    requesterUserId: normalizedText(item.requesterUserId),
    requesterName: normalizedText(item.requesterName) || normalizedText(item.requesterUserId),
    createdAt: normalizedText(item.createdAt),
    updatedAt: normalizedText(item.updatedAt),
    deleted: Boolean(item.deleted),
    deletedAt: normalizedText(item.deletedAt),
    canEdit: item.canEdit === true,
    canDelete: item.canDelete === true,
    canProcess: item.canProcess === true,
    canRestore: item.canRestore === true,
    canPurge: item.canPurge === true,
    hasPendingCancelRequest: item.hasPendingCancelRequest === true,
    availableProcessActions: (Array.isArray(item.availableProcessActions) ? item.availableProcessActions : [])
      .map(normalizedText)
      .filter(Boolean),
    pendingCancelRequest: item.pendingCancelRequest && typeof item.pendingCancelRequest === "object"
      ? {
          id: Number(item.pendingCancelRequest.id || 0),
          fromStage: normalizedText(item.pendingCancelRequest.fromStage),
          requestedByUserId: normalizedText(item.pendingCancelRequest.requestedByUserId),
          requestedByName: normalizedText(item.pendingCancelRequest.requestedByName),
          reasonHtml: String(item.pendingCancelRequest.reasonHtml || ""),
          reasonText: normalizedText(item.pendingCancelRequest.reasonText),
          requestedAt: normalizedText(item.pendingCancelRequest.requestedAt),
        }
      : null,
  };
}

export function normalizeHelpProcessRecord(item = {}) {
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
    createdAt: normalizedText(item.createdAt),
  };
}

export function normalizeHelpCategory(item = {}) {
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
  const userId = normalizedText(item.userId);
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
    avatarUrl: normalizedText(item.avatarUrl),
    pinyinInitials: normalizedText(item.pinyinInitials).toLowerCase(),
    departments,
    departmentText: departments.map((department) => department.name || department.id).filter(Boolean).join(" / ") || "未分配部门",
  };
}
