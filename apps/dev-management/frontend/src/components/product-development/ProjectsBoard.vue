<script setup>
import { businessPersonName, isExternalPersonId } from "@/data/business-person";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { loginSessionIdentityKey } from "@platform-ui";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from "vue";
import {
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  CalendarDays,
  Check,
  FolderKanban,
  GripVertical,
  Link2,
  Paperclip,
  Pause,
  Pencil,
  Play,
  Plus,
  Search,
  Share2,
  Trash2,
  UsersRound,
  X,
} from "@lucide/vue";

import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import DevManagementDetailDrawer from "@/components/DevManagementDetailDrawer.vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import ProductAttachmentLink from "@/components/product-development/ProductAttachmentLink.vue";
import ProductAttachmentPicker from "@/components/product-development/ProductAttachmentPicker.vue";
import ProjectOutputLinks from "@/components/product-development/ProjectOutputLinks.vue";
import ProjectRequirementCardContent from "@/components/product-development/ProjectRequirementCardContent.vue";
import ProjectCardProductGallery from "@/components/product-development/ProjectCardProductGallery.vue";
import {
  PROJECT_CARD_GALLERY_PROGRESS_GAP,
  PROJECT_CARD_GALLERY_SLOT_WIDTH,
} from "@/components/product-development/project-card-gallery.js";
import ProjectWeeklyReports from "./ProjectWeeklyReports.vue";
import { weeklyReportState, nextWeeklySyncAt } from "./weekly-report-state.js";
import ProductCommentPopover from "./ProductCommentPopover.vue";
import { createProjectCommentSource } from "@/api/project-comments";
import ProjectRequirementsListDialog from "@/components/product-development/ProjectRequirementsListDialog.vue";
import { requirementStageToneClass } from "./requirement-stage";
import ConcreteProductSourcePicker from "@/components/product-development/ConcreteProductSourcePicker.vue";
import ProjectProductsPicker from "./ProjectProductsPicker.vue";
import { projectProducts, projectProductSearchValues, projectMatchesRequirementScope } from "./project-products.js";
import ProjectCreateDialog from "@/components/product-development/ProjectCreateDialog.vue";
import ProjectTaskCreateDialog from "./ProjectTaskCreateDialog.vue";
import ProjectTemplateSyncPicker from "./ProjectTemplateSyncPicker.vue";
import { projectTaskCreateDraft } from "./project-task-create.js";
import { projectDetailStageIndex, projectStageExecutionStatus } from "@/components/product-development/project-detail-stage";
import { isProjectSummary, projectCardSummary } from "./project-loading.js";
import { createProjectMonthClock, groupProjectHierarchy, isProjectOverdue, projectGroupingDay } from "./project-month-groups.js";
import {
  PROJECT_PROGRESS_FILTER_OPTIONS, PROJECT_PROGRESS_FILTERS,
  matchesProjectProgress, projectHealthLabel, projectHealthTone, projectProgressFilterValue, projectRiskLevel,
} from "./project-health.js";
import { createScheduleResource, scheduleResourceState, scheduleDetailSnapshot } from "./schedule-loading.js";
import { formatProjectCreationTime, projectAttributeSections } from "@/components/product-development/project-attributes";
import {
  buildProjectDetailUrl,
  clearProjectDetailUrl,
  parseProjectDetailSearch,
  PROJECTS_PATH,
} from "@/components/product-development/project-detail-share";
import {
  projectRequirementLinkable,
  projectRequirementMatchesSearch,
} from "@/components/product-development/project-requirement-links";
import ProductDatePicker from "@/components/product-development/ProductDatePicker.vue";
import { projectStageDueError, projectStageDueRange } from "@/components/product-development/project-stage-due-range";
import FilterCountBadge from "./FilterCountBadge.vue";
import { countFacet, optionsWithCounts } from "./filter-counts.js";
import { currentProjectLifecyclePeriod } from "@/data/project-filters.js";
import ProductFilterSelect from "@/components/product-development/ProductFilterSelect.vue";
import { PROJECT_CYCLE_OPTIONS, projectCycleBadgeStyle } from "./project-cycle.js";
import { useDevManagementDirectories } from "@/data/useDevManagementDirectories";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import { useDevManagementReferenceData } from "@/data/useDevManagementReferenceData";
import { subscribeRequirementProductChange, withCustomProductLocation } from "@/data/requirement-change-events.js";
import { publishProjectChange, subscribeProjectChange } from "@/data/project-change-events.js";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {
  acceptedAttachmentFiles,
  clipboardAttachmentFiles,
} from "@/components/product-development/attachment-upload";
import { appendAttachment } from "@/components/product-development/attachment-upload-queue";
import {
  sanitizeTaskDetailHtml as sanitizeTaskHtml,
  sanitizeTaskProgressHtml,
  taskDetailHtml,
  taskDetailPreview,
  taskProgressHtml,
  taskProgressPreview,
} from "@/components/product-development/task-detail-preview";
import {
  insertRichTextHtmlAtSelection,
  placeRichTextCaretAtEnd,
  syncRichTextEditorHtml,
} from "@/components/product-development/rich-text-editor-selection";
import {
  taskRiskHighlightedSurface,
  taskRiskToneClass,
} from "@/components/product-development/task-risk-tone";
import { taskStatusHighlightedSurface, taskStatusToneClass } from "@/components/product-development/task-status-tone";
import { isTaskCompleted, taskStatusLabel } from "./task-completion.js";
import { useAttachmentUploadQueue } from "@/components/product-development/useAttachmentUploadQueue";
import {
  advanceProject as advanceProjectApi,
  autoScheduleProject,
  createProjectTask,
  createProgressLog,
  createStageOutputLink,
  deleteProject as deleteProjectApi,
  createStageOutput,
  deleteTask as deleteTaskApi,
  deleteStageOutput,
  deleteStageOutputLink,
  getProject,
  getTask,
  linkProjectRequirements,
  linkProjectSoftwareDefects,
  listEmployeeDirectory,
  listProjectCards,
  listRequirements,
  listSoftwareDefects,
  replaceProjectParticipants,
  reorderProjectStageTasks,
  projectStageTaskGroups,
  saveProjectStageTaskLayout,
  rollbackProject as rollbackProjectApi,
  setProjectPaused,
  toErrorMessage,
  updateStageOutput,
  updateStageOutputLink,
  updateProject,
  updateProjectProducts,
  updateProjectContent,
  updateProjectStage,
  updateTask,
  updateTaskDetail,
  updateTaskExecution,
  updateTaskTitle,
  unlinkAttachment as unlinkAttachmentApi,
} from "@/api/dev-management";
import { APP_CAPABILITIES, hasAppCapability } from "@/access";
import { dialogDraftSnapshot, sortedDialogIds } from "@/data/dialog-draft-state";
import {
  buildProjectProgressRecords,
  formatProjectProgressTime,
} from "@/components/product-development/project-progress-order";
import {
  latestProjectProgressStage,
  projectProgressCenterPlan,
} from "@/components/product-development/project-progress-scroll";
import { projectTasksShareOrderGroup, reorderProjectTasks, sortProjectDetailTasks } from "@/components/product-development/project-task-order";
import { projectTaskGroups, taskGroupLayout, moveTaskToGroup, moveTasksToGroup } from "./project-task-groups.js";
import { validProjectOutputLink } from "@/components/product-development/project-output-links";
import { PROJECT_TEMPLATE_LIFECYCLE_FILTERS, buildProjectListTypes, buildProjectLifecyclePeriodFilterOptions, currentProjectStageName, matchesProjectLifecyclePeriod, projectLifecyclePeriodFilterValue, resolveProjectListType } from "@/data/project-filters";

const props = defineProps({
  active: { type: Boolean, default: true },
  detailOnly: { type: Boolean, default: false },
  detailProjectId: { type: [String, Number], default: "" },
  detailStageId: { type: [String, Number], default: "" },
  sharedState: { type: Object, default: null },
  sharedNotify: { type: Function, default: null },
  session: { type: Object, default: null },
});
const emit = defineEmits(["close-detail", "project-deleted", "project-saved", "task-saved"]);
const { notify: localNotify } = useDevManagementNotifications();
const attachmentUploadQueue = useAttachmentUploadQueue();
const state = props.sharedState?.value
  ? props.sharedState
  : ref(props.sharedState || { projects: [], requirements: [] });
const notify = props.sharedNotify || localNotify;

function taskAttachmentBusy(task) {
  return attachmentUploadQueue.hasPendingForTarget("task", task?.id);
}

function outputAttachmentBusy(output) {
  return attachmentUploadQueue.hasPendingForTarget("stageOutput", output?.id);
}

function projectSnapshots() {
  const projects = [...(state.value.projects || [])];
  if (selectedProject.value && !projects.includes(selectedProject.value)) projects.push(selectedProject.value);
  return projects;
}

function projectHasPendingUploads(project) {
  if (!project) return false;
  const tasksPending = (project.tasks || []).some((task) => taskAttachmentBusy(task));
  const outputsPending = (project.stages || []).some((stage) => (
    (stage.outputs || []).some((output) => outputAttachmentBusy(output))
  ));
  return tasksPending || outputsPending;
}

function mergeTaskAttachment(taskId, attachment) {
  projectSnapshots().forEach((project) => {
    const task = (project.tasks || []).find((item) => sameId(item.id, taskId));
    if (task) task.attachments = appendAttachment(task.attachments, attachment);
  });
  if (sameId(selectedTask.value?.id, taskId)) {
    selectedTask.value.attachments = appendAttachment(selectedTask.value.attachments, attachment);
  }
}

function mergeOutputAttachment(outputId, attachment) {
  projectSnapshots().forEach((project) => {
    (project.stages || []).forEach((stage) => {
      const output = (stage.outputs || []).find((item) => sameId(item.id, outputId));
      if (output) output.attachments = appendAttachment(output.attachments, attachment);
    });
  });
}
const stopAttachmentUploadSync = attachmentUploadQueue.subscribe((event) => {
  if (event.entityType === "task") mergeTaskAttachment(event.entityId, event.attachment);
  if (event.entityType === "stageOutput") mergeOutputAttachment(event.entityId, event.attachment);
});
onBeforeUnmount(stopAttachmentUploadSync);
const {
  defaults,
  loadMetadata,
  loadProjectTemplateSummaries,
  metadataError,
  metadataLoading,
  templateSummaries,
  templateSummariesError,
  templateSummariesLoading,
  options,
  workflows} = useDevManagementReferenceData();
const priorityOptions = options.priorityOptions;
const projectSortOptions = [
  { value: "deadline", label: "截止日期" },
  { value: "priority", label: "优先级" },
];
const projectGroupingOptions = [
  { value: "owner-month", label: "负责人 → 月份" },
  { value: "month-owner", label: "月份 → 负责人" },
];
const riskOptions = options.riskOptions;
const taskStatusOptions = options.taskStatusOptions;
const taskStatusSelectOptions = computed(() => taskStatusOptions.slice(1).map((status) => ({
  value: status,
  label: taskStatusLabel(status),
  highlightedSurface: taskStatusHighlightedSurface(status),
  disabled: completed(status) && status !== taskWorkflow.completedStatus,
})));
const taskRiskSelectOptions = computed(() => riskOptions.slice(1).map((risk) => ({
  value: risk,
  label: risk,
  highlightedSurface: taskRiskHighlightedSurface(risk),
})));
const projectWorkflow = workflows.project;
const projectStageWorkflow = workflows.projectStage;
const requirementWorkflow = workflows.requirement;
const taskWorkflow = workflows.task;
function completed(task) { return isTaskCompleted(task, taskWorkflow); }
const {
  catalogProducts,
  employees,
  employeeLoaded,
  employeeLoading,
  employeeError,
  employeeOptionsFor,
  employeeSelectValue,
  employeeSelection,
  loadDirectories,
  loadEmployees,
  loadProductCatalog,
  productLoaded} = useDevManagementDirectories({ purpose: "assignment" });
const detailOnly = Boolean(props.detailOnly);
const listState = reactive(scheduleResourceState());
const loading = computed(() => listState.loading && !listState.loaded);
const initialLoading = computed(() => !detailOnly && loading.value);
const refreshing = computed(() => listState.loading && listState.loaded);
const projectDetailRecord = ref(null);
const directoryLoadError = ref("");
const directoryLoading = ref(false);
const saving = ref(false);
const detailLoading = ref(false);
const detailLoadError = ref("");
const advanceConfirmOpen = ref(false);
const autoScheduleConfirmOpen = ref(false);
const deleteConfirmOpen = ref(false);
const unlinkRequirementConfirmOpen = ref(false);
const unlinkSoftwareDefectConfirmOpen = ref(false);
const participantPickerOpen = ref(false);
const participantPickerLoading = ref(false);
const participantDirectoryReady = ref(false);
const participantDirectoryError = ref("");
const participantEmployees = ref([]);
const participantSearch = ref("");
const participantOrgRevision = ref(0);
const selectedParticipantUserIds = ref([]);

const typeView = ref("");
const projectSortMode = ref("deadline");
const projectGroupingMode = ref("owner-month");
const desktopProjectProgress = ref([
  PROJECT_PROGRESS_FILTERS.NORMAL,
  PROJECT_PROGRESS_FILTERS.RISK,
  PROJECT_PROGRESS_FILTERS.PAUSED,
]);
const filters = reactive({
  search: "",
  templateLifecycle: PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL,
});
const selectedProjectId = ref("");
const cardEditOpen = ref(false);
const cardEditDialogRef = ref(null);
const cardEditError = ref("");
const cardEditSnapshot = ref("");
const cardEditDraft = reactive({
  kind: "",
  projectId: "",
  start: "",
  due: "",
});
const projectCardRiskDialogOpen = ref(false);
const projectCardRiskDialogRef = ref(null);
const projectCardRiskProjectId = ref("");
const projectCardRiskDraft = ref("");
const projectCardRiskInitialValue = ref("");
const projectCardRiskError = ref("");
const rescheduleOpen = ref(false);
const rescheduleDialogRef = ref(null);
const rescheduleProjectId = ref("");
const rescheduleError = ref("");
const rescheduleErrorField = ref("");
const rescheduleStatus = ref("");
const rescheduleSnapshot = ref("");
const rescheduleDraft = reactive({
  reason: "",
  due: "",
  applicantUserId: "",
  applicantName: "",
  reviewerUserId: "",
  ccUserIds: [],
});
const projectRequirementsDialogOpen = ref(false);
const projectRequirementsDialogProject = ref(null);
const projectRequirementsDialogRef = ref(null);
const weeklyReportDialogRef = ref(null);
const weeklyReportPanelRef = ref(null);
const weeklyReportDialogOpen = ref(false);
const weeklyReportProject = ref(null);
const weeklyReportOpenHistory = ref(false);
const weeklyReportClock = ref(Date.now());
const projectCommentRef = ref(null);
const projectComment = ref(null);
const projectCommentSource = computed(() => projectComment.value ? createProjectCommentSource(projectComment.value.id) : null);
let commentReturnFocus = null;
function projectCommentCountLabel(summary) {
  if (summary?.unacknowledgedCount != null) return `${summary.unacknowledgedCount} 条未标记已知晓`;
  return summary ? `共 ${summary.count} 条` : "数量暂不可用";
}
function updateProjectComment(projectId, summary, fromRefresh = false) {
  if (!fromRefresh) weeklyReportReadGeneration += 1;
  for (const project of projectSnapshots()) if (sameId(project.id, projectId)) project.commentSummary = summary;
  if (sameId(projectComment.value?.id, projectId)) projectComment.value = { ...projectComment.value, summary };
}
function closeProjectComment() {
  projectComment.value = null;
  void nextTick(() => { if (commentReturnFocus?.isConnected) commentReturnFocus.focus({ preventScroll: true }); });
}
function openProjectComment(project, event) {
  const anchor = event.currentTarget;
  if (requestLeave(() => openProjectComment(project, { currentTarget: anchor }))) return;
  commentReturnFocus = anchor;
  projectComment.value = { id: project.id, name: project.name, anchor, summary: project.commentSummary };
}
let weeklyReportTimer = null;
let weeklyReportReadGeneration = 0;
let weeklyReportRefreshAt = 0;
function weeklyState(project) { return weeklyReportState(project?.weeklyReport, weeklyReportClock.value); }
function updateWeeklyReport({ projectId, current }, fromRefresh = false) {
  if (!fromRefresh) weeklyReportReadGeneration += 1;
  for (const project of projectSnapshots()) if (sameId(project.id, projectId)) project.weeklyReport = current;
  if (sameId(weeklyReportProject.value?.id, projectId)) weeklyReportProject.value.weeklyReport = current;
  if (current) weeklyReportRefreshAt = Math.min(weeklyReportRefreshAt || Infinity, nextWeeklySyncAt(current));
}
function weeklyReportCanEdit(project) { return project?.weeklyReport?.canEdit ?? projectCardCanEditContent(project); }
function openWeeklyReport(project, { history = false } = {}) {
  const reopen = () => openWeeklyReport(project, { history });
  if (projectCommentRef.value?.requestLeave(reopen)) return;
  if (weeklyReportPanelRef.value?.requestLeave(reopen)) return;
  if (weeklyReportDialogRef.value?.requestLeave(reopen)) return;
  weeklyReportProject.value = project;
  weeklyReportOpenHistory.value = history;
  weeklyReportDialogOpen.value = true;
}
function restoreWeeklyReportFocus(projectId) {
  projectBoardRef.value?.querySelector(
    `[data-ai-action="project.weekly-report.open"][data-project-id="${CSS.escape(String(projectId))}"]`,
  )?.focus({ preventScroll: true });
}
async function refreshWeeklyReportStatuses() {
  if (disposed || !props.active || detailOnly || document.visibilityState === "hidden") return;
  const token = ++weeklyReportReadGeneration;
  const identity = taskCreateIdentity.value;
  try {
    const cards = await listProjectCards();
    if (token !== weeklyReportReadGeneration || disposed || !props.active || identity !== taskCreateIdentity.value) return;
    cards.forEach(project => {
      updateWeeklyReport({ projectId: project.id, current: project.weeklyReport }, true);
      updateProjectComment(project.id, project.commentSummary, true);
    });
    if (projectComment.value && !cards.some(project => sameId(project.id, projectComment.value.id))) closeProjectComment();
  } catch {
    if (token === weeklyReportReadGeneration && identity === taskCreateIdentity.value) {
      projectSnapshots().forEach(project => { project.weeklyReport = null; });
    }
  }
}
function tickWeeklyReports() {
  weeklyReportClock.value = Date.now();
  if (!props.active || document.visibilityState === "hidden") return;
  if (weeklyReportClock.value >= weeklyReportRefreshAt) {
    weeklyReportRefreshAt = weeklyReportClock.value + 60_000;
    void refreshWeeklyReportStatuses();
  }
}
function resumeWeeklyReports() { weeklyReportRefreshAt = 0; tickWeeklyReports(); }

watch(selectedProjectId, (projectId) => {
  if (projectRequirementsDialogOpen.value
    && String(projectId || "") !== String(projectRequirementsDialogProject.value?.id || "")) {
    projectRequirementsDialogOpen.value = false;
  }
});
const projectBoardRef = ref(null);
const projectDrawerOpen = ref(false);
const projectDetailTab = ref("tasks");

const projectProgressOptions = computed(() => PROJECT_PROGRESS_FILTER_OPTIONS);
const projectProgressFilter = computed({
  get: () => desktopProjectProgress.value,
  set: (value) => {
    desktopProjectProgress.value = Array.isArray(value) ? [...new Set(value)].filter((selected) => (
      selected !== PROJECT_PROGRESS_FILTERS.ALL
      && PROJECT_PROGRESS_FILTER_OPTIONS.some((option) => option.value === selected)
    )) : [];
  },
});

const attributeSections = computed(() => projectAttributeSections());
const attributeHeadingId = `pd-project-attributes-${useId()}`;
const projectProductsPickerRef = ref(null);

const projectDetailScrollRef = ref(null);
const progressScrollRef = ref(null);
const progressTimelineRef = ref(null);
const progressTimelinePadding = reactive({ before: 0, after: 0 });
const selectedStageIndex = ref(0);
const rollbackOpen = ref(false);
const rollbackBarId = `pd-rollback-bar-${useId()}`;
const rollbackStageIndex = ref(0);
const rollbackReason = ref("");
const taskCreateOpen = ref(false);
const taskCreateContext = ref(null);
const taskCreateDialogRef = ref(null);
const taskCreateIdentity = computed(() => loginSessionIdentityKey(props.session));
watch(taskCreateIdentity, () => {
  cardEditSaveRequestId += 1;
  projectCardRiskSaveRequestId += 1;
  if (cardEditOpen.value) closeProjectCardEditor({ force: true });
  if (projectCardRiskDialogOpen.value) closeProjectCardRiskDialog({ force: true });
  if (rescheduleOpen.value) closeProjectReschedule({ force: true });
  if (draftExitTarget.value === "reschedule") {
    draftExitTarget.value = "";
    pendingDraftLeaveAction = null;
  }
}, { flush: "sync" });
const draggedProjectTask = ref(null);
const projectTaskDropTarget = ref(null);
const draggedProjectTaskGroup = ref(null);
const projectTaskGroupDropTarget = ref(null);
const projectTaskOrderAnnouncement = ref("");
const newProjectOpen = ref(false);
const stageContentTab = ref("tasks");
const taskModalOpen = ref(false);
const taskModalMode = ref("detail");
const selectedTask = ref(null);
const progressLogOpen = ref(false);
const outputOpen = ref(false);
const outputEditing = ref(null);
const outputLinkOpen = ref(false);
const outputLinkEditing = ref(null);
const outputLinkTarget = ref(null);
const outputLinkUrlInput = ref(null);
const requirementPickerOpen = ref(false);
const requirementPickerMode = ref("linked");
const requirementPickerLoading = ref(false);
const requirementPickerError = ref("");
const requirementPickerItems = ref([]);
const requirementSearchInput = ref(null);
const requirementSearch = ref("");
const initialRequirementIds = ref([]);
const selectedRequirementIds = ref([]);
const softwareDefectPickerOpen = ref(false);
const softwareDefectPickerMode = ref("linked");
const softwareDefectPickerLoading = ref(false);
const softwareDefectPickerError = ref("");
const softwareDefectPickerItems = ref([]);
const softwareDefectSearchInput = ref(null);
const softwareDefectSearch = ref("");
const initialSoftwareDefectIds = ref([]);
const selectedSoftwareDefectIds = ref([]);
const taskDraft = reactive({ name: "", detail: "", progress: "" });
const taskDetailEditorRef = ref(null);
const taskTitleInputRef = ref(null);
const taskDetailCloseButtonRef = ref(null);
const taskDetailError = ref("");
const progressLogDraft = reactive({ title: "", content: "" });
const outputDraft = reactive({ outputKey: "", name: "", resultText: "", isRequired: true });
const outputLinkDraft = reactive({ name: "", url: "" });
const taskDraftSnapshot = ref("");
const progressLogSnapshot = ref("");
const outputDraftSnapshot = ref("");
const outputLinkDraftSnapshot = ref("");
const participantSnapshot = ref("");
const draftExitTarget = ref("");
const projectCreateDialogRef = ref(null);
const collapsedProjectGroups = reactive({});
watch(projectGroupingMode, () => {
  for (const key of Object.keys(collapsedProjectGroups)) delete collapsedProjectGroups[key];
}, { flush: "sync" });
let projectListLoaded = false;
let disposed = false;
let projectWriteRevision = 0;
const projectDetailRequests = new Map();
let requirementPickerRequestId = 0;
let requirementPickerTrigger = null;
let cardEditTrigger = null;
let cardEditSaveRequestId = 0;
let cardEditFocusRequestId = 0;
let projectCardRiskSaveRequestId = 0;
let projectCardRiskDialogTrigger = null;
let projectCardRiskDialogFocusRequestId = 0;
let projectCardRiskDialogFocusProjectId = "";
let rescheduleTrigger = null;
let rescheduleFocusRequestId = 0;
let rescheduleFocusProjectId = "";
let softwareDefectPickerRequestId = 0;
let softwareDefectPickerTrigger = null;
let pendingDraftLeaveAction = null;
let taskDialogTrigger = null;
let taskTitlePointerType = "";
let taskDetailPointerType = "";
let taskProgressPointerType = "";
let taskOpenRequestId = 0;
let projectOpenRequestId = 0;
let projectProgressScrollRequestId = 0;
let taskEditorComposing = false;
let progressDialogTrigger = null;
let outputDialogTrigger = null;
let outputLinkDialogTrigger = null;
let participantDialogTrigger = null;

const selectedProject = computed(() => sameId(projectDetailRecord.value?.id, selectedProjectId.value)
  ? projectDetailRecord.value
  : state.value.projects.find((project) => sameId(project.id, selectedProjectId.value)));
const cardEditProject = computed(() => state.value.projects.find((project) => sameId(project.id, cardEditDraft.projectId)) || null);
const projectCardRiskProject = computed(() => state.value.projects.find(
  (project) => sameId(project.id, projectCardRiskProjectId.value),
) || null);
const projectCardRiskOptions = computed(() => [
  { value: defaults.project.risk || "正常", label: "正常", tone: "normal" },
  { value: projectWorkflow.alertRisk || "风险", label: "风险", tone: "warn" },
].filter((option, index, options) => options.findIndex((item) => item.value === option.value) === index));
const projectCardRiskChanged = computed(() => projectCardRiskDialogOpen.value
  && projectCardRiskDraft.value !== projectCardRiskInitialValue.value);
const cardEditDirty = computed(() => cardEditOpen.value
  && Boolean(cardEditSnapshot.value)
  && JSON.stringify({
    start: cardEditDraft.start,
    due: cardEditDraft.due,
  }) !== cardEditSnapshot.value);
const rescheduleProject = computed(() => state.value.projects.find(
  (project) => sameId(project.id, rescheduleProjectId.value),
) || null);
const rescheduleDirty = computed(() => rescheduleOpen.value
  && Boolean(rescheduleSnapshot.value)
  && JSON.stringify(rescheduleDraft) !== rescheduleSnapshot.value);
const reschedulePersonOptions = computed(() => employees.value
  .filter((employee) => !employee.isExternal)
  .map((employee) => ({
    value: employee.userId,
    label: employee.name,
    keywords: [employee.userId, employee.pinyin, employee.pinyinInitials, employee.departmentText].filter(Boolean).join(" "),
    directorySearch: {
      names: [employee.name, employee.departmentText],
      ids: [employee.userId],
      pinyin: [employee.pinyin],
      pinyinInitials: [employee.pinyinInitials],
    },
  })));
const rescheduleDateError = computed(() => {
  if (!rescheduleDraft.due) return "请填写新的项目截止日期。";
  if (rescheduleDraft.due < projectMonthDay.value) return "新的截止日期不能早于今天。";
  if (rescheduleProject.value?.due && rescheduleDraft.due <= rescheduleProject.value.due) {
    return "新的截止日期必须晚于当前项目截止日期。";
  }
  return "";
});
const rescheduleApplicantDisplay = computed(() => (
  rescheduleDraft.applicantName || rescheduleDraft.applicantUserId || "未识别当前申请人"
));
const cardEditCanEditContent = computed(() => projectCardCanEditContent(cardEditProject.value));
const cardEditProjectDateError = computed(() => (
  cardEditDraft.start && cardEditDraft.due && cardEditDraft.due <= cardEditDraft.start
    ? "正式上市日期必须晚于项目开始日期。"
    : ""
));
const cardEditProjectDatesValid = computed(() => !cardEditProjectDateError.value);
const stageDueRange = computed(() => projectStageDueRange(selectedProject.value?.start, selectedProject.value?.due));
const canManageProjects = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.PROJECT_EDIT));
const canManageSelectedProject = computed(() => (
  canManageProjects.value || selectedProject.value?.access?.canManage === true
));
const templateSyncOpen = ref(false);
const templateSyncRef = ref(null);
let participantDirectoryGeneration = 0;
const canViewTemplates = computed(() => hasAppCapability(props.session, APP_CAPABILITIES.TEMPLATE_VIEW));
const canEditSelectedProjectContent = computed(() => (
  canManageProjects.value || Boolean(
    selectedProject.value?.access?.canEditContent ?? selectedProject.value?.access?.canEdit,
  )
));
const canManageSelectedLifecycle = computed(() => (
  canManageProjects.value || Boolean(selectedProject.value?.access?.canManageLifecycle)
));
const canDeleteSelectedProject = computed(() => (
  canManageProjects.value || Boolean(selectedProject.value?.access?.canDelete)
));
const canManageSelectedParticipants = computed(() => (
  Boolean(selectedProject.value?.access?.canManageParticipants)
  || hasAppCapability(props.session, APP_CAPABILITIES.PROJECT_PARTICIPANT_MANAGE)
));
const projectWorkflowReady = computed(() => Boolean(
  projectWorkflow.pausedStatus
  && projectStageWorkflow.pendingStatus
  && taskWorkflow.completedStatus
));
const projectLocked = computed(() => (
  detailLoading.value || Boolean(detailLoadError.value) || isProjectSummary(selectedProject.value)
  || !projectWorkflowReady.value || !canEditSelectedProjectContent.value
));
const projectManagementLocked = computed(() => (
  projectLocked.value || !canManageSelectedProject.value
));
const projectLifecycleLocked = computed(() => (
  detailLoading.value || Boolean(detailLoadError.value) || isProjectSummary(selectedProject.value)
  || !projectWorkflowReady.value || !canManageSelectedLifecycle.value
));
const isLastProjectStage = computed(() => {
  const project = selectedProject.value;
  const rows = projectStageRows(project);
  return rows.length > 0 && project?.stageIndex === rows.length - 1;
});
const projectAdvanceLabel = computed(() => isLastProjectStage.value ? "完成项目" : "推进节点");
const advanceConfirmMessage = computed(() => {
  const project = selectedProject.value;
  if (!project) return "";
  const rows = projectStageRows(project);
  const currentStage = rows[project.stageIndex]?.name || "当前节点";
  if (isLastProjectStage.value) return `确认完成项目“${project.name}”的最后节点“${currentStage}”，并将项目设为“已完成”？`;
  const nextStage = rows[project.stageIndex + 1]?.name || "完成项目";
  return `确认将项目“${project.name}”从“${currentStage}”推进到“${nextStage}”？`;
});
const deleteConfirmMessage = computed(() => (
  `确认删除项目“${selectedProject.value?.name || "当前项目"}”？删除后项目及其关联数据将不再出现在项目列表中。`
));
const removedRequirementIds = computed(() => initialRequirementIds.value.filter(
  (id) => !selectedRequirementIds.value.some((selectedId) => sameId(selectedId, id)),
));
const addedRequirementIds = computed(() => selectedRequirementIds.value.filter(
  (id) => !initialRequirementIds.value.some((initialId) => sameId(initialId, id)),
));
const requirementLinksChanged = computed(() => (
  removedRequirementIds.value.length > 0 || addedRequirementIds.value.length > 0
));
const requirementLinkChangeSummary = computed(() => {
  if (!requirementLinksChanged.value) return `已关联：${initialRequirementIds.value.length} 条`;
  return `待新增 ${addedRequirementIds.value.length} 条，待取消 ${removedRequirementIds.value.length} 条`;
});
const unlinkRequirementMessage = computed(() => (
  `确认取消项目“${selectedProject.value?.name || "当前项目"}”与所选 ${removedRequirementIds.value.length} 条硬件需求的关联吗？`
));
const removedSoftwareDefectIds = computed(() => initialSoftwareDefectIds.value.filter(
  (id) => !selectedSoftwareDefectIds.value.some((selectedId) => sameId(selectedId, id)),
));
const addedSoftwareDefectIds = computed(() => selectedSoftwareDefectIds.value.filter(
  (id) => !initialSoftwareDefectIds.value.some((initialId) => sameId(initialId, id)),
));
const softwareDefectLinksChanged = computed(() => (
  removedSoftwareDefectIds.value.length > 0 || addedSoftwareDefectIds.value.length > 0
));
const softwareDefectLinkChangeSummary = computed(() => {
  if (!softwareDefectLinksChanged.value) return `已关联：${initialSoftwareDefectIds.value.length} 条`;
  return `待新增 ${addedSoftwareDefectIds.value.length} 条，待取消 ${removedSoftwareDefectIds.value.length} 条`;
});
const unlinkSoftwareDefectMessage = computed(() => (
  `确认取消项目“${selectedProject.value?.name || "当前项目"}”与所选 ${removedSoftwareDefectIds.value.length} 条软件需求的关联吗？`
));
const selectedStage = computed(() => {
  const project = selectedProject.value;
  if (!project) return null;
  const rows = projectStageRows(project);
  const index = Math.min(Math.max(Number(selectedStageIndex.value) || 0, 0), Math.max(rows.length - 1, 0));
  return rows[index] || null;
});
const rollbackStageOptions = computed(() => {
  const project = selectedProject.value;
  if (!project) return [];
  return projectStageRows(project)
    .slice(0, project.stageIndex)
    .map((stage, index) => ({
      value: String(index),
      label: `${String(index + 1).padStart(2, "0")} ${stage.name}`,
    }));
});
const currentStageTasks = computed(() => {
  const project = selectedProject.value;
  if (!project) return [];
  return projectStageTaskRows(project, selectedStageIndex.value);
});
const currentStageTaskGroups = computed(() => projectTaskGroups(currentStageTasks.value, selectedStage.value?.taskGroups || [], taskWorkflow));
// Keep the API layout unchanged; only the table places ungrouped tasks last.
const displayedStageTaskGroups = computed(() => [
  ...currentStageTaskGroups.value.filter(group => group.id != null),
  ...currentStageTaskGroups.value.filter(group => group.id == null),
]);
const hasCustomTaskGroups = computed(() => Boolean(selectedStage.value?.taskGroups?.length));
const collapsedTaskGroups = ref(new Set());
const taskGroupForm = reactive({ open: false, id: null, name: "", initial: "", error: "" });
const taskGroupMoveDialog = reactive({ open: false, groupId: null });
const taskGroupMoveSearch = ref("");
const taskGroupMoveSelection = ref([]);
const taskGroupMoveError = ref("");
const taskGroupMoveDialogRef = ref(null);
const taskGroupMoveSearchRef = ref(null);
const taskGroupMoveTitleId = `pd-task-group-move-${useId()}`;
const taskGroupDelete = ref(null);
const taskGroupFormRef = ref(null);
const taskGroupNameRef = ref(null);
const taskLayoutError = ref("");
const taskLayoutBusy = ref(false);
let taskGroupTrigger = null;
let taskGroupMoveTrigger = null;
const taskGroupDirty = computed(() => taskGroupForm.open && taskGroupForm.name !== taskGroupForm.initial);
const taskGroupMoveTarget = computed(() => currentStageTaskGroups.value
  .find(group => String(group.id ?? "") === String(taskGroupMoveDialog.groupId ?? "")) || null);
const taskGroupMoveRows = computed(() => currentStageTaskGroups.value.flatMap(group => group.tasks.map(task => ({
  task,
  groupName: group.name,
  inTarget: String(group.id ?? "") === String(taskGroupMoveDialog.groupId ?? ""),
}))));
const taskGroupMoveOptions = computed(() => {
  const query = taskGroupMoveSearch.value.trim().toLocaleLowerCase();
  return taskGroupMoveRows.value.filter(({ task, groupName }) => {
    if (!query) return true;
    return [task.name, task.taskNo, task.id, groupName, taskDetailSummary(task).fullText, taskProgressSummary(task).fullText,
      businessPersonName(task.assigneeUserId, task.owner), task.due, formatDate(task.due),
      taskStatusLabel(task.status || defaults.task.status), task.fixed ? "固定 必做" : ""]
      .some(value => String(value ?? "").toLocaleLowerCase().includes(query));
  });
});
const taskGroupMoveValidSelection = computed(() => {
  const taskIds = new Set(currentStageTasks.value.map(task => String(task.id)));
  const targetIds = new Set((taskGroupMoveTarget.value?.tasks || []).map(task => String(task.id)));
  return taskGroupMoveSelection.value.filter(id => taskIds.has(String(id)) && !targetIds.has(String(id)));
});
watch(taskCreateIdentity, () => {
  taskGroupForm.open = false;
  closeTaskGroupMoveDialog({ restoreFocus: false });
  taskGroupDelete.value = null;
  taskLayoutError.value = "";
  collapsedTaskGroups.value = new Set();
  clearProjectTaskDrag();
  if (draftExitTarget.value === "taskGroup") {
    draftExitTarget.value = "";
    pendingDraftLeaveAction = null;
  }
}, { flush: "sync" });
watch(() => [selectedProject.value?.id, selectedStage.value?.id], () => {
  closeTaskGroupMoveDialog({ restoreFocus: false });
  taskLayoutError.value = "";
  clearProjectTaskDrag();
});
watch(() => props.active, active => {
  clearProjectTaskDrag();
  if (!active) closeTaskGroupMoveDialog({ restoreFocus: false });
});
const currentStageOutputs = computed(() => stageOutputRows(selectedProject.value, selectedStageIndex.value));
const allStageOutputsCount = computed(() => {
  const project = selectedProject.value;
  if (!project) return 0;
  return projectStageRows(project).reduce(
    (total, _stage, index) => total + stageOutputRows(project, index).length,
    0,
  );
});
const projectOwnerOptions = computed(() => employeeOptionsFor(
  selectedProject.value?.ownerUserId,
  selectedProject.value?.owner,
));
const projectProgressRecords = computed(() => buildProjectProgressRecords(selectedProject.value, {
  completedStatuses: projectWorkflow.completedStatuses || [],
}));
const latestProjectProgressStageId = computed(() => (
  latestProjectProgressStage(projectProgressRecords.value)?.id || ""
));
const progressTimelineStyle = computed(() => ({
  "--pd-progress-center-padding-before": `${progressTimelinePadding.before}px`,
  "--pd-progress-center-padding-after": `${progressTimelinePadding.after}px`,
}));
const requirementPickerTitle = computed(() => requirementPickerMode.value === "add" ? "关联其他硬件需求" : "管理关联硬件需求");
const softwareDefectPickerTitle = computed(() => softwareDefectPickerMode.value === "add" ? "关联其他软件需求" : "管理关联软件需求");

function requirementPickerItemsInScope(items, linkedIds, mode) {
  if (mode === "all") return items;
  const linked = new Set(linkedIds.map(String));
  return items.filter((item) => linked.has(String(item.id)) === (mode === "linked"));
}

function handleRequirementPickerKeydown(event, requestClose) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    requestClose();
  } else if (event.key === "Tab") {
    event.stopPropagation();
    const dialog = event.currentTarget;
    const controls = [...dialog.querySelectorAll('button:not([disabled]), input:not([disabled])')];
    const first = controls[0];
    const last = controls.at(-1);
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }
}

const filteredRequirementPickerItems = computed(() => {
  return requirementPickerItemsInScope(requirementPickerItems.value, initialRequirementIds.value, requirementPickerMode.value).filter((item) => projectRequirementMatchesSearch(
    item,
    requirementSearch.value,
    catalogProducts.value,
    [
      ...(isRequirementSelected(item.id) ? requirementRelationLabels(item) : []),
      requirementPickerState(item).label,
    ],
  ));
});
const filteredSoftwareDefectPickerItems = computed(() => {
  const keyword = softwareDefectSearch.value.trim().toLowerCase();
  const items = requirementPickerItemsInScope(softwareDefectPickerItems.value, initialSoftwareDefectIds.value, softwareDefectPickerMode.value);
  if (!keyword) return items;
  return items.filter((item) => [
    item.defectNo,
    item.title,
    item.customer,
    item.defectType,
    item.stage,
    item.customProduct?.name,
    item.customProduct?.abbreviation,
    item.customProduct?.model,
    item.customProduct?.internalCode,
    ...(item.productPath || []).map((entry) => entry?.name),
  ].some((value) => String(value || "").toLowerCase().includes(keyword)));
});
const filteredParticipantEmployees = computed(() => {
  const keyword = participantSearch.value.trim().toLowerCase();
  return participantEmployees.value.filter((employee) => !keyword || [
    employee.name,
    employee.userId,
    employee.pinyinInitials,
    employee.departmentText,
  ].some((value) => String(value || "").toLowerCase().includes(keyword)));
});
const taskDraftDirty = computed(() => taskModalOpen.value
  && dialogDraftSnapshot(taskDraft) !== taskDraftSnapshot.value);
const taskModalEditable = computed(() => (
  !projectLocked.value
  && (taskModalMode.value !== "title" || !selectedTask.value?.fixed)
));
const taskModalText = computed(() => ({
  title: {
    title: "修改任务标题",
    field: "任务标题",
    close: "关闭任务标题编辑",
    save: "保存标题",
    confirmTitle: "保存任务标题修改？",
    confirmMessage: "当前任务标题有未保存的修改。保存后关闭，或不保存并关闭。",
  },
  progress: {
    title: "进展情况",
    field: "进展情况",
    close: "关闭进展情况",
    save: "保存进展",
    confirmTitle: "保存进展修改？",
    confirmMessage: "当前进展有未保存的修改。保存后关闭，或不保存并关闭。",
  },
  detail: {
    title: "任务详情",
    field: "任务详情",
    close: "关闭任务详情",
    save: "保存详情",
    confirmTitle: "保存任务修改？",
    confirmMessage: "当前任务详情有未保存的修改。保存后关闭，或不保存并关闭。",
  },
}[taskModalMode.value]));
const progressLogDirty = computed(() => progressLogOpen.value
  && dialogDraftSnapshot(progressLogDraft) !== progressLogSnapshot.value);
const outputDraftDirty = computed(() => outputOpen.value
  && dialogDraftSnapshot(outputDraft) !== outputDraftSnapshot.value);
const outputLinkDraftDirty = computed(() => outputLinkOpen.value
  && dialogDraftSnapshot(outputLinkDraft) !== outputLinkDraftSnapshot.value);
const participantDirty = computed(() => participantPickerOpen.value
  && dialogDraftSnapshot(sortedDialogIds(selectedParticipantUserIds.value)) !== participantSnapshot.value);
const outputIsCreate = computed(() => !outputEditing.value?.id);
const outputLinkIsCreate = computed(() => !outputLinkEditing.value?.id);
const draftExitIsCreate = computed(() => (
  draftExitTarget.value === "progress"
  || (draftExitTarget.value === "output" && outputIsCreate.value)
  || (draftExitTarget.value === "outputLink" && outputLinkIsCreate.value)
));
const draftExitDiscardOnly = computed(() => draftExitTarget.value === "reschedule");
const draftExitValid = computed(() => ({
  taskGroup: Boolean(taskGroupForm.name.trim()),
  task: true,
  cardEdit: true,
  progress: Boolean(progressLogDraft.title.trim()),
  output: Boolean(outputDraft.name.trim()),
  outputLink: validProjectOutputLink(outputLinkDraft.url),
  participant: participantDirectoryReady.value,
  requirement: requirementLinksChanged.value && !requirementPickerLoading.value,
  softwareDefect: softwareDefectLinksChanged.value && !softwareDefectPickerLoading.value,
}[draftExitTarget.value] ?? true));
const draftExitTitle = computed(() => ({
  taskGroup: "是否放弃修改",
  task: taskModalText.value.confirmTitle,
  cardEdit: "保存项目卡片修改？",
  reschedule: "放弃改期申请草稿？",
  progress: "创建进展日志？",
  output: outputIsCreate.value ? "创建阶段成果？" : "保存阶段成果修改？",
  outputLink: outputLinkIsCreate.value ? "创建成果链接？" : "保存成果链接修改？",
  participant: "保存项目成员修改？",
  requirement: "保存硬件需求关联修改？",
  softwareDefect: "保存软件需求关联修改？",
}[draftExitTarget.value] || "保存修改？"));
const draftExitMessage = computed(() => {
  if (draftExitTarget.value === "taskGroup") return "分组名称尚未保存。保存后关闭，或不保存并关闭。";
  if (draftExitTarget.value === "task") return taskModalText.value.confirmMessage;
  if (draftExitTarget.value === "cardEdit") return "项目卡片中的修改尚未保存。保存后关闭、不保存并关闭，或继续编辑。";
  if (draftExitTarget.value === "reschedule") return "改期申请尚未提交，放弃后填写内容将清空。";
  return draftExitIsCreate.value
    ? "表单中有未提交的内容。可以创建、放弃草稿或继续填写。"
    : "当前内容有未保存的修改。保存后关闭，或不保存并关闭。";
});
const projectTypeOptions = computed(() => templateSummaries.value
  .filter((template) => template.stages?.length).map((template) => template.type));

const projectTypes = computed(() => [...new Set([
  ...projectTypeOptions.value,
  ...state.value.projects.map((project) => project.type),
].filter(Boolean))]);
const projectListTypes = computed(() => buildProjectListTypes(projectTypeOptions.value, state.value.projects));
const projectLifecyclePeriodFilterOptions = computed(() => (
  buildProjectLifecyclePeriodFilterOptions(options.lifecyclePeriodOptions)
));
const projectTypeCounts = computed(() => Object.fromEntries(projectListTypes.value.map((type) => [
  type,
  state.value.projects.filter((project) => (
    project.type === type
    && (projectMatchesListFilters(project, "type"))
  )).length,
])));
function projectMatchesProgressFilter(project, selectedProgress = projectProgressFilter.value) {
  return matchesProjectProgress(project, selectedProgress, projectMonthDay.value, projectWorkflow, projectStageWorkflow);
}
function projectMatchesListFilters(project, omit = "") {
  const keyword = filters.search.trim().toLowerCase();
  return (omit === "type" || project.type === typeView.value)
    && (omit === "period" || matchesProjectLifecyclePeriod(project, filters.templateLifecycle))
    && (omit === "lifecycle" || projectMatchesProgressFilter(project))
    && (!keyword || [
      project.id,
      project.projectNo,
      project.name,
      project.customer,
      project.owner,
      project.type,
      project.priority,
      project.status,
      currentProjectStageName(project),
      ...projectProductSearchValues(project),
    ]
      .some((value) => String(value || "").toLowerCase().includes(keyword)));
}
const filteredProjects = computed(() => state.value.projects.filter(projectMatchesListFilters));
const projectFilterCounts = computed(() => ({
  period: countFacet(state.value.projects, projectMatchesListFilters, project => currentProjectLifecyclePeriod(project), "period"),
  lifecycle: countFacet(state.value.projects, projectMatchesListFilters,
      project => projectProgressFilterValue(project, projectMonthDay.value, projectWorkflow, projectStageWorkflow), "lifecycle"),
}));
const countedProjectPeriodOptions = computed(() => optionsWithCounts(projectLifecyclePeriodFilterOptions.value, listState.loaded ? projectFilterCounts.value.period : null, ""));
const countedProjectLifecycleOptions = computed(() => optionsWithCounts(projectProgressOptions.value, listState.loaded ? projectFilterCounts.value.lifecycle : null, PROJECT_PROGRESS_FILTERS.ALL));
const projectFilterCountProps = computed(() => ({ showCounts: true, countUnit: "个项目", resultCount: listState.loaded ? filteredProjects.value.length : null, countsLoading: listState.loading, countsError: Boolean(listState.error) }));

function requirementRelationLabels(relation) {
  return [relation?.isConversion ? "正式承接" : "人工关联"];
}

function requirementPriorityCardClass(priority) {
  const value = String(priority || "").trim().toLowerCase();
  return ["p0", "p1", "p2", "p3"].includes(value) ? `priority-${value}` : "priority-unset";
}

function requirementPickerState(requirement) {
  if (requirement?.historical) return { label: "历史关联，可取消；取消后不能重新添加", tone: "historical" };
  if (isRequirementSelected(requirement?.id)) return { label: "已选择关联", tone: "selected" };
  return { label: "可手动关联", tone: "available" };
}

function productPathText(item) {
  const customPath = (item?.productPath || []).map((entry) => entry?.name).filter(Boolean);
  return (customPath.length
    ? customPath
    : [item?.productDomain, item?.productCategoryA, item?.productCategoryB, item?.product].filter(Boolean)
  ).join(" / ");
}

const projectMonthDay = ref(projectGroupingDay());
const projectGroups = computed(() => {
  return groupProjectHierarchy(filteredProjects.value, {
    today: projectMonthDay.value,
    priorityRank,
    sortBy: projectSortMode.value,
    groupingMode: projectGroupingMode.value,
  });
});
const projectMonthClock = createProjectMonthClock({
  isActive: () => props.active,
  onDayChange: (day) => { projectMonthDay.value = day; },
});
watch(() => [props.active, true], () => projectMonthClock.sync(), { flush: "sync" });

function findProjectGroup(groups, matches) {
  for (const group of groups) {
    if (matches(group)) return group;
    const nested = findProjectGroup(group.children || [], matches);
    if (nested) return nested;
  }
  return null;
}

function restoreProjectListFocus(projectId, fallbackCollapseKey = "") {
  if (disposed || !props.active || projectDrawerOpen.value || document.activeElement !== document.body) return;
  const root = projectBoardRef.value;
  const card = [...(root?.querySelectorAll('[data-ai-action="project.detail.open"]') || [])]
    .find((element) => sameId(element.dataset.projectId, projectId));
  const projectGroup = findProjectGroup(projectGroups.value, (group) => (
    group.projects.some((project) => sameId(project.id, projectId))
  ));
  const fallbackGroup = findProjectGroup(projectGroups.value, (group) => (
    group.collapseKey === fallbackCollapseKey
  ));
  const group = projectGroup || fallbackGroup || projectGroups.value[0];
  const groupElement = [...(root?.querySelectorAll("[data-project-group-collapse-key]") || [])]
    .find((element) => element.dataset.projectGroupCollapseKey === group?.collapseKey);
  const header = groupElement?.matches(".pd-project-month-head")
    ? groupElement
    : groupElement?.querySelector(".pd-project-month-head");
  (card || header || root?.querySelector('[aria-label="搜索项目"]'))?.focus({ preventScroll: true });
}

watch(projectGroups, async () => {
  const focused = document.activeElement;
  if (!projectBoardRef.value?.contains(focused)) return;
  const projectId = focused?.dataset?.projectId;
  const groupElement = focused?.closest?.("[data-project-group-collapse-key]");
  const collapseKey = groupElement?.dataset.projectGroupCollapseKey || "";
  if (!projectId && !collapseKey) return;
  await nextTick();
  if (!focused.isConnected) restoreProjectListFocus(projectId, collapseKey);
});



function sameId(left, right) {
  return left !== undefined && left !== null && right !== undefined && right !== null
    && String(left) === String(right);
}

function normalizeRequirementId(value) {
  if (value === undefined || value === null || String(value).trim() === "") return null;
  const text = String(value).trim();
  return /^\d+$/.test(text) ? Number(text) : value;
}

function isRequirementSelected(value) {
  const requirementId = normalizeRequirementId(value);
  return selectedRequirementIds.value.some((id) => sameId(id, requirementId));
}

function isSoftwareDefectSelected(value) {
  const defectId = normalizeRequirementId(value);
  return selectedSoftwareDefectIds.value.some((id) => sameId(id, defectId));
}

const taskDetailPreviewCache = new WeakMap();
function taskDetailSummary(task) {
  if (!task || typeof task !== "object") return taskDetailPreview("");
  const source = String(task.detail || "");
  const cached = taskDetailPreviewCache.get(task);
  if (cached?.source === source) return cached.preview;
  const preview = taskDetailPreview(source);
  taskDetailPreviewCache.set(task, { source, preview });
  return preview;
}
function taskAttachmentCount(task) { return Array.isArray(task?.attachments) ? task.attachments.length : 0; }
function taskDetailActionLabel(task) {
  const action = projectLocked.value ? "查看" : "编辑";
  const attachmentCount = taskAttachmentCount(task);
  return `${action}任务详情：${task?.name || task?.taskNo || "未命名任务"}；${taskDetailSummary(task).fullText}${attachmentCount ? `；${attachmentCount} 个附件` : ""}`;
}
function taskDetailActionTitle(task) {
  const action = projectLocked.value ? "查看" : "编辑";
  const attachmentCount = taskAttachmentCount(task);
  return `${taskDetailSummary(task).fullText}${attachmentCount ? ` · ${attachmentCount} 个附件` : ""}；鼠标双击${action}`;
}
const taskProgressPreviewCache = new WeakMap();
function taskProgressSource(task) { return task?.progressText ?? task?.progressHtml ?? ""; }
function taskProgressSummary(task) {
  if (!task || typeof task !== "object") return taskProgressPreview("");
  const source = String(taskProgressSource(task));
  const cached = taskProgressPreviewCache.get(task);
  if (cached?.source === source) return cached.preview;
  const preview = taskProgressPreview(source);
  taskProgressPreviewCache.set(task, { source, preview });
  return preview;
}
function taskProgressActionLabel(task) {
  const action = projectLocked.value ? "查看" : "编辑";
  return `${action}任务进展：${task?.name || task?.taskNo || "未命名任务"}；${taskProgressSummary(task).fullText}`;
}
function taskProgressActionTitle(task) {
  const action = projectLocked.value ? "查看" : "编辑";
  return `${taskProgressSummary(task).fullText}；鼠标双击${action}`;
}

function formatDate(value) { return String(value || "").replace(/-/g, "."); }
function compactTaskDueDate(value) {
  const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (month < 10 || month > 12) return false;
  const date = new Date(year, month - 1, day);
  return date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day;
}
function priorityClass(priority) { return priority ? `pd-priority--${String(priority).toLowerCase()}` : ""; }
function priorityRank(priority) {
  const index = priorityOptions.slice(1).indexOf(priority);
  return index < 0 ? priorityOptions.length : index;
}
function projectSubgroups(group) {
  return group.children?.length ? group.children : [group];
}
function isProjectGroupCollapsed(group) {
  return Boolean(collapsedProjectGroups[group.collapseKey]);
}
function toggleProjectGroup(group) {
  collapsedProjectGroups[group.collapseKey] = !collapsedProjectGroups[group.collapseKey];
}
function projectGroupDescription(group) {
  if (group.axis === "overdue") return `已超过截止日期 · ${group.projectCount} 个项目`;
  return `${group.axis === "month" ? "开发月份" : "负责人"} · ${group.projectCount} 个项目`;
}
function projectGroupButtonLabel(group) {
  const action = isProjectGroupCollapsed(group) ? "展开" : "收起";
  return `${group.label}，${projectGroupDescription(group)}，${action}`;
}
function healthLabel(project) {
  return projectHealthLabel(project, projectMonthDay.value, projectWorkflow, projectStageWorkflow);
}
function healthClass(project) {
  return projectHealthTone(project, projectMonthDay.value, projectWorkflow, projectStageWorkflow);
}
function projectRiskDisplay(project) {
  return projectRiskLevel(project, projectMonthDay.value, projectWorkflow, projectStageWorkflow);
}
function projectCardCanEditContent(project) {
  return canManageProjects.value || Boolean(project?.access?.canEditContent ?? project?.access?.canEdit);
}
function projectCardHealthAction(project) {
  if (!projectCardCanEditContent(project)) return "";
  if (isProjectOverdue(project, projectMonthDay.value)) return "reschedule";
  return ["正常", "风险"].includes(healthLabel(project)) ? "edit-risk" : "";
}
function projectCardHealthActionLabel(project) {
  if (projectCardHealthAction(project) === "reschedule") {
    return `申请调整${project.name}的项目截止日期`;
  }
  return `编辑${project.name}的风险状态，当前为${healthLabel(project)}`;
}
function openProjectCardRiskDialog(project, event) {
  if (!project?.id || projectCardHealthAction(project) !== "edit-risk"
    || saving.value || draftExitTarget.value) return;
  const currentLabel = healthLabel(project);
  const selectedOption = projectCardRiskOptions.value.find((option) => option.label === currentLabel);
  if (projectCardRiskOptions.value.length < 2 || !selectedOption) {
    notify("项目风险配置不可用，请刷新后重试");
    return;
  }
  projectCardRiskDialogTrigger = event?.currentTarget || document.activeElement;
  projectCardRiskDialogFocusProjectId = String(project.id);
  projectCardRiskProjectId.value = project.id;
  projectCardRiskDraft.value = selectedOption.value;
  projectCardRiskInitialValue.value = selectedOption.value;
  projectCardRiskError.value = "";
  projectCardRiskDialogOpen.value = true;
  nextTick(focusProjectCardRiskDialog);
}
function restoreProjectCardRiskDialogFocus() {
  const requestId = ++projectCardRiskDialogFocusRequestId;
  const projectId = projectCardRiskDialogFocusProjectId;
  nextTick(() => {
    if (requestId !== projectCardRiskDialogFocusRequestId || projectCardRiskDialogOpen.value) return;
    if (rescheduleOpen.value) {
      projectCardRiskDialogTrigger = null;
      projectCardRiskDialogFocusProjectId = "";
      return;
    }
    const trigger = projectCardRiskDialogTrigger?.isConnected
      ? projectCardRiskDialogTrigger
      : [...(projectBoardRef.value?.querySelectorAll('[data-ai-action="project.card.risk.open"]') || [])]
        .find((element) => sameId(element.dataset.projectId, projectId));
    if (trigger) trigger.focus({ preventScroll: true });
    else restoreProjectListFocus(projectId);
    projectCardRiskDialogTrigger = null;
    projectCardRiskDialogFocusProjectId = "";
  });
}
function closeProjectCardRiskDialog({ force = false } = {}) {
  if (saving.value && !force) return;
  projectCardRiskDialogOpen.value = false;
  projectCardRiskProjectId.value = "";
  projectCardRiskDraft.value = "";
  projectCardRiskInitialValue.value = "";
  projectCardRiskError.value = "";
}
function requestCloseProjectCardRiskDialog() {
  if (saving.value || draftExitTarget.value) return;
  closeProjectCardRiskDialog();
}
function focusProjectCardRiskDialog() {
  const dialog = projectCardRiskDialogRef.value;
  const target = dialog?.querySelector('input[type="radio"]:checked:not(:disabled)')
    || dialog?.querySelector("button:not([disabled])");
  target?.focus({ preventScroll: true });
}
function handleProjectCardRiskDialogKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    requestCloseProjectCardRiskDialog();
    return;
  }
  if (event.key !== "Tab") return;
  const dialog = projectCardRiskDialogRef.value;
  if (!dialog) return;
  const focusable = [...dialog.querySelectorAll('input[type="radio"]:checked:not([disabled]), button:not([disabled])')];
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable.at(-1);
  if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
    event.preventDefault();
    first.focus();
  }
}
async function saveProjectCardRisk() {
  const project = projectCardRiskProject.value;
  if (!project || !projectCardRiskDialogOpen.value || saving.value || !projectCardRiskChanged.value) return false;
  const selectedOption = projectCardRiskOptions.value.find((option) => option.value === projectCardRiskDraft.value);
  if (!selectedOption) {
    projectCardRiskError.value = "请选择有效的项目风险状态。";
    return false;
  }
  const requestId = ++projectCardRiskSaveRequestId;
  const identity = taskCreateIdentity.value;
  const isCurrent = () => requestId === projectCardRiskSaveRequestId && identity === taskCreateIdentity.value;
  projectCardRiskError.value = "";
  saving.value = true;
  try {
    const completeProject = isProjectSummary(project) ? await getProject(project.id) : project;
    if (!isCurrent()) return;
    if (!projectCardCanEditContent(completeProject)) {
      projectCardRiskError.value = "项目编辑权限已变化，请刷新后重试。";
      return false;
    }
    if (isProjectOverdue(completeProject, projectMonthDay.value)) {
      replaceProject(completeProject, { fromRead: true });
      closeProjectCardRiskDialog({ force: true });
      nextTick(() => openProjectReschedule(completeProject, { currentTarget: projectCardRiskDialogTrigger }));
      return false;
    }
    const extension = {
      ...(completeProject.extension && typeof completeProject.extension === "object" ? completeProject.extension : {}),
      projectRiskOverride: selectedOption.value,
    };
    const saved = await updateProjectContent(project.id, {
      ...completeProject,
      risk: selectedOption.value,
      extension,
    });
    if (!isCurrent()) return false;
    replaceProject(saved);
    notify(`项目风险状态已更新为${selectedOption.label}`);
    closeProjectCardRiskDialog({ force: true });
    return true;
  } catch (error) {
    if (isCurrent()) projectCardRiskError.value = toErrorMessage(error, "项目风险状态保存失败");
    return false;
  } finally {
    saving.value = false;
  }
}
function handleProjectCardHealthAction(project, event) {
  const action = projectCardHealthAction(project);
  if (action === "reschedule") openProjectReschedule(project, event);
  else if (action === "edit-risk") openProjectCardRiskDialog(project, event);
}
function openProjectCardEditor(kind, project, event) {
  if (kind !== "project-dates" || !project?.id || saving.value || draftExitTarget.value) return;
  if (!projectCardCanEditContent(project)) return;
  cardEditSaveRequestId += 1;
  cardEditTrigger = event?.currentTarget || document.activeElement;
  cardEditError.value = "";
  Object.assign(cardEditDraft, {
    kind,
    projectId: project.id,
    start: project.start || "",
    due: project.due || "",
  });
  cardEditSnapshot.value = JSON.stringify({
    start: cardEditDraft.start,
    due: cardEditDraft.due,
  });
  cardEditOpen.value = true;
  nextTick(focusProjectCardEditor);
}
function restoreProjectCardEditorFocus() {
  const requestId = ++cardEditFocusRequestId;
  nextTick(() => {
    if (requestId !== cardEditFocusRequestId || cardEditOpen.value) return;
    const target = cardEditTrigger?.isConnected
      ? cardEditTrigger
      : [...(projectBoardRef.value?.querySelectorAll('[data-ai-action^="project.card.edit-"]') || [])]
        .find((element) => sameId(element.dataset.projectId, cardEditDraft.projectId)
          && element.dataset.aiAction === `project.card.edit-${cardEditDraft.kind}`);
    target?.focus?.({ preventScroll: true });
    cardEditTrigger = null;
  });
}
function closeProjectCardEditor({ force = false } = {}) {
  if (saving.value && !force) return;
  cardEditOpen.value = false;
  cardEditError.value = "";
  cardEditSnapshot.value = "";
}
function requestCloseProjectCardEditor() {
  if (saving.value || draftExitTarget.value) return;
  if (cardEditDirty.value) {
    draftExitTarget.value = "cardEdit";
    return;
  }
  closeProjectCardEditor();
}
function openProjectReschedule(project, event) {
  if (!project?.id || !isProjectOverdue(project, projectMonthDay.value)
    || !projectCardCanEditContent(project) || saving.value || draftExitTarget.value) return;
  rescheduleTrigger = event?.currentTarget || document.activeElement;
  rescheduleFocusProjectId = String(project.id);
  rescheduleProjectId.value = project.id;
  rescheduleError.value = "";
  rescheduleErrorField.value = "";
  rescheduleStatus.value = "";
  Object.assign(rescheduleDraft, {
    reason: "",
    due: "",
    applicantUserId: String(props.session?.userId || ""),
    applicantName: String(props.session?.name || ""),
    reviewerUserId: "",
    ccUserIds: [],
  });
  rescheduleSnapshot.value = JSON.stringify(rescheduleDraft);
  rescheduleOpen.value = true;
  nextTick(focusProjectReschedule);
  void loadEmployees().catch(() => {});
}
function focusProjectReschedule() {
  const dialog = rescheduleDialogRef.value;
  dialog?.querySelector("textarea:not(:disabled)")?.focus({ preventScroll: true });
}
function restoreProjectRescheduleFocus() {
  const requestId = ++rescheduleFocusRequestId;
  const projectId = rescheduleFocusProjectId;
  nextTick(() => {
    if (requestId !== rescheduleFocusRequestId || rescheduleOpen.value) return;
    const trigger = rescheduleTrigger?.isConnected
      ? rescheduleTrigger
      : [...(projectBoardRef.value?.querySelectorAll('[data-ai-action="project.reschedule.open"]') || [])]
        .find((element) => sameId(element.dataset.projectId, projectId));
    if (trigger) trigger.focus({ preventScroll: true });
    else restoreProjectListFocus(projectId);
    rescheduleTrigger = null;
    rescheduleFocusProjectId = "";
  });
}
function closeProjectReschedule({ force = false } = {}) {
  if (saving.value && !force) return;
  rescheduleOpen.value = false;
  rescheduleError.value = "";
  rescheduleErrorField.value = "";
  rescheduleStatus.value = "";
  rescheduleSnapshot.value = "";
  rescheduleProjectId.value = "";
  Object.assign(rescheduleDraft, {
    reason: "", due: "", applicantUserId: "", applicantName: "", reviewerUserId: "", ccUserIds: [],
  });
}
function requestCloseProjectReschedule() {
  if (saving.value || draftExitTarget.value) return;
  if (rescheduleDirty.value) {
    draftExitTarget.value = "reschedule";
    return;
  }
  closeProjectReschedule();
}
function clearProjectRescheduleFeedback(field = "") {
  rescheduleStatus.value = "";
  if (!rescheduleError.value || (field && field !== rescheduleErrorField.value)) return;
  rescheduleError.value = "";
  rescheduleErrorField.value = "";
}
function handleProjectRescheduleKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    requestCloseProjectReschedule();
    return;
  }
  if (event.key !== "Tab") return;
  const dialog = rescheduleDialogRef.value;
  if (!dialog) return;
  const focusable = [...dialog.querySelectorAll(
    'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [role="combobox"]:not([aria-disabled="true"]), [tabindex]:not([tabindex="-1"])',
  )];
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable.at(-1);
  if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
    event.preventDefault();
    first.focus();
  }
}
function submitProjectReschedule() {
  rescheduleError.value = "";
  rescheduleErrorField.value = "";
  rescheduleStatus.value = "";
  if (!rescheduleDraft.reason.trim()) {
    rescheduleErrorField.value = "reason";
    rescheduleError.value = "请填写逾期原因。";
    return;
  }
  if (rescheduleDateError.value) {
    rescheduleErrorField.value = "due";
    rescheduleError.value = rescheduleDateError.value;
    return;
  }
  if (!employeeLoaded.value || employeeLoading.value) {
    rescheduleError.value = employeeError.value || "人员目录尚未加载完成，请稍后重试。";
    return;
  }
  if (!rescheduleDraft.reviewerUserId
    || !reschedulePersonOptions.value.some((option) => option.value === rescheduleDraft.reviewerUserId)) {
    rescheduleErrorField.value = "reviewer";
    rescheduleError.value = "请选择有效的审核人。";
    return;
  }
  rescheduleStatus.value = "后端尚未接入，申请未提交；表单内容仍保留。";
}
function focusProjectCardEditor() {
  const dialog = cardEditDialogRef.value;
  const target = dialog?.querySelector("select:not(:disabled)")
    || dialog?.querySelector(".pd-date-picker-control:not(:disabled)")
    || dialog?.querySelector("button:not([disabled])");
  target?.focus();
}
function handleProjectCardEditorKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    requestCloseProjectCardEditor();
    return;
  }
  if (event.key !== "Tab") return;
  const dialog = cardEditDialogRef.value;
  if (!dialog) return;
  const focusable = [...dialog.querySelectorAll('button:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])')];
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable.at(-1);
  if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
    event.preventDefault();
    first.focus();
  }
}
function projectStageState(project, index) {
  if ((projectWorkflow.completedStatuses || []).includes(project.status) || index < project.stageIndex) return "done";
  if (index === project.stageIndex) return project.status === projectWorkflow.pausedStatus ? "paused current" : "current";
  return "future";
}

function stageProgressStatus(project, index) {
  return projectStageExecutionStatus(project, index, projectWorkflow, projectStageWorkflow);
}
function projectStageRows(project) {
  return Array.isArray(project?.stages) ? project.stages : [];
}
function projectStageMarkerStyle(index, count) {
  const position = count > 1 ? (index / (count - 0.5)) * 100 : 0;
  return { left: `${position}%` };
}
function projectStageConnectorStyle(index, count) {
  const segment = 100 / (count - 0.5);
  return { left: `${index * segment}%`, width: `${segment}%` };
}
function projectStageTrackStyle(count) {
  const stageCount = Math.max(1, Number(count) || 1);
  const dateColumns = stageCount > 1
    ? `repeat(${stageCount - 1}, minmax(0, 1fr)) minmax(0, 0.5fr)`
    : "minmax(0, 1fr)";
  const nameColumns = stageCount > 1
    ? `minmax(0, 0.5fr) ${stageCount > 2 ? `repeat(${stageCount - 2}, minmax(0, 1fr)) ` : ""}minmax(0, 1fr)`
    : "minmax(0, 1fr)";
  return {
    "--pd-project-stage-date-columns": dateColumns,
    "--pd-project-stage-name-columns": nameColumns,
  };
}
function projectCardLayoutStyle(project) {
  const stageCount = projectStageRows(project).length;
  return {
    "--pd-project-gallery-required-width": `${PROJECT_CARD_GALLERY_SLOT_WIDTH}px`,
    "--pd-project-gallery-gap-width": `${stageCount ? PROJECT_CARD_GALLERY_PROGRESS_GAP : 0}px`,
  };
}
function stageIndexOf(project, index = project?.stageIndex || 0) {
  const rows = projectStageRows(project);
  return Math.min(Math.max(Number(index) || 0, 0), Math.max(rows.length - 1, 0));
}
function stageTaskTemplateCount(project, index) {
  return projectStageTaskRows(project, index).filter((task) => task.fixed).length;
}
function taskBelongsToStage(task, stage, stageIndex) {
  if (stage?.id != null && task?.stageId != null) return sameId(task.stageId, stage.id);
  return Number(task?.stageIndex) === Number(stageIndex);
}
function projectStageTaskRows(project, index) {
  if (!project) return [];
  const stageIndex = stageIndexOf(project, index);
  const stage = projectStageRows(project)[stageIndex];
  return sortProjectDetailTasks(
    (project.tasks || []).filter((task) => taskBelongsToStage(task, stage, stageIndex)),
    taskWorkflow,
    true,
  );
}
function stageOutputRows(project, index) {
  if (!project) return [];
  const stageIndex = stageIndexOf(project, index);
  const stage = project.stages?.[stageIndex];
  return Array.isArray(stage?.outputs) ? stage.outputs : [];
}
function outputHasContent(output) {
  return Boolean(output?.submittedAt || output?.links?.length || output?.attachments?.length);
}
function outputStatusText(output) {
  if (output?.submittedAt) return "已提交";
  const counts = [];
  if (output?.links?.length) counts.push(`${output.links.length} 个链接`);
  if (output?.attachments?.length) counts.push(`${output.attachments.length} 个附件`);
  return counts.length ? counts.join(" · ") : "待补充成果";
}
function projectRequirements(project) {
  if (!project) return [];
  return (Array.isArray(project.requirements) ? project.requirements : [])
    .filter((item) => item?.id !== undefined && item?.id !== null);
}
function projectSoftwareDefects(project) {
  if (!project) return [];
  return (Array.isArray(project.softwareDefects) ? project.softwareDefects : [])
    .filter((item) => item?.id !== undefined && item?.id !== null);
}
function parseDate(value) {
  const match = String(value || "").match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  return match ? new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])) : null;
}
function formatStageDate(date) {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) return "--";
  return `${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
function stageRequiredDate(project, index) {
  return parseDate(project.stages?.[index]?.plannedDue || project.stageDueDates?.[index]);
}
function stageActualDate(project, index) {
  return parseDate(project.stages?.[index]?.actualEnd);
}

function resetProjectProgressCenterPadding() {
  progressTimelinePadding.before = 0;
  progressTimelinePadding.after = 0;
}

function cancelProjectProgressCenter({ resetPadding = true } = {}) {
  projectProgressScrollRequestId += 1;
  if (resetPadding) resetProjectProgressCenterPadding();
}

function waitForProjectProgressLayout() {
  if (typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") {
    return Promise.resolve();
  }
  return new Promise((resolve) => window.requestAnimationFrame(resolve));
}

function projectProgressScrollRequestIsCurrent(requestId, projectId) {
  return requestId === projectProgressScrollRequestId
    && projectDetailTab.value === "progress"
    && sameId(selectedProjectId.value, projectId);
}

async function centerLatestProjectProgressStage() {
  const requestId = ++projectProgressScrollRequestId;
  const projectId = selectedProjectId.value;
  await nextTick();
  await waitForProjectProgressLayout();
  if (!projectProgressScrollRequestIsCurrent(requestId, projectId)) return;

  const container = progressScrollRef.value;
  const timeline = progressTimelineRef.value;
  const target = timeline?.querySelector('[data-progress-latest-stage="true"] .pd-progress-stage-card');
  if (!container || typeof container.scrollTo !== "function") return;
  if (!target) {
    resetProjectProgressCenterPadding();
    await nextTick();
    if (projectProgressScrollRequestIsCurrent(requestId, projectId)) {
      container.scrollTo({ top: 0, behavior: "auto" });
    }
    return;
  }

  const containerRect = container.getBoundingClientRect();
  const targetRect = target.getBoundingClientRect();
  const plan = projectProgressCenterPlan({
    containerTop: containerRect.top,
    scrollTop: container.scrollTop,
    clientHeight: container.clientHeight,
    scrollHeight: container.scrollHeight,
    targetTop: targetRect.top,
    targetHeight: targetRect.height,
    currentPaddingBefore: progressTimelinePadding.before,
    currentPaddingAfter: progressTimelinePadding.after,
    oversizedTargetInset: 12,
  });
  progressTimelinePadding.before = plan.paddingBefore;
  progressTimelinePadding.after = plan.paddingAfter;

  await nextTick();
  await waitForProjectProgressLayout();
  if (!projectProgressScrollRequestIsCurrent(requestId, projectId)) return;
  const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  container.scrollTo({
    top: plan.scrollTop,
    behavior: reduceMotion ? "auto" : "smooth",
  });
}

function selectProjectDetailTab(tab) {
  if (weeklyReportPanelRef.value?.requestLeave(() => selectProjectDetailTab(tab))) return;
  if (taskCreateOpen.value && taskCreateDialogRef.value?.requestLeave(() => selectProjectDetailTab(tab))) return;
  projectProgressScrollRequestId += 1;
  if (tab !== "progress") resetProjectProgressCenterPadding();
  projectDetailTab.value = tab;
  if (tab === "progress") void centerLatestProjectProgressStage();
}

function centerLatestProjectProgressStageIfVisible() {
  if (projectDetailTab.value === "progress") void centerLatestProjectProgressStage();
}

function projectStageShareId(project, index) {
  return projectStageRows(project)[stageIndexOf(project, index)]?.id || "";
}

function replaceProjectDetailUrl(projectId = "", stageId = "") {
  if (detailOnly || !props.active || window.location.pathname !== PROJECTS_PATH) return;
  const nextUrl = projectId
    ? buildProjectDetailUrl({ currentUrl: window.location.href, projectId, stageId })
    : clearProjectDetailUrl(window.location.href);
  if (nextUrl !== window.location.href) {
    window.history.replaceState(window.history.state, "", nextUrl);
  }
}

function syncProjectDetailFromUrl() {
  if (detailOnly || !props.active || window.location.pathname !== PROJECTS_PATH) return;
  const nextState = parseProjectDetailSearch(window.location.search);
  // Card refreshes also synchronize the URL. Only an actual detail navigation
  // should close or ask to discard the nonmodal project discussion.
  if ((nextState.hasProjectParam || nextState.hasStageParam || projectDrawerOpen.value)
    && projectCommentRef.value?.requestLeave(syncProjectDetailFromUrl)) return;
  if (weeklyReportPanelRef.value?.requestLeave(syncProjectDetailFromUrl)) return;
  if (weeklyReportDialogRef.value?.requestLeave(syncProjectDetailFromUrl)) return;
  if (saving.value || pendingDraftTarget()) return;
  if (!nextState.valid) {
    if (nextState.hasProjectParam || nextState.hasStageParam) {
      if (projectDrawerOpen.value) closeProject();
      replaceProjectDetailUrl();
      notify("项目详情链接无效");
    }
    return;
  }
  if (!nextState.projectId) {
    if (projectDrawerOpen.value) closeProject();
    return;
  }
  const project = state.value.projects.find((item) => sameId(item.id, nextState.projectId));
  if (!project) {
    if (loading.value || !projectListLoaded) return;
    if (projectDrawerOpen.value) closeProject();
    replaceProjectDetailUrl();
    notify("项目详情不存在或无权访问");
    return;
  }
  if (!projectDrawerOpen.value || !sameId(selectedProjectId.value, project.id)
    || (isProjectSummary(selectedProject.value) && !detailLoading.value && !detailLoadError.value)) {
    void openProject(project);
    return;
  }
  const targetStageIndex = projectDetailStageIndex(project, nextState.stageId);
  if (targetStageIndex !== selectedStageIndex.value) {
    selectStage(targetStageIndex);
  } else {
    replaceProjectDetailUrl(project.id, projectStageShareId(project, targetStageIndex));
  }
}

async function copyTextToClipboard(text) {
  const activeElement = document.activeElement;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fall back to the native selection path when clipboard permission is unavailable.
  }

  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.setAttribute("aria-hidden", "true");
  textarea.style.position = "fixed";
  textarea.style.left = "-9999px";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.focus();
  textarea.select();
  let copied = false;
  try {
    copied = Boolean(document.execCommand?.("copy"));
  } finally {
    textarea.remove();
    if (activeElement?.isConnected) activeElement.focus({ preventScroll: true });
  }
  return copied;
}

async function shareProjectDetail() {
  const project = selectedProject.value;
  if (!project?.id) return;
  const url = buildProjectDetailUrl({
    currentUrl: window.location.href,
    projectId: project.id,
    stageId: projectStageShareId(project, selectedStageIndex.value),
  });
  try {
    if (await copyTextToClipboard(url)) notify("项目详情链接已复制");
    else notify("项目详情链接复制失败，请手动复制");
  } catch {
    notify("项目详情链接复制失败，请手动复制");
  }
}

function toggleAddTaskComposer() {
  if (saving.value) return;
  {
    const project = selectedProject.value;
    const stage = selectedStage.value;
    if (projectLocked.value || !project || !stage?.id || taskCreateOpen.value) return;
    taskCreateContext.value = {
      projectId: project.id, projectName: project.name,
      stageId: stage.id, stageName: stage.name, stageIndex: selectedStageIndex.value,
      initialDraft: { ...projectTaskCreateDraft(project, stage, selectedStageIndex.value, defaults.task), name: "" },
    };
    taskCreateOpen.value = true;
    return;
  }

}

async function openProject(project, { refresh = true } = {}) {
  if (projectCommentRef.value?.requestLeave(() => openProject(project, { refresh }))) return;
  if (weeklyReportDialogRef.value?.requestLeave(() => openProject(project, { refresh }))) return;
  if (weeklyReportPanelRef.value?.requestLeave(() => openProject(project, { refresh }))) return;
  if (!project?.id || disposed || !props.active) return;
  if (taskCreateOpen.value) {
    // Background project snapshots must not reset or dismiss a creation draft.
    if (sameId(project.id, taskCreateContext.value?.projectId)) return;
    if (taskCreateDialogRef.value?.requestLeave(() => openProject(project, { refresh }))) return;
  }
  const requestId = ++projectOpenRequestId;
  const writeRevision = projectWriteRevision;
  const urlState = !detailOnly ? parseProjectDetailSearch(window.location.search) : null;
  const targetStageId = detailOnly
    ? props.detailStageId
    : (urlState?.valid && sameId(urlState.projectId, project.id) ? urlState.stageId : "");
  const requestIsCurrent = () => !disposed && props.active
    && requestId === projectOpenRequestId && writeRevision === projectWriteRevision
    && sameId(selectedProjectId.value, project.id)
    && (!detailOnly || (
      sameId(props.detailProjectId, project.id)
      && String(props.detailStageId) === String(targetStageId)
    ));
  clearProjectTaskDrag();
  detailLoadError.value = "";
  selectedProjectId.value = project.id;
  projectDetailRecord.value = scheduleDetailSnapshot(project);
  projectDrawerOpen.value = true;
  selectProjectDetailTab("tasks");
  selectedStageIndex.value = detailOnly
    ? projectDetailStageIndex(project, targetStageId)
    : stageIndexOf(project, project.stageIndex);
  if (!detailOnly && targetStageId) {
    selectedStageIndex.value = projectDetailStageIndex(project, targetStageId);
  }
  const openedStageIndex = selectedStageIndex.value;
  if (!detailOnly) {
    replaceProjectDetailUrl(project.id, projectStageShareId(project, selectedStageIndex.value));
  }
  stageContentTab.value = "tasks";
  rollbackOpen.value = false;
  rollbackStageIndex.value = Math.max(0, project.stageIndex - 1);
  rollbackReason.value = "";
  void loadDetailDirectories();
  void loadMetadata().catch(() => {});
  if (!refresh) {
    detailLoading.value = false;
    return;
  }
  detailLoading.value = true;
  try {
    const key = String(project.id);
    if (!projectDetailRequests.has(key)) {
      const pending = getProject(project.id).finally(() => {
        if (projectDetailRequests.get(key) === pending) projectDetailRequests.delete(key);
      });
      projectDetailRequests.set(key, pending);
    }
    const freshProject = await projectDetailRequests.get(key);
    if (!requestIsCurrent()) return;
    const initialStageIndex = selectedStageIndex.value;
    replaceProject(freshProject, { fromRead: true });
    if (detailOnly && initialStageIndex === projectDetailStageIndex(project, targetStageId)) {
      selectedStageIndex.value = projectDetailStageIndex(freshProject, targetStageId);
    }
    if (!detailOnly) {
      selectedStageIndex.value = initialStageIndex === openedStageIndex
        ? projectDetailStageIndex(freshProject, targetStageId)
        : stageIndexOf(freshProject, initialStageIndex);
      replaceProjectDetailUrl(freshProject.id, projectStageShareId(freshProject, selectedStageIndex.value));
    }
  } catch (error) {
    if (!requestIsCurrent()) return;
    detailLoadError.value = toErrorMessage(error, "项目详情加载失败");
    if (!detailOnly && [403, 404].includes(Number(error?.status))) {
      closeProject();
      notify("项目详情不存在或无权访问");
    } else {
      notify(toErrorMessage(error, "项目详情加载失败"));
    }
  } finally {
    if (requestIsCurrent()) detailLoading.value = false;
  }
}

async function openProjectDetail(target) {
  const candidate = target && typeof target === "object" ? target : { id: target };
  if (candidate.id === undefined || candidate.id === null || String(candidate.id).trim() === "") return;
  const local = state.value.projects.find((project) => sameId(project.id, candidate.id));
  await openProject(local || candidate);
}

async function openSharedProject(projectId) {
  if (!detailOnly || !projectId) return;
  const project = state.value.projects.find((item) => sameId(item.id, projectId));
  if (project) await openProject(project);
}

watch(
  [() => props.detailProjectId, () => props.detailStageId, () => state.value.projects],
  ([projectId]) => {
    if (!detailOnly) return;
    if (!projectId) {
      closeProject();
      return;
    }
    openSharedProject(projectId);
  },
  { immediate: true },
);

function selectStage(index) {
  if (taskGroupForm.open && requestLeave(() => selectStage(index))) return;
  if (saving.value) return;
  if (taskCreateOpen.value && taskCreateDialogRef.value?.requestLeave(() => selectStage(index))) return;
  clearProjectTaskDrag();
  selectedStageIndex.value = stageIndexOf(selectedProject.value, index);
  if (!detailOnly && selectedProject.value) {
    replaceProjectDetailUrl(
      selectedProject.value.id,
      projectStageShareId(selectedProject.value, selectedStageIndex.value),
    );
  }
  stageContentTab.value = "tasks";
}

function projectTaskKey(task) {
  return String(task?.id ?? "");
}

function canReorderProjectTasks(task) {
  return Boolean(
    !projectLocked.value
    && !saving.value
    && selectedStage.value?.id
    && (currentStageTasks.value.length > 1 || hasCustomTaskGroups.value)
    && currentStageTasks.value.every((task) => projectTaskKey(task)),
  ) && (
    hasCustomTaskGroups.value || !task || currentStageTasks.value.filter((item) => sameProjectTaskOrderGroup(task, item)).length > 1
  );
}

function sameProjectTaskOrderGroup(left, right) {
  return projectTasksShareOrderGroup(left, right, taskWorkflow, true)
    && (!hasCustomTaskGroups.value || String(left?.taskGroupId ?? "") === String(right?.taskGroupId ?? ""));
}

function taskGroupKey(group) {
  return `${selectedProject.value?.id}:${selectedStage.value?.id}:${group.id ?? "ungrouped"}`;
}
function isTaskGroupCollapsed(group) { return collapsedTaskGroups.value.has(taskGroupKey(group)); }
function toggleTaskGroup(group) {
  const next = new Set(collapsedTaskGroups.value);
  const key = taskGroupKey(group);
  if (next.has(key)) next.delete(key); else next.add(key);
  collapsedTaskGroups.value = next;
}
function taskLayoutContext() {
  return { project: selectedProject.value, stage: selectedStage.value, identity: loginSessionIdentityKey(props.session) };
}
function taskLayoutIsCurrent(context) {
  return !disposed && props.active && context.identity === loginSessionIdentityKey(props.session)
    && sameId(context.project?.id, selectedProject.value?.id) && sameId(context.stage?.id, selectedStage.value?.id);
}
function applyTaskLayoutResponse(context, response) {
  if (!taskLayoutIsCurrent(context)) return;
  projectSnapshots().filter(project => sameId(project.id, context.project.id) && !isProjectSummary(project)).forEach(project => {
    const stage = project.stages.find(stage => sameId(stage.id, context.stage.id));
    if (!stage) return;
    stage.taskGroups = response.taskGroups;
    stage.taskLayoutVersion = response.taskLayoutVersion;
    const cached = new Map((project.tasks || []).map(task => [String(task.id), task]));
    const tasks = response.items.map(task => {
      const previous = cached.get(String(task.id));
      return {
        ...previous, ...task, taskLayoutVersion: response.taskLayoutVersion,
        ...(!task._attachmentsLoaded && previous?._attachmentsLoaded
          ? { attachments: previous.attachments, _attachmentsLoaded: true } : {}),
      };
    });
    project.tasks = (project.tasks || []).filter(task => !sameId(task.stageId, stage.id)).concat(tasks);
  });
  projectWriteRevision += 1;
  projectDetailRequests.delete(String(context.project.id));
  projectListResource.invalidate();
  publishProjectChange(context.project);
}
async function runTaskLayoutMutation(action, message) {
  if (projectLocked.value || saving.value) return false;
  if (!selectedStage.value?.taskLayoutVersion) {
    taskLayoutError.value = "分组功能尚未接入当前后端，修改未保存。";
    return false;
  }
  const context = taskLayoutContext();
  projectWriteRevision += 1;
  taskLayoutBusy.value = true;
  saving.value = true;
  taskLayoutError.value = "";
  try {
    const response = await action(context);
    if (!taskLayoutIsCurrent(context)) return false;
    applyTaskLayoutResponse(context, response);
    projectTaskOrderAnnouncement.value = message;
    notify(message);
    return true;
  } catch (error) {
    if (taskLayoutIsCurrent(context)) taskLayoutError.value = toErrorMessage(error, "分组保存失败，请重试");
    return false;
  } finally {
    taskLayoutBusy.value = false;
    if (!disposed) saving.value = false;
  }
}
async function refreshTaskLayout() {
  if (saving.value) return;
  const context = taskLayoutContext();
  projectWriteRevision += 1;
  taskLayoutBusy.value = true;
  saving.value = true;
  try {
    const response = await projectStageTaskGroups(context.project.id, context.stage.id, {}, context.project.stages);
    if (taskLayoutIsCurrent(context)) {
      // Replace only this node's tasks; preserve all open editor drafts.
      applyTaskLayoutResponse(context, response);
      taskLayoutError.value = "";
      notify("节点任务已刷新，请核对后重新操作");
    }
  } catch (error) {
    if (taskLayoutIsCurrent(context)) taskLayoutError.value = toErrorMessage(error, "节点任务刷新失败");
  } finally {
    taskLayoutBusy.value = false;
    if (!disposed) saving.value = false;
  }
  if (taskLayoutIsCurrent(context) && taskGroupForm.open) {
    await nextTick();
    taskGroupNameRef.value?.focus();
  }
  if (taskLayoutIsCurrent(context) && taskGroupMoveDialog.open) {
    taskGroupMoveError.value = taskLayoutError.value;
    await nextTick();
    taskGroupMoveSearchRef.value?.focus();
  }
}
async function saveTaskGroupsLayout(groups, message, focusTarget = document.activeElement) {
  const focusTaskId = focusTarget?.closest?.('[data-project-task-id]')?.dataset.projectTaskId;
  const focusLabel = focusTarget?.getAttribute?.("aria-label");
  const result = await runTaskLayoutMutation(({ project, stage }) => saveProjectStageTaskLayout(
    project.id, stage.id, stage.taskLayoutVersion, taskGroupLayout(groups, taskWorkflow), project.stages), message);
  if (result && focusTaskId) {
    const group = groups.find(group => group.tasks.some(task => String(task.id) === focusTaskId));
    if (group) {
      const expanded = new Set(collapsedTaskGroups.value);
      expanded.delete(taskGroupKey(group));
      collapsedTaskGroups.value = expanded;
    }
    await nextTick();
    if (!focusTarget?.isConnected) {
      const row = projectBoardRef.value?.querySelector?.(`[data-project-task-id="${focusTaskId}"]`)
        || document.querySelector(`[data-project-task-id="${focusTaskId}"]`);
      focusTarget = [...(row?.querySelectorAll("[aria-label]") || [])]
        .find(element => element.getAttribute("aria-label") === focusLabel);
    }
  }
  await restoreProjectTaskActionFocus(focusTarget);
  return result;
}
function canReorderTaskGroups(group) {
  return !disposed && props.active && hasCustomTaskGroups.value && !projectLocked.value && !saving.value
    && Boolean(selectedStage.value?.id) && currentStageTaskGroups.value.length > 2
    && group?.id != null && currentStageTaskGroups.value.some(item => sameId(item.id, group.id));
}
function reorderTaskGroup(group, target, placement, focusTarget) {
  if (!canReorderTaskGroups(group) || target?.id == null || sameId(group.id, target.id)) return;
  const groups = [...currentStageTaskGroups.value];
  const index = groups.findIndex(item => sameId(item.id, group.id));
  const [moved] = groups.splice(index, 1);
  const targetIndex = groups.findIndex(item => sameId(item.id, target.id));
  if (targetIndex < 1) return;
  groups.splice(targetIndex + (placement === "after" ? 1 : 0), 0, moved);
  if (groups.every((item, i) => item.id === currentStageTaskGroups.value[i].id)) return;
  void saveTaskGroupsLayout(groups, "分组顺序已保存", focusTarget);
}
function handleTaskGroupKeydown(group, event) {
  if (!["ArrowUp", "ArrowDown"].includes(event.key)) return;
  event.preventDefault();
  const direction = event.key === "ArrowUp" ? -1 : 1;
  const index = currentStageTaskGroups.value.findIndex(item => sameId(item.id, group.id));
  reorderTaskGroup(group, currentStageTaskGroups.value[index + direction], direction < 0 ? "before" : "after", event.currentTarget);
}
function startTaskGroupDrag(group, event) {
  clearProjectTaskDrag();
  if (!canReorderTaskGroups(group)) {
    event.preventDefault();
    return;
  }
  draggedProjectTaskGroup.value = { ...taskLayoutContext(), groupId: group.id,
    layoutVersion: selectedStage.value.taskLayoutVersion, trigger: event.currentTarget };
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", `task-group:${group.id}`);
  }
}
function taskGroupDragIsCurrent() {
  const dragged = draggedProjectTaskGroup.value;
  return dragged && taskLayoutIsCurrent(dragged) && dragged.layoutVersion === selectedStage.value?.taskLayoutVersion;
}
function taskGroupDropPlacement(group) {
  return sameId(projectTaskGroupDropTarget.value?.groupId, group.id) ? projectTaskGroupDropTarget.value?.placement : "";
}
function dragTaskGroupOver(group, event) {
  const dragged = draggedProjectTaskGroup.value;
  projectTaskGroupDropTarget.value = null;
  if (!taskGroupDragIsCurrent() || !canReorderTaskGroups(group) || sameId(dragged.groupId, group.id)) return;
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
  const bounds = event.currentTarget.getBoundingClientRect();
  projectTaskGroupDropTarget.value = { groupId: group.id,
    placement: event.clientY < bounds.top + bounds.height / 2 ? "before" : "after" };
}
function dropTaskGroup(group, event) {
  event.preventDefault();
  const dragged = draggedProjectTaskGroup.value;
  const target = projectTaskGroupDropTarget.value;
  const current = taskGroupDragIsCurrent();
  clearProjectTaskDrag();
  if (!current || !sameId(target?.groupId, group.id)) return;
  reorderTaskGroup(currentStageTaskGroups.value.find(item => sameId(item.id, dragged.groupId)), group, target.placement, dragged.trigger);
}
function dragTaskOverGroup(group, event) {
  if (draggedProjectTaskGroup.value) return dragTaskGroupOver(group, event);
  if (!draggedProjectTask.value || !canReorderProjectTasks()) return;
  event.preventDefault();
  projectTaskDropTarget.value = { groupId: group.id, groupHeader: true };
}
function dropTaskOnGroup(group, event) {
  if (draggedProjectTaskGroup.value) return dropTaskGroup(group, event);
  event.preventDefault();
  const dragged = draggedProjectTask.value;
  clearProjectTaskDrag();
  if (!dragged || projectLocked.value || saving.value
    || dragged.projectId !== String(selectedProject.value?.id) || dragged.stageId !== String(selectedStage.value?.id)) return;
  void saveTaskGroupsLayout(moveTaskToGroup(currentStageTaskGroups.value, dragged.taskId, group.id, taskWorkflow), "任务分组已保存");
}
async function openTaskGroupMoveDialog(group, event) {
  if (projectLocked.value || saving.value || !hasCustomTaskGroups.value) return;
  const target = currentStageTaskGroups.value.find(item => String(item.id ?? "") === String(group?.id ?? ""));
  if (!target) return;
  taskGroupMoveTrigger = event?.currentTarget || document.activeElement;
  taskGroupMoveDialog.open = true;
  taskGroupMoveDialog.groupId = target.id ?? null;
  taskGroupMoveSearch.value = "";
  taskGroupMoveSelection.value = [];
  taskGroupMoveError.value = "";
  await nextTick();
  taskGroupMoveSearchRef.value?.focus();
}
function closeTaskGroupMoveDialog({ restoreFocus = true } = {}) {
  if (!taskGroupMoveDialog.open) return;
  const trigger = taskGroupMoveTrigger;
  taskGroupMoveDialog.open = false;
  taskGroupMoveDialog.groupId = null;
  taskGroupMoveSearch.value = "";
  taskGroupMoveSelection.value = [];
  taskGroupMoveError.value = "";
  taskGroupMoveTrigger = null;
  if (restoreFocus && !disposed && props.active) restoreProjectDialogFocus(trigger);
}
function requestCloseTaskGroupMoveDialog() {
  if (saving.value) return;
  closeTaskGroupMoveDialog();
}
function toggleTaskGroupMoveSelection(task, inTarget, event) {
  if (saving.value || inTarget || !taskGroupMoveTarget.value || event.target.closest("input, label")) return;
  const selected = taskGroupMoveSelection.value.some(id => sameId(id, task.id));
  taskGroupMoveSelection.value = selected
    ? taskGroupMoveSelection.value.filter(id => !sameId(id, task.id))
    : [...taskGroupMoveSelection.value, task.id];
}
async function submitTaskGroupMoveDialog() {
  if (saving.value || !taskGroupMoveTarget.value || !taskGroupMoveValidSelection.value.length) return false;
  const target = taskGroupMoveTarget.value;
  const selected = new Set(taskGroupMoveValidSelection.value.map(String));
  const taskIds = taskGroupMoveRows.value.filter(({ task }) => selected.has(String(task.id))).map(({ task }) => task.id);
  const nextGroups = moveTasksToGroup(currentStageTaskGroups.value, taskIds, target.id, taskWorkflow);
  const succeeded = await saveTaskGroupsLayout(nextGroups, "所选任务已移入分组", null);
  if (succeeded) closeTaskGroupMoveDialog();
  else if (taskGroupMoveDialog.open) taskGroupMoveError.value = taskLayoutError.value || "任务分组保存失败，请重试";
  return succeeded;
}
function handleTaskGroupMoveDialogKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    requestCloseTaskGroupMoveDialog();
    return;
  }
  if (event.key !== "Tab") return;
  const controls = [...taskGroupMoveDialogRef.value.querySelectorAll('button:not(:disabled), input:not(:disabled)')]
    .filter(element => element.getClientRects().length);
  const first = controls[0], last = controls.at(-1);
  if (event.shiftKey && (document.activeElement === first || !controls.includes(document.activeElement))) {
    event.preventDefault(); last?.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !controls.includes(document.activeElement))) {
    event.preventDefault(); first?.focus();
  }
}
async function openTaskGroupForm(group, event) {
  if (projectLocked.value || saving.value) return;
  taskGroupTrigger = event?.currentTarget || document.activeElement;
  Object.assign(taskGroupForm, { open: true, id: group?.id ?? null, name: group?.name || "", initial: group?.name || "", error: "" });
  await nextTick();
  taskGroupNameRef.value?.focus();
}
function closeTaskGroupForm() {
  taskGroupForm.open = false;
  restoreProjectDialogFocus(taskGroupTrigger);
}
function requestCloseTaskGroupForm() {
  if (saving.value || draftExitTarget.value) return;
  if (taskGroupDirty.value) draftExitTarget.value = "taskGroup";
  else closeTaskGroupForm();
}
async function saveTaskGroupForm() {
  const name = taskGroupForm.name.trim();
  if (!name || [...name].length > 128 || name === "未分组") {
    taskGroupForm.error = "请填写 1–128 字的分组名称，不能使用“未分组”。";
    taskGroupNameRef.value?.focus();
    return false;
  }
  if ((selectedStage.value?.taskGroups || []).some(group => group.id !== taskGroupForm.id && group.name === name)) {
    taskGroupForm.error = "当前节点已有同名分组。";
    taskGroupNameRef.value?.focus();
    return false;
  }
  const success = await runTaskLayoutMutation(({ project, stage }) => projectStageTaskGroups(project.id, stage.id,
    { method: taskGroupForm.id == null ? "POST" : "PATCH", groupId: taskGroupForm.id, name, layoutVersion: stage.taskLayoutVersion }, project.stages), "任务分组已保存");
  if (success) closeTaskGroupForm();
  return success;
}
async function deleteTaskGroup() {
  const group = taskGroupDelete.value;
  if (!group) return;
  const success = await runTaskLayoutMutation(({ project, stage }) => projectStageTaskGroups(project.id, stage.id,
    { method: "DELETE", groupId: group.id, layoutVersion: stage.taskLayoutVersion }, project.stages), "分组已删除，任务已移至未分组");
  if (success) {
    taskGroupDelete.value = null;
    await nextTick();
    document.querySelector('[data-ai-action="project.task-group.create"]')?.focus();
  }
}
function handleTaskGroupFormKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault(); event.stopImmediatePropagation(); requestCloseTaskGroupForm();
  } else if (event.key === "Tab") {
    const controls = [...taskGroupFormRef.value.querySelectorAll('button:not([disabled]), input:not([disabled])')];
    const first = controls[0], last = controls.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }
}

function projectTaskActionFocus(task) {
  const element = document.activeElement;
  return element?.closest?.('[data-project-task-id]')?.dataset.projectTaskId === projectTaskKey(task)
    ? element : null;
}

async function restoreProjectTaskActionFocus(element) {
  if (!element) return;
  await nextTick();
  if (element.isConnected && (!document.activeElement || document.activeElement === document.body || document.activeElement === element)) {
    element.focus({ preventScroll: true });
  }
}

function clearProjectTaskDrag() {
  draggedProjectTask.value = null;
  projectTaskDropTarget.value = null;
  draggedProjectTaskGroup.value = null;
  projectTaskGroupDropTarget.value = null;
}

function isProjectTaskDragging(task) {
  return draggedProjectTask.value?.taskId === projectTaskKey(task);
}

function projectTaskDropPlacement(task) {
  const target = projectTaskDropTarget.value;
  return target?.taskId === projectTaskKey(task) ? target.placement : "";
}

function startProjectTaskDrag(task, event) {
  clearProjectTaskDrag();
  if (!canReorderProjectTasks(task)) {
    event.preventDefault();
    return;
  }
  draggedProjectTask.value = {
    projectId: String(selectedProject.value.id),
    stageId: String(selectedStage.value.id),
    taskId: projectTaskKey(task),
  };
  projectTaskDropTarget.value = null;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", projectTaskKey(task));
  }
}

function dragProjectTaskOver(task, event) {
  const dragged = draggedProjectTask.value;
  if (
    !dragged
    || dragged.projectId !== String(selectedProject.value?.id ?? "")
    || dragged.stageId !== String(selectedStage.value?.id ?? "")
    || !canReorderProjectTasks(task)
    || (!hasCustomTaskGroups.value && !sameProjectTaskOrderGroup(task, currentStageTasks.value.find((item) => projectTaskKey(item) === dragged.taskId)))
  ) {
    projectTaskDropTarget.value = null;
    return;
  }
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
  const taskId = projectTaskKey(task);
  if (dragged.taskId === taskId) {
    projectTaskDropTarget.value = null;
    return;
  }
  const bounds = event.currentTarget.getBoundingClientRect();
  projectTaskDropTarget.value = {
    taskId,
    placement: event.clientY < bounds.top + bounds.height / 2 ? "before" : "after",
  };
}

async function applyProjectTaskOrder(task, nextTasks) {
  if (selectedStage.value?.taskLayoutVersion) {
    const groups = currentStageTaskGroups.value.map(group => ({ ...group,
      tasks: nextTasks.filter(item => String(item.taskGroupId ?? "") === String(group.id ?? "")) }));
    return saveTaskGroupsLayout(groups, "任务顺序已保存", projectTaskActionFocus(task));
  }
  const project = selectedProject.value;
  const stage = selectedStage.value;
  const previousTasks = currentStageTasks.value;
  const previousIds = previousTasks.map(projectTaskKey);
  const nextIds = nextTasks.map(projectTaskKey);
  if (
    !project
    || !stage?.id
    || !canReorderProjectTasks(task)
    || previousIds.every((id, index) => id === nextIds[index])
  ) return;

  const focusedAction = projectTaskActionFocus(task);
  const previousOrders = new Map(previousTasks.map((item) => [projectTaskKey(item), {
    sortOrder: item.sortOrder,
    completedSortOrder: item.completedSortOrder,
  }]));
  nextTasks.forEach((item, index) => { item.sortOrder = index; });
  const completedTasks = nextTasks.filter(completed);
  completedTasks?.forEach((item, index) => { item.completedSortOrder = index; });
  const nextIndex = nextTasks.findIndex((item) => projectTaskKey(item) === projectTaskKey(task));
  projectTaskOrderAnnouncement.value = `正在保存任务“${task.name || "未命名任务"}”的新顺序`;
  saving.value = true;
  try {
    const savedTasks = await reorderProjectStageTasks(
      project.id,
      stage.id,
      nextTasks.map((item) => item.id),
      project.stages || [],
      completedTasks?.map((item) => item.id),
    );
    savedTasks.forEach(replaceTask);
    projectTaskOrderAnnouncement.value = `已将任务“${task.name || "未命名任务"}”移动到第 ${nextIndex + 1} 项`;
    notify("任务顺序已保存");
  } catch (error) {
    previousTasks.forEach((item) => { Object.assign(item, previousOrders.get(projectTaskKey(item))); });
    projectTaskOrderAnnouncement.value = `任务“${task.name || "未命名任务"}”排序失败，已恢复原顺序`;
    notify(toErrorMessage(error, "任务顺序保存失败"));
  } finally {
    saving.value = false;
    await restoreProjectTaskActionFocus(focusedAction);
  }
}

function dropProjectTask(task, event) {
  const dragged = draggedProjectTask.value;
  if (!dragged || !canReorderProjectTasks()) {
    clearProjectTaskDrag();
    return;
  }
  event.preventDefault();
  const sourceTask = currentStageTasks.value.find((item) => projectTaskKey(item) === dragged.taskId);
  const target = projectTaskDropTarget.value;
  const targetId = projectTaskKey(task);
  const placement = target?.taskId === targetId ? target.placement : "before";
  if (hasCustomTaskGroups.value) {
    clearProjectTaskDrag();
    return void saveTaskGroupsLayout(moveTaskToGroup(currentStageTaskGroups.value, dragged.taskId, task.taskGroupId ?? null,
      taskWorkflow, targetId, placement), "任务分组及顺序已保存");
  }
  const nextTasks = reorderProjectTasks(currentStageTasks.value, dragged.taskId, targetId, placement);
  clearProjectTaskDrag();
  if (sourceTask && sameProjectTaskOrderGroup(sourceTask, task)) void applyProjectTaskOrder(sourceTask, nextTasks);
}

function moveProjectTaskByKeyboard(task, direction) {
  if (!canReorderProjectTasks(task)) return;
  const tasks = hasCustomTaskGroups.value
    ? currentStageTaskGroups.value.find(group => String(group.id ?? "") === String(task.taskGroupId ?? ""))?.tasks || []
    : currentStageTasks.value;
  const sourceIndex = tasks.findIndex((item) => projectTaskKey(item) === projectTaskKey(task));
  const target = tasks[sourceIndex + direction];
  if (sourceIndex < 0 || !target || !sameProjectTaskOrderGroup(task, target)) return;
  const nextTasks = reorderProjectTasks(
    currentStageTasks.value,
    task.id,
    target.id,
    direction < 0 ? "before" : "after",
  );
  void applyProjectTaskOrder(task, nextTasks);
}

function handleProjectTaskKeydown(task, event) {
  if (!["ArrowUp", "ArrowDown"].includes(event.key)) return;
  event.preventDefault();
  moveProjectTaskByKeyboard(task, event.key === "ArrowUp" ? -1 : 1);
}

async function persistTask(task, project) {
  const stage = projectStageRows(project)[stageIndexOf(project, task.stageIndex)];
  const payload = {
    ...task,
    projectId: project.id,
    stageId: task.stageId || stage?.id,
  };
  return task.id
    ? updateTask(task.id, payload, project.stages || [])
    : createProjectTask(payload, project.stages || []);
}

async function saveStageField(stage, field, value, message, extraValues = {}) {
  const project = selectedProject.value;
  if (!project || projectLocked.value || !stage?.id || saving.value) return;
  const dueError = field === "plannedDue" ? projectStageDueError(project.start, project.due, value) : "";
  if (dueError) {
    notify(dueError);
    return;
  }
  const previous = { [field]: stage[field] };
  Object.keys(extraValues).forEach((key) => { previous[key] = stage[key]; });
  Object.assign(stage, { [field]: value, ...extraValues });
  saving.value = true;
  try {
    const saved = await updateProjectStage(project.id, stage.id, { [field]: value, ...extraValues });
    Object.assign(stage, saved);
    project.stageDueDates = projectStageRows(project).map((item) => item.plannedDue || "");
    replaceProject(project);
    if (field === "plannedDue") {
      try {
        replaceProject(await getProject(project.id));
      } catch {
        notify("节点排期已保存，项目详情刷新失败，请重新打开项目");
        return;
      }
    }
    notify(message || "节点信息已保存");
  } catch (error) {
    Object.assign(stage, previous);
    notify(toErrorMessage(error, "节点信息保存失败"));
  } finally {
    saving.value = false;
  }
}

function changeStageOwner(stage, userId) {
  const employee = employeeSelection(userId);
  saveStageField(stage, "owner", employee.name, "节点负责人已更新", {
    ownerUserId: employee.userId,
  });
}

function rememberTaskTitlePointer(event) {
  taskTitlePointerType = String(event?.pointerType || "");
}

function openTaskTitleFromClick(task, event) {
  const pointerType = taskTitlePointerType;
  taskTitlePointerType = "";
  if (event?.detail === 0 || (pointerType && pointerType !== "mouse")) {
    openTask(task, "title", event?.currentTarget);
  }
}

function openTaskTitleFromDoubleClick(task, event) {
  taskTitlePointerType = "";
  openTask(task, "title", event?.currentTarget);
}

function rememberTaskDetailPointer(event) {
  taskDetailPointerType = String(event?.pointerType || "");
}

function openTaskDetailFromClick(task, event) {
  const pointerType = taskDetailPointerType;
  taskDetailPointerType = "";
  if (event?.detail === 0 || (pointerType && pointerType !== "mouse")) {
    openTask(task, "detail", event?.currentTarget);
  }
}

function openTaskDetailFromDoubleClick(task, event) {
  taskDetailPointerType = "";
  openTask(task, "detail", event?.currentTarget);
}

function updateTaskDetailDraft(event) {
  taskDraft.detail = taskEditorComposing
    ? event.currentTarget.innerHTML
    : sanitizeTaskHtml(event.currentTarget.innerHTML, { inputFormat: "html" });
  taskDetailError.value = "";
}

function rememberTaskProgressPointer(event) {
  taskProgressPointerType = String(event?.pointerType || "");
}

function openTaskProgressFromClick(task, event) {
  const pointerType = taskProgressPointerType;
  taskProgressPointerType = "";
  if (event?.detail === 0 || (pointerType && pointerType !== "mouse")) {
    openTask(task, "progress", event?.currentTarget);
  }
}

function openTaskProgressFromDoubleClick(task, event) {
  taskProgressPointerType = "";
  openTask(task, "progress", event?.currentTarget);
}

function updateTaskProgressDraft(event) {
  const editor = event.currentTarget;
  if (taskEditorComposing) {
    taskDraft.progress = editor.innerHTML;
    taskDetailError.value = "";
    return;
  }
  const sanitized = sanitizeTaskProgressHtml(editor.innerHTML, { inputFormat: "html" });
  taskDraft.progress = sanitized;
  taskDetailError.value = "";
  syncRichTextEditorHtml(editor, sanitized, { preserveSelection: true });
}

function startTaskEditorComposition() {
  taskEditorComposing = true;
}

function finishTaskEditorComposition(event) {
  taskEditorComposing = false;
  if (taskModalMode.value === "progress") updateTaskProgressDraft(event);
  else updateTaskDetailDraft(event);
}

function pasteTaskProgress(event) {
  if (projectLocked.value) return;
  event.preventDefault();
  const clipboard = event.clipboardData;
  const html = clipboard?.getData("text/html") || "";
  const source = html || clipboard?.getData("text/plain") || "";
  const sanitized = sanitizeTaskProgressHtml(source, { inputFormat: html ? "html" : "text" });
  insertRichTextHtmlAtSelection(event.currentTarget, sanitized);
  updateTaskProgressDraft(event);
}

function syncTaskEditorContent({ preserveSelection = false } = {}) {
  if (taskModalMode.value === "title") return;
  const editor = taskDetailEditorRef.value;
  if (!editor) return;
  const html = taskModalMode.value === "progress"
    ? taskProgressHtml(taskDraft.progress)
    : taskDetailHtml(taskDraft.detail);
  syncRichTextEditorHtml(editor, html, { preserveSelection });
}

async function openTask(task, mode = "detail", trigger = document.activeElement) {
  const project = selectedProject.value;
  if (!project || !task || taskModalOpen.value) return;
  if (mode === "title" && (task.fixed || projectLocked.value)) return;
  const requestId = ++taskOpenRequestId;
  taskDialogTrigger = trigger;
  taskModalMode.value = ["title", "progress"].includes(mode) ? mode : "detail";
  selectedTask.value = task;
  taskDraft.name = task.name || "";
  taskDraft.detail = task.detail || "";
  taskDraft.progress = taskProgressHtml(taskProgressSource(task));
  taskDraftSnapshot.value = dialogDraftSnapshot(taskDraft);
  taskDetailError.value = "";
  taskModalOpen.value = true;
  await nextTick();
  syncTaskEditorContent();
  const initialFocus = taskModalMode.value === "title"
    ? taskTitleInputRef.value
    : projectLocked.value ? taskDetailCloseButtonRef.value : taskDetailEditorRef.value;
  if (initialFocus === taskDetailEditorRef.value) placeRichTextCaretAtEnd(initialFocus);
  else {
    initialFocus?.focus?.({ preventScroll: true });
    if (initialFocus === taskTitleInputRef.value) initialFocus.select?.();
  }
  if (!task.id) return;
  try {
    const detail = await getTask(task.id, project.stages || []);
    if (requestId !== taskOpenRequestId || !taskModalOpen.value || !sameId(selectedTask.value?.id, task.id)) return;
    const preserveDraft = taskDraftDirty.value;
    const hydrated = { ...detail, projectId: project.id, stageId: task.stageId, stageIndex: task.stageIndex };
    replaceTask(hydrated);
    selectedTask.value = hydrated;
    if (!preserveDraft) {
      taskDraft.name = hydrated.name || "";
      taskDraft.detail = hydrated.detail || "";
      taskDraft.progress = taskProgressHtml(taskProgressSource(hydrated));
      taskDraftSnapshot.value = dialogDraftSnapshot(taskDraft);
      await nextTick();
      syncTaskEditorContent({ preserveSelection: true });
    }
  } catch {
    // The project list already contains enough data to edit the task.
  }
}

function closeTask() {
  const trigger = taskDialogTrigger;
  taskOpenRequestId += 1;
  taskModalOpen.value = false;
  selectedTask.value = null;
  taskDraft.name = "";
  taskDraft.detail = "";
  taskDraft.progress = "";
  taskEditorComposing = false;
  taskDraftSnapshot.value = "";
  taskDetailError.value = "";
  taskDialogTrigger = null;
  if (draftExitTarget.value === "task") draftExitTarget.value = "";
  restoreProjectDialogFocus(trigger);
}

function requestCloseTask() {
  if (saving.value || draftExitTarget.value) return;
  if (taskDraftDirty.value) draftExitTarget.value = "task";
  else closeTask();
}

function handleTaskBackdropClick() {
  if (taskModalEditable.value) return;
  requestCloseTask();
}

function handleTaskTitleKeydown(event) {
  if (event.key !== "Enter" || event.isComposing) return;
  event.preventDefault();
  void saveTask();
}

async function updateTaskField(task, field, value, extraValues = {}) {
  const project = selectedProject.value;
  if (!project || projectLocked.value || !task || saving.value) return;
  if (field === "status" && completed(value) && value !== taskWorkflow.completedStatus) return;
  const previous = { ...task };
  const focusedAction = projectTaskActionFocus(task);
  const proposed = { ...task, [field]: value, ...extraValues };
  if (field === "status") {
    if (value === taskWorkflow.completedStatus) proposed.risk = defaults.task.risk;
  }
  saving.value = true;
  try {
    const saved = await persistTask(proposed, project);
    replaceTask(saved);
    emit("task-saved", saved);
    notify(field === "status" ? "任务状态已保存" : field === "risk" ? "任务风险已保存" : field === "owner" ? "任务负责人已保存" : field === "due" ? "任务截止日期已保存" : "任务进展已保存");
  } catch (error) {
    Object.assign(task, previous);
    notify(toErrorMessage(error, "任务更新失败"));
  } finally {
    saving.value = false;
    await restoreProjectTaskActionFocus(focusedAction);
  }
}

function updateTaskOwner(task, userId) {
  const employee = employeeSelection(userId);
  updateTaskField(task, "owner", employee.name, { assigneeUserId: employee.userId, assignee: employee.name });
}

async function saveTask() {
  const project = selectedProject.value;
  const task = selectedTask.value;
  if (!project || projectLocked.value || !task?.id || saving.value) return;
  if (taskModalMode.value === "title") {
    if (task.fixed) return;
    const nextName = String(taskDraft.name || "").trim();
    if (!nextName) {
      taskDetailError.value = "请填写任务标题";
      await nextTick();
      taskTitleInputRef.value?.focus?.({ preventScroll: true });
      return;
    }
    if (nextName.length > 255) {
      taskDetailError.value = "任务标题不能超过 255 个字符";
      await nextTick();
      taskTitleInputRef.value?.focus?.({ preventScroll: true });
      return;
    }
    const previousName = task.name || "";
    task.name = nextName;
    taskDetailError.value = "";
    saving.value = true;
    try {
      const saved = await updateTaskTitle(task.id, nextName, project.stages || []);
      replaceTask(saved);
      emit("task-saved", saved);
      closeTask();
      notify("任务标题已保存");
    } catch (error) {
      task.name = previousName;
      taskDetailError.value = toErrorMessage(error, "任务标题保存失败");
      notify(taskDetailError.value);
    } finally {
      saving.value = false;
    }
    return;
  }
  if (taskModalMode.value === "progress") {
    const nextProgress = sanitizeTaskProgressHtml(taskDraft.progress, { inputFormat: "html" });
    const previousProgress = taskProgressSource(task);
    task.progressText = nextProgress;
    taskDetailError.value = "";
    saving.value = true;
    try {
      const saved = await updateTaskExecution(task.id, { progress: nextProgress }, project.stages || []);
      replaceTask(saved);
      emit("task-saved", saved);
      closeTask();
      notify("任务进展已保存");
    } catch (error) {
      task.progressText = previousProgress;
      taskDetailError.value = toErrorMessage(error, "任务进展保存失败");
      notify(taskDetailError.value);
    } finally {
      saving.value = false;
    }
    return;
  }
  const nextDetail = taskDraft.detail.trim();
  const previousDetail = task.detail || "";
  task.detail = nextDetail;
  taskDetailError.value = "";
  saving.value = true;
  try {
    const saved = await updateTaskDetail(task.id, nextDetail, project.stages || []);
    replaceTask(saved);
    emit("task-saved", saved);
    closeTask();
    notify("任务详情已保存");
  } catch (error) {
    task.detail = previousDetail;
    taskDetailError.value = toErrorMessage(error, "任务详情保存失败");
    notify(taskDetailError.value);
  } finally {
    saving.value = false;
  }
}

function uploadTaskAttachment(event) {
  const files = Array.from(event.target.files || []);
  event.target.value = "";
  const task = selectedTask.value;
  if (!files.length || projectLocked.value || !task?.id || taskAttachmentBusy(task)) return;
  const validFiles = acceptedAttachmentFiles(files, notify);
  if (!validFiles.length) return;
  const taskId = task.id;
  attachmentUploadQueue.enqueueMany(validFiles, {
    entityType: "task",
    entityId: taskId,
    targetLabel: task.name || String(taskId),
  });
  notify(validFiles.length > 1 ? `${validFiles.length} 个任务附件已加入上传队列` : "任务附件已加入上传队列");
}

async function unlinkEntityAttachment(attachment, entityType, entityId, target) {
  if (
    !attachment?.id
    || !entityId
    || projectLocked.value
    || saving.value
    || attachmentUploadQueue.hasPendingForTarget(entityType, entityId)
  ) return;
  saving.value = true;
  try {
    await unlinkAttachmentApi(attachment.id, entityType, entityId);
    target.attachments = (target.attachments || []).filter((item) => !sameId(item.id, attachment.id));
    notify("附件已解除关联");
  } catch (error) {
    notify(toErrorMessage(error, "附件解除关联失败"));
  } finally {
    saving.value = false;
  }
}

function openProgressLog() {
  if (projectLocked.value) return;
  progressDialogTrigger = document.activeElement;
  Object.assign(progressLogDraft, { title: "", content: "" });
  progressLogSnapshot.value = dialogDraftSnapshot(progressLogDraft);
  progressLogOpen.value = true;
}

function closeProgressLog() {
  const trigger = progressDialogTrigger;
  progressLogOpen.value = false;
  progressLogSnapshot.value = "";
  progressDialogTrigger = null;
  if (draftExitTarget.value === "progress") draftExitTarget.value = "";
  restoreProjectDialogFocus(trigger);
}

function requestCloseProgressLog() {
  if (saving.value || draftExitTarget.value) return;
  if (progressLogDirty.value) draftExitTarget.value = "progress";
  else closeProgressLog();
}

async function saveProgressLog() {
  const project = selectedProject.value;
  if (!project || projectLocked.value || !progressLogDraft.title.trim() || saving.value) return;
  saving.value = true;
  try {
    const log = await createProgressLog(project.id, {
      title: progressLogDraft.title.trim(),
      content: progressLogDraft.content.trim(),
      stageId: project.stages?.[project.stageIndex]?.id || undefined,
    });
    project.progressLogs = [{ ...log, createdAt: log.createdAt || new Date().toISOString(), actor: log.actor || project.owner }, ...(project.progressLogs || [])];
    closeProgressLog();
    centerLatestProjectProgressStageIfVisible();
    notify("进展日志已添加");
  } catch (error) {
    notify(toErrorMessage(error, "进展日志保存失败"));
  } finally {
    saving.value = false;
  }
}

function openOutput(output = null) {
  if (projectLocked.value) return;
  outputDialogTrigger = document.activeElement;
  outputEditing.value = output;
  Object.assign(outputDraft, {
    outputKey: output?.outputKey || `output-${Date.now()}`,
    name: output?.name || "",
    resultText: output?.resultText || "",
    isRequired: output?.isRequired !== false,
  });
  outputDraftSnapshot.value = dialogDraftSnapshot(outputDraft);
  outputOpen.value = true;
}

function closeOutput() {
  const trigger = outputDialogTrigger;
  outputOpen.value = false;
  outputEditing.value = null;
  outputDraftSnapshot.value = "";
  outputDialogTrigger = null;
  if (draftExitTarget.value === "output") draftExitTarget.value = "";
  restoreProjectDialogFocus(trigger);
}

function requestCloseOutput() {
  if (saving.value || draftExitTarget.value) return;
  if (outputDraftDirty.value) draftExitTarget.value = "output";
  else closeOutput();
}

function outputStage(output) {
  return (selectedProject.value?.stages || []).find((stage) => (
    (stage.outputs || []).some((item) => sameId(item.id, output?.id))
  )) || selectedStage.value;
}

async function openOutputLink(output, link = null, trigger = document.activeElement) {
  if (projectLocked.value || !output?.id || outputLinkOpen.value) return;
  outputLinkDialogTrigger = trigger;
  outputLinkTarget.value = output;
  outputLinkEditing.value = link;
  Object.assign(outputLinkDraft, {
    name: link?.name || "",
    url: link?.url || "",
  });
  outputLinkDraftSnapshot.value = dialogDraftSnapshot(outputLinkDraft);
  outputLinkOpen.value = true;
  await nextTick();
  outputLinkUrlInput.value?.focus?.({ preventScroll: true });
}

function closeOutputLink() {
  const trigger = outputLinkDialogTrigger;
  outputLinkOpen.value = false;
  outputLinkEditing.value = null;
  outputLinkTarget.value = null;
  outputLinkDraft.name = "";
  outputLinkDraft.url = "";
  outputLinkDraftSnapshot.value = "";
  outputLinkDialogTrigger = null;
  if (draftExitTarget.value === "outputLink") draftExitTarget.value = "";
  restoreProjectDialogFocus(trigger);
}

function requestCloseOutputLink() {
  if (saving.value || draftExitTarget.value) return;
  if (outputLinkDraftDirty.value) draftExitTarget.value = "outputLink";
  else closeOutputLink();
}

function replaceOutputLink(output, link) {
  output.links = Array.isArray(output.links) ? output.links : [];
  const index = output.links.findIndex((item) => sameId(item.id, link.id));
  if (index >= 0) output.links.splice(index, 1, link);
  else output.links.push(link);
  output.links.sort((left, right) => (
    Number(left.sortOrder ?? 0) - Number(right.sortOrder ?? 0)
    || Number(left.id ?? 0) - Number(right.id ?? 0)
  ));
}

async function saveOutputLink() {
  const project = selectedProject.value;
  const output = outputLinkTarget.value;
  const stage = outputStage(output);
  if (!project || projectLocked.value || !stage?.id || !output?.id || saving.value || !validProjectOutputLink(outputLinkDraft.url)) return;
  saving.value = true;
  try {
    const payload = {
      name: outputLinkDraft.name.trim(),
      url: outputLinkDraft.url.trim(),
    };
    const editing = outputLinkEditing.value;
    const saved = editing?.id
      ? await updateStageOutputLink(project.id, stage.id, output.id, editing.id, payload)
      : await createStageOutputLink(project.id, stage.id, output.id, payload);
    replaceOutputLink(output, saved);
    closeOutputLink();
    notify(editing?.id ? "成果链接已更新" : "成果链接已添加");
  } catch (error) {
    notify(toErrorMessage(error, "成果链接保存失败"));
  } finally {
    saving.value = false;
  }
}

async function removeOutputLink(output, link) {
  const project = selectedProject.value;
  const stage = outputStage(output);
  if (!project || projectLocked.value || !stage?.id || !output?.id || !link?.id || saving.value) return;
  saving.value = true;
  try {
    await deleteStageOutputLink(project.id, stage.id, output.id, link.id);
    output.links = (output.links || []).filter((item) => !sameId(item.id, link.id));
    notify("成果链接已删除");
  } catch (error) {
    notify(toErrorMessage(error, "成果链接删除失败"));
  } finally {
    saving.value = false;
  }
}

function replaceStageOutput(output) {
  const stage = selectedProject.value?.stages?.find((item) => Number(item.id) === Number(output.projectStageId))
    || selectedStage.value;
  if (!stage) return;
  stage.outputs = stage.outputs || [];
  const index = stage.outputs.findIndex((item) => (
    (output.id && Number(item.id) === Number(output.id))
    || (output.outputKey && item.outputKey === output.outputKey)
  ));
  if (index >= 0) stage.outputs[index] = output;
  else stage.outputs.push(output);
}

async function saveOutput() {
  const project = selectedProject.value;
  const stage = selectedStage.value;
  if (!project || projectLocked.value || !stage?.id || !outputDraft.name.trim() || saving.value) return;
  saving.value = true;
  try {
    const isEditing = Boolean(outputEditing.value?.id);
    const payload = {
      outputKey: outputDraft.outputKey.trim(),
      name: outputDraft.name.trim(),
      resultText: outputDraft.resultText.trim(),
      isRequired: outputDraft.isRequired,
    };
    const output = isEditing
      ? await updateStageOutput(project.id, stage.id, outputEditing.value.id, payload)
      : await createStageOutput(project.id, stage.id, payload);
    replaceStageOutput({
      ...output,
      projectStageId: stage.id,
      links: output.links || outputEditing.value?.links || [],
      attachments: output.attachments || outputEditing.value?.attachments || [],
    });
    closeOutput();
    notify(isEditing ? "阶段成果已更新" : "阶段成果已创建");
  } catch (error) {
    notify(toErrorMessage(error, "阶段成果保存失败"));
  } finally {
    saving.value = false;
  }
}

async function saveOutputResult(output, event) {
  const project = selectedProject.value;
  const stage = selectedStage.value;
  const value = String(event.target.value || "").trim();
  if (!project || projectLocked.value || !stage?.id || saving.value || (!output.id && !value)) return;
  const payload = {
    outputKey: output.outputKey,
    name: output.name,
    resultText: value,
    isRequired: output.isRequired !== false,
  };
  saving.value = true;
  try {
    const saved = output.id
      ? await updateStageOutput(project.id, stage.id, output.id, payload)
      : await createStageOutput(project.id, stage.id, payload);
    replaceStageOutput({
      ...saved,
      projectStageId: stage.id,
      links: saved.links || output.links || [],
      attachments: saved.attachments || output.attachments || [],
    });
    notify("成果说明已保存");
  } catch (error) {
    notify(toErrorMessage(error, "成果说明保存失败"));
  } finally {
    saving.value = false;
  }
}

async function submitOutput(output) {
  const project = selectedProject.value;
  const stage = selectedStage.value;
  if (!project || projectLocked.value || !stage?.id || !output?.id || output.submittedAt || saving.value) return;
  saving.value = true;
  try {
    const saved = await updateStageOutput(project.id, stage.id, output.id, {
      outputKey: output.outputKey,
      name: output.name,
      resultText: output.resultText || "",
      isRequired: output.isRequired !== false,
      submitted: true,
    });
    replaceStageOutput({
      ...saved,
      projectStageId: stage.id,
      links: saved.links || output.links || [],
      attachments: saved.attachments || output.attachments || [],
    });
    notify("阶段成果已提交");
  } catch (error) {
    notify(toErrorMessage(error, "阶段成果提交失败"));
  } finally {
    saving.value = false;
  }
}

async function removeOutput(output) {
  const project = selectedProject.value;
  const stage = selectedStage.value;
  if (!project || projectLocked.value || !stage?.id || !output?.id || saving.value) return;
  if (outputAttachmentBusy(output)) {
    notify("该成果仍有附件正在上传，请先取消或等待上传完成");
    return;
  }
  if (!window.confirm(`确认删除成果“${output.name}”？`)) return;
  saving.value = true;
  try {
    await deleteStageOutput(project.id, stage.id, output.id);
    stage.outputs = (stage.outputs || []).filter((item) => Number(item.id) !== Number(output.id));
    notify("阶段成果已删除");
  } catch (error) {
    notify(toErrorMessage(error, "阶段成果删除失败"));
  } finally {
    saving.value = false;
  }
}

function enqueueOutputAttachments(output, files) {
  if (!files.length || projectLocked.value || !output?.id || outputAttachmentBusy(output)) return;
  const validFiles = acceptedAttachmentFiles(files, notify);
  if (!validFiles.length) return;
  const outputId = output.id;
  attachmentUploadQueue.enqueueMany(validFiles, {
    entityType: "stageOutput",
    entityId: outputId,
    category: "stage-output",
    targetLabel: output.name || String(outputId),
  });
  notify(validFiles.length > 1 ? `${validFiles.length} 个成果附件已加入上传队列` : "成果附件已加入上传队列");
}

function uploadOutputAttachment(output, event) {
  const files = Array.from(event.target.files || []);
  event.target.value = "";
  enqueueOutputAttachments(output, files);
}

function pasteOutputAttachments(output, event) {
  event.preventDefault();
  const files = clipboardAttachmentFiles(event.clipboardData);
  if (!files.length) {
    notify("剪贴板中没有可上传的附件");
    return;
  }
  enqueueOutputAttachments(output, files);
}

function normalizeParticipantEmployee(item) {
  const userId = String(item?.userId ?? item?.user_id ?? item?.id ?? "").trim();
  if (!userId || item?.isExternal || isExternalPersonId(userId)) return null;
  const departments = Array.isArray(item?.departments) ? item.departments : [];
  return {
    userId,
    name: String(item?.rawName || item?.name || userId).trim() || userId,
    avatarUrl: String(item?.avatarUrl || item?.avatar_url || ""),
    pinyinInitials: String(item?.pinyinInitials || item?.pinyin_initials || "").toLowerCase(),
    departmentText: departments
      .map((department) => String(department?.name || department?.deptId || department?.id || "").trim())
      .filter(Boolean)
      .join(" / ") || "未分配部门",
  };
}

function participantInitial(item) {
  return String(item?.name || item?.userId || "?").slice(0, 1);
}

function isProjectOwnerUser(userId) {
  return Boolean(selectedProject.value?.ownerUserId) && sameId(selectedProject.value.ownerUserId, userId);
}

async function openParticipantPicker() {
  const project = selectedProject.value;
  if (!project || !canManageSelectedParticipants.value || saving.value) return;
  participantDialogTrigger = document.activeElement;
  selectedParticipantUserIds.value = (project.participants || [])
    .map((participant) => String(participant.userId || "").trim())
    .filter(Boolean);
  participantSnapshot.value = dialogDraftSnapshot(sortedDialogIds(selectedParticipantUserIds.value));
  participantSearch.value = "";
  participantPickerOpen.value = true;
  participantDirectoryReady.value = false;
  participantDirectoryError.value = "";
  await loadParticipantDirectory(project);
}

async function loadParticipantDirectory(project = selectedProject.value) {
  if (!project || participantPickerLoading.value) return;
  participantPickerLoading.value = true;
  participantDirectoryReady.value = false;
  participantDirectoryError.value = "";
  const generation = ++participantDirectoryGeneration;
  const identity = taskCreateIdentity.value;
  const isCurrent = () => generation === participantDirectoryGeneration && participantPickerOpen.value
    && identity === taskCreateIdentity.value && sameId(project.id, selectedProject.value?.id);
  try {
    const directory = await listEmployeeDirectory({ purpose: "assignment" });
    if (!isCurrent()) return;
    participantEmployees.value = directory.items
      .map(normalizeParticipantEmployee)
      .filter(Boolean)
      .sort((left, right) => left.name.localeCompare(right.name, "zh-CN"));
    participantOrgRevision.value = directory.orgRevision;
    const activeUserIds = new Set(participantEmployees.value.map((employee) => employee.userId));
    selectedParticipantUserIds.value = selectedParticipantUserIds.value.filter(
      (userId) => activeUserIds.has(userId) || isProjectOwnerUser(userId),
    );
    const ownerUserId = String(project.ownerUserId || "").trim();
    if (ownerUserId && !isExternalPersonId(ownerUserId) && !selectedParticipantUserIds.value.includes(ownerUserId)) {
      selectedParticipantUserIds.value.unshift(ownerUserId);
    }
    participantSnapshot.value = dialogDraftSnapshot(sortedDialogIds(selectedParticipantUserIds.value));
    participantDirectoryReady.value = true;
  } catch (error) {
    if (!isCurrent()) return;
    participantEmployees.value = [];
    participantOrgRevision.value = 0;
    participantDirectoryError.value = toErrorMessage(error, "人员目录加载失败");
    notify(participantDirectoryError.value);
  } finally {
    if (isCurrent()) participantPickerLoading.value = false;
  }
}

function closeParticipantPicker() {
  ++participantDirectoryGeneration;
  const trigger = participantDialogTrigger;
  participantPickerOpen.value = false;
  participantPickerLoading.value = false;
  participantDirectoryReady.value = false;
  participantDirectoryError.value = "";
  participantEmployees.value = [];
  participantSearch.value = "";
  participantOrgRevision.value = 0;
  selectedParticipantUserIds.value = [];
  participantSnapshot.value = "";
  participantDialogTrigger = null;
  if (draftExitTarget.value === "participant") draftExitTarget.value = "";
  restoreProjectDialogFocus(trigger);
}

function requestCloseParticipantPicker() {
  if (saving.value || draftExitTarget.value) return;
  if (participantDirty.value) draftExitTarget.value = "participant";
  else closeParticipantPicker();
}

async function saveProjectParticipants() {
  const project = selectedProject.value;
  if (!project || !canManageSelectedParticipants.value || saving.value) return;
  if (!participantDirectoryReady.value) {
    notify("人员目录尚未加载成功，请重试后再保存");
    return;
  }
  saving.value = true;
  try {
    replaceProject(await replaceProjectParticipants(
      project.id,
      selectedParticipantUserIds.value,
      participantOrgRevision.value,
    ));
    closeParticipantPicker();
    notify("项目参与者已保存");
  } catch (error) {
    notify(toErrorMessage(error, "项目参与者保存失败"));
  } finally {
    saving.value = false;
  }
}

function mergeRequirementPickerItems(project, fetchedRequirements = []) {
  const linkedRequirements = projectRequirements(project);
  const byId = new Map(fetchedRequirements
    .filter((item) => projectRequirementLinkable(item, requirementWorkflow))
    .map((item) => [String(item.id), { ...item, historical: false }]));
  linkedRequirements.forEach((item) => {
    const candidate = byId.get(String(item.id));
    byId.set(String(item.id), {
      ...candidate,
      ...item,
      historical: !candidate,
    });
  });
  return [...byId.values()].sort((left, right) => (
    String(left.requirementNo || left.id).localeCompare(String(right.requirementNo || right.id), "zh-CN")
  ));
}

async function loadRequirementPickerItems(project) {
  const requestId = ++requirementPickerRequestId;
  requirementPickerLoading.value = true;
  requirementPickerError.value = "";
  try {
    const fetchedRequirements = await listRequirements();
    if (
      requestId !== requirementPickerRequestId
      || !requirementPickerOpen.value
      || !sameId(selectedProject.value?.id, project.id)
    ) return;
    requirementPickerItems.value = mergeRequirementPickerItems(project, fetchedRequirements);
  } catch (error) {
    if (requestId !== requirementPickerRequestId || !requirementPickerOpen.value) return;
    requirementPickerError.value = toErrorMessage(error, "硬件需求列表加载失败");
  } finally {
    if (requestId === requirementPickerRequestId) requirementPickerLoading.value = false;
  }
}

async function openRequirementPicker(event, mode = "linked") {
  const project = selectedProject.value;
  if (!project || projectManagementLocked.value || saving.value) return;
  requirementPickerMode.value = mode;
  const linkedIds = projectRequirements(project)
    .map((item) => normalizeRequirementId(item.id))
    .filter((id) => id !== null);
  initialRequirementIds.value = [...linkedIds];
  selectedRequirementIds.value = [...linkedIds];
  requirementPickerItems.value = mergeRequirementPickerItems(project);
  requirementPickerError.value = "";
  requirementSearch.value = "";
  requirementPickerTrigger = event?.currentTarget || document.activeElement;
  requirementPickerOpen.value = true;
  await nextTick();
  requirementSearchInput.value?.focus();
  await loadRequirementPickerItems(project);
}

function retryRequirementPicker() {
  const project = selectedProject.value;
  if (project && !requirementPickerLoading.value) loadRequirementPickerItems(project);
}

function closeRequirementPicker() {
  requirementPickerRequestId += 1;
  requirementPickerOpen.value = false;
  unlinkRequirementConfirmOpen.value = false;
  requirementPickerLoading.value = false;
  requirementPickerError.value = "";
  requirementPickerItems.value = [];
  requirementSearch.value = "";
  initialRequirementIds.value = [];
  selectedRequirementIds.value = [];
  const trigger = requirementPickerTrigger;
  requirementPickerTrigger = null;
  if (typeof pendingDraftLeaveAction !== "function") nextTick(() => trigger?.focus?.());
  if (draftExitTarget.value === "requirement") draftExitTarget.value = "";
}

function requestCloseRequirementPicker() {
  if (saving.value || draftExitTarget.value || unlinkRequirementConfirmOpen.value) return;
  if (requirementLinksChanged.value) draftExitTarget.value = "requirement";
  else closeRequirementPicker();
}

function saveRequirementLinks() {
  if (!requirementLinksChanged.value) {
    closeRequirementPicker();
    return;
  }
  if (removedRequirementIds.value.length) {
    unlinkRequirementConfirmOpen.value = true;
    return;
  }
  return persistRequirementLinks();
}

async function persistRequirementLinks() {
  const project = selectedProject.value;
  if (!project || projectManagementLocked.value || saving.value) return;
  const removedCount = removedRequirementIds.value.length;
  const addedCount = addedRequirementIds.value.length;
  const finalRequirementIds = [...selectedRequirementIds.value];
  saving.value = true;
  try {
    replaceProject(await linkProjectRequirements(project.id, finalRequirementIds));
    closeRequirementPicker();
    notify(`硬件需求关联已保存：新增 ${addedCount} 条，取消 ${removedCount} 条`);
    completeDraftLeave();
  } catch (error) {
    notify(toErrorMessage(error, "关联硬件需求保存失败"));
  } finally {
    saving.value = false;
  }
}

function cancelUnlinkRequirement() {
  unlinkRequirementConfirmOpen.value = false;
}

function continueRequirementUnlink() {
  cancelUnlinkRequirement();
  pendingDraftLeaveAction = null;
}

function confirmUnlinkRequirement() {
  unlinkRequirementConfirmOpen.value = false;
  persistRequirementLinks();
}

function mergeSoftwareDefectPickerItems(project, fetchedDefects = []) {
  const linkedDefects = projectSoftwareDefects(project);
  const candidates = fetchedDefects.filter((item) => projectMatchesRequirementScope(item, project, { requireActive: true }));
  const byId = new Map(candidates.map((item) => [String(item.id), { ...item, historical: false }]));
  linkedDefects.forEach((item) => {
    const candidate = byId.get(String(item.id));
    byId.set(String(item.id), {
      ...candidate,
      ...item,
      historical: !candidate,
    });
  });
  return [...byId.values()].sort((left, right) => (
    String(left.defectNo || left.id).localeCompare(String(right.defectNo || right.id), "zh-CN")
  ));
}

async function loadSoftwareDefectPickerItems(project) {
  const requestId = ++softwareDefectPickerRequestId;
  softwareDefectPickerLoading.value = true;
  softwareDefectPickerError.value = "";
  try {
    const fetchedDefects = await listSoftwareDefects();
    if (
      requestId !== softwareDefectPickerRequestId
      || !softwareDefectPickerOpen.value
      || !sameId(selectedProject.value?.id, project.id)
    ) return;
    softwareDefectPickerItems.value = mergeSoftwareDefectPickerItems(project, fetchedDefects);
  } catch (error) {
    if (requestId !== softwareDefectPickerRequestId || !softwareDefectPickerOpen.value) return;
    softwareDefectPickerError.value = toErrorMessage(error, "软件需求列表加载失败");
  } finally {
    if (requestId === softwareDefectPickerRequestId) softwareDefectPickerLoading.value = false;
  }
}

async function openSoftwareDefectPicker(event, mode = "linked") {
  const project = selectedProject.value;
  if (!project || projectManagementLocked.value || saving.value) return;
  softwareDefectPickerMode.value = mode;
  const linkedIds = projectSoftwareDefects(project)
    .map((item) => normalizeRequirementId(item.id))
    .filter((id) => id !== null);
  initialSoftwareDefectIds.value = [...linkedIds];
  selectedSoftwareDefectIds.value = [...linkedIds];
  softwareDefectPickerItems.value = mergeSoftwareDefectPickerItems(project);
  softwareDefectPickerError.value = "";
  softwareDefectSearch.value = "";
  softwareDefectPickerTrigger = event?.currentTarget || document.activeElement;
  softwareDefectPickerOpen.value = true;
  await nextTick();
  softwareDefectSearchInput.value?.focus();
  await loadSoftwareDefectPickerItems(project);
}

function retrySoftwareDefectPicker() {
  const project = selectedProject.value;
  if (project && !softwareDefectPickerLoading.value) loadSoftwareDefectPickerItems(project);
}

function closeSoftwareDefectPicker() {
  softwareDefectPickerRequestId += 1;
  softwareDefectPickerOpen.value = false;
  unlinkSoftwareDefectConfirmOpen.value = false;
  softwareDefectPickerLoading.value = false;
  softwareDefectPickerError.value = "";
  softwareDefectPickerItems.value = [];
  softwareDefectSearch.value = "";
  initialSoftwareDefectIds.value = [];
  selectedSoftwareDefectIds.value = [];
  const trigger = softwareDefectPickerTrigger;
  softwareDefectPickerTrigger = null;
  if (typeof pendingDraftLeaveAction !== "function") nextTick(() => trigger?.focus?.());
  if (draftExitTarget.value === "softwareDefect") draftExitTarget.value = "";
}

function requestCloseSoftwareDefectPicker() {
  if (saving.value || draftExitTarget.value || unlinkSoftwareDefectConfirmOpen.value) return;
  if (softwareDefectLinksChanged.value) draftExitTarget.value = "softwareDefect";
  else closeSoftwareDefectPicker();
}

function saveSoftwareDefectLinks() {
  if (!softwareDefectLinksChanged.value) {
    closeSoftwareDefectPicker();
    return;
  }
  if (removedSoftwareDefectIds.value.length) {
    unlinkSoftwareDefectConfirmOpen.value = true;
    return;
  }
  return persistSoftwareDefectLinks();
}

async function persistSoftwareDefectLinks() {
  const project = selectedProject.value;
  if (!project || projectManagementLocked.value || saving.value) return;
  const removedCount = removedSoftwareDefectIds.value.length;
  const addedCount = addedSoftwareDefectIds.value.length;
  const finalIds = [...selectedSoftwareDefectIds.value];
  saving.value = true;
  try {
    replaceProject(await linkProjectSoftwareDefects(project.id, finalIds));
    closeSoftwareDefectPicker();
    notify(`软件需求关联已保存：新增 ${addedCount} 条，取消 ${removedCount} 条`);
    completeDraftLeave();
  } catch (error) {
    notify(toErrorMessage(error, "关联软件需求保存失败"));
  } finally {
    saving.value = false;
  }
}

function continueSoftwareDefectUnlink() {
  unlinkSoftwareDefectConfirmOpen.value = false;
  pendingDraftLeaveAction = null;
}

function confirmUnlinkSoftwareDefect() {
  unlinkSoftwareDefectConfirmOpen.value = false;
  persistSoftwareDefectLinks();
}

function openNewProject() {
  if (!canManageProjects.value) return;
  newProjectOpen.value = true;
}

async function handleProjectCreated(project) {
  projectWriteRevision += 1;
  projectListResource.invalidate();
  listState.loaded = true;
  projectListLoaded = true;
  filters.search = "";
  projectProgressFilter.value = [];
  const existingIndex = state.value.projects.findIndex((item) => sameId(item.id, project.id));
  if (existingIndex >= 0) state.value.projects.splice(existingIndex, 1);
  state.value.projects.unshift(projectCardSummary(project));
  typeView.value = project.type;
  newProjectOpen.value = false;
  await openProject(project, { refresh: false });
  notify("项目已创建");
}

function closeProject() {
  if (projectCommentRef.value?.requestLeave(closeProject)) return;
  if (weeklyReportPanelRef.value?.requestLeave(closeProject)) return;
  if (weeklyReportDialogRef.value?.requestLeave(closeProject)) return;
  if (taskGroupForm.open && requestLeave(closeProject)) return;
  if (saving.value) return;
  if (taskCreateOpen.value && taskCreateDialogRef.value?.requestLeave(closeProject)) return;
  projectOpenRequestId += 1;
  detailLoading.value = false;
  if (!detailOnly) replaceProjectDetailUrl();
  clearProjectTaskDrag();
  projectDrawerOpen.value = false;
  advanceConfirmOpen.value = false;
  deleteConfirmOpen.value = false;
  cancelUnlinkRequirement();
  rollbackOpen.value = false;
  rollbackReason.value = "";
  closeRequirementPicker();
  closeSoftwareDefectPicker();
  closeParticipantPicker();
  closeTask();
  closeOutputLink();
  closeOutput();
  cancelProjectProgressCenter();
  draftExitTarget.value = "";
}

function handleProjectDrawerAfterLeave() {
  if (projectDrawerOpen.value) return;
  const closedProjectId = selectedProjectId.value;
  selectedProjectId.value = "";
  projectDetailRecord.value = null;
  if (detailOnly) emit("close-detail");
  else nextTick(() => restoreProjectListFocus(closedProjectId));
}

function handleProjectBackdropClick() {
  closeProject();
}

async function saveProjectChanges(changes, message) {
  const project = selectedProject.value;
  if (!project || projectManagementLocked.value || saving.value) return;
  const previous = Object.fromEntries(Object.keys(changes).map((key) => [key, project[key]]));
  Object.assign(project, changes);
  saving.value = true;
  try {
    replaceProject(await updateProject(project.id, project));
    notify(message || "项目已保存");
  } catch (error) {
    Object.assign(project, previous);
    notify(toErrorMessage(error, "项目保存失败"));
  } finally {
    saving.value = false;
  }
}

async function saveProjectContentChanges(changes, message) {
  const project = selectedProject.value;
  if (!project || projectLocked.value || saving.value) return;
  const previous = Object.fromEntries(Object.keys(changes).map((key) => [key, project[key]]));
  Object.assign(project, changes);
  saving.value = true;
  try {
    const saved = await (canManageSelectedProject.value ? updateProject : updateProjectContent)(project.id, project);
    replaceProject(saved);
    notify(message || "项目已保存");
  } catch (error) {
    Object.assign(project, previous);
    notify(toErrorMessage(error, "项目保存失败"));
  } finally {
    saving.value = false;
  }
}

function changeProjectStart(value) {
  saveProjectContentChanges({ start: value || "" }, "项目开始日期已更新");
}

function changeProjectDue(value) {
  saveProjectContentChanges({ due: value || "" }, "正式上市日期已更新");
}

async function saveProjectCardEditor() {
  const project = cardEditProject.value;
  if (!project || !cardEditOpen.value || saving.value || !cardEditDirty.value) return false;
  const kind = cardEditDraft.kind;
  if (kind !== "project-dates" || !projectCardCanEditContent(project)) return false;
  if (kind === "project-dates" && !cardEditProjectDatesValid.value) {
    cardEditError.value = cardEditProjectDateError.value;
    return false;
  }
  const requestId = ++cardEditSaveRequestId;
  const identity = taskCreateIdentity.value;
  const isCurrent = () => requestId === cardEditSaveRequestId && identity === taskCreateIdentity.value;
  cardEditError.value = "";
  saving.value = true;
  try {
    const changes = { start: cardEditDraft.start || "", due: cardEditDraft.due || "" };
    const completeProject = isProjectSummary(project) ? await getProject(project.id) : project;
    if (!isCurrent()) return false;
    if (!projectCardCanEditContent(completeProject)) {
      cardEditError.value = "项目编辑权限已变化，请刷新后重试。";
      return false;
    }
    const saved = await updateProjectContent(project.id, { ...completeProject, ...changes });
    if (!isCurrent()) return false;
    replaceProject(saved);
    notify("项目日期已更新");
    closeProjectCardEditor({ force: true });
    return true;
  } catch (error) {
    if (isCurrent()) cardEditError.value = toErrorMessage(error, "项目修改失败");
    return false;
  } finally {
    saving.value = false;
  }
}

async function runAutoSchedule(overwriteManual = false) {
  const project = selectedProject.value;
  if (!project || projectLocked.value || saving.value) return;
  saving.value = true;
  try {
    replaceProject(await autoScheduleProject(project.id, { overwriteManual }));
    autoScheduleConfirmOpen.value = false;
    notify("项目节点排期已更新");
  } catch (error) {
    notify(toErrorMessage(error, "自动排期失败"));
  } finally {
    saving.value = false;
  }
}

function requestAutoSchedule() {
  const project = selectedProject.value;
  if (!project || projectLocked.value || saving.value || !project.start || !project.due) return;
  if (projectStageRows(project).some((stage) => stage.plannedDueManual)) {
    autoScheduleConfirmOpen.value = true;
  } else {
    void runAutoSchedule();
  }
}

function changeProjectOwner(userId) {
  if (projectManagementLocked.value) return;
  const employee = employeeSelection(userId);
  saveProjectChanges({
    ownerUserId: employee.userId,
    owner: employee.name,
  }, "负责人已更新");
}

function hasCompleteProjectProductSelection(changes) {
  if (!changes || typeof changes !== "object") return false;
  if (changes.productSource == null) return true;
  if (changes.productSource === "archive") return Number(changes.productArchiveId) > 0;
  if (changes.productSource === "custom") return Number(changes.customProductId) > 0;
  return false;
}

function changeProjectProductSelection(changes) {
  if (!selectedProject.value || projectManagementLocked.value || saving.value) return;
  if (!hasCompleteProjectProductSelection(changes)) return;
  changeProjectProducts(projectProducts(changes));
}

async function changeProjectProducts(products) {
  const project = selectedProject.value;
  if (!project || projectManagementLocked.value || saving.value) return;
  const trigger = document.activeElement;
  saving.value = true;
  try {
    replaceProject(await updateProjectProducts(project.id, products));
    notify("项目关联产品已更新");
  } catch (error) {
    notify(toErrorMessage(error, "项目产品保存失败，请重试"));
  } finally {
    saving.value = false;
    nextTick(() => {
      if (trigger?.isConnected || selectedProject.value?.id !== project.id) return;
      const picker = projectProductsPickerRef.value;
      (Array.isArray(picker) ? picker[0] : picker)?.focus?.();
    });
  }
}

async function saveProject(message = "") {
  const project = selectedProject.value;
  if (!project || projectLocked.value || saving.value) return;
  saving.value = true;
  try {
    const saved = await (canManageSelectedProject.value ? updateProject : updateProjectContent)(project.id, project);
    replaceProject(saved);
    notify(message || "项目已保存");
  } catch (error) {
    notify(toErrorMessage(error, "项目保存失败"));
  } finally {
    saving.value = false;
  }
}

function replaceProject(project, { fromRead = false } = {}) {
  if (!fromRead) {
    projectWriteRevision += 1;
    projectListResource.invalidate();
    projectDetailRequests.delete(String(project.id));
  }
  const index = state.value.projects.findIndex((entry) => sameId(entry.id, project.id));
  const summary = detailOnly ? project : projectCardSummary(project);
  if (index >= 0) state.value.projects[index] = summary;
  else state.value.projects.push(summary);
  emit("project-saved", project);
  if (projectDrawerOpen.value && sameId(selectedProjectId.value, project.id)) {
    projectDetailRecord.value = project;
    selectedProjectId.value = project.id;
    selectedStageIndex.value = stageIndexOf(project, Math.min(selectedStageIndex.value, projectStageRows(project).length - 1));
    if (!detailOnly) replaceProjectDetailUrl(project.id, projectStageShareId(project, selectedStageIndex.value));
  }
}

function replaceTask(task) {
  const projects = projectSnapshots().filter((entry) => (
    sameId(entry.id, task.projectId) && !isProjectSummary(entry)
  ));
  projects.forEach((project) => {
    if (task.taskLayoutVersion) {
      const stage = project.stages.find(stage => sameId(stage.id, task.stageId));
      if (stage) stage.taskLayoutVersion = task.taskLayoutVersion;
    }
    const index = (project.tasks || []).findIndex((entry) => String(entry.id) === String(task.id));
    const nextTask = {
      ...task,
      stageIndex: task.stageIndex ?? (index >= 0 ? project.tasks[index].stageIndex : 0),
    };
    if (index >= 0) project.tasks[index] = nextTask;
    else project.tasks = [...(project.tasks || []), nextTask];
  });
}

function handleSupplementaryTaskCreated(task) {
  replaceTask(task);
  const project = projectSnapshots().find((entry) => sameId(entry.id, task.projectId) && !isProjectSummary(entry));
  if (project) publishProjectChange(project);
  emit("task-saved", task);
  notify("任务已添加");
}

async function toggleTask(task) {
  if (projectLocked.value || saving.value) return;
  const nextStatus = completed(task)
    ? taskWorkflow.activeStatus
    : taskWorkflow.completedStatus;
  if (!nextStatus) {
    notify("任务工作流配置不可用，请重试");
    return;
  }
  await updateTaskField(task, "status", nextStatus);
}

async function removeTask(task) {
  const project = selectedProject.value;
  if (!project || projectLocked.value || !task || task.fixed || !task.id || saving.value) return;
  if (taskAttachmentBusy(task)) {
    notify("该任务仍有附件正在上传，请先取消或等待上传完成");
    return;
  }
  if (!window.confirm(`确认删除任务“${task.name}”？`)) return;
  saving.value = true;
  try {
    const response = await deleteTaskApi(task.id);
    project.tasks = (project.tasks || []).filter((item) => !sameId(item.id, task.id));
    const stage = project.stages.find(stage => sameId(stage.id, task.stageId));
    if (stage && response.taskLayoutVersion) stage.taskLayoutVersion = response.taskLayoutVersion;
    notify("任务已删除");
  } catch (error) {
    notify(toErrorMessage(error, "任务删除失败"));
  } finally {
    saving.value = false;
  }
}

function incompleteRequiredStageOutputs(project, index) {
  return stageOutputRows(project, index).filter((output) => (
    output.isRequired !== false && !output.links?.length && !output.attachments?.length && !output.submittedAt
  ));
}

async function advanceProject() {
  const project = selectedProject.value;
  if (!project) return;
  if (projectLifecycleLocked.value) {
    notify("当前角色只能查看项目");
    return;
  }
  if (project.status === projectWorkflow.pausedStatus) { notify("暂停中的项目需要恢复后再推进"); return; }
  if ((projectWorkflow.completedStatuses || []).includes(project.status)) return;
  if (!projectStageRows(project).length) { notify("项目尚未配置节点"); return; }
  const incomplete = projectStageTaskRows(project, project.stageIndex)
    .filter((task) => !completed(task));
  if (incomplete.length) {
    notify(`当前阶段还有 ${incomplete.length} 个任务未完成`);
    selectProjectDetailTab("tasks");
    selectStage(project.stageIndex);
    return;
  }
  const incompleteOutputs = incompleteRequiredStageOutputs(project, project.stageIndex);
  if (incompleteOutputs.length) {
    notify(`当前阶段还有 ${incompleteOutputs.length} 项必填成果未上传`);
    selectProjectDetailTab("tasks");
    selectStage(project.stageIndex);
    stageContentTab.value = "outputs";
    return;
  }
  if (saving.value) return;
  advanceConfirmOpen.value = true;
}

async function confirmAdvanceProject() {
  advanceConfirmOpen.value = false;
  const project = selectedProject.value;
  if (!project || projectLifecycleLocked.value || saving.value) return;
  const completing = isLastProjectStage.value;
  saving.value = true;
  try {
    const savedProject = await advanceProjectApi(project.id);
    replaceProject(savedProject);
    centerLatestProjectProgressStageIfVisible();
    notify((projectWorkflow.completedStatuses || []).includes(savedProject.status) ? "项目已完成" : "项目节点已推进");
  } catch (error) {
    notify(toErrorMessage(error, completing ? "项目完成失败" : "项目推进失败"));
  } finally {
    saving.value = false;
  }
}

async function rollbackProject() {
  const project = selectedProject.value;
  if (!project || projectLifecycleLocked.value || project.status === projectWorkflow.pausedStatus) return;
  if (rollbackStageIndex.value >= project.stageIndex) { notify("请选择当前节点之前的阶段"); return; }
  if (saving.value) return;
  saving.value = true;
  try {
    const targetStage = projectStageRows(project)[rollbackStageIndex.value];
    replaceProject(await rollbackProjectApi(
      project.id,
      rollbackReason.value.trim() || `回退到第${Number(rollbackStageIndex.value) + 1}阶段`,
      targetStage?.id,
    ));
    rollbackOpen.value = false;
    rollbackReason.value = "";
    centerLatestProjectProgressStageIfVisible();
    notify("项目节点已回退");
  } catch (error) {
    notify(toErrorMessage(error, "项目回退失败"));
  } finally {
    saving.value = false;
  }
}

async function togglePause() {
  const project = selectedProject.value;
  if (!project || projectLifecycleLocked.value || (projectWorkflow.completedStatuses || []).includes(project.status)) return;
  if (saving.value) return;
  const paused = project.status !== projectWorkflow.pausedStatus;
  saving.value = true;
  try {
    replaceProject(await setProjectPaused(project.id, paused));
    notify(paused ? "项目已暂停" : "项目已恢复");
  } catch (error) {
    notify(toErrorMessage(error, paused ? "项目暂停失败" : "项目恢复失败"));
  } finally {
    saving.value = false;
  }
}

function requestDeleteProject() {
  if (!selectedProject.value || !canDeleteSelectedProject.value) return;
  if (projectHasPendingUploads(selectedProject.value)) {
    notify("该项目仍有附件正在上传，请先取消或等待上传完成");
    return;
  }
  if (saving.value) {
    notify("项目数据正在保存，请稍后再操作");
    return;
  }
  if (requestLeave(() => requestDeleteProject())) return;
  deleteConfirmOpen.value = true;
}

async function confirmDeleteProject() {
  const project = selectedProject.value;
  if (!project || !canDeleteSelectedProject.value || saving.value) return;
  if (projectHasPendingUploads(project)) {
    notify("该项目仍有附件正在上传，请先取消或等待上传完成");
    return;
  }
  saving.value = true;
  try {
    await deleteProjectApi(project.id);
    projectWriteRevision += 1;
    projectListResource.invalidate();
    projectDetailRequests.delete(String(project.id));
    state.value.projects = state.value.projects.filter((item) => !sameId(item.id, project.id));
    notify("项目已删除");
    saving.value = false;
    closeProject();
    if (detailOnly) {
      emit("project-deleted", project.id);
    }
  } catch (error) {
    notify(toErrorMessage(error, "项目删除失败"));
  } finally {
    saving.value = false;
  }
}

const projectListResource = createScheduleResource({
  state: listState,
  isActive: () => !disposed && !detailOnly && props.active,
  fetch: () => listProjectCards(),
  commit: (projects) => {
    state.value.projects = projects.map(projectCardSummary);
    for (const project of projects) {
      weeklyReportRefreshAt = Math.min(weeklyReportRefreshAt || Infinity, nextWeeklySyncAt(project.weeklyReport));
    }
    projectListLoaded = true;
    typeView.value = resolveProjectListType(typeView.value, projectListTypes.value);
    void nextTick(() => { if (!disposed && props.active) syncProjectDetailFromUrl(); });
  },
});

onBeforeUnmount(subscribeProjectChange((project) => replaceProject(project)));

onBeforeUnmount(subscribeRequirementProductChange((event) => {
  if (event.projectRequirementsChanged) return;
  projectWriteRevision += 1;
  projectOpenRequestId += 1;
  projectDetailRequests.clear();
  projectListResource.invalidate();
  detailLoading.value = false;
  if (event.classificationChanged) {
    if (props.active && !props.detailOnly) void loadData();
    return;
  }
  if (event.catalogProduct) {
    for (const project of projectSnapshots()) Object.assign(project, withCustomProductLocation(project, event.catalogProduct));
    if (props.active && !props.detailOnly) void loadData();
    return;
  }
  const sourceField = event.sourceKind === "hardware" ? "requirements" : "softwareDefects";
  const targetField = event.kind === "hardware" ? "requirements" : "softwareDefects";
  for (const project of projectSnapshots()) {
    const previous = (project[sourceField] || []).find((item) => sameId(item.id, event.sourceId));
    if (previous) {
      project[sourceField] = project[sourceField].filter((item) => !sameId(item.id, event.sourceId));
      project[targetField] = [{ ...previous, ...event.item }, ...(project[targetField] || []).filter((item) => !sameId(item.id, event.id))];
      project.requirementIds = (project.requirements || []).map((item) => item.id);
      project.softwareDefectIds = (project.softwareDefects || []).map((item) => item.id);
    }
    for (const task of project.tasks || []) {
      task.requirements = (task.requirements || []).map((item) => (
        (item.kind || "hardware") === event.sourceKind && sameId(item.id, event.sourceId)
          ? { ...item, id: event.id, kind: event.kind, title: event.item.title, requirementNo: event.item.requirementNo || event.item.defectNo }
          : item
      ));
    }
  }
}));

function retryProjectMetadata() {
  return loadMetadata({ force: true }).catch(() => {});
}

function retryProjectTemplates() {
  return loadProjectTemplateSummaries({ force: true }).catch(() => {});
}

async function loadDetailDirectories({ force = false } = {}) {
  directoryLoading.value = true;
  try {
    await loadDirectories({ force });
    directoryLoadError.value = "";
  } catch (error) {
    directoryLoadError.value = toErrorMessage(error, "组织和产品目录加载失败");
  } finally {
    directoryLoading.value = false;
  }
}

function loadData() {
  void loadMetadata().catch(() => {});
  if (canViewTemplates.value) void retryProjectTemplates();
  return projectListResource.load();
}

watch(
  projectLifecyclePeriodFilterOptions,
  (options) => {
    filters.templateLifecycle = projectLifecyclePeriodFilterValue(
      filters.templateLifecycle,
      options,
    );
  },
  { immediate: true },
);

watch(projectListTypes, (types) => {
  typeView.value = resolveProjectListType(typeView.value, types);
});

function continueDraftEditing() {
  draftExitTarget.value = "";
  pendingDraftLeaveAction = null;
}

function completeDraftLeave() {
  const leaveAction = pendingDraftLeaveAction;
  pendingDraftLeaveAction = null;
  if (typeof leaveAction === "function") leaveAction();
}

function restoreProjectDialogFocus(trigger) {
  if (typeof pendingDraftLeaveAction === "function") return;
  if (trigger?.isConnected) nextTick(() => trigger.focus?.());
}

function discardDraftChanges() {
  const target = draftExitTarget.value;
  draftExitTarget.value = "";
  if (target === "taskGroup") closeTaskGroupForm();
  else if (target === "task") closeTask();
  else if (target === "cardEdit") closeProjectCardEditor();
  else if (target === "reschedule") closeProjectReschedule();
  else if (target === "progress") closeProgressLog();
  else if (target === "output") closeOutput();
  else if (target === "outputLink") closeOutputLink();
  else if (target === "participant") closeParticipantPicker();
  else if (target === "requirement") closeRequirementPicker();
  else if (target === "softwareDefect") closeSoftwareDefectPicker();
  completeDraftLeave();
}

async function saveDraftChanges() {
  const target = draftExitTarget.value;
  if (target === "reschedule") return;
  draftExitTarget.value = "";
  if (target === "taskGroup") await saveTaskGroupForm();
  else if (target === "task") await saveTask();
  else if (target === "cardEdit") await saveProjectCardEditor();
  else if (target === "progress") await saveProgressLog();
  else if (target === "output") await saveOutput();
  else if (target === "outputLink") await saveOutputLink();
  else if (target === "participant") await saveProjectParticipants();
  else if (target === "requirement") await saveRequirementLinks();
  else if (target === "softwareDefect") await saveSoftwareDefectLinks();
  const closed = {
    taskGroup: !taskGroupForm.open,
    task: !taskModalOpen.value,
    cardEdit: !cardEditOpen.value,
    progress: !progressLogOpen.value,
    output: !outputOpen.value,
    outputLink: !outputLinkOpen.value,
    participant: !participantPickerOpen.value,
    requirement: !requirementPickerOpen.value,
    softwareDefect: !softwareDefectPickerOpen.value,
  }[target];
  if (closed) completeDraftLeave();
}

function pendingDraftTarget() {
  if (taskGroupDirty.value) return "taskGroup";
  if (rescheduleDirty.value) return "reschedule";
  if (cardEditDirty.value) return "cardEdit";
  if (outputLinkDraftDirty.value) return "outputLink";
  if (outputDraftDirty.value) return "output";
  if (participantDirty.value) return "participant";
  if (requirementLinksChanged.value) return "requirement";
  if (softwareDefectLinksChanged.value) return "softwareDefect";
  if (progressLogDirty.value) return "progress";
  if (taskDraftDirty.value) return "task";
  return "";
}

function requestLeave(action) {
  if (projectCommentRef.value?.requestLeave(action)) return true;
  if (weeklyReportDialogRef.value?.requestLeave(action)) return true;
  if (weeklyReportPanelRef.value?.requestLeave(action)) return true;
  if (projectRequirementsDialogRef.value?.hasPendingChanges?.()) {
    return projectRequirementsDialogRef.value.requestLeave(action);
  }
  if (taskLayoutBusy.value) return true;
  if (taskGroupMoveDialog.open) {
    if (saving.value) return true;
    closeTaskGroupMoveDialog();
  }
  if (taskGroupForm.open) {
    if (saving.value || draftExitTarget.value) return true;
    if (taskGroupDirty.value) {
      pendingDraftLeaveAction = action;
      draftExitTarget.value = "taskGroup";
      return true;
    }
    closeTaskGroupForm();
  }
  if (taskGroupDelete.value) return true;
  if (templateSyncOpen.value) return templateSyncRef.value?.requestLeave(action) ?? true;
  if (rescheduleOpen.value) {
    if (saving.value || draftExitTarget.value) return true;
    if (rescheduleDirty.value) {
      pendingDraftLeaveAction = action;
      draftExitTarget.value = "reschedule";
      return true;
    }
    closeProjectReschedule();
    return false;
  }
  if (projectCardRiskDialogOpen.value) {
    if (saving.value || draftExitTarget.value) return true;
    closeProjectCardRiskDialog();
    return false;
  }
  if (cardEditOpen.value) {
    if (saving.value || draftExitTarget.value) return true;
    if (cardEditDirty.value) {
      pendingDraftLeaveAction = action;
      draftExitTarget.value = "cardEdit";
      return true;
    }
    closeProjectCardEditor();
    return false;
  }
  if (taskCreateOpen.value) return taskCreateDialogRef.value?.requestLeave(action) ?? true;
  if (projectCreateDialogRef.value?.hasPendingChanges?.()) {
    return projectCreateDialogRef.value.requestLeave?.(action) ?? false;
  }
  if (
    saving.value
    || draftExitTarget.value
    || unlinkRequirementConfirmOpen.value
    || unlinkSoftwareDefectConfirmOpen.value
  ) return false;
  const target = pendingDraftTarget();
  if (!target) return false;
  pendingDraftLeaveAction = action;
  draftExitTarget.value = target;
  return true;
}

function handleKeydown(event) {
  if (event.key !== "Escape" || event.defaultPrevented) return;
  if (projectComment.value || projectRequirementsDialogOpen.value || weeklyReportDialogOpen.value) return;
  if (templateSyncOpen.value) return;
  if (taskGroupMoveDialog.open) {
    requestCloseTaskGroupMoveDialog();
    event.preventDefault();
    event.stopImmediatePropagation();
    return;
  }
  if (taskCreateOpen.value || taskGroupDelete.value) return;
  if (draftExitTarget.value || unlinkRequirementConfirmOpen.value || unlinkSoftwareDefectConfirmOpen.value) return;
  if (taskGroupForm.open) requestCloseTaskGroupForm();
  else if (rescheduleOpen.value) requestCloseProjectReschedule();
  else if (projectCardRiskDialogOpen.value) requestCloseProjectCardRiskDialog();
  else if (cardEditOpen.value) requestCloseProjectCardEditor();
  else if (outputLinkOpen.value) requestCloseOutputLink();
  else if (outputOpen.value) requestCloseOutput();
  else if (participantPickerOpen.value) requestCloseParticipantPicker();
  else if (softwareDefectPickerOpen.value) requestCloseSoftwareDefectPicker();
  else if (requirementPickerOpen.value) requestCloseRequirementPicker();
  else if (progressLogOpen.value) requestCloseProgressLog();
  else if (taskModalOpen.value) requestCloseTask();
  else if (selectedProject.value) closeProject();
  else return;
  event.preventDefault();
  event.stopImmediatePropagation();
}

function handleProjectDetailPopState() {
  // The workspace navigation owner restores history and asks the exposed leave guard.
  if (taskCreateDialogRef.value?.hasPendingChanges?.()) return;
  if (taskCreateOpen.value && taskCreateDialogRef.value?.requestLeave(syncProjectDetailFromUrl)) return;
  if (saving.value || pendingDraftTarget()) return;
  syncProjectDetailFromUrl();
}

function openProjectRequirements(project) {
  if (projectCommentRef.value?.requestLeave(() => openProjectRequirements(project))) return;
  if (!project?.id) return;
  projectRequirementsDialogProject.value = project;
  projectRequirementsDialogOpen.value = true;
}

function projectRequirementCount(project) {
  return (Array.isArray(project?.requirementIds) ? project.requirementIds.length : 0)
    + (Array.isArray(project?.softwareDefectIds) ? project.softwareDefectIds.length : 0);
}

watch(
  taskCreateIdentity,
  () => {
    closeProjectComment();
    weeklyReportDialogOpen.value = false;
    weeklyReportReadGeneration += 1;
    templateSyncOpen.value = false;
    closeParticipantPicker();
  },
);

watch(
  () => props.active,
  (active) => {
    if (!active) {
      closeProjectComment();
      weeklyReportDialogOpen.value = false;
      weeklyReportReadGeneration += 1;
      // Desktop requirement links enter this cached board. Close its drawer
      // when history returns to the requirement page; its Teleport otherwise
      // remains visible above the now inactive workspace.
      if (!detailOnly) closeProject();
      templateSyncOpen.value = false;
      closeParticipantPicker();
      taskCreateOpen.value = false;
      projectListResource.invalidate();
      projectOpenRequestId += 1;
      projectDetailRequests.clear();
      detailLoading.value = false;
    } else if (!detailOnly) {
      void loadData();
      syncProjectDetailFromUrl();
    }
  },
  { immediate: true },
);

defineExpose({
  hasPendingChanges: () => Boolean(
    saving.value
    || rescheduleDirty.value
    || cardEditDirty.value
    || pendingDraftTarget()
    || taskCreateDialogRef.value?.hasPendingChanges?.()
    || projectCreateDialogRef.value?.hasPendingChanges?.()
    || templateSyncRef.value?.hasPendingChanges?.()
    || projectRequirementsDialogRef.value?.hasPendingChanges?.()
    || projectCommentRef.value?.hasPendingChanges?.()
    || weeklyReportDialogRef.value?.hasPendingChanges?.()
    || weeklyReportPanelRef.value?.hasPendingChanges?.()
  ),
  openProjectDetail,
  requestLeave,
});

onMounted(() => {
  weeklyReportRefreshAt = Date.now() + 60_000;
  weeklyReportTimer = setInterval(tickWeeklyReports, 1000);
  document.addEventListener("visibilitychange", resumeWeeklyReports);
  projectMonthClock.start();
  if (!detailOnly && !productLoaded.value) void loadProductCatalog().catch(() => {});
  if (detailOnly) Promise.allSettled([loadDetailDirectories(), loadMetadata()]);
  window.addEventListener("keydown", handleKeydown);
  if (!detailOnly) window.addEventListener("popstate", handleProjectDetailPopState);
});

onBeforeUnmount(() => {
  clearInterval(weeklyReportTimer);
  weeklyReportReadGeneration += 1;
  document.removeEventListener("visibilitychange", resumeWeeklyReports);
  disposed = true;
  ++participantDirectoryGeneration;
  projectMonthClock.stop();
  projectListResource.invalidate();
  projectDetailRequests.clear();

  projectOpenRequestId += 1;
  cancelProjectProgressCenter();
  window.removeEventListener("keydown", handleKeydown);
  if (!detailOnly) window.removeEventListener("popstate", handleProjectDetailPopState);
});
</script>

<template>
  <div ref="projectBoardRef" class="pd-projects-board" :class="{ 'pd-projects-board--detail-only': detailOnly }" :aria-busy="loading || refreshing">
    <span class="sr-only" role="status" aria-live="polite">{{ projectTaskOrderAnnouncement }}</span>
    <div v-if="!detailOnly && listState.error" class="pd-api-state offline">
      <span role="alert">项目列表加载失败：{{ toErrorMessage(listState.error) }}</span>
      <button type="button" class="pd-text-button" :disabled="listState.loading" data-ai-action="project.list.retry" @click="projectListResource.load">重试</button>
    </div>
    <div v-if="!detailOnly && metadataError" class="pd-api-state offline">
      <span role="alert">项目选项加载失败：{{ metadataError }}</span>
      <button type="button" class="pd-text-button" :disabled="metadataLoading" data-ai-action="project.metadata.retry" @click="retryProjectMetadata">重试</button>
    </div>
    <div v-if="!detailOnly && canViewTemplates && templateSummariesError" class="pd-api-state offline">
      <span role="alert">项目模板摘要加载失败：{{ templateSummariesError }}</span>
      <button type="button" class="pd-text-button" :disabled="templateSummariesLoading" data-ai-action="project.templates.retry" @click="retryProjectTemplates">重试</button>
    </div>
    <section v-if="!detailOnly" class="pd-projects-surface">
      <div class="pd-project-panel-head">
        <div>
          <h2>项目列表</h2>
          <p>选择项目后查看阶段门、任务和风险</p>
        </div>
        <button v-if="canManageProjects" type="button" class="pd-primary-button" :disabled="initialLoading" @click="openNewProject"><Plus :size="15" />新增项目</button>
      </div>
      <DevManagementLoadingState :active="initialLoading" label="正在加载项目..." />
      <div v-if="!initialLoading && projectListTypes.length" class="pd-type-tabs" role="tablist" aria-label="项目类型">
        <button v-for="type in projectListTypes" :key="type" type="button" role="tab" :aria-selected="typeView === type" :class="{ active: typeView === type }" @click="typeView = type">
          <span>{{ type }}</span><small>{{ projectTypeCounts[type] || 0 }}</small>
        </button>
      </div>
      <div v-if="!initialLoading" class="pd-project-filterbar">
        <label class="pd-search-box"><Search :size="15" aria-hidden="true" /><input v-model="filters.search" type="search" aria-label="搜索项目" :aria-description="projectFilterCountProps.resultCount == null ? '数量加载中' : `${projectFilterCountProps.resultCount} 个项目`" placeholder="搜索项目、负责人、产品路径或金蝶编码" /><FilterCountBadge  :count="projectFilterCountProps.resultCount" unit="个项目" :loading="projectFilterCountProps.countsLoading" :error="projectFilterCountProps.countsError" /></label>
        <div class="pd-filter-field"><ProductFilterSelect v-model="filters.templateLifecycle" class="pd-filter-select" :options="countedProjectPeriodOptions" v-bind="projectFilterCountProps" :searchable="false" clear-value="" label="项目周期" aria-label="项目周期筛选" :disabled="refreshing || projectLifecyclePeriodFilterOptions.length <= 1" :aria-busy="refreshing" /></div>
        <div class="pd-filter-field pd-filter-field--refresh"><ProductFilterSelect v-model="projectProgressFilter" class="pd-filter-select" :options="countedProjectLifecycleOptions" v-bind="projectFilterCountProps" :multiple="true" :teleport-menu="true" placeholder="全部项目" :searchable="false" :clear-value="PROJECT_PROGRESS_FILTERS.ALL" label="项目进度" aria-label="项目进度筛选" :disabled="refreshing" :aria-busy="refreshing" /><span class="pd-filter-refresh" :class="{ visible: refreshing }" role="status" aria-live="polite">更新中</span></div>
        <div  class="pd-filter-field pd-filter-field--sort"><ProductFilterSelect v-model="projectSortMode" class="pd-filter-select" :options="projectSortOptions" :searchable="false" :clearable="false" label="排序" aria-label="项目排序方式" /></div>
        <div  class="pd-filter-field pd-filter-field--grouping"><ProductFilterSelect v-model="projectGroupingMode" class="pd-filter-select" :options="projectGroupingOptions" :searchable="false" :clearable="false" label="分组方式" aria-label="项目分组方式" /></div>
      </div>
      <div v-if="!initialLoading && !listState.error && !projectGroups.length" class="pd-empty-block"><FolderKanban :size="25" /><strong>没有匹配的项目</strong><span>调整筛选条件后再试。</span></div>
      <div v-else-if="!initialLoading" class="pd-project-list">
        <section v-for="group in projectGroups" :key="group.collapseKey" class="pd-project-month-group" :class="{ 'pd-project-month-group--overdue': group.axis === 'overdue' }" :data-project-group-key="group.key" :data-project-group-mode="group.axis" :data-project-group-collapse-key="group.collapseKey" :data-project-month="group.axis === 'month' ? group.key : undefined" :data-project-owner-group="group.axis === 'owner' ? group.key : undefined" :data-project-overdue="group.axis === 'overdue' ? 'true' : undefined">
          <button type="button" class="pd-project-month-head" :aria-label="projectGroupButtonLabel(group)" :aria-expanded="String(!isProjectGroupCollapsed(group))" @click="toggleProjectGroup(group)">
            <span class="pd-project-month-title"><strong>{{ group.label }}</strong><FilterCountBadge  class="pd-project-group-count" :count="group.projectCount" unit="个项目" /><i>{{ isProjectGroupCollapsed(group) ? "展开" : "收起" }}</i></span>
            <span class="pd-project-month-description">{{ projectGroupDescription(group) }}</span>
          </button>
          <div v-if="!isProjectGroupCollapsed(group)" class="pd-project-month-items">
            <section v-for="subgroup in projectSubgroups(group)" :key="subgroup.collapseKey" class="pd-project-subgroup" :class="{ 'pd-project-subgroup--flat': subgroup === group }" :data-project-group-key="subgroup.key" :data-project-group-mode="subgroup.axis" :data-project-group-collapse-key="subgroup.collapseKey" :data-project-month="subgroup.axis === 'month' ? subgroup.key : undefined" :data-project-owner-group="subgroup.axis === 'owner' ? subgroup.key : undefined" :data-project-parent-key="subgroup === group ? undefined : group.key">
              <button v-if="subgroup !== group" type="button" class="pd-project-month-head pd-project-month-head--nested" :aria-label="projectGroupButtonLabel(subgroup)" :aria-expanded="String(!isProjectGroupCollapsed(subgroup))" @click="toggleProjectGroup(subgroup)">
                <span class="pd-project-month-title"><strong>{{ subgroup.label }}</strong><FilterCountBadge  class="pd-project-group-count" :count="subgroup.projectCount" unit="个项目" /><i>{{ isProjectGroupCollapsed(subgroup) ? "展开" : "收起" }}</i></span>
                <span class="pd-project-month-description">{{ projectGroupDescription(subgroup) }}</span>
              </button>
              <div v-if="subgroup === group || !isProjectGroupCollapsed(subgroup)" class="pd-project-subgroup-items" :class="{ 'pd-project-subgroup-items--flat': subgroup === group }">
                <template v-for="project in subgroup.projects" :key="project.id">
            <article  class="pd-project-card pd-project-card--desktop" :class="[{ selected: sameId(selectedProjectId, project.id) }, priorityClass(project.priority)]" :data-project-id="project.id" :style="projectCardLayoutStyle(project)">
              <button type="button" class="pd-project-card-open" :aria-label="`打开项目详情：${project.name}`" data-ai-action="project.detail.open" :data-project-id="project.id" @click="openProject(project)"></button>
              <div class="pd-project-card-layout">
                <div class="pd-project-card-main">
                  <div class="pd-project-title pd-project-title--desktop">
                    <strong>{{ project.name }}</strong>
                    <span class="pd-priority" :class="priorityClass(project.priority)">{{ project.priority }}</span>
                    <span v-if="project.cycle" class="pd-project-cycle" :style="projectCycleBadgeStyle(project.cycle)" :aria-label="`项目周期：${project.cycle}`">{{ project.cycle }}</span>
                    <span class="pd-project-card-statuses">
                      <button v-if="projectCardHealthAction(project)" type="button" class="pd-project-health pd-project-health-action" :class="`pd-project-health--${healthClass(project)}`" :disabled="saving" :aria-label="projectCardHealthActionLabel(project)" :title="projectCardHealthActionLabel(project)" aria-haspopup="dialog" :aria-controls="projectCardHealthAction(project) === 'edit-risk' ? 'pd-project-card-risk-dialog' : undefined" :aria-expanded="String(projectCardHealthAction(project) === 'edit-risk' && projectCardRiskDialogOpen && sameId(projectCardRiskProjectId, project.id))" :data-ai-action="projectCardHealthAction(project) === 'reschedule' ? 'project.reschedule.open' : 'project.card.risk.open'" :data-project-id="project.id" @click.stop.prevent="handleProjectCardHealthAction(project, $event)">{{ healthLabel(project) }}</button>
                      <span v-else class="pd-project-health" :class="`pd-project-health--${healthClass(project)}`">{{ healthLabel(project) }}</span>
                    </span>
                    <button type="button" class="pd-project-requirements-trigger" :aria-label="`查看${project.name}的功能需求，共 ${projectRequirementCount(project)} 条`" aria-haspopup="dialog" data-ai-action="project.requirements.open" :data-project-id="project.id" @click.stop="openProjectRequirements(project)">功能需求 <span>{{ projectRequirementCount(project) }}</span></button>
                    <button type="button" class="pd-project-requirements-trigger pd-project-weekly-trigger" :class="{ 'pd-project-weekly-trigger--overdue': weeklyState(project).overdue }" :aria-label="`${weeklyReportCanEdit(project) ? '上传' : '查看'}${project.name}的周报，${weeklyState(project).label}`" :title="`每周五17:30截止（北京时间）· ${weeklyState(project).label}`" aria-haspopup="dialog" data-ai-action="project.weekly-report.open" :data-project-id="project.id" @click.stop="openWeeklyReport(project)">
                      {{ weeklyReportCanEdit(project) ? '上传周报' : '查看周报' }}
                      <span><Check v-if="weeklyState(project).status === 'submitted'" :size="14" aria-hidden="true" /><template v-else>{{ weeklyState(project).label }}</template></span>
                    </button>
                    <button
                      v-if="project.weeklyReport?.historicalMissingCount > 0"
                      type="button"
                      class="pd-project-requirements-trigger pd-project-weekly-trigger pd-project-weekly-trigger--overdue"
                      :aria-label="`历史缺交 ${project.weeklyReport.historicalMissingCount} 周，查看${project.name}最早缺交周报`"
                      aria-haspopup="dialog"
                      data-ai-action="project.weekly-report.oldest-missing"
                      @click.stop="openWeeklyReport(project, { history: true })"
                    >历史缺交 {{ project.weeklyReport.historicalMissingCount }} 周</button>
                    <button type="button" class="pd-project-requirements-trigger"
                      :aria-label="`查看${project.name}的留言，${projectCommentCountLabel(project.commentSummary)}`"
                      aria-haspopup="dialog" :aria-expanded="String(sameId(projectComment?.id, project.id))"
                      data-ai-action="project.comments.open" :data-project-id="project.id" @click.stop="openProjectComment(project, $event)">
                      留言 <span>{{ project.commentSummary?.unacknowledgedCount ?? project.commentSummary?.count ?? '—' }}</span>
                    </button>
                    <span class="pd-project-meta"><span class="pd-project-owner">{{ businessPersonName(project.ownerUserId, project.owner, "未指定负责人") }}</span><span aria-hidden="true">·</span><button v-if="projectCardCanEditContent(project)" type="button" class="pd-project-card-edit-control" :disabled="saving" :aria-label="`编辑${project.name}的项目开始日期和正式上市日期`" :title="`编辑${project.name}的项目开始日期和正式上市日期`" data-ai-action="project.card.edit-project-dates" :data-project-id="project.id" @click.stop.prevent="openProjectCardEditor('project-dates', project, $event)">{{ formatDate(project.start) }} 至 {{ formatDate(project.due) || "未定" }}</button><span v-else>{{ formatDate(project.start) }} 至 {{ formatDate(project.due) || "未定" }}</span></span>
                  </div>
                </div>
                <div class="pd-project-card-content-row">
                  <ProjectCardProductGallery :project="project" fixed-slots />
                  <div v-if="projectStageRows(project).length" class="pd-project-stage-progress" :style="projectStageTrackStyle(projectStageRows(project).length)" aria-label="项目节点进度">
                    <div class="pd-project-stage-markers" aria-hidden="true">
                      <span
                        v-for="(stage, index) in projectStageRows(project).slice(0, -1)"
                        :key="`connector-${stage.id || stage.stageKey || index}`"
                        class="pd-project-stage-connector"
                        :class="projectStageState(project, index)"
                        :style="projectStageConnectorStyle(index, projectStageRows(project).length)"
                      ></span>
                      <span
                        v-for="(stage, index) in projectStageRows(project)"
                        :key="`marker-${stage.id || stage.stageKey || index}`"
                        class="pd-project-stage-marker"
                        :class="projectStageState(project, index)"
                        :data-stage-index="index"
                        :style="projectStageMarkerStyle(index, projectStageRows(project).length)"
                      ></span>
                    </div>
                    <div class="pd-project-stage-dates-track" aria-label="节点计划和实际时间">
                      <div v-for="(stage, index) in projectStageRows(project)" :key="stage.id || stage.stageKey || index" class="pd-project-stage-date-cell" :class="projectStageState(project, index)">
                        <span class="pd-project-stage-dates" :title="`计划 ${formatStageDate(stageRequiredDate(project, index))}；实际 ${formatStageDate(stageActualDate(project, index))}`">
                          <small>需 {{ formatStageDate(stageRequiredDate(project, index)) }}</small><em>实 {{ formatStageDate(stageActualDate(project, index)) }}</em>
                        </span>
                      </div>
                    </div>
                    <div class="pd-project-stage-names" aria-label="项目节点名称">
                      <strong v-for="(stage, index) in projectStageRows(project)" :key="stage.id || stage.stageKey || index" class="pd-project-stage-name" :class="projectStageState(project, index)" :data-stage-index="index">{{ stage.name }}</strong>
                    </div>
                  </div>
                </div>
              </div>
            </article>
                </template>
              </div>
            </section>
          </div>
        </section>
      </div>
    </section>

    <Teleport to="body">
      <DevManagementLayerTransition kind="dialog" @after-enter="focusProjectCardRiskDialog" @after-leave="restoreProjectCardRiskDialogFocus">
        <div v-if="projectCardRiskDialogOpen" class="pd-modal-layer pd-project-card-risk-layer" v-backdrop-dismiss="requestCloseProjectCardRiskDialog">
          <section id="pd-project-card-risk-dialog" ref="projectCardRiskDialogRef" class="pd-modal pd-small-modal pd-project-card-risk-dialog" role="dialog" aria-modal="true" aria-labelledby="pd-project-card-risk-title" :aria-busy="saving" tabindex="-1" data-dev-management-layer-panel @click.stop @keydown="handleProjectCardRiskDialogKeydown">
            <header class="pd-modal-head">
              <div>
                <h2 id="pd-project-card-risk-title">项目风险状态</h2>
                <p>{{ projectCardRiskProject?.projectNo || projectCardRiskProject?.id }} · {{ projectCardRiskProject?.name }}</p>
              </div>
              <button type="button" class="pd-icon-button" title="关闭弹窗" aria-label="关闭项目风险状态" :disabled="saving" @click="requestCloseProjectCardRiskDialog"><X :size="18" /></button>
            </header>
            <div class="pd-modal-body pd-project-card-risk-body">
              <fieldset class="pd-project-risk-options" :disabled="saving">
                <legend>风险状态</legend>
                <div class="pd-project-risk-option-list">
                  <label v-for="option in projectCardRiskOptions" :key="option.value" class="pd-project-risk-option" :class="{ selected: projectCardRiskDraft === option.value }">
                    <input v-model="projectCardRiskDraft" type="radio" name="project-card-risk" :value="option.value" :aria-label="option.label" @change="projectCardRiskError = ''" />
                    <span class="pd-project-health" :class="`pd-project-health--${option.tone}`">{{ option.label }}</span>
                  </label>
                </div>
              </fieldset>
              <p v-if="projectCardRiskError" class="pd-project-card-risk-error" role="alert">{{ projectCardRiskError }}</p>
            </div>
            <footer class="pd-modal-foot">
              <button type="button" class="pd-quiet-button" :disabled="saving" @click="requestCloseProjectCardRiskDialog">取消</button>
              <button type="button" class="pd-primary-button" data-ai-action="project.card.risk.save" :disabled="saving || !projectCardRiskChanged || projectCardRiskOptions.length < 2" :aria-busy="saving" @click="saveProjectCardRisk"><Check :size="15" />{{ saving ? "保存中" : "保存状态" }}</button>
            </footer>
          </section>
        </div>
      </DevManagementLayerTransition>
      <DevManagementLayerTransition kind="dialog" @after-enter="focusProjectCardEditor" @after-leave="restoreProjectCardEditorFocus">
        <div v-if="cardEditOpen" class="pd-modal-layer pd-project-card-edit-layer" v-backdrop-dismiss="requestCloseProjectCardEditor">
          <section ref="cardEditDialogRef" class="pd-modal pd-small-modal pd-project-card-edit-dialog" role="dialog" aria-modal="true" aria-label="编辑项目日期" :aria-busy="saving" tabindex="-1" data-dev-management-layer-panel @click.stop @keydown="handleProjectCardEditorKeydown">
            <header class="pd-modal-head">
              <div>
                <h2>项目日期</h2>
                <p>{{ cardEditProject?.projectNo || cardEditProject?.id }} · {{ cardEditProject?.name }}</p>
              </div>
              <button type="button" class="pd-icon-button" title="关闭弹窗" aria-label="关闭项目卡片编辑" :disabled="saving" @click="requestCloseProjectCardEditor"><X :size="18" /></button>
            </header>
            <div class="pd-modal-body pd-project-card-edit-body">
              <label class="pd-form-field"><span>项目开始日期</span><ProductDatePicker :model-value="cardEditDraft.start" :disabled="saving || !cardEditCanEditContent" aria-label="选择项目开始日期" control-height="36px" @change="cardEditDraft.start = $event || ''; cardEditError = ''" /></label>
              <label class="pd-form-field"><span>正式上市日期</span><ProductDatePicker :model-value="cardEditDraft.due" :disabled="saving || !cardEditCanEditContent" :min="cardEditDraft.start || ''" aria-label="选择正式上市日期" control-height="36px" @change="cardEditDraft.due = $event || ''; cardEditError = ''" /></label>
              <p v-if="cardEditProjectDateError" class="pd-project-card-edit-error" role="alert">{{ cardEditProjectDateError }}</p>
              <p v-if="cardEditError" class="pd-project-card-edit-error" role="alert">{{ cardEditError }}</p>
            </div>
            <footer class="pd-modal-foot">
              <button type="button" class="pd-quiet-button" :disabled="saving" @click="requestCloseProjectCardEditor">取消</button>
              <button v-if="cardEditCanEditContent" type="button" class="pd-primary-button" :disabled="saving || !cardEditDirty || !cardEditProjectDatesValid" :aria-busy="saving" @click="saveProjectCardEditor"><Check :size="15" />{{ saving ? "保存中" : "保存修改" }}</button>
            </footer>
          </section>
        </div>
      </DevManagementLayerTransition>
    </Teleport>

    <Teleport to="body">
      <DevManagementLayerTransition kind="dialog" @after-enter="focusProjectReschedule" @after-leave="restoreProjectRescheduleFocus">
        <div v-if="rescheduleOpen" class="pd-modal-layer pd-project-reschedule-layer" v-backdrop-dismiss="requestCloseProjectReschedule">
          <section ref="rescheduleDialogRef" class="pd-modal pd-project-reschedule-dialog" role="dialog" aria-modal="true" aria-label="项目改期申请" :aria-busy="employeeLoading" tabindex="-1" data-dev-management-layer-panel @click.stop @keydown="handleProjectRescheduleKeydown">
            <header class="pd-modal-head">
              <div>
                <h2>项目改期申请</h2>
                <p>{{ rescheduleProject?.projectNo || rescheduleProject?.id }} · {{ rescheduleProject?.name || "项目已不可用" }}</p>
              </div>
              <button type="button" class="pd-icon-button" title="关闭弹窗" aria-label="关闭改期申请" @click="requestCloseProjectReschedule"><X :size="18" /></button>
            </header>
            <form class="pd-project-reschedule-form" @submit.prevent="submitProjectReschedule">
              <div class="pd-modal-body pd-project-reschedule-body">
                <p class="pd-project-reschedule-note">当前仅提供申请表单界面，后端接入前不会提交或保存申请。</p>
                <div class="pd-project-reschedule-fields">
                  <label class="pd-form-field">
                    <span>申请人</span>
                    <input type="text" :value="rescheduleApplicantDisplay" readonly aria-label="申请人" />
                  </label>
                  <label class="pd-form-field">
                    <span>当前截止日期</span>
                    <input type="text" :value="rescheduleProject?.due || '未设置'" readonly aria-label="当前项目截止日期" />
                  </label>
                  <label class="pd-form-field pd-form-field--wide">
                    <span>逾期原因 <em>*</em></span>
                    <textarea v-model="rescheduleDraft.reason" rows="3" aria-label="填写逾期原因" :aria-invalid="rescheduleErrorField === 'reason'" :aria-describedby="rescheduleErrorField === 'reason' ? 'project-reschedule-reason-error' : undefined" @input="clearProjectRescheduleFeedback" />
                    <small v-if="rescheduleErrorField === 'reason'" id="project-reschedule-reason-error" class="pd-project-reschedule-error">{{ rescheduleError }}</small>
                  </label>
                  <label class="pd-form-field">
                    <span>申请的新截止日期 <em>*</em></span>
                    <input v-model="rescheduleDraft.due" type="date" :min="projectMonthDay" aria-label="申请的新项目截止日期" :aria-invalid="rescheduleErrorField === 'due'" :aria-describedby="rescheduleErrorField === 'due' ? 'project-reschedule-due-error' : undefined" @input="clearProjectRescheduleFeedback" />
                    <small v-if="rescheduleErrorField === 'due'" id="project-reschedule-due-error" class="pd-project-reschedule-error">{{ rescheduleError }}</small>
                  </label>
                  <label class="pd-form-field">
                    <span>审核人 <em>*</em></span>
                    <ProductFilterSelect :model-value="rescheduleDraft.reviewerUserId" :options="reschedulePersonOptions" :disabled="employeeLoading || !employeeLoaded" :loading="employeeLoading" :error="employeeError" aria-label="选择审核人" placeholder="请选择审核人" search-placeholder="搜索姓名、工号或部门" :aria-invalid="rescheduleErrorField === 'reviewer'" :aria-describedby="rescheduleErrorField === 'reviewer' ? 'project-reschedule-reviewer-error' : undefined" control-height="36px" menu-width="280px" teleport-menu @change="rescheduleDraft.reviewerUserId = $event; clearProjectRescheduleFeedback()" @retry="loadEmployees({ force: true }).catch(() => {})" />
                    <small v-if="rescheduleErrorField === 'reviewer'" id="project-reschedule-reviewer-error" class="pd-project-reschedule-error">{{ rescheduleError }}</small>
                  </label>
                  <label class="pd-form-field pd-form-field--wide">
                    <span>抄送人</span>
                    <ProductFilterSelect v-model="rescheduleDraft.ccUserIds" multiple :options="reschedulePersonOptions" :disabled="employeeLoading || !employeeLoaded" :loading="employeeLoading" :error="employeeError" aria-label="选择抄送人" placeholder="可选择多位抄送人" search-placeholder="搜索姓名、工号或部门" control-height="36px" menu-width="320px" teleport-menu @change="clearProjectRescheduleFeedback" @retry="loadEmployees({ force: true }).catch(() => {})" />
                  </label>
                </div>
                <p v-if="employeeLoading" class="pd-project-reschedule-hint" role="status">正在加载人员目录...</p>
                <p v-else-if="employeeError" class="pd-project-reschedule-error" role="alert">人员目录加载失败：{{ employeeError }} <button type="button" class="pd-text-button" :disabled="employeeLoading" @click="loadEmployees({ force: true }).catch(() => {})">重试</button></p>
                <p v-else-if="employeeLoaded && !reschedulePersonOptions.length" class="pd-project-reschedule-hint">当前没有可选的审核人或抄送人。</p>
                <p v-if="rescheduleError && !rescheduleErrorField" class="pd-project-reschedule-error" role="alert">{{ rescheduleError }}</p>
                <p v-if="rescheduleStatus" class="pd-project-reschedule-status" role="status">{{ rescheduleStatus }}</p>
              </div>
              <footer class="pd-modal-foot">
                <button type="button" class="pd-quiet-button" @click="requestCloseProjectReschedule">取消</button>
                <button type="submit" class="pd-primary-button" :disabled="employeeLoading || !employeeLoaded || !projectCardCanEditContent(rescheduleProject)"><Check :size="15" />提交申请</button>
              </footer>
            </form>
          </section>
        </div>
      </DevManagementLayerTransition>
    </Teleport>

    <ProjectRequirementsListDialog
      ref="projectRequirementsDialogRef"
      :open="projectRequirementsDialogOpen"
      :project-id="projectRequirementsDialogProject?.id"
      :project-name="projectRequirementsDialogProject?.name || ''"
      :project="projectRequirementsDialogProject"
      :catalog-products="catalogProducts"
      :identity="taskCreateIdentity"
      :can-manage="canManageProjects || Boolean(projectRequirementsDialogProject?.access?.canManage)"
      @close="projectRequirementsDialogOpen = false"
      @updated="projectRequirementsDialogProject = $event"
    />

    <ProductCommentPopover ref="projectCommentRef" :open="Boolean(projectComment) && props.active" :target="projectComment ? { key: `project:${projectComment.id}` } : null" :anchor-element="projectComment?.anchor" :data-source="projectCommentSource" title="项目留言" pending-label="等待项目负责人受理" :subject-name="projectComment?.name || ''" :draft-identity="taskCreateIdentity" :comment-count="projectComment?.summary?.count || 0" :comment-revision="projectComment?.summary?.revision || ''" guarded focus-composer @close="closeProjectComment" @state-change="state => { if (projectComment) updateProjectComment(projectComment.id, state); }" />
    <ProjectWeeklyReports ref="weeklyReportDialogRef" :open="weeklyReportDialogOpen" :project="weeklyReportProject" :identity="taskCreateIdentity" :open-history="weeklyReportOpenHistory" @close="weeklyReportDialogOpen = false" @updated="updateWeeklyReport" @restore-focus="restoreWeeklyReportFocus" />
    <ProjectTemplateSyncPicker ref="templateSyncRef" :open="templateSyncOpen" :project="selectedProject" :can-manage="canManageSelectedProject" :identity="taskCreateIdentity"
      @close="templateSyncOpen = false" @synced="project => { replaceProject(project); emit('project-saved', project); }" />

    <ProjectCreateDialog
      ref="projectCreateDialogRef"
      v-if="!detailOnly"
      :open="newProjectOpen"
      :session="session"
      :initial-project-type="typeView"
      @close="newProjectOpen = false"
      @created="handleProjectCreated"
      @error="notify"
    />

    <DevManagementDetailDrawer
      :open="projectDrawerOpen && Boolean(selectedProject)"
      aria-label="项目详情"
      :suspended="autoScheduleConfirmOpen || deleteConfirmOpen || progressLogOpen || taskCreateOpen || templateSyncOpen || taskGroupForm.open || taskGroupMoveDialog.open || Boolean(taskGroupDelete) || requirementPickerOpen || softwareDefectPickerOpen"
      :z-index="1000"
      @close="handleProjectBackdropClick"
      @after-leave="handleProjectDrawerAfterLeave"
    >
        <aside v-if="selectedProject" :key="selectedProject.id" class="pd-project-drawer" :aria-busy="detailLoading" :inert="autoScheduleConfirmOpen || deleteConfirmOpen || progressLogOpen || taskCreateOpen || templateSyncOpen || taskGroupForm.open || taskGroupMoveDialog.open || Boolean(taskGroupDelete) || requirementPickerOpen || softwareDefectPickerOpen" tabindex="-1" data-dev-management-layer-panel @click.stop>
          <header class="pd-drawer-head">
            <div class="pd-drawer-head-main">
              <h2>{{ selectedProject.name }}</h2>
              <p>{{ businessPersonName(selectedProject.ownerUserId, selectedProject.owner, "未指定负责人") }} · {{ formatDate(selectedProject.start) }} 至 {{ formatDate(selectedProject.due) || "未定" }} · 当前 {{ selectedProject.status }}</p>
            </div>
            <div class="pd-drawer-actions">
              <button v-if="!projectManagementLocked" type="button" class="pd-quiet-button" :disabled="saving" aria-haspopup="dialog" data-ai-action="project.template-sync.open" @click="templateSyncOpen = true">同步模板</button>
              <button type="button" class="pd-quiet-button" title="分享项目详情" aria-label="分享项目详情" data-ai-action="project.detail.share" @click="shareProjectDetail"><Share2 :size="14" aria-hidden="true" />分享</button>
              <button v-if="!projectLifecycleLocked" type="button" class="pd-quiet-button" :disabled="saving || (projectWorkflow.completedStatuses || []).includes(selectedProject.status)" @click="togglePause"><Play v-if="selectedProject.status === projectWorkflow.pausedStatus" :size="14" /><Pause v-else :size="14" />{{ selectedProject.status === projectWorkflow.pausedStatus ? "恢复项目" : "暂停项目" }}</button>
              <button v-if="!projectLifecycleLocked" type="button" class="pd-quiet-button" :disabled="saving || selectedProject.status === projectWorkflow.pausedStatus || selectedProject.stageIndex <= 0" :aria-expanded="rollbackOpen" :aria-controls="rollbackBarId" @click="rollbackOpen = !rollbackOpen"><X v-if="rollbackOpen" :size="14" /><ArrowLeft v-else :size="14" />{{ rollbackOpen ? "取消回退" : "回退节点" }}</button>
              <button v-if="!projectLifecycleLocked" type="button" class="pd-primary-button" :disabled="saving || selectedProject.status === projectWorkflow.pausedStatus || (projectWorkflow.completedStatuses || []).includes(selectedProject.status)" @click="advanceProject">{{ projectAdvanceLabel }}<ArrowRight :size="14" /></button>
              <button type="button" class="pd-icon-button" title="关闭详情" @click="closeProject"><X :size="18" /></button>
            </div>
          </header>
          <div v-if="!projectLifecycleLocked && rollbackOpen" :id="rollbackBarId" class="pd-rollback-bar">
            <label>回退到<ProductFilterSelect :model-value="String(rollbackStageIndex)" class="pd-rollback-select" :options="rollbackStageOptions" :searchable="false" :clearable="false" :disabled="saving" clear-value="0" aria-label="选择回退节点" control-height="30px" menu-width="220px" teleport-menu @update:model-value="rollbackStageIndex = Number($event)" /></label>
            <input v-model="rollbackReason" type="text" placeholder="回退原因（可选）" @keydown.enter="rollbackProject" />
            <button type="button" class="pd-primary-button" :disabled="saving" @click="rollbackProject">确认回退</button>
          </div>
          <DevManagementLoadingState :active="detailLoading" label="正在加载项目详情..." />
          <div v-if="detailLoadError" class="pd-api-state">
            <span role="alert">{{ detailLoadError }}</span>
            <button type="button" class="pd-text-button" :disabled="detailLoading" data-ai-action="project.detail.retry" @click="openProject(selectedProject)">重试</button>
          </div>
          <div v-if="metadataError" class="pd-api-state">
            <span role="alert">项目选项加载失败：{{ metadataError }}</span>
            <button type="button" class="pd-text-button" :disabled="metadataLoading" data-ai-action="project.detail.metadata.retry" @click="retryProjectMetadata">重试</button>
          </div>
          <div v-if="directoryLoadError" class="pd-api-state">
            <span role="alert">组织和产品目录加载失败：{{ directoryLoadError }}</span>
            <button type="button" class="pd-text-button" :disabled="directoryLoading" data-ai-action="project.directories.retry" @click="loadDetailDirectories({ force: true })">重试</button>
          </div>
          <div v-if="!isProjectSummary(selectedProject)" class="pd-project-detail-body">
            <div class="pd-project-detail-sidebar">
              <nav class="pd-project-detail-tabs" role="tablist" aria-label="项目详情内容切换">
                <button type="button" role="tab" :aria-selected="projectDetailTab === 'tasks'" :class="{ active: projectDetailTab === 'tasks' }" @click="selectProjectDetailTab('tasks')">节点任务 <small>{{ selectedProject.tasks?.length || 0 }}</small></button>
                <button type="button" role="tab" :aria-selected="projectDetailTab === 'attributes'" :class="{ active: projectDetailTab === 'attributes' }" @click="selectProjectDetailTab('attributes')">项目属性</button>
                <button type="button" role="tab" :aria-selected="projectDetailTab === 'progress'" :class="{ active: projectDetailTab === 'progress' }" @click="selectProjectDetailTab('progress')">项目进展</button>
                <button type="button" role="tab" :aria-selected="projectDetailTab === 'weekly-reports'" :class="{ active: projectDetailTab === 'weekly-reports' }" @click="selectProjectDetailTab('weekly-reports')">周报</button>
              </nav>
              <div v-if="canDeleteSelectedProject" class="pd-project-detail-sidebar-actions">
                <button type="button" class="pd-danger-button" :disabled="saving || projectHasPendingUploads(selectedProject)" aria-haspopup="dialog" data-ai-action="project.detail.delete" @click.stop="requestDeleteProject"><Trash2 :size="14" aria-hidden="true" />删除项目</button>
              </div>
            </div>
            <div class="pd-project-detail-content" :class="{ 'pd-project-detail-content--progress': projectDetailTab === 'progress' }">
              <div v-if="projectDetailTab === 'tasks'" class="pd-stage-timeline" aria-label="项目节点进度">
                <template v-for="(stage, index) in projectStageRows(selectedProject)" :key="stage.id || stage.stageKey || index">
                  <div  class="pd-stage-item" :class="[projectStageState(selectedProject, index), { selected: index === selectedStageIndex }]">
                    <div class="pd-stage-item-dates">
                      <ProductDatePicker
                        class="pd-stage-timeline-date-picker"
                        :model-value="stage.plannedDue || selectedProject.stageDueDates?.[index] || ''"
                        :trigger-label="`需 ${formatStageDate(stageRequiredDate(selectedProject, index))}`"
                        :min="stageDueRange.min"
                        :max="stageDueRange.max"
                        :disabled="projectLocked || saving || Boolean(stageDueRange.hint)"
                        :aria-describedby="stageDueRange.hint ? 'pd-stage-timeline-date-hint' : undefined"
                        :aria-label="`选择${stage.name}需要完成时间`"
                        control-height="22px"
                        align-right
                        @change="saveStageField(stage, 'plannedDue', $event, '节点排期已保存')"
                      />
                      <em>实 {{ formatStageDate(stageActualDate(selectedProject, index)) }}</em>
                    </div>
                    <button
                      type="button"
                      class="pd-stage-item-select"
                      :aria-label="`选择节点：${stage.name}`"
                      :aria-current="index === selectedStageIndex ? 'step' : undefined"
                      @click="selectStage(index)"
                    >
                      <span class="pd-stage-item-marker" aria-hidden="true">{{ index < selectedProject.stageIndex ? "✓" : index + 1 }}</span>
                      <strong>{{ stage.name }}</strong>
                      <small>{{ stageProgressStatus(selectedProject, index) }}</small>
                    </button>
                  </div>
                </template>
                <span v-if="stageDueRange.hint" id="pd-stage-timeline-date-hint" class="sr-only">{{ stageDueRange.hint }}</span>
              </div>
              <div ref="projectDetailScrollRef" class="pd-project-detail-scroll">
                <div v-if="projectDetailTab === 'tasks'" class="pd-task-pane">
                  <div class="pd-detail-view-tabs" role="tablist" aria-label="节点内容切换"><button type="button" :class="{ active: stageContentTab === 'tasks' }" role="tab" :aria-selected="stageContentTab === 'tasks'" @click="stageContentTab = 'tasks'">节点任务</button><button type="button" :class="{ active: stageContentTab === 'outputs' }" role="tab" :aria-selected="stageContentTab === 'outputs'" @click="stageContentTab = 'outputs'">本节点成果</button><button type="button" :class="{ active: stageContentTab === 'allOutputs' }" role="tab" :aria-selected="stageContentTab === 'allOutputs'" @click="stageContentTab = 'allOutputs'">全部成果</button></div>
                  <section class="pd-task-detail">
                    <div v-if="stageContentTab === 'tasks'" class="pd-task-panel-head">
                      <div><strong>{{ String(selectedStageIndex + 1).padStart(2, "0") }} {{ selectedStage?.name || "未指定节点" }}</strong><span>{{ stageProgressStatus(selectedProject, selectedStageIndex) }} · {{ stageTaskTemplateCount(selectedProject, selectedStageIndex) }} 个固定任务 · {{ currentStageTasks.length }} 个当前任务</span></div>
                      <div class="pd-stage-owner"><span>当前负责人</span><ProductFilterSelect :model-value="employeeSelectValue(selectedStage?.ownerUserId || selectedProject.ownerUserId, selectedStage?.owner || selectedProject.owner)" class="pd-stage-owner-select" :options="employeeOptionsFor(selectedStage?.ownerUserId || selectedProject.ownerUserId, selectedStage?.owner || selectedProject.owner)" :clearable="false" :disabled="projectLocked || saving" clear-value="" placeholder="未指定" search-placeholder="搜索姓名、工号或部门" aria-label="选择当前节点负责人" control-height="30px" menu-width="240px" teleport-menu @change="changeStageOwner(selectedStage, $event)" /></div>
                      <div v-if="!projectLocked" class="pd-task-panel-actions">
                        <button type="button" class="pd-quiet-button" :disabled="saving" @click="toggleAddTaskComposer"><Plus :size="14" />补充任务</button>
                        <button  type="button" class="pd-quiet-button" :disabled="saving" data-ai-action="project.task-group.create" @click="openTaskGroupForm(null, $event)"><Plus :size="14" />新增分组</button>
                      </div>
                    </div>
                    <div v-if="stageContentTab === 'tasks' && taskLayoutError" class="pd-task-layout-error" role="alert">{{ taskLayoutError }}<button type="button" class="pd-quiet-button" :disabled="saving" @click="refreshTaskLayout">刷新节点任务</button></div>

                    <template v-if="stageContentTab === 'tasks'">
                      <div v-if="!currentStageTasks.length && !hasCustomTaskGroups" class="pd-detail-empty">当前节点暂无任务，可点击“补充任务”添加。</div>
                      <div v-else class="pd-task-table-wrap">
                        <table class="pd-task-table">
                          <thead><tr><th>任务标题</th><th>任务详情</th><th>进展情况</th><th>负责人</th><th>截止日期</th><th>状态</th><th>风险</th><th>完成日期</th><th>操作</th></tr></thead>
                          <tbody v-for="(taskGroup, taskGroupIndex) in displayedStageTaskGroups" :key="taskGroup.id ?? 'ungrouped'" :data-task-group-id="taskGroup.id ?? 'ungrouped'" :class="{ 'is-task-group-dragging': draggedProjectTaskGroup?.groupId === taskGroup.id }">
                            <tr v-if="hasCustomTaskGroups" class="pd-task-group-row" :class="[`pd-task-group-tone-${taskGroup.id == null ? 'neutral' : taskGroupIndex % 5 + 1}`, { 'is-group-drop-target': projectTaskDropTarget?.groupHeader && projectTaskDropTarget.groupId === taskGroup.id, 'is-group-order-before': taskGroupDropPlacement(taskGroup) === 'before', 'is-group-order-after': taskGroupDropPlacement(taskGroup) === 'after' }]" @dragover.stop="dragTaskOverGroup(taskGroup, $event)" @drop.stop="dropTaskOnGroup(taskGroup, $event)">
                              <th colspan="9" scope="rowgroup"><div class="pd-task-group-head">
                                <span class="pd-task-group-drag-slot" :aria-hidden="taskGroup.id == null ? 'true' : undefined"><button v-if="taskGroup.id != null && !projectLocked" type="button" class="pd-project-task-drag-handle" data-ai-action="project.task-group.reorder" :draggable="canReorderTaskGroups(taskGroup)" :disabled="!canReorderTaskGroups(taskGroup)" :aria-label="`调整分组顺序：${taskGroup.name}`" :title="`拖拽调整“${taskGroup.name}”的顺序；也可使用上下方向键`" aria-keyshortcuts="ArrowUp ArrowDown" @dragstart.stop="startTaskGroupDrag(taskGroup, $event)" @dragend="clearProjectTaskDrag" @keydown="handleTaskGroupKeydown(taskGroup, $event)"><GripVertical :size="14" aria-hidden="true" /></button></span>
                                <button type="button" class="pd-task-group-toggle" :aria-expanded="!isTaskGroupCollapsed(taskGroup)" :aria-label="`${isTaskGroupCollapsed(taskGroup) ? '展开' : '收起'}任务分组：${taskGroup.name}，${taskGroup.tasks.length} 个任务，${taskGroup.tasks.filter(task => !completed(task)).length} 个未完成`" @click="toggleTaskGroup(taskGroup)"><strong>{{ taskGroup.name }}</strong><i>{{ isTaskGroupCollapsed(taskGroup) ? '展开' : '收起' }}</i><span class="pd-task-group-summary">{{ taskGroup.tasks.length }} 个任务 · {{ taskGroup.tasks.filter(task => !completed(task)).length }} 个未完成</span></button>
                                <div v-if="!projectLocked" class="pd-task-group-actions">
                                  <button type="button" class="pd-quiet-button pd-task-group-add-tasks" data-ai-action="project.task-group.add-tasks" :aria-label="`添加任务到分组：${taskGroup.name}`" :disabled="saving" @click="openTaskGroupMoveDialog(taskGroup, $event)"><Plus :size="13" />添加任务</button>
                                  <template v-if="taskGroup.id != null">
                                    <button type="button" class="pd-icon-button" :aria-label="`重命名分组：${taskGroup.name}`" :disabled="saving" @click="openTaskGroupForm(taskGroup, $event)"><Pencil :size="14" /></button>
                                    <button type="button" class="pd-icon-button pd-icon-button--danger" :aria-label="`删除分组：${taskGroup.name}`" :disabled="saving" @click="taskGroupDelete = taskGroup"><Trash2 :size="14" /></button>
                                  </template>
                                </div>
                              </div></th>
                            </tr>
                            <tr v-if="hasCustomTaskGroups && !taskGroup.tasks.length && !isTaskGroupCollapsed(taskGroup)" class="pd-task-group-empty" @dragover="dragTaskOverGroup(taskGroup, $event)" @drop.stop="dropTaskOnGroup(taskGroup, $event)"><td colspan="9">暂无任务，可将任务拖入此分组。</td></tr>
                            <tr
                              v-for="(task, taskIndex) in taskGroup.tasks"
                              v-show="!hasCustomTaskGroups || !isTaskGroupCollapsed(taskGroup)"
                              :key="task.id || task.templateKey || task.name"
                              :data-project-task-id="task.id"
                              :class="{
                                completed: completed(task),
                                'is-task-dragging': isProjectTaskDragging(task),
                                'is-drop-before': projectTaskDropPlacement(task) === 'before',
                                'is-drop-after': projectTaskDropPlacement(task) === 'after',
                              }"
                              @dragover="dragProjectTaskOver(task, $event)"
                              @drop="dropProjectTask(task, $event)"
                            >
                              <td><div class="pd-task-title-cell"><button v-if="!projectLocked" type="button" class="pd-project-task-drag-handle" data-ai-action="project.task.reorder" :draggable="canReorderProjectTasks(task)" :disabled="!canReorderProjectTasks(task)" :title="`拖拽调整“${task.name || `任务 ${taskIndex + 1}`}”的顺序；也可使用方向键`" :aria-label="`调整任务顺序：${task.name || `任务 ${taskIndex + 1}`}，当前第 ${taskIndex + 1} 项`" aria-keyshortcuts="ArrowUp ArrowDown" @dragstart.stop="startProjectTaskDrag(task, $event)" @dragend="clearProjectTaskDrag" @keydown="handleProjectTaskKeydown(task, $event)"><GripVertical :size="14" aria-hidden="true" /></button><button type="button" class="pd-task-check" data-ai-action="project.task.toggle-completion" :disabled="projectLocked || saving" :class="{ done: completed(task) }" :title="completed(task) ? '标记为未完成' : '标记完成'" @click="toggleTask(task)"><Check v-if="completed(task)" :size="12" /></button><button v-if="!task.fixed && !projectLocked" type="button" class="pd-task-title-trigger" :class="{ done: completed(task) }" :disabled="saving" aria-haspopup="dialog" aria-keyshortcuts="Enter Space" :aria-label="`编辑任务标题：${task.name || '未命名任务'}`" :title="`${task.name || '未命名任务'}；鼠标双击编辑`" @pointerdown="rememberTaskTitlePointer" @click="openTaskTitleFromClick(task, $event)" @dblclick.prevent="openTaskTitleFromDoubleClick(task, $event)">{{ task.name || "未命名任务" }}</button><strong v-else :class="{ done: completed(task) }">{{ task.name }}</strong><span v-if="task.fixed" class="pd-fixed-task">固定</span></div></td>
                              <td class="pd-task-detail-cell"><button type="button" class="pd-task-detail-trigger" aria-haspopup="dialog" aria-keyshortcuts="Enter Space" :aria-label="taskDetailActionLabel(task)" :title="taskDetailActionTitle(task)" @pointerdown="rememberTaskDetailPointer" @click="openTaskDetailFromClick(task, $event)" @dblclick.prevent="openTaskDetailFromDoubleClick(task, $event)"><span :class="{ 'is-empty': !taskDetailSummary(task).hasContent }">{{ taskDetailSummary(task).text }}</span><em v-if="taskAttachmentCount(task)" :aria-label="`${taskAttachmentCount(task)} 个附件`"><Paperclip :size="12" aria-hidden="true" />{{ taskAttachmentCount(task) }}</em></button></td>
                              <td class="pd-task-detail-cell"><button type="button" class="pd-task-detail-trigger pd-task-progress-trigger" aria-haspopup="dialog" aria-keyshortcuts="Enter Space" :aria-label="taskProgressActionLabel(task)" :title="taskProgressActionTitle(task)" @pointerdown="rememberTaskProgressPointer" @click="openTaskProgressFromClick(task, $event)" @dblclick.prevent="openTaskProgressFromDoubleClick(task, $event)"><span :class="{ 'is-empty': !taskProgressSummary(task).hasContent }">{{ taskProgressSummary(task).text }}</span></button></td>
                              <td><ProductFilterSelect :model-value="employeeSelectValue(task.assigneeUserId, task.owner)" class="pd-table-select-control" :options="employeeOptionsFor(task.assigneeUserId, task.owner)" :clearable="true" :disabled="projectLocked || saving" clear-value="" placeholder="未指定" search-placeholder="搜索姓名、工号或部门" aria-label="选择任务负责人" control-height="30px" menu-width="240px" teleport-menu @change="updateTaskOwner(task, $event)" /></td>
                              <td><ProductDatePicker :model-value="task.due || ''" class="pd-table-date-control" :class="{ 'pd-table-date-control--compact': compactTaskDueDate(task.due) }" :disabled="projectLocked || saving" aria-label="选择任务截止日期" control-height="30px" @change="updateTaskField(task, 'due', $event)" /></td>
                              <td><ProductFilterSelect :model-value="task.status || defaults.task.status" class="pd-table-select-control pd-task-status-select pd-task-tone-control" :class="taskStatusToneClass(task.status || defaults.task.status)" :options="taskStatusSelectOptions" :searchable="false" :clearable="false" :disabled="projectLocked || saving || taskStatusOptions.length < 2" :clear-value="defaults.task.status || ''" aria-label="选择任务状态" control-height="30px" menu-width="140px" teleport-menu @change="updateTaskField(task, 'status', $event)" /></td>
                              <td><ProductFilterSelect :model-value="task.risk || defaults.task.risk" class="pd-table-select-control pd-task-tone-control" :class="taskRiskToneClass(task.risk || defaults.task.risk)" :options="taskRiskSelectOptions" :searchable="false" :clearable="false" :disabled="projectLocked || saving || riskOptions.length < 2" :clear-value="defaults.task.risk || ''" aria-label="选择任务风险" control-height="30px" menu-width="120px" teleport-menu @change="updateTaskField(task, 'risk', $event)" /></td>
                              <td><span class="pd-table-value">{{ formatDate(task.completedAt) || "—" }}</span></td>
                              <td><span v-if="task.fixed" class="pd-task-required">必做</span><button v-else-if="!projectLocked" type="button" class="pd-danger-text" :disabled="taskAttachmentBusy(task)" @click="removeTask(task)">删除</button></td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                    </template>

                    <section v-else-if="stageContentTab === 'outputs'" class="pd-output-detail pd-output-detail--embedded">
                      <div class="pd-output-detail-head"><div><span class="pd-output-eyebrow">当前节点 · {{ String(selectedStageIndex + 1).padStart(2, "0") }}</span><strong>本节点成果</strong><span>{{ selectedStage?.name || "未指定节点" }} · {{ currentStageOutputs.length }} 项成果 · 说明、链接与附件独立管理</span></div><button v-if="!projectLocked" type="button" class="pd-primary-button" @click="openOutput()"><Plus :size="14" />新增成果</button></div>
                      <div v-if="currentStageOutputs.length" class="pd-output-edit-list">
                        <article v-for="(output, outputIndex) in currentStageOutputs" :key="output.id || output.outputKey" class="pd-output-edit-row" :class="{ 'pd-output-edit-row--done': outputHasContent(output) }">
                          <div class="pd-output-content">
                            <div class="pd-output-header">
                              <div class="pd-output-title-row"><span class="pd-output-index">{{ String(outputIndex + 1).padStart(2, "0") }}</span><strong>{{ output.name }}</strong><span v-if="output.isRequired !== false" class="pd-task-required">必填</span><span class="pd-output-status" :class="{ done: outputHasContent(output) }">{{ outputStatusText(output) }}</span></div>
                              <div v-if="output.id && !projectLocked" class="pd-output-upload-actions" role="group" :aria-label="`上传成果：${output.name || '未命名成果'}`">
                                <button type="button" class="pd-quiet-button pd-output-section-action" :disabled="saving" @click="openOutputLink(output, null, $event.currentTarget)"><Link2 :size="13" aria-hidden="true" />上传链接</button>
                                <ProductAttachmentPicker accept="image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.zip" multiple :disabled="outputAttachmentBusy(output)" @change="uploadOutputAttachment(output, $event)" />
                                <label class="pd-output-paste-field">
                                  <span class="sr-only">{{ `粘贴附件到成果：${output.name || '未命名成果'}` }}</span>
                                  <input
                                    type="text"
                                    value=""
                                    readonly
                                    placeholder="粘贴附件（Ctrl+V / Cmd+V）"
                                    aria-keyshortcuts="Control+V Meta+V"
                                    :disabled="outputAttachmentBusy(output)"
                                    @paste="pasteOutputAttachments(output, $event)"
                                  />
                                </label>
                              </div>
                            </div>
                            <section class="pd-output-section" aria-label="成果说明">
                              <div class="pd-output-section-head"><strong>成果说明</strong></div>
                              <textarea :disabled="projectLocked || saving" :value="output.resultText || ''" rows="3" placeholder="填写当前节点产出的说明、结论或图文备注" @change="saveOutputResult(output, $event)" />
                            </section>
                            <section class="pd-output-section" aria-label="成果链接">
                              <div class="pd-output-section-head"><strong>成果链接</strong></div>
                              <ProjectOutputLinks v-if="output.links?.length" :links="output.links" :output-name="output.name" :editable="!projectLocked" :disabled="saving" @edit="openOutputLink(output, $event)" @delete="removeOutputLink(output, $event)" />
                              <span v-else class="pd-output-empty">尚未添加成果链接</span>
                            </section>
                            <section class="pd-output-section" aria-label="成果附件">
                              <div class="pd-output-section-head pd-output-section-head--attachments">
                                <strong>成果附件</strong>

                              </div>
                              <div v-if="output.attachments?.length" class="pd-output-attachments"><div v-for="attachment in output.attachments" :key="attachment.id" class="pd-attachment-row"><ProductAttachmentLink :attachment="attachment" /><button type="button" class="pd-icon-button pd-icon-button--danger" title="解除附件关联" :disabled="projectLocked || saving || outputAttachmentBusy(output)" @click="unlinkEntityAttachment(attachment, 'stageOutput', output.id, output)"><X :size="13" /></button></div></div>
                              <span v-else class="pd-output-empty">尚未上传成果附件</span>
                            </section>
                          </div>
                          <div class="pd-output-actions"><button v-if="output.id && !output.submittedAt && !projectLocked" type="button" class="pd-quiet-button pd-output-submit" :disabled="saving" @click="submitOutput(output)"><Check :size="13" />提交</button><button v-if="!projectLocked" type="button" class="pd-icon-button" :title="output.id ? '编辑成果' : '保存成果说明'" @click="openOutput(output)"><Pencil :size="14" /></button><button v-if="output.id && !projectLocked" type="button" class="pd-icon-button pd-icon-button--danger" title="删除成果" :disabled="outputAttachmentBusy(output)" @click="removeOutput(output)"><X :size="14" /></button></div>
                        </article>
                      </div><div v-else class="pd-detail-empty">当前节点暂无成果</div>
                    </section>

                    <section v-else class="pd-output-detail pd-output-detail--embedded">
                      <div class="pd-output-detail-head"><div><span class="pd-output-eyebrow">项目成果总览</span><strong>全部阶段成果</strong><span>{{ projectStageRows(selectedProject).length }} 个节点 · {{ allStageOutputsCount }} 项成果 · 只读汇总</span></div></div>
                      <div class="pd-output-edit-list"><article v-for="(stage, index) in projectStageRows(selectedProject)" :key="stage.id || stage.stageKey || index" v-show="stageOutputRows(selectedProject, index).length" class="pd-output-stage-group"><button type="button" class="pd-output-stage-title" @click="selectStage(index)"><strong>{{ String(index + 1).padStart(2, "0") }} {{ stage.name }}</strong><span>{{ stageOutputRows(selectedProject, index).length }} 项成果 <ArrowRight :size="13" /></span></button><div v-for="(output, outputIndex) in stageOutputRows(selectedProject, index)" :key="output.id || output.outputKey" class="pd-output-edit-row pd-output-edit-row--readonly" :class="{ 'pd-output-edit-row--done': outputHasContent(output) }"><div class="pd-output-content"><div class="pd-output-title-row"><span class="pd-output-index">{{ String(outputIndex + 1).padStart(2, "0") }}</span><strong>{{ output.name }}</strong><span v-if="output.isRequired !== false" class="pd-task-required">必填</span><span class="pd-output-status" :class="{ done: outputHasContent(output) }">{{ outputStatusText(output) }}</span></div><section class="pd-output-section" aria-label="成果说明"><div class="pd-output-section-head"><strong>成果说明</strong></div><p>{{ output.resultText || "暂无成果说明" }}</p></section><section class="pd-output-section" aria-label="成果链接"><div class="pd-output-section-head"><strong>成果链接</strong></div><ProjectOutputLinks v-if="output.links?.length" :links="output.links" :output-name="output.name" /><span v-else class="pd-output-empty">暂无成果链接</span></section><section class="pd-output-section" aria-label="成果附件"><div class="pd-output-section-head"><strong>成果附件</strong></div><div v-if="output.attachments?.length" class="pd-output-attachments"><div v-for="attachment in output.attachments" :key="attachment.id" class="pd-attachment-row"><ProductAttachmentLink :attachment="attachment" /></div></div><span v-else class="pd-output-empty">暂无成果附件</span></section></div></div></article></div>
                    </section>
                  </section>
                </div>

                <section v-else-if="projectDetailTab === 'attributes'" class="pd-attribute-detail">
                  <section
                    v-for="attributeSection in attributeSections"
                    :key="attributeSection.id"
                    class="pd-detail-section"
                    :class="{ 'pd-participant-section': attributeSection.id === 'participants' }"
                    :data-project-attribute-section="attributeSection.id"
                    :aria-labelledby="`${attributeHeadingId}-${attributeSection.id}`"
                  >
                    <fieldset v-if="attributeSection.fields" :disabled="projectLocked" class="pd-edit-fieldset">
                      <div class="pd-detail-section-head"><div><h3 :id="`${attributeHeadingId}-${attributeSection.id}`">{{ attributeSection.title }}</h3><p>{{ attributeSection.description }}</p></div></div>
                      <div :class="{ 'pd-detail-form-grid': attributeSection.id !== 'summary' }" :data-project-attribute-fields="attributeSection.id">
                        <template v-for="field in attributeSection.fields" :key="field">
                        <div v-if="field === 'number'" class="pd-form-field"><span>项目编号</span><strong class="pd-readonly-value">{{ selectedProject.projectNo || selectedProject.id }}</strong></div>
                        <div v-else-if="field === 'creator'" class="pd-form-field"><span>项目创建人</span><strong class="pd-readonly-value">{{ selectedProject.createdBy || selectedProject.createdByUserId || "未记录" }}</strong></div>
                        <div v-else-if="field === 'createdAt'" class="pd-form-field"><span>项目创建时间</span><strong class="pd-readonly-value">{{ formatProjectCreationTime(selectedProject.createdAt) }}</strong></div>
                        <label v-else-if="field === 'name'" class="pd-form-field"><span>项目名称</span><input v-model="selectedProject.name" type="text" @change="saveProject('项目名称已更新')" /></label>
                        <div v-else-if="field === 'type'" class="pd-form-field"><span>项目类型</span><ProductFilterSelect v-model="selectedProject.type" :options="projectTypes" :searchable="false" :clearable="false" :disabled="projectManagementLocked || saving || !projectTypeOptions.length" :clear-value="projectTypeOptions[0] || ''" aria-label="选择项目类型" control-height="36px" teleport-menu @change="saveProject('项目类型已更新')" /></div>
                        <label v-else-if="field === 'customer'" class="pd-form-field"><span>客户</span><input v-model="selectedProject.customer" type="text" @change="saveProject('客户信息已更新')" /></label>
                        <ProjectProductsPicker
                          v-else-if="field === 'productPicker'"
                          ref="projectProductsPickerRef"
                          :products="projectProducts(selectedProject)"
                          :disabled="projectManagementLocked || saving"
                          :readonly="false"
                          @change="changeProjectProducts"
                        />
                        <ConcreteProductSourcePicker
                          v-else-if="field === 'productPicker'"
                          :value="selectedProject"
                          :disabled="projectManagementLocked || saving"
                          hierarchical
                          label="项目产品（可选）"
                          @change="changeProjectProductSelection"
                        />
                        <div v-else-if="field === 'productSource'" class="pd-form-field"><template v-if="projectProducts(selectedProject).length > 1"><span>产品维护</span><strong class="pd-readonly-value">请在桌面端维护关联产品</strong></template><template v-else><span>产品来源</span><strong class="pd-readonly-value">{{ selectedProject.productSource === "custom" ? "自定义产品树" : selectedProject.productSource === "archive" ? "产品档案" : "未关联产品" }}</strong></template></div>
                        <div v-else-if="field === 'internalCode' && selectedProject.productSource === 'custom' && projectProducts(selectedProject).length <= 1" class="pd-form-field"><span>内部编码</span><strong class="pd-readonly-value">{{ selectedProject.productKingdeeCode || "未提供" }}</strong></div>
                        <div v-else-if="field === 'productPath' && selectedProject.productPath?.length && projectProducts(selectedProject).length <= 1" class="pd-form-field pd-form-field--wide"><span>产品路径</span><strong class="pd-readonly-value">{{ selectedProject.productPath.map((entry) => entry.name).filter(Boolean).join(" / ") }}</strong></div>
                        <div v-else-if="field === 'priority'" class="pd-form-field"><span>优先级</span><ProductFilterSelect v-model="selectedProject.priority" :options="priorityOptions.slice(1)" :searchable="false" :clearable="false" :disabled="projectLocked || saving || priorityOptions.length < 2" :clear-value="defaults.project.priority || ''" aria-label="选择项目优先级" control-height="36px" teleport-menu @change="saveProject('项目优先级已更新')" /></div>
                        <div v-else-if="field === 'cycle'" class="pd-form-field"><span>项目周期</span><ProductFilterSelect v-model="selectedProject.cycle" :options="PROJECT_CYCLE_OPTIONS" :searchable="false" :disabled="projectLocked || saving" clear-value="" placeholder="未设置" aria-label="选择项目周期" control-height="36px" teleport-menu @change="saveProject('项目周期已更新')" /></div>
                        <div v-else-if="field === 'owner'" class="pd-form-field"><span>项目负责人</span><ProductFilterSelect :model-value="employeeSelectValue(selectedProject.ownerUserId, selectedProject.owner)" :options="projectOwnerOptions" :clearable="true" :disabled="projectManagementLocked || saving" clear-value="" placeholder="待补充" search-placeholder="搜索姓名、工号或部门" aria-label="选择项目负责人" control-height="36px" teleport-menu @change="changeProjectOwner" /></div>
                        <div v-else-if="field === 'stage'" class="pd-form-field"><span>当前阶段</span><strong class="pd-readonly-value">{{ selectedProject.status }}</strong></div>
                        <div v-else-if="field === 'stageOwner'" class="pd-form-field"><span>当前阶段负责人</span><strong class="pd-readonly-value">{{ selectedProject.stages?.[selectedProject.stageIndex]?.owner || selectedProject.owner || "未指定" }}</strong></div>
                        <div v-else-if="field === 'risk'" class="pd-form-field"><span>风险等级</span><strong class="pd-readonly-value" :class="projectRiskDisplay(selectedProject) === '逾期' ? 'pd-readonly-value--danger' : projectRiskDisplay(selectedProject) === '风险' ? 'pd-readonly-value--warning' : ''">{{ projectRiskDisplay(selectedProject) }}</strong></div>
                        <div v-else-if="field === 'start'" class="pd-form-field"><span>开始日期</span><ProductDatePicker :model-value="selectedProject.start || ''" :disabled="projectLocked || saving" aria-label="选择项目开始日期" control-height="36px" @change="changeProjectStart" /></div>
                        <div v-else-if="field === 'due'" class="pd-form-field"><span>正式上市日期</span><ProductDatePicker :model-value="selectedProject.due || ''" :disabled="projectLocked || saving" aria-label="选择项目正式上市日期" control-height="36px" @change="changeProjectDue" /></div>
                        <label v-else-if="field === 'summary'" class="pd-form-field" :class="{ 'pd-form-field--wide': true }"><span >项目说明</span><textarea v-model="selectedProject.summary" rows="5" placeholder="填写项目说明" @change="saveProject('项目说明已更新')" /></label>
                        </template>
                      </div>
                    </fieldset>
                    <section v-if="attributeSection.participants" :class="{ 'pd-participant-section--nested': attributeSection.id === 'execution' }">
                    <div class="pd-detail-section-head">
                      <div><component :is="attributeSection.id === 'execution' ? 'h4' : 'h3'" :id="`${attributeHeadingId}-${attributeSection.id === 'execution' ? 'execution-participants' : 'participants'}`">项目参与者</component><p>下方为手动成员名单；任务指派也会自动带来本项目参与权限，不写入此名单。</p></div>
                      <div class="pd-detail-section-actions">
                        <span class="pd-section-count">{{ selectedProject.participants?.length || 0 }} 人</span>
                        <button v-if="canManageSelectedParticipants" type="button" class="pd-quiet-button" :disabled="saving" @click="openParticipantPicker"><UsersRound :size="14" />管理成员</button>
                      </div>
                    </div>
                    <div v-if="selectedProject.participants?.length" class="pd-participant-list">
                      <div v-for="participant in selectedProject.participants" :key="participant.userId" class="pd-participant-chip">
                        <span class="pd-participant-avatar">{{ participantInitial(participant) }}</span>
                        <span><strong>{{ participant.name }}</strong><small>{{ participant.userId }}</small></span>
                        <em v-if="participant.isOwner">负责人</em>
                      </div>
                    </div>
                    <div v-else class="pd-detail-empty">暂无项目参与者</div>
                    </section>
                    <template v-if="attributeSection.id === 'schedule'">
                    <fieldset :disabled="projectLocked" class="pd-edit-fieldset">
                      <div class="pd-detail-section-head">
                        <div><h3 :id="`${attributeHeadingId}-schedule`">项目排期</h3><p>开始日期至正式上市日期</p></div>
                        <button v-if="!projectLocked" type="button" class="pd-quiet-button" :disabled="saving || !selectedProject.start || !selectedProject.due" :aria-busy="saving" @click="requestAutoSchedule"><CalendarDays :size="14" />自动排期</button>
                      </div>
                      <div v-if="selectedProject.scheduleWarnings?.length" class="pd-schedule-warnings" role="status">
                        <p v-for="(warning, index) in selectedProject.scheduleWarnings" :key="index"><AlertTriangle :size="14" aria-hidden="true" />{{ warning }}</p>
                      </div>
                      <div v-if="stageDueRange.hint && !projectLocked" id="pd-stage-due-range-hint" class="pd-schedule-warnings" role="status"><p><AlertTriangle :size="14" aria-hidden="true" />{{ stageDueRange.hint }}</p></div>
                      <div class="pd-stage-schedule-list">
                        <div v-for="(stage, index) in projectStageRows(selectedProject)" :key="stage.id || stage.stageKey || index" class="pd-stage-schedule-row">
                          <div><strong>{{ String(index + 1).padStart(2, "0") }} {{ stage.name }}</strong><span>{{ stageProgressStatus(selectedProject, index) }} · 实际完成 {{ formatStageDate(stageActualDate(selectedProject, index)) }}</span></div>
                          <div class="pd-stage-schedule-owner"><span>节点负责人</span><ProductFilterSelect :model-value="employeeSelectValue(stage.ownerUserId || selectedProject.ownerUserId, stage.owner || selectedProject.owner)" :options="employeeOptionsFor(stage.ownerUserId || selectedProject.ownerUserId, stage.owner || selectedProject.owner)" :clearable="false" :disabled="projectLocked || saving" clear-value="" placeholder="未指定" search-placeholder="搜索姓名、工号或部门" aria-label="选择节点负责人" control-height="32px" menu-width="240px" teleport-menu @change="changeStageOwner(stage, $event)" /></div>
                          <div class="pd-stage-date-field"><span>需要完成时间</span><div class="pd-stage-date-input"><ProductDatePicker :model-value="stage.plannedDue || ''" :min="stageDueRange.min" :max="stageDueRange.max" :disabled="projectLocked || saving || Boolean(stageDueRange.hint)" :aria-describedby="stageDueRange.hint && !projectLocked ? 'pd-stage-due-range-hint' : undefined" aria-label="选择节点需要完成时间" control-height="32px" align-right @change="saveStageField(stage, 'plannedDue', $event, '节点排期已保存')" /><button v-if="stageDueRange.hint && stage.plannedDueManual && stage.plannedDue && !projectLocked" type="button" class="pd-icon-button" :disabled="saving" :title="`清空${stage.name}的需要完成时间`" :aria-label="`清空${stage.name}的需要完成时间`" @click="saveStageField(stage, 'plannedDue', '', '节点排期已清空')"><X :size="14" aria-hidden="true" /></button></div></div>
                        </div>
                      </div>
                    </fieldset>
                    </template>
                    <template v-if="attributeSection.id === 'hardware'">
                    <div class="pd-detail-section-head pd-requirement-section-head">
                      <div><h3 :id="`${attributeHeadingId}-hardware`">关联硬件需求</h3><p>查看该项目承接或关联的硬件需求</p></div>
                      <div class="pd-detail-section-actions">
                        <span class="pd-section-count">{{ projectRequirements(selectedProject).length }} 条</span>
                        <button v-if="!projectManagementLocked" type="button" class="pd-quiet-button" :disabled="saving" @click="openRequirementPicker"><Pencil :size="14" />管理关联</button>
                        <button v-if="!projectManagementLocked" type="button" class="pd-quiet-button" :disabled="saving" @click="openRequirementPicker($event, 'add')"><Plus :size="14" />关联其他需求</button>
                      </div>
                    </div>
                    <div v-if="projectRequirements(selectedProject).length" class="pd-linked-requirement-list">
                      <article v-for="requirement in projectRequirements(selectedProject)" :key="requirement.id" class="pd-linked-requirement-card" :class="requirementPriorityCardClass(requirement.priority)" :data-requirement-priority="requirement.priority || ''">
                        <ProjectRequirementCardContent :requirement="requirement" :catalog-products="catalogProducts" :relation-labels="requirementRelationLabels(requirement)" :show-description="true" :compact="true" />
                      </article>
                    </div>
                    <div v-else class="pd-detail-empty">暂无关联硬件需求</div>
                    </template>
                    <template v-if="attributeSection.id === 'software'">
                    <div class="pd-detail-section-head pd-requirement-section-head">
                      <div><h3 :id="`${attributeHeadingId}-software`">关联软件需求</h3><p>查看该项目承接或关联的软件需求</p></div>
                      <div class="pd-detail-section-actions">
                        <span class="pd-section-count">{{ projectSoftwareDefects(selectedProject).length }} 条</span>
                        <button v-if="!projectManagementLocked" type="button" class="pd-quiet-button" :disabled="saving" @click="openSoftwareDefectPicker"><Pencil :size="14" />管理关联</button>
                        <button v-if="!projectManagementLocked" type="button" class="pd-quiet-button" :disabled="saving" @click="openSoftwareDefectPicker($event, 'add')"><Plus :size="14" />关联其他需求</button>
                      </div>
                    </div>
                    <div v-if="projectSoftwareDefects(selectedProject).length" class="pd-linked-requirement-list">
                      <article v-for="defect in projectSoftwareDefects(selectedProject)" :key="defect.id" class="pd-linked-software-requirement-card" :data-requirement-priority="defect.priority || ''">
                        <div class="pd-linked-requirement-head"><span>{{ defect.defectNo || defect.id }}</span><span class="pd-linked-requirement-status" :class="requirementStageToneClass(defect.stage)" :data-requirement-stage="defect.stage || ''">{{ defect.stage || "未指定阶段" }}</span></div>
                        <div class="pd-linked-requirement-content">
                          <strong>{{ defect.title || "未命名软件需求" }}</strong>
                          <small>自定义产品树 · {{ productPathText(defect) || "未指定产品" }}</small>
                          <div class="pd-linked-requirement-meta"><span class="pd-linked-requirement-priority" :data-requirement-priority="defect.priority || ''">{{ defect.priority || "未指定优先级" }}</span><span v-for="label in requirementRelationLabels(defect)" :key="label">{{ label }}</span></div>
                        </div>
                      </article>
                    </div>
                    <div v-else class="pd-detail-empty">暂无关联软件需求</div>
                    </template>
                  </section>
                </section>

                <ProjectWeeklyReports v-else-if="projectDetailTab === 'weekly-reports'" ref="weeklyReportPanelRef" :open="Boolean(selectedProject) && props.active" embedded :project="selectedProject" :identity="taskCreateIdentity" @updated="updateWeeklyReport" />
                <section v-else class="pd-progress-detail">
                  <div class="pd-progress-summary">
                    <div class="pd-progress-hero">
                      <div><span>当前完成度</span><strong>{{ selectedProject.progress || 0 }}%</strong></div>
                      <div class="pd-big-progress"><i :style="{ width: `${selectedProject.progress || 0}%` }" /></div>
                    </div>
                    <div class="pd-progress-actions"><button v-if="!projectLocked" type="button" class="pd-primary-button" @click="openProgressLog"><Plus :size="14" />新增进展</button></div>
                  </div>
                  <div ref="progressScrollRef" class="pd-progress-scroll" role="region" aria-label="项目进展记录" tabindex="0">
                    <ol v-if="projectProgressRecords.length" ref="progressTimelineRef" class="pd-progress-timeline" :style="progressTimelineStyle" aria-label="项目进展时间线">
                      <li v-for="record in projectProgressRecords" :key="record.id" class="pd-progress-entry" :class="[`pd-progress-entry--${record.recordType}`, record.kind]" :data-progress-record-id="record.id" :data-progress-record-type="record.recordType" :data-progress-latest-stage="record.id === latestProjectProgressStageId ? 'true' : undefined">
                        <article v-if="record.recordType === 'stage'" class="pd-progress-stage-card">
                          <div class="pd-progress-stage-sequence" aria-hidden="true">{{ record.sequence }}</div>
                          <div class="pd-progress-stage-main">
                            <header class="pd-progress-stage-head">
                              <h4><span class="sr-only">节点 {{ record.sequence }}：</span>{{ record.title }}</h4>
                              <span class="pd-task-status" :class="record.statusTone">{{ record.statusLabel }}</span>
                            </header>
                            <dl class="pd-progress-stage-meta">
                              <div><dt>节点负责人</dt><dd>{{ record.owner }}</dd></div>
                              <div><dt>计划完成日期</dt><dd>{{ formatProjectProgressTime(record.plannedDate) }}</dd></div>
                              <div><dt>实际完成日期</dt><dd>{{ formatProjectProgressTime(record.actualDate) }}</dd></div>
                            </dl>
                          </div>
                        </article>

                        <section v-else-if="record.recordType === 'transition'" class="pd-progress-transition" :aria-label="`${record.fromStage}到${record.toStage}的${record.actionLabel}记录`">
                          <div class="pd-progress-transition-arrow" aria-hidden="true"><ArrowDown :size="22" :stroke-width="1.8" /></div>
                          <div class="pd-progress-transition-info">
                            <header class="pd-progress-transition-head"><strong>{{ record.actionLabel }}</strong></header>
                            <dl class="pd-progress-transition-meta">
                              <div><dt>{{ record.dateLabel }}</dt><dd>{{ formatProjectProgressTime(record.date) }}</dd></div>
                              <div><dt>{{ record.actorLabel }}</dt><dd>{{ record.actor }}</dd></div>
                              <div v-if="record.reason"><dt>回退原因</dt><dd>{{ record.reason }}</dd></div>
                            </dl>
                          </div>
                        </section>

                        <article v-else-if="record.recordType === 'log'" class="pd-progress-log-card">
                          <header class="pd-progress-log-head">
                            <div><span>{{ record.typeLabel }}</span><h4>{{ record.title }}</h4></div>
                          </header>
                          <p v-if="record.content">{{ record.content }}</p>
                          <dl class="pd-progress-log-meta">
                            <div><dt>所属节点</dt><dd>{{ record.stageName }}</dd></div>
                            <div><dt>记录人</dt><dd>{{ record.actor }}</dd></div>
                            <div><dt>记录日期</dt><dd>{{ formatProjectProgressTime(record.date) }}</dd></div>
                          </dl>
                        </article>

                        <div v-else class="pd-progress-completion">
                          <span class="pd-progress-completion-marker" aria-hidden="true"><Check :size="14" /></span>
                          <div class="pd-progress-completion-copy"><strong>{{ record.title }}</strong><span>{{ formatProjectProgressTime(record.date) }}</span></div>
                        </div>
                      </li>
                    </ol>
                    <div v-else class="pd-detail-empty">暂无项目进展记录</div>
                  </div>
                </section>
              </div>
            </div>
          </div>
        </aside>
    </DevManagementDetailDrawer>

    <Teleport to="body">
      <DevManagementLayerTransition kind="dialog">
        <div v-if="taskGroupForm.open" v-backdrop-dismiss="requestCloseTaskGroupForm" class="pd-modal-layer pd-task-group-form-layer">
          <form ref="taskGroupFormRef" class="pd-modal pd-small-modal" role="dialog" aria-modal="true" aria-label="任务分组" :aria-busy="saving" tabindex="-1" data-dev-management-layer-panel @click.stop @submit.prevent="saveTaskGroupForm" @keydown="handleTaskGroupFormKeydown">
            <div class="pd-modal-head"><strong>{{ taskGroupForm.id == null ? '新增分组' : '重命名分组' }}</strong><button type="button" class="pd-icon-button" aria-label="关闭任务分组" :disabled="saving" @click="requestCloseTaskGroupForm"><X :size="16" /></button></div>
            <div class="pd-modal-body"><label class="pd-form-field"><span>分组名称 <em>*</em></span><input ref="taskGroupNameRef" v-model="taskGroupForm.name" type="text" maxlength="128" required aria-label="分组名称" :disabled="saving" :aria-invalid="Boolean(taskGroupForm.error)" :aria-describedby="taskGroupForm.error ? 'pd-task-group-name-error' : undefined" @input="taskGroupForm.error = ''" /></label><p v-if="taskGroupForm.error" id="pd-task-group-name-error" class="pd-task-layout-error" role="alert">{{ taskGroupForm.error }}</p><div v-if="taskLayoutError" class="pd-task-layout-error" role="alert"><span>{{ taskLayoutError }}</span><button type="button" class="pd-quiet-button" :disabled="saving" @click="refreshTaskLayout">刷新节点任务</button></div></div>
            <footer class="pd-modal-foot"><button type="button" class="pd-quiet-button" :disabled="saving" @click="requestCloseTaskGroupForm">取消</button><button type="submit" class="pd-primary-button" :disabled="saving">{{ saving ? '保存中…' : '保存分组' }}</button></footer>
          </form>
        </div>
      </DevManagementLayerTransition>
    </Teleport>
    <Teleport to="body">
      <DevManagementLayerTransition kind="dialog">
        <div v-if="taskGroupMoveDialog.open" v-backdrop-dismiss="requestCloseTaskGroupMoveDialog" class="pd-modal-layer pd-task-group-move-layer">
          <section ref="taskGroupMoveDialogRef" class="pd-modal pd-task-group-move-dialog" role="dialog" aria-modal="true" :aria-labelledby="taskGroupMoveTitleId" :aria-busy="saving" tabindex="-1" data-dev-management-layer-panel @click.stop @keydown="handleTaskGroupMoveDialogKeydown">
            <header class="pd-modal-head">
              <div><h2 :id="taskGroupMoveTitleId">添加任务到“{{ taskGroupMoveTarget?.name || '分组' }}”</h2><p>选择任务后会将其从原分组移入目标分组，不会复制任务。</p></div>
              <button type="button" class="pd-icon-button" aria-label="关闭添加任务弹窗" :disabled="saving" @click="requestCloseTaskGroupMoveDialog"><X :size="16" /></button>
            </header>
            <div class="pd-modal-body pd-task-group-move-body">
              <label class="pd-form-field"><span>搜索节点任务</span><input ref="taskGroupMoveSearchRef" v-model="taskGroupMoveSearch" type="search" aria-label="搜索节点任务" placeholder="搜索任务、详情、进展、负责人、日期、分组或状态" :disabled="saving" /></label>
              <p class="pd-task-group-move-target">目标分组：<strong>{{ taskGroupMoveTarget?.name || '分组已不存在，请关闭并刷新节点任务' }}</strong></p>
              <div v-if="!currentStageTasks.length" class="pd-detail-empty">当前节点暂无任务。</div>
              <div v-else-if="!taskGroupMoveOptions.length" class="pd-detail-empty">没有匹配的节点任务。</div>
              <div v-else class="pd-task-group-move-list">
                <table class="pd-task-group-move-table">
                  <caption class="sr-only">当前节点任务列表</caption>
                  <colgroup><col class="pd-task-group-move-col-select" /><col class="pd-task-group-move-col-title" /><col class="pd-task-group-move-col-detail" /><col class="pd-task-group-move-col-progress" /><col class="pd-task-group-move-col-owner" /><col class="pd-task-group-move-col-due" /><col class="pd-task-group-move-col-status" /></colgroup>
                  <thead><tr><th scope="col"><span class="sr-only">选择任务</span></th><th scope="col">任务标题</th><th scope="col">任务详情</th><th scope="col">进展情况</th><th scope="col">负责人</th><th scope="col">截止日期</th><th scope="col">状态</th></tr></thead>
                  <tbody>
                    <tr v-for="{ task, groupName, inTarget } in taskGroupMoveOptions" :key="task.id" class="pd-task-group-move-option" :class="{ 'is-current-target': inTarget }" @click="toggleTaskGroupMoveSelection(task, inTarget, $event)">
                      <td class="pd-task-group-move-select"><input :id="`${taskGroupMoveTitleId}-task-${task.id}`" v-model="taskGroupMoveSelection" type="checkbox" :value="task.id" :aria-label="`选择任务：${task.name || '未命名任务'}`" :aria-describedby="`${taskGroupMoveTitleId}-group-${task.id} ${taskGroupMoveTitleId}-status-${task.id}`" :disabled="saving || inTarget || !taskGroupMoveTarget" /></td>
                      <td><label :for="`${taskGroupMoveTitleId}-task-${task.id}`" class="pd-task-group-move-copy"><strong>{{ task.name || '未命名任务' }}</strong><small :id="`${taskGroupMoveTitleId}-group-${task.id}`">当前分组：{{ groupName }}<template v-if="task.fixed"> · 固定</template></small></label></td>
                      <td><span class="pd-task-group-move-summary" :class="{ 'is-empty': !taskDetailSummary(task).hasContent }" :title="taskDetailSummary(task).fullText">{{ taskDetailSummary(task).text }}</span></td>
                      <td><span class="pd-task-group-move-summary" :class="{ 'is-empty': !taskProgressSummary(task).hasContent }" :title="taskProgressSummary(task).fullText">{{ taskProgressSummary(task).text }}</span></td>
                      <td>{{ businessPersonName(task.assigneeUserId, task.owner) }}</td>
                      <td><time v-if="task.due" :datetime="task.due">{{ formatDate(task.due) }}</time><span v-else>—</span></td>
                      <td><span :id="`${taskGroupMoveTitleId}-status-${task.id}`" class="pd-task-group-move-state"><span class="pd-task-group-move-status" :class="{ 'is-complete': completed(task) }">{{ taskStatusLabel(task.status || defaults.task.status) }}</span><small v-if="inTarget">已在此分组</small></span></td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <p v-if="taskGroupMoveError" class="pd-task-layout-error" role="alert"><span>{{ taskGroupMoveError }}</span><button v-if="taskLayoutError" type="button" class="pd-quiet-button" :disabled="saving" @click="refreshTaskLayout">刷新节点任务</button></p>
            </div>
            <footer class="pd-modal-foot"><span class="pd-modal-foot-hint">已选择 {{ taskGroupMoveValidSelection.length }} 个可移入任务</span><button type="button" class="pd-quiet-button" :disabled="saving" @click="requestCloseTaskGroupMoveDialog">取消</button><button type="button" class="pd-primary-button" data-ai-action="project.task-group.confirm-add-tasks" :disabled="saving || !taskGroupMoveTarget || !taskGroupMoveValidSelection.length" :aria-busy="saving" @click="submitTaskGroupMoveDialog">{{ saving ? '保存中…' : '移入分组' }}</button></footer>
          </section>
        </div>
      </DevManagementLayerTransition>
    </Teleport>
    <UnsavedChangesDialog :open="Boolean(taskGroupDelete)" title="删除任务分组？" :message="`删除“${taskGroupDelete?.name || ''}”后，任务将移至未分组，不会删除任务。`" :error-message="taskLayoutError" :busy="saving" confirm-text="删除分组" appearance="dev-management" @cancel="taskGroupDelete = null" @confirm="deleteTaskGroup" />

    <ProjectTaskCreateDialog
      ref="taskCreateDialogRef"
      :open="taskCreateOpen"
      :context="taskCreateContext"
      :identity="taskCreateIdentity"
      :editable="!projectLocked && sameId(selectedProject?.id, taskCreateContext?.projectId)"
      :status-options="taskStatusSelectOptions"
      :risk-options="taskRiskSelectOptions"
      :tasks="selectedProject?.tasks || []"
      @close="taskCreateOpen = false"
      @created="handleSupplementaryTaskCreated"
    />

    <Teleport to="body">
      <DevManagementLayerTransition kind="dialog">
        <div v-if="taskModalOpen" class="pd-modal-layer" v-backdrop-dismiss="handleTaskBackdropClick">
        <section class="pd-modal pd-task-modal" role="dialog" aria-modal="true" :aria-label="taskModalText.title" data-dev-management-layer-panel>
          <header class="pd-modal-head">
            <div><h2>{{ taskModalText.title }}</h2></div>
            <button ref="taskDetailCloseButtonRef" type="button" class="pd-icon-button" title="关闭弹窗" :aria-label="taskModalText.close" @click="requestCloseTask"><X :size="18" /></button>
          </header>
          <div class="pd-modal-body">
            <div class="pd-form-field">
              <span>{{ taskModalText.field }}</span>
              <input v-if="taskModalMode === 'title'" ref="taskTitleInputRef" v-model="taskDraft.name" type="text" maxlength="255" required autocomplete="off" placeholder="填写任务标题" aria-label="任务标题" :aria-describedby="taskDetailError ? 'pd-task-detail-error' : undefined" @input="taskDetailError = ''" @keydown="handleTaskTitleKeydown" />
              <div v-if="taskModalMode === 'progress'" ref="taskDetailEditorRef" class="pd-rich-editor pd-rich-editor--text-only" :contenteditable="projectLocked ? 'false' : 'true'" role="textbox" aria-label="进展情况" aria-multiline="true" :aria-readonly="projectLocked" :aria-describedby="taskDetailError ? 'pd-task-detail-error' : undefined" data-placeholder="记录当前进展或下一步计划" @compositionstart="startTaskEditorComposition" @compositionend="finishTaskEditorComposition" @paste="pasteTaskProgress" @drop.prevent @input="updateTaskProgressDraft" />
              <div v-else-if="taskModalMode === 'detail'" ref="taskDetailEditorRef" class="pd-rich-editor" :contenteditable="projectLocked ? 'false' : 'true'" role="textbox" aria-label="任务详情" aria-multiline="true" :aria-readonly="projectLocked" :aria-describedby="taskDetailError ? 'pd-task-detail-error' : undefined" data-placeholder="记录执行说明、阻塞原因或验收结果" @compositionstart="startTaskEditorComposition" @compositionend="finishTaskEditorComposition" @input="updateTaskDetailDraft" />
              <small v-if="taskModalMode === 'detail'" class="pd-form-hint">支持粘贴图文内容</small>
              <small v-if="taskDetailError" id="pd-task-detail-error" class="pd-form-error" role="alert">{{ taskDetailError }}</small>
            </div>
            <div v-if="taskModalMode === 'detail'" class="pd-task-attachments"><div class="pd-task-attachments-head"><span>附件</span><ProductAttachmentPicker v-if="!projectLocked" accept="image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.zip" multiple :disabled="taskAttachmentBusy(selectedTask)" @change="uploadTaskAttachment" /></div><div v-for="attachment in selectedTask?.attachments || []" :key="attachment.id" class="pd-attachment-row"><ProductAttachmentLink :attachment="attachment" /><button v-if="!projectLocked" type="button" class="pd-icon-button pd-icon-button--danger" :title="`解除附件关联：${attachment.name || attachment.originalName || '未命名附件'}`" :aria-label="`解除附件关联：${attachment.name || attachment.originalName || '未命名附件'}`" :disabled="saving || taskAttachmentBusy(selectedTask)" @click="unlinkEntityAttachment(attachment, 'task', selectedTask.id, selectedTask)"><X :size="13" /></button></div><small v-if="!selectedTask?.attachments?.length">暂无附件</small></div>
          </div>
          <footer class="pd-modal-foot"><span v-if="!taskModalEditable" class="pd-modal-foot-hint">当前角色只能查看项目</span><div class="pd-task-detail-actions"><button type="button" class="pd-quiet-button" @click="requestCloseTask">关闭</button><button v-if="taskModalEditable" type="button" class="pd-primary-button" :disabled="saving" :aria-busy="saving" @click="saveTask"><Check :size="15" />{{ saving ? "保存中" : taskModalText.save }}</button></div></footer>
        </section>
        </div>
      </DevManagementLayerTransition>
    </Teleport>

    <Teleport to="body">
      <DevManagementLayerTransition kind="dialog">
        <div v-if="progressLogOpen" class="pd-modal-layer">
        <section class="pd-modal pd-small-modal" role="dialog" aria-modal="true" aria-label="新增进展日志" data-dev-management-layer-panel><header class="pd-modal-head"><div><h2>新增项目进展</h2></div><button type="button" class="pd-icon-button" title="关闭弹窗" aria-label="关闭新增项目进展" @click="requestCloseProgressLog"><X :size="18" /></button></header><div class="pd-modal-body"><label class="pd-form-field"><span>进展标题 <em>*</em></span><input v-model="progressLogDraft.title" type="text" placeholder="例如：完成接口联调" /></label><label class="pd-form-field"><span>进展说明</span><textarea v-model="progressLogDraft.content" rows="5" placeholder="记录当前进展、风险或下一步计划" /></label></div><footer class="pd-modal-foot"><button type="button" class="pd-quiet-button" @click="requestCloseProgressLog">取消</button><button type="button" class="pd-primary-button" :disabled="saving || !progressLogDraft.title.trim()" @click="saveProgressLog"><Check :size="15" />保存进展</button></footer></section>
        </div>
      </DevManagementLayerTransition>

      <DevManagementLayerTransition kind="dialog">
        <div v-if="outputOpen" class="pd-modal-layer">
          <section class="pd-modal pd-small-modal" role="dialog" aria-modal="true" aria-label="阶段成果编辑" data-dev-management-layer-panel><header class="pd-modal-head"><div><h2>{{ outputEditing?.id ? "编辑阶段成果" : "新增阶段成果" }}</h2><p>{{ selectedStage?.name || "当前节点" }}</p></div><button type="button" class="pd-icon-button" title="关闭弹窗" aria-label="关闭阶段成果编辑" @click="requestCloseOutput"><X :size="18" /></button></header><div class="pd-modal-body"><label class="pd-form-field"><span>成果名称 <em>*</em></span><input v-model="outputDraft.name" type="text" placeholder="例如：详细设计文档" /></label><label class="pd-form-field"><span>成果说明</span><textarea v-model="outputDraft.resultText" rows="5" placeholder="记录成果内容、验收结果或交付说明" /></label><label class="pd-checkbox-field"><input v-model="outputDraft.isRequired" type="checkbox" /><span>设为必填成果</span></label></div><footer class="pd-modal-foot"><button type="button" class="pd-quiet-button" @click="requestCloseOutput">取消</button><button type="button" class="pd-primary-button" :disabled="saving || !outputDraft.name.trim()" @click="saveOutput"><Check :size="15" />保存成果</button></footer></section>
        </div>
      </DevManagementLayerTransition>
      <DevManagementLayerTransition kind="dialog">
        <div v-if="outputLinkOpen" class="pd-modal-layer" v-backdrop-dismiss="requestCloseOutputLink">
        <form class="pd-modal pd-small-modal pd-output-link-modal" role="dialog" aria-modal="true" aria-labelledby="output-link-dialog-title" data-dev-management-layer-panel @submit.prevent="saveOutputLink">
          <header class="pd-modal-head"><div><h2 id="output-link-dialog-title">{{ outputLinkEditing?.id ? "编辑成果链接" : "上传链接" }}</h2><p>{{ outputLinkTarget?.name || "当前成果" }}</p></div><button type="button" class="pd-icon-button" title="关闭弹窗" aria-label="关闭成果链接表单" :disabled="saving" @click="requestCloseOutputLink"><X :size="18" /></button></header>
          <div class="pd-modal-body">
            <label class="pd-form-field"><span>链接名称</span><input v-model="outputLinkDraft.name" type="text" maxlength="255" placeholder="选填，未填写时显示域名" autocomplete="off" /></label>
            <label class="pd-form-field"><span>链接地址 <em>*</em></span><input ref="outputLinkUrlInput" v-model="outputLinkDraft.url" type="url" maxlength="2048" required inputmode="url" placeholder="https://example.com/document" autocomplete="url" /><small class="pd-form-hint">仅支持 http:// 或 https:// 地址</small></label>
          </div>
          <footer class="pd-modal-foot"><button type="button" class="pd-quiet-button" :disabled="saving" @click="requestCloseOutputLink">取消</button><button type="submit" class="pd-primary-button" :disabled="saving || !validProjectOutputLink(outputLinkDraft.url)" :aria-busy="saving"><Check :size="15" />{{ saving ? "保存中" : outputLinkEditing?.id ? "保存链接" : "上传链接" }}</button></footer>
        </form>
        </div>
      </DevManagementLayerTransition>
      <DevManagementLayerTransition kind="dialog">
        <div v-if="participantPickerOpen" class="pd-modal-layer">
        <section class="pd-modal pd-participant-picker" role="dialog" aria-modal="true" aria-label="管理项目参与者" data-dev-management-layer-panel>
          <header class="pd-modal-head"><div><h2>管理项目参与者</h2><p>{{ selectedProject?.projectNo || selectedProject?.id }} · {{ selectedProject?.name }}</p></div><button type="button" class="pd-icon-button" title="关闭成员管理" aria-label="关闭成员管理" @click="requestCloseParticipantPicker"><X :size="18" /></button></header>
          <div class="pd-modal-body">
            <DevManagementLoadingState v-if="participantPickerLoading" active compact label="正在加载员工目录..." />
            <div v-else-if="participantDirectoryError" class="pd-participant-directory-error"><span>{{ participantDirectoryError }}</span><button type="button" class="pd-quiet-button" @click="loadParticipantDirectory()">重新加载</button></div>
            <div v-else class="pd-participant-directory">
              <div class="pd-participant-directory-toolbar">
                <label class="pd-search-box pd-participant-search"><Search :size="15" /><input v-model="participantSearch" type="search" placeholder="搜索姓名、工号或部门" /></label>
                <span class="pd-participant-selection-count">已选 {{ selectedParticipantUserIds.length }} 人</span>
              </div>
              <section class="pd-participant-pane">
                <header class="pd-participant-pane-head"><strong>员工列表</strong><span>显示 {{ filteredParticipantEmployees.length }} 人，共 {{ participantEmployees.length }} 人</span></header>
                <div v-if="filteredParticipantEmployees.length" class="pd-participant-picker-list">
                  <label v-for="employee in filteredParticipantEmployees" :key="employee.userId" class="pd-participant-option" :class="{ selected: selectedParticipantUserIds.includes(employee.userId), locked: isProjectOwnerUser(employee.userId) }">
                    <input v-model="selectedParticipantUserIds" type="checkbox" :value="employee.userId" :disabled="isProjectOwnerUser(employee.userId)" />
                    <span class="pd-participant-avatar">{{ participantInitial(employee) }}</span>
                    <span class="pd-participant-option-main"><strong>{{ employee.name }}</strong><small>{{ employee.departmentText }}</small></span>
                    <span class="pd-participant-user-id">{{ employee.userId }}</span>
                    <em v-if="isProjectOwnerUser(employee.userId)">负责人</em>
                    <span v-else-if="selectedParticipantUserIds.includes(employee.userId)" class="pd-participant-selected-label"><Check :size="12" />已选择</span>
                  </label>
                </div>
                <div v-else class="pd-participant-pane-empty"><Search :size="18" /><span>没有匹配的在职员工</span></div>
              </section>
            </div>
          </div>
          <footer class="pd-modal-foot"><span class="pd-modal-foot-hint">{{ selectedProject.ownerUserId ? "当前负责人自动保留为成员；清空后可移除原负责人" : "当前无负责人；项目成员可单独维护" }}</span><div class="pd-participant-footer-actions"><button type="button" class="pd-quiet-button" @click="requestCloseParticipantPicker">取消</button><button type="button" class="pd-primary-button" :disabled="saving || participantPickerLoading || !participantDirectoryReady" @click="saveProjectParticipants"><Check :size="15" />保存成员</button></div></footer>
        </section>
        </div>
      </DevManagementLayerTransition>
      <DevManagementLayerTransition kind="dialog">
        <div v-if="requirementPickerOpen" class="pd-modal-layer">
        <section class="pd-modal pd-small-modal pd-requirement-picker" role="dialog" aria-modal="true" :aria-label="requirementPickerTitle" data-dev-management-layer-panel @keydown="handleRequirementPickerKeydown($event, requestCloseRequirementPicker)">
          <header class="pd-modal-head"><div><h2>{{ requirementPickerTitle }}</h2><p>{{ selectedProject?.name }}</p></div><button type="button" class="pd-icon-button" title="关闭硬件需求选择" aria-label="关闭硬件需求选择" @click="requestCloseRequirementPicker"><X :size="18" /></button></header>
          <div class="pd-modal-body">
            <label class="pd-search-box pd-requirement-search"><Search :size="15" aria-hidden="true" /><input ref="requirementSearchInput" v-model="requirementSearch" type="search" :aria-label="requirementPickerMode === 'linked' ? '搜索已关联硬件需求' : '搜索可关联硬件需求'" placeholder="搜索标题、编号、负责人、阶段或产品" /></label>
            <p class="pd-requirement-picker-hint">{{ requirementPickerMode === 'linked' ? '仅显示当前项目已关联的硬件需求，可取消关联。' : '待审核或已驳回硬件需求需先完成审核流程，不能新增关联。' }}</p>
            <div v-if="requirementPickerLoading" class="pd-detail-empty" role="status">正在加载硬件需求...</div>
            <div v-else>
              <div v-if="requirementPickerError" class="pd-requirement-picker-error" role="alert"><span>{{ requirementPickerError }}</span><button type="button" class="pd-quiet-button" @click="retryRequirementPicker">重新加载</button></div>
              <div v-if="!filteredRequirementPickerItems.length" class="pd-detail-empty">{{ requirementSearch.trim() ? '没有匹配的硬件需求' : requirementPickerMode === 'linked' ? '暂无已关联硬件需求' : '暂无可关联硬件需求' }}</div>
              <div v-else class="pd-requirement-picker-list">
                <label v-for="requirement in filteredRequirementPickerItems" :key="requirement.id" class="pd-requirement-option" :class="[requirementPriorityCardClass(requirement.priority), { historical: requirement.historical }]" :data-requirement-priority="requirement.priority || ''">
                  <input v-model="selectedRequirementIds" type="checkbox" :value="normalizeRequirementId(requirement.id)" :aria-label="`${isRequirementSelected(requirement.id) ? '取消选择' : '选择关联'}硬件需求：${requirement.title || '未命名硬件需求'}`" />
                  <ProjectRequirementCardContent
                    :requirement="requirement"
                    :catalog-products="catalogProducts"
                    :relation-labels="isRequirementSelected(requirement.id) ? requirementRelationLabels(requirement) : []"
                    :state-label="requirementPickerState(requirement).label"
                    :state-tone="requirementPickerState(requirement).tone"
                  />
                </label>
              </div>
            </div>
          </div>
          <footer class="pd-modal-foot"><span class="pd-modal-foot-hint">{{ requirementLinkChangeSummary }}</span><div class="pd-requirement-picker-actions"><button type="button" class="pd-quiet-button" :disabled="saving" @click="requestCloseRequirementPicker">取消</button><button type="button" class="pd-primary-button" :disabled="saving || requirementPickerLoading || !requirementLinksChanged" :aria-busy="saving" @click="saveRequirementLinks"><Check :size="15" />{{ saving ? "保存中" : "保存关联" }}</button></div></footer>
        </section>
        </div>
      </DevManagementLayerTransition>
      <DevManagementLayerTransition kind="dialog">
        <div v-if="softwareDefectPickerOpen" class="pd-modal-layer">
        <section class="pd-modal pd-small-modal pd-requirement-picker" role="dialog" aria-modal="true" :aria-label="softwareDefectPickerTitle" data-dev-management-layer-panel @keydown="handleRequirementPickerKeydown($event, requestCloseSoftwareDefectPicker)">
          <header class="pd-modal-head"><div><h2>{{ softwareDefectPickerTitle }}</h2><p>{{ selectedProject?.name }}</p></div><button type="button" class="pd-icon-button" title="关闭软件需求选择" aria-label="关闭软件需求选择" @click="requestCloseSoftwareDefectPicker"><X :size="18" /></button></header>
          <div class="pd-modal-body">
            <label class="pd-search-box pd-requirement-search"><Search :size="15" aria-hidden="true" /><input ref="softwareDefectSearchInput" v-model="softwareDefectSearch" type="search" :aria-label="softwareDefectPickerMode === 'linked' ? '搜索已关联软件需求' : '搜索可关联软件需求'" placeholder="搜索软件需求、产品路径或内部编码" /></label>
            <p v-if="softwareDefectPickerMode === 'linked'" class="pd-requirement-picker-hint">仅显示当前项目已关联的软件需求，可取消关联。</p>
            <div v-if="softwareDefectPickerLoading" class="pd-detail-empty" role="status">正在加载软件需求...</div>
            <div v-else>
              <div v-if="softwareDefectPickerError" class="pd-requirement-picker-error" role="alert"><span>{{ softwareDefectPickerError }}</span><button type="button" class="pd-quiet-button" @click="retrySoftwareDefectPicker">重新加载</button></div>
              <div v-if="!filteredSoftwareDefectPickerItems.length" class="pd-detail-empty">{{ softwareDefectSearch.trim() ? '没有匹配的软件需求' : softwareDefectPickerMode === 'linked' ? '暂无已关联软件需求' : '当前产品范围内暂无可关联软件需求' }}</div>
              <div v-else class="pd-requirement-picker-list">
                <label v-for="defect in filteredSoftwareDefectPickerItems" :key="defect.id" class="pd-requirement-option" :class="{ historical: defect.historical }" :data-requirement-priority="defect.priority || ''">
                  <input v-model="selectedSoftwareDefectIds" type="checkbox" :value="normalizeRequirementId(defect.id)" :aria-label="`${isSoftwareDefectSelected(defect.id) ? '取消选择' : '选择关联'}软件需求：${defect.title || defect.defectNo || defect.id}`" />
                  <span><strong>{{ defect.defectNo || defect.id }}</strong><em>{{ defect.title || "未命名软件需求" }}</em><small>自定义产品树 · {{ productPathText(defect) || "未指定产品" }} · {{ defect.stage || "未指定阶段" }}</small><b>{{ defect.historical ? "历史关联，可取消；取消后不能重新添加" : isSoftwareDefectSelected(defect.id) ? "已选择关联" : "可手动关联" }}</b></span>
                </label>
              </div>
            </div>
          </div>
          <footer class="pd-modal-foot"><span class="pd-modal-foot-hint">{{ softwareDefectLinkChangeSummary }}</span><div class="pd-requirement-picker-actions"><button type="button" class="pd-quiet-button" :disabled="saving" @click="requestCloseSoftwareDefectPicker">取消</button><button type="button" class="pd-primary-button" :disabled="saving || softwareDefectPickerLoading || !softwareDefectLinksChanged" :aria-busy="saving" @click="saveSoftwareDefectLinks"><Check :size="15" />{{ saving ? "保存中" : "保存关联" }}</button></div></footer>
        </section>
        </div>
      </DevManagementLayerTransition>
    </Teleport>

    <UnsavedChangesDialog
      :open="autoScheduleConfirmOpen"
      title="重新计算项目节点排期？"
      message="项目已有手工调整的节点日期。可保留这些日期作为里程碑，或确认覆盖并重新计算全部节点。"
      cancel-text="取消"
      discard-text="保留手工日期"
      confirm-text="覆盖手工日期"
      :busy="saving"
      appearance="dev-management"
      @cancel="autoScheduleConfirmOpen = false"
      @discard="runAutoSchedule(false)"
      @confirm="runAutoSchedule(true)"
    />
    <UnsavedChangesDialog
      :open="Boolean(draftExitTarget)"
      :title="draftExitTitle"
      :message="draftExitMessage"
      :cancel-text="draftExitDiscardOnly ? '继续填写' : draftExitIsCreate ? '继续填写' : '继续编辑'"
      :discard-text="draftExitDiscardOnly ? '' : draftExitIsCreate ? '放弃创建' : '不保存'"
      :confirm-text="draftExitDiscardOnly ? '确认放弃' : draftExitIsCreate ? '创建' : '保存'"
      :confirm-tone="draftExitDiscardOnly ? 'danger' : 'primary'"
      :confirm-disabled="!draftExitValid"
      :busy="saving"
      :z-index="2300"
      @cancel="continueDraftEditing"
      @discard="discardDraftChanges"
      @confirm="draftExitDiscardOnly ? discardDraftChanges() : saveDraftChanges()"
    />

    <UnsavedChangesDialog
      :open="advanceConfirmOpen"
      :title="isLastProjectStage ? '确认完成项目' : '确认推进节点'"
      :message="advanceConfirmMessage"
      :cancel-text="isLastProjectStage ? '暂不完成' : '暂不推进'"
      :confirm-text="isLastProjectStage ? '确认完成' : '确认推进'"
      confirm-tone="primary"
      :z-index="2300"
      @cancel="advanceConfirmOpen = false"
      @confirm="confirmAdvanceProject"
    />
    <UnsavedChangesDialog
      :open="deleteConfirmOpen"
      title="确认删除项目"
      :message="deleteConfirmMessage"
      :busy="saving"
      cancel-text="暂不删除"
      confirm-text="确认删除"
      confirm-tone="danger"
      :z-index="2300"
      @cancel="deleteConfirmOpen = false"
      @confirm="confirmDeleteProject"
    />
    <UnsavedChangesDialog
      :open="unlinkRequirementConfirmOpen"
      title="确认取消硬件需求关联"
      :message="unlinkRequirementMessage"
      cancel-text="暂不取消"
      confirm-text="确认取消"
      confirm-tone="danger"
      :z-index="2300"
      @cancel="continueRequirementUnlink"
      @confirm="confirmUnlinkRequirement"
    />
    <UnsavedChangesDialog
      :open="unlinkSoftwareDefectConfirmOpen"
      title="确认取消软件需求关联"
      :message="unlinkSoftwareDefectMessage"
      cancel-text="暂不取消"
      confirm-text="确认取消"
      confirm-tone="danger"
      :z-index="2300"
      @cancel="continueSoftwareDefectUnlink"
      @confirm="confirmUnlinkSoftwareDefect"
    />
  </div>
</template>

<style scoped src="./project-controls.css"></style>

<style scoped>
.pd-modal-layer.pd-task-group-form-layer { z-index: 1700; }
.pd-modal-layer.pd-task-group-move-layer { z-index: 1700; }
.pd-task-layout-error { display: flex; align-items: center; gap: 8px; padding: 8px 12px; color: #b45309; font-size: 12px; }
.pd-task-group-head, .pd-task-group-actions, .pd-task-group-toggle { display: flex; align-items: center; gap: 8px; }
.pd-task-group-head { min-height: 30px; justify-content: flex-start; }
.pd-task-group-actions { flex-shrink: 0; }
.pd-task-group-add-tasks { min-height: 28px; gap: 5px; padding: 3px 8px; font-size: 12px; white-space: nowrap; }
.pd-task-group-drag-slot { display: inline-flex; width: 24px; height: 28px; flex: 0 0 24px; align-items: center; justify-content: center; }
.pd-task-table .pd-task-group-row > th { background: #f8fafc; padding: 6px var(--pd-task-cell-inline-padding); text-align: left; }
.pd-task-group-toggle { min-width: 0; flex: 0 1 auto; border: 0; background: transparent; color: #334155; padding: 4px 0; text-align: left; }
.pd-task-group-toggle > strong { max-width: 256px; color: #1f2933; font-size: 14px; font-weight: 700; white-space: normal; overflow-wrap: anywhere; }
.pd-task-group-toggle > i { color: #246bfe; font-size: 12px; font-style: normal; white-space: nowrap; }
.pd-task-group-summary { min-width: 0; color: #687386; font-size: 12px; font-weight: 400; white-space: normal; }
.pd-task-group-toggle:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.pd-task-table .pd-task-group-tone-neutral > th { background: #f8fafc; }
.pd-task-table .pd-task-group-tone-1 > th { background: #eef4ff; }
.pd-task-table .pd-task-group-tone-2 > th { background: #f2efff; }
.pd-task-table .pd-task-group-tone-3 > th { background: #eef9f2; }
.pd-task-table .pd-task-group-tone-4 > th { background: #fff4e5; }
.pd-task-table .pd-task-group-tone-5 > th { background: #f4f5f7; }
.pd-modal.pd-task-group-move-dialog { width: min(1160px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: min(86vh, 760px); }
.pd-task-group-move-dialog .pd-task-group-move-body { min-height: 220px; gap: 12px; overflow: hidden; }
.pd-task-group-move-body > .pd-form-field, .pd-task-group-move-body > .pd-task-group-move-target { flex-shrink: 0; }
.pd-task-group-move-target { margin: 0; color: #64748b; font-size: 12px; }
.pd-task-group-move-target strong { color: #334155; font-weight: 700; }
.pd-task-group-move-list { min-height: 0; flex: 1 1 auto; overflow: auto; border: 1px solid #e2e8f0; border-radius: 8px; }
.pd-task-group-move-table { width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; color: #475569; font-size: 12px; line-height: 18px; }
.pd-task-group-move-col-select { width: 5%; }
.pd-task-group-move-col-title { width: 20%; }
.pd-task-group-move-col-detail { width: 23%; }
.pd-task-group-move-col-progress { width: 19%; }
.pd-task-group-move-col-owner { width: 10%; }
.pd-task-group-move-col-due { width: 13%; }
.pd-task-group-move-col-status { width: 10%; }
.pd-task-group-move-table th, .pd-task-group-move-table td { border-bottom: 1px solid #eef2f6; padding: 10px 8px; text-align: left; vertical-align: middle; overflow-wrap: anywhere; }
.pd-task-group-move-table th { position: sticky; top: 0; z-index: 1; background: #f8fafc; color: #64748b; font-weight: 700; }
.pd-task-group-move-table .pd-task-group-move-select { text-align: center; }
.pd-task-group-move-table tbody tr:last-child td { border-bottom: 0; }
.pd-task-group-move-option { cursor: pointer; }
.pd-task-group-move-option:hover:not(.is-current-target) { background: #f8fafc; }
.pd-task-group-move-option:has(input:checked) { background: #eff6ff; }
.pd-task-group-move-option:focus-within { box-shadow: inset 2px 0 #2563eb; }
.pd-task-group-move-option.is-current-target { background: #f8fafc; color: #94a3b8; cursor: not-allowed; }
.pd-task-group-move-option input { width: 16px; height: 16px; accent-color: #2563eb; }
.pd-task-group-move-copy { display: grid; min-width: 0; gap: 3px; cursor: inherit; }
.pd-task-group-move-copy strong { overflow-wrap: anywhere; color: #1f2937; font-size: 13px; font-weight: 650; }
.pd-task-group-move-copy small { overflow-wrap: anywhere; color: #64748b; font-size: 11px; }
.pd-task-group-move-summary { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 3; }
.pd-task-group-move-summary.is-empty { color: #94a3b8; }
.pd-task-group-move-table time { font-variant-numeric: tabular-nums; }
.pd-task-group-move-option.is-current-target .pd-task-group-move-copy strong,
.pd-task-group-move-option.is-current-target .pd-task-group-move-copy small { color: #94a3b8; }
.pd-task-group-move-status { border-radius: 5px; background: #f1f5f9; padding: 3px 7px; color: #475569; font-size: 11px; white-space: nowrap; }
.pd-task-group-move-state { display: flex; align-items: flex-start; flex-direction: column; gap: 4px; }
.pd-task-group-move-state small { color: #64748b; font-size: 11px; white-space: nowrap; }
.pd-task-group-move-status.is-complete { background: #e8f5ee; color: #047857; }
.pd-task-group-move-option.is-current-target .pd-task-group-move-status { background: #e2e8f0; color: #64748b; }
.pd-task-group-move-dialog .pd-task-layout-error { flex-shrink: 0; margin: 0; border: 1px solid #fde68a; border-radius: 6px; background: #fffbeb; padding: 8px 10px; }
.pd-task-group-move-dialog .pd-modal-foot-hint { color: #64748b; }
.pd-task-table .pd-task-group-empty > td { padding: 12px; color: #64748b; font-size: 12px; }
.pd-task-table .is-group-drop-target > th { background: #eff6ff; box-shadow: inset 0 2px #2563eb; }
.pd-task-table .is-task-group-dragging { opacity: 0.55; }
.pd-task-table .is-group-order-before > th { background: #eff6ff; box-shadow: inset 0 2px #2563eb; }
.pd-task-table .is-group-order-after > th { background: #eff6ff; box-shadow: inset 0 -2px #2563eb; }
.pd-task-panel-actions { display: flex; flex: 0 0 auto; align-items: center; gap: 8px; }
/* Project management follows the prototype's compact panel and timeline layout. */
.pd-task-detail > .pd-output-detail { padding: 14px; }
.pd-output-detail { display: grid; gap: 16px; }
.pd-output-detail-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; border-bottom: 1px solid #dce3ea; padding-bottom: 12px; }
.pd-output-detail-head > div { display: grid; min-width: 0; gap: 3px; }
.pd-output-detail-head strong { color: #1f2933; font-size: 15px; line-height: 20px; }
.pd-output-detail-head .pd-output-eyebrow { color: #246bfe; font-size: 10px; font-weight: 800; letter-spacing: 1px; line-height: 14px; }
.pd-output-detail-head span { color: #8793a4; font-size: 11px; }
.pd-output-detail-head > .pd-primary-button { flex-shrink: 0; }
.pd-output-edit-list { display: grid; gap: 12px; }
.pd-output-edit-row { display: grid; grid-template-columns: minmax(0, 1fr); min-width: 0; gap: 12px; border: 1px solid #cbd5e1; border-left: 3px solid #94a3b8; border-radius: 6px; background: #fff; padding: 14px; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.pd-output-edit-row--done { border-color: #9ed8c3; border-left-color: #0f8f72; background: #f4fcf8; }
.pd-output-edit-row--readonly { background: #fff; }
.pd-output-edit-row--readonly.pd-output-edit-row--done { background: #f4fcf8; }
.pd-output-edit-row > div:first-child { min-width: 0; }
.pd-output-content { min-width: 0; flex: 1 1 auto; }
.pd-output-header { min-width: 0; }
.pd-output-title-row { display: flex; min-width: 0; flex-wrap: wrap; align-items: center; gap: 6px; }
.pd-output-index { display: inline-flex; width: 27px; height: 24px; flex: 0 0 27px; align-items: center; justify-content: center; border: 1px solid #cbd5e1; border-radius: 5px; background: #f1f5f9; color: #475569; font-size: 10px; font-weight: 800; letter-spacing: .04em; }
.pd-output-edit-row--done .pd-output-index { border-color: #a7dfca; background: #e3f7ef; color: #0f8f72; }
.pd-output-title-row > strong { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pd-output-status { display: inline-flex; min-height: 21px; align-items: center; border-radius: 999px; background: #fff3d8; padding: 0 7px; color: #c77816; font-size: 10px; font-weight: 700; white-space: nowrap; }
.pd-output-status.done { background: #e3f7ef; color: #0f8f72; }
.pd-output-empty { display: block; margin-top: 7px; color: #a0adbc; font-size: 11px; }
.pd-output-stage-title { display: flex; min-height: 36px; align-items: center; justify-content: space-between; gap: 10px; border: 1px solid #dce3ea; border-radius: 6px; background: #f8fafc; padding: 0 11px; color: #475569; cursor: pointer; text-align: left; }
.pd-output-stage-title:hover { color: #246bfe; }
.pd-output-stage-title span { display: inline-flex; flex-shrink: 0; align-items: center; gap: 3px; color: #8a98aa; font-size: 11px; font-weight: 600; }
.pd-output-stage-title:hover span { color: #246bfe; }
.pd-output-edit-row strong { color: #334155; font-size: 13px; }
.pd-output-edit-row p { margin: 6px 0 0; color: #64748b; font-size: 12px; line-height: 1.5; }
.pd-output-edit-row textarea { width: 100%; min-height: 70px; border: 1px solid #dbe5ef; border-radius: 6px; background: #fff; padding: 8px 9px; color: #334155; font-size: 12px; line-height: 19px; outline: 0; resize: vertical; }
.pd-output-edit-row textarea:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-output-section { display: grid; min-width: 0; gap: 8px; margin-top: 10px; border: 1px solid #e1e8f0; border-radius: 7px; background: #fbfdff; padding: 10px; }
.pd-output-section-head { display: flex; min-height: 28px; align-items: center; justify-content: space-between; gap: 10px; }
.pd-output-section-head > strong { color: #475569; font-size: 11px; font-weight: 750; line-height: 16px; }
.pd-output-section-head > :last-child:not(:first-child) { flex-shrink: 0; }
.pd-output-attachment-actions { display: flex; min-width: 0; align-items: center; gap: 6px; }
.pd-output-paste-field { display: none; min-width: 0; }
.pd-output-paste-field input { width: 100%; height: 32px; border: 1px solid #dbe5ef; border-radius: 6px; background: #fff; padding: 0 9px; color: #334155; font-size: 12px; outline: 0; }
.pd-output-paste-field input::placeholder { color: #8793a4; opacity: 1; }
.pd-output-paste-field input:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-output-paste-field input:disabled { cursor: not-allowed; background: #f1f5f9; color: #94a3b8; }
.pd-output-section-action { min-height: 28px; padding: 0 8px; font-size: 11px; }
.pd-output-section > .pd-output-empty { margin-top: 0; }
.pd-output-section > p { margin: 0; white-space: pre-wrap; }
.pd-output-actions { display: flex; width: 100%; flex: 0 0 auto; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 6px; margin-top: 0; border-top: 1px solid #e8edf3; padding-top: 10px; }
.pd-output-attachments { display: flex; flex-wrap: wrap; gap: 8px; }
.pd-output-attachments a { min-width: 0; overflow: hidden; flex: 1 1 180px; border: 1px solid #e1e8f0; border-radius: 6px; background: #f8fafc; padding: 7px 9px; color: #246bfe; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.pd-attachment-row { display: flex; width: 100%; min-width: 0; align-items: center; gap: 3px; border: 1px solid #e1e8f0; border-radius: 6px; background: #f8fafc; padding: 4px 5px 4px 9px; }
.pd-attachment-row a { min-width: 0; }
.pd-attachment-row .pd-icon-button { width: 25px; min-height: 25px; flex: 0 0 25px; }
.pd-output-submit { min-height: 28px; padding: 0 7px; font-size: 11px; }
.pd-output-stage-group { display: grid; gap: 10px; }
.pd-output-stage-group > strong { color: #64748b; font-size: 12px; }
.pd-output-link-modal { width: min(480px, calc(var(--platform-layout-width, 100vw) - 32px)); }

.pd-output-header { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }

.pd-output-header > .pd-output-title-row { flex: 0 1 auto; max-width: 100%; }

.pd-output-header .pd-output-title-row > strong { white-space: normal; overflow-wrap: anywhere; }

.pd-output-upload-actions { display: flex; min-width: 0; max-width: 100%; flex-wrap: wrap; align-items: center; justify-content: flex-start; gap: 6px; }

.pd-output-upload-actions :deep(button) { width: 96px; height: 32px; min-height: 32px; flex: 0 0 auto; justify-content: center; gap: 6px; padding: 0 12px; font-family: inherit; font-size: 12px; font-weight: 600; line-height: 16px; }

.pd-output-upload-actions :deep(button svg) { width: 14px; height: 14px; }

.pd-output-paste-field { display: block; width: 230px; max-width: 100%; flex: 0 1 230px; }

.pd-output-actions { justify-content: flex-start; }

.pd-progress-actions { display: flex; justify-content: flex-end; margin: 12px 0; }
.pd-progress-summary,
.pd-progress-scroll { display: contents; }
.pd-progress-timeline { --pd-progress-content-width: 560px; --pd-progress-entry-gap: 14px; min-width: 0; margin: 0; padding: calc(2px + var(--pd-progress-center-padding-before, 0px)) 0 calc(8px + var(--pd-progress-center-padding-after, 0px)); list-style: none; }
.pd-progress-entry { position: relative; min-width: 0; padding-bottom: var(--pd-progress-entry-gap); }
.pd-progress-entry:last-child { padding-bottom: 0; }

.pd-progress-stage-card { display: grid; width: min(var(--pd-progress-content-width), 100%); min-width: 0; grid-template-columns: 52px minmax(0, 1fr); margin-inline: auto; border: 1px solid #dce3ea; border-radius: 8px; background: #fff; padding: 12px; }
.pd-progress-entry--stage.current .pd-progress-stage-card { border-color: #9ebcff; background: #f8fbff; box-shadow: 0 0 0 2px rgb(36 107 254 / 7%); }
.pd-progress-entry--stage.rollback .pd-progress-stage-card { border-color: #e8c99b; background: #fffaf3; }
.pd-progress-stage-sequence { align-self: stretch; border-right: 1px solid #e1e8f0; color: #246bfe; font-size: 28px; font-weight: 800; font-variant-numeric: tabular-nums; line-height: 34px; }
.pd-progress-entry--stage.complete .pd-progress-stage-sequence { color: #0f8f72; }
.pd-progress-entry--stage.rollback .pd-progress-stage-sequence { color: #b2610a; }
.pd-progress-stage-main { min-width: 0; padding-left: 12px; }
.pd-progress-stage-head { display: flex; min-width: 0; align-items: flex-start; justify-content: space-between; gap: 8px 12px; }
.pd-progress-stage-head h4 { min-width: 0; margin: 0; color: #334155; font-size: 15px; line-height: 22px; overflow-wrap: anywhere; }
.pd-progress-stage-meta,
.pd-progress-transition-meta,
.pd-progress-log-meta { margin: 0; }
.pd-progress-stage-meta { display: grid; min-width: 0; grid-template-columns: minmax(130px, 1.25fr) repeat(2, minmax(116px, 1fr)); gap: 8px 12px; margin-top: 10px; }
.pd-progress-stage-meta > div,
.pd-progress-transition-meta > div,
.pd-progress-log-meta > div { min-width: 0; }
.pd-progress-stage-meta dt,
.pd-progress-transition-meta dt,
.pd-progress-log-meta dt { color: #7c8899; font-size: 11px; line-height: 17px; }
.pd-progress-stage-meta dd,
.pd-progress-transition-meta dd,
.pd-progress-log-meta dd { min-width: 0; margin: 2px 0 0; color: #425064; font-size: 12px; font-variant-numeric: tabular-nums; font-weight: 700; line-height: 18px; overflow-wrap: anywhere; }

.pd-progress-transition { display: grid; width: min(var(--pd-progress-content-width), 100%); min-width: 0; grid-template-columns: minmax(0, 1fr) 28px minmax(0, 1fr); margin-inline: auto; padding: 2px 0 8px; }
.pd-progress-transition-arrow { position: relative; min-height: 48px; grid-column: 2; color: #246bfe; }
.pd-progress-transition-arrow::before { position: absolute; top: calc(0px - var(--pd-progress-entry-gap)); bottom: -4px; left: 50%; width: 2px; border-radius: 999px; background: currentColor; content: ""; transform: translateX(-50%); }
.pd-progress-transition-arrow > svg { position: absolute; bottom: calc(-4px - var(--pd-progress-entry-gap)); left: 50%; z-index: 1; transform: translateX(-50%); }
.pd-progress-entry--transition.rollback .pd-progress-transition-arrow { color: #b2610a; }
.pd-progress-transition-info { min-width: 0; grid-column: 3; padding-left: 12px; }
.pd-progress-transition-head { min-width: 0; }
.pd-progress-transition-head strong { color: #246bfe; font-size: 12px; line-height: 18px; }
.pd-progress-entry--transition.rollback .pd-progress-transition-head strong { color: #b2610a; }
.pd-progress-transition-meta { display: grid; gap: 5px; margin-top: 6px; }
.pd-progress-transition-meta > div { display: flex; flex-wrap: wrap; align-items: baseline; gap: 5px; }
.pd-progress-transition-meta dd { margin-top: 0; }

.pd-progress-log-card { width: min(var(--pd-progress-content-width), 100%); min-width: 0; margin-inline: auto; border: 1px dashed #cbd6e2; border-radius: 8px; background: #f8fafc; padding: 12px; }
.pd-progress-entry--log.risk .pd-progress-log-card { border-color: #e4a6a2; background: #fff8f7; }
.pd-progress-log-head > div { display: flex; min-width: 0; flex-wrap: wrap; align-items: center; gap: 7px 10px; }
.pd-progress-log-head span { flex: 0 0 auto; border-radius: 4px; background: #e9f0ff; padding: 3px 6px; color: #1f57c9; font-size: 10px; font-weight: 700; line-height: 15px; }
.pd-progress-entry--log.risk .pd-progress-log-head span { background: #fff0ef; color: #c83f39; }
.pd-progress-log-head h4 { min-width: 0; margin: 0; color: #334155; font-size: 13px; line-height: 20px; overflow-wrap: anywhere; }
.pd-progress-log-card > p { margin: 6px 0 0; color: #5c697b; font-size: 12px; line-height: 19px; white-space: pre-wrap; overflow-wrap: anywhere; }
.pd-progress-log-meta { display: grid; min-width: 0; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 7px 12px; margin-top: 9px; }

.pd-progress-completion { display: grid; width: min(var(--pd-progress-content-width), 100%); min-width: 0; grid-template-columns: minmax(0, 1fr) 28px minmax(0, 1fr); align-items: center; margin-inline: auto; padding: 3px 0 7px; color: #0f8f72; }
.pd-progress-completion-marker { display: inline-flex; width: 26px; height: 26px; grid-column: 2; align-items: center; justify-content: center; justify-self: center; border-radius: 50%; background: #0f8f72; color: #fff; }
.pd-progress-completion-copy { display: flex; min-width: 0; grid-column: 3; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; padding-left: 12px; }
.pd-progress-completion-copy strong { font-size: 13px; line-height: 20px; }
.pd-progress-completion-copy span { color: #687386; font-size: 11px; font-variant-numeric: tabular-nums; line-height: 17px; }
.pd-checkbox-field { display: flex; align-items: center; gap: 8px; color: #475569; font-size: 12px; }
.pd-danger-text {
  min-height: 30px;
  border: 0;
  background: transparent;
  padding: 0 7px;
  color: #d84b45;
  cursor: pointer;
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}
.pd-danger-text:hover { color: #b42318; text-decoration: underline; }
.pd-danger-text:disabled { cursor: not-allowed; opacity: .55; }
.pd-projects-board {
  display: flex;
  min-width: 0;
  min-height: 0;
  height: 100%;
  flex-direction: column;
  overflow: hidden;
  padding: 16px 18px 18px;
  color: #1f2933;
}

.pd-projects-board--detail-only {
  width: 0;
  height: 0;
  overflow: visible;
  padding: 0;
}

.pd-projects-surface {
  display: flex;
  width: 100%;
  min-height: 0;
  flex: 1 1 auto;
  flex-direction: column;
  margin: 0;
  overflow: hidden;
  border: 1px solid #dce3ea;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 10px 28px rgb(35 45 63 / 8%);
}

.pd-project-panel-head {
  display: flex;
  min-height: 65px;
  flex: 0 0 auto;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid #dce3ea;
  padding: 14px;
}

.pd-project-panel-head h2 {
  margin: 0;
  color: var(--pd-page-title-color);
  font-family: var(--pd-title-font-family);
  font-size: var(--pd-page-title-size);
  font-weight: var(--pd-page-title-weight);
  line-height: var(--pd-page-title-line-height);
  letter-spacing: 0;
}

.pd-project-panel-head p {
  margin: 3px 0 0;
  color: #687386;
  font-size: 12px;
}

.pd-type-tabs {
  display: flex;
  min-width: 0;
  flex: 0 0 auto;
  flex-wrap: wrap;
  gap: 8px;
  overflow-x: auto;
  padding: 12px 12px 0;
}

.pd-type-tabs button {
  display: inline-flex;
  min-height: 34px;
  align-items: center;
  gap: 6px;
  border: 1px solid #c7d2dc;
  border-radius: 7px;
  background: #fff;
  padding: 0 12px;
  color: #4c5969;
  cursor: pointer;
  font-size: 13px;
  font-weight: 650;
  white-space: nowrap;
}

.pd-type-tabs button:hover {
  border-color: #a9c2ff;
  background: #f7f9ff;
}

.pd-type-tabs button.active {
  border-color: #246bfe;
  background: #246bfe;
  color: #fff;
}

.pd-type-tabs small {
  color: inherit;
  font-size: 12px;
  opacity: .78;
}

.pd-project-filterbar {
  display: flex;
  flex: 0 0 auto;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  border-bottom: 1px solid #dce3ea;
  background: #f8fafc;
  padding: 11px 12px;
}

.pd-search-box {
  display: flex;
  width: 212px;
  height: 34px;
  min-width: 212px;
  align-items: center;
  gap: 6px;
  border: 1px solid #cfd8e3;
  border-radius: 7px;
  background: #fff;
  padding: 0 10px;
  color: #687386;
}

.pd-search-box:focus-within {
  border-color: #246bfe;
  box-shadow: 0 0 0 3px rgb(36 107 254 / 12%);
}

.pd-search-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  color: #1f2933;
  font-size: 13px;
}

.pd-search-box input::placeholder {
  color: #8a98aa;
}

.pd-filter-field {
  display: inline-flex;
  min-width: 184px;
  align-items: center;
  gap: 8px;
}

.pd-filter-field--refresh {
  min-width: 244px;
  position: relative;
}

.pd-filter-select {
  width: 184px;
  min-width: 184px;
}

.pd-filter-refresh {
  position: absolute;
  top: 50%;
  right: 30px;
  display: inline-flex;
  width: auto;
  height: 20px;
  align-items: center;
  border-radius: 4px;
  background: #fff;
  padding: 0 4px;
  color: #687386;
  font-size: 11px;
  opacity: 0;
  pointer-events: none;
  transform: translateY(-50%);
}

.pd-filter-refresh.visible {
  opacity: 1;
}

.pd-project-list {
  display: grid;
  min-height: 0;
  flex: 1 1 auto;
  align-content: start;
  gap: 12px;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 10px 12px 14px;
  background: #f8fafc;
}

.pd-project-list { overflow-x: hidden; }

.pd-project-month-items {
    grid-template-columns: minmax(0, 1fr);
    overflow-x: hidden;
  }

.pd-project-filterbar {
    display: grid;
    grid-template-columns: minmax(212px, 1.3fr) repeat(4, minmax(184px, 1fr));
    gap: 8px 10px;
  }

.pd-project-filterbar > .pd-search-box {
    width: 100%;
    min-width: 0;
  }

.pd-project-filterbar > .pd-filter-field {
    width: 100%;
    min-width: 0;
    gap: 0;
  }

.pd-project-filterbar .pd-filter-select {
    width: 100%;
    min-width: 0;
  }

.pd-filter-field--refresh :deep(.pd-searchable-filter input) {
    padding-right: 48px;
  }

@media (max-width: 1279px) {
  .pd-project-filterbar {
    grid-template-columns: repeat(3, minmax(184px, 1fr));
  }

  .pd-project-filterbar > .pd-search-box {
    grid-column: span 2;
  }
}

.pd-project-month-group {
  display: grid;
  gap: 8px;
  min-width: 0;
  padding: 10px;
  border: 1px solid #c7d2dc;
  border-radius: 8px;
  background: #fff;
}

.pd-project-month-group--overdue {
  border-color: #f1b8b5;
}

.pd-project-month-group--overdue > .pd-project-month-head {
  background: #fff7f6;
}

.pd-project-month-head {
  display: flex;
  min-height: 31px;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  border: 0;
  border-radius: 7px;
  background: #f8fafc;
  padding: 0 10px;
  color: #1f2933;
  cursor: pointer;
  text-align: left;
}

.pd-project-month-head:hover {
  background: #eef4ff;
}

.pd-project-month-title {
  display: inline-flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
}

.pd-project-month-title strong {
  min-width: 0;
  overflow-wrap: anywhere;
  font-size: 15px;
}

.pd-project-month-title i {
  color: #246bfe;
  font-size: 12px;
  font-style: normal;
  white-space: nowrap;
}

.pd-project-month-description {
  color: #687386;
  font-size: 12px;
  white-space: nowrap;
}

.pd-project-month-head { align-items: center; }

.pd-project-month-title { display: flex; width: 100%; align-items: center; }

.pd-project-month-description { display: none; }

.pd-project-month-title :deep(.pd-project-group-count) { margin-inline-start: 0; }

.pd-project-month-items {
  display: grid;
  gap: 8px;
  min-width: 0;
}

.pd-project-subgroup {
  display: grid;
  gap: 6px;
  min-width: 0;
}

.pd-project-subgroup + .pd-project-subgroup {
  border-top: 1px solid #edf1f5;
  padding-top: 8px;
}

.pd-project-subgroup--flat,
.pd-project-subgroup-items--flat {
  display: contents;
}

.pd-project-subgroup-items {
  display: grid;
  gap: 8px;
  min-width: 0;
}

.pd-project-month-head--nested {
  min-height: 29px;
  border-radius: 6px;
  background: #f8fafc;
  padding-inline: 8px;
}

.pd-project-month-head--nested:hover {
  background: #eef4ff;
}

.pd-project-card {
  display: grid;
  gap: 5px;
  width: 100%;
  min-width: 0;
  padding: 8px 12px;
  border: 1px solid #dce3ea;
  border-left: 4px solid #c7d2dc;
  border-radius: 8px;
  background: #fff;
  color: inherit;
  cursor: pointer;
  font: inherit;
  text-align: left;
}

.pd-project-card--desktop {
  position: relative;
  display: block;
  cursor: default;
}
.pd-project-card-open {
  position: absolute;
  z-index: 1;
  inset: 0;
  width: 100%;
  height: 100%;
  border: 0;
  border-radius: inherit;
  background: transparent;
  padding: 0;
  cursor: pointer;
}
.pd-project-card-open:focus-visible { outline: 2px solid rgb(36 107 254 / 70%); outline-offset: 2px; }
.pd-project-card-layout {
  position: relative;
  z-index: 2;
  display: grid;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  align-items: start;
  gap: 8px;
  pointer-events: none;
}
.pd-project-card-main { min-width: 0; }
.pd-project-card-content-row { display: flex; min-width: 0; align-items: center; gap: var(--pd-project-gallery-gap-width, 8.4px); pointer-events: none; }
.pd-project-card-statuses { display: inline-flex; min-width: 0; flex-wrap: wrap; align-items: center; gap: 6px; }
.pd-project-health-action { position: relative; z-index: 3; border: 0; cursor: pointer; font: inherit; pointer-events: auto; }
.pd-project-health-action:hover:not(:disabled) { filter: brightness(.97); }
.pd-project-health-action:focus-visible,
.pd-project-card-edit-control:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.pd-project-health-action:disabled { cursor: wait; opacity: .7; }
.pd-project-card-edit-control { position: relative; z-index: 3; border: 0; background: transparent; padding: 0; color: inherit; cursor: pointer; font: inherit; pointer-events: auto; text-align: inherit; }
.pd-project-card-edit-control:hover:not(:disabled) { color: #1d4ed8; text-decoration: underline; text-underline-offset: 2px; }
.pd-project-card-edit-control:disabled { cursor: wait; }
.pd-project-card-edit-layer { z-index: 1700; }
.pd-project-card-edit-dialog { width: min(500px, calc(var(--platform-layout-width, 100vw) - 32px)); }
.pd-project-card-edit-body { gap: 16px; }
.pd-project-card-edit-error { margin: 0; color: #b91c1c; font-size: 12px; line-height: 1.5; }
.pd-project-card-risk-layer { z-index: 1700; }
.pd-project-card-risk-dialog { width: min(440px, calc(var(--platform-layout-width, 100vw) - 32px)); }
.pd-project-card-risk-body { gap: 12px; }
.pd-project-risk-options { min-width: 0; margin: 0; border: 0; padding: 0; }
.pd-project-risk-options legend { margin-bottom: 8px; color: #475569; font-size: 12px; font-weight: 700; }
.pd-project-risk-option-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.pd-project-risk-option { display: flex; min-width: 0; min-height: 48px; align-items: center; gap: 9px; border: 1px solid #dbe5ef; border-radius: 6px; background: #fff; padding: 9px 11px; cursor: pointer; }
.pd-project-risk-option:hover { background: #f8fafc; }
.pd-project-risk-option.selected { border-color: #93c5fd; background: #eff6ff; }
.pd-project-risk-option input { width: 16px; height: 16px; flex: 0 0 auto; accent-color: #2563eb; }
.pd-project-risk-option:has(input:focus-visible) { outline: 2px solid #2563eb; outline-offset: 2px; }
.pd-project-risk-option:has(input:disabled) { cursor: wait; opacity: .72; }
.pd-project-card-risk-error { margin: 0; color: #b91c1c; font-size: 12px; line-height: 1.5; }
.pd-project-reschedule-layer { z-index: 1700; }
.pd-project-reschedule-dialog { width: min(640px, calc(var(--platform-layout-width, 100vw) - 32px)); }
.pd-project-reschedule-form { display: flex; min-height: 0; flex: 1; flex-direction: column; }
.pd-project-reschedule-body { gap: 14px; }
.pd-project-reschedule-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 12px; }
.pd-project-reschedule-fields .pd-form-field--wide { grid-column: 1 / -1; }
.pd-project-reschedule-note,
.pd-project-reschedule-status { margin: 0; border: 1px solid #dbe5ef; border-radius: 6px; background: #f8fafc; padding: 9px 11px; color: #475569; font-size: 12px; line-height: 1.5; }
.pd-project-reschedule-hint { margin: 0; color: #64748b; font-size: 12px; line-height: 1.5; }
.pd-project-reschedule-error { margin: 0; color: #b42318; font-size: 12px; line-height: 1.5; }
.pd-project-reschedule-error .pd-text-button { margin-left: 6px; }
.pd-project-requirements-trigger {
  position: relative;
  z-index: 3;
  display: inline-flex;
  min-height: 26px;
  align-items: center;
  gap: 5px;
  border: 1px solid #bfdbfe;
  border-radius: 5px;
  background: #eff6ff;
  padding: 0 7px;
  color: #1d4ed8;
  font: inherit;
  font-size: 11px;
  font-weight: 650;
  cursor: pointer;
  pointer-events: auto;
}
.pd-project-requirements-trigger:hover { border-color: #93c5fd; background: #dbeafe; }
.pd-project-requirements-trigger:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.pd-project-requirements-trigger span { display: inline-grid; min-width: 18px; height: 18px; place-items: center; border-radius: 9px; background: #fff; color: #1e40af; font-size: 10px; font-variant-numeric: tabular-nums; }
.pd-project-weekly-trigger.pd-project-weekly-trigger--overdue { color: #b91c1c; border-color: #fca5a5; background: #fef2f2; }
.pd-project-weekly-trigger.pd-project-weekly-trigger--overdue:hover { background: #fee2e2; border-color: #f87171; }
.pd-project-weekly-trigger.pd-project-weekly-trigger--overdue > span { color: inherit; background: #fee2e2; }
.pd-project-card:hover,
.pd-project-card.selected {
  border-color: #b7c9ff;
  background: #f7f9ff;
}

.pd-project-card.pd-priority--p0 { border-left-color: #e64b7a; }
.pd-project-card.pd-priority--p1 { border-left-color: #c77816; }
.pd-project-card.pd-priority--p2 { border-left-color: #246bfe; }
.pd-project-card.pd-priority--p3 { border-left-color: #687386; }
.pd-project-card.pd-priority--p0:hover,
.pd-project-card.pd-priority--p0.selected { border-left-color: #c7255d; }
.pd-project-card.pd-priority--p1:hover,
.pd-project-card.pd-priority--p1.selected { border-left-color: #a95f0c; }
.pd-project-card.pd-priority--p2:hover,
.pd-project-card.pd-priority--p2.selected { border-left-color: #174ed9; }
.pd-project-card.pd-priority--p3:hover,
.pd-project-card.pd-priority--p3.selected { border-left-color: #4c5969; }

.pd-project-card:focus-visible,
.pd-project-month-head:focus-visible {
  outline: 2px solid rgb(36 107 254 / 45%);
  outline-offset: 2px;
}

.pd-project-card-head {
  display: block;
  min-width: 0;
}

.pd-project-title {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 5px;
}

.pd-project-title > strong {
  min-width: 0;
  overflow: hidden;
  color: #1f2933;
  font-size: 14px;
  line-height: 20px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pd-project-card.pd-project-card--desktop {
    width: 100%;
    min-width: 0;
  }

.pd-project-month-items { overflow-x: hidden; }

.pd-project-card--desktop .pd-project-card-content-row { width: 100%; }

.pd-project-card--desktop .pd-project-stage-progress {
    position: relative;
    display: grid;
    width: auto;
    min-width: 0;
    flex: 1 1 0;
    grid-template-columns: minmax(0, 1fr);
    align-content: start;
    row-gap: 2px;
  }

.pd-project-card--desktop .pd-project-stage-markers {
    position: relative;
    grid-row: 2;
    width: calc(100% - 14px);
    margin-inline: 7px;
    height: 10px;
    pointer-events: none;
  }

.pd-project-card--desktop .pd-project-stage-connector {
    position: absolute;
    top: 4px;
    height: 2px;
    background: #d9e1ec;
  }

.pd-project-card--desktop .pd-project-stage-connector.done { background: #0f8f72; }

.pd-project-card--desktop .pd-project-stage-connector.current { background: #246bfe; }

.pd-project-card--desktop .pd-project-stage-connector.paused { background: #c77816; }

.pd-project-card--desktop .pd-project-stage-marker {
    position: absolute;
    top: 0;
    width: 10px;
    height: 10px;
    box-sizing: border-box;
    border: 2px solid #c6d1df;
    border-radius: 50%;
    background: #fff;
    transform: translateX(-50%);
  }

.pd-project-card--desktop .pd-project-stage-marker.done { border-color: #0f8f72; background: #0f8f72; }

.pd-project-card--desktop .pd-project-stage-marker.current { border-color: #246bfe; box-shadow: inset 0 0 0 3px #246bfe; }

.pd-project-card--desktop .pd-project-stage-marker.paused { border-color: #c77816; box-shadow: inset 0 0 0 3px #c77816; }

.pd-project-card--desktop .pd-project-stage-dates-track,
  .pd-project-card--desktop .pd-project-stage-names {
    display: grid;
    min-width: 0;
  }

.pd-project-card--desktop .pd-project-stage-dates-track {
    grid-row: 1;
    width: calc(100% - 14px);
    margin-inline: 7px;
    grid-template-columns: var(--pd-project-stage-date-columns);
  }

.pd-project-card--desktop .pd-project-stage-date-cell { position: relative; min-width: 0; }

.pd-project-card--desktop .pd-project-stage-dates {
    position: relative;
    top: auto;
    left: auto;
    width: 100%;
    padding: 0 1px;
    background: transparent;
    line-height: 1.05;
    text-align: center;
    transform: none;
  }

.pd-project-card--desktop .pd-project-stage-dates small,
  .pd-project-card--desktop .pd-project-stage-dates em {
    font-size: 9px;
    line-height: 1.15;
    overflow-wrap: anywhere;
    white-space: normal;
  }

.pd-project-card--desktop .pd-project-stage-names {
    grid-row: 3;
    width: calc(100% - 14px);
    margin: 0 7px;
    pointer-events: none;
    grid-template-columns: var(--pd-project-stage-name-columns);
  }

.pd-project-card--desktop .pd-project-stage-names {
    position: relative;
    z-index: 1;
  }

.pd-project-card--desktop .pd-project-stage-name {
    display: block;
    min-width: 0;
    padding: 0 2px;
    overflow-wrap: anywhere;
    color: #687386;
    font-size: 11px;
    font-weight: 400;
    line-height: 13px;
    text-align: center;
    white-space: normal;
  }

.pd-project-card--desktop .pd-project-stage-name:first-child { padding-left: 0; text-align: left; }

.pd-project-card--desktop .pd-project-stage-name:last-child { padding-right: 0; }

.pd-project-card--desktop .pd-project-stage-name:first-child:last-child { text-align: left; }

.pd-project-card--desktop .pd-project-stage-name.done { color: #0f8f72; }

.pd-project-card--desktop .pd-project-stage-name.current { color: #246bfe; font-weight: 700; }

.pd-project-card--desktop .pd-project-title--desktop { align-items: center; column-gap: 8px; row-gap: 6px; margin-bottom: 0; }

.pd-project-card--desktop .pd-project-title--desktop > strong { flex: 0 1 auto; max-width: min(100%, 420px); }

.pd-project-card--desktop .pd-project-title--desktop > .pd-project-card-statuses,
  .pd-project-card--desktop .pd-project-title--desktop > .pd-project-requirements-trigger,
  .pd-project-card--desktop .pd-project-title--desktop > .pd-project-meta { flex: 0 0 auto; }

.pd-project-card--desktop .pd-project-meta { display: inline-flex; max-width: 100%; align-items: center; gap: 5px; overflow: visible; white-space: normal; }

.pd-project-card--desktop .pd-project-owner { max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.pd-project-card--desktop .pd-project-product-gallery { margin-top: 0; }

.pd-project-meta {
  display: block;
  overflow: hidden;
  color: #687386;
  font-size: 12px;
  line-height: 17px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pd-project-health {
  display: inline-flex;
  min-height: 22px;
  align-items: center;
  border-radius: 999px;
  padding: 0 8px;
  font-size: 12px;
  font-weight: 650;
  white-space: nowrap;
}

.pd-project-health--normal { background: #e3f7ef; color: #0f8f72; }
.pd-project-health--warn { background: #fff3d8; color: #c77816; }
.pd-project-health--danger { background: #fff0ef; color: #d84b45; }

.pd-project-card .pd-priority,
.pd-project-card .pd-project-cycle {
  display: inline-flex;
  min-width: 28px;
  height: 22px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  padding: 0 7px;
  font-size: 12px;
  font-weight: 700;
  line-height: 1;
  white-space: nowrap;
}

.pd-project-card .pd-priority--p0 { background: #fff0ef; color: #d84b45; }
.pd-project-card .pd-priority--p1 { background: #fff3d8; color: #c77816; }
.pd-project-card .pd-priority--p2 { background: #e9f0ff; color: #1f57c9; }
.pd-project-card .pd-priority--p3,
.pd-project-card .pd-project-cycle { background: #eef2f6; color: #687386; }

.pd-project-stage-progress {
  display: flex;
  align-items: center;
  gap: 0;
  min-width: 0;
}

.pd-project-stage {
  position: relative;
  flex: 1 1 0;
  min-width: 0;
  padding-top: 15px;
  color: #687386;
  text-align: center;
}

.pd-project-stage::before {
  position: absolute;
  top: 4px;
  right: 0;
  left: 0;
  height: 2px;
  background: #d9e1ec;
  content: "";
}

.pd-project-stage:first-child::before { left: 50%; }
.pd-project-stage:last-child::before { right: 50%; }

.pd-project-stage::after {
  position: absolute;
  top: 0;
  left: 50%;
  width: 10px;
  height: 10px;
  border: 2px solid #c6d1df;
  border-radius: 50%;
  background: #fff;
  content: "";
  transform: translateX(-50%);
}

.pd-project-stage.done::before,
.pd-project-stage.done::after {
  border-color: #0f8f72;
  background: #0f8f72;
}

.pd-project-stage.current::before { background: #246bfe; }
.pd-project-stage.current::after { border-color: #246bfe; box-shadow: inset 0 0 0 3px #246bfe; }
.pd-project-stage.paused::before { background: #c77816; }
.pd-project-stage.paused::after { border-color: #c77816; box-shadow: inset 0 0 0 3px #c77816; }

.pd-project-stage-row {
  display: block;
  min-width: 0;
}

.pd-project-stage-row > strong {
  display: block;
  min-width: 4em;
  overflow: hidden;
  color: #687386;
  font-size: 11px;
  font-weight: 400;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pd-project-stage.done .pd-project-stage-row > strong { color: #0f8f72; }
.pd-project-stage.current .pd-project-stage-row > strong { color: #246bfe; font-weight: 700; }

.pd-project-stage-dates {
  position: absolute;
  top: 4px;
  left: 100%;
  z-index: 2;
  display: grid;
  min-width: 0;
  align-items: center;
  justify-content: center;
  padding: 0 4px;
  background: #fff;
  line-height: 1;
  pointer-events: none;
  transform: translate(-50%, -27%);
}

.pd-project-stage-dates small,
.pd-project-stage-dates em {
  display: block;
  color: #687386;
  font-size: 11px;
  font-style: normal;
  line-height: 1.08;
  white-space: nowrap;
}

.pd-project-drawer {
  position: relative;
  z-index: 1001;
  display: flex;
  width: min(1280px, calc(var(--platform-layout-width, 100vw) - 64px));
  height: 100dvh;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #dce3ea;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 10px 28px rgb(35 45 63 / 12%);
}

.pd-edit-fieldset {
  min-width: 0;
  margin: 0;
  border: 0;
  padding: 0;
}

.pd-edit-fieldset:disabled {
  opacity: .78;
}

.pd-drawer-head {
  display: flex;
  min-height: 66px;
  flex-shrink: 0;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  border-bottom: 1px solid #dce3ea;
  padding: 11px 14px;
}

.pd-drawer-head-main {
  min-width: 0;
  flex: 1;
}

.pd-drawer-head h2 {
  margin: 0;
  overflow: hidden;
  color: #1f2933;
  font-size: 17px;
  font-weight: 800;
  line-height: 23px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pd-drawer-head p {
  margin: 2px 0 0;
  overflow: hidden;
  color: #687386;
  font-size: 12px;
  line-height: 17px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pd-drawer-actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}

.pd-drawer-actions .pd-quiet-button,
.pd-drawer-actions .pd-primary-button {
  min-height: 34px;
  border-radius: 7px;
  padding-inline: 12px;
  font-size: 13px;
}

.pd-drawer-actions .pd-icon-button {
  width: 35px;
  height: 35px;
  border: 1px solid #c7d2dc;
  border-radius: 7px;
}

.pd-project-detail-body {
  display: grid;
  grid-template-columns: 138px minmax(0, 1fr);
  min-height: 0;
  flex: 1;
}

.pd-project-detail-sidebar {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex-direction: column;
  border-right: 1px solid #dce3ea;
  background: #f8fafc;
}

.pd-project-detail-sidebar-actions {
  flex-shrink: 0;
  margin-top: auto;
  padding: 12px 12px calc(12px + 0px);
}

.pd-project-detail-sidebar-actions .pd-danger-button {
  width: 100%;
  min-height: 38px;
  padding-inline: 6px;
}

.pd-project-detail-tabs {
  display: grid;
  min-height: 0;
  align-content: start;
  gap: 8px;
  overflow-y: auto;
  padding: 12px;
}

.pd-project-detail-tabs button {
  display: flex;
  min-height: 38px;
  align-items: center;
  justify-content: space-between;
  gap: 5px;
  border: 1px solid #c7d2dc;
  border-radius: 7px;
  background: #fff;
  padding: 0 10px;
  color: #425064;
  cursor: pointer;
  font-size: 14px;
  font-weight: 700;
  text-align: left;
}

.pd-project-detail-tabs button:hover {
  border-color: #a9c2ff;
  background: #f7f9ff;
}

.pd-project-detail-tabs button.active {
  border-color: #246bfe;
  background: #246bfe;
  color: #fff;
}

.pd-project-detail-tabs small {
  font-size: 11px;
  opacity: .8;
}

.pd-project-detail-content {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-width: 0;
  min-height: 0;
}

.pd-stage-timeline {
  --pd-stage-date-control-width: 88px;
  --pd-stage-date-padding: 5px;
  --pd-stage-last-date-inset: 6px;
  --pd-stage-marker-date-clearance: 16px;
  position: relative;
  display: flex;
  min-height: 85px;
  align-items: center;
  gap: 0;
  padding: 24px 22px 18px;
  border-bottom: 1px solid #dce3ea;
  overflow-x: auto;
  overflow-y: hidden;
}

.pd-stage-item {
  position: relative;
  display: block;
  flex: 1 0 112px;
  min-width: 112px;
  border: 0;
  background: transparent;
  padding-top: 28px;
  color: #687386;
  cursor: pointer;
  font: inherit;
  text-align: center;
  appearance: none;
}

.pd-stage-item:not(button) { padding-top: 0; cursor: default; }

.pd-stage-item-select {
  display: block;
  width: 100%;
  min-width: 0;
  border: 0;
  background: transparent;
  padding: 28px 0 0;
  color: inherit;
  cursor: pointer;
  font: inherit;
  text-align: center;
  appearance: none;
}

.pd-stage-item:hover strong,
.pd-stage-item.selected strong,
.pd-stage-item-select:focus-visible strong {
  color: #246bfe;
  font-weight: 700;
}

.pd-stage-item.selected .pd-stage-item-marker {
  top: -2px;
  width: 25px;
  height: 25px;
  border-color: #246bfe;
  background: #fff;
  color: #246bfe;
  box-shadow: inset 0 0 0 4px #246bfe, 0 0 0 4px rgb(36 107 254 / 12%);
}

.pd-stage-item-select:focus-visible {
  outline: 2px solid rgb(36 107 254 / 45%);
  outline-offset: 5px;
  border-radius: 6px;
}

.pd-stage-item:focus-visible {
  outline: 2px solid rgb(36 107 254 / 45%);
  outline-offset: 5px;
  border-radius: 6px;
}

.pd-stage-item::after {
  position: absolute;
  top: 10px;
  right: 50%;
  width: 100%;
  height: 2px;
  background: #d9e1ec;
  pointer-events: none;
  content: "";
}

.pd-stage-item:first-child::after { display: none; }

.pd-stage-item-marker {
  position: absolute;
  top: 0;
  left: 50%;
  z-index: 1;
  display: flex;
  width: 21px;
  height: 21px;
  align-items: center;
  justify-content: center;
  border: 2px solid #c6d1df;
  border-radius: 50%;
  background: #fff;
  color: #687386;
  font-size: 9px;
  font-weight: 800;
  transform: translateX(-50%);
}

.pd-stage-item-dates {
  position: absolute;
  top: 4px;
  left: 100%;
  z-index: 2;
  display: grid;
  min-width: 0;
  align-items: center;
  justify-content: center;
  padding: 0 var(--pd-stage-date-padding);
  background: #fff;
  line-height: 1;
  transform: translate(-50%, -27%);
}

.pd-stage-item:last-child .pd-stage-item-dates {
  right: var(--pd-stage-last-date-inset);
  left: auto;
  transform: translateY(-27%);
}

.pd-stage-item:not(button):last-of-type .pd-stage-item-dates {
  right: auto;
  left: max(
    calc(50% + var(--pd-stage-marker-date-clearance)),
    calc(100% - var(--pd-stage-date-control-width) - var(--pd-stage-date-padding) - var(--pd-stage-date-padding) - var(--pd-stage-last-date-inset))
  );
  transform: translateY(-27%);
}

.pd-stage-item-dates small,
.pd-stage-item-dates em {
  display: block;
  color: #687386;
  font-size: 11px;
  font-style: normal;
  line-height: 1.08;
  white-space: nowrap;
}

.pd-stage-timeline-date-picker {
  width: var(--pd-stage-date-control-width);
  pointer-events: auto;
}

.pd-stage-timeline-date-picker :deep(.pd-date-picker-control) {
  height: 22px;
  justify-content: center;
  gap: 3px;
  border: 1px solid transparent;
  background: transparent;
  padding: 0 2px;
  color: #687386;
  font-size: 11px;
  font-weight: 400;
}

.pd-stage-timeline-date-picker :deep(.pd-date-picker-control:hover:not(:disabled)) {
  border-color: transparent;
  background: #f1f5f9;
}

.pd-stage-timeline-date-picker :deep(.pd-date-picker-control:disabled) {
  background: transparent;
  color: #94a3b8;
}

.pd-stage-timeline-date-picker :deep(.pd-date-picker-control svg) {
  width: 12px;
  height: 12px;
}

.pd-stage-item.current .pd-stage-item-dates small,
.pd-stage-item.current .pd-stage-item-dates em {
  color: #687386;
  font-weight: 400;
}

.pd-stage-item strong {
  display: block;
  max-width: 76px;
  margin: 0 auto;
  overflow: hidden;
  color: #687386;
  font-size: 11px;
  font-weight: 400;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pd-stage-item small {
  display: block;
  margin-top: 3px;
  color: #687386;
  font-size: 11px;
}

.pd-stage-item.done::after { background: #0f8f72; }
.pd-stage-item.done .pd-stage-item-marker { border-color: #0f8f72; background: #0f8f72; color: #fff; }
.pd-stage-item.done strong { color: #0f8f72; }
.pd-stage-item.current::after { background: #246bfe; }
.pd-stage-item.current .pd-stage-item-marker { border-color: #246bfe; background: #fff; color: #246bfe; box-shadow: inset 0 0 0 3px #246bfe, 0 0 0 4px rgb(36 107 254 / 12%); }
.pd-stage-item.current strong,
.pd-stage-item.current small { color: #246bfe; font-weight: 700; }
.pd-stage-item.paused::after { background: #c77816; }
.pd-stage-item.paused .pd-stage-item-marker { border-color: #c77816; color: #c77816; box-shadow: inset 0 0 0 3px #c77816; }

.pd-project-detail-scroll {
  min-width: 0;
  min-height: 0;
  overflow: auto;
  padding: 14px;
}

.pd-task-pane,
.pd-attribute-detail,
.pd-progress-detail {
  min-width: 0;
}

.pd-detail-view-tabs {
  display: flex;
  min-height: 39px;
  align-items: center;
  gap: 2px;
  margin-bottom: 19px;
  border: 1px solid #dce3ea;
  border-radius: 8px;
  background: #f8fafc;
  padding: 2px;
}

.pd-detail-view-tabs button {
  min-height: 33px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  padding: 0 11px;
  color: #687386;
  cursor: pointer;
  font-size: 14px;
}

.pd-detail-view-tabs button.active,
.pd-detail-view-tabs button:hover {
  background: #fff;
  color: #1f2933;
  box-shadow: 0 1px 3px rgb(35 45 63 / 8%);
}

.pd-task-detail {
  overflow: hidden;
  border: 1px solid #a9c2ff;
  border-radius: 8px;
  background: #fff;
}

.pd-task-panel-head {
  display: flex;
  min-height: 56px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid #dce3ea;
  background: #f8fafc;
  padding: 9px 12px;
}

.pd-task-panel-head > div:first-child {
  display: flex;
  min-width: 0;
  align-items: baseline;
  gap: 7px;
}

.pd-task-panel-head > div:first-child strong {
  color: #1f2933;
  font-size: 13px;
  white-space: nowrap;
}

.pd-task-panel-head > div:first-child span {
  color: #687386;
  font-size: 11px;
  white-space: nowrap;
}

.pd-stage-owner {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 6px;
  color: #687386;
  font-size: 11px;
  white-space: nowrap;
}

.pd-stage-owner-select {
  width: 180px;
}

.pd-stage-owner input {
  width: 128px;
  height: 30px;
  border: 1px solid #c7d2dc;
  border-radius: 6px;
  background: #fff;
  padding: 0 8px;
  color: #334155;
  font-size: 12px;
  outline: 0;
}

.pd-stage-owner input:focus {
  border-color: #246bfe;
  box-shadow: 0 0 0 3px rgb(36 107 254 / 12%);
}

.pd-task-panel-head { flex-wrap: wrap; }

.pd-task-panel-head > div:first-child { flex: 1 1 280px; flex-wrap: wrap; }

.pd-task-panel-head > div:first-child span { white-space: normal; }

.pd-task-detail .pd-section-head {
  display: flex;
  min-height: 56px;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #dce3ea;
  background: #f8fafc;
  padding: 9px 12px;
}

.pd-section-head h3 {
  margin: 0;
  color: #425064;
  font-size: 14px;
  font-weight: 800;
}

.pd-section-head p {
  margin: 3px 0 0;
  color: #687386;
  font-size: 11px;
}

.pd-add-task {
  display: flex;
  gap: 7px;
  padding: 10px 12px 3px;
}

.pd-add-task input {
  min-width: 0;
  flex: 1;
  height: 34px;
  border: 1px solid #c7d2dc;
  border-radius: 6px;
  padding: 0 10px;
  outline: 0;
  color: #334155;
  font-size: 12px;
}

.pd-add-task input:focus {
  border-color: #246bfe;
  box-shadow: 0 0 0 3px rgb(36 107 254 / 12%);
}

.pd-task-row {
  display: flex;
  min-height: 57px;
  align-items: center;
  gap: 9px;
  border-bottom: 1px solid #dce3ea;
  padding: 0 12px;
}

.pd-task-row:last-child { border-bottom: 0; }

.pd-task-check {
  display: flex;
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 1px solid #c6d1df;
  border-radius: 4px;
  background: #fff;
  color: #fff;
  cursor: pointer;
}

.pd-task-check.done { border-color: #0f8f72; background: #0f8f72; }
.pd-task-main { min-width: 0; flex: 1; }
.pd-task-main strong { display: block; overflow: hidden; color: #1f2933; font-size: 12px; font-weight: 700; line-height: 18px; text-overflow: ellipsis; white-space: nowrap; }
.pd-task-main strong.done { color: #8a98aa; text-decoration: line-through; }
.pd-task-main span { display: block; margin-top: 2px; color: #8a98aa; font-size: 10px; }
.pd-task-status, .pd-task-risk { display: inline-flex; flex-shrink: 0; align-items: center; gap: 4px; border-radius: 4px; padding: 4px 6px; font-size: 10px; font-weight: 700; white-space: nowrap; }
.pd-task-status.done { background: #e3f7ef; color: #0f8f72; }
.pd-task-status.active { background: #e9f0ff; color: #1f57c9; }
.pd-task-status.normal { background: #eef2f6; color: #687386; }
.pd-task-status.warn { background: #fff3d8; color: #c77816; }
.pd-task-status.danger, .pd-task-risk { background: #fff0ef; color: #d84b45; }
.pd-detail-empty { padding: 24px 12px; color: #8a98aa; font-size: 12px; text-align: center; }
.pd-stage-output-list { display: flex; flex-direction: column; gap: 8px; margin-top: 14px; border-top: 1px solid #e5edf6; padding-top: 12px; }
.pd-stage-output-list > strong { color: #475569; font-size: 12px; }
.pd-stage-output-row { display: flex; min-width: 0; align-items: center; gap: 10px; border: 1px solid #e5edf6; border-radius: 6px; padding: 8px 10px; color: #475569; font-size: 12px; }
.pd-stage-output-row > span:first-child { min-width: 120px; font-weight: 700; }
.pd-stage-output-attachments { display: flex; min-width: 0; flex-wrap: wrap; gap: 8px; }
.pd-stage-output-attachments a { min-width: 0; overflow: hidden; border: 1px solid #e1e8f0; border-radius: 6px; background: #f8fafc; padding: 7px 9px; color: #2563eb; text-overflow: ellipsis; white-space: nowrap; }
.pd-stage-output-row small { color: #94a3b8; }

.pd-task-table-wrap {
  min-width: 0;
  overflow-x: auto;
}

.pd-task-table {
  --pd-task-cell-inline-padding: 8px;
  width: 100%;
  min-width: 1360px;
  border-collapse: collapse;
  table-layout: fixed;
}

.pd-task-table th,
.pd-task-table td {
  border-bottom: 1px solid #dce3ea;
  padding: 8px var(--pd-task-cell-inline-padding);
  text-align: left;
  vertical-align: middle;
}

.pd-task-table th {
  background: #f8fafc;
  color: #687386;
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}

.pd-task-table td {
  color: #425064;
  font-size: 11px;
}

.pd-task-table th:nth-child(1) { width: 18%; }
.pd-task-table th:nth-child(2) { width: 15%; }
.pd-task-table th:nth-child(3) { width: 15%; }
.pd-task-table th:nth-child(4) { width: 10%; }
.pd-task-table th:nth-child(5) { width: 11%; }
.pd-task-table th:nth-child(6) { width: 10%; }
.pd-task-table th:nth-child(7) { width: 7%; }
.pd-task-table th:nth-child(8) { width: 9%; }
.pd-task-table th:nth-child(9) { width: 5%; }

.pd-task-table tr.completed {
  background: #eef1f4;
}

.pd-task-table tr.is-task-dragging { opacity: 0.55; }
.pd-task-table tr.is-drop-before > td { box-shadow: inset 0 2px 0 #246bfe; }
.pd-task-table tr.is-drop-after > td { box-shadow: inset 0 -2px 0 #246bfe; }

.pd-task-title-cell {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 7px;
}

.pd-project-task-drag-handle {
  display: inline-flex;
  width: 24px;
  height: 28px;
  flex: 0 0 24px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: #8a98aa;
  cursor: grab;
}

.pd-project-task-drag-handle:hover { background: #eef4ff; color: #246bfe; }
.pd-project-task-drag-handle:active { cursor: grabbing; }
.pd-project-task-drag-handle:focus-visible { outline: 2px solid #246bfe; outline-offset: 1px; }
.pd-project-task-drag-handle:disabled { cursor: not-allowed; opacity: 0.4; }

.pd-task-title-cell strong {
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
  color: #1f2933;
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pd-task-title-cell strong.done {
  color: #8a98aa;
  text-decoration: line-through;
}

.pd-task-title-trigger {
  display: flex;
  width: 100%;
  height: 30px;
  min-width: 0;
  flex: 1 1 auto;
  align-items: center;
  overflow: hidden;
  border: 1px solid #c7d2dc;
  border-radius: 6px;
  background: #fff;
  appearance: none;
  margin: 0;
  padding: 0 8px;
  color: #1f2933;
  cursor: pointer;
  font-family: inherit;
  font-size: 12px;
  font-weight: 700;
  line-height: normal;
  text-align: left;
  text-overflow: ellipsis;
  vertical-align: middle;
  white-space: nowrap;
}

.pd-task-title-trigger:not(:disabled):hover { border-color: #a9c2ff; background: #f8fbff; color: #1f57c9; }
.pd-task-title-trigger:focus-visible { border-color: #246bfe; outline: 0; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-task-title-trigger.done { color: #8a98aa; text-decoration: line-through; }
.pd-task-title-trigger:disabled { cursor: not-allowed; opacity: .58; }

.pd-task-detail-trigger {
  display: flex;
  width: 100%;
  height: 30px;
  min-width: 0;
  align-items: center;
  gap: 7px;
  overflow: hidden;
  border: 1px solid #c7d2dc;
  border-radius: 6px;
  background: #fff;
  appearance: none;
  margin: 0;
  padding: 0 8px;
  color: #687386;
  cursor: pointer;
  font-family: inherit;
  font-size: 11px;
  line-height: normal;
  text-align: left;
  vertical-align: middle;
  white-space: nowrap;
}

.pd-task-detail-trigger:hover { border-color: #a9c2ff; background: #f8fbff; color: #1f57c9; }
.pd-task-detail-trigger:focus-visible { border-color: #246bfe; outline: 0; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-task-detail-trigger > span { min-width: 0; overflow: hidden; flex: 1 1 auto; text-overflow: ellipsis; }
.pd-task-detail-trigger > em { display: inline-flex; flex: 0 0 auto; align-items: center; gap: 2px; color: #246bfe; font-size: 10px; font-style: normal; font-weight: 800; }

.pd-task-detail-trigger > span { color: #000; }

.pd-task-detail-trigger > span.is-empty { color: #687386; }

.pd-fixed-task,
.pd-task-required {
  display: inline-flex;
  flex-shrink: 0;
  min-height: 21px;
  align-items: center;
  border-radius: 999px;
  background: #e9f0ff;
  padding: 0 7px;
  color: #1f57c9;
  font-size: 10px;
  white-space: nowrap;
}

.pd-task-required {
  background: #eef2f6;
  color: #687386;
}

.pd-task-progress-text,
.pd-table-value {
  display: inline-flex;
  min-height: 30px;
  max-width: 100%;
  align-items: center;
  overflow: hidden;
  border: 1px solid #dce3ea;
  border-radius: 6px;
  background: #fff;
  padding: 0 8px;
  color: #687386;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pd-task-progress-text {
  display: flex;
  color: #8a98aa;
}

.pd-task-table .pd-task-check {
  width: 18px;
  height: 18px;
}

.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }

.pd-table-input {
  width: 100%;
  min-width: 0;
  height: 30px;
  border: 1px solid #c7d2dc;
  border-radius: 6px;
  background: #fff;
  padding: 0 8px;
  color: #334155;
  outline: 0;
  font-size: 11px;
}

.pd-table-input:focus {
  border-color: #246bfe;
  box-shadow: 0 0 0 3px rgb(36 107 254 / 12%);
}

.pd-table-select-control { width: 100%; min-width: 0; }
.pd-table-date-control { width: 100%; min-width: 0; }
.pd-table-date-control--compact :deep(.pd-date-picker-control) {
  gap: 4px;
  padding-inline: 7px;
}
.pd-table-date-control--compact :deep(.pd-date-picker-control span) {
  font-size: 11px;
  letter-spacing: -0.01em;
}
.pd-task-status-select { min-width: 104px; }
.pd-task-tone-control {
  --pd-task-tone-border: #cfd8e3;
  --pd-task-tone-surface: #eef2f6;
  --pd-task-tone-text: #566477;
  --pd-filter-selected-surface: var(--pd-task-tone-surface);
  --pd-filter-selected-text: var(--pd-task-tone-text);
}
.pd-task-status-tone--active { --pd-task-tone-border: #b7cafa; --pd-task-tone-surface: #e9f0ff; --pd-task-tone-text: #1f57c9; }
.pd-task-status-tone--done,
.pd-task-risk-tone--normal { --pd-task-tone-border: #a9ddcb; --pd-task-tone-surface: #e3f7ef; --pd-task-tone-text: #0f8f72; }
.pd-task-status-tone--review,
.pd-task-risk-tone--attention { --pd-task-tone-border: #ead19d; --pd-task-tone-surface: #fff3d8; --pd-task-tone-text: #a65f0b; }
.pd-task-status-tone--blocked,
.pd-task-risk-tone--danger { --pd-task-tone-border: #e9b8b4; --pd-task-tone-surface: #fff0ef; --pd-task-tone-text: #c83f39; }
.pd-task-tone-control :deep(.pd-searchable-filter-control) {
  border-color: var(--pd-task-tone-border);
  background: var(--pd-task-tone-surface);
  transition: background-color 120ms ease, border-color 120ms ease, box-shadow 120ms ease;
}
.pd-task-tone-control :deep(input),
.pd-task-tone-control :deep(.pd-searchable-filter-chevron) {
  color: var(--pd-task-tone-text);
  font-weight: 700;
}
.pd-table-input::placeholder { color: #a0adbc; }
.pd-table-value { width: 100%; justify-content: flex-start; }

.pd-rollback-bar {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  border-bottom: 1px solid #cfe0ff;
  background: #e9f0ff;
  padding: 8px 14px;
}

.pd-rollback-bar label { display: inline-flex; align-items: center; gap: 6px; color: #1f57c9; font-size: 12px; font-weight: 700; }
.pd-rollback-select { width: 220px; min-width: 180px; font-weight: 400; }
.pd-rollback-bar input { min-width: 180px; height: 30px; border: 1px solid #a9c2ff; border-radius: 6px; background: #fff; padding: 0 8px; color: #334155; font-size: 12px; outline: 0; }
.pd-rollback-bar input:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }

.pd-detail-form-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px 12px;
  margin-bottom: 17px;
}

.pd-detail-section {
  margin-top: 14px;
  border: 1px solid #dce3ea;
  border-radius: 8px;
  background: #fff;
  padding: 13px;
}

.pd-detail-section:first-child { margin-top: 0; }
.pd-detail-section-head { display: flex; min-height: 39px; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.pd-detail-section-head :is(h3, h4) { margin: 0; color: #334155; font-size: 14px; font-weight: 800; }
.pd-detail-section-head p { margin: 3px 0 0; color: #8a98aa; font-size: 11px; line-height: 17px; }
.pd-detail-section-actions { display: inline-flex; align-items: center; gap: 8px; }
.pd-section-count { flex-shrink: 0; color: #687386; font-size: 11px; }
.pd-readonly-value { display: flex; min-height: 36px; align-items: center; border: 1px solid #e1e8f0; border-radius: 6px; background: #f8fafc; padding: 0 10px; color: #475569; font-size: 13px; font-weight: 700; }
.pd-readonly-value--danger { border-color: #f3c6c3; background: #fff5f4; color: #d84b45; }

.pd-requirement-section-head,
  .pd-requirement-section-head .pd-detail-section-actions { flex-wrap: wrap; }

.pd-attribute-detail .pd-form-field--wide { grid-column: 1 / -1; }

.pd-attribute-detail .pd-readonly-value { min-width: 0; overflow-wrap: anywhere; white-space: normal; }

.pd-attribute-detail textarea { overflow-wrap: anywhere; }

.pd-participant-section--nested { border-top: 1px solid #e1e8f0; padding-top: 13px; }

@media (max-width: 1080px) {
  .pd-attribute-detail .pd-stage-schedule-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pd-attribute-detail .pd-stage-schedule-row > div:first-child { grid-column: 1 / -1; }
}

.pd-participant-list { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.pd-participant-chip { display: flex; min-width: 0; min-height: 48px; align-items: center; gap: 9px; border: 1px solid #e1e8f0; border-radius: 7px; background: #f8fafc; padding: 7px 9px; }
.pd-participant-avatar { display: inline-flex; width: 30px; height: 30px; flex: 0 0 30px; align-items: center; justify-content: center; border-radius: 50%; background: #e8f1ff; color: #246bfe; font-size: 12px; font-weight: 800; }
.pd-participant-chip > span:nth-child(2) { display: grid; min-width: 0; flex: 1; gap: 2px; }
.pd-participant-chip strong { overflow: hidden; color: #334155; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.pd-participant-chip small { overflow: hidden; color: #8a98aa; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.pd-participant-chip em,
.pd-participant-option em { flex: 0 0 auto; border-radius: 4px; background: #e8f1ff; padding: 2px 6px; color: #246bfe; font-size: 10px; font-style: normal; font-weight: 700; }

.pd-stage-schedule-list { display: grid; gap: 8px; }
.pd-schedule-warnings { margin-bottom: 10px; border: 1px solid #f5cf9d; border-radius: 6px; background: #fff9ec; padding: 8px 10px; color: #8a4811; font-size: 12px; line-height: 1.6; }
.pd-schedule-warnings p { display: flex; align-items: flex-start; gap: 7px; margin: 0; overflow-wrap: anywhere; }
.pd-schedule-warnings p + p { margin-top: 5px; }
.pd-schedule-warnings svg { flex: none; margin-top: 2px; }
.pd-stage-schedule-row { display: grid; grid-template-columns: minmax(190px, 1fr) minmax(150px, .7fr) minmax(150px, .7fr); gap: 12px; align-items: end; border: 1px solid #e1e8f0; border-radius: 7px; background: #fbfdff; padding: 10px; }
.pd-stage-schedule-row > div { min-width: 0; align-self: center; }
.pd-stage-schedule-row > div strong { display: block; overflow: hidden; color: #334155; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.pd-stage-schedule-row > div span { display: block; margin-top: 4px; color: #8a98aa; font-size: 11px; }
.pd-stage-schedule-row label,
.pd-stage-schedule-owner,
.pd-stage-date-field { display: grid; min-width: 0; gap: 5px; }
.pd-stage-date-input { display: flex; min-width: 0; align-items: center; gap: 5px; }
.pd-stage-date-input :deep(.pd-date-picker) { flex: 1; min-width: 0; }
.pd-stage-date-input > button { flex: 0 0 32px; min-height: 32px; }
.pd-stage-date-input > button:disabled { cursor: not-allowed; opacity: .6; }
.pd-stage-schedule-row label > span,
.pd-stage-schedule-owner > span,
.pd-stage-date-field > span { color: #687386; font-size: 11px; font-weight: 700; }
.pd-stage-schedule-row input { width: 100%; height: 32px; min-width: 0; border: 1px solid #c7d2dc; border-radius: 6px; background: #fff; padding: 0 8px; color: #334155; font-size: 12px; outline: 0; }
.pd-stage-schedule-row input:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }

.pd-linked-requirement-list { display: grid; gap: 7px; }
.pd-linked-requirement-list article { display: grid; gap: 7px; border: 1px solid #e1e8f0; border-radius: 7px; background: #f8fafc; padding: 10px; }
.pd-linked-requirement-list article.pd-linked-requirement-card { --pd-requirement-accent: var(--pd-requirement-priority-text, #94a3b8); border-left-width: 4px; border-left-color: var(--pd-requirement-accent); }
.pd-linked-requirement-card { container: project-linked-requirement / inline-size; }
.pd-linked-requirement-list article.pd-linked-software-requirement-card { border-left-width: 4px; border-left-color: var(--pd-requirement-priority-text, #94a3b8); }
.pd-linked-requirement-head { display: flex; align-items: center; justify-content: space-between; gap: 9px; }
.pd-linked-requirement-head > span:first-child { color: #687386; font-size: 11px; font-weight: 700; white-space: nowrap; }
.pd-linked-requirement-status { flex-shrink: 0; border-radius: 4px; border-color: var(--pd-requirement-stage-border, transparent); background: var(--pd-requirement-stage-background, #e8f1ff); padding: 2px 6px; color: var(--pd-requirement-stage-text, #246bfe); font-size: 10px; font-weight: 700; }
.pd-linked-requirement-content { display: grid; min-width: 0; gap: 5px; }
.pd-linked-requirement-content strong { min-width: 0; overflow: hidden; color: #334155; font-size: 12px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.pd-linked-requirement-content small { overflow: hidden; color: #8a98aa; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.pd-linked-requirement-meta { display: flex; align-items: center; gap: 6px; }
.pd-linked-requirement-meta span { border: 1px solid #dbe5ef; border-radius: 4px; background: #fff; padding: 2px 6px; color: #687386; font-size: 10px; font-weight: 700; }
.pd-linked-requirement-meta span.pd-linked-requirement-priority { background: var(--pd-requirement-priority-background, #fff); color: var(--pd-requirement-priority-text, #687386); }
.pd-requirement-picker { max-height: min(720px, calc(100vh - 32px)); }
.pd-requirement-search { width: 100%; min-width: 0; }
.pd-requirement-picker-list { display: grid; gap: 7px; overflow-y: auto; }
.pd-requirement-option { --pd-requirement-accent: var(--pd-requirement-priority-text, #94a3b8); display: flex; min-width: 0; align-items: flex-start; gap: 9px; border: 1px solid #e1e8f0; border-left: 4px solid var(--pd-requirement-accent); border-radius: 7px; background: #f8fafc; padding: 10px; cursor: pointer; }
.pd-requirement-option.priority-p0 { --pd-requirement-accent: var(--pd-requirement-priority-text, #e64b7a); }
.pd-requirement-option.priority-p1 { --pd-requirement-accent: var(--pd-requirement-priority-text, #c77816); }
.pd-requirement-option.priority-p2 { --pd-requirement-accent: var(--pd-requirement-priority-text, #246bfe); }
.pd-requirement-option.priority-p3 { --pd-requirement-accent: var(--pd-requirement-priority-text, #687386); }
.pd-requirement-option.historical { border-style: dashed; background: #fffaf0; }
.pd-requirement-picker-hint { margin: 0; color: #64748b; font-size: 12px; line-height: 18px; }
.pd-requirement-option:has(input:checked) { border-color: #9ebcff; border-left-color: var(--pd-requirement-accent); background: #f2f6ff; }
.pd-requirement-option > input { flex: 0 0 auto; margin-top: 3px; accent-color: #246bfe; }
.pd-requirement-option > span:not(.pd-project-requirement-card-content) { display: grid; min-width: 0; gap: 3px; }
.pd-requirement-option strong { color: #64748b; font-size: 11px; }
.pd-requirement-option em { overflow: hidden; color: #334155; font-size: 12px; font-style: normal; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.pd-requirement-option small { overflow: hidden; color: #8a98aa; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.pd-requirement-option b { color: #246bfe; font-size: 10px; font-weight: 700; }
.pd-requirement-option.historical b { color: #a16207; }
.pd-requirement-option:not(:has(input:checked)) b { color: #68809a; }
.pd-requirement-picker-error { display: flex; align-items: center; justify-content: space-between; gap: 10px; border: 1px solid #f1c4c1; border-radius: 6px; background: #fff5f4; padding: 9px 10px; color: #a52c29; font-size: 11px; }
.pd-requirement-picker-actions { display: inline-flex; align-items: center; gap: 8px; }
.pd-participant-picker { width: min(760px, 100%); height: min(680px, calc(100dvh - 32px)); max-height: min(680px, calc(100dvh - 32px)); }
.pd-participant-picker > .pd-modal-body { gap: 0; overflow: hidden; background: #f8fafc; padding: 16px; }
.pd-participant-directory-error { display: flex; min-height: 180px; flex: 1; align-items: center; justify-content: center; gap: 12px; border: 1px solid #bfdbfe; border-radius: 7px; background: #eff6ff; padding: 16px; color: #1d4ed8; font-size: 12px; }
.pd-participant-directory { display: flex; min-height: 0; flex: 1; flex-direction: column; gap: 10px; }
.pd-participant-directory-toolbar { display: flex; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 12px; }
.pd-participant-selection-count { display: inline-flex; min-height: 30px; flex: 0 0 auto; align-items: center; border-radius: 5px; background: #eaf1ff; padding: 0 10px; color: #1f57c9; font-size: 11px; font-weight: 750; }
.pd-participant-pane { display: flex; min-width: 0; min-height: 0; flex-direction: column; overflow: hidden; border: 1px solid #dbe5ef; border-radius: 7px; background: #fff; }
.pd-participant-directory > .pd-participant-pane { flex: 1; }
.pd-participant-pane-head { display: flex; min-height: 43px; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 10px; border-bottom: 1px solid #e8eef5; padding: 0 12px; }
.pd-participant-pane-head strong { color: #334155; font-size: 12px; font-weight: 750; }
.pd-participant-pane-head span { color: #8a98aa; font-size: 10px; font-weight: 650; }
.pd-participant-search { width: min(430px, 100%); min-width: 260px; }
.pd-participant-picker-list { display: grid; min-height: 0; align-content: start; overflow-y: auto; }
.pd-participant-option { display: grid; grid-template-columns: 20px 30px minmax(0, 1fr) minmax(72px, auto) auto; min-height: 56px; align-items: center; gap: 9px; border-bottom: 1px solid #eef2f7; background: #fff; padding: 8px 11px; cursor: pointer; }
.pd-participant-option:hover { background: #f8fbff; }
.pd-participant-option.selected { background: #eff6ff; }
.pd-participant-option:last-child { border-bottom: 0; }
.pd-participant-option.locked { cursor: default; }
.pd-participant-option > input { width: 18px; height: 18px; margin: 0; accent-color: #246bfe; }
.pd-participant-option-main { display: grid; min-width: 0; gap: 3px; }
.pd-participant-option-main strong { overflow: hidden; color: #334155; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.pd-participant-option-main small { overflow: hidden; color: #8a98aa; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.pd-participant-user-id { overflow: hidden; color: #687386; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.pd-participant-selected-label { display: inline-flex; flex: 0 0 auto; align-items: center; gap: 3px; border-radius: 4px; background: #dbeafe; padding: 2px 6px; color: #1d4ed8; font-size: 10px; font-weight: 700; }
.pd-participant-pane-empty { display: flex; min-height: 110px; flex: 1; flex-direction: column; align-items: center; justify-content: center; gap: 7px; padding: 16px; color: #94a3b8; font-size: 11px; text-align: center; }
.pd-participant-pane-empty svg { color: #cbd5e1; }
.pd-participant-footer-actions { display: flex; align-items: center; gap: 8px; }
.pd-participant-footer-actions > button { width: 104px; min-width: 104px; min-height: 34px; padding: 0 10px; }

.pd-form-field { display: flex; min-width: 0; flex-direction: column; gap: 6px; }
.pd-form-field > span { color: #687386; font-size: 12px; font-weight: 700; }
.pd-form-field input, .pd-form-field select, .pd-form-field textarea { width: 100%; border: 1px solid #c7d2dc; border-radius: 6px; outline: 0; background: #fff; padding: 8px 10px; color: #334155; font-size: 13px; }
.pd-form-field input, .pd-form-field select { height: 36px; }
.pd-form-field textarea { resize: vertical; line-height: 19px; }
.pd-form-field input:focus, .pd-form-field select:focus, .pd-form-field textarea:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-rich-editor { min-height: 180px; max-height: 360px; overflow: auto; border: 1px solid #c7d2dc; border-radius: 6px; background: #fff; padding: 9px 10px; color: #334155; font-size: 13px; line-height: 1.6; outline: 0; }
.pd-rich-editor:empty::before { color: #a0adbc; content: attr(data-placeholder); }
.pd-rich-editor:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-rich-editor[contenteditable="false"] { background: #f8fafc; color: #64748b; cursor: default; }
.pd-rich-editor img, .pd-rich-editor video { display: block; max-width: 100%; max-height: 180px; margin: 6px 0; border-radius: 6px; background: #f8fafc; }
.pd-rich-editor figure { margin: 6px 0; }
.pd-rich-editor--text-only :deep(img),
.pd-rich-editor--text-only :deep(video),
.pd-rich-editor--text-only :deep(audio),
.pd-rich-editor--text-only :deep(picture),
.pd-rich-editor--text-only :deep(svg),
.pd-rich-editor--text-only :deep(canvas),
.pd-rich-editor--text-only :deep(figure) { display: none; }
.pd-form-hint { color: #8a98aa; font-size: 11px; }
.pd-form-error { color: #b42318; font-size: 11px; line-height: 17px; }

.pd-progress-hero { border-bottom: 1px solid #dce3ea; padding-bottom: 20px; }
.pd-progress-hero > div:first-child { display: flex; align-items: flex-end; justify-content: space-between; }
.pd-progress-hero span { color: #687386; font-size: 12px; }
.pd-progress-hero strong { color: #246bfe; font-size: 30px; line-height: 35px; }
.pd-big-progress { height: 9px; margin-top: 12px; border-radius: 999px; background: #e8edf3; }
.pd-big-progress i { display: block; height: 100%; border-radius: inherit; background: #246bfe; }
.pd-activity-list { padding-top: 8px; }
.pd-activity-row { display: flex; gap: 10px; padding: 11px 0; }
.pd-activity-dot { width: 8px; height: 8px; flex-shrink: 0; margin-top: 5px; border-radius: 50%; background: #246bfe; box-shadow: 0 0 0 4px #e9f0ff; }
.pd-activity-row strong { color: #425064; font-size: 12px; }
.pd-activity-row p { margin: 3px 0; color: #687386; font-size: 11px; line-height: 18px; }
.pd-activity-row small { color: #8a98aa; font-size: 10px; }

.pd-empty-block {
  display: flex;
  min-height: 270px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: #8a98aa;
}

.pd-projects-surface > .pd-empty-block {
  min-height: 0;
  flex: 1 1 auto;
}

.pd-empty-block svg { color: #c7d2dc; }
.pd-empty-block strong { color: #687386; font-size: 13px; }
.pd-empty-block span { font-size: 11px; }


.pd-modal-layer {
  position: fixed;
  inset: 0;
  z-index: 1100;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow-y: auto;
  background: rgb(15 23 42 / 28%);
  padding: 68px 16px 24px;
}

.pd-modal-body { display: flex; min-height: 0; flex: 1; flex-direction: column; gap: 17px; overflow-y: auto; padding: 20px; }
.pd-task-modal { width: min(760px, calc(var(--platform-layout-width, 100vw) - 32px)); }
.pd-task-detail-actions { display: inline-flex; align-items: center; gap: 8px; }
.pd-small-modal { width: min(520px, calc(var(--platform-layout-width, 100vw) - 32px)); }
.pd-task-attachments { display: grid; gap: 12px; border-top: 1px solid #e2e8f0; padding-top: 14px; }
.pd-task-attachments-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; color: #475569; font-size: 12px; font-weight: 700; }
.pd-task-attachments > a { overflow: hidden; border: 1px solid #e1e8f0; border-radius: 6px; background: #f8fafc; padding: 8px 9px; color: #246bfe; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.pd-task-attachments > small { color: #a0adbc; font-size: 11px; }
.pd-modal-foot-hint { margin-right: auto; color: #a0adbc; font-size: 11px; }
.pd-modal .pd-form-field input:disabled { background: #f1f5f9; color: #94a3b8; cursor: not-allowed; }
.pd-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 12px; margin: 0; }
.pd-form-field--wide { width: 100%; }
.pd-modal .pd-form-field > span { color: #475569; font-size: 11px; font-weight: 750; }
.pd-modal .pd-form-field em { color: #dc2626; font-style: normal; }
.pd-modal .pd-form-field input,
.pd-modal .pd-form-field select,
.pd-modal .pd-form-field textarea { border-color: #dbe5ef; font-size: 12px; font-weight: 600; }
.pd-modal .pd-form-field input,
.pd-modal .pd-form-field select { height: 35px; }
.pd-modal .pd-form-field textarea { line-height: 19px; }
.pd-modal-foot { display: flex; min-height: 66px; flex-shrink: 0; align-items: center; justify-content: flex-end; gap: 8px; border-top: 1px solid #e2e8f0; background: #fbfdff; padding: 12px 20px; }

.pd-project-drawer {
    width: calc(var(--platform-layout-width, 100vw) - var(--app-desktop-sidebar-width));
  }

.pd-project-detail-content--progress { grid-template-rows: minmax(0, 1fr); }

.pd-project-detail-content--progress > .pd-project-detail-scroll { overflow: hidden; padding: 0; }

.pd-progress-detail {
    --pd-progress-inset: 14px;
    display: grid;
    height: 100%;
    min-height: 0;
    grid-template-rows: auto minmax(0, 1fr);
  }

.pd-progress-summary { display: block; min-width: 0; padding: var(--pd-progress-inset) var(--pd-progress-inset) 0; }

.pd-progress-scroll { display: block; min-width: 0; min-height: 0; overflow: auto; padding: 0 var(--pd-progress-inset) var(--pd-progress-inset); }

.pd-progress-scroll:focus-visible { outline: 2px solid #246bfe; outline-offset: -2px; }
</style>
