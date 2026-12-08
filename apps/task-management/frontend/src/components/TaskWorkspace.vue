<script setup>
import { computed, defineAsyncComponent, inject, nextTick, onBeforeUnmount, onMounted, provide, ref, shallowRef, useId, watch } from "vue";
import { createTreeCommand, projectTreeOperations, retryableTreeError, treePreviewRoots } from "@/taskTreeOperations";
import { createTaskSaveQueue, taskSaveQueueKey } from "@/taskSaveQueue";
import { createTaskMapLocalEdits, taskMapLocalEditsKey } from "@/taskMapLocalEdits";
import { mapWriteContext, mapCommandRequest, adaptMapResponse, materializeWorkspace, mapTimelineVersion,
  personalConversionDocuments, parseMapPosition, advanceMapClipboard, isMapContextError } from "@/taskMapDocument";
import { projectTaskPlanningChange, TASK_PLANNING_HORIZONS } from "@/taskPlanningHorizon";
import { createTaskFollowState, taskFollowStateKey } from "@/taskFollowState";
import { createTaskProcessReadState, taskProcessReadStateKey } from "@/taskProcessReadState";
import { createTaskAcceptanceHighlights, taskAcceptanceHighlightKey } from "@/taskAcceptanceHighlight";
import { taskAcceptanceLocation } from "@/taskAcceptanceNavigation";
import { createTaskAdministratorContext, bindTaskAdministratorScope,
  taskAdministratorApiKey, taskPermissionsMatchMode } from "@/taskAdministratorMode";
import { createTaskApiTransport } from "@/api";
import TaskSaveStatus from "./TaskSaveStatus.vue";
import TaskLabelsInput from "./TaskLabelsInput.vue";
import TaskWorkflowFilter from "./TaskWorkflowFilter.vue";
import TaskPoolPanel from "./TaskPoolPanel.vue";
import { isPlaceablePoolItem, poolReferenceSupported as poolItemReferenceSupported } from "@/taskPoolAcceptance";
import DepartmentDispatchDialog from "./DepartmentDispatchDialog.vue";
import TaskReminderGroup from "./TaskReminderGroup.vue";
const ExternalTaskActions = defineAsyncComponent(() => import("./ExternalTaskActions.vue"));
import TaskReminderResponseDialog from "./TaskReminderResponseDialog.vue";
import { dailyCollaborationBranches, dailyWorkDayBranches } from "@/taskDailyWork";
import { departmentCollaborationBranches, personalProgressGroups } from "@/taskWorkHub";
import { draftTaskLabels } from "@/taskLabels";
const TaskSelectionActionDialog = defineAsyncComponent(() => import("./TaskSelectionActionDialog.vue"));
const TaskShortcutHelp = defineAsyncComponent(() => import("./TaskShortcutHelp.vue"));
const TaskDisplaySettings = defineAsyncComponent(() => import("./TaskDisplaySettings.vue"));
import { directoryOptionFields } from "@/useTaskDirectorySearch";
import { nestPersonalMasterMemo, selectedTodoTimelineDay, todoTimelineDayPickerTree } from "@/taskTodoTimelineDayPicker";
import { isPersonalTaskGroup, personalTaskGroupMoveError } from "@/taskPersonalTaskGroups";
import { PERSONAL_TASK_STATUSES, PERSONAL_TASK_HORIZONS, selectPersonalTaskFilters } from "@/taskPersonalTaskFilters";
import { capturePersonalTaskCollapseState, restorePersonalTaskCollapsedIds } from "@/taskPersonalTaskCollapseState";
import { personalTaskUnfinishedCounts } from "@/taskPersonalTaskCounts";
import { isTaskViewRoot, loadTaskViewModes, restoreTaskViewModes, saveTaskViewMode, saveTaskViewModeSnapshot, taskViewBoardTree, taskViewModeKey,
  viewBoardRelationship, viewBoardWorkflowFilters } from "@/taskViewBoard";
import { loadTaskViewExitState, saveTaskViewExitState } from "@/taskViewExitState";
import { emptyTaskOperationHistory, rememberTaskOperation, completeTaskHistoryAction,
  taskHistoryContinuationTokens } from "@/taskOperationHistory";
import { createTaskSourceResolver, taskSourceResolverKey, taskSourceNavigationKey,
  taskSourceTaskId, taskSourceDestination, personalTaskSourcePosition } from "@/taskSource";
import { filterTaskTreeByWorkflowStages } from "@/taskTreeWorkflowFilter";
import { useTaskManualArchive } from "@/useTaskManualArchive";
import { archiveDrop, archiveLabelNodeId, ARCHIVE_ROOT_ID } from "@/taskManualArchive";
import { CALENDAR_DAY_COUNT, calendarDate, calendarMonthStart, calendarWeekStart, calendarDays, calendarContains, shiftCalendarDate } from "@/taskCalendar";
import {
  Building2,
  Archive,
  Check,
  ChevronLeft,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  ChevronsDownUp,
  ChevronsUpDown,
  ClipboardPaste,
  Copy,
  Eye,
  EyeOff,
  Folder,
  FolderPlus,
  GripVertical,
  History,
  ListTodo,
  Link2,
  LoaderCircle,
  Pencil,
  Plus,
  Redo2,
  RotateCcw,
  Search,
  Send,
  Settings2,
  Scissors,
  ShieldCheck,
  Star,
  Tag,
  Trash2,
  Type,
  Undo2,
  UserRound,
  UsersRound,
  X,
} from "@lucide/vue";
import {
  loginSessionIdentityKey,
  PlatformDetailDrawer,
  PlatformRichTextEditor,
  sanitizeRichHtml,
} from "@platform-ui";

import ExampleDetailEditPicker from "@/components/examples/ExampleDetailEditPicker.vue";
import ExampleDateField from "@/components/examples/ExampleDateField.vue";
const DepartmentTreeSettings = defineAsyncComponent(() => import("@/components/DepartmentTreeSettings.vue"));
import { buildDepartmentHierarchy, departmentLayoutDrop, departmentRootOrder } from "@/taskDepartmentHierarchy";
import { flattenApplicationDepartments, orderApplicationDepartmentItems } from "@/taskDepartmentOrder";
import { planTreeDropOrder, supportsRelativeTreeDrop } from "@/taskTreeDrop";
import { taskConversionVersions } from "@/taskConversionVersions";
import { transferDestinationVersions, isTransferContextConflict } from "@/taskTransferContext";
import MindMapCanvas from "@/components/MindMapCanvas.vue";
import MindMapNode from "@/components/MindMapNode.vue";
import TaskAttachmentField from "@/components/TaskAttachmentField.vue";
const TaskCollectionView = defineAsyncComponent(() => import("@/components/TaskCollectionView.vue"));
const TaskHistoryDrawer = defineAsyncComponent(() => import("@/components/TaskHistoryDrawer.vue"));
const TaskProcessPanel = defineAsyncComponent(() => import("@/components/TaskProcessPanel.vue"));
const TaskRelationsPanel = defineAsyncComponent(() => import("@/components/TaskRelationsPanel.vue"));
const TaskArchiveSnapshot = defineAsyncComponent(() => import("@/components/TaskArchiveSnapshot.vue"));
const TaskTimelineBoard = defineAsyncComponent(() => import("@/components/TaskTimelineBoard.vue"));
const TaskOutgoingBoard = defineAsyncComponent(() => import("@/components/TaskOutgoingBoard.vue"));
import { personalBoardTasks } from "@/taskPersonalBoard";
import { DAILY_INCOMING_SUBTITLE, pinDailyIncomingLast } from "@/taskDailyIncoming";
const TaskDeleteDialog = defineAsyncComponent(() => import("@/components/TaskDeleteDialog.vue"));
const TaskTransferDialog = defineAsyncComponent(() => import("@/components/TaskTransferDialog.vue"));

const TASK_POOL_CACHE_TTL_MS = 10_000;
const taskPoolReadCache = new Map();
const taskPoolInFlight = new Map();

const TaskViewEditDialog = defineAsyncComponent(() => import("@/components/TaskViewEditDialog.vue"));
const TaskViewDeleteDialog = defineAsyncComponent(() => import("@/components/TaskViewDeleteDialog.vue"));
import TaskWorkflowStatusPanel from "@/components/TaskWorkflowStatusPanel.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {
  normalizeDepartment,
  normalizeCategory,
  normalizeMember,
  normalizeTaskMember,
  normalizeTaskAttachment,
  normalizeTaskNode,
  normalizeTodoVersions,
  normalizeTreeScope,
  normalizeTask as normalizeBaseTask,
  normalizeWorkspace as normalizeBaseWorkspace,
  formatDateOnly,
  projectionRootIdForScope,
  createTaskApi,
  treeOperationRequest,
  updateCategoryWithDirectoryRetry as retryCategoryUpdate,
  updateTaskWithDirectoryRetry as retryTaskUpdate,
  writeContext,
} from "@/taskApi";
import {
  composeTaskTreeNodes,
  projectCategoriesForView,
  projectTasksForView,
} from "@/taskTreeProjection";
import {
  assertQuickCreatePlacement,
  createNodeWithDirectoryRetry,
} from "@/taskQuickCreateRetry";
import {
  findMindMapSearchResults,
  mindMapSearchTokens,
  nextMindMapSearchResultId,
  projectMindMapSearchPaths,
} from "@/taskMindMapSearch";
import {
  loadTaskMindMapPreferences,
  normalizeMindMapWorkflowFilterStates,
  saveTaskMindMapPreferences,
  subscribeTaskMindMapPreferences,
} from "@/taskMindMapPreferences";
import {
  captureTaskMindMapCollapseState,
  loadPersonalWorkCollapseState,
  loadTaskMindMapCollapseState,
  restoreTaskMindMapCollapsedIds,
  saveTaskMindMapCollapseState,
} from "@/taskMindMapCollapseState";
import { saveTaskLastView, normalizeTaskWorkspaceView } from "@/taskLastViewState";
import { canTransferTaskFromCard, isLabelNode, isUnassignedTask, taskCardActions, taskCardAssignmentKey } from "@/taskNodePresentation";
import { datedTaskLocations, sortTaskLocations } from "@/taskNodeLocations";
import { createTaskSourcePathLoader, taskSourcePathKey } from "@/taskSourcePath";
import { continueAfterTaskProcessClose, createTaskProcessEditor, requestActiveTaskProcessClose, taskProcessDraftScopeKey } from "@/taskProcessEditor";
import { buildTodoTimelineSearchIndex, searchTodoTimelineIndex } from "@/taskTodoTimelineSearch";
import { taskTimelineWeekForDate } from "@/taskTimelineProjection";
import { constrainTodoTimelineCollapsedIds, isTodoTimelineStructureNode, isTodoTimelineTimeNode, todoTimelineTodayCollapsedIds } from "@/taskTodoTimelineFocus";
import {
  buildTaskTodoTimelineProjection,
  TODO_TIMELINE_UNCATEGORIZED_ID,
} from "@/taskTodoTimelineProjection";
import { applyTodoTimelineMutation, todoTimelineStateForDate } from "@/taskTodoTimelineProjection";
import {
  clearTaskNodeClipboard,
  loadTaskNodeClipboard,
  saveTaskNodeClipboard,
  taskNodeClipboardStorageKey,
} from "@/taskNodeClipboard";
import { canContainKind, normalizeTaskTitle } from "@/taskData";
import { taskBelongsToPersonalWork } from "@/taskTodoIncoming";
import { personalTaskMembership } from "@/taskPersonalTaskMembership";
import { personalFallbackNames, withoutAutomaticMemoBranches } from "@/taskPersonalFallback";
import { pinIncomingFallbackLast } from "@/taskPersonalTreeOrder";
import { EXTERNAL_ASSIGNEE_GROUPS, externalAssigneeSourceId, uniqueExternalAssigneeIds, groupExternalCreatedTasks } from "@/taskExternalCreatedGroups";
import {
  TASK_WORKFLOW_DISPLAY_STATES as TASK_WORKFLOW_STATES,
  TASK_INTERVENTION_DECISIONS,
  TASK_INTERVENTION_REPLY,
  taskWorkflowActionMeta,
  taskWorkflowTodayDateOnly,
  taskAllowedProcessActions,
  isTaskWorkflowTerminal,
} from "@/taskWorkflow";
import { focusModeCollapsedTreeNodeIds, initialCollapsedTreeNodeIds } from "@/treeLayout";

const props = defineProps({
  session: { type: Object, default: () => ({}) },
  initialView: { type: String, default: "company" },
  initialDepartmentId: { type: String, default: "" },
  openTaskRequest: { type: Object, default: null },
  detailSuspended: { type: Boolean, default: false },
  detailOnly: { type: Boolean, default: false },
  paneMode: { type: Boolean, default: false },
  paneActive: { type: Boolean, default: true },
  sharedClipboard: { type: Object, default: null },
  viewItems: { type: Array, default: null },
  // Parent apps may hold this component behind an authentication gate.  Keep
  // the prop optional so the workspace remains usable in isolated previews,
  // while still refusing reads until the gate reports readiness.
  sessionReady: { type: Boolean, default: true },
});

const emit = defineEmits([
  "toast",
  "error",
  "updated",
  "view-change",
  "request-view-change",
  "department-change",
  "detail-dirty-change",
  "detail-saving-change",
  "pane-focus",
  "pane-detail-open",
  "pane-detail-state",
  "pane-close",
  "clipboard-change",
  "pane-cross-preview",
  "pane-cross-preview-end",
  "pane-cross-drop",
  "source-navigate",
  "task-opened",
  "detail-closed",
]);

const VIEW_OPTIONS = [
  { id: "personal", label: "工作计划", tabLabel: "工作计划", description: "我的个人任务" },
  { id: "archive", label: "任务归档", tabLabel: "任务归档", description: "我的归档任务", fixed: true },
  { id: "department", label: "部门任务", tabLabel: "部门任务", description: "有权查看的各部门任务" },
  { id: "company", label: "公司任务", tabLabel: "公司任务", description: "公司派发和协同中的任务" },
];
const TODO_TIMELINE_VIEW = "todo_timeline";
const TODO_TIMELINE_MONTH_ID = "todo-timeline:month-picker";
const TODO_TIMELINE_ROOT_ID = "todo-timeline:root";
const OTHERS_ROOT_ID = "scope-root:others";
const CONTENT_TAB_IDS = ["mindmap", "timeline", "collection"];
const isCustomView = (view) => /^custom:\d+$/.test(String(view || ""));
const customViewId = (view) => isCustomView(view) ? String(view).slice(7) : "";
const canRenameUserView = (view) => Boolean(
  view && !view.fixed && view.id !== "personal" && view.key !== "personal"
    && view.canEditView !== false && view.canRenameView !== false,
);
const canDeleteUserView = (view) => Boolean(
  view && !view.fixed && view.id !== "personal" && view.key !== "personal" && view.canDeleteView !== false,
);


const PROJECTION_ROOT_SCOPES = Object.freeze({
  company: ["company"],
  department: ["department"],
  others: ["person"],
  personal: ["person"],
});

const PROJECTION_ROOT_COPY = Object.freeze({
  company: { title: "公司", meta: "公司任务与标签" },
  department: { title: "部门", meta: "部门任务与标签" },
  person: { title: "总目录", meta: "个人任务与标签" },
});

const NODE_CONTEXT_MENU_MARGIN = 8;
const QUICK_CREATE_NODE_PREFIX = "quick-create";
const NODE_TITLE_PREVIEW_LIMIT = 10;
const TASK_WRITE_CONFLICT_CODES = new Set([
  "WORKSPACE_REVISION_REQUIRED",
  "REVISION_CONFLICT",
  "ORG_REVISION_REQUIRED",
  "ORG_REVISION_CONFLICT",
  "TASK_VERSION_REQUIRED",
  "TASK_VERSION_CONFLICT",
]);

function blankNodeClipboard() {
  return {
    mode: "",
    copyScope: "current",
    includeDescendants: false,
    sourceId: "",
    sourceNodeId: "",
    sourceTreeKey: "",
    sourceNodeVersion: null,
    entityId: "",
    taskId: "",
    kind: "",
    title: "",
    projectionKey: "",
  };
}

function blankHistoryTarget() {
  return {
    kind: "",
    id: "",
    nodeId: "",
    title: "",
  };
}

function blankUndoAction() {
  return {
    token: "",
    label: "",
    revision: "",
  };
}

function blankTaskProcessRecordsState() {
  return { taskId: "", loading: false, error: "", records: [] };
}

function compactNodeTitle(value, fallback) {
  const title = String(value || "").trim() || fallback;
  const characters = Array.from(title);
  return characters.length > NODE_TITLE_PREVIEW_LIMIT
    ? `${characters.slice(0, NODE_TITLE_PREVIEW_LIMIT).join("")}....`
    : title;
}

function blankWorkspace() {
  return {
    user: { id: String(props.session?.userId || props.session?.id || ""), name: String(props.session?.nick || props.session?.name || "当前用户") },
    capabilities: {
      isCompanyAdmin: false,
      canManageDepartments: false,
      canManageTags: false,
      canManageCategories: false,
      canCreateRootCategory: false,
      canCreateCompanyTask: false,
      canCreateDepartmentTask: false,
      canCreatePersonalTask: false,
      // These are protocol capabilities, not authorization. All edit and
      // workflow permissions still come from the authorized single task GET.
      canEditTaskLabels: props.detailOnly,
      departmentAssignment: props.detailOnly,
      interdepartmentAssignment: props.detailOnly,
    },
    workspace: { id: "default-workspace", name: "任务工作区", ownerUserId: "", ownerName: "" },
    tasks: [],
    nodes: [],
    hasTaskNodeContract: false,
    categories: [],
    projectionRoots: [],
    departmentRoots: [],
    departments: [],
    tags: [],
    todoCategories: [],
    todoTaskCategories: [],
    todoTimelineVersions: [],
    personalCollectionVersions: [],
    personalWork: false,
    todoTaskIds: [],
    view: "",
    departmentId: "",
    treeUserId: "",
    userId: "",
    orgRevision: "",
    revision: "",
  };
}

function blankCollectionWorkspace() {
  return {
    tasks: [],
    nodes: [],
    categories: [],
    departments: [],
    employees: [],
    todoTimelineVersions: [],
    personalCollectionVersions: [],
    hasTaskNodeContract: false,
    revision: "",
    orgRevision: "",
  };
}

function taskWithoutTreePlacement(task = {}) {
  const taskId = String(task.id ?? task.taskId ?? "").trim();
  return {
    ...task,
    id: taskId,
    taskId,
    nodeId: "",
    parentNodeId: "",
    parentId: "",
    categoryId: "",
    categoryName: "",
    hasCategory: false,
    categoryHidden: false,
    treeScope: "",
    treeDepartmentId: "",
    treeDepartmentName: "",
    treeUserId: "",
    treeUserName: "",
    projectionRootId: "",
    sortOrder: 0,
    nodeVersion: undefined,
    canMoveNode: false,
    canRemoveNode: false,
    canCreateNode: false,
    permissionLevel: "none",
    aclVisible: null,
    directPermissions: [],
    effectivePermissions: [],
  };
}

const administratorContext = createTaskAdministratorContext();
const taskAdministratorMode = administratorContext.enabled;
const setTaskAdministratorMode = administratorContext.set;
const taskAdministratorModeGeneration = administratorContext.generation;
const baseTaskApi = createTaskApi(createTaskApiTransport(administratorContext));
provide(taskAdministratorApiKey, baseTaskApi);
const normalizeTask = item => bindTaskAdministratorScope(normalizeBaseTask(item), administratorContext);
const normalizeWorkspace = (...args) => {
  const result = normalizeBaseWorkspace(...args);
  return { ...result, tasks: result.tasks.map(task => bindTaskAdministratorScope(task, administratorContext)) };
};
const updateTaskWithDirectoryRetry = (id, payload, context, options) =>
  retryTaskUpdate(id, payload, context, { client: baseTaskApi, ...options });
const updateCategoryWithDirectoryRetry = (id, payload, context, options) =>
  retryCategoryUpdate(id, payload, context, { client: baseTaskApi, ...options });

const workspace = ref(blankWorkspace());
const documentCapabilitiesByPosition = computed(() => new Map((workspace.value.taskMapDocuments || []).flatMap(map =>
  Object.entries(map.nodeCapabilities || {}).map(([nodeId, capabilities]) => [`map:${map.id}:${nodeId}`, capabilities]))));
const collectionWorkspace = ref(blankCollectionWorkspace());
const contentTab = ref("mindmap");
const collectionSearchQuery = ref("");
const collectionFilter = ref("all");
const collectionWorkflowFilter = ref("all");
const mindMapSearchQuery = ref("");
const mindMapSearchOpen = ref(false);
const mindMapSearchTriggerRef = ref(null);
const mindMapSearchInputRef = ref(null);
const mindMapSearchCurrentId = ref("");
let mindMapSearchViewport = null;
const todoTimelineMonth = ref("");
const todoTimelineWeek = ref("");
const todoTimelineDay = ref("");
const todoCalendarStart = ref("");
const todoMemoSelected = ref(false);
const todoAllSelected = ref(false);
// false = dated navigation; true = My tasks; master = complete personal tree.
const todoMasterSelected = computed(() => todoAllSelected.value === "master");
const planHorizon = ref("short");
const todoArchiveSelected = computed(() => activeView.value === "archive");
const todoIncomingSelected = ref(false);
const todoFullTreeSelected = computed(() => Boolean(todoAllSelected.value || todoIncomingSelected.value
  || todoMemoSelected.value));
const personalTaskGroups = ref({ all: "active", incoming: "active" });
const defaultCollectionFilters = () => Object.fromEntries(["all", "incoming"].map((mode) =>
  [mode, { status: "active", horizon: "all" }]));
const collectionTaskFilters = ref(defaultCollectionFilters());
const myTaskFilters = computed({
  get: () => collectionTaskFilters.value[selectedPersonalTaskMode() || "all"] || { status: "all", horizon: "all" },
  set: (filters) => {
    const mode = selectedPersonalTaskMode() || "all";
    collectionTaskFilters.value = { ...collectionTaskFilters.value, [mode]: filters };
  },
});
const personalTaskGroup = computed({
  get: () => personalTaskGroups.value[selectedPersonalTaskMode()] || "active",
  set: (group) => {
    const mode = selectedPersonalTaskMode();
    if (mode) personalTaskGroups.value = { ...personalTaskGroups.value, [mode]: group };
  },
});
const todoWeekSelected = ref(false);
const MEMO_ROOT_ID = "scope-root:memo";
const mindMapDisplaySettingsOpen = ref(false);
const administratorModeReloading = ref(false);
const administratorModeAvailable = computed(() => workspace.value.capabilities?.isCompanyAdmin === true);
const administratorModeSupported = computed(() => workspace.value.capabilities?.taskAdministratorModeSupported === true);
const administratorModeControls = {
  blocked: () => administratorModeSwitchBlocked(),
  change: changeAdministratorMode,
};
const administratorModeSwitchDisabled = computed(() => !administratorModeSupported.value || Boolean(administratorModeControls.blocked()));
const mindMapSettingsSections = computed(() => [
  { id: "display", label: "脑图显示" },
  { id: "task-information", label: "任务信息" },
  ...(activeView.value === "department" ? [{ id: "departments", label: "部门设置" }] : []),
  { id: "shortcuts", label: "快捷键" },
  ...(administratorModeAvailable.value ? [{ id: "administrator-mode", label: "管理员模式" }] : []),
]);
const mindMapMoreSettingsTriggerRef = ref(null);
const mindMapSettingsDialogId = `task-settings-${useId()}`;
const mindMapFocusMode = ref(false);
const showGlobalMinimap = ref(false);
const taskMode = ref(false);
const shortcutCreateKind = computed(() => taskMode.value ? "task" : "category");
const showTaskWorkflowState = ref(true);
const showTaskPlanningHorizon = ref(true);
const showTaskSource = ref(true);
const showTaskAssignee = ref(true);
const showTaskEstimatedCompletionDate = ref(true);
const normalizedMindMapSearchTokens = computed(() => mindMapSearchTokens(mindMapSearchQuery.value));
const mindMapPreferenceOwner = computed(() => String(
  props.session?.userId
  || workspace.value.user?.id
  || props.session?.id
  || props.session?.actorUserId
  || "",
).trim());
const mindMapWorkflowFilters = ref(normalizeMindMapWorkflowFilterStates());
const canvasWorkflowFilterStates = computed(() => todoArchiveSelected.value
  ? TASK_WORKFLOW_STATES.map(state => state.value) : mindMapWorkflowFilters.value);
const collectionActionState = ref({ busy: false, action: "", taskId: "", error: "" });
const collectionLoading = ref(false);
const collectionError = ref("");
const initialWorkspaceView = normalizeTaskWorkspaceView(props.initialView);
const mindMapView = ref(VIEW_OPTIONS.some((item) => item.id === initialWorkspaceView) || isCustomView(initialWorkspaceView) ? initialWorkspaceView : "company");
// The board always uses the signed-in user's personal work. Keep the mind-map
// view separately so board navigation cannot overwrite its last-view memory.
const activeView = computed({ get: () => contentTab.value === "timeline" ? "personal" : mindMapView.value,
  set: (view) => { mindMapView.value = view; } });
const boardTaskGroup = ref("active");
const isPersonalWork = computed(() => activeView.value === "personal" && workspace.value.personalWork === true);
const hasTodoTimeline = computed(() => activeView.value === TODO_TIMELINE_VIEW || isPersonalWork.value);
const userViews = ref([]);
watch(() => props.viewItems, (items) => {
  if (props.paneMode && Array.isArray(items)) userViews.value = items.filter((item) => !["others", TODO_TIMELINE_VIEW].includes(item.id));
}, { immediate: true });
const viewManagerRows = computed(() => [
  ...userViews.value.filter((view) => !view.hidden),
  ...userViews.value.filter((view) => view.hidden),
]);
const viewManagerOpen = ref(false);
const viewManagerTriggerRef = ref(null);
const viewManagerBusy = ref(false);
const viewManagerError = ref("");
const viewEditing = ref(null);
const viewEditError = ref("");
const viewEditDirty = ref(false);
const departmentPermissionEditing = ref(null);
const departmentPermissionNested = ref(false);
const departmentPermissionBusy = ref(false);
const departmentPermissionError = ref("");
const treePermissionDirty = ref(false);
const treePermissionTrigger = ref(null);
const departmentPreferenceBusy = ref(false);
const departmentPreferenceError = ref("");
let settingsGeneration = 0;
let userViewsLoadSequence = 0;
const viewContextMenu = ref({ viewId: "", x: 0, y: 0 });
const menuViewIsFixed = computed(() => !canRenameUserView(
  userViews.value.find((view) => view.id === viewContextMenu.value.viewId),
));
const menuViewCanDelete = computed(() => canDeleteUserView(
  userViews.value.find((view) => view.id === viewContextMenu.value.viewId),
));
const viewContextMenuRef = ref(null);
const pendingViewDelete = ref(null);
const viewDeleteFocusSelector = ref("");
let viewContextMenuTrigger = null;
const viewDragSourceId = ref("");
const viewDropTarget = ref({ id: "", position: "" });
const newViewName = ref("");
const newViewTabOpen = ref(false);
const newViewTabName = ref("");
const newViewTabError = ref("");
const newViewTabInputRef = ref(null);
const newViewTabTriggerRef = ref(null);
const viewTabRename = ref({ id: "", surface: "", value: "", error: "" });
let viewTabRenameInput = null;
let pendingViewTabClick = null;
const viewListRef = ref(null);
const splitContentRef = ref(null);
const secondaryPaneRef = ref(null);
const secondaryView = ref("");
const inheritedProcessDraftScope = inject(taskProcessDraftScopeKey, null);
const viewProcessDrafts = inheritedProcessDraftScope?.views || new Map();
provide(taskProcessDraftScopeKey, {
  views: viewProcessDrafts,
  forCurrentView() {
    const view = activeProjectionKey();
    if (!viewProcessDrafts.has(view)) viewProcessDrafts.set(view, new Map());
    return viewProcessDrafts.get(view);
  },
});
const focusedPane = ref("left");
const splitRatio = ref(0.5);
const secondaryDetailDirty = ref(false);
const secondaryDetailSaving = ref(false);
const secondaryDetailOpen = ref(false);
const dailyReminderDirty = ref(false), dailyReminderSaving = ref(false);
const departmentReminderDirty = ref(false), departmentReminderSaving = ref(false);
const departmentReminderTarget = shallowRef(null), departmentReminderDialogRef = ref(null);
const departmentReminderError = ref(""), departmentReminderBlocked = ref(false);
const departmentProcessEditor = createTaskProcessEditor(
  resume => departmentReminderDialogRef.value?.requestClose?.(resume) ?? false,
);
let departmentReminderWriteOwner = null;
const reminderDirty = computed(() => dailyReminderDirty.value || departmentReminderDirty.value);
const reminderSaving = computed(() => dailyReminderSaving.value || departmentReminderSaving.value);
const dailyRemindersRef = ref(null);
const dailyReminderState = ref({ items: [], dailyBoard: null, initialLoading: false, error: "" });
const reminderRefreshVersion = ref(0);
const taskRelationsBusy = ref(false);
const archiveFreezing = ref(false);
const splitActive = computed(() => !props.paneMode && Boolean(secondaryView.value)
  && contentTab.value === "mindmap");
const focusedViewId = computed(() => splitActive.value && focusedPane.value === "right"
  ? secondaryView.value : activeView.value);
// Both workspace instances resolve views through the same pane owner.
const viewPanes = inject("task-workspace-view-panes", null) || {
  get: (side) => side === "left" ? { canOpenTaskSource, navigateTaskLocation, previewPoolDrop, acceptPoolDrop,
    previewCrossPaneCopy, acceptListReferenceDrop, clearCrossPaneCopy, requestWorkflowStructureRefresh } : secondaryPaneRef.value,
};
provide("task-workspace-view-panes", viewPanes);
const SPLIT_MIN_PANE_WIDTH = 300;
const SPLIT_CLOSE_DISTANCE = 48;
const splitCloseSide = ref("");
let splitPointerId = null;
let splitPointerTarget = null;
watch(splitActive, (active) => {
  if (active) return;
  secondaryDetailOpen.value = false;
  secondaryDetailDirty.value = false;
  secondaryDetailSaving.value = false;
  focusedPane.value = "left";
  stopSplitResize();
});
const viewScrollEdges = ref({ overflow: false, left: false, right: false });
const viewListDragging = ref(false);
const VIEW_TAB_DRAG_THRESHOLD = 5;
let viewListDrag = null;
let viewListDragClickSuppressed = false;
let viewListDragClickTimer = null;
let viewListResizeObserver = null;
let viewScrollHoldDelay = null;
let viewScrollHoldInterval = null;
let viewScrollHoldRepeated = false;
const visibleViewTabs = computed(() => {
  const views = (userViews.value.length
    ? userViews.value.filter((view) => !view.hidden)
    : VIEW_OPTIONS.map((view) => ({ ...view, name: view.tabLabel })))
    .filter(view => view.id !== "archive");
  const archive = VIEW_OPTIONS.find(view => view.id === "archive");
  views.splice(views.findIndex(view => view.id === "personal") + 1, 0, { ...archive, name: archive.tabLabel });
  return views;
});

function updateViewScrollEdges() {
  const list = viewListRef.value;
  if (!list) {
    viewScrollEdges.value = { overflow: false, left: false, right: false };
    return;
  }
  const overflow = list.scrollWidth > list.clientWidth + 1;
  const end = Math.max(0, list.scrollWidth - list.clientWidth);
  viewScrollEdges.value = {
    overflow,
    left: overflow && list.scrollLeft > 1,
    right: overflow && list.scrollLeft < end - 1,
  };
}

function moveViewTabs(direction, continuous = false) {
  const list = viewListRef.value;
  if (!list) return false;
  const end = Math.max(0, list.scrollWidth - list.clientWidth);
  if (direction < 0 ? list.scrollLeft <= 1 : list.scrollLeft >= end - 1) return false;
  const tab = list.querySelector(".mvp-view-tab, .mvp-view-tab-input");
  const gap = parseFloat(window.getComputedStyle(list).columnGap) || 0;
  list.scrollBy({ left: direction * ((tab?.offsetWidth || 80) + gap), behavior: continuous ? "auto" : "smooth" });
  return true;
}

function stopViewScrollHold() {
  if (viewScrollHoldDelay !== null) window.clearTimeout(viewScrollHoldDelay);
  if (viewScrollHoldInterval !== null) window.clearInterval(viewScrollHoldInterval);
  viewScrollHoldDelay = null;
  viewScrollHoldInterval = null;
}

function startViewScrollHold(event, direction) {
  if (event.button !== 0) return;
  stopViewScrollHold();
  viewScrollHoldRepeated = false;
  viewScrollHoldDelay = window.setTimeout(() => {
    viewScrollHoldDelay = null;
    viewScrollHoldRepeated = true;
    if (!moveViewTabs(direction, true)) return;
    viewScrollHoldInterval = window.setInterval(() => {
      if (!moveViewTabs(direction, true)) stopViewScrollHold();
    }, 120);
  }, 360);
}

function clickViewScrollArrow(event, direction) {
  if (event.detail !== 0 && viewScrollHoldRepeated) {
    viewScrollHoldRepeated = false;
    return;
  }
  viewScrollHoldRepeated = false;
  moveViewTabs(direction);
}

function startViewListDrag(event) {
  if (event.button !== 0 || event.pointerType !== "mouse" || !viewScrollEdges.value.overflow
    || event.target.closest(".mvp-view-add, .mvp-view-tab-input")) return;
  const list = event.currentTarget;
  const captureTarget = event.target.closest(".mvp-view-tab") || list;
  viewListDrag = { pointerId: event.pointerId, startX: event.clientX, startScrollLeft: list.scrollLeft, moved: false };
  captureTarget.setPointerCapture(event.pointerId);
}

function moveViewListDrag(event) {
  const drag = viewListDrag;
  if (!drag || drag.pointerId !== event.pointerId) return;
  const distance = event.clientX - drag.startX;
  if (!drag.moved && Math.abs(distance) <= VIEW_TAB_DRAG_THRESHOLD) return;
  if (!drag.moved) {
    drag.moved = true;
    viewListDragging.value = true;
    clearPendingViewTabClick();
  }
  event.preventDefault();
  event.currentTarget.scrollLeft = drag.startScrollLeft - distance;
}

function endViewListDrag(event) {
  if (!viewListDrag || viewListDrag.pointerId !== event.pointerId) return;
  const moved = viewListDrag.moved;
  viewListDrag = null;
  viewListDragging.value = false;
  if (moved && event.type === "pointerup") {
    viewListDragClickSuppressed = true;
    window.clearTimeout(viewListDragClickTimer);
    viewListDragClickTimer = window.setTimeout(() => {
      viewListDragClickSuppressed = false;
      viewListDragClickTimer = null;
    }, 0);
  }
}

function suppressViewListDragClick(event) {
  if (!viewListDragClickSuppressed) return;
  event.preventDefault();
  event.stopPropagation();
}

watch(viewListRef, (list) => {
  viewListResizeObserver?.disconnect();
  if (list && typeof ResizeObserver !== "undefined") {
    viewListResizeObserver ||= new ResizeObserver(updateViewScrollEdges);
    viewListResizeObserver.observe(list);
  }
  nextTick(updateViewScrollEdges);
}, { flush: "post" });
watch([visibleViewTabs, newViewTabOpen, viewManagerOpen], () => nextTick(updateViewScrollEdges), { flush: "post" });
const departmentViewId = ref(String(props.initialDepartmentId || "").trim());
const personalViewUserId = ref("");
const authorizedExternalDepartmentId = ref("");
const loading = ref(true);
const saving = ref(false);
let activeTreeCommand = null;
let treeExecutionOwner = null;
const treeCommandExecuting = ref(false);
const treePreviews = shallowRef([]);
const taskApi = new Proxy(baseTaskApi, { get(api, method) {
  const original = api[method];
  if (typeof original !== "function") return original;
  return (...args) => {
    const documentRequest = mapCommandRequest(method, args, workspace.value);
    if (documentRequest) {
      const command = activeTreeCommand;
      const session = sessionContextKey();
      const accessRead = taskSaveQueue.beginRead();
      const pending = command ? command.request(documentRequest.route, documentRequest.payload)
        : api.runMapCommand({ ...documentRequest.payload, operationId: crypto.randomUUID() });
      return pending.then(response => {
        if (disposed || session !== sessionContextKey() || (command && !command.isCurrent?.())) {
          throw new DOMException("登录状态已变化", "AbortError");
        }
        if (!command && ["updateTask", "updateCategory", "updateTodoCategory"].includes(method)) applyDocumentResponse(response, { accessRead });
        return adaptMapResponse(response, method, args);
      });
    }
    const request = activeTreeCommand && treeOperationRequest(method, args);
    if (!request) return original(...args);
    const command = activeTreeCommand;
    return command.request(request.route, request.payload).then((response) => {
      if (!command.isCurrent?.()) throw new DOMException("登录状态已变化", "AbortError");
      return response;
    });
  };
} });
const inheritedTaskSaveQueue = inject(taskSaveQueueKey, null);
const sharedTaskSaveQueue = inheritedTaskSaveQueue || createTaskSaveQueue({
  save: async (id, payload, context, shouldRetry) => {
    const accessRead = taskSaveQueue.beginRead();
    const response = await updateTaskWithDirectoryRetry(id, payload, context, {
      shouldRetry, client: context.taskApiClient || baseTaskApi });
    if (shouldRetry()) {
      applyDocumentResponse(response, { accessRead, automaticNavigation: false });
      context.onAutomaticAcceptanceResponse?.(response);
    }
    return response;
  },
  read: (id) => taskApi.getTask(id),
  recover: async (id, operationId, isCurrent, context = {}) => {
    const accessRead = taskSaveQueue.beginRead();
    const response = await (context.taskApiClient || baseTaskApi).getTaskMutationReceipt(id, operationId);
    if (response?.taskMutationReceipt?.operationId === operationId
      && String(response.taskMutationReceipt.taskId) === String(id) && isCurrent()) {
      applyDocumentResponse(response, { accessRead, automaticNavigation: false });
      context.onAutomaticAcceptanceResponse?.(response);
    }
    return response;
  },
  normalize: normalizeBaseTask,
});
// Content still shares one save queue; workflow permissions remain view-local.
const taskSaveQueue = new Proxy(sharedTaskSaveQueue, { get(queue, key) {
  if (key === "project") return task => bindTaskAdministratorScope(queue.project(task), administratorContext);
  if (key === "enqueue") return operation => queue.enqueue({ ...operation,
    getContext: () => ({ ...operation.getContext?.(), taskApiClient: baseTaskApi,
      onAutomaticAcceptanceResponse: scheduleAutomaticAcceptanceLocation }) });
  return queue[key];
} });
provide(taskSaveQueueKey, sharedTaskSaveQueue);
const inheritedMapLocalEdits = inject(taskMapLocalEditsKey, null);
const mapLocalEdits = inheritedMapLocalEdits || createTaskMapLocalEdits({ queue: taskSaveQueue,
  send: payload => baseTaskApi.runMapCommand(payload), identity: () => sessionContextKey() });
provide(taskMapLocalEditsKey, mapLocalEdits);
const taskFollows = inject(taskFollowStateKey, null) || createTaskFollowState(taskApi.setTaskFollow);
provide(taskFollowStateKey, taskFollows);
const taskProcessReads = inject(taskProcessReadStateKey, null)
  || createTaskProcessReadState(() => sessionContextKey(), taskApi.markTaskProcessRead);
provide(taskProcessReadStateKey, taskProcessReads);
const inheritedAcceptanceHighlights = inject(taskAcceptanceHighlightKey, null);
const acceptanceHighlights = inheritedAcceptanceHighlights || createTaskAcceptanceHighlights();
provide(taskAcceptanceHighlightKey, acceptanceHighlights);
const acceptanceLocating = ref(false);
const acceptanceLocationReceipts = new Set();
watch(() => sessionContextKey(props.session), () => {
  acceptanceLocationReceipts.clear();
});
watch(() => sessionContextKey(props.session), () => {
  if (!inheritedAcceptanceHighlights) acceptanceHighlights.clear();
});
onBeforeUnmount(() => { if (!inheritedAcceptanceHighlights) acceptanceHighlights.clear(); });
const taskSaveState = shallowRef(taskSaveQueue.state());
const discardQueuedChangesOpen = ref(false);
const taskSavesPending = computed(() => taskSaveState.value.pendingCount > 0);
const treeInteractionBusy = computed(() => Boolean(taskSaveState.value.error
  || (nodeMoveBusy.value && !treeCommandExecuting.value)
  || taskSaveState.value.pendingCount > (taskSaveState.value.structurePendingCount || 0)));
const waitingForTaskSaves = ref(false);
const taskWorkflowWriter = Symbol("workflow-start");
const errorMessage = ref("");
const treeZoom = ref(1);
const initialTreeViewport = ref(null);
let exitStateSavedForUnmount = false;
const loadedProjectionKey = ref("");
const collapsedTaskIds = ref(new Set());
const searchCollapsedTaskIds = ref(null);
// Keep the layout input stable while selection, menus or zoom change.
const canvasCollapsedTaskIds = computed(() => {
  if (!normalizedMindMapSearchTokens.value.length) return [...collapsedTaskIds.value];
  if (searchCollapsedTaskIds.value) return [...searchCollapsedTaskIds.value];
  const revealed = new Set(mindMapSearchResults.value.flatMap(result => result.ancestorIds));
  return [...collapsedTaskIds.value].filter(id => !revealed.has(id));
});
const selectedTaskId = ref("");
const selectedTaskNodeId = ref("");
const selectedCategoryId = ref("");
const selectedFixedRootId = ref("");
const selectedTreeNodeIds = ref([]);
const mindMapCanvasRef = ref(null);
let nodeClipboardOperation = 0;
const nodeClipboard = ref(blankNodeClipboard());
const canvasCutNodeIds = computed(() => nodeClipboard.value.mode === "cut" ? nodeClipboard.value.selectedIds || [] : []);
watch(() => props.sharedClipboard, (value) => {
  if (!value && props.paneMode) {
    if (nodeClipboard.value.mode) resetNodeClipboard({ clearStored: false });
    return;
  }
  if (!value || JSON.stringify(value) === JSON.stringify(nodeClipboard.value)) return;
  nodeClipboardOperation += 1;
  nodeClipboard.value = { ...value };
}, { immediate: true });
watch(nodeClipboard, (value) => {
  if (props.paneMode && !value.mode && !props.sharedClipboard) return;
  emit("clipboard-change", { ...value });
});
const nodeMoveBusy = ref(false);
const operationHistory = ref(emptyTaskOperationHistory());
const lastUndoAction = computed(() => operationHistory.value.undo.at(-1) || blankUndoAction());
const lastRedoAction = computed(() => operationHistory.value.redo.at(-1) || blankUndoAction());
const undoBusy = ref(false);
const nodeDetailOpen = ref(false);
const historyOpen = ref(false);
const historyTarget = ref(blankHistoryTarget());
const historyTriggerElement = shallowRef(null);
const nodeDetailBodyRef = ref(null);
const nodeDetailPathAnchorId = ref("");
const nodeDetailEditing = ref(false);
const nodeDetailSaveError = ref("");
const detailNodeTitleEditing = ref(false);
const detailNodeTitleBaseline = ref("");
const detailNodeAssigneeOpen = ref(false);
const nodeDetailEditKind = ref("");
const nodeDetailEditSnapshot = ref("");
const nodeDetailEditTarget = ref(blankNodeDetailEditTarget());
const nodeDetailDiscardConfirmOpen = ref(false);
const nodeDetailDiscardAction = ref("");
const nodeDetailPendingNavigation = ref(null);
const taskLocationNavigationNodeId = ref("");
const taskLocationNavigationSnapshot = ref(null);
const taskLocationTimelineContext = ref(null);
const taskDetailRecord = ref(null);
const taskDetailLoading = ref(false);
const taskDetailError = ref("");
const taskWorkflowStatusPanelRef = ref(null);
const cardWorkflowStatusPanelRef = ref(null);
const cardWorkflowNodeId = ref("");
const cardWorkflowSnapshot = shallowRef(null);
watch(cardWorkflowNodeId, (nodeId) => {
  if (!nodeId) cardWorkflowSnapshot.value = null;
}, { flush: "sync" });
const taskProcessRefreshToken = ref(0);
const taskProcessRecordsState = ref(blankTaskProcessRecordsState());
const detailProcessPreviewOpen = ref(false);
const detailWorkflowActionOpen = ref(false);
const cardWorkflowActionOpen = ref(false);
const detailWorkflowDraftDirty = ref(false);
const cardWorkflowDraftDirty = ref(false);
const workflowActionOpen = computed(() => (
  detailWorkflowActionOpen.value || cardWorkflowActionOpen.value
));
const detailWorkflowActionSaving = ref(false);
const cardWorkflowActionSaving = ref(false);
const detailWorkflowActionWaiting = ref(false);
const cardWorkflowActionWaiting = ref(false);
const workflowActionWaiting = computed(() => (
  detailWorkflowActionWaiting.value || cardWorkflowActionWaiting.value
));
const workflowActionSaving = computed(() => (
  detailWorkflowActionSaving.value || cardWorkflowActionSaving.value
));
const taskTransferOpen = ref(false);
const taskTransferInline = ref(false);
const taskTransferTrigger = shallowRef(null);
const taskTransferSelection = ref("");
const taskTransferSaving = ref(false);
const taskTransferError = ref("");
const taskTransferCardContext = ref(null);
const taskTransferBaselineVersion = ref(null);
const taskAttachments = ref([]);
const pendingTaskFiles = ref([]);
const removedTaskAttachmentIds = ref([]);
const taskAttachmentError = ref("");
const taskAttachmentUploading = ref(false);
const persistedCreateTask = ref(null);
const nodeContextMenuRef = ref(null);
const nodeContextMenu = ref(blankNodeContextMenu());
const editorOpen = ref(false);
const editorMode = ref("create");
const editorDraft = ref(blankTaskDraft());
const directoryEmployees = ref([]);
const categoryEditorOpen = ref(false);
const categoryDraft = ref(blankCategoryDraft());
const nodeRename = ref(blankNodeRename());
const pendingQuickCreates = ref([]);
const savedQuickCreateIds = ref(new Map());
const inlineMetaEditor = ref(blankInlineTaskMetaEditor());
const selectionAction = ref(null);
const selectionActionDirty = ref(false);
const selectionActionBusy = ref(false);
const selectionActionError = ref("");
const selectionActionBlocked = ref(false);
const selectionActionReturnFocus = shallowRef(null);
const inlineMetaInteractionOpen = ref(false);
const pendingDelete = ref({ type: "", target: null });
const deletionPreparing = ref(false);
let disposed = false;
let workspaceLoadSequence = 0;
let authorizedWorkspaceRevision = "";
let pendingWorkspaceRead = null;
let collectionLoadSequence = 0;
let taskDetailLoadSequence = 0;
let pendingTaskDetail = null;
let departmentDirectoryReady = false;
let detailDirectoryReady = false;
let detailDirectoryRequest = null;
let nodeContextMenuTrigger = null;
let nodeDetailReturnFocus = null;
let nodeRenameSequence = 0;
let quickCreateNodeSequence = 0;
let nodeMoveOperation = 0;
let nodeMoveContextVersion = 0;
let taskLocationNavigationSequence = 0;
let cardWorkflowActionWasOpen = false;
let taskTransferOperation = 0;
let undoContextVersion = 0;
let undoSurfaceEpoch = 0;
let undoRegistrationSequence = 0;
let mindMapSearchFocusTimer = null;
let collapseInitializedProjectionKey = "";
let collapseStateOwner = "";
let personalTaskCollapseTree = null;
let personalTaskCollapseMode = "";
let workflowDateTimer = null;
const workflowDate = ref(taskWorkflowTodayDateOnly());

function refreshWorkflowDateIfNeeded() {
  const nextDate = taskWorkflowTodayDateOnly();
  if (disposed || nextDate === workflowDate.value) return;
  workflowDate.value = nextDate;
  // The workbench detail host needs the current business day without loading a tree.
  if (props.detailOnly) return;
  if (!props.sessionReady || !hasSessionIdentity(props.session)) return;
  void loadWorkspace({ silent: true });
  if (contentTab.value === "collection") void loadTaskCollection({ silent: true });
}

function resetProjectionCollapse() {
  initialTreeViewport.value = null;
  viewBoardStates.value = {};
  collapseInitializedProjectionKey = "";
  collapseStateOwner = "";
  personalTaskCollapseTree = null;
  personalTaskCollapseMode = "";
  todoTimelineMonth.value = "";
  todoTimelineWeek.value = "";
  todoTimelineDay.value = "";
  todoCalendarStart.value = "";
  todoMemoSelected.value = false;
  todoAllSelected.value = false;
  todoIncomingSelected.value = false;
  todoWeekSelected.value = false;
  collapsedTaskIds.value = new Set();
}

function nodeClipboardOwner() {
  return props.sessionReady && hasSessionIdentity(props.session)
    ? loginSessionIdentityKey(props.session) : "";
}

function restoreNodeClipboard() {
  if (props.paneMode) return;
  const saved = loadTaskNodeClipboard(nodeClipboardOwner());
  if (!saved || JSON.stringify(saved) === JSON.stringify(nodeClipboard.value)) return;
  nodeClipboardOperation += 1;
  nodeClipboard.value = saved;
}

function handleNodeClipboardStorage(event) {
  if (props.paneMode || !nodeClipboardOwner()
    || event.key !== taskNodeClipboardStorageKey(nodeClipboardOwner())) return;
  const saved = loadTaskNodeClipboard(nodeClipboardOwner());
  if (saved) {
    if (JSON.stringify(saved) === JSON.stringify(nodeClipboard.value)) return;
    nodeClipboardOperation += 1;
    nodeClipboard.value = saved;
  } else if (nodeClipboard.value.mode === "copy") {
    resetNodeClipboard({ clearStored: false });
  }
}

function resetNodeClipboard({ clearStored = true } = {}) {
  if (clearStored && nodeClipboard.value.mode === "copy" && !props.paneMode) {
    clearTaskNodeClipboard(nodeClipboardOwner());
  }
  nodeClipboardOperation += 1;
  nodeClipboard.value = blankNodeClipboard();
}

function clearUndoAction() {
  undoContextVersion += 1;
  undoSurfaceEpoch += 1;
  operationHistory.value = emptyTaskOperationHistory();
}

function createUndoRegistrationTicket() {
  undoRegistrationSequence += 1;
  return {
    operation: undoRegistrationSequence,
    surfaceEpoch: undoSurfaceEpoch,
  };
}

function invalidateNodeMoveContext() {
  nodeMoveContextVersion += 1;
}

function cancelTaskLocationNavigation() {
  taskLocationNavigationSequence += 1;
  taskLocationNavigationNodeId.value = "";
  taskLocationNavigationSnapshot.value = null;
  taskLocationTimelineContext.value = null;
}

function hasSessionIdentity(value = props.session) {
  return Boolean(value?.sessionId || value?.userId || value?.actorUserId);
}

function sessionContextKey(value = props.session) {
  // Identity alone is not enough: an app permission or proxy transition can
  // keep the same session while changing the server-side task projection.
  return [
    loginSessionIdentityKey(value),
    String(value?.canManageApp ?? ""),
    String(value?.appPermission ?? ""),
    String(value?.isSystemAdmin ?? ""),
    String(value?.authVersion ?? ""),
    String(value?.nick ?? value?.name ?? ""),
  ].join("|");
}

function invalidateReads() {
  workspaceLoadSequence += 1;
  authorizedWorkspaceRevision = "";
  collectionLoadSequence += 1;
  cancelTaskLocationNavigation();
  collectionLoading.value = false;
}

function captureSettingsContext() {
  const generation = settingsGeneration;
  const session = sessionContextKey();
  return () => !disposed && props.sessionReady && generation === settingsGeneration
    && session === sessionContextKey();
}

function resetWorkspaceForSession() {
  authorizedWorkspaceRevision = "";
  setTaskAdministratorMode(false);
  settingsGeneration++;
  if (!inheritedProcessDraftScope) viewProcessDrafts.clear();
  departmentReminderTarget.value = null;
  departmentProcessEditor.release();
  departmentReminderWriteOwner = null;
  departmentReminderDirty.value = departmentReminderSaving.value = departmentReminderBlocked.value = false;
  departmentReminderError.value = "";
  departmentPermissionEditing.value = null;
  departmentPermissionBusy.value = false;
  departmentPermissionError.value = "";
  departmentPermissionNested.value = false;
  treePermissionDirty.value = false;
  treePermissionTrigger.value = null;
  departmentPreferenceBusy.value = false;
  departmentPreferenceError.value = "";
  viewEditing.value = null;
  viewEditDirty.value = false;
  viewEditError.value = "";
  viewManagerBusy.value = false;
  viewManagerError.value = "";
  mindMapDisplaySettingsOpen.value = false;
  closeMindMapMoreSettings({ refocus: false });
  activeTreeCommand = null;
  treeExecutionOwner = null;
  treeCommandExecuting.value = false;
  treePreviews.value = [];
  selectionAction.value = null;
  selectionActionDirty.value = false;
  selectionActionError.value = "";
  selectionActionBlocked.value = false;
  selectionActionBusy.value = false;
  if (!inheritedTaskSaveQueue) taskSaveQueue.reset();
  pendingQuickCreates.value = [];
  savedQuickCreateIds.value = new Map();
  secondaryView.value = "";
  clearPendingViewTabClick();
  closeMindMapSearch({ refocus: false });
  viewManagerOpen.value = false;
  closeViewContextMenu();
  pendingViewDelete.value = null;
  newViewTabOpen.value = false;
  newViewTabName.value = "";
  newViewTabError.value = "";
  viewTabRename.value = { id: "", surface: "", value: "", error: "" };
  resetViewDrag();
  selectedFixedRootId.value = "";
  invalidateNodeMoveContext();
  clearUndoAction();
  workspace.value = blankWorkspace();
  collectionWorkspace.value = blankCollectionWorkspace();
  collectionError.value = "";
  collectionActionState.value = { busy: false, action: "", taskId: "", error: "" };
  directoryEmployees.value = [];
  selectedTaskId.value = "";
  selectedTaskNodeId.value = "";
  selectedCategoryId.value = "";
  if (!props.paneMode) resetNodeClipboard({ clearStored: false });
  resetNodeHistory();
  resetTaskTransfer();
  nodeDetailOpen.value = false;
  nodeDetailPathAnchorId.value = "";
  nodeDetailEditing.value = false;
  nodeDetailEditKind.value = "";
  nodeDetailEditSnapshot.value = "";
  nodeDetailEditTarget.value = blankNodeDetailEditTarget();
  nodeDetailDiscardConfirmOpen.value = false;
  nodeDetailDiscardAction.value = "";
  nodeDetailPendingNavigation.value = null;
  taskLocationNavigationNodeId.value = "";
  taskLocationNavigationSnapshot.value = null;
  clearTaskDetailData();
  closeNodeContextMenu();
  resetProjectionCollapse();
  treeZoom.value = 1;
  loadedProjectionKey.value = "";
  personalViewUserId.value = "";
  authorizedExternalDepartmentId.value = "";
  departmentDirectoryReady = false;
  resetTaskEditor();
  resetCategoryEditor();
  resetNodeRename();
}

const taskTitleEditors = new WeakMap();
function resizeTaskTitleEditor(element) {
  if (!element.isConnected || !element.getClientRects().length) return;
  const style = getComputedStyle(element);
  const border = parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth);
  const maximum = parseFloat(style.maxHeight);
  const scrollTop = element.scrollTop;
  element.style.height = "auto";
  const height = Math.min(element.scrollHeight + border, maximum);
  element.style.height = `${height}px`;
  element.style.overflowY = element.scrollHeight + border > height + 1 ? "auto" : "hidden";
  element.scrollTop = scrollTop;
}
const vTaskTitleRows = {
  mounted(element) {
    let width = -1;
    const resize = () => resizeTaskTitleEditor(element);
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width === width) return;
      width = entry.contentRect.width;
      resize();
    });
    taskTitleEditors.set(element, { observer, resize });
    element.addEventListener("input", resize);
    observer.observe(element);
    nextTick(resize);
  },
  updated(element) { nextTick(() => resizeTaskTitleEditor(element)); },
  beforeUnmount(element) {
    const state = taskTitleEditors.get(element);
    state?.observer.disconnect();
    if (state) element.removeEventListener("input", state.resize);
    taskTitleEditors.delete(element);
  },
};

function blankTaskDraft() {
  return {
    id: "",
    nodeId: "",
    content: "",
    detailHtml: "",
    assigneeUserIds: [],
    assigneeDepartmentId: "",
    assigneeDepartmentName: "",
    participantUserIds: [],
    startDate: "",
    estimatedCompletionDate: "",
    planningHorizon: "short",
    taskLabels: [],
    taskLabelText: "",
    completionConfirmationRequired: false,
    parentId: "",
    categoryId: "",
    categoryHidden: false,
    tagId: "",
    originScope: "company",
    originDepartmentId: "",
    treeScope: "company",
    treeDepartmentId: "",
    treeUserId: "",
    treeViewId: "",
    projectionRootId: "scope-root:company",
    recipients: [],
  };
}

function blankCategoryDraft() {
  return {
    id: "",
    name: "",
    parentId: "",
    parentHidden: false,
    treeScope: "company",
    treeDepartmentId: "",
    treeUserId: "",
    treeViewId: "",
    projectionRootId: "scope-root:company",
  };
}

function blankNodeRename() {
  return {
    mode: "",
    kind: "",
    entityId: "",
    nodeId: "",
    value: "",
    originalValue: "",
    baseline: null,
    saving: false,
    error: "",
    selectAllRequest: 0,
    assignmentValue: "",
    mentionOriginalValue: "",
    createContext: null,
  };
}

function blankInlineTaskMetaEditor() {
  return {
    open: false,
    field: "",
    taskId: "",
    nodeId: "",
    source: "",
    assignmentValue: "",
    originalAssignmentValue: "",
    content: "",
    originalContent: "",
    baseline: null,
    startDate: "",
    estimatedCompletionDate: "",
    saving: false,
    error: "",
  };
}

function blankNodeContextMenu() {
  return {
    open: false,
    surface: "node",
    x: 0,
    y: 0,
    treeId: "",
    kind: "",
    entityId: "",
    taskId: "",
    title: "",
    childCount: 0,
    projectionRootId: "",
  };
}

function blankNodeDetailEditTarget() {
  return { kind: "", id: "", writeContext: {}, baseline: null };
}

function normalizedAssigneeIds(value) {
  return [...new Set((Array.isArray(value) ? value : [])
    .map((userId) => String(userId || "").trim())
    .filter(Boolean))];
}

function singleAssigneeIds(value) {
  return normalizedAssigneeIds(value).slice(0, 1);
}

const taskAssigneeSelection = computed({
  get: () => taskInlineAssignment(editorDraft.value).value,
  set: (value) => {
    const assignment = parseInlineAssignmentValue(Array.isArray(value) ? value[0] : value);
    if (!assignment.type || !assignment.id) {
      editorDraft.value.assigneeUserIds = [];
      editorDraft.value.assigneeDepartmentId = "";
      editorDraft.value.assigneeDepartmentName = "";
      return;
    }
    const update = prepareInlineTaskAssignment(editorDraft.value, assignment.value, {
      includeRecipients: editorMode.value === "create",
    });
    if (update.error) {
      showNotice(update.error);
      return;
    }
    editorDraft.value.assigneeUserIds = update.assigneeUserId ? [update.assigneeUserId] : [];
    editorDraft.value.assigneeDepartmentId = update.assigneeDepartmentId || "";
    editorDraft.value.assigneeDepartmentName = update.assigneeDepartmentName || "";
    editorDraft.value.recipients = update.recipients;
  },
});

function assigneeSignature(value) {
  return normalizedAssigneeIds(value).sort().join("|");
}

function taskAssigneeNames(task = {}) {
  const names = Array.isArray(task.assigneeUserNames)
    ? task.assigneeUserNames.map((name) => String(name || "").trim()).filter(Boolean)
    : [];
  return names[0] || String(task.assigneeUserName || "").trim();
}

function taskAssignmentScope(source) {
  return source.sourceScope || (source.personalWorkOwnerId ? "person" : "")
    || (!source.id ? source.treeScope : "") || source.originScope || source.treeScope;
}

function taskAssignmentType(source = {}) {
  const scope = taskAssignmentScope(source);
  if (scope === "department" && workspace.value.capabilities.interdepartmentAssignment) return "either";
  return scope === "company" ? "department" : "employee";
}

function assignmentSourceDepartment(source) {
  if (taskAssignmentScope(source) !== "department") return "";
  const id = String(source.sourceDepartmentId || (!source.id && source.treeDepartmentId)
    || source.originDepartmentId || "");
  return String(workspace.value.departmentDisplayIds?.[id] || id);
}

function inlineAssignmentValue(type, targetId) {
  const normalizedType = ["department", "employee"].includes(type) ? type : "";
  const normalizedId = String(targetId || "").trim();
  return normalizedType && normalizedId ? `${normalizedType}:${normalizedId}` : "";
}

function parseInlineAssignmentValue(value) {
  const match = String(value || "").trim().match(/^(department|employee):(.*)$/);
  if (!match?.[2]) return { type: "", id: "", value: "" };
  return {
    type: match[1],
    id: match[2],
    value: inlineAssignmentValue(match[1], match[2]),
  };
}

function taskInlineAssignment(task = {}) {
  const departmentId = String(task.assigneeDepartmentId || "");
  if (departmentId) return {
    type: "department", id: departmentId,
    label: task.assigneeDepartmentName || allDepartments.value.find(item => item.id === departmentId)?.name || departmentId,
    value: inlineAssignmentValue("department", departmentId),
  };
  const assigneeUserId = singleAssigneeIds(
    task.assigneeUserIds?.length ? task.assigneeUserIds : [task.assigneeUserId],
  )[0] || "";
  if (assigneeUserId) {
    return {
      type: "employee",
      id: assigneeUserId,
      label: taskAssigneeNames(task) || assigneeUserId,
      value: inlineAssignmentValue("employee", assigneeUserId),
    };
  }
  return { type: "", id: "", label: "", value: "" };
}

function taskDetailEditFingerprint(
  draft = {},
  { pendingFiles = pendingTaskFiles.value, removedIds = removedTaskAttachmentIds.value } = {},
) {
  return JSON.stringify({
    content: String(draft.content || ""),
    detailHtml: sanitizeRichHtml(draft.detailHtml || ""),
    assigneeUserIds: singleAssigneeIds(draft.assigneeUserIds),
    assigneeDepartmentId: String(draft.assigneeDepartmentId || ""),
    participantUserIds: normalizedAssigneeIds(draft.participantUserIds).sort(),
    startDate: String(draft.startDate || ""),
    estimatedCompletionDate: String(draft.estimatedCompletionDate || ""),
    planningHorizon: draft.planningHorizon === "long" ? "long" : "short",
    taskLabels: draftTaskLabels(draft),
    completionConfirmationRequired: draft.completionConfirmationRequired === true,
    parentId: String(draft.parentId || ""),
    categoryId: String(draft.categoryId || ""),
    tagId: String(draft.tagId || ""),
    originScope: String(draft.originScope || ""),
    originDepartmentId: String(draft.originDepartmentId || ""),
    treeScope: String(draft.treeScope || ""),
    treeDepartmentId: String(draft.treeDepartmentId || ""),
    treeUserId: String(draft.treeUserId || ""),
    treeViewId: String(draft.treeViewId || ""),
    projectionRootId: String(draft.projectionRootId || ""),
    pendingAttachments: pendingFiles
      .map((file) => `${file?.name || ""}:${Number(file?.size || 0)}:${Number(file?.lastModified || 0)}`)
      .sort(),
    removedAttachmentIds: removedIds.map(String).sort(),
  });
}

function categoryDetailEditFingerprint(draft = {}) {
  return JSON.stringify({
    name: String(draft.name || ""),
    parentId: String(draft.parentId || ""),
    treeScope: String(draft.treeScope || ""),
    treeDepartmentId: String(draft.treeDepartmentId || ""),
    treeUserId: String(draft.treeUserId || ""),
    treeViewId: String(draft.treeViewId || ""),
    projectionRootId: String(draft.projectionRootId || ""),
  });
}

function currentNodeDetailEditFingerprint() {
  if (nodeDetailEditKind.value === "task") return taskDetailEditFingerprint(editorDraft.value);
  if (nodeDetailEditKind.value === "category") return categoryDetailEditFingerprint(categoryDraft.value);
  return "";
}

const nodeDetailFieldsDirty = computed(() => nodeDetailEditing.value
  && currentNodeDetailEditFingerprint() !== nodeDetailEditSnapshot.value);
const externalDraftDirty = ref(false);
const externalActionsRef = ref(null);
const nodeDetailEditDirty = computed(() => detailWorkflowDraftDirty.value
  || cardWorkflowDraftDirty.value || nodeDetailFieldsDirty.value || externalDraftDirty.value);
// An initialized task draft is always editable. Only actual information
// changes replace the normal workflow actions with Save.
const detailTaskDraftDirty = computed(() => nodeDetailEditing.value
  && nodeDetailEditKind.value === "task"
  && currentNodeDetailEditFingerprint() !== nodeDetailEditSnapshot.value);
const nodeDetailSaving = computed(() => (
  (nodeDetailEditing.value && saving.value)
  || workflowActionSaving.value
  || workflowActionWaiting.value
  || taskTransferSaving.value
  || reminderSaving.value || taskRelationsBusy.value || archiveFreezing.value || externalActionBusy.value
));
const externalActionBusy = ref(false);
async function refreshExternalTaskSurface() {
  if (disposed || !props.sessionReady || nodeDetailEditDirty.value || externalDraftDirty.value || nodeDetailSaving.value || taskSavesPending.value || workspaceMutationBusy.value) return;
  if (selectedTaskDetail.value?.recordOrigin === 'external' && nodeDetailOpen.value) await loadTaskDetail(selectedTaskDetail.value, { force: true });
  if (!props.detailOnly) {
    if (workspace.value.tasks.some(task => task.recordOrigin === 'external')) void loadWorkspace({ silent: true });
    // A source's first task has no node yet. Its pool must refresh even when
    // the current document contains no external tasks.
    if (!taskPoolLoading.value) {
      invalidateTaskPoolCache();
      void loadTaskPool({ force: true });
    }
  }
  emit('updated');
}
window.addEventListener('task-external-updated', refreshExternalTaskSurface);
onBeforeUnmount(() => window.removeEventListener('task-external-updated', refreshExternalTaskSurface));

const inlineNodeDirty = computed(() => Boolean(nodeRename.value.nodeId
  && String(nodeRename.value.value || "").trim() !== String(nodeRename.value.originalValue || "").trim()));
watch([nodeDetailEditDirty, externalDraftDirty, secondaryDetailDirty, treePermissionDirty, viewEditDirty, inlineNodeDirty, selectionActionDirty, reminderDirty], ([own, external, other, permissions, view, inline, selection, reminder]) => emit("detail-dirty-change", own || external || other || permissions || view || inline || selection || reminder), { immediate: true });
watch([nodeDetailSaving, secondaryDetailSaving, departmentPermissionBusy, viewManagerBusy, taskSavesPending, () => pendingQuickCreates.value.length, () => nodeRename.value.saving, selectionActionBusy], ([own, other, permissions, view, pending, creates, inline, selection]) => emit("detail-saving-change", own || other || permissions || view || inline || selection || Boolean(creates) || (!props.paneMode && pending)), { immediate: true });

function resetTaskEditor() {
  editorOpen.value = false;
  editorMode.value = "create";
  editorDraft.value = blankTaskDraft();
  persistedCreateTask.value = null;
  taskAttachments.value = [];
  resetTaskAttachmentEdit();
}

function resetTaskAttachmentEdit() {
  pendingTaskFiles.value = [];
  removedTaskAttachmentIds.value = [];
  taskAttachmentError.value = "";
  taskAttachmentUploading.value = false;
}

function clearTaskDetailData() {
  taskDetailLoadSequence += 1;
  pendingTaskDetail = null;
  taskDetailRecord.value = null;
  taskDetailLoading.value = false;
  taskDetailError.value = "";
  taskAttachments.value = [];
  taskProcessRecordsState.value = blankTaskProcessRecordsState();
}

function resetCategoryEditor() {
  categoryEditorOpen.value = false;
  categoryDraft.value = blankCategoryDraft();
}

function focusTreeNode(nodeId) {
  if (!nodeId) return;
  nextTick(() => {
    mindMapCanvasRef.value?.focusNodeControl?.(nodeId);
  });
}

function resetNodeRename({ restoreFocus = false } = {}) {
  const nodeId = nodeRename.value.mode === "create"
    ? nodeRename.value.createContext?.anchorNodeId
    : nodeRename.value.nodeId;
  nodeRenameSequence += 1;
  resetInlineTaskMetaEditor({ restoreFocus: false });
  nodeRename.value = blankNodeRename();
  if (restoreFocus) focusTreeNode(nodeId);
}

function focusInlineRenameInput(taskId, nodeId = "") {
  const normalizedTaskId = String(taskId || "").trim();
  const normalizedNodeId = String(nodeId || "").trim();
  nextTick(() => {
    const input = [...(mindMapCanvasRef.value?.$el?.querySelectorAll('[data-node-editor="name"]') || [])]
      .find((element) => (
        element.dataset.entityId === normalizedTaskId
        && (!normalizedNodeId || element.closest("[data-node-id]")?.dataset.nodeId === normalizedNodeId)
      ));
    if (!input?.isConnected) {
      inlineMetaInteractionOpen.value = false;
      return;
    }
    input.focus({ preventScroll: true });
    // Keep the title draft intact. Unlike entering edit mode, metadata edits
    // should not select the title again or move the caret unexpectedly.
    requestAnimationFrame(() => {
      inlineMetaInteractionOpen.value = false;
    });
  });
}

function resetInlineTaskMetaEditor({ restoreFocus = true } = {}) {
  const taskId = inlineMetaEditor.value.taskId;
  const nodeId = inlineMetaEditor.value.nodeId;
  inlineMetaEditor.value = blankInlineTaskMetaEditor();
  if (!restoreFocus) {
    inlineMetaInteractionOpen.value = false;
    return;
  }
  if (taskId && nodeRename.value.mode === "rename" && nodeRename.value.entityId === taskId) {
    focusInlineRenameInput(taskId, nodeId);
    return;
  }
  inlineMetaInteractionOpen.value = false;
  if (nodeId) focusTreeNode(nodeId);
}

function showNotice(message, tone = "warning") {
  emit("toast", { message, tone });
}

function mutationBlockedByUndo({ allowTaskQueue = false } = {}) {
  if (!allowTaskQueue && workflowActionWaiting.value) {
    showNotice("正在等候保存后更新任务状态，请稍候");
    return true;
  }
  if (!allowTaskQueue && taskSavesPending.value) {
    showNotice(taskSaveState.value.error ? "有任务修改尚未保存，请先重试或放弃修改" : "任务修改正在保存，请稍后再进行此操作");
    return true;
  }
  if (allowTaskQueue && taskSaveQueue.isExternalBusy() && !undoBusy.value) {
    showNotice("其他修改正在保存，请稍后再提交");
    return true;
  }
  if (!undoBusy.value) return false;
  showNotice("正在撤销上一步操作，请稍候");
  return true;
}

function reportError(reason, fallback = "操作失败，请稍后重试") {
  if (reason?.name === "AbortError" || (activeTreeCommand && reason === activeTreeCommand.failure)) return;
  const message = typeof reason === "string" ? reason : reason?.message || fallback;
  emit("error", { message, tone: "error", persistent: true });
}

function responseRows(payload, keys = []) {
  if (Array.isArray(payload)) return payload;
  // Some compatible endpoints include both a nested tree and a flat list,
  // with the tree key present as an empty array. Prefer the first populated
  // representation and only fall back to an empty array when all are empty.
  let emptyArray = null;
  for (const key of keys) {
    if (!Array.isArray(payload?.[key])) continue;
    if (payload[key].length) return payload[key];
    emptyArray ||= payload[key];
  }
  if (Array.isArray(payload?.data)) return payload.data;
  if (Array.isArray(payload?.results)) return payload.results;
  if (payload?.item && typeof payload.item === "object") return [payload.item];
  return emptyArray || [];
}

function responseItem(payload) {
  if (payload?.item && typeof payload.item === "object") return payload.item;
  if (payload?.data && !Array.isArray(payload.data) && typeof payload.data === "object") return payload.data;
  return payload;
}

function responseEnvelope(payload) {
  if (payload?.data && typeof payload.data === "object" && !Array.isArray(payload.data)) {
    return { ...payload, ...payload.data };
  }
  return payload || {};
}

function registerUndoFromResponse(payload, fallbackLabel = "上一步操作", ticket = null) {
  if (
    ticket
    && (
      ticket.surfaceEpoch !== undoSurfaceEpoch
      || ticket.operation !== undoRegistrationSequence
    )
  ) return false;
  const source = responseEnvelope(payload);
  const undo = source.undo && typeof source.undo === "object" ? source.undo : {};
  const token = String(undo.token || source.undoToken || source.undo_token || "").trim();
  if (!token) {
    clearUndoAction();
    return false;
  }
  const rawLabel = String(
    undo.label || source.undoLabel || source.undo_label || fallbackLabel,
  ).trim();
  undoContextVersion += 1;
  operationHistory.value = rememberTaskOperation(operationHistory.value, {
    token,
    label: rawLabel.replace(/^撤销\s*/, "") || fallbackLabel,
    revision: String(undo.revision || source.revision || workspace.value.revision || "").trim(),
  });
  return true;
}

function updatePoolTaskProjection(task) {
  const update = items => (items || []).map(item => String(item.task?.id) === task.id
    ? { ...item, task } : item);
  taskPool.value = { ...taskPool.value, items: update(taskPool.value.items) };
  for (const entry of Object.values(departmentWork.value)) {
    if (entry.pool) entry.pool = { ...entry.pool, items: update(entry.pool.items) };
  }
}

function handleWorkflowItemUpdated({ task, response, fromSnapshot = false } = {}) {
  if (responseEnvelope(response).unavailableTaskIds?.length) {
    mergeResponseContext(response);
    applyDocumentResponse(response);
    emit("updated", workspace.value);
    return;
  }
  const updatedTask = normalizeTask(task || responseItem(response));
  if (!updatedTask.id) {
    reportError("任务处理结果格式错误");
    return;
  }
  mergeResponseContext(response);
  const projected = upsertTaskProjection(updatedTask, { insertIfMissing: false, fromSnapshot });
  applyDocumentResponse(response, { automaticNavigation: false });
  const shouldLocateAutomaticAcceptance = !fromSnapshot && scheduleAutomaticAcceptanceLocation(response);
  // A pool read started before acknowledgement must not put the pending card
  // back after its task has been accepted. The revision watchers fetch anew.
  if (responseEnvelope(response).placement) {
    poolRead++;
    departmentWorkRead++;
    taskPoolLoading.value = false;
    departmentWorkLoading.value = false;
  }
  updatePoolTaskProjection(projected || updatedTask);
  const envelope = responseEnvelope(response);
  const acceptanceLocation = !fromSnapshot && updatedTask.independentAcceptanceSupported
    && envelope.record?.action === "accepted" && !props.detailOnly
    ? taskAcceptanceLocation(updatedTask, envelope.placement, signedInUserId()) : null;
  const acceptanceReceipt = `${updatedTask.id}:${envelope.record?.id || updatedTask.version}`;
  const shouldLocateAcceptance = acceptanceLocation && !acceptanceLocationReceipts.has(acceptanceReceipt);
  if (shouldLocateAcceptance) {
    acceptanceLocationReceipts.add(acceptanceReceipt);
    const session = sessionContextKey(), projection = activeProjectionKey();
    // The workflow controller emits the saved result before releasing its
    // dialog/saving state. Navigate after that state has reached the canvas.
    void nextTick(async () => {
      if (disposed || session !== sessionContextKey() || projection !== activeProjectionKey()) return;
      if (!await locateAcceptedNode(acceptanceLocation)) requestWorkflowStructureRefresh();
    }).catch(reportError);
  }
  if (responseEnvelope(response).pool) acceptTaskPool(responseEnvelope(response).pool);
  if (taskDetailRecord.value?.id === updatedTask.id) {
    taskDetailRecord.value = {
      ...taskDetailRecord.value,
      ...projected,
    };
  }
  if (!fromSnapshot && responseEnvelope(response).reloadWorkspace) {
    // Automatic location owns this pane's authorized reload; competing reads
    // must not replace the target while its measured layout is settling.
    if (!shouldLocateAcceptance && !shouldLocateAutomaticAcceptance) requestWorkflowStructureRefresh();
    viewPanes.get(props.paneMode ? "left" : "right")?.requestWorkflowStructureRefresh?.();
  }
  if (props.detailOnly) emit("updated", workspace.value);
}

function refreshTaskProcessRecords() {
  taskProcessRefreshToken.value += 1;
}

function handleWorkflowRecordCreated(record = {}) {
  refreshTaskProcessRecords();
  const taskId = String(record.taskId || record.task_id || selectedTaskId.value || "");
  if (!taskId || taskId !== selectedTaskId.value) return;
  taskProcessRecordsState.value = {
    taskId,
    loading: false,
    error: "",
    records: [record, ...taskProcessRecordsState.value.records],
  };
}

function handleTaskProcessRecordsState(payload = {}) {
  const taskId = String(payload.taskId || "");
  if (!taskId || taskId !== selectedTaskId.value) return;
  taskProcessRecordsState.value = {
    taskId,
    loading: payload.loading === true,
    error: String(payload.error || ""),
    records: Array.isArray(payload.records) ? payload.records : [],
  };
}

function openWorkflowAction(action, trigger = null) {
  if (mutationBlockedByUndo()) return;
  if (detailTaskDraftDirty.value || saving.value || workflowActionSaving.value) {
    showNotice("请先保存任务信息修改");
    return;
  }
  taskWorkflowStatusPanelRef.value?.openAction?.(action, trigger);
}

function handleWorkflowToast(payload = {}) {
  const tone = payload.tone || "success";
  if (tone === "success") return;
  showNotice(payload.message || "任务状态已更新", tone);
}

function handleDetailWorkflowActionOpenChange(open) {
  detailWorkflowActionOpen.value = open === true;
  if (!open) detailWorkflowDraftDirty.value = false;
}

function handleDetailWorkflowSavingChange(savingState) {
  detailWorkflowActionSaving.value = savingState === true;
}

function handleCardWorkflowActionOpenChange(open) {
  cardWorkflowActionOpen.value = open === true;
  if (!open) cardWorkflowDraftDirty.value = false;
  if (open) {
    cardWorkflowActionWasOpen = true;
    return;
  }
  if (!cardWorkflowActionWasOpen) return;
  cardWorkflowActionWasOpen = false;
  cardWorkflowNodeId.value = "";
}

function handleCardWorkflowSavingChange(savingState) {
  cardWorkflowActionSaving.value = savingState === true;
  if (!cardWorkflowActionSaving.value && !cardWorkflowActionOpen.value) {
    cardWorkflowNodeId.value = "";
  }
}

function handleCardWorkflowWaitingChange(waiting) {
  cardWorkflowActionWaiting.value = waiting;
  if (!waiting) taskSaveQueue.setExternalBusy(taskWorkflowWriter, false);
  const nodeId = cardWorkflowNodeId.value;
  if (!waiting && nodeId) nextTick(() => {
    if (nodeId === cardWorkflowNodeId.value && !cardWorkflowActionWaiting.value
      && !cardWorkflowActionSaving.value && !cardWorkflowActionOpen.value) {
      cardWorkflowNodeId.value = "";
    }
  });
}

function handleDetailWorkflowWaitingChange(waiting) {
  detailWorkflowActionWaiting.value = waiting;
  if (!waiting) taskSaveQueue.setExternalBusy(taskWorkflowWriter, false);
}

async function waitForWorkflowSaves() {
  const sessionKey = sessionContextKey(props.session);
  const saved = await taskSaveQueue.whenIdle();
  if (disposed || !props.sessionReady || sessionKey !== sessionContextKey(props.session)) return false;
  if (!saved) throw new Error("前面的修改保存失败，本次状态操作未执行；请处理保存提示后重新操作");
  await nextTick();
  // Reserve the shared writer before returning to the panel. Two panes may
  // have been waiting for the same queue and must not start writes together.
  if (taskSaveQueue.isExternalBusy()) throw new Error("另一项修改正在保存，本次状态操作未执行，请稍后重试");
  taskSaveQueue.setExternalBusy(taskWorkflowWriter, true);
  return true;
}

function cardWorkflowNodeIdFromPayload(payload) {
  const parsedNode = parseTreeNodeId(payload.nodeId);
  return String(
    /^(task-pool:|daily-work:|personal-progress:|department-work:|department-progress:|department-pool:)/.test(String(payload.nodeId || "")) ? payload.nodeId
      : parsedNode.id || payload.node?.nodeId || payload.node?.id || "",
  ).trim();
}

async function openTaskCompletionFromCard(payload = {}) {
  if (disposed || mutationBlockedByUndo({ allowTaskQueue: true })) return;
  const sessionKey = sessionContextKey(), projectionKey = activeProjectionKey();
  if (!continueAfterTaskProcessClose(() => {
    if (sessionKey === sessionContextKey() && projectionKey === activeProjectionKey()) openTaskCompletionFromCard(payload);
  })) return;
  if (payload.action === "transfer") return openTaskTransferFromCard(payload);
  if (cardWorkflowNodeId.value || workflowActionWaiting.value) return;
  const nodeId = cardWorkflowNodeIdFromPayload(payload);
  const task = resolveCardWorkflowTask(nodeId);
  const action = payload.action || "completed";
  const meta = taskWorkflowActionMeta(action);
  if (!meta) return;
  const allowed = taskAllowedProcessActions(task);
  const actionAllowed = action === TASK_INTERVENTION_REPLY
    ? task?.deadlineWorkflowSupported === true && TASK_INTERVENTION_DECISIONS.some(decision => allowed.includes(decision))
    : allowed.includes(action);
  const unavailableMessage = action === "restarted"
    ? "当前任务状态已变化，暂不能重启"
    : action === "progress" ? "当前任务暂不能登记进度"
      : action === "accepted" ? "当前任务状态或接收权限已变化，请重新核对" : `当前任务状态或权限已变化，暂不能${meta.label}`;
  if (
    !task
    || !actionAllowed
    || (action === "accepted" && (!task.independentAcceptanceSupported || !task.deadlineWorkflowSupported))
    || (action === "restarted" && !["completed", "terminated"].includes(task.workflowStage))
  ) {
    showNotice(unavailableMessage);
    return;
  }
  if (
    saving.value
    || nodeMoveBusy.value
    || workflowActionOpen.value
    || workflowActionSaving.value
    || taskTransferOpen.value
    || taskTransferSaving.value
    || inlineMetaEditor.value.saving
  ) {
    showNotice("当前操作尚未结束，请稍候");
    return;
  }

  cardWorkflowActionWasOpen = false;
  cardWorkflowSnapshot.value = {
    task, sessionKey: sessionContextKey(), projectionKey: activeProjectionKey(),
  };
  cardWorkflowNodeId.value = nodeId;
  await nextTick();
  const opened = cardWorkflowStatusPanelRef.value?.openAction?.(action, payload.trigger) === true;
  if (!opened) {
    cardWorkflowNodeId.value = "";
    showNotice(unavailableMessage);
  }
}

function resetTaskTransfer({ invalidate = true } = {}) {
  if (invalidate) {
    taskTransferOperation += 1;
    taskTransferSaving.value = false;
  }
  taskTransferOpen.value = false;
  taskTransferInline.value = false;
  taskTransferTrigger.value = null;
  taskTransferSelection.value = "";
  taskTransferError.value = "";
  taskTransferCardContext.value = null;
  taskTransferBaselineVersion.value = null;
}

function closeTaskTransfer({ restoreFocus = true } = {}) {
  if (taskTransferSaving.value) return;
  const trigger = taskTransferTrigger.value;
  resetTaskTransfer();
  if (restoreFocus) nextTick(() => trigger?.isConnected && trigger.focus({ preventScroll: true }));
}

function updateTaskTransferSelection(value) {
  taskTransferSelection.value = String(value || "").trim();
  taskTransferError.value = "";
}

async function openTaskTransfer(trigger = null) {
  if (mutationBlockedByUndo()) return;
  if (
    !selectedTaskCanTransfer.value
    || detailTaskDraftDirty.value
    || saving.value
    || workflowActionOpen.value
    || workflowActionSaving.value
    || taskTransferSaving.value
  ) return;
  const taskId = selectedTaskId.value;
  if (props.detailOnly && (!await loadDetailDirectory() || selectedTaskId.value !== taskId
    || !nodeDetailOpen.value || !selectedTaskCanTransfer.value)) return;
  taskTransferSelection.value = "";
  taskTransferError.value = "";
  taskTransferCardContext.value = null;
  taskTransferBaselineVersion.value = selectedTaskDetail.value?.version;
  taskTransferInline.value = isUnassignedTask(selectedTaskDetail.value);
  taskTransferTrigger.value = trigger;
  taskTransferOpen.value = true;
}

function openTaskTransferFromCard(payload) {
  if (mutationBlockedByUndo() || taskTransferOpen.value || saving.value || nodeMoveBusy.value
    || workflowActionOpen.value || workflowActionSaving.value || workflowActionWaiting.value
    || taskTransferSaving.value || inlineMetaEditor.value.saving || detailTaskDraftDirty.value || inlineNodeDirty.value) return;
  const nodeId = cardWorkflowNodeIdFromPayload(payload);
  const task = resolveCardWorkflowTask(nodeId);
  if (!canTransferTaskFromCard(task)) {
    showNotice("当前任务状态或转交权限已变化，请重新核对");
    return;
  }
  taskTransferCardContext.value = { nodeId, inlineNodeId: payload.nodeId, task,
    sessionKey: sessionContextKey(), projectionKey: activeProjectionKey() };
  taskTransferBaselineVersion.value = task.version;
  taskTransferSelection.value = "";
  taskTransferError.value = "";
  taskTransferInline.value = isUnassignedTask(task);
  taskTransferTrigger.value = payload.trigger || null;
  taskTransferOpen.value = true;
}

async function submitTaskTransfer({ assignmentValue } = {}) {
  if (taskTransferSaving.value || mutationBlockedByUndo()) return;
  const task = taskTransferTask.value;
  const taskId = String(task?.taskId || task?.id || "").trim();
  const nextAssignmentValue = String(assignmentValue || taskTransferSelection.value || "").trim();
  if (!taskId || !taskTransferCanSubmit.value) {
    taskTransferError.value = "当前任务状态已变化，暂不能转交";
    return;
  }
  if (String(task.version) !== String(taskTransferBaselineVersion.value)) {
    taskTransferBaselineVersion.value = task.version;
    taskTransferSelection.value = "";
    taskTransferError.value = "任务数据已更新，请重新选择负责人后保存";
    return;
  }

  const assignmentUpdate = prepareInlineTaskAssignment(task, nextAssignmentValue);
  if (assignmentUpdate.error) {
    taskTransferError.value = assignmentUpdate.error;
    return;
  }
  if (taskInlineAssignment(task).value === assignmentUpdate.assignment.value) {
    taskTransferError.value = "新负责人不能与当前负责人相同";
    return;
  }

  const operation = ++taskTransferOperation;
  const requestContext = sessionContextKey(props.session);
  taskTransferSaving.value = true;
  taskTransferError.value = "";
  try {
    const response = await updateTaskWithDirectoryRetry(
      taskId,
      assignmentUpdate.payload,
      currentWriteContext(task),
      {
        shouldRetry: () => (
          !disposed
          && operation === taskTransferOperation
          && requestContext === sessionContextKey(props.session)
          && taskTransferOpen.value
          && String(taskTransferTask.value?.taskId || taskTransferTask.value?.id || "") === taskId
          && taskTransferCanSubmit.value
        ),
      },
    );
    if (
      disposed
      || operation !== taskTransferOperation
      || requestContext !== sessionContextKey(props.session)
      || !taskTransferOpen.value
      || String(taskTransferTask.value?.taskId || taskTransferTask.value?.id || "") !== taskId
    ) return;
    const envelope = responseEnvelope(response);
    if ((envelope.unavailableTaskIds || []).map(String).includes(taskId)) {
      resetTaskTransfer({ invalidate: false });
      mergeResponseContext(response);
      applyDocumentResponse(response);
      emit("updated", workspace.value);
      showNotice("任务已转交，你已无权查看该任务", "success");
      return;
    }
    const rawResponseTask = responseItem(response);
    const selectedOption = selectedTaskTransferOptions.value.find(
      (option) => option.value === assignmentUpdate.assignment.value,
    );
    const assigneeName = assignmentUpdate.assignment.type === "employee"
      ? allEmployees.value.find((person) => person.id === assignmentUpdate.assignment.id)?.name
        || selectedOption?.label
        || assignmentUpdate.assignment.id
      : "";
    const updatedTask = normalizeTask({
      ...task,
      ...(rawResponseTask && typeof rawResponseTask === "object" ? rawResponseTask : {}),
      id: taskId,
      taskId,
      recipients: rawResponseTask?.recipients ?? assignmentUpdate.recipients,
      assignees: assignmentUpdate.assigneeUserId
        ? [{ userId: assignmentUpdate.assigneeUserId, userName: assigneeName }]
        : [],
      assigneeUserIds: assignmentUpdate.assigneeUserId ? [assignmentUpdate.assigneeUserId] : [],
      assigneeUserNames: assigneeName ? [assigneeName] : [],
      assigneeUserId: assignmentUpdate.assigneeUserId || null,
      assigneeUserName: assigneeName,
      assigneeDepartmentId: assignmentUpdate.assigneeDepartmentId || "",
      assigneeDepartmentName: assignmentUpdate.assigneeDepartmentName || "",
    });
    if (!updatedTask.id) throw new Error("任务转交结果格式错误");
    const responseHasVersion = rawResponseTask && typeof rawResponseTask === "object"
      && ["version", "taskVersion", "task_version"].some(
        (key) => rawResponseTask[key] !== undefined,
      );
    if (!responseHasVersion) updatedTask.version = Number(task.version || 0) + 1;

    handleWorkflowItemUpdated({ task: updatedTask, response: envelope });
    refreshTaskProcessRecords();
    emit("updated", workspace.value);
    resetTaskTransfer({ invalidate: false });
    if (activeView.value !== "company" && !envelope.documentStorageVersion) void loadWorkspace({ silent: true });
  } catch (reason) {
    if (
      disposed
      || operation !== taskTransferOperation
      || requestContext !== sessionContextKey(props.session)
    ) return;
    const conflictEnvelope = responseEnvelope(reason?.data);
    if (reason?.code === "TASK_NOT_FOUND") {
      resetTaskTransfer({ invalidate: false });
      handleWorkflowItemUpdated({ response: { ...conflictEnvelope,
        unavailableTaskIds: [...new Set([...(conflictEnvelope.unavailableTaskIds || []).map(String), taskId])] } });
      showNotice("任务已不存在或你已无权查看，请刷新后重新核对", "error");
      return;
    }
    if (["TASK_EDIT_FORBIDDEN", "TASK_TRANSFER_FORBIDDEN"].includes(reason?.code)) {
      // A denied edit does not imply a denied read. Keep the readable task,
      // but stop offering the stale edit permission until an authorized read
      // refreshes it. Never replay the old transfer after that refresh.
      const current = taskTransferTask.value;
      if (String(current?.taskId || current?.id || "") === taskId) {
        handleWorkflowItemUpdated({ task: { ...current, id: taskId, taskId,
          ...(reason.code === "TASK_EDIT_FORBIDDEN" ? { canEdit: false, canEditTask: false } : {}),
          canTransferTask: false }, response: conflictEnvelope, fromSnapshot: true });
      }
      resetTaskTransfer({ invalidate: false });
      showNotice(reason?.message || "当前任务的编辑权限已变化，请重新核对", "error");
      void loadWorkspace({ silent: true });
      return;
    }
    const conflictTask = normalizeTask(responseItem(conflictEnvelope));
    if (conflictTask.id === taskId) {
      handleWorkflowItemUpdated({ task: conflictTask, response: conflictEnvelope });
    }
    const isWriteConflict = Number(reason?.status || 0) === 409
      && TASK_WRITE_CONFLICT_CODES.has(String(reason?.code || ""));
    if (isWriteConflict) {
      const workspaceRefreshed = await loadWorkspace({ silent: true });
      if (
        disposed
        || operation !== taskTransferOperation
        || requestContext !== sessionContextKey(props.session)
      ) return;
      const refreshedTask = taskTransferTask.value;
      if (
        workspaceRefreshed
        && !taskTransferCardContext.value && selectedTaskId.value === taskId
        && refreshedTask
      ) {
        await loadTaskDetail(refreshedTask, { force: true });
      }
      if (
        String(taskTransferTask.value?.taskId || taskTransferTask.value?.id || "") !== taskId
        || !taskTransferCanSubmit.value
      ) {
        resetTaskTransfer({ invalidate: false });
        showNotice("任务位置、状态或权限已变化，请重新打开任务详情");
        return;
      }
      taskTransferSelection.value = "";
      taskTransferBaselineVersion.value = taskTransferTask.value?.version;
      taskTransferError.value = workspaceRefreshed
        ? "任务数据已更新，请重新选择负责人后保存"
        : `${reason?.message || "任务数据已变化"}，自动刷新失败，请关闭后重试`;
      return;
    }
    taskTransferError.value = reason?.message || "任务转交失败，请重试";
  } finally {
    if (operation === taskTransferOperation) taskTransferSaving.value = false;
  }
}

function flattenCategoryRows(nodes, depth = 0, output = []) {
  (nodes || []).forEach((category) => {
    if (category?.canView === false) return;
    output.push({ ...category, depth });
    flattenCategoryRows(category.children || [], depth + 1, output);
  });
  return output;
}

function flattenDepartmentRows(nodes, output = []) {
  (nodes || []).forEach((department) => {
    if (!department) return;
    output.push(department);
    flattenDepartmentRows(department.children || [], output);
  });
  return output;
}

function treeNodeId(kind, value) {
  const normalized = String(value || "").trim();
  return normalized && ["category", "task"].includes(kind) ? `${kind}:${normalized}` : "";
}

function parseTreeNodeId(value) {
  const match = externalAssigneeSourceId(value).replace(/:horizon-(?:all|short|long)$/, "").match(/^(category|task):(.*)$/);
  return match && match[2] ? { kind: match[1], id: match[2] } : { kind: "", id: "" };
}

function treeNamespace(value = {}) {
  const treeScope = normalizeTreeScope(value.treeScope ?? value.scope);
  return {
    treeScope,
    treeDepartmentId: treeScope === "department" ? String(value.treeDepartmentId || "") : "",
    treeUserId: treeScope === "person" ? String(value.treeUserId || "") : "",
    treeViewId: treeScope === "person" ? String(value.treeViewId || "") : "",
    projectionRootId: String(value.projectionRootId || projectionRootIdForScope(treeScope)),
  };
}

function quickCreateWriteNamespace(value = {}, fallbackValue = {}) {
  const namespace = treeNamespace(value);
  if (namespace.treeScope !== "person" || namespace.treeViewId) return namespace;

  const fallback = treeNamespace(fallbackValue);
  const fallbackMatches = fallback.treeScope === "person"
    && (!namespace.treeUserId || !fallback.treeUserId || namespace.treeUserId === fallback.treeUserId)
    && (
      !namespace.projectionRootId
      || !fallback.projectionRootId
      || namespace.projectionRootId === fallback.projectionRootId
    );
  if (fallbackMatches && fallback.treeViewId) {
    return { ...namespace, treeViewId: fallback.treeViewId };
  }

  const activeTreeViewId = String(
    workspace.value.treeViewId
      || (isCustomView(activeView.value) ? customViewId(activeView.value) : ""),
  ).trim();
  const activeTreeUserId = String(
    workspace.value.treeUserId || activePersonalViewUserId() || "",
  ).trim();
  if (
    activeTreeViewId
    && (!namespace.treeUserId || !activeTreeUserId || namespace.treeUserId === activeTreeUserId)
  ) {
    return { ...namespace, treeViewId: activeTreeViewId };
  }
  return namespace;
}

function treeNamespaceKey(value = {}) {
  const namespace = treeNamespace(value);
  if (!namespace.treeScope) return "";
  if (namespace.treeScope === "department") {
    return namespace.treeDepartmentId ? `department:${namespace.treeDepartmentId}` : "department:";
  }
  if (namespace.treeScope === "person") {
    return namespace.treeUserId
      ? `person:${namespace.treeUserId}${namespace.treeViewId ? `:view:${namespace.treeViewId}` : ""}`
      : "person:";
  }
  return "company";
}

function sameTreeNamespace(left, right) {
  const leftNamespace = treeNamespace(left);
  const rightNamespace = treeNamespace(right);
  if (!leftNamespace.projectionRootId || leftNamespace.projectionRootId !== rightNamespace.projectionRootId) {
    return false;
  }
  const leftKey = treeNamespaceKey(leftNamespace);
  const rightKey = treeNamespaceKey(rightNamespace);
  return Boolean(leftKey && rightKey && leftKey === rightKey);
}

function mergeRevision(field, value) {
  const next = String(value ?? "").trim();
  if (!next) return;
  const current = String(workspace.value[field] ?? "").trim();
  if (!current) {
    workspace.value[field] = next;
    return;
  }
  const currentNumber = Number(current);
  const nextNumber = Number(next);
  if (!Number.isNaN(currentNumber) && !Number.isNaN(nextNumber)) {
    if (nextNumber >= currentNumber) workspace.value[field] = next;
    return;
  }
  workspace.value[field] = next;
}

function mergeResponseContext(payload) {
  const source = responseEnvelope(payload);
  // A version without its document must never authorize writing an old layout.
  if (workspace.value.documentStorageVersion && source.taskMapDocuments) {
    const maps = new Map(workspace.value.taskMapDocuments.map(map => [map.id, map]));
    for (const map of source.taskMapDocuments) {
      if (!documentInCurrentProjection(map)) continue;
      if (!maps.has(map.id) || map.revision >= maps.get(map.id).revision) maps.set(map.id, map);
    }
    workspace.value.taskMapDocuments = [...maps.values()];
  }
  mergeRevision("revision", source.revision);
  mergeRevision("orgRevision", source.orgRevision ?? source.org_revision);
  taskSaveQueue.observeContext({ revision: source.revision, orgRevision: source.orgRevision ?? source.org_revision });
}

function rebuildDocumentProjection() {
  const normalized = normalizeWorkspace({ ...workspace.value, nodes: [], nodeContentVersion: 3 }, props.session);
  workspace.value = { ...workspace.value, nodes: normalized.nodes,
    tasks: normalized.tasks.map(task => taskSaveQueue.project(task)),
    todoTimelineVersions: normalized.todoTimelineVersions,
    personalCollectionVersions: normalized.personalCollectionVersions,
    todoTaskIds: [...new Set([...workspace.value.todoTaskIds, ...normalized.tasks.filter(task => task.isTask).map(task => task.id)])] };
}

function documentInCurrentProjection(map) {
  if (workspace.value.taskMapDocuments?.some(item => item.id === map.id)) return true;
  return isPersonalWork.value && ["daily", "collection", "memo"].includes(map.kind)
    && map.ownerUserId === personalWorkOwnerId.value;
}

const unsubscribeMapEdits = mapLocalEdits.subscribe((map, response) => {
  if (disposed || !workspace.value.documentStorageVersion) return;
  if (response) {
    mergeRevision("revision", response.revision);
    mergeRevision("orgRevision", response.orgRevision);
    taskSaveQueue.observeContext(response);
  }
  if (!documentInCurrentProjection(map)) return;
  const maps = new Map(workspace.value.taskMapDocuments.map(item => [item.id, item]));
  maps.set(map.id, map);
  workspace.value.taskMapDocuments = [...maps.values()];
  rebuildDocumentProjection();
  if (response) registerUndoFromResponse(response);
});

let automaticAcceptanceNavigationSequence = 0;
const pendingAutomaticAcceptanceLocation = shallowRef(null);
const automaticAcceptanceWriteBusy = computed(() => taskSavesPending.value || taskSaveState.value.saving
  || saving.value || nodeDetailSaving.value || taskTransferSaving.value || selectionActionBusy.value || nodeMoveBusy.value);
watch([pendingAutomaticAcceptanceLocation, automaticAcceptanceWriteBusy], ([job, busy]) => {
  if (!job || busy) return;
  pendingAutomaticAcceptanceLocation.value = null;
  void nextTick(async () => {
    if (disposed || job.sequence !== automaticAcceptanceNavigationSequence
      || job.session !== sessionContextKey() || job.projection !== activeProjectionKey()) return;
    if (!await locateAcceptedNode(job.location)) requestWorkflowStructureRefresh();
  }).catch(reportError);
}, { flush: "post" });

function scheduleAutomaticAcceptanceLocation(response) {
  if (disposed || props.detailOnly) return false;
  const source = responseEnvelope(response);
  const own = (source.automaticAcceptances || []).filter(row => row?.receiptId
    && row.placement?.mapContext?.ownerUserId === signedInUserId()
    && !acceptanceLocationReceipts.has(row.receiptId));
  if (!own.length) return false;
  const receipt = own.at(-1);
  const location = taskAcceptanceLocation({ id: receipt.taskId, assigneeUserId: signedInUserId() },
    receipt.placement, signedInUserId());
  if (!location) return false;
  own.forEach(row => acceptanceLocationReceipts.add(row.receiptId));
  // Finish queue, detail attachments and batch/group writes before leaving the
  // source view. One pending target means a batch locates once, at its last task.
  pendingAutomaticAcceptanceLocation.value = { location, sequence: ++automaticAcceptanceNavigationSequence,
    session: sessionContextKey(), projection: activeProjectionKey() };
  return true;
}

function applyDocumentResponse(response, { accessRead, beforeApply, automaticNavigation = true } = {}) {
  const source = responseEnvelope(response);
  taskSaveQueue.observeUnavailable(source.unavailableTaskIds);
  // Only a request started after the last revocation may restore access.
  // An old in-flight response must not undo a later reassignment.
  if (accessRead !== undefined) taskSaveQueue.observeSnapshot([
    source.item, source.task, ...(source.tasks || []),
    ...(source.taskMapDocuments || []).flatMap(map => map.tasks || []),
  ].filter(Boolean).map(normalizeTask), accessRead);
  if (!workspace.value.documentStorageVersion || !source.taskMapDocuments?.length) return false;
  if (beforeApply && beforeApply() !== true) return false;
  mapLocalEdits.accept(source);
  if (automaticNavigation) scheduleAutomaticAcceptanceLocation(source);
  return true;
}

function removeUnavailableTask(taskId) {
  const keepTask = task => String(task?.taskId || task?.id || "") !== taskId;
  workspace.value.tasks = (workspace.value.tasks || []).filter(keepTask);
  workspace.value.todoTaskIds = (workspace.value.todoTaskIds || []).filter(id => String(id) !== taskId);
  workspace.value.taskMapDocuments = (workspace.value.taskMapDocuments || []).map(map => ({ ...map,
    tasks: (map.tasks || []).filter(keepTask) }));
  collectionWorkspace.value.tasks = collectionWorkspace.value.tasks.filter(keepTask);
  taskPool.value = { ...taskPool.value, items: taskPool.value.items.filter(item => keepTask(item.task)) };
  for (const entry of Object.values(departmentWork.value)) {
    entry.items = (entry.items || []).filter(item => keepTask(item.task));
    entry.progressHistory = entry.progressHistory?.filter(item => keepTask(item.task));
    if (entry.pool) entry.pool.items = (entry.pool.items || []).filter(item => keepTask(item.task));
  }
  dailyReminderState.value.items = dailyReminderState.value.items.filter(item => keepTask(item.task || item));
  if (dailyReminderState.value.dailyBoard) dailyReminderState.value.dailyBoard.items =
    (dailyReminderState.value.dailyBoard.items || []).filter(item => keepTask(item.task));
  if (selectedTaskId.value === taskId || taskDetailRecord.value?.id === taskId) {
    closeNodeDetail();
    selectedTaskId.value = "";
  }
  if (nodeRename.value.entityId === taskId) resetNodeRename();
  if (inlineMetaEditor.value.taskId === taskId) resetInlineTaskMetaEditor();
}

function upsertTaskProjection(rawItem, { insertIfMissing = true, fromQueue = false, fromSnapshot = false } = {}) {
  const normalized = normalizeTask(rawItem);
  if (taskSaveQueue.isUnavailable(normalized.id)) return null;
  taskProcessReads.observe(normalized.id, normalized.processReadState, normalized.version);
  if (!fromQueue && !fromSnapshot) taskSaveQueue.observeMutation(normalized);
  const task = taskSaveQueue.project(normalized);
  if (!task.id) return null;
  if (props.detailOnly && selectedTaskId.value === task.id) {
    taskLocationNavigationSnapshot.value = taskWithoutTreePlacement({ ...task, canDeleteTask: false });
  }

  const collectionRecord = collectionWorkspace.value.tasks.find((item) => item.id === task.id);
  if (collectionRecord) Object.assign(collectionRecord, task);
  const existing = workspace.value.tasks.find((item) => item.id === task.id);
  // A label promoted to a task becomes a calendar candidate immediately,
  // without waiting for the next workspace request. Only accept task content
  // returned by an authorized read/write response, never a context-only path.
  if (isPersonalWork.value && (existing || insertIfMissing)
    && task.isTask !== false && task.canViewDetails === true && !task.detailsRedacted
    && taskBelongsToPersonalWork(task, currentUserId.value)
    && !workspace.value.todoTaskIds.includes(task.id)) {
    workspace.value.todoTaskIds.push(task.id);
  }
  if (!existing) {
    if (insertIfMissing) workspace.value.tasks.push(task);
    return collectionRecord || task;
  }

  const categoryChanged = !workspace.value.hasTaskNodeContract
    && (existing.categoryId !== task.categoryId
      || existing.hasCategory !== task.hasCategory
      || existing.categoryHidden !== task.categoryHidden);
  Object.assign(existing, task);

  // Only the legacy contract stores placement on TaskItem. With real
  // TaskTreeNodes, propagating by task ID would corrupt every occurrence of a
  // repeated task; node moves are reconciled by node ID.
  if (categoryChanged) {
    const descendantIds = new Set([task.id]);
    let foundDescendant = true;
    while (foundDescendant) {
      foundDescendant = false;
      workspace.value.tasks.forEach((item) => {
        if (descendantIds.has(item.id) || !descendantIds.has(item.parentId)) return;
        descendantIds.add(item.id);
        foundDescendant = true;
        item.categoryId = task.categoryId;
        item.categoryName = task.categoryName;
        item.hasCategory = task.hasCategory;
        item.categoryHidden = task.categoryHidden;
        item.version = (Number(item.version) || 0) + 1;
      });
    }
  }
  return existing;
}

function normalizedTaskAttachments(payload) {
  return responseRows(payload, ["attachments", "items"])
    .map(normalizeTaskAttachment)
    .filter((attachment) => attachment.id);
}

async function refreshTaskAttachments(taskId) {
  const normalizedId = String(taskId || "").trim();
  if (!normalizedId) {
    taskAttachments.value = [];
    return [];
  }
  const response = await taskApi.listTaskAttachments(normalizedId, {
    personalWorkUserId: viewingOtherPersonalWork.value ? personalWorkOwnerId.value : undefined,
  });
  mergeResponseContext(response);
  const attachments = normalizedTaskAttachments(response);
  if (selectedTaskId.value === normalizedId || persistedCreateTask.value?.id === normalizedId) {
    taskAttachments.value = attachments;
  }
  return attachments;
}

async function loadTaskDetail(task = selectedTask.value, { force = false } = {}) {
  const taskId = String(task?.taskId || task?.id || "").trim();
  if (
    !taskId
    || task?.isProjectionContext
    || task?.detailsRedacted
    || task?.canViewDetails === false
  ) {
    clearTaskDetailData();
    return false;
  }
  const requestContext = sessionContextKey(props.session);
  if (pendingTaskDetail?.taskId === taskId
    && pendingTaskDetail.context === requestContext
    && pendingTaskDetail.version === Number(task.version || 0)
    && pendingTaskDetail.sequence === taskDetailLoadSequence) return pendingTaskDetail.promise;
  if (!force && taskDetailRecord.value?.id === taskId
    && Number(taskDetailRecord.value.version) >= Number(task.version || 0)) return true;

  // Attachments live outside selectedTaskDetail, so explicitly invalidate the
  // previous task's list while a newly selected task is loading.
  if (taskDetailRecord.value?.id !== taskId) {
    taskDetailRecord.value = null;
    taskAttachments.value = [];
  }

  const sequence = ++taskDetailLoadSequence;
  taskDetailLoading.value = true;
  taskDetailError.value = "";
  const promise = fetchTaskDetail(taskId, sequence, requestContext);
  pendingTaskDetail = { taskId, sequence, context: requestContext, version: Number(task.version || 0), promise };
  return promise;
}

async function fetchTaskDetail(taskId, sequence, requestContext) {
  const followRead = taskFollows.beginRead();
  const accessRead = taskSaveQueue.beginRead();
  try {
    const response = await taskApi.getTask(taskId, {
      personalWorkUserId: viewingOtherPersonalWork.value ? personalWorkOwnerId.value : undefined,
    });
    const rawDetail = normalizeTask(responseItem(response));
    if (!rawDetail.id || rawDetail.id !== taskId) throw new Error("任务详情返回格式错误");
    if (
      disposed
      || sequence !== taskDetailLoadSequence
      || requestContext !== sessionContextKey(props.session)
      || selectedTaskId.value !== taskId
      || !nodeDetailOpen.value
    ) return false;
    taskSaveQueue.observeSnapshot([rawDetail], accessRead);
    const detail = taskSaveQueue.project(rawDetail);
    // A late read must not roll back a newer local save or advance the
    // revision of another task/session after the drawer has switched.
    const current = tasksById.value.get(taskId);
    if (current && Number(current.version) > Number(detail.version)) {
      if (taskDetailRecord.value?.id === taskId
        && Number(taskDetailRecord.value.version) >= Number(current.version)) return true;
      throw new Error("任务已更新，请重新加载详情");
    }
    mergeResponseContext(response);
    taskFollows.observe(requestContext, rawDetail, followRead);
    taskDetailRecord.value = detail;
    if (props.detailOnly) {
      workspace.value.tasks = [detail];
      taskLocationNavigationSnapshot.value = taskWithoutTreePlacement({ ...detail, canDeleteTask: false });
    }
    taskAttachments.value = Array.isArray(detail.attachments)
      ? detail.attachments.map(normalizeTaskAttachment).filter((attachment) => attachment.id)
      : [];
    return true;
  } catch (reason) {
    if (
      disposed
      || sequence !== taskDetailLoadSequence
      || requestContext !== sessionContextKey(props.session)
      || selectedTaskId.value !== taskId
    ) return false;
    taskDetailRecord.value = null;
    taskAttachments.value = [];
    taskDetailError.value = reason?.message || "任务详情加载失败";
    if (props.detailOnly) {
      // A failed reauthorization must not leave the previous GET's content or
      // mutation permissions available through selectedTask's fallback.
      workspace.value.tasks = [];
      taskLocationNavigationSnapshot.value = taskWithoutTreePlacement({ id: taskId, isTask: true,
        canEdit: false, canEditTask: false, canDeleteTask: false, availableProcessActions: [] });
    }
    return false;
  } finally {
    if (pendingTaskDetail?.sequence === sequence) pendingTaskDetail = null;
    if (!disposed && sequence === taskDetailLoadSequence) taskDetailLoading.value = false;
  }
}

function findCategoryProjection(categoryId, nodes = workspace.value.categories) {
  for (let index = 0; index < (nodes || []).length; index += 1) {
    const category = nodes[index];
    if (category.id === categoryId) return { category, siblings: nodes, index };
    const nested = findCategoryProjection(categoryId, category.children || []);
    if (nested) return nested;
  }
  return null;
}

function sortCategoryProjection(nodes) {
  nodes.sort((left, right) => (
    Number(left.sortOrder || 0) - Number(right.sortOrder || 0)
    || String(left.name || "").localeCompare(String(right.name || ""), "zh-CN")
    || String(left.id || "").localeCompare(String(right.id || ""), undefined, { numeric: true })
  ));
}

function categoryWithMutationProjection(category, existing = null) {
  const hasProjectionScopes = [
    category.viewScopes,
    category.directViewScopes,
    category.ancestorViewScopes,
  ].some((scopes) => Array.isArray(scopes) && scopes.length > 0);
  if (hasProjectionScopes) return category;

  // Category mutation responses from compatible backends may contain empty
  // projection arrays even though the workspace projection is still valid.
  if (existing) {
    return {
      ...category,
      viewScopes: existing.viewScopes,
      directViewScopes: existing.directViewScopes,
      ancestorViewScopes: existing.ancestorViewScopes,
      projectionRole: existing.projectionRole,
      isProjectionAncestor: existing.isProjectionAncestor,
    };
  }

  // A new category can only be created under the current writable root, so
  // keep it in that projection until the next authoritative workspace load.
  const scope = activeView.value === "personal" || isCustomView(activeView.value) ? "personal" : activeView.value;
  return {
    ...category,
    viewScopes: [scope],
    directViewScopes: [scope],
    ancestorViewScopes: [],
    projectionRole: "direct",
    isProjectionAncestor: false,
  };
}

function upsertCategoryProjection(rawItem) {
  const normalized = normalizeCategory(rawItem);
  if (!normalized.id) return null;

  const location = findCategoryProjection(normalized.id);
  const category = categoryWithMutationProjection(normalized, location?.category || null);
  const previousParentId = location?.category.parentId || "";
  const previousParentNodeId = location?.category.parentNodeId || "";
  const projected = location?.category || category;
  if (location) {
    const children = projected.children || [];
    Object.assign(projected, category, { children });
  }

  if (
    !location
    || previousParentId !== category.parentId
    || previousParentNodeId !== category.parentNodeId
  ) {
    if (location) location.siblings.splice(location.index, 1);
    const parent = category.parentId ? findCategoryProjection(category.parentId)?.category : null;
    const destination = parent?.children || workspace.value.categories;
    destination.push(projected);
    sortCategoryProjection(destination);
    if (location && location.siblings !== destination) sortCategoryProjection(location.siblings);
  } else {
    sortCategoryProjection(location.siblings);
  }
  return projected;
}

function projectionContainerKey(kind, item = {}) {
  const namespaceKey = treeNamespaceKey(item);
  if (!namespaceKey) return "";
  if (kind === "category") {
    if (item.parentNodeId) return `${namespaceKey}|task:${item.parentNodeId}`;
    return item.parentId
      ? `${namespaceKey}|category:${item.parentId}`
      : `${namespaceKey}|root`;
  }
  if (kind === "task") {
    if (item.parentId) return `${namespaceKey}|task:${item.parentId}`;
    if (item.categoryId) return `${namespaceKey}|category:${item.categoryId}`;
    return `${namespaceKey}|root`;
  }
  return "";
}

function collectProjectionContainerMembers(containerKey) {
  const members = [];
  const visitCategories = (nodes) => (nodes || []).forEach((category) => {
    if (projectionContainerKey("category", category) === containerKey) {
      members.push({ kind: "category", item: category });
    }
    visitCategories(category.children || []);
  });
  visitCategories(workspace.value.categories);
  taskNodeEntries.value.forEach((task) => {
    if (projectionContainerKey("task", task) === containerKey) {
      members.push({ kind: "task", item: task });
    }
  });
  return members;
}

function reconcileRelativeProjectionOrder(kind, rawItem, relativePlacement = {}) {
  if (!["before", "after"].includes(relativePlacement.placement)) return rawItem;
  const item = kind === "category" ? normalizeCategory(rawItem) : normalizeTask(rawItem);
  const containerKey = projectionContainerKey(kind, item);
  if (!item.id || !containerKey) return rawItem;

  const members = collectProjectionContainerMembers(containerKey)
    .filter((member) => member.kind !== kind || member.item.id !== item.id)
    .sort((left, right) => (
      Number(left.item.sortOrder || 0) - Number(right.item.sortOrder || 0)
      || (left.kind === right.kind ? 0 : left.kind === "category" ? -1 : 1)
      || String(left.item.id).localeCompare(String(right.item.id), undefined, { numeric: true })
    ));
  const anchorIndex = members.findIndex((member) => (
    member.kind === relativePlacement.targetType
    && member.item.id === relativePlacement.targetId
  ));
  if (anchorIndex < 0) return rawItem;

  const insertIndex = anchorIndex + (relativePlacement.placement === "after" ? 1 : 0);
  members.splice(insertIndex, 0, { kind, item });
  members.forEach((member, sortOrder) => {
    member.item.sortOrder = sortOrder;
  });
  return { ...rawItem, sortOrder: item.sortOrder };
}

function signedInUserId() {
  return String(
    workspace.value.user?.id
    || props.session?.userId
    || props.session?.id
    || props.session?.actorUserId
    || "",
  ).trim();
}

function activePersonalViewUserId() {
  return String(personalViewUserId.value || signedInUserId()).trim();
}

function activeCustomViewOwnerUserId() {
  return String(userViews.value.find((view) => view.id === activeView.value)?.ownerUserId || signedInUserId()).trim();
}

function personalPlanParams(key, overrides = {}) {
  const initialized = collapseInitializedProjectionKey === key;
  const today = taskWorkflowTodayDateOnly();
  const collection = initialized ? Boolean(todoAllSelected.value || todoMemoSelected.value)
    : false;
  const scopedReadsAvailable = workspace.value.personalPlanSupported === true || !workspace.value.revision;
  return {
    personalPlan: collection ? "collection" : normalizedMindMapSearchTokens.value.length ? "location" : "calendar",
    calendarStart: (initialized && todoCalendarStart.value) || calendarMonthStart(today.slice(0, 7)),
    planDay: (initialized && todoTimelineDay.value) || today,
    ...(scopedReadsAvailable ? overrides : {}),
  };
}

function workspaceProjectionRequest(planOverrides) {
  if (isCustomView(activeView.value)) {
    const userId = activeCustomViewOwnerUserId();
    const treeViewId = customViewId(activeView.value);
    return {
      params: { view: "person", userId, treeViewId },
      key: `custom:${treeViewId}:${userId}`,
      bootstrapDepartment: false,
    };
  }
  if (["personal", "archive"].includes(activeView.value)) {
    const userId = activePersonalViewUserId();
    const key = `${activeView.value}:${userId}`;
    return {
      params: { view: "personal_work", userId,
        ...(activeView.value === "personal" ? personalPlanParams(key, planOverrides) : {}) },
      key,
      bootstrapDepartment: false,
    };
  }
  if (activeView.value === TODO_TIMELINE_VIEW) {
    return { params: { view: "all" }, key: TODO_TIMELINE_VIEW, bootstrapDepartment: false };
  }
  if (activeView.value === "others") {
    return { params: { view: "others" }, key: "others", bootstrapDepartment: false };
  }
  if (activeView.value === "department") {
    return { params: { view: "department" }, key: "department", bootstrapDepartment: false };
  }
  return { params: { view: "company" }, key: "company", bootstrapDepartment: false };
}

function activeProjectionKey() {
  if (isCustomView(activeView.value)) return `custom:${customViewId(activeView.value)}:${activeCustomViewOwnerUserId()}`;
  if (activeView.value === "department") return "department";
  if (activeView.value === TODO_TIMELINE_VIEW) return TODO_TIMELINE_VIEW;
  return ["personal", "archive"].includes(activeView.value)
    ? `${activeView.value}:${activePersonalViewUserId()}`
    : activeView.value;
}

function responseMatchesProjection(value, request) {
  if (!value?.view) return false;
  if (request.key === TODO_TIMELINE_VIEW) return value.view === "all";
  const responseKey = value.view === "department"
    ? "department"
    : value.view === "personal"
      ? value.treeViewId
        ? `custom:${value.treeViewId}:${value.treeUserId || value.userId || ""}`
        : `personal:${value.treeUserId || value.userId || ""}`
      : value.view;
  // Archive is a frontend surface over the existing authorized personal data.
  return responseKey === request.key.replace(/^archive:/, "personal:");
}

function invalidateWorkspaceProjection() {
  authorizedWorkspaceRevision = "";
  selectedFixedRootId.value = "";
  invalidateNodeMoveContext();
  resetTaskTransfer();
  loadedProjectionKey.value = "";
  workspace.value = {
    ...workspace.value,
    tasks: [],
    nodes: [],
    categories: [],
    view: "",
    departmentId: "",
    treeUserId: "",
    userId: "",
  };
  selectedTaskId.value = "";
  selectedTaskNodeId.value = "";
  selectedCategoryId.value = "";
  // A rejected destination must clear its data, while the location transaction
  // keeps the already-authorized source detail visible until rollback finishes.
  if (!taskLocationNavigationNodeId.value || !taskLocationNavigationSnapshot.value) nodeDetailOpen.value = false;
  nodeDetailPathAnchorId.value = "";
  nodeDetailReturnFocus = null;
  nodeDetailDiscardConfirmOpen.value = false;
  nodeDetailDiscardAction.value = "";
  nodeDetailPendingNavigation.value = null;
  pendingDelete.value = { type: "", target: null };
  cancelNodeDetailEdit({ restoreFocus: false });
  resetTaskEditor();
  resetCategoryEditor();
  resetNodeRename();
  closeNodeContextMenu();
  resetProjectionCollapse();
}

function loadWorkspace(options = {}) {
  if (props.detailOnly) {
    if (options.beforeApply && options.beforeApply() === false) return Promise.resolve(false);
    return nodeDetailOpen.value && selectedTaskId.value
      ? loadTaskDetail({ id: selectedTaskId.value }, { force: true }).then((loaded) => {
        if (loaded) emit("updated", workspace.value);
        return loaded;
      }) : Promise.resolve(true);
  }
  if (activeTreeCommand?.committed) return Promise.resolve(true);
  if (!options.silent && loadedProjectionKey.value === activeProjectionKey() && mindMapCanvasRef.value) {
    initialTreeViewport.value = mindMapCanvasRef.value.captureViewport();
  }
  const projectionRequest = workspaceProjectionRequest(options.plan);
  const key = JSON.stringify([sessionContextKey(props.session), projectionRequest.key, projectionRequest.params,
    workspace.value.revision, workspace.value.orgRevision, options.throwOnError === true]);
  // Share only an in-flight read of the same identity, view and version.
  // Subsequent visits still authorize on the server; no stale permission cache.
  if (!options.beforeApply && pendingWorkspaceRead?.key === key
    && pendingWorkspaceRead.sequence === workspaceLoadSequence) {
    if (!options.silent) loading.value = true;
    return pendingWorkspaceRead.promise;
  }
  const request = { key: options.beforeApply ? null : key };
  request.promise = fetchWorkspace(projectionRequest, options).finally(() => {
    if (pendingWorkspaceRead === request) pendingWorkspaceRead = null;
  });
  request.sequence = workspaceLoadSequence;
  pendingWorkspaceRead = request;
  return request.promise;
}

async function fetchWorkspace(projectionRequest, { silent = false, beforeApply = null, throwOnError = false } = {}) {
  const followRead = taskFollows.beginRead();
  let accessRead = taskSaveQueue.beginRead();
  const sequence = ++workspaceLoadSequence;
  const requestContext = sessionContextKey(props.session);
  if (!props.sessionReady || !hasSessionIdentity(props.session)) {
    if (!disposed && sequence === workspaceLoadSequence) {
      resetWorkspaceForSession();
      loading.value = false;
      errorMessage.value = "";
    }
    return false;
  }
  if (!silent) loading.value = true;
  errorMessage.value = "";
  if (!projectionRequest.params) {
    workspace.value = {
      ...workspace.value,
      tasks: [],
      nodes: [],
      categories: [],
      view: "department",
      departmentId: "",
      treeUserId: "",
      userId: "",
    };
    selectedTaskId.value = "";
    selectedTaskNodeId.value = "";
    selectedCategoryId.value = "";
    loadedProjectionKey.value = projectionRequest.key;
    initializeProjectionCollapse(projectionRequest.key);
    if (!disposed && sequence === workspaceLoadSequence) loading.value = false;
    return true;
  }
  try {
    let payload = await taskApi.getWorkspace(projectionRequest.params);
    // A read that started before a local save can finish afterwards. Fetch a
    // fresh snapshot once rather than repainting the graph with older data.
    const isCurrentRead = () => !disposed && sequence === workspaceLoadSequence
      && props.sessionReady && requestContext === sessionContextKey(props.session)
      && projectionRequest.key === activeProjectionKey();
    const isOlderSnapshot = () => Number(responseEnvelope(payload).revision) < Number(workspace.value.revision);
    if (isCurrentRead() && isOlderSnapshot()) {
      accessRead = taskSaveQueue.beginRead();
      payload = await taskApi.getWorkspace(projectionRequest.params);
      if (isCurrentRead() && isOlderSnapshot()) throw new Error("工作区数据已更新，请重新加载");
    }
    // A request can outlive a login refresh, proxy switch, or a newer manual
    // reload. Never let that older response replace the current projection.
    if (!isCurrentRead()) return false;
    let nextWorkspace = normalizeWorkspace(payload, props.session);
    if (!responseMatchesProjection(nextWorkspace, projectionRequest)) {
      const mismatch = new Error("工作区返回了不匹配的任务视图，请重新加载");
      mismatch.code = "WORKSPACE_PROJECTION_MISMATCH";
      throw mismatch;
    }
    if (!personalPlanResponseMatchesCalendar(nextWorkspace, projectionRequest)) return false;
    if (beforeApply && beforeApply(nextWorkspace) !== true) return false;
    taskSaveQueue.observeSnapshot(nextWorkspace.tasks, accessRead);
    mapLocalEdits.observe(nextWorkspace.taskMapDocuments);
    if (nextWorkspace.documentStorageVersion && nextWorkspace.taskMapDocuments.some(map => mapLocalEdits.hasPending(map.id))) {
      const taskMapDocuments = nextWorkspace.taskMapDocuments.map(map => mapLocalEdits.project(map));
      const projection = normalizeWorkspace({ ...nextWorkspace, nodeContentVersion: 3, taskMapDocuments }, props.session);
      nextWorkspace = { ...nextWorkspace, taskMapDocuments, tasks: projection.tasks, nodes: projection.nodes,
        todoTimelineVersions: projection.todoTimelineVersions, personalCollectionVersions: projection.personalCollectionVersions };
    }
    authorizedWorkspaceRevision = nextWorkspace.revision;
    workspace.value = nextWorkspace;
    nextWorkspace.tasks.forEach((task) => taskFollows.observe(requestContext, task, followRead));
    if (!nextWorkspace.personalWorkReadOnly) nextWorkspace.tasks.forEach((task) => taskProcessReads.observe(task.id, task.processReadState, task.version));
    taskSaveQueue.observeContext(nextWorkspace);
    workspace.value.tasks = workspace.value.tasks.map((task) => taskSaveQueue.project(task));
    departmentDirectoryReady = true;
    // The server response is authoritative. An empty directory is valid, so
    // do not keep stale people from an earlier organization snapshot.
    directoryEmployees.value = workspace.value.employees || [];
    loadedProjectionKey.value = projectionRequest.key;
    initializeProjectionCollapse(loadedProjectionKey.value);
    let editTargetInvalidated = false;
    if (nodeDetailEditing.value) {
      const target = nodeDetailEditTarget.value;
      const editableTarget = target.kind === "task"
        ? workspace.value.tasks.find((task) => task.id === target.id && task.canEditTask !== false)
          && (!target.nodeId || nodesById.value.has(target.nodeId))
        : target.kind === "category"
          ? flattenCategoryRows(workspace.value.categories).find(
            (category) => category.id === target.id && category.canManage === true,
          )
          : null;
      if (!editableTarget) {
        cancelNodeDetailEdit({ restoreFocus: false });
        closeNodeDetail();
        editTargetInvalidated = true;
      }
    }
    // Keep selection inside the active projection. A task can remain in the
    // workspace while no longer being visible after a view or permission
    // change, in which case the inspector must not show stale details.
    const categoryIds = new Set(projectedCategoryRows.value.map((category) => category.id));
    let quickCreateTargetInvalidated = false;
    if (nodeRename.value.mode === "create" && !nodeRename.value.createContext?.queuedAnchorId) {
      const draft = nodeRename.value;
      const createContext = draft.createContext || {};
      if (createContext.todoTimeline === true) {
        const anchor = findTreeBranch(treeRoot.value, createContext.anchorNodeId);
        if (
          !hasTodoTimeline.value
          || !anchor
          || (!['day', 'category'].includes(anchor.timelineType) && anchor.kind !== "task")
        ) {
          resetNodeRename();
          quickCreateTargetInvalidated = true;
        }
      } else {
        const anchorEntityId = String(createContext.anchorEntityId || "");
        const anchorKind = ["map", "category", "task"].includes(createContext.anchorKind)
          ? createContext.anchorKind
          : draft.kind;
        const expectedAnchorNodeId = quickCreateAnchorNodeId(anchorKind, anchorEntityId);
        const anchorTarget = quickCreateAnchorTarget(anchorKind, anchorEntityId);
        const placement = quickCreatePlacement(
          draft.kind,
          anchorKind,
          anchorTarget,
          createContext.relation,
        );
        if (
          !anchorEntityId
          || createContext.anchorNodeId !== expectedAnchorNodeId
          || !placement
        ) {
          resetNodeRename();
          quickCreateTargetInvalidated = true;
        }
      }
    } else if (nodeRename.value.entityId) {
      const renameTarget = inlineRenameTarget(nodeRename.value.kind, nodeRename.value.entityId, nodeRename.value.nodeId);
      const visualNode = visualNodeByEntity.value.get(nodeRename.value.nodeId)
        || visualNodeByEntity.value.get(`${nodeRename.value.kind}:${nodeRename.value.entityId}`);
      if (!canInlineRename(nodeRename.value.kind, renameTarget, visualNode)) resetNodeRename();
    }
    if (selectedCategoryId.value && !categoryIds.has(selectedCategoryId.value)) {
      selectedCategoryId.value = "";
      resetCategoryEditor();
    }
    if (selectedTaskNodeId.value && !projectedTaskByNodeId.value.has(selectedTaskNodeId.value)) {
      selectedTaskNodeId.value = "";
      selectedTaskId.value = "";
    }
    // Clipboard entries are intentionally not validated against the current
    // projection. A copied task can be pasted after switching company,
    // department, or personal views; the server validates both ends.
    if (selectedCategoryId.value) {
      selectedTaskId.value = "";
      selectedTaskNodeId.value = "";
    }
    emit("updated", workspace.value);
    if (editTargetInvalidated) showNotice("当前节点已不存在或编辑权限已变化，请重新打开详情");
    if (quickCreateTargetInvalidated) showNotice("快捷新增位置已不存在或权限已变化，请重新选择节点");
    return true;
  } catch (reason) {
    if (
      disposed
      || sequence !== workspaceLoadSequence
      || !props.sessionReady
      || requestContext !== sessionContextKey(props.session)
      || projectionRequest.key !== activeProjectionKey()
    ) return false;
    const status = Number(reason?.status || 0);
    if (
      [401, 403, 404].includes(status)
      || reason?.code === "WORKSPACE_PROJECTION_MISMATCH"
    ) {
      invalidateWorkspaceProjection();
    }
    errorMessage.value = reason?.message || "任务工作区加载失败";
    if (throwOnError) throw reason;
    return false;
  } finally {
    if (!disposed && sequence === workspaceLoadSequence) loading.value = false;
  }
}

async function loadTaskCollection({ silent = false, beforeApply = null } = {}) {
  if (props.detailOnly) return false;
  const accessRead = taskSaveQueue.beginRead();
  const followRead = taskFollows.beginRead();
  const sequence = ++collectionLoadSequence;
  const requestContext = sessionContextKey(props.session);
  if (!props.sessionReady || !hasSessionIdentity(props.session)) {
    collectionWorkspace.value = blankCollectionWorkspace();
    collectionLoading.value = false;
    collectionError.value = "";
    return false;
  }
  if (!silent) collectionLoading.value = true;
  collectionError.value = "";
  try {
    const payload = await taskApi.getWorkspace({ view: "all" });
    if (
      disposed
      || sequence !== collectionLoadSequence
      || !props.sessionReady
      || requestContext !== sessionContextKey(props.session)
    ) return false;
    const normalized = normalizeWorkspace(payload, props.session);
    if (beforeApply && beforeApply(normalized) !== true) return false;
    taskSaveQueue.observeSnapshot(normalized.tasks, accessRead);
    normalized.tasks.forEach((task) => taskFollows.observe(requestContext, task, followRead));
    collectionWorkspace.value = {
      tasks: (normalized.tasks || []).map((task) => taskSaveQueue.project(task)),
      nodes: normalized.nodes || [],
      categories: normalized.categories || [],
      departments: normalized.departments || [],
      employees: normalized.employees || [],
      todoTimelineVersions: normalized.todoTimelineVersions || [],
      personalCollectionVersions: normalized.personalCollectionVersions || [],
      personalDailyArrangements: normalized.personalDailyArrangements === true,
      hasTaskNodeContract: normalized.hasTaskNodeContract === true,
      revision: normalized.revision || "",
      orgRevision: normalized.orgRevision || "",
    };
    mergeResponseContext(normalized);
    if (
      contentTab.value === "collection"
      && selectedTaskId.value
      && !collectionWorkspace.value.tasks.some((task) => task.id === selectedTaskId.value)
    ) {
      selectedTaskId.value = "";
      selectedTaskNodeId.value = "";
      closeNodeDetail();
    }
    return true;
  } catch (reason) {
    if (
      disposed
      || sequence !== collectionLoadSequence
      || requestContext !== sessionContextKey(props.session)
    ) return false;
    collectionWorkspace.value = blankCollectionWorkspace();
    collectionError.value = reason?.message || "任务合集加载失败";
    return false;
  } finally {
    if (!disposed && sequence === collectionLoadSequence) collectionLoading.value = false;
  }
}


async function refreshTaskSurfaces({ includeCollection = contentTab.value === "collection", beforeApply = null } = {}) {
  if (!includeCollection) return loadWorkspace({ silent: true, beforeApply });
  const [workspaceLoaded, collectionLoaded] = await Promise.all([
    loadWorkspace({ silent: true, beforeApply }),
    loadTaskCollection({ silent: true, beforeApply }),
  ]);
  return workspaceLoaded && collectionLoaded;
}

const currentView = computed(() => userViews.value.find((item) => item.id === activeView.value)
  || VIEW_OPTIONS.find((item) => item.id === activeView.value) || VIEW_OPTIONS[0]);
const currentUserId = computed(() => String(workspace.value.user?.id || props.session?.userId || props.session?.id || ""));
const currentUserName = computed(() => workspace.value.user?.name || props.session?.nick || props.session?.name || "当前用户");
const personalWorkOwnerId = computed(() => isPersonalWork.value || todoArchiveSelected.value ? activePersonalViewUserId() : currentUserId.value);
const viewingOtherPersonalWork = computed(() => ["personal", "archive"].includes(activeView.value)
  && activePersonalViewUserId() !== signedInUserId());

const allCategories = computed(() => flattenCategoryRows(workspace.value.categories));
const allDepartments = computed(() => flattenApplicationDepartments(workspace.value.departments));
const taskSourceResolver = computed(() => createTaskSourceResolver({
  departments: allDepartments.value, views: userViews.value, userId: personalWorkOwnerId.value,
}));
provide(taskSourceResolverKey, taskSourceResolver);
const inheritedSourceNavigation = inject(taskSourceNavigationKey, null);
provide(taskSourcePathKey, createTaskSourcePathLoader({
  workspace: () => workspace.value,
  contextKey: () => `${disposed}:${sessionContextKey(props.session)}:${activeProjectionKey()}:${workspace.value.revision}:${workspace.value.orgRevision}`,
  getTask: taskId => taskApi.getTask(taskId, { personalWorkUserId: viewingOtherPersonalWork.value
    ? personalWorkOwnerId.value : undefined }),
  getMap: mapId => taskApi.getTaskMap(mapId),
}));
const sourceNavigationBusy = inheritedSourceNavigation?.busy || ref("");
provide(taskSourceNavigationKey, {
  busy: sourceNavigationBusy,
  open: (node) => {
    if (String(node?.sourceId || "").startsWith("task-detail:") && detailTaskDraftDirty.value) {
      showNotice("请先保存当前修改，再定位来源", "warning");
      return;
    }
    const request = { taskId: taskSourceTaskId(node), personalWorkUserId: viewingOtherPersonalWork.value
      ? personalWorkOwnerId.value : undefined };
    if (props.paneMode || props.detailOnly) emit("source-navigate", request);
    else void openTaskSourceAlongside(request, "left");
  },
});
const userDepartmentIds = computed(() => allDepartments.value
    .filter((department) => department.members.some((member) => member.id === currentUserId.value)
      || department.memberIds.includes(currentUserId.value)
      || department.managerUserId === currentUserId.value)
    .map((department) => department.id));
const currentDepartmentIds = computed(() => {
  if (workspace.value.capabilities.isCompanyAdmin) {
    return allDepartments.value.map((department) => department.id);
  }
  return userDepartmentIds.value;
});
const departmentViewOptions = computed(() => {
  if (activeView.value === "department") {
    const ids = new Set((workspace.value.departmentRoots || []).map((row) => row.id));
    return allDepartments.value.filter((department) => ids.has(department.id));
  }
  const allowedIds = new Set(currentDepartmentIds.value);
  return allDepartments.value.filter((department) => allowedIds.has(department.id));
});
const activeDepartment = computed(() => (
  allDepartments.value.find((department) => department.id === departmentViewId.value) || null
));
const activePersonalViewName = computed(() => {
  const targetUserId = activePersonalViewUserId();
  if (!targetUserId || targetUserId === currentUserId.value) return currentUserName.value;
  const people = [
    ...(directoryEmployees.value || []),
    ...(workspace.value.employees || []),
    ...(collectionWorkspace.value.employees || []),
  ];
  const person = people.find((item) => String(item?.id || "") === targetUserId);
  if (person?.name) return person.name;
  const location = (collectionWorkspace.value.nodes || []).find((node) => (
    normalizeTreeScope(node?.treeScope) === "person"
    && String(node?.treeUserId || "") === targetUserId
    && node?.treeUserName
  ));
  return String(location?.treeUserName || "个人");
});
const localProjectionScope = computed(() => (
  ["personal", "others"].includes(activeView.value) || isCustomView(activeView.value)
    ? "person" : activeView.value
));
const localProjectionRootId = computed(() => projectionRootIdForScope(localProjectionScope.value));
const projectionRootSpecs = computed(() => {
  if (activeView.value === TODO_TIMELINE_VIEW) return [];
  const expectedScopes = PROJECTION_ROOT_SCOPES[isCustomView(activeView.value) ? "personal" : activeView.value] || PROJECTION_ROOT_SCOPES.company;
  const returnedRoots = new Map((workspace.value.projectionRoots || []).map((root) => [
    root.id || projectionRootIdForScope(root.treeScope || root.scope),
    root,
  ]));

  const roots = expectedScopes.map((scope) => {
    const rootId = projectionRootIdForScope(scope);
    const returned = returnedRoots.get(rootId);
    const isLocalRoot = rootId === localProjectionRootId.value && activeView.value !== "others";
    const fixedPersonalRoot = scope === "person"
      && (activeView.value === "personal" || currentView.value.key === "personal");
    const fallbackCanCreateCategory = isLocalRoot && scope === "company"
      ? Boolean(
        workspace.value.capabilities.isCompanyAdmin
        || workspace.value.capabilities.canCreateRootCategory
      )
      : false;
    const fallbackCanCreateTask = isLocalRoot && (
      scope === "company"
        ? workspace.value.capabilities.canCreateCompanyTask
        : scope === "department"
          ? workspace.value.capabilities.canCreateDepartmentTask
          : workspace.value.capabilities.canCreatePersonalTask
    );
    const defaults = PROJECTION_ROOT_COPY[scope];
    const namespace = treeNamespace({
      treeScope: returned?.treeScope || returned?.scope || scope,
      treeDepartmentId: returned?.treeDepartmentId || "",
      treeUserId: returned?.treeUserId
        || (scope === "person" ? activePersonalViewUserId() : ""),
      treeViewId: returned?.treeViewId || (isCustomView(activeView.value) ? customViewId(activeView.value) : ""),
      projectionRootId: rootId,
    });
    const canCreateCategory = isLocalRoot && (returned
      ? returned.canCreateCategory === true
      : fallbackCanCreateCategory);
    const canCreateTask = isLocalRoot && (returned
      ? returned.canCreateTask === true
      : fallbackCanCreateTask);
    return {
      ...returned,
      ...namespace,
      id: rootId,
      kind: "map",
      fixedRoot: true,
      virtual: true,
      title: activeView.value === "others" && scope === "person"
        ? "他人" : fixedPersonalRoot ? "工作计划" : isLocalRoot && scope === "person"
          ? currentView.value.rootName || returned?.title || "总目录" : defaults.title,
      textRoot: fixedPersonalRoot,
      canRenameRoot: !fixedPersonalRoot && isLocalRoot && scope === "person" && returned?.canRenameRoot === true,
      renameViewId: !fixedPersonalRoot && isLocalRoot && scope === "person" ? String(returned?.renameViewId || "") : "",
      meta: returned?.meta || (
        !isLocalRoot
          ? activeView.value === "others" ? "其他人发来的任务" : defaults.meta
          : scope === "person" ? activePersonalViewName.value : defaults.meta
      ),
      canCreateCategory,
      canCreateTask,
      canAcceptDrop: isLocalRoot && (returned
        ? returned.canAcceptDrop === true
        : canCreateCategory || canCreateTask),
      children: [],
    };
  });

  if (isPersonalWork.value) {
    const memo = returnedRoots.get(MEMO_ROOT_ID);
    if (memo) roots.push({
      ...memo, ...treeNamespace({ ...memo, projectionRootId: MEMO_ROOT_ID }),
      id: MEMO_ROOT_ID, sourceId: MEMO_ROOT_ID, kind: "map", fixedRoot: true,
      virtual: true, title: "备忘录", canRenameRoot: false, children: [],
    });
    const returned = returnedRoots.get(OTHERS_ROOT_ID);
    roots.push({
      ...returned, id: OTHERS_ROOT_ID, projectionRootId: OTHERS_ROOT_ID,
      kind: "map", fixedRoot: true, virtual: true, treeScope: "person", treeUserId: "",
      title: "他人交办我的", canRenameRoot: false, canCreateCategory: false,
      canCreateTask: false, canAcceptDrop: false, children: [],
    });
  }
  return roots;
});
const projectionRootById = computed(() => new Map(
  projectionRootSpecs.value.map((root) => [root.id, root]),
));
const localProjectionRoot = computed(() => (
  projectionRootById.value.get(localProjectionRootId.value) || null
));
function writableRootForNamespace(value) {
  const namespace = treeNamespace(value);
  if (activeView.value === "department" && namespace.treeDepartmentId) {
    return findTreeBranch(treeRoot.value, `department-projection:${namespace.treeDepartmentId}`) || null;
  }
  return projectionRootById.value.get(namespace.projectionRootId) || null;
}
function expandNodeDestination(targetId) {
  const expanded = new Set(collapsedTaskIds.value);
  expanded.delete(targetId);
  collapsedTaskIds.value = expanded;
}
const currentTaskTreeContext = computed(() => {
  const departmentRoot = activeView.value === "department"
    ? (workspace.value.departmentRoots || []).find((item) => item.id === departmentViewId.value)
    : null;
  const root = departmentRoot
    ? { ...localProjectionRoot.value, ...departmentRoot, treeDepartmentId: departmentRoot.id }
    : localProjectionRoot.value;
  const namespace = treeNamespace(root || {
    treeScope: localProjectionScope.value,
    treeDepartmentId: "",
    treeUserId: activeView.value === "personal" || isCustomView(activeView.value) ? activePersonalViewUserId() : "",
    treeViewId: isCustomView(activeView.value) ? customViewId(activeView.value) : "",
  });
  return {
    ...namespace,
    treeKey: treeNamespaceKey(namespace),
    label: activeView.value === "company"
      ? "公司任务"
      : activeView.value === "department" ? "部门任务"
        : activeView.value === "others" ? "他人交办我的"
        : isCustomView(activeView.value) ? currentView.value.name : `${currentView.value.name || "工作计划"} · ${activePersonalViewName.value}`,
    canCreateNode: root?.canCreateTask === true && canCreateCurrent.value,
  };
});
const currentViewDescription = computed(() => currentView.value.description);
const sendableDepartmentIds = computed(() => {
  // Membership is the department identity boundary in this task system.
  // The optional responsible person is descriptive metadata, not the only
  // person allowed to dispatch work on behalf of the department.
  return currentDepartmentIds.value;
});
const sendableDepartments = computed(() => {
  const ids = new Set(sendableDepartmentIds.value);
  return allDepartments.value.filter((department) => ids.has(department.id));
});

const allEmployees = computed(() => {
  const byId = new Map();
  directoryEmployees.value.forEach((person) => byId.set(person.id, person));
  allDepartments.value.forEach((department) => department.members.forEach((person) => {
    if (!byId.has(person.id)) byId.set(person.id, person);
  }));
  if (currentUserId.value) byId.set(currentUserId.value, { id: currentUserId.value, name: currentUserName.value });
  return [...byId.values()].sort((left, right) => left.name.localeCompare(right.name, "zh-CN"));
});

// Each tab is loaded from its own server-authorized endpoint projection. The
// client only maps context nodes to a read-only shape; it never broadens the
// returned task set from another department or view.
const projectionIsCurrent = computed(() => loadedProjectionKey.value === activeProjectionKey());
const tasksById = computed(() => new Map(
  (workspace.value.tasks || []).map((task) => [String(task.id), task]),
));
const collectionTasksById = computed(() => new Map(
  (collectionWorkspace.value.tasks || []).map((task) => [String(task.id), task]),
));
const accessibleTasksById = computed(() => new Map([
  ...tasksById.value,
  ...collectionTasksById.value,
]));
const nodesById = computed(() => new Map(
  (workspace.value.nodes || []).map((node) => [String(node.id), node]),
));
const workspaceCategoryById = computed(() => new Map(
  flattenCategoryRows(workspace.value.categories || []).map((category) => [category.id, category]),
));
const taskNodeEntries = computed(() => composeTaskTreeNodes(
  tasksById.value,
  workspace.value.nodes || [],
).map((taskNode) => ({
  ...taskNode,
  categoryName: taskNode.categoryId
    ? workspaceCategoryById.value.get(taskNode.categoryId)?.name || taskNode.categoryName || ""
    : "",
})));
function todoTimelineOptions() {
  return { versions: todoFullTreeSelected.value ? workspace.value.personalCollectionVersions : workspace.value.todoTimelineVersions,
    dailyArrangements: workspace.value.personalDailyArrangements === true && !todoFullTreeSelected.value,
    masterTree: workspace.value.personalMasterTree === true,
    fullTree: todoFullTreeSelected.value,
    collectionMode: todoMemoSelected.value || todoArchiveSelected.value ? "master" : selectedPersonalTaskMode(),
    includeIncoming: todoIncomingSelected.value,
    // Unscheduled work now lives in the independent task pool, not the date tree.
    dailyIncomingTasks: undefined,
    fullTreeDate: todoTimelineDay.value || workflowDate.value,
    today: workflowDate.value,
    currentUserId: personalWorkOwnerId.value,
    categories: workspace.value.todoCategories, assignments: workspace.value.todoTaskCategories,
    retainHistory: true, activeMonth: todoTimelineMonth.value || workflowDate.value.slice(0, 7),
    activeMonthOnly: Boolean(workspace.value.personalPlan) && !normalizedMindMapSearchTokens.value.length,
    includeAllMonths: normalizedMindMapSearchTokens.value.length > 0 && !todoFullTreeSelected.value };
}

function timelineStateForDate(day, daily = workspace.value.personalDailyArrangements === true && !todoFullTreeSelected.value) {
  return todoTimelineStateForDate({ ...todoTimelineOptions(), dailyArrangements: daily,
    versions: daily ? workspace.value.todoTimelineVersions : workspace.value.personalCollectionVersions }, day || workflowDate.value);
}

function applyTimelineResponse(response) {
  if (activeTreeCommand) return;
  if (responseEnvelope(response).revision !== undefined) mergeResponseContext(response);
  const deletedIds = new Set((responseEnvelope(response).deletedTaskIds || []).map(String));
  if (deletedIds.size) {
    for (const state of [workspace.value, collectionWorkspace.value]) {
      state.tasks = (state.tasks || []).filter((task) => !deletedIds.has(task.id));
      state.nodes = (state.nodes || []).filter((node) => !deletedIds.has(node.taskId));
    }
    if (deletedIds.has(selectedTaskId.value)) closeNodeDetail();
  }
  // A document response includes every task currently visible in that map,
  // including changes made by another window. Only the requested business
  // mutation may advance an editor's confirmed task version.
  for (const task of responseEnvelope(response).tasks || []) upsertTaskProjection(task, { fromSnapshot: true });
  if (workspace.value.documentStorageVersion && responseEnvelope(response).taskMapDocuments) {
    const normalized = normalizeWorkspace({ ...workspace.value, nodes: [], nodeContentVersion: 3 });
    workspace.value = { ...workspace.value, todoTimelineVersions: normalized.todoTimelineVersions,
      personalCollectionVersions: normalized.personalCollectionVersions,
      todoTaskIds: [...new Set([...workspace.value.todoTaskIds, ...normalized.tasks.filter(task => task.isTask).map(task => task.id)])] };
    emit("updated", workspace.value);
    return;
  }
  const newIds = (responseEnvelope(response).tasks || []).map((task) => String(task.id));
  const staleIds = new Set((responseEnvelope(response).staleDayTaskIds || []).map(String));
  const independent = workspace.value.personalDailyArrangements === true;
  const timelinePatch = applyTodoTimelineMutation({ ...todoTimelineOptions(),
    dailyArrangements: independent,
    versions: independent ? [...workspace.value.personalCollectionVersions, ...workspace.value.todoTimelineVersions]
      : workspace.value.todoTimelineVersions }, responseEnvelope(response), workflowDate.value);
  const collectionVersions = independent ? timelinePatch.todoTimelineVersions.filter((row) => !row.dailyArrangement)
    : applyTodoTimelineMutation({ ...todoTimelineOptions(), versions: workspace.value.personalCollectionVersions },
      { ...responseEnvelope(response), timelineVersion: responseEnvelope(response).timelineVersion?.personalCollectionVersion
        || responseEnvelope(response).timelineVersion }, workflowDate.value).todoTimelineVersions;
  if (independent) timelinePatch.todoTimelineVersions = timelinePatch.todoTimelineVersions.filter((row) => row.dailyArrangement);
  workspace.value = { ...workspace.value,
    staleDayTaskIds: [...staleIds],
    todoTaskIds: [...new Set([...workspace.value.todoTaskIds, ...newIds])].filter((id) => !staleIds.has(id)),
    ...timelinePatch, personalCollectionVersions: collectionVersions };
  emit("updated", workspace.value);
}

function applyPersonalConversionReceipt(source, context) {
  if (!isPersonalWork.value || !workspace.value.personalUnifiedTree || viewingOtherPersonalWork.value
    || props.paneMode || splitActive.value || contentTab.value !== "mindmap" || !projectionIsCurrent.value
    || pendingWorkspaceRead || workflowDate.value !== taskWorkflowTodayDateOnly() || !nodeMoveContextIsCurrent(context)) return false;
  const current = workspace.value;
  if (current.personalPlan) return false;
  const patch = personalConversionDocuments(current, source, authorizedWorkspaceRevision);
  if (!patch) return false;
  const summaries = new Map((source.tasks || []).map(task => [String(task.id), task]));
  const tasks = new Map(current.tasks.map(task => [String(task.id), task]));
  const owner = personalWorkOwnerId.value;
  const planned = new Set(current.todoTaskIds);
  for (const id of patch.affected) {
    const previous = tasks.get(id);
    if (patch.deleted.has(id) || (!patch.taskIds.has(id) && previous?.createdBy !== owner)) {
      tasks.delete(id);
    } else {
      const summary = summaries.get(id);
      if (!summary || summary.canViewDetails !== true || summary.detailsRedacted || taskSaveQueue.isUnavailable(id)
        || Number(summary.version) < Number(previous?.version || 0)) return false;
      const task = normalizeTask(summary);
      tasks.set(id, taskSaveQueue.project(task));
    }
    if (patch.taskIds.has(id)) planned.add(id);
    else planned.delete(id);
  }
  // Preserve references for unaffected tasks and dates so their existing view
  // state remains valid when the conversion changes one or two documents.
  const changedDates = new Map(patch.changed.filter(map => map.kind === "daily")
    .map(map => [map.effectiveDate, normalizeTodoVersions([mapTimelineVersion(map, tasks)])[0]]));
  const daily = current.todoTimelineVersions.map(row => {
    const version = changedDates.get(row.effectiveDate);
    if (version) changedDates.delete(row.effectiveDate);
    return version || row;
  });
  daily.push(...changedDates.values());
  const collectionMaps = patch.documents.filter(map => ["memo", "collection"].includes(map.kind));
  const collection = patch.changed.some(map => ["memo", "collection"].includes(map.kind))
    ? normalizeTodoVersions(materializeWorkspace({ documentStorageVersion: 1,
      taskMapDocuments: collectionMaps, tasks: [...tasks.values()] }).personalCollectionVersions)
    : current.personalCollectionVersions;
  taskSaveQueue.observeUnavailable([...patch.deleted]);
  const published = workspace.value;
  workspace.value = { ...published, tasks: [...tasks.values()], taskMapDocuments: patch.documents,
    todoTaskIds: [...planned], todoTimelineVersions: daily, personalCollectionVersions: collection,
    outgoingTaskIds: published.outgoingTaskIds.filter(id => !patch.deleted.has(id)), revision: String(source.revision) };
  authorizedWorkspaceRevision = workspace.value.revision;
  taskSaveQueue.observeContext({ revision: source.revision, orgRevision: source.orgRevision });
  mapLocalEdits.observe(patch.changed);
  for (const id of patch.affected) {
    const task = tasks.get(id);
    if (task) taskProcessReads.observe(id, task.processReadState, task.version);
  }
  emit("updated", workspace.value);
  return true;
}

async function reconcileTimelineConversion(response, context) {
  const source = responseEnvelope(response);
  if (workspace.value.documentStorageVersion && source.taskMapDocuments && source.reloadWorkspace) {
    if (applyPersonalConversionReceipt(source, context)) return;
    // An incomplete or stale receipt requires an authorized workspace read.
    mergeRevision("revision", source.revision);
    if (await refreshTaskSurfaces()) return;
    if (!nodeMoveContextIsCurrent(context) || !projectionIsCurrent.value) return;
    applyTimelineResponse(response);
  } else {
    applyTimelineResponse(response);
    if (!source.reloadWorkspace || await refreshTaskSurfaces()) return;
  }
  showNotice("转换已保存，但页面刷新失败，请手动刷新", "warning");
}

const todoTimelineTaskIds = computed(() => new Set(workspace.value.todoTaskIds));
const todoTimelineSourceTasks = computed(() => (
  hasTodoTimeline.value && projectionIsCurrent.value
    ? workspace.value.tasks.filter((task) => task.isTask !== false
      && (!isPersonalWork.value || (todoTimelineTaskIds.value.has(task.id)
        && (workspace.value.personalMasterTree || taskBelongsToPersonalWork(task, personalWorkOwnerId.value)))))
    : []
));
const personalCollectionTasks = computed(() => {
  const departments = new Map(allDepartments.value.map((department) => [String(department.id), department.name]));
  return workspace.value.tasks.filter((task) => task.isTask !== false
    && !task.isDeleted && !task.isProjectionContext && !task.detailsRedacted && task.canViewDetails !== false
    && (task.sourceViewKey !== "memo" || workspace.value.personalUnifiedTree)).map((task) => ({ ...task,
      sourceDepartmentName: departments.get(String(task.sourceDepartmentId || task.originDepartmentId)) || task.originDepartmentName }));
});
const todoTimelineProjection = computed(() => buildTaskTodoTimelineProjection(
  todoFullTreeSelected.value ? personalCollectionTasks.value : todoTimelineSourceTasks.value,
  workflowDate.value,
  todoTimelineOptions(),
));
const todoUnfinishedCounts = computed(() => personalTaskUnfinishedCounts(
  personalCollectionTasks.value,
  workflowDate.value,
  { versions: workspace.value.personalCollectionVersions, currentUserId: personalWorkOwnerId.value,
    masterTree: true, separateMemo: true,
    legacyMemo: !workspace.value.personalUnifiedTree && Boolean(workspace.value.memoViewId),
    categories: workspace.value.todoCategories, assignments: workspace.value.todoTaskCategories },
));
const dailyWorkActive = computed(() => isPersonalWork.value && !todoFullTreeSelected.value);
const taskPool = ref({ items: [], version: 0 });
const departmentWork = ref({});
const departmentPoolSelection = ref(""), departmentPoolOpen = ref(true);
const departmentDispatchSelection = ref(""), departmentDispatchOpen = ref(false);
const departmentDispatchTriggerRef = ref(null);
const personalDispatchOpen = ref(false), personalDispatchRequested = ref(false);
const personalDispatchTriggerRef = ref(null);
const personalDispatchAvailable = computed(() => isPersonalWork.value && contentTab.value === "mindmap"
  && projectionIsCurrent.value);
function openPersonalDispatch() {
  if (!continueAfterTaskProcessClose(openPersonalDispatch)) return;
  personalDispatchRequested.value = true;
  personalDispatchOpen.value = true;
}
watch([personalDispatchAvailable, personalWorkOwnerId, () => sessionContextKey()], () => {
  personalDispatchOpen.value = false;
  personalDispatchRequested.value = false;
});
const departmentPoolOptions = computed(() => {
  if (activeView.value !== "department" || !workspace.value.departmentWork || contentTab.value !== "mindmap" || !projectionIsCurrent.value) return [];
  const external = workspace.value.departmentDisplayIds?.[authorizedExternalDepartmentId.value] || authorizedExternalDepartmentId.value;
  return orderApplicationDepartmentItems(workspace.value.departmentRoots.filter(row => (!row.hidden || row.id === external)
    && (row.permissionLevel || row.canCreateTask || row.canCreateCategory)), workspace.value.departments);
});
function availableDepartment(selected) {
  return departmentPoolOptions.value.find(row => row.id === selected)?.id || departmentPoolOptions.value[0]?.id || "";
}
const poolDepartmentId = computed(() => availableDepartment(departmentPoolSelection.value));
const dispatchDepartmentId = computed(() => availableDepartment(departmentDispatchSelection.value));
const dispatchGroups = computed(() => departmentCollaborationBranches(
  departmentWork.value[dispatchDepartmentId.value] || { departmentId: dispatchDepartmentId.value }, workflowDate.value));
function focusDepartmentPool(node) {
  if (activeView.value !== "department" || !node) return;
  const raw = String(node.treeDepartmentId || "");
  const id = workspace.value.departmentDisplayIds?.[raw] || raw;
  if (departmentPoolOptions.value.some(row => row.id === id)) departmentPoolSelection.value = id;
}
function openDepartmentDispatch(departmentId) {
  if (!continueAfterTaskProcessClose(() => openDepartmentDispatch(departmentId))) return;
  departmentDispatchSelection.value = availableDepartment(departmentId);
  departmentDispatchOpen.value = Boolean(departmentDispatchSelection.value);
}
const departmentEntry = computed(() => activeView.value === "department" && contentTab.value === "mindmap"
  ? sessionContextKey() + ":" + activeProjectionKey() : "");
let autoOpenedDepartmentEntry = "";
watch([departmentEntry, () => departmentPoolOptions.value.length], ([key, count]) => {
  if (!key) {
    autoOpenedDepartmentEntry = ""; departmentDispatchOpen.value = false; departmentPoolSelection.value = "";
  } else if (key !== autoOpenedDepartmentEntry && count) {
    autoOpenedDepartmentEntry = key;
    openDepartmentDispatch(departmentPoolOptions.value[0].id);
  }
}, { immediate: true });
async function actOnDispatch(task, progress = false) {
  if (progress && !continueAfterTaskProcessClose(() => actOnDispatch(task, progress))) return;
  if (progress && (treeInteractionBusy.value || reminderSaving.value || nodeDetailEditDirty.value
    || !task.needsResponse || !task.canRespond)) return;
  if (progress && !departmentProcessEditor.reserve()) return;
  const context = captureSettingsContext(), projection = activeProjectionKey();
  departmentDispatchOpen.value = false;
  personalDispatchOpen.value = false;
  await nextTick();
  if (!context() || projection !== activeProjectionKey()) {
    if (progress) departmentProcessEditor.release();
    return;
  }
  if (progress) {
    departmentReminderTarget.value = { taskId: String(task.taskId), context: { ...task.reminderContext },
      departmentGroupId: task.departmentReminderGroupId,
      sessionKey: sessionContextKey(), projection,
      item: { task: { ...task, id: task.taskId, content: task.content || task.title },
        remainingDays: task.checkpointRemainingDays, requiresProgress: task.progressRequired === true } };
    departmentReminderError.value = ""; departmentReminderBlocked.value = false;
  }
  else await openTaskDetailFromReminder({ ...task, id: task.taskId });
}
async function actOnDispatchCardTask(payload = {}) {
  if (treeInteractionBusy.value || reminderSaving.value || nodeDetailEditDirty.value) return;
  const nodeId = cardWorkflowNodeIdFromPayload(payload);
  const fromPersonal = personalDispatchOpen.value && personalDispatchAvailable.value;
  const fromDepartment = departmentDispatchOpen.value && nodeId.split(":")[1] === dispatchDepartmentId.value;
  if (!(fromPersonal && nodeId.startsWith("personal-progress:"))
    && !(fromDepartment && /^(department-work:|department-progress:)/.test(nodeId))) return;
  const task = resolveCardWorkflowTask(nodeId);
  // Re-read permissions from the current authorized projection, never from the
  // event payload. Checkpoint registration retains its dedicated receipt flow.
  if (payload.action === "progress" || !taskCardActions(task).some(item => item.action === (payload.action || "completed"))) return;
  const context = captureSettingsContext(), projection = activeProjectionKey();
  const trigger = fromPersonal ? personalDispatchTriggerRef.value : departmentDispatchTriggerRef.value;
  departmentDispatchOpen.value = false;
  personalDispatchOpen.value = false;
  // Native modal dialogs otherwise keep the new workflow dialog inert behind
  // their top layer. Unmount/close before opening its replacement.
  await nextTick();
  if (!context() || projection !== activeProjectionKey()) return;
  await openTaskCompletionFromCard({ ...payload, nodeId, trigger });
}
function closeDepartmentReminder() {
  if (departmentReminderSaving.value) return;
  departmentReminderTarget.value = null;
  departmentReminderDirty.value = departmentReminderBlocked.value = false;
  departmentReminderError.value = "";
  departmentProcessEditor.release();
}
function currentDepartmentReminderRow(target) {
  return departmentWork.value[target.departmentGroupId]?.items.find(row =>
    String(row.task.id) === target.taskId && ["incoming", "dept_incoming"].includes(row.relationship)
      && String(row.task.assigneeDepartmentId || target.context.departmentId) === target.context.departmentId
      && (row.needsResponse ?? (row.progressRequired && !row.progressRecorded))
      && (row.canRespond ?? row.task.availableProcessActions?.includes("progress")));
}
function departmentReminderIsCurrent(target) {
  return !disposed && props.sessionReady && target === departmentReminderTarget.value
    && target.sessionKey === sessionContextKey() && target.projection === activeProjectionKey();
}
watch(() => [workflowDate.value, departmentWork.value, props.sessionReady, sessionContextKey(), activeProjectionKey()], () => {
  const target = departmentReminderTarget.value;
  if (!target || departmentReminderSaving.value) return;
  if (!departmentReminderIsCurrent(target)) { closeDepartmentReminder(); return; }
  if (target.context.date !== workflowDate.value || !currentDepartmentReminderRow(target)) {
    departmentReminderBlocked.value = true;
    departmentReminderError.value = "该提醒已变化或无法登记，请关闭后重新读取。";
  }
});
async function submitDepartmentReminder({ content }) {
  const target = departmentReminderTarget.value;
  if (!target || departmentReminderSaving.value || departmentReminderBlocked.value || !departmentReminderIsCurrent(target)) return;
  const currentSession = captureSettingsContext();
  const writer = Symbol("department-reminder-response");
  departmentReminderWriteOwner = writer;
  departmentReminderSaving.value = true;
  departmentReminderError.value = "";
  try {
    if (!await taskSaveQueue.whenIdle()) throw new Error("前面的修改保存失败，请处理后重新登记");
    if (!departmentReminderIsCurrent(target)) return;
    const row = currentDepartmentReminderRow(target);
    if (!row || target.context.date !== workflowDate.value) {
      departmentReminderBlocked.value = true;
      throw new Error("该提醒已变化或无法登记，请关闭后重新读取。");
    }
    if (taskSaveQueue.isExternalBusy()) throw new Error("另一项修改正在保存，请稍后重新登记");
    taskSaveQueue.setExternalBusy(writer, true);
    const text = String(content || "").trim();
    const paragraph = document.createElement("p");
    paragraph.textContent = text;
    const contentHtml = text ? `<p>${paragraph.innerHTML.replace(/\n/g, "<br>")}</p>` : "";
    const response = responseEnvelope(await baseTaskApi.createTaskProcessRecord(target.taskId, {
      action: "progress", contentHtml, expectedWorkflowStage: row.task.workflowStage,
      reminderContext: target.context,
    }, { ...currentWriteContext(), version: row.task.version }));
    if (!departmentReminderIsCurrent(target)) return;
    mergeResponseContext(response);
    departmentReminderTarget.value = null;
    departmentProcessEditor.release();
    departmentReminderDirty.value = false;
    refreshTaskProcessRecords();
    await loadDepartmentWork();
    if (currentSession() && target.projection === activeProjectionKey()) void loadWorkspace({ silent: true });
  } catch (reason) {
    if (!departmentReminderIsCurrent(target)) return;
    departmentReminderError.value = reason?.message || "登记失败，请重试";
    if ([401, 403, 404, 409].includes(Number(reason?.status))) {
      departmentReminderBlocked.value = true;
      void loadDepartmentWork();
    }
  } finally {
    taskSaveQueue.setExternalBusy(writer, false);
    if (departmentReminderWriteOwner === writer) {
      departmentReminderWriteOwner = null;
      departmentReminderSaving.value = false;
    }
  }
}
async function actOnPersonalReminder(action, target) {
  if (action?.action !== "dismiss" && !continueAfterTaskProcessClose(() => actOnPersonalReminder(action, target))) return;
  if (nodeDetailEditDirty.value || reminderSaving.value) return;
  if (action?.action === "dismiss") {
    dailyRemindersRef.value?.act(action, target);
    return;
  }
  if (personalDispatchOpen.value) {
    personalDispatchOpen.value = false;
    await nextTick();
    target = personalDispatchTriggerRef.value || target;
  }
  dailyRemindersRef.value?.act(action, target);
}
const departmentWorkLoading = ref(false);
const departmentWorkError = ref("");
const dailyCollaborationVisible = computed(() => personalDispatchAvailable.value && personalDispatchRequested.value);
const dailyCollaboration = computed(() => dailyCollaborationBranches({ tasks: workspace.value.tasks,
  getReadState: task => viewingOtherPersonalWork.value ? task.processReadState : taskProcessReads.get(task),
  reminders: dailyReminderState.value.items, dailyBoard: dailyReminderState.value.dailyBoard, userId: personalWorkOwnerId.value,
  today: workflowDate.value, readOnly: viewingOtherPersonalWork.value }));
const personalProgress = computed(() => personalProgressGroups({ tasks: workspace.value.tasks,
  reminders: dailyReminderState.value.items, userId: personalWorkOwnerId.value,
  today: workflowDate.value, readOnly: viewingOtherPersonalWork.value }));
const personalProgressCardGroups = computed(() => {
  const current = new Map(workspace.value.tasks.map(task => [String(task.id), task]));
  for (const { task } of dailyReminderState.value.items) {
    if (task && (!current.has(String(task.id)) || Number(task.version) >= Number(current.get(String(task.id)).version))) {
      current.set(String(task.id), task);
    }
  }
  return personalProgress.value.map(group => ({ ...group, children: group.children.map(node => ({ ...node,
    availableProcessActions: (current.get(String(node.taskId))?.availableProcessActions || []).filter(action => action !== "progress"),
  })) }));
});
const archiveAccessReady = computed(() => todoArchiveSelected.value && props.sessionReady && projectionIsCurrent.value);
const manualArchive = useTaskManualArchive({ api: baseTaskApi, owner: () => personalWorkOwnerId.value,
  identity: () => sessionContextKey(), canRead: () => archiveAccessReady.value,
  readOnly: () => viewingOtherPersonalWork.value || !archiveAccessReady.value, queue: taskSaveQueue });
const archiveTree = manualArchive.tree;
const archiveLoading = manualArchive.loading;
const archiveError = manualArchive.error;
watch(() => [archiveAccessReady.value, personalWorkOwnerId.value, sessionContextKey(),
  workspace.value.revision, workspace.value.orgRevision, workflowDate.value], () => {
  if (archiveAccessReady.value) void manualArchive.load({ force: true });
}, { immediate: true });
watch([archiveAccessReady, manualArchive.loaded], ([ready, loaded]) => {
  if (ready && loaded) initializeProjectionCollapse();
});
const todoTimelineTaskPlacements = computed(() => {
  // Date occurrences share the same reactive task. Read its fields once per
  // projection, then copy the plain snapshot when adding each position.
  const taskSnapshots = new Map();
  const owner = personalWorkOwnerId.value;
  const editable = !viewingOtherPersonalWork.value;
  const dailyArrangements = workspace.value.personalDailyArrangements === true;
  const canMoveIncoming = editable && workspace.value.dailyIncomingReferences === true;
  const masterTree = workspace.value.personalMasterTree;
  const taskIds = todoTimelineTaskIds.value;
  return todoTimelineProjection.value.taskInstances.map((entry) => {
    if (!taskSnapshots.has(entry.task)) {
      const task = { ...entry.task };
      const movable = editable && (taskBelongsToPersonalWork(task, owner) || (masterTree && taskIds.has(task.id)));
      taskSnapshots.set(entry.task, { task, movable });
    }
    const { task, movable } = taskSnapshots.get(entry.task);
    const nodeId = `todo-timeline:${entry.monthKey}:${entry.effectiveDate}:${entry.instanceId || entry.id}`;
    return {
      ...task,
      id: entry.id,
      taskId: entry.id,
      nodeId,
      parentNodeId: "",
      parentId: "",
      categoryId: "",
      categoryName: entry.categoryName,
      todoTimelineCategoryId: entry.categoryId,
      timelineParentTaskId: entry.parentTaskId,
      timelineParentDay: entry.inDay === true,
      timelineOtherReference: entry.otherReference === true,
      timelineOtherProjectionRootId: entry.otherProjectionRootId || "",
      timelineIncomingEntry: entry.incomingEntry === true,
      timelineDailyIncoming: entry.dailyIncomingEntry === true,
      timelineOutgoingEntry: entry.outgoingEntry === true,
      personalCollectionSeed: entry.personalCollectionSeed,
      timelineSortOrder: entry.sortOrder,
      timelineNodeId: entry.timelineNodeId || "",
      timelineLegacyMemoNodeId: entry.legacyMemoNodeId || "",
      timelineLocationCount: entry.timelineLocationCount,
      isOriginal: entry.isOriginal,
      isReference: entry.isReference,
      canDeleteTask: entry.isOriginal === true && task.canDeleteTask === true,
      treeScope: "",
      treeDepartmentId: "",
      treeUserId: "",
      treeViewId: "",
      projectionRootId: TODO_TIMELINE_ROOT_ID,
      workflowState: entry.workflowState,
      timelineProjection: true,
      timelineDate: entry.effectiveDate,
      timelineMonthKey: entry.monthKey,
      timelineDailyArrangements: dailyArrangements,
      timelineRolledForward: entry.rolledForward,
      timelineUndated: entry.undated,
      // 时间图中的任务是同一任务在“当天分类”下的投影。它可以在当天
      // 的标签之间整理，但不能借此移动真实脑图中的任务节点。
      timelineMoveEnabled: entry.dailyIncomingEntry ? canMoveIncoming : movable,
      legacyNode: true,
      canMove: false,
      canMoveNode: false,
      canRemoveNode: false,
      canCreateNode: false,
      ...documentPositionCapabilities(entry.timelineNodeId),
    };
  });
});
const todoTimelineMonths = computed(() => todoTimelineProjection.value.years.flatMap((year) => year.months));
const todoTimelineMonthOptions = computed(() => todoTimelineMonths.value.map((month) => ({
  value: month.key, label: `${month.year}年${month.month}月`,
  choiceLabel: `${month.month}月`,
  groupKey: String(month.year), groupLabel: `${month.year}年`,
})));
const activeTodoTimelineMonth = computed(() => (
  todoTimelineMonths.value.some((month) => month.key === todoTimelineMonth.value)
    ? todoTimelineMonth.value : workflowDate.value.slice(0, 7)
));
const activeTodoTimelineWeeks = computed(() => (
  todoTimelineMonths.value.find((month) => month.key === activeTodoTimelineMonth.value)?.weeks || []
));
const activeTodoTimelineWeek = computed(() => (
  activeTodoTimelineWeeks.value.find((week) => week.key === todoTimelineWeek.value)
  || activeTodoTimelineWeeks.value.find((week) => week.days.some((day) => day.date === workflowDate.value))
  || activeTodoTimelineWeeks.value[0]
));
const todoTimelineWeekOptions = computed(() => activeTodoTimelineWeeks.value.map((week) => ({
  value: week.key, label: week.label,
  suffixLabel: week.rangeLabel,
})));
const activeTodoTimelineDay = computed(() => selectedTodoTimelineDay(
  activeTodoTimelineWeek.value?.days || [],
  { date: todoTimelineDay.value, monthKey: activeTodoTimelineMonth.value,
    collapsedIds: collapsedTaskIds.value, today: workflowDate.value },
));
const activeTodoCalendarStart = computed(() => todoCalendarStart.value
  || calendarMonthStart(activeTodoTimelineMonth.value));

function planCoversDay(plan, day) {
  return !plan || plan.history || plan.ranges.some(([start, end]) => day >= start && day <= end);
}

function planCoversWeek(plan, day) {
  const start = calendarWeekStart(day);
  return planCoversDay(plan, start) && planCoversDay(plan, shiftCalendarDate(start, 6));
}

function planCoversCalendar(plan, start) {
  return !plan || plan.history || plan.ranges.some(([low, high]) =>
    start >= low && shiftCalendarDate(start, CALENDAR_DAY_COUNT - 1) <= high);
}

function personalPlanResponseMatchesCalendar(value, request) {
  if (request.params?.view !== "personal_work" || !value.personalPlan || value.personalPlan.history) return true;
  return planCoversCalendar(value.personalPlan, activeTodoCalendarStart.value);
}

async function ensurePersonalPlan({ date, collection = false, calendarStart, forceCalendar = false } = {}) {
  const plan = workspace.value.personalPlan;
  if (!plan) return true;
  const start = calendarStart || activeTodoCalendarStart.value;
  if ((!collection || plan.collection) && (!date || planCoversWeek(plan, date))
    && (!forceCalendar || planCoversCalendar(plan, start))) return true;
  const mode = collection ? "collection"
    : normalizedMindMapSearchTokens.value.length ? "location" : "calendar";
  return loadWorkspace({ plan: { personalPlan: mode, calendarStart: start,
    ...(date ? { planDay: date } : {}) } });
}

// The calendar moves immediately. A settled browse reads one window and keeps
// the selected week available even when it sits outside that window.
watch([activeTodoCalendarStart, () => workspace.value.personalPlan, projectionIsCurrent], ([start, plan, current], _, onCleanup) => {
  if (!current || !plan || planCoversCalendar(plan, start)) return;
  const key = activeProjectionKey();
  const timer = window.setTimeout(async () => {
    if (pendingWorkspaceRead) await pendingWorkspaceRead.promise.catch(() => false);
    const isCurrentCalendar = () => !disposed && projectionIsCurrent.value
      && activeProjectionKey() === key && activeTodoCalendarStart.value === start;
    if (isCurrentCalendar() && !planCoversCalendar(workspace.value.personalPlan, start)) {
      await loadWorkspace({ silent: true, beforeApply: isCurrentCalendar });
    }
  }, 140);
  onCleanup(() => window.clearTimeout(timer));
});

watch([() => normalizedMindMapSearchTokens.value.length > 0,
  () => workspace.value.personalPlanSupported], ([searching, supported]) => {
  if (activeView.value !== "personal" || !supported) return;
  const mode = searching ? "location"
    : todoAllSelected.value || todoMemoSelected.value ? "collection" : "calendar";
  if (workspace.value.personalPlan?.mode === mode) return;
  void loadWorkspace({ silent: true, plan: { personalPlan: mode,
    calendarStart: activeTodoCalendarStart.value, planDay: todoTimelineDay.value || workflowDate.value } });
});

const todoCalendarDays = computed(() => {
  if (!hasTodoTimeline.value) return [];
  const start = activeTodoCalendarStart.value;
  // Count only the six browsed weeks with the same projection as the task tree.
  // Browsing never invalidates the selected day's projection or layout.
  const calendar = buildTaskTodoTimelineProjection(todoTimelineSourceTasks.value, workflowDate.value, {
    ...todoTimelineOptions(), versions: workspace.value.todoTimelineVersions,
    dailyArrangements: workspace.value.personalDailyArrangements === true,
    collectionMode: "", fullTree: false, includeIncoming: false,
    activeMonth: "", calendarRange: { start, end: shiftCalendarDate(start, CALENDAR_DAY_COUNT - 1) },
  });
  const counts = new Map(calendar.years.flatMap((year) => year.months.flatMap((month) =>
    month.weeks.flatMap((week) => week.days.map((day) => [day.date, day.taskCount])))));
  return calendarDays(start).map((date) => ({ date,
    id: `todo-timeline:day:${date.slice(0, 7)}:${date}`,
    label: `${Number(date.slice(5, 7))}月${Number(date.slice(8))}日`,
    current: date === workflowDate.value,
    taskCount: planCoversDay(workspace.value.personalPlan, date) ? counts.get(date) || 0 : null,
  }));
});
const viewTasks = computed(() => (
  projectionIsCurrent.value
    ? activeView.value === TODO_TIMELINE_VIEW
      ? todoTimelineTaskPlacements.value
      : isPersonalWork.value
        ? [
          ...projectTasksForView(taskNodeEntries.value.filter((node) => node.projectionRootId !== OTHERS_ROOT_ID), "personal"),
          ...projectTasksForView(taskNodeEntries.value.filter((node) => node.projectionRootId === OTHERS_ROOT_ID), "others"),
          ...todoTimelineTaskPlacements.value,
        ]
        : projectTasksForView(taskNodeEntries.value, isCustomView(activeView.value) ? "personal" : activeView.value)
    : []
));
const visibleTasks = viewTasks;
const timelineOccurrenceByTaskId = computed(() => {
  const placements = new Map();
  if (!projectionIsCurrent.value) return placements;
  visibleTasks.value.forEach((placement) => {
    const taskId = String(placement.taskId || "");
    if (
      !taskId
      || placements.has(taskId)
      || !tasksById.value.has(taskId)
      || placement.isProjectionContext
      || placement.detailsRedacted
      || placement.canViewDetails === false
    ) return;
    placements.set(taskId, placement);
  });
  return placements;
});
const boardCalendar = computed(() => projectionIsCurrent.value && isPersonalWork.value
  ? canvasTreeRoot.value.children.find((node) => node.timelineCalendar) : null);
const timelineTasks = computed(() => personalBoardTasks(boardCalendar.value,
  todoFullTreeSelected.value ? boardTaskGroup.value : ""));
const boardCreateTarget = computed(() => {
  if (!boardCalendar.value || viewingOtherPersonalWork.value || loading.value || todoIncomingSelected.value
    || todoArchiveSelected.value || todoWeekSelected.value) return null;
  const root = boardCalendar.value.children[0];
  if (todoAllSelected.value) return root?.canCreateTask ? root : null;
  if (todoMemoSelected.value) return root?.canCreateTask ? root : null;
  return root?.timelineDate >= workflowDate.value ? root : null;
});
const projectedCategories = computed(() => (
  activeView.value === TODO_TIMELINE_VIEW
    ? []
    : isPersonalWork.value
      ? [
        ...projectCategoriesForView(workspace.value.categories.filter((node) => node.projectionRootId !== OTHERS_ROOT_ID), visibleTasks.value, "personal"),
        ...projectCategoriesForView(workspace.value.categories.filter((node) => node.projectionRootId === OTHERS_ROOT_ID), visibleTasks.value, "others"),
      ]
      : projectCategoriesForView(
      projectionIsCurrent.value ? workspace.value.categories : [],
      visibleTasks.value,
      isCustomView(activeView.value) ? "personal" : activeView.value,
    )
));
const projectedCategoryRows = computed(() => flattenCategoryRows(projectedCategories.value));
const projectedTaskByNodeId = computed(() => new Map(
  visibleTasks.value.map((task) => [task.nodeId, task]),
));
function resolveCardWorkflowTask(nodeId) {
  if (nodeId.startsWith("personal-progress:")) {
    if (!personalDispatchAvailable.value || viewingOtherPersonalWork.value) return null;
    const node = personalProgressCardGroups.value.flatMap(group => group.children).find(task => task.id === nodeId);
    return node && !taskSaveQueue.isUnavailable(String(node.taskId)) ? { ...node, id: node.taskId } : null;
  }
  if (nodeId.startsWith("department-work:") || nodeId.startsWith("department-progress:")) {
    if (activeView.value !== "department" || contentTab.value !== "mindmap" || !projectionIsCurrent.value) return null;
    const id = nodeId.split(":")[1];
    if (!departmentPoolOptions.value.some(department => department.id === id)) return null;
    const data = departmentWork.value[id];
    const node = data && departmentCollaborationBranches(data, workflowDate.value).flatMap(group => [...group.children, ...(group.progressHistory || [])])
      .find(task => task.id === nodeId);
    return node && !taskSaveQueue.isUnavailable(String(node.taskId)) ? { ...node, id: node.taskId } : null;
  }
  if (nodeId.startsWith("department-pool:")) {
    const [, departmentId, taskId] = nodeId.split(":");
    return departmentWork.value[departmentId]?.pool.items.find(item => String(item.task.id) === taskId)?.task || null;
  }
  if (nodeId.startsWith("daily-work:")) {
    if (!dailyCollaborationVisible.value || viewingOtherPersonalWork.value) return null;
    const node = dailyCollaboration.value.flatMap(group => group.children).find(task => task.id === nodeId);
    return node ? { ...node, id: node.taskId } : null;
  }
  if (nodeId.startsWith("task-pool:")) {
    if (!taskPoolVisible.value || !workspace.value.taskPool || viewingOtherPersonalWork.value) return null;
    const taskId = nodeId.slice("task-pool:".length);
    return taskPool.value.items.find((item) => String(item.task.id) === taskId)?.task || null;
  }
  return projectedTaskByNodeId.value.get(nodeId) || null;
}
const cardWorkflowTask = computed(() => {
  const current = resolveCardWorkflowTask(cardWorkflowNodeId.value);
  if (current) return current;
  const snapshot = cardWorkflowSnapshot.value;
  if (!cardWorkflowNodeId.value || !snapshot || snapshot.sessionKey !== sessionContextKey()
    || snapshot.projectionKey !== activeProjectionKey()
    || taskSaveQueue.isUnavailable(String(snapshot.task.taskId || snapshot.task.id))) return null;
  // Polling may remove a pool entry after another person accepts or reassigns
  // it. Keep only the open dialog's draft; the missing source cannot authorize
  // a write, restore a pool card, or expose a task in the main projection.
  return { ...snapshot.task, availableProcessActions: [] };
});
const workflowSavingTaskId = computed(() => String(
  (cardWorkflowActionSaving.value || cardWorkflowActionWaiting.value) ? cardWorkflowTask.value?.taskId || cardWorkflowTask.value?.id || ""
    : (detailWorkflowActionSaving.value || detailWorkflowActionWaiting.value) ? selectedTaskId.value : "",
));
const projectedTaskById = computed(() => {
  const result = new Map();
  visibleTasks.value.forEach((task) => {
    if (!result.has(task.taskId)) result.set(task.taskId, task);
  });
  const selected = projectedTaskByNodeId.value.get(selectedTaskNodeId.value);
  if (selected) result.set(selected.taskId, selected);
  return result;
});
const projectedCategoryById = computed(() => new Map(
  projectedCategoryRows.value.map((category) => [category.id, category]),
));

const visibleTaskIds = computed(() => new Set(visibleTasks.value.map((task) => task.nodeId)));


const selectedTask = computed(() => {
  if (taskLocationNavigationSnapshot.value) {
    const selected = taskLocationNavigationSnapshot.value;
    if (selected.archiveReference && taskDetailRecord.value?.id === selected.id) {
      return taskWithoutTreePlacement({ ...selected, ...taskDetailRecord.value,
        isReference: true, isOriginal: false, canDeleteTask: false });
    }
    return selected;
  }
  const placement = projectedTaskByNodeId.value.get(selectedTaskNodeId.value);
  if (placement) return placement;
  if (contentTab.value !== "collection") return null;
  const task = collectionTasksById.value.get(selectedTaskId.value);
  return task ? taskWithoutTreePlacement(task) : null;
});
const selectedCategory = computed(() => projectedCategoryById.value.get(selectedCategoryId.value) || null);
const selectedTaskDetail = computed(() => {
  const selected = selectedTask.value;
  if (!selected) return null;
  const taskId = String(selected.taskId || selected.id || "");
  if (taskDetailRecord.value?.id !== taskId) return { ...selected, taskId };
  const detail = {
    ...selected,
    ...taskDetailRecord.value,
    canDeleteTask: selected.canDeleteTask === true,
    isReference: selected.isReference === true,
    isOriginal: selected.isOriginal === true,
    id: selected.id,
    taskId,
    nodeId: selected.nodeId || "",
    parentNodeId: selected.parentNodeId || "",
    parentId: selected.parentNodeId || selected.parentId || "",
    categoryId: selected.categoryId || "",
    categoryName: selected.categoryName || "",
    treeScope: selected.treeScope || "",
    treeDepartmentId: selected.treeDepartmentId || "",
    treeUserId: selected.treeUserId || "",
    projectionRootId: selected.projectionRootId || "",
    nodeVersion: selected.nodeVersion,
  };
  return viewingOtherPersonalWork.value ? { ...detail, canEdit: false, canEditTask: false,
    canDelete: false, canDeleteTask: false, canProcessTask: false,
    availableProcessActions: [], canEditCompletionConfirmation: false, canTransferTask: false } : detail;
});
const selectedTaskCanTransfer = computed(() => {
  const task = selectedTaskDetail.value;
  const taskId = String(task?.taskId || task?.id || "");
  return Boolean(
    taskId
    && taskDetailRecord.value?.id === taskId
    && !taskDetailLoading.value
    && !taskDetailError.value
    && !task.isProjectionContext
    && !task.detailsRedacted
    && canTransferTaskFromCard(task)
  );
});
const taskTransferTask = computed(() => {
  const context = taskTransferCardContext.value;
  if (!context) return selectedTaskDetail.value;
  const current = context.sessionKey === sessionContextKey() && context.projectionKey === activeProjectionKey()
    ? resolveCardWorkflowTask(context.nodeId) : null;
  return current || { ...context.task, canEdit: false, canEditTask: false, canTransferTask: false, availableProcessActions: [] };
});
const taskTransferCanSubmit = computed(() => taskTransferCardContext.value
  ? canTransferTaskFromCard(taskTransferTask.value) : selectedTaskCanTransfer.value);

const selectedTaskFollow = computed(() => selectedTaskDetail.value
  ? taskFollows.get(sessionContextKey(), selectedTaskDetail.value)
  : { followed: false, pending: false });

async function toggleSelectedTaskFollow() {
  const task = selectedTaskDetail.value;
  if (viewingOtherPersonalWork.value || !task || task.isTask === false || task.canViewDetails === false || task.detailsRedacted) return;
  const context = sessionContextKey();
  try {
    await taskFollows.toggle(context, task);
  } catch (error) {
    if (!disposed && context === sessionContextKey()) showNotice(error?.message || "关注状态保存失败，请重试");
    return;
  }
  try {
    if (!disposed && context === sessionContextKey()) {
      const followRead = taskFollows.beginRead();
      const response = await taskApi.getTask(task.taskId || task.id);
      if (!disposed && context === sessionContextKey()) {
        const updated = normalizeTask(responseItem(response));
        taskFollows.observe(context, updated, followRead);
        taskProcessReads.observe(updated.id, updated.processReadState, updated.version, true);
      }
    }
  } catch (error) {
    if (!disposed && context === sessionContextKey()) showNotice("关注设置已保存，未读状态暂未刷新，请稍后重试", "error");
  }
}
const selectedTaskCanDirectTerminate = computed(() => {
  const task = selectedTaskDetail.value;
  return taskAllowedProcessActions(task).some((action) => (
    ["aborted_by_creator", "abort_approved", "abort_rejected"].includes(action)
  )) === true;
});
const selectedTaskCanRequestTerminate = computed(() => {
  const task = selectedTaskDetail.value;
  return !selectedTaskCanDirectTerminate.value
    && taskAllowedProcessActions(task).includes("abort_requested");
});
const selectedTaskDetailHtml = computed(() => sanitizeRichHtml(selectedTaskDetail.value?.detailHtml || ""));
const selectedTaskCanEditCompletionConfirmation = computed(() => (
  selectedTaskDetail.value?.canEditCompletionConfirmation === true
  && !(
    selectedTaskDetail.value?.workflowStage === "pending_confirmation"
    && selectedTaskDetail.value?.pendingAction === "complete"
  )
));
const detailTaskCanEdit = computed(() => Boolean(
  nodeDetailOpen.value && !taskDetailLoading.value && !taskDetailError.value
  && taskDetailRecord.value?.id === selectedTaskId.value
  && selectedTaskDetail.value?.canEditTask === true
  && selectedTaskDetail.value?.canEdit !== false
  && !selectedTaskDetail.value?.isProjectionContext
  && !selectedTaskDetail.value?.detailsRedacted
  && !viewingOtherPersonalWork.value
));

const detailNodeBusy = computed(() => Boolean(
  saving.value || undoBusy.value || taskDetailLoading.value || taskDetailError.value
  || (taskSaveState.value.error && !nodeDetailEditing.value) || workflowActionOpen.value || workflowActionSaving.value
  || workflowActionWaiting.value || taskTransferOpen.value || taskTransferSaving.value
));
const detailTaskLayoutNode = computed(() => {
  const task = selectedTaskDetail.value;
  if (!task) return null;
  const editing = nodeDetailEditing.value;
  const draft = editing ? editorDraft.value : task;
  const assignment = taskInlineAssignment(draft);
  const owner = editing && assignment.type === "employee"
    ? allEmployees.value.find(person => person.id === assignment.id)?.name || assignment.label
    : assignment.label;
  const taskId = String(task.taskId || task.id || "");
  const nodeId = `task-detail:${taskId}`;
  const completedRecord = !task.timelineEndDate && taskProcessRecordsState.value.taskId === taskId
    ? taskProcessRecordsState.value.records.find(record => (record.toStage || record.to_stage) === "completed"
      || record.action === "completed") : null;
  return {
    id: nodeId, x: 0, y: 0, width: 0, height: 0, childCount: 0, expanded: false,
    source: {
      ...task, kind: "task", id: nodeId, sourceId: nodeId, entityId: taskId, taskId,
      virtual: false, title: editing && detailNodeTitleEditing.value ? detailNodeTitleBaseline.value : draft.content || "",
      person: owner || "待分配", owner: owner || "待分配", ownerType: assignment.type,
      assigneeUserId: assignment.type === "employee" ? assignment.id : "",
      assigneeUserIds: assignment.type === "employee" ? [assignment.id] : [],
      assigneeDepartmentId: assignment.type === "department" ? assignment.id : "",
      assigneeDepartmentName: assignment.type === "department" ? assignment.label : "",
      startDate: draft.startDate || "", estimatedCompletionDate: draft.estimatedCompletionDate || "",
      planningHorizon: draft.planningHorizon || "short",
      completionConfirmationRequired: draft.completionConfirmationRequired === true,
      canEdit: task.canEdit !== false && task.canEditTask === true && !viewingOtherPersonalWork.value,
      timelineEndDate: task.timelineEndDate || completedRecord?.createdAt || completedRecord?.created_at || "",
      cardActionsSuppressed: detailTaskDraftDirty.value,
      availableProcessActions: detailTaskDraftDirty.value ? [] : taskAllowedProcessActions(task),
    },
  };
});
const detailNodeRename = computed(() => detailNodeTitleEditing.value && nodeDetailEditing.value ? {
  kind: "task", nodeId: detailTaskLayoutNode.value?.id || "", mode: "rename",
  value: editorDraft.value.content, saving: saving.value,
} : {});
const detailNodeMetaEditor = computed(() => ({
  open: nodeDetailEditing.value && detailNodeAssigneeOpen.value, field: "assignee",
  taskId: selectedTaskId.value, assignmentValue: taskAssigneeSelection.value,
  originalAssignmentValue: taskAssigneeSelection.value,
}));

async function beginDetailNodeTitleEdit() {
  if (detailNodeBusy.value) return;
  if (!nodeDetailEditing.value) await openEditTask();
  if (!nodeDetailEditing.value) return;
  detailNodeTitleBaseline.value = editorDraft.value.content;
  detailNodeTitleEditing.value = true;
  // The workbench does not need an organization request just to open a
  // detail. Load the @-mention directory when title editing actually starts.
  if (props.detailOnly) void loadDetailDirectory();
}

function focusDetailNodeTitle({ nextField = false } = {}) {
  nextTick(() => {
    const card = nodeDetailBodyRef.value?.querySelector('.is-detail-node .mind-node-task-composite');
    const target = nextField ? card?.querySelector('[data-ai-action="task.tree.task.assignee.edit"]:not(:disabled)')
      || card?.querySelector('.mind-node-details button:not(:disabled), .mind-node-details input:not(:disabled)') : card;
    (target || card)?.focus?.({ preventScroll: true });
  });
}

function finishDetailNodeTitleEdit({ reason } = {}) {
  if (saving.value) return;
  detailNodeTitleEditing.value = false;
  if (reason !== "blur") focusDetailNodeTitle({ nextField: reason === "tab" });
}

function cancelDetailNodeTitleEdit() {
  if (saving.value) return;
  editorDraft.value.content = detailNodeTitleBaseline.value;
  detailNodeTitleEditing.value = false;
  focusDetailNodeTitle();
}

async function handleDetailNodeMetaEdit(payload = {}) {
  if (detailNodeBusy.value || String(payload.entityId || "") !== selectedTaskId.value) return;
  const task = selectedTaskDetail.value;
  if (!task || task.canEditTask !== true || task.canEdit === false || viewingOtherPersonalWork.value) return;
  if (payload.field === "assignee" && (!taskPermissionsMatchMode(task) || task.canTransferTask === false)) return;
  if (payload.field === "estimatedCompletionDate" && task.canEditRequiredCompletionDate === false) return;
  if (!nodeDetailEditing.value) {
    if (payload.field === "planningHorizon") toggleTaskPlanningHorizon(task);
    else if (payload.field === "completionConfirmationRequired") toggleTaskCompletionConfirmation(task);
    return;
  }
  if (payload.field === "assignee") {
    if (props.detailOnly && payload.phase !== "commit" && payload.phase !== "cancel") {
      const taskId = selectedTaskId.value, context = sessionContextKey(props.session);
      if (!await loadDetailDirectory() || !detailTaskCanEdit.value || detailNodeBusy.value
        || selectedTaskId.value !== taskId || sessionContextKey(props.session) !== context) return;
    }
    if (payload.phase === "commit") {
      taskAssigneeSelection.value = payload.value;
      detailNodeAssigneeOpen.value = false;
    } else detailNodeAssigneeOpen.value = payload.phase !== "cancel";
  } else if (payload.phase === "commit") {
    if (["startDate", "estimatedCompletionDate"].includes(payload.field)) {
      editorDraft.value[payload.field] = inlineTaskDateValue(payload.value);
    } else if (payload.field === "planningHorizon") editorDraft.value.planningHorizon = payload.value;
    else if (payload.field === "completionConfirmationRequired" && selectedTaskCanEditCompletionConfirmation.value) {
      editorDraft.value.completionConfirmationRequired = payload.value === true;
    }
  }
}

function handleDetailNodeMention(payload = {}) {
  if (!nodeDetailEditing.value || detailNodeBusy.value || String(payload.entityId || "") !== selectedTaskId.value) return;
  if (!taskPermissionsMatchMode(selectedTaskDetail.value) || selectedTaskDetail.value?.canTransferTask === false) return;
  taskAssigneeSelection.value = payload.assignmentValue;
  editorDraft.value.content = payload.content;
}
const canOpenNodeHistory = computed(() => {
  if (!selectedTask.value) return false;
  return Boolean(
    (selectedTask.value.taskId || selectedTask.value.id)
    && !selectedTask.value.isProjectionContext
    && !selectedTask.value.detailsRedacted
  );
});

watch(
  () => [nodeDetailOpen.value, selectedTaskId.value, nodeDetailEditing.value],
  ([open, , editing]) => {
    detailNodeAssigneeOpen.value = false;
    if (!open || !editing) detailNodeTitleEditing.value = false;
  },
);

watch(
  () => [nodeDetailOpen.value, selectedTaskId.value, selectedCategoryId.value],
  ([open, taskId, categoryId], [wasOpen, previousTaskId] = []) => {
    // Cross-view location navigation temporarily clears the old placement
    // before selecting the same task at its destination. The navigation owns
    // the drawer state until that transaction succeeds or rolls back.
    if (taskLocationNavigationNodeId.value) return;
    if (!open || !taskId || categoryId) {
      if (!taskTransferCardContext.value && taskTransferOpen.value && !taskTransferSaving.value) resetTaskTransfer();
      if (open && categoryId) clearTaskDetailData();
      return;
    }
    if (!wasOpen || taskId !== previousTaskId) {
      if (!taskTransferCardContext.value && taskTransferOpen.value && !taskTransferSaving.value) resetTaskTransfer();
      nextTick(() => {
        if (nodeDetailBodyRef.value) nodeDetailBodyRef.value.scrollTop = 0;
      });
    }
    void loadTaskDetail(selectedTask.value);
  },
);

watch(
  () => [nodeDetailOpen.value, selectedTaskId.value, taskDetailRecord.value, taskDetailLoading.value,
    taskDetailError.value, detailTaskCanEdit.value, nodeDetailEditing.value, saving.value,
    workflowActionOpen.value, workflowActionSaving.value, workflowActionWaiting.value,
    taskTransferOpen.value, taskTransferSaving.value, detailNodeTitleEditing.value, detailTaskDraftDirty.value],
  () => {
    if (!detailTaskDraftDirty.value) nodeDetailSaveError.value = "";
    if (disposed || !props.sessionReady || !nodeDetailOpen.value || saving.value
      || taskDetailLoading.value || workflowActionOpen.value || workflowActionSaving.value
      || workflowActionWaiting.value || taskTransferOpen.value || taskTransferSaving.value) return;
    if (!detailTaskCanEdit.value) {
      if (nodeDetailEditing.value && nodeDetailEditKind.value === "task" && !detailTaskDraftDirty.value) {
        cancelNodeDetailEdit({ restoreFocus: false });
      }
      return;
    }
    if (detailTaskDraftDirty.value || detailNodeTitleEditing.value) return;
    if (!nodeDetailEditing.value || nodeDetailEditTarget.value.id !== selectedTaskId.value
      || Number(taskDetailRecord.value.version) > Number(nodeDetailEditTarget.value.writeContext.version || 0)) {
      initializeTaskDetailDraft(selectedTask.value);
    }
  },
);


const selectedDetailTreeNodeId = computed(() => (
  selectedCategory.value
    ? treeNodeId("category", selectedCategory.value.id)
    : selectedTask.value?.nodeId
      ? treeNodeId("task", selectedTask.value.nodeId)
      : ""
));
const selectedTreeNodeId = computed(() => {
  if (nodeRename.value.mode === "create" && nodeRename.value.nodeId) return nodeRename.value.nodeId;
  if (selectedFixedRootId.value) return selectedFixedRootId.value;
  const detailId = selectedDetailTreeNodeId.value;
  // Details use the canonical position, while canvas commands must retain the
  // exact occurrence selected in a horizon or responsible-person group.
  return selectedTreeNodeIds.value.find((id) => id.startsWith(`${detailId}:horizon-`)
    || id.startsWith(`${detailId}:external-assignee-`)) || detailId;
});
const canvasSelectedTreeNodeIds = computed(() => {
  const ids = new Set(
    (selectedTreeNodeIds.value || []).map((id) => String(id || "")).filter(Boolean),
  );
  if (selectedTreeNodeId.value) ids.add(selectedTreeNodeId.value);
  return [...ids];
});
let preserveTreeMultiSelection = false;

watch(
  selectedTreeNodeId,
  (nodeId) => {
    if (preserveTreeMultiSelection) return;
    selectedTreeNodeIds.value = nodeId ? [nodeId] : [];
  },
  { flush: "sync", immediate: true },
);

watch(
  [activeView, departmentViewId, personalViewUserId, contentTab],
  () => { selectedFixedRootId.value = ""; },
);
watch(selectedDetailTreeNodeId, (nodeId) => {
  if (nodeId) selectedFixedRootId.value = "";
  const task = selectedTask.value;
  if (contentTab.value !== "timeline" && hasTodoTimeline.value && task?.timelineProjection && task.timelineDate) {
    const monthKey = String(task.nodeId || "").match(/^todo-timeline:(\d{4}-\d{2}):/)?.[1]
      || task.timelineDate.slice(0, 7);
    todoTimelineMonth.value = monthKey;
    todoTimelineWeek.value = activeTodoTimelineWeeks.value
      .find((week) => week.days.some((day) => day.date === task.timelineDate))?.key || "";
    todoTimelineDay.value = task.timelineDate;
  }
});

function compareTreeChildren(left, right) {
  const leftOrder = Number(left?.sortOrder);
  const rightOrder = Number(right?.sortOrder);
  return (Number.isFinite(leftOrder) ? leftOrder : 0)
    - (Number.isFinite(rightOrder) ? rightOrder : 0);
}

function sortTreeChildren(node) {
  if (!Array.isArray(node?.children)) return;
  node.children.sort(compareTreeChildren);
  node.children.forEach(sortTreeChildren);
}

// The editor owns its text. The tree needs only a stable insertion position;
// typing must not rebuild every existing task and layout node.
const quickCreatePlacementDraft = computed((previous) => {
  const draft = nodeRename.value;
  if (draft.mode !== "create" || !draft.nodeId) return null;
  if (previous?.nodeId === draft.nodeId && previous.kind === draft.kind
    && previous.createContext === draft.createContext) return previous;
  return { mode: "create", nodeId: draft.nodeId, kind: draft.kind,
    createContext: draft.createContext, value: "" };
});

function quickCreateVisualNode(draft) {
  if (!draft) return null;
  const createContext = draft.createContext;
  if (draft.mode !== "create" || !draft.nodeId || !createContext) return null;
  const namespace = treeNamespace(createContext.namespace);
  const isCategory = draft.kind === "category";
  return {
    ...namespace,
    id: draft.nodeId,
    sourceId: draft.nodeId,
    entityId: "",
    kind: draft.kind,
    title: draft.value,
    note: "",
    status: isCategory ? "category" : "doing",
    treeNamespaceKey: treeNamespaceKey(namespace),
    quickCreate: true,
    quickCreatePending: draft.queued === true,
    quickCreateError: draft.error || "",
    canManage: isCategory,
    canEdit: !isCategory,
    canMove: false,
    canDelete: false,
    owner: "待分配",
    person: "",
    estimatedCompletionDate: "",
    children: [],
  };
}

function insertQuickCreateVisualNode(nodes) {
  const insert = (branch, draftNode, context) => {
    const anchorId = savedQuickCreateIds.value.get(context.queuedAnchorId) || context.anchorNodeId;
    for (let index = 0; index < branch.length; index += 1) {
      const node = branch[index];
      if ((node.sourceId || node.id) === anchorId) {
        if (context.relation === "child") {
          node.children.push(draftNode);
        }
        else branch.splice(index + 1, 0, draftNode);
        return true;
      }
      if (insert(node.children || [], draftNode, context)) return true;
    }
    return false;
  };
  for (const draft of [...pendingQuickCreates.value, quickCreatePlacementDraft.value]) {
    const preview = quickCreateVisualNode(draft);
    if (preview) insert(nodes, preview, draft.createContext);
  }
}

function groupDepartmentTrees(roots) {
  if (activeView.value !== "department") return;
  const root = roots.find((node) => node.id === projectionRootIdForScope("department"));
  if (!root) return;

  const departments = new Map(allDepartments.value.map((department, index) => [
    String(department.id), { ...department, index },
  ]));
  const rootPermissions = new Map((workspace.value.departmentRoots || [])
    .map((department) => [String(department.id), department]));
  const groups = new Map();
  const groupForDepartment = (departmentId) => {
    if (!groups.has(departmentId)) {
      const department = departments.get(departmentId);
      const permissions = rootPermissions.get(departmentId);
      const namespace = treeNamespace({ ...root, treeDepartmentId: departmentId });
      groups.set(departmentId, {
        ...root,
        ...namespace,
        id: `department-projection:${departmentId}`,
        projectionGroup: true,
        departmentGroup: true,
        canMoveDepartment: true,
        layoutParentNodeId: permissions?.layoutParentNodeId || "",
        layoutParentCategoryId: permissions?.layoutParentCategoryId || "",
        layoutParentDepartmentId: permissions?.layoutParentDepartmentId || "",
        layoutIndex: permissions?.layoutIndex ?? null,
        layoutVersion: permissions?.layoutVersion || 1,
        title: permissions?.name || department?.name || `部门 ${departmentId}`,
        hidden: permissions?.hidden === true && departmentId !== (workspace.value.departmentDisplayIds?.[authorizedExternalDepartmentId.value] || authorizedExternalDepartmentId.value),
        meta: "部门任务与标签",
        treeNamespaceKey: treeNamespaceKey(namespace),
        sortOrder: permissions?.sortOrder ?? department?.index ?? departments.size,
        canManagePermissions: permissions?.canManagePermissions === true,
        minimalRoot: true,
        canCreateCategory: permissions?.canCreateCategory === true,
        canCreateTask: permissions?.canCreateTask === true,
        canAcceptDrop: permissions?.canAcceptDrop === true,
        children: [],
      });
    }
    return groups.get(departmentId);
  };
  rootPermissions.forEach((_, departmentId) => groupForDepartment(departmentId));
  for (const child of root.children) {
    const actualDepartmentId = String(child.treeDepartmentId || "").trim();
    const departmentId = workspace.value.departmentDisplayIds?.[actualDepartmentId] || actualDepartmentId;
    if (!departmentId) {
      continue;
    }
    if (!rootPermissions.has(departmentId)) continue;
    const group = groupForDepartment(departmentId);
    group.children.push(child);
  }
  const orderedGroups = [...groups.values()].sort(compareTreeChildren);
  const hierarchy = buildDepartmentHierarchy(orderedGroups);
  roots.splice(roots.indexOf(root), 1, ...hierarchy);
}

function groupOtherPersonalProjections(roots) {
  if (activeView.value !== "others" && !isPersonalWork.value) return;
  const personalRoot = roots.find((node) => (
    node.id === (isPersonalWork.value ? OTHERS_ROOT_ID : projectionRootIdForScope("person"))
  ));
  if (!personalRoot) return;

  const activeUserId = activePersonalViewUserId();
  const people = new Map(allEmployees.value.map((person, index) => [
    String(person.id), { ...person, index },
  ]));
  const groups = new Map();

  for (const child of personalRoot.children) {
    const treeUserId = String(child.treeUserId || "").trim();
    if (!treeUserId || treeUserId === activeUserId) {
      // An unowned or personal-tree row cannot belong in the Others view.
      continue;
    }
    if (!groups.has(treeUserId)) {
      const person = people.get(treeUserId);
      const namespace = treeNamespace({ ...personalRoot, treeUserId });
      groups.set(treeUserId, {
        ...personalRoot,
        ...namespace,
        id: `person-projection:${treeUserId}`,
        projectionGroup: true,
        personGroup: true,
        title: person?.name || child.treeUserName || `人员 ${treeUserId}`,
        meta: "个人任务",
        treeNamespaceKey: treeNamespaceKey(namespace),
        sortOrder: person?.index ?? people.size + groups.size,
        canCreateCategory: false,
        canCreateTask: false,
        canAcceptDrop: false,
        children: [],
      });
    }
    // The display group does not alter the occurrence, category or task
    // hierarchy. Each branch keeps its original personal-tree namespace.
    groups.get(treeUserId).children.push(child);
  }

  personalRoot.children = [...groups.values()].sort(compareTreeChildren);
}

function todoTimelineWeekMeta(week) {
  const dateLabel = `${week.startDate.slice(5)} 至 ${week.endDate.slice(5)}`;
  const carryLabel = week.rolledForwardCount ? `，${week.rolledForwardCount}项顺延` : "";
  return `${dateLabel} · ${week.taskCount}项${carryLabel}`;
}

function buildTodoTimelineTree() {
  const placementsByTaskId = new Map(
    todoTimelineTaskPlacements.value.map((task) => [String(task.nodeId), task]),
  );
  const taskNode = (entry, taskIndex, monthKey, dayDate) => {
    const task = placementsByTaskId.get(`todo-timeline:${monthKey}:${dayDate}:${entry.instanceId || entry.id}`);
    const assignment = taskInlineAssignment(task || {});
    const visualId = treeNodeId("task", task?.nodeId || "");
    return {
      ...task,
      id: visualId,
      sourceId: visualId,
      entityId: entry.id,
      kind: "task",
      title: task?.isTask === false ? (task.content ?? "") : task?.content || "未命名任务",
      note: entry.rolledForward ? "未完成顺延" : entry.undated ? "未设置开始日期" : "",
      owner: assignment.label || "待分配",
      person: assignment.label,
      ownerType: assignment.type,
      todoTimelineCategoryId: entry.categoryId,
      timelineDate: entry.effectiveDate,
      personalCollectionSeed: entry.personalCollectionSeed,
      personalCollectionArchived: entry.personalCollectionArchived,
      sortOrder: entry.sortOrder,
      children: [
        ...(entry.categories || []).map((category, index) => categoryNode(category, index, monthKey, dayDate)),
        ...(entry.entries || []).map((child, index) => taskNode(child, index, monthKey, dayDate)),
      ].sort(compareTreeChildren),
    };
  };
  const categoryNode = (category, categoryIndex, monthKey, dayDate) => {
    if (category.taskEntry) return taskNode({ ...category.taskEntry, categories: category.children, entries: category.entries }, categoryIndex, monthKey, dayDate);
    const node = {
    id: `todo-timeline:category:${monthKey}:${dayDate}:${category.instanceId || category.id || "uncategorized"}`,
    sourceId: `todo-timeline:category:${monthKey}:${dayDate}:${category.instanceId || category.id || "uncategorized"}`,
    entityId: category.id,
    kind: "category",
    virtual: true,
    timelineProjection: true,
    timelineType: "category",
    timelineDate: dayDate,
    timelineDailyArrangements: workspace.value.personalDailyArrangements === true,
    timelineCategoryId: category.id,
    ...documentPositionCapabilities(category.id),
    timelineContentTaskId: category.contentTaskId || "",
    timelineDefaultRole: category.defaultRole || "",
    timelineMemoRoot: category.defaultRole === "memo",
    fixedRoot: category.defaultRole === "memo",
    minimalRoot: category.defaultRole === "memo",
    canRenameRoot: false,
    timelineParentCategoryId: category.parentId,
    timelineParentTaskId: category.parentTaskId,
    timelineOtherProjectionRootId: category.otherProjectionRootId || "",
    timelineParentOther: category.parentOther,
    timelineUncategorized: category.uncategorized,
    timelineIncomingGroup: category.incomingGroup === true || category.incomingRoot === true,
    personalCollectionArchived: category.personalCollectionArchived,
    // 虚拟标签只接收同一天的时间图任务，不参与普通树节点移动。
    timelineDropTarget: true,
    timelineMoveEnabled: !viewingOtherPersonalWork.value && !category.uncategorized && !category.incomingGroup
      && category.defaultRole !== "memo",
    title: category.name,
    meta: `${category.taskCount}项`,
    sortOrder: category.sortOrder,
    canManage: !viewingOtherPersonalWork.value && !category.uncategorized && !category.incomingGroup && category.defaultRole !== "memo",
    canInlineRename: !viewingOtherPersonalWork.value && !category.uncategorized && !category.incomingGroup && category.defaultRole !== "memo",
    canCreateCategory: !viewingOtherPersonalWork.value && !category.incomingRoot && !category.incomingGroup,
    canCreateTask: !viewingOtherPersonalWork.value && !category.incomingRoot && !category.incomingGroup,
    canAcceptDrop: false,
    children: [
      ...category.children.map((child, index) => categoryNode(child, index, monthKey, dayDate)),
      ...category.entries.map((entry, index) => taskNode(entry, index, monthKey, dayDate)).filter((task) => task.id),
    ].sort(compareTreeChildren),
    };
    if (category.dailyIncomingRoot) return {
      ...node, kind: "map", timelineType: "daily-incoming", timelineDailyInbox: true,
      fixedRoot: true, minimalRoot: true, relativeDropDisabled: true,
      meta: DAILY_INCOMING_SUBTITLE, subtitle: DAILY_INCOMING_SUBTITLE, timelineDropTarget: false,
      timelineMoveEnabled: false, canManage: false, canInlineRename: false,
      canCreateCategory: false, canCreateTask: false, canAcceptDrop: false,
      canMove: false, canDelete: false,
    };
    return category.incomingRoot && todoIncomingSelected.value
      && dayDate === (todoTimelineDay.value || workflowDate.value)
      ? { ...node, timelinePersonalTaskRoot: true, personalCollectionMode: selectedPersonalTaskMode(),
        personalCollectionOwner: personalWorkOwnerId.value } : node;
  };
  // Keep all months in the logical tree for search and saved folding paths;
  // the canvas places only the selected week's days under the date selector.
  const weeks = todoTimelineMonths.value.flatMap((month) => month.weeks.map((week, weekIndex) => ({
        id: `todo-timeline:week:${month.key}:${week.key}`,
        sourceId: `todo-timeline:week:${month.key}:${week.key}`,
        kind: "map",
        virtual: true,
        timelineProjection: true,
        timelineType: "week",
        timelineMonthKey: month.key,
        title: week.label,
        meta: todoTimelineWeekMeta(week),
        sortOrder: weekIndex,
        canCreateCategory: false,
        canCreateTask: false,
        canAcceptDrop: false,
        children: week.days.flatMap((day, dayIndex) => {
          const dayRoot = {
          id: `todo-timeline:day:${month.key}:${day.date}`,
          sourceId: `todo-timeline:day:${month.key}:${day.date}`,
          kind: "map",
          virtual: true,
          timelineProjection: true,
          timelineType: "day",
          timelineDailyArrangements: workspace.value.personalDailyArrangements === true,
          timelineDate: day.date,
          timelineToday: day.current,
          timelineTaskCount: day.taskCount,
          title: day.label,
          meta: `${day.date.slice(5)} · ${day.taskCount}项${day.current ? " · 今天" : ""}`,
          sortOrder: dayIndex,
          canCreateCategory: !viewingOtherPersonalWork.value,
          canCreateTask: !viewingOtherPersonalWork.value,
          canAcceptDrop: false,
          children: [
            ...day.categories.map((category, index) => categoryNode(category, index, month.key, day.date)),
            ...(day.rootEntries || []).map((entry, index) => taskNode(entry, index, month.key, day.date)),
          ].sort(compareTreeChildren),
          };
          if (dailyWorkActive.value) return dailyWorkDayBranches(dayRoot);
          if (!todoAllSelected.value || day.date !== (todoTimelineDay.value || workflowDate.value)) return dayRoot;
          const collection = { ...dayRoot, timelinePersonalTaskRoot: true,
            personalCollectionMode: selectedPersonalTaskMode(), personalCollectionOwner: personalWorkOwnerId.value };
          return collection;
        }),
      })));
  const monthSelector = {
    id: TODO_TIMELINE_MONTH_ID,
    sourceId: TODO_TIMELINE_MONTH_ID,
    kind: "map", virtual: true, timelineProjection: true, timelineType: "month",
    title: `${todoTimelineMonthOptions.value.find((option) => option.value === activeTodoTimelineMonth.value)?.label || "选择年月"} ${activeTodoTimelineWeek.value?.label || ""}`.trim(),
    timelineMonthKey: activeTodoTimelineMonth.value,
    timelineMonthOptions: todoTimelineMonthOptions.value,
    timelineWeekKey: activeTodoTimelineWeek.value?.key || "",
    timelineWeekOptions: todoTimelineWeekOptions.value,
    timelineWeekRange: activeTodoTimelineWeek.value?.rangeLabel || "",
    canCreateCategory: false, canCreateTask: false, canAcceptDrop: false,
    children: weeks,
  };
  let root = {
    id: TODO_TIMELINE_ROOT_ID,
    sourceId: TODO_TIMELINE_ROOT_ID,
    kind: "map",
    fixedRoot: true,
    virtual: true,
    timelineProjection: true,
    title: "工作计划",
    meta: `${todoTimelineProjection.value.taskCount}项待办`,
    canCreateCategory: false,
    canCreateTask: false,
    canAcceptDrop: false,
    children: [monthSelector],
  };
  if (todoMasterSelected.value) root = groupExternalCreatedTasks(root, personalWorkOwnerId.value,
    todoTimelineDay.value || workflowDate.value);
  insertQuickCreateVisualNode([root]);
  pinIncomingFallbackLast(root);
  pinDailyIncomingLast(root);
  return {
    id: `projection-forest:${TODO_TIMELINE_VIEW}`,
    kind: "map",
    virtual: true,
    hidden: true,
    title: "工作计划固定根",
    note: currentViewDescription.value,
    children: [root],
  };
}

function buildTree() {
  if (todoArchiveSelected.value) {
    if (!archiveAccessReady.value) return { id: `projection-forest:${activeProjectionKey()}`,
      kind: "map", virtual: true, hidden: true, title: "任务归档固定根", children: [] };
    const root = { ...JSON.parse(JSON.stringify(archiveTree.value)), timelineSelectionRoot: true, collapsible: false };
    insertQuickCreateVisualNode([root]);
    return { id: `projection-forest:${activeProjectionKey()}`, kind: "map", virtual: true,
      hidden: true, title: "任务归档固定根", children: [root] };
  }
  if (activeView.value === TODO_TIMELINE_VIEW) return buildTodoTimelineTree();
  if (isPersonalWork.value) {
    // New workspaces store memo and ordinary branches in the same shared tree.
    // Keep the old rendering only while talking to an older backend.
    const tree = buildTodoTimelineTree();
    if (!workspace.value.personalUnifiedTree) tree.children.push(...buildPlacementTree(true).children);
    tree.id = `projection-forest:${activeProjectionKey()}`;
    tree.children.forEach((root) => {
      root.textRoot = false;
      root.minimalRoot = true;
    });
    return tree;
  }
  return buildPlacementTree();
}

function buildPlacementTree(memoOnly = false) {
  const roots = projectionRootSpecs.value.filter((root) => !memoOnly || root.id === MEMO_ROOT_ID).map((root) => ({
    ...root,
    treeNamespaceKey: treeNamespaceKey(root),
    children: [],
  }));
  const rootsById = new Map(roots.map((root) => [root.id, root]));
  const fallbackRootId = rootsById.has(localProjectionRootId.value)
    ? localProjectionRootId.value
    : roots[0]?.id || "";
  const rootIdForScope = (scope) => {
    const candidate = projectionRootIdForScope(scope);
    return rootsById.has(candidate) ? candidate : "";
  };

  const categorySources = new Map(
    projectedCategoryRows.value
      .filter((category) => category.canView !== false)
      .filter((category) => !memoOnly || category.treeViewId === workspace.value.memoViewId)
      .map((category) => [category.id, category]),
  );
  const taskSources = new Map(visibleTasks.value.filter((task) => !task.timelineProjection
    && (!memoOnly || task.treeViewId === workspace.value.memoViewId)).map((task) => [task.nodeId, task]));
  const categoryRootIds = new Map();
  const taskRootIds = new Map();
  function resolveCategoryRootId(category, path = new Set()) {
    if (!category) return fallbackRootId;
    if (categoryRootIds.has(category.id)) return categoryRootIds.get(category.id);
    const pathKey = `category:${category.id}`;
    if (path.has(pathKey)) return fallbackRootId;
    const nextPath = new Set(path).add(pathKey);
    let rootId = rootsById.has(category.projectionRootId) ? category.projectionRootId : "";
    if (memoOnly) rootId = MEMO_ROOT_ID;
    if (!rootId) rootId = rootIdForScope(category.treeScope);
    if (!rootId && category.parentId) {
      rootId = resolveCategoryRootId(categorySources.get(category.parentId), nextPath);
    }
    if (!rootId && category.parentNodeId) {
      rootId = resolveTaskRootId(taskSources.get(category.parentNodeId), nextPath);
    }
    if (!rootId) rootId = rootIdForScope("company") || fallbackRootId;
    categoryRootIds.set(category.id, rootId);
    return rootId;
  }

  function resolveTaskRootId(task, path = new Set()) {
    if (!task) return fallbackRootId;
    if (taskRootIds.has(task.nodeId)) return taskRootIds.get(task.nodeId);
    const pathKey = `task:${task.nodeId}`;
    if (path.has(pathKey)) return fallbackRootId;
    const nextPath = new Set(path).add(pathKey);
    let rootId = rootsById.has(task.projectionRootId) ? task.projectionRootId : "";
    if (memoOnly) rootId = MEMO_ROOT_ID;
    if (!rootId) rootId = rootIdForScope(task.treeScope);
    if (!rootId && task.parentNodeId) {
      rootId = resolveTaskRootId(taskSources.get(task.parentNodeId), nextPath);
    }
    if (!rootId && task.categoryId) {
      rootId = resolveCategoryRootId(categorySources.get(task.categoryId), nextPath);
    }
    if (!rootId && activeView.value === "company") rootId = rootIdForScope("company");
    if (!rootId) rootId = rootIdForScope(task.originScope);
    if (!rootId) rootId = fallbackRootId;
    taskRootIds.set(task.nodeId, rootId);
    return rootId;
  }

  const categoryNodes = new Map();
  categorySources.forEach((category) => {
    const projectionRootId = resolveCategoryRootId(category);
    const root = rootsById.get(projectionRootId);
    const departmentRoot = activeView.value === "department"
      ? (workspace.value.departmentRoots || []).find((item) => item.id === category.treeDepartmentId)
      : null;
    const namespace = treeNamespace({
      treeScope: category.treeScope || root?.treeScope,
      treeDepartmentId: category.treeDepartmentId || root?.treeDepartmentId,
      treeUserId: category.treeUserId || root?.treeUserId,
      treeViewId: category.treeViewId || root?.treeViewId,
      projectionRootId,
    });
    categoryNodes.set(category.id, {
      ...category,
      ...namespace,
      id: treeNodeId("category", category.id),
      sourceId: treeNodeId("category", category.id),
      entityId: category.id,
      kind: "category",
      title: category.name ?? "",
      note: category.isProjectionContext ? "只读路径" : "",
      status: "category",
      treeNamespaceKey: treeNamespaceKey(namespace),
      canMove: category.canManage === true,
      canMoveToRoot: !category.isProjectionContext
        && category.canManage === true
        && (departmentRoot || root)?.canAcceptDrop === true
        && (departmentRoot || root)?.canCreateCategory === true,
      children: [],
    });
  });
  const taskNodes = new Map();
  taskSources.forEach((task) => {
    const projectionRootId = resolveTaskRootId(task);
    const root = rootsById.get(projectionRootId);
    const assignment = taskInlineAssignment(task);
    const namespace = treeNamespace({
      treeScope: task.treeScope || root?.treeScope,
      treeDepartmentId: task.treeDepartmentId || root?.treeDepartmentId,
      treeUserId: task.treeUserId || root?.treeUserId,
      treeViewId: task.treeViewId || root?.treeViewId,
      projectionRootId,
    });
    taskNodes.set(task.nodeId, {
      ...task,
      ...namespace,
      id: treeNodeId("task", task.nodeId),
      sourceId: treeNodeId("task", task.nodeId),
      entityId: task.taskId,
      nodeId: task.nodeId,
      kind: "task",
      title: task.isTask === false ? (task.content ?? "") : task.content || "未命名任务",
      status: isLabelNode(task) ? "category" : task.status,
      note: task.isProjectionContext ? "只读路径" : task.tagName ? `标签：${task.tagName}` : "",
      owner: task.isProjectionContext ? "" : assignment.label || "待分配",
      person: task.isProjectionContext ? "" : assignment.label,
      ownerType: task.isProjectionContext ? "" : assignment.type,
      treeNamespaceKey: treeNamespaceKey(namespace),
      children: [],
    });
  });
  categorySources.forEach((category) => {
    const node = categoryNodes.get(category.id);
    const parentCategory = categoryNodes.get(category.parentId);
    const parentTask = taskNodes.get(category.parentNodeId);
    if (
      parentTask
      && parentTask !== node
      && parentTask.projectionRootId === node.projectionRootId
    ) {
      parentTask.children.push(node);
      return;
    }
    if (
      parentCategory
      && parentCategory !== node
      && parentCategory.projectionRootId === node.projectionRootId
    ) {
      parentCategory.children.push(node);
      return;
    }
    rootsById.get(node.projectionRootId)?.children.push(node);
  });
  taskSources.forEach((task) => {
    const node = taskNodes.get(task.nodeId);
    const parentTask = taskNodes.get(task.parentNodeId);
    const parentCategory = categoryNodes.get(task.categoryId);
    if (parentTask && parentTask !== node && parentTask.projectionRootId === node.projectionRootId) {
      parentTask.children.push(node);
    } else if (!parentTask && parentCategory?.projectionRootId === node.projectionRootId) {
      parentCategory.children.push(node);
    } else {
      // A missing or cross-tree parent must never visually bridge fixed roots.
      rootsById.get(node.projectionRootId)?.children.push(node);
    }
  });
  roots.forEach(sortTreeChildren);
  groupDepartmentTrees(roots);
  groupOtherPersonalProjections(roots);
  insertQuickCreateVisualNode(roots);

  return {
    id: `projection-forest:${activeProjectionKey()}`,
    kind: "map",
    virtual: true,
    hidden: true,
    title: `${currentView.value.label}固定根`,
    note: currentViewDescription.value,
    children: roots,
  };
}

const treeRoot = computed(buildTree);
const taskViewModes = ref({});
const unfilteredCanvasTreeRoot = computed(() => buildCanvasTreeRoot());
const completeCanvasTreeRoot = computed(() => nestPersonalMasterMemo(todoFullTreeSelected.value
  ? selectPersonalTaskFilters(unfilteredCanvasTreeRoot.value, { status: "all", horizon: "all" }, workflowDate.value)
  : unfilteredCanvasTreeRoot.value));
const filteredCanvasTreeRoot = computed(() => {
  if (!hasTodoTimeline.value) return completeCanvasTreeRoot.value;
  const masterList = todoMasterSelected.value && taskViewModes.value[
    taskViewModeKey({ timelinePlanHorizon: planHorizon.value }, "personal", personalWorkOwnerId.value)
  ] === "list";
  return todoFullTreeSelected.value
    ? nestPersonalMasterMemo(selectPersonalTaskFilters(unfilteredCanvasTreeRoot.value,
      todoMasterSelected.value ? { status: "all", horizon: masterList ? "all" : planHorizon.value } : myTaskFilters.value, workflowDate.value))
    : completeCanvasTreeRoot.value;
});
const canvasTreeRoot = computed(() => projectTreeOperations(filteredCanvasTreeRoot.value,
  treePreviews.value.filter((item) => !item.reconciled).map((item) => ({ ...item, error: taskSaveState.value.error }))));
const sourceLocatedNodeId = ref("");
watch([selectedTreeNodeId, activeProjectionKey, () => activeTodoTimelineDay.value?.date, todoFullTreeSelected, mindMapWorkflowFilters], () => {
  sourceLocatedNodeId.value = "";
}, { flush: "sync" });
const viewBoardStates = ref({});
const focusedViewBoardKey = ref("");
const activeViewBoardKey = computed(() => {
  if (contentTab.value !== "mindmap" || todoArchiveSelected.value) return "";
  const keys = [];
  const visit = node => {
    if (!node) return;
    if (isTaskViewRoot(node, activeView.value)) {
      const key = taskViewModeKey(node, activeView.value, personalWorkOwnerId.value);
      if (taskViewModes.value[key] === "list") keys.push(`view-board:${key}`);
      return;
    }
    (node.children || []).forEach(visit);
  };
  visit(canvasTreeRoot.value);
  return keys.includes(focusedViewBoardKey.value) ? focusedViewBoardKey.value : keys[0] || "";
});
const responsibleBoardActive = computed(() => Boolean(activeViewBoardKey.value)
  && viewBoardRelationship(viewBoardStates.value[activeViewBoardKey.value]?.relationship) === "responsible");
function boardWorkflowFilters(key) {
  return viewBoardWorkflowFilters(viewBoardStates.value[key], mindMapWorkflowFilters.value);
}
const displayedWorkflowFilters = computed({
  get: () => activeViewBoardKey.value ? boardWorkflowFilters(activeViewBoardKey.value) : mindMapWorkflowFilters.value,
  set: values => {
    sourceLocatedNodeId.value = "";
    // Only unassigned is overridden by the relation. All other stage choices
    // keep the existing view-wide behavior, including ordinary map roots.
    const next = responsibleBoardActive.value
      ? [...values.filter(value => value !== "unassigned"),
        ...(mindMapWorkflowFilters.value.includes("unassigned") ? ["unassigned"] : [])] : values;
    mindMapWorkflowFilters.value = normalizeMindMapWorkflowFilterStates(next);
    persistMindMapPreferences();
  },
});
watch([mindMapPreferenceOwner, activeView], ([owner]) => {
  taskViewModes.value = loadTaskViewModes(owner);
}, { immediate: true });
const viewModeBusy = computed(() => loading.value || workspaceMutationBusy.value || undoBusy.value
  || inlineMetaEditor.value.open || nodeDetailFieldsDirty.value);
async function toggleTaskViewMode(rootId) {
  if (viewModeBusy.value) return;
  const root = findTreeBranch(canvasTreeRoot.value, rootId);
  if (!isTaskViewRoot(root, activeView.value)) return;
  if (!continueAfterTaskProcessClose(() => toggleTaskViewMode(rootId))) return;
  const projection = activeProjectionKey();
  const key = taskViewModeKey(root, activeView.value, personalWorkOwnerId.value);
  if (!await prepareSurfaceNavigation()) return;
  const currentRoot = findTreeBranch(canvasTreeRoot.value, rootId);
  if (disposed || projection !== activeProjectionKey() || !isTaskViewRoot(currentRoot, activeView.value)
    || key !== taskViewModeKey(currentRoot, activeView.value, personalWorkOwnerId.value)) return;
  const mode = taskViewModes.value[key] === "list" ? "mindmap" : "list";
  saveTaskViewMode(mindMapPreferenceOwner.value, key, mode);
  taskViewModes.value = { ...taskViewModes.value, [key]: mode };
  if (mode === "list") focusedViewBoardKey.value = `view-board:${key}`;
  closeNodeContextMenu();
  focusDepartmentPool(root);
  // Reveal the new board without discarding the saved folding of its real tree.
  if (mode === "list" && collapsedTaskIds.value.has(rootId)) {
    collapsedTaskIds.value = new Set([...collapsedTaskIds.value].filter(id => id !== rootId));
  }
}
function revealTaskViewTreePosition(nodeId) {
  if (!["company", "department", "personal"].includes(activeView.value)) return;
  const path = [];
  const find = node => {
    path.push(node);
    if (node.id === nodeId || (node.children || []).some(find)) return true;
    path.pop();
    return false;
  };
  if (!find(canvasTreeRoot.value)) return;
  const root = path.find(node => isTaskViewRoot(node, activeView.value));
  const key = taskViewModeKey(root, activeView.value, personalWorkOwnerId.value);
  if (!root || taskViewModes.value[key] !== "list") return;
  saveTaskViewMode(mindMapPreferenceOwner.value, key, "mindmap");
  taskViewModes.value = { ...taskViewModes.value, [key]: "mindmap" };
  const expanded = new Set(collapsedTaskIds.value);
  path.slice(0, -1).forEach(node => expanded.delete(node.id));
  collapsedTaskIds.value = expanded;
}
const workflowFilteredCanvasTreeRoot = computed(() => {
  const searching = normalizedMindMapSearchTokens.value.length > 0;
  // Search renders the union of matching paths without changing the selected
  // date, cycle, stage, root display mode, or the stored folding state.
  const input = searching && hasTodoTimeline.value
    ? projectTreeOperations(todoFullTreeSelected.value ? personalSearchCanvasRoot()
      : buildCanvasTreeRoot({ searchResults: mindMapSearchResults.value }),
    treePreviews.value.filter(item => !item.reconciled)) : canvasTreeRoot.value;
  const root = todoArchiveSelected.value ? input
      // Relationship-specific columns are hidden inside each board. Keep the
      // shared stage-filtered tasks here so other relationships' counts do not
      // lose unassigned tasks when the active relationship is responsible.
      : taskViewBoardTree(searching ? input : filterTaskTreeByWorkflowStages(input, mindMapWorkflowFilters.value,
        workflowDate.value, sourceLocatedNodeId.value), taskViewModes.value, activeView.value, personalWorkOwnerId.value, activePersonalViewName.value);
  return searching
    ? projectMindMapSearchPaths(root, mindMapSearchResults.value, [nodeRename.value.nodeId].filter(Boolean)) : root;
});
function personalSearchCanvasRoot() {
  const controls = new Map();
  const remember = node => { controls.set(node.id, node); (node.children || []).forEach(remember); };
  remember(filteredCanvasTreeRoot.value);
  const restoreControls = node => {
    const saved = controls.get(node.id);
    return { ...node, ...(saved ? { timelinePlanHorizon: saved.timelinePlanHorizon,
      timelinePersonalTaskFilters: saved.timelinePersonalTaskFilters, personalTaskFilters: saved.personalTaskFilters } : {}),
      children: (node.children || []).map(restoreControls) };
  };
  return restoreControls(completeCanvasTreeRoot.value);
}
const taskPoolRef = ref(null);
const taskPoolLoading = ref(false);
const taskPoolError = ref("");
const personalPoolRecipient = computed(() => ({ kind: "person", id: personalWorkOwnerId.value,
  memoViewId: workspace.value.memoViewId, fullTree: todoFullTreeSelected.value }));
const taskPoolNodeItems = computed(() => taskPool.value.items.map((item) => {
  const assignment = taskInlineAssignment(item.task);
  const id = `task-pool:${item.task.id}`;
  return { ...item, node: { ...item.task, id, sourceId: id, entityId: item.task.id,
    taskId: item.task.id, kind: "task", title: item.task.content, isReference: true,
    owner: assignment.label || "待分配", person: assignment.label, ownerType: assignment.type } };
}));
const taskPoolDropState = ref("");
const taskPoolVisible = computed(() => isPersonalWork.value && contentTab.value === "mindmap");
const taskPoolOpen = ref(true);
const taskPoolStorageKey = computed(() => `task-pool:${sessionContextKey()}:${personalWorkOwnerId.value}`);
watch(taskPoolStorageKey, () => {
  restoreTaskPoolPaneState();
}, { flush: "sync" });
function restoreTaskPoolPaneState(state) {
  taskPoolOpen.value = state?.open !== false;
}
function toggleTaskPool(open) {
  taskPoolOpen.value = open === true;
}
const taskPoolPendingIds = computed(() => treePreviews.value.flatMap((item) => item.poolTaskIds || []));
const taskPoolDate = computed(() => !todoFullTreeSelected.value && !todoWeekSelected.value
  && todoTimelineDay.value >= workflowDate.value ? todoTimelineDay.value : workflowDate.value);
let poolRead = 0, poolRefreshTimer = null, poolPollTimer = null;
function refreshIdleTaskPool() {
  if (!document.hidden && !taskPoolLoading.value && !workspaceMutationBusy.value && !taskSavesPending.value) void loadTaskPool();
  if (!document.hidden && !departmentWorkLoading.value && !workspaceMutationBusy.value && !taskSavesPending.value) void loadDepartmentWork();
}
const departmentWorkKey = computed(() => `${sessionContextKey()}:${activeProjectionKey()}:${workflowDate.value}`);
let departmentWorkRead = 0;
watch(departmentWorkKey, () => {
  departmentWorkRead++;
  departmentWork.value = {};
  departmentWorkLoading.value = false; departmentWorkError.value = "";
}, { flush: "sync" });
async function loadDepartmentWork({ throwOnError = false } = {}) {
  if (activeView.value !== "department" || contentTab.value !== "mindmap" || !projectionIsCurrent.value) return;
  if (!workspace.value.departmentWork) { departmentWorkError.value = "部门任务池与交办提醒需更新服务后启用"; return; }
  const ids = workspace.value.departmentRoots.filter(row => row.permissionLevel || row.canCreateTask || row.canCreateCategory)
    .map(row => String(row.id));
  if (!ids.length) { departmentWork.value = {}; return; }
  const read = ++departmentWorkRead, key = departmentWorkKey.value;
  const accessRead = taskSaveQueue.beginRead();
  departmentWorkLoading.value = true;
  try {
    const responses = [];
    for (let offset = 0; offset < ids.length; offset += 200) responses.push(responseEnvelope(
      await baseTaskApi.getDepartmentWork(ids.slice(offset, offset + 200), workflowDate.value)));
    if (read !== departmentWorkRead || key !== departmentWorkKey.value || disposed) return;
    const departments = responses.flatMap(response => (response.departments || []).map(data => ({ ...data, date: response.date || workflowDate.value })));
    taskSaveQueue.observeSnapshot(departments.flatMap(data => [
      ...(data.items || []), ...(data.progressHistory || []), ...(data.pool?.items || []),
    ]).map(row => normalizeTask(row.task)), accessRead);
    const visibleRows = rows => rows?.map(row => ({ ...row, task: taskSaveQueue.project(normalizeTask(row.task)) }))
      .filter(row => !taskSaveQueue.isUnavailable(row.task.id));
    departmentWork.value = Object.fromEntries(departments.map(data => [data.departmentId,
      { ...data, items: visibleRows(data.items || []), progressHistory: visibleRows(data.progressHistory),
        pool: { ...data.pool, items: visibleRows(data.pool?.items || []) } }]));
    departmentWorkError.value = "";
    return true;
  } catch (reason) {
    if (read === departmentWorkRead && key === departmentWorkKey.value) {
      departmentWorkError.value = reason?.message || "部门工作读取失败";
      if ([401, 403, 404].includes(reason?.status)) {
        departmentWork.value = {};
        if (/^department-(?:pool|work):/.test(cardWorkflowNodeId.value)) cardWorkflowSnapshot.value = null;
      }
    }
    if (throwOnError) throw reason;
  } finally { if (read === departmentWorkRead) departmentWorkLoading.value = false; }
}
watch(() => [departmentWorkKey.value, workspace.value.revision, workspace.value.orgRevision,
  workspace.value.departmentWork, contentTab.value, projectionIsCurrent.value], () => { void loadDepartmentWork(); }, { immediate: true });
function departmentPoolItems(id) {
  return (departmentWork.value[id]?.pool.items || []).map(item => {
    const assignment = taskInlineAssignment(item.task), nodeId = `department-pool:${id}:${item.task.id}`;
    return { ...item, node: { ...item.task, id: nodeId, sourceId: nodeId, entityId: item.task.id, taskId: item.task.id,
      kind: "task", title: item.task.content, isReference: true,
      owner: assignment.label || "待分配", person: assignment.label, ownerType: assignment.type } };
  });
}
function dragDepartmentPoolItem(payload, departmentId) {
  const recipient = { kind: "department", id: String(departmentId) };
  dragTaskPoolItem(payload, recipient);
}
const taskPoolRequestKey = computed(() => `${taskPoolStorageKey.value}:${workspace.value.revision || ""}`);
function invalidateTaskPoolCache() {
  taskPoolReadCache.delete(taskPoolRequestKey.value);
}
function storeTaskPoolCache(key, response) {
  const cutoff = Date.now() - TASK_POOL_CACHE_TTL_MS;
  for (const [entryKey, entry] of taskPoolReadCache) {
    if (entry.createdAt < cutoff) taskPoolReadCache.delete(entryKey);
  }
  taskPoolReadCache.set(key, { createdAt: Date.now(), response });
}
async function loadTaskPool({ throwOnError = false, force = false } = {}) {
  if (!workspace.value.taskPool || !taskPoolVisible.value) return false;
  const read = ++poolRead, owner = taskPoolStorageKey.value;
  const accessRead = taskSaveQueue.beginRead();
  taskPoolLoading.value = true;
  try {
    const cacheKey = taskPoolRequestKey.value;
    const cached = !force && taskPoolReadCache.get(cacheKey);
    const fresh = cached && Date.now() - cached.createdAt < TASK_POOL_CACHE_TTL_MS;
    let response;
    if (fresh) response = cached.response;
    else {
      let request = taskPoolInFlight.get(cacheKey);
      if (!request) {
        request = baseTaskApi.getTaskPool(personalWorkOwnerId.value)
          .then(responseEnvelope)
          .then(value => {
            storeTaskPoolCache(cacheKey, value);
            return value;
          })
          .finally(() => taskPoolInFlight.delete(cacheKey));
        taskPoolInFlight.set(cacheKey, request);
      }
      response = await request;
    }
    if (read !== poolRead || owner !== taskPoolStorageKey.value || disposed) return false;
    taskSaveQueue.observeSnapshot((response.pool?.items || []).map(row => normalizeTask(row.task)), accessRead);
    acceptTaskPool(response.pool);
    taskPoolError.value = "";
    return true;
  } catch (reason) {
    if (read === poolRead && owner === taskPoolStorageKey.value) taskPoolError.value = reason?.message || "任务池读取失败";
    if (throwOnError) throw reason;
  } finally { if (read === poolRead) taskPoolLoading.value = false; }
}
function acceptTaskPool(pool) {
  if (!pool || Number(pool.version) < Number(taskPool.value.version)) return;
  taskPool.value = { ...pool,
    items: (pool.items || []).map((row) => ({ ...row, task: taskSaveQueue.project(normalizeTask(row.task)) }))
      .filter(row => !taskSaveQueue.isUnavailable(row.task.id)) };
}
watch(taskPoolStorageKey, () => {
  poolRead++; taskPool.value = { items: [], version: 0 }; taskPoolError.value = ""; taskPoolLoading.value = false;
}, { immediate: true });
watch(() => [taskPoolVisible.value, workspace.value.taskPool, workspace.value.revision,
  workspace.value.todoTimelineVersions, personalWorkOwnerId.value, workflowDate.value], () => {
  window.clearTimeout(poolRefreshTimer);
  poolRefreshTimer = window.setTimeout(() => { if (!treeCommandExecuting.value) void loadTaskPool(); }, 120);
}, { immediate: true });
function returnSelectedToPool() {
  showNotice("任务池按待接收状态显示，拖动不会改变接收状态");
  return false;
}
function poolReferenceSupported(recipient, item) {
  const pool = recipient?.kind === "department" ? departmentWork.value[recipient.id]?.pool : taskPool.value;
  // A destination pane need not load the originating pool. Its workspace
  // capability allows the same reference command in any writable map.
  return poolItemReferenceSupported({
    acceptanceSupported: pool?.acceptanceSupported ?? workspace.value.crossViewReferences,
    independentAcceptanceSupported: pool?.independentAcceptanceSupported ?? workspace.value.independentAcceptanceSupported,
  }, item);
}
function taskReferenceDestination(destination) {
  const target = findTreeBranch(treeRoot.value, destination.targetId);
  if (destination.calendarDate || target?.timelineProjection) {
    if (viewingOtherPersonalWork.value || (!destination.calendarDate && !timelinePasteablePosition(target))) return null;
    const daily = Boolean(destination.calendarDate || (!todoFullTreeSelected.value && target?.timelineDailyArrangements));
    const day = destination.calendarDate || target?.timelineDate || "0001-01-01";
    return { targetTimeline: { effectiveDate: day, ...timelineRevision(day, daily), fullTree: !daily && todoFullTreeSelected.value,
      target: destination.calendarDate ? { kind: "day" } : timelineNodeReference(target) }, placement: destination.placement || "inside" };
  }
  const resolved = resolveNodeDestination({ ...destination, operation: "copy" }, "task");
  if (!resolved) return null;
  return { ...resolved.namespace, parentNodeId: resolved.parentNodeId, categoryId: resolved.categoryId,
    targetType: resolved.targetType, targetId: resolved.targetId, targetNodeId: resolved.targetNodeId,
    targetCategoryId: resolved.targetCategoryId, placement: resolved.placement,
    ...transferDestinationContext(resolved) };
}
function arrangePoolItem(item, destination = {}, recipient = personalPoolRecipient.value) {
  if (!poolReferenceSupported(recipient, item) || !isPlaceablePoolItem(item, recipient)) return false;
  const target = taskReferenceDestination(destination);
  if (!target) return false;
  const task = item.task;
  const assignment = taskInlineAssignment(task);
  const roots = [{ ...task, id: `pool:${task.id}`, kind: "task", title: task.content, taskId: task.id,
    owner: assignment.label || "待分配", person: assignment.label, ownerType: assignment.type,
    isReference: true, isOriginal: false, children: [] }];
  const day = destination.calendarDate;
  if (task.recordOrigin === "external") return writeTaskReference({ task, target, recipient,
    previewNodes: roots, targetId: destination.targetId || `todo-timeline:day:${day.slice(0, 7)}:${day}`,
    calendarDate: day || "", placement: target.placement });
  const request = { action: "reference", recipient: { kind: recipient.kind, id: recipient.id }, taskId: task.id,
    taskVersion: task.version, ...target };
  const payload = { request, previewNodes: roots, poolTasks: [task],
    targetId: destination.targetId || `todo-timeline:day:${day.slice(0, 7)}:${day}`,
    calendarDate: day || "", placement: target.placement,
    sessionKey: sessionContextKey(), projectionKey: loadedProjectionKey.value };
  return changeTaskPool(payload);
}
async function changeTaskPool(payload, { beforeApply } = {}) {
  if (!poolReferenceSupported(payload.request?.recipient, { task: payload.poolTasks?.[0] }) || payload.sessionKey !== sessionContextKey()
    || payload.projectionKey !== loadedProjectionKey.value) return false;
  if (!payload._queued && workspace.value.queuedTreeOperations) return enqueueTreeChange("pool", payload,
    { mode: "copy", kind: "task", previewNodes: payload.previewNodes, includeDescendants: false });
  if (mutationBlockedByUndo({ allowTaskQueue: payload._queued === true }) || nodeMoveBusy.value) return false;
  const context = createNodeMoveContext();
  nodeMoveBusy.value = true;
  try {
    const response = await taskApi.changeTaskPool(payload.request, currentWriteContext());
    if (!nodeMoveContextIsCurrent(context)) { await refreshProjectionAfterStaleMove(); return true; }
    // A new assignment may have arrived through the pool's independent read
    // after the workspace loaded. Its task content must accompany the position.
    mergeResponseContext(response);
    if (!applyDocumentResponse(response, { beforeApply })) {
      if (response.timelineVersion) applyTimelineResponse({ ...response, tasks: response.tasks || payload.poolTasks || [] });
      else if (!payload._queued) await loadWorkspace({ silent: true, throwOnError: true });
    }
    registerUndoFromResponse(response, "引用任务");
    if (response.pool) { poolRead++; acceptTaskPool(response.pool); }
    taskPoolLoading.value = false; taskPoolError.value = "";
    if (!payload._queued) {
      if (payload.request.recipient.kind === "department") await loadDepartmentWork();
      else { invalidateTaskPoolCache(); await loadTaskPool({ force: true }); }
    }
    expandNodeDestination(payload.targetId);
    return true;
  } catch (reason) {
    if (nodeMoveContextIsCurrent(context)) reportError(reason, "任务引用保存失败");
    return false;
  } finally { if (context.operation === nodeMoveOperation) nodeMoveBusy.value = false; }
}
async function markPoolSeen() {
  if (viewingOtherPersonalWork.value || treeInteractionBusy.value) return;
  try {
    await baseTaskApi.changeTaskPool({ action: "seen", assignments: Object.fromEntries(taskPool.value.items
      .filter((row) => row.isNew).map((row) => [row.task.id, row.assignedAt])) });
    invalidateTaskPoolCache();
    await loadTaskPool({ force: true });
  } catch (reason) { taskPoolError.value = reason?.message || "提醒状态保存失败"; }
}
async function openTaskDetailFromPool(id) {
  const item = taskPool.value.items.find((row) => String(row.task.id) === String(id));
  if (item) await openTaskDetailFromReminder(item.task);
}
async function openTaskDetailFromReminder(task, { returnFocus = null } = {}) {
  if (!task || nodeDetailEditDirty.value || nodeDetailSaving.value || saving.value) return;
  cancelTaskLocationNavigation();
  cancelNodeDetailEdit({ restoreFocus: false });
  selectedCategoryId.value = "";
  selectedTaskNodeId.value = "";
  selectedTaskId.value = String(task.id);
  taskLocationNavigationSnapshot.value = taskWithoutTreePlacement({ ...task, canDeleteTask: false,
    ...(props.detailOnly ? { canEditTask: false, canEdit: false } : {}) });
  nodeDetailPathAnchorId.value = "";
  nodeDetailReturnFocus = returnFocus || document.activeElement;
  nodeDetailOpen.value = true;
  return await loadTaskDetail(task, { force: true });
}
// A dashboard entry carries only a task ID. Wait for the authenticated
// workspace, then reload through the same detail/permission path as reminders.
watch(() => [props.openTaskRequest, loading.value, projectionIsCurrent.value, props.sessionReady], () => {
  const request = props.openTaskRequest;
  if (!request || loading.value || (!props.detailOnly && !projectionIsCurrent.value) || !props.sessionReady || disposed) return;
  if (props.detailOnly) refreshWorkflowDateIfNeeded();
  emit("task-opened");
  if (/^\d+$/.test(String(request.id || ""))) {
    if (request.locateSource && !props.detailOnly) void openTaskSourceAlongside({ taskId: String(request.id) }, "right");
    else void openTaskDetailFromReminder({ id: String(request.id), isTask: true, canViewDetails: true }, { returnFocus: request.returnFocus });
  }
}, { flush: "post" });
async function handleReminderResponded(payload = {}) {
  reminderRefreshVersion.value++;
  mergeResponseContext(payload);
  refreshTaskProcessRecords();
  // The response may contain only a receipt after an identical retry. Never
  // replace task content with that receipt or a partial process record.
  const id = String(payload.taskId || "");
  if (id && id === selectedTaskId.value && nodeDetailOpen.value && !nodeDetailEditDirty.value) {
    await loadTaskDetail({ id }, { force: true });
  }
  void loadWorkspace({ silent: true });
}
function dragPoolItem(payload) {
  dragTaskPoolItem(payload, personalPoolRecipient.value);
}
function previewPoolDrop(payload) {
  const recipient = payload.poolRecipient;
  if (treeInteractionBusy.value || viewingOtherPersonalWork.value || todoArchiveSelected.value
    || !poolReferenceSupported(recipient, payload.item) || !isPlaceablePoolItem(payload.item, recipient)) {
    clearCrossPaneCopy(); return null;
  }
  return mindMapCanvasRef.value?.previewExternalCopyDrop({ ...payload, sourceKind: "task",
    referenceTaskId: payload.item.task.id }) || null;
}
function acceptPoolDrop(payload) {
  const destination = previewPoolDrop(payload);
  clearCrossPaneCopy();
  if (destination) return arrangePoolItem(payload.item, destination, payload.poolRecipient);
  return false;
}
function dragTaskPoolItem(payload, recipient) {
  const other = viewPanes.get(props.paneMode ? "left" : "right");
  if (payload.phase === "cancel") { clearCrossPaneCopy(); other?.clearCrossPaneCopy?.(); return; }
  if (!poolReferenceSupported(recipient, payload.item) || treeInteractionBusy.value || !isPlaceablePoolItem(payload.item, recipient)) return;
  if (payload.phase === "start") {
    if (recipient.kind === "person") anchorTodoCalendarForTaskDrag({ date: taskPoolDate.value });
    return;
  }
  const transfer = { ...payload, poolRecipient: recipient };
  const local = previewPoolDrop(transfer);
  const remote = other?.previewPoolDrop?.(transfer);
  if (payload.phase !== "drop") return;
  clearCrossPaneCopy(); other?.clearCrossPaneCopy?.();
  if (local) void arrangePoolItem(payload.item, local, recipient);
  else if (remote) void other.acceptPoolDrop(transfer);
}
function acceptListReferenceDrop(payload, destination = previewCrossPaneCopy(payload)) {
  clearCrossPaneCopy();
  if (!destination || !workspace.value.documentStorageVersion || !workspace.value.crossViewReferences) return false;
  const target = taskReferenceDestination(destination);
  if (!target) return false;
  const { task, referenceTaskId } = payload;
  const day = destination.calendarDate;
  return writeTaskReference({ task: { id: referenceTaskId, version: task.version }, target,
    previewNodes: [{ ...task, taskId: referenceTaskId, isReference: true, isOriginal: false, children: [] }],
    targetId: destination.targetId || `todo-timeline:day:${day.slice(0, 7)}:${day}`,
    calendarDate: day || "", placement: target.placement });
}
function dragListReference(payload) {
  const other = viewPanes.get(props.paneMode ? "left" : "right");
  if (payload.phase === "cancel") { clearCrossPaneCopy(); other?.clearCrossPaneCopy?.(); return; }
  const referenceTaskId = String(payload.task?.taskId || payload.task?.entityId || "");
  if (!/^\d+$/.test(referenceTaskId) || payload.task.canViewDetails === false) return;
  const transfer = { ...payload, sourceKind: "task", referenceTaskId };
  if (payload.phase === "drop") {
    const destination = previewCrossPaneCopy(transfer);
    if (destination) void acceptListReferenceDrop(transfer, destination);
    else void other?.acceptListReferenceDrop?.(transfer);
  } else {
    previewCrossPaneCopy(transfer);
    other?.previewCrossPaneCopy?.(transfer);
  }
}
async function writeTaskReference(payload, { beforeApply } = {}) {
  if (!payload._queued && workspace.value.queuedTreeOperations) return enqueueTreeChange("task-reference", payload,
    { mode: "copy", kind: "task", previewNodes: payload.previewNodes, includeDescendants: false });
  if (mutationBlockedByUndo({ allowTaskQueue: payload._queued === true }) || nodeMoveBusy.value) return false;
  const { task, target, recipient } = payload;
  const context = createNodeMoveContext();
  nodeMoveBusy.value = true;
  try {
    const response = await taskApi.referenceAcrossViews({ sources: [{ kind: "task", id: task.id,
      taskVersion: task.version }], includeDescendants: false, ...target }, currentWriteContext());
    if (!nodeMoveContextIsCurrent(context)) { await refreshProjectionAfterStaleMove(); return true; }
    mergeResponseContext(response);
    if (!applyDocumentResponse(response, { beforeApply })) applyTimelineResponse(response);
    expandNodeDestination(payload.targetId);
    registerUndoFromResponse(response, "引用任务");
    if (recipient && !payload._queued) {
      if (recipient.kind === "department") await loadDepartmentWork();
      else { invalidateTaskPoolCache(); await loadTaskPool({ force: true }); }
    }
    return true;
  } catch (reason) {
    if (nodeMoveContextIsCurrent(context)) reportError(reason, "任务引用失败");
    return false;
  } finally { if (context.operation === nodeMoveOperation) nodeMoveBusy.value = false; }
}
function previewPoolReturn(payload) {
  if (!taskPoolVisible.value || !taskPoolRef.value?.containsPoint(payload.clientX, payload.clientY)) {
    taskPoolDropState.value = ""; return false;
  }
  taskPoolDropState.value = "invalid";
  return true;
}
function buildCanvasTreeRoot({ searchResults = [] } = {}) {
  if (!hasTodoTimeline.value) return treeRoot.value;
  const root = todoTimelineDayPickerTree(treeRoot.value, {
    monthKey: activeTodoTimelineMonth.value,
    weekKey: activeTodoTimelineWeek.value?.key,
    date: activeTodoTimelineDay.value?.date,
    memoSelected: todoMemoSelected.value,
    memoAlongsideTasks: contentTab.value !== "timeline",
    separateMemo: true,
    allSelected: todoAllSelected.value === true,
    masterSelected: todoMasterSelected.value,
    incomingSelected: todoIncomingSelected.value,
    archivedSelected: todoArchiveSelected.value,
    weekSelected: todoWeekSelected.value,
    searchResults,
    calendar: { start: activeTodoCalendarStart.value, days: todoCalendarDays.value, today: workflowDate.value,
      memoOption: workspace.value.personalUnifiedTree ? { id: MEMO_ROOT_ID, label: "备忘录" } : null,
      personId: personalWorkOwnerId.value, personOptions: workspace.value.personalWorkPeople,
      readOnly: viewingOtherPersonalWork.value,
      collectionCountsAvailable: !workspace.value.personalPlan || workspace.value.personalPlan.collection,
      years: workspace.value.personalPlanYears, unfinishedCounts: todoUnfinishedCounts.value },
  });
  return root;
}

function captureProjectionCollapseState(collapsedIds) {
  return {
    ...captureTaskMindMapCollapseState(treeRoot.value, collapsedIds),
    ...(hasTodoTimeline.value ? {
      timelineMonth: activeTodoTimelineMonth.value,
      timelineWeek: activeTodoTimelineWeek.value?.key || "",
      timelineDay: activeTodoTimelineDay.value?.date || "",
      memoSelected: todoMemoSelected.value,
      personalTaskMode: selectedPersonalTaskMode(),
      calendarStart: activeTodoCalendarStart.value,
    } : {}),
  };
}

function selectedPersonalTaskMode() {
  if (!hasTodoTimeline.value) return "";
  return todoMemoSelected.value ? "memo" : todoArchiveSelected.value ? "archived" : todoIncomingSelected.value ? "incoming"
    : todoMasterSelected.value ? "master" : todoAllSelected.value ? "all" : "";
}

function restorePersonalTaskCollapse(collapsedIds, owner, projectionKey) {
  personalTaskCollapseTree = treeRoot.value;
  personalTaskCollapseMode = selectedPersonalTaskMode();
  if (!personalTaskCollapseMode) return collapsedIds;
  const saved = loadTaskMindMapCollapseState(owner, `${projectionKey}:task-groups:${personalTaskCollapseMode}`);
  // A boundary date can occur in two months of the logical search tree.
  // Persist only the selected occurrence displayed on the canvas.
  const restored = restorePersonalTaskCollapsedIds(completeCanvasTreeRoot.value, collapsedIds, saved);
  // A newly saved label becomes collapsible as its first child is queued.
  // Keep the active archive editor's path open through that tree refresh.
  if (nodeRename.value.manualArchive && nodeRename.value.mode === "create") {
    const revealEditor = node => {
      if (node?.id === nodeRename.value.nodeId) return true;
      if (!(node?.children || []).some(revealEditor)) return false;
      restored.delete(node.id);
      return true;
    };
    revealEditor(completeCanvasTreeRoot.value);
  }
  return restored;
}

function revealSelectedTodoTimelineWeek(collapsedIds) {
  const next = new Set(collapsedIds);
  const selectedWeekId = `todo-timeline:week:${activeTodoTimelineMonth.value}:${activeTodoTimelineWeek.value?.key}`;
  const selector = findTreeBranch(treeRoot.value, TODO_TIMELINE_MONTH_ID);
  for (const week of selector?.children || []) {
    if (week.id === selectedWeekId) next.delete(week.id);
    else {
      next.add(week.id);
      for (const day of week.children || []) next.add(day.id);
    }
  }
  next.delete(TODO_TIMELINE_MONTH_ID);
  next.delete(TODO_TIMELINE_ROOT_ID);
  return next;
}

function revealSelectedTodoTimelineDay(collapsedIds) {
  const next = revealSelectedTodoTimelineWeek(collapsedIds);
  const month = activeTodoTimelineMonth.value;
  for (const day of activeTodoTimelineWeek.value?.days || []) {
    const id = `todo-timeline:day:${month}:${day.date}`;
    if (day.date === activeTodoTimelineDay.value?.date) next.delete(id);
    else next.add(id);
  }
  return next;
}

async function changeTodoTimelineDay({ date, contextMenu } = {}) {
  if (!calendarDate(date)) return;
  const projectionKey = activeProjectionKey();
  const monthKey = activeTodoTimelineMonth.value;
  const weekKey = activeTodoTimelineWeek.value?.key;
  if (!await prepareSurfaceNavigation()) return;
  if (disposed || inlineMetaEditor.value.open || loading.value
    || projectionKey !== activeProjectionKey() || monthKey !== activeTodoTimelineMonth.value
    || weekKey !== activeTodoTimelineWeek.value?.key) return;
  const navigation = surfaceNavigationSequence;
  if (!await ensurePersonalPlan({ date }) || navigation !== surfaceNavigationSequence
    || projectionKey !== activeProjectionKey()) return;
  todoTimelineMonth.value = date.slice(0, 7);
  todoTimelineWeek.value = activeTodoTimelineWeeks.value.find((week) => week.days.some((day) => day.date === date))?.key || "";
  todoTimelineDay.value = date;
  todoMemoSelected.value = false;
  todoAllSelected.value = false;
  todoIncomingSelected.value = false;
  todoWeekSelected.value = false;
  collapsedTaskIds.value = revealSelectedTodoTimelineDay(collapsedTaskIds.value);
  const id = `todo-timeline:day:${date.slice(0, 7)}:${date}`;
  const dayNode = findTreeBranch(treeRoot.value, id);
  selectTreeNode(id, dayNode);
  await nextTick();
  if (disposed || projectionKey !== activeProjectionKey() || todoTimelineDay.value !== date) return;
  await mindMapCanvasRef.value?.focusNodeControl?.(TODO_TIMELINE_ROOT_ID);
  if (contextMenu && dayNode) openNodeContextMenu({ ...contextMenu, node: dayNode, childCount: dayNode.children.length });
}

async function selectTodoMemo({ contextMenu } = {}) {
  if (!isPersonalWork.value || (!workspace.value.memoViewId && !workspace.value.personalUnifiedTree)) return;
  const projectionKey = activeProjectionKey();
  if (!await prepareSurfaceNavigation()) return;
  if (disposed || loading.value || inlineMetaEditor.value.open || projectionKey !== activeProjectionKey()) return;
  const navigation = surfaceNavigationSequence;
  if (!await ensurePersonalPlan({ collection: true }) || navigation !== surfaceNavigationSequence
    || projectionKey !== activeProjectionKey()) return;
  todoAllSelected.value = false;
  todoIncomingSelected.value = false;
  todoMemoSelected.value = true;
  todoWeekSelected.value = false;
  const node = currentMemoNode();
  if (!node) return;
  expandNodeDestination(node.id);
  selectTreeNode(node.id, node);
  await nextTick();
  await mindMapCanvasRef.value?.focusNodeControl?.(TODO_TIMELINE_ROOT_ID);
  if (contextMenu) openNodeContextMenu({ ...contextMenu, id: node.id, node, childCount: node.children.length });
}

function currentMemoNode() {
  if (!workspace.value.personalUnifiedTree) return withoutAutomaticMemoBranches(findTreeBranch(treeRoot.value, MEMO_ROOT_ID));
  const day = activeTodoTimelineDay.value?.date || workflowDate.value;
  const category = timelineStateForDate(day).categories.find((row) => row.defaultRole === "memo");
  return category ? withoutAutomaticMemoBranches(findTreeBranch(treeRoot.value,
    `todo-timeline:category:${activeTodoTimelineMonth.value}:${day}:${category.id}`)) : null;
}

async function selectPersonalWorkPerson(userId) {
  const target = String(userId || "");
  if (!isPersonalWork.value || !target || target === activePersonalViewUserId()
    || !workspace.value.personalWorkPeople.some((person) => person.id === target)) return;
  if (nodeDetailSaving.value || saving.value) return;
  if (!continueAfterTaskProcessClose(() => selectPersonalWorkPerson(userId))) return;
  if (nodeDetailEditDirty.value) {
    nodeDetailPendingNavigation.value = { personId: target };
    nodeDetailDiscardAction.value = "select-person";
    nodeDetailDiscardConfirmOpen.value = true;
    return;
  }
  if (!await prepareSurfaceNavigation({ waitForAllSaves: true })) return;
  const previous = activePersonalViewUserId();
  persistViewExitState();
  endMindMapSearchForNavigation();
  closeNodeDetail();
  closeNodeContextMenu();
  resetNodeRename();
  personalViewUserId.value = target;
  resetProjectionCollapse();
  if (!await loadWorkspace()) {
    personalViewUserId.value = previous;
    resetProjectionCollapse();
    await loadWorkspace();
  }
}

async function changePersonalTaskGroup(group) {
  if (!["active", "archived"].includes(group) || group === personalTaskGroup.value || !todoFullTreeSelected.value) return;
  const projectionKey = activeProjectionKey();
  const mode = selectedPersonalTaskMode();
  if (!await prepareSurfaceNavigation()) return;
  if (disposed || loading.value || inlineMetaEditor.value.open || mode !== selectedPersonalTaskMode()
    || projectionKey !== activeProjectionKey()) return;
  personalTaskGroup.value = group;
  const node = canvasTreeRoot.value.children.find((root) => root.timelineCalendar)?.children[0];
  if (node) selectTreeNode(node.id, node);
}

async function changeMyTaskFilter(change) {
  if (!todoFullTreeSelected.value || !hasTodoTimeline.value) return;
  const mode = selectedPersonalTaskMode();
  const key = Object.hasOwn(change || {}, "status") ? "status" : "horizon";
  const options = key === "status" ? PERSONAL_TASK_STATUSES : PERSONAL_TASK_HORIZONS;
  const value = change?.[key];
  if (!options.some((option) => option.value === value)
    || (todoMasterSelected.value && key === "horizon" ? planHorizon.value : myTaskFilters.value[key]) === value) return;
  const projectionKey = activeProjectionKey();
  if (!await prepareSurfaceNavigation()) return;
  if (disposed || loading.value || inlineMetaEditor.value.open || mode !== selectedPersonalTaskMode()
    || projectionKey !== activeProjectionKey()) return;
  if (todoMasterSelected.value && key === "horizon") planHorizon.value = value;
  else myTaskFilters.value = { ...myTaskFilters.value, [key]: value };
  const node = canvasTreeRoot.value.children.find((root) => root.timelineCalendar)?.children[0];
  if (node) selectTreeNode(node.id, node);
}

function revealMyTaskResult(nodeId) {
  if (todoFullTreeSelected.value && !findTreeBranch(canvasTreeRoot.value, nodeId)) {
    if (todoMasterSelected.value) planHorizon.value = "all";
    myTaskFilters.value = { status: "all", horizon: "all" };
  }
}

async function selectTodoAll({ contextMenu, summary = "" } = {}) {
  if (summary === "archived") return selectTodoArchived();
  const projectionKey = activeProjectionKey();
  if (!hasTodoTimeline.value || !await prepareSurfaceNavigation()) return false;
  if (disposed || loading.value || inlineMetaEditor.value.open || projectionKey !== activeProjectionKey()) return false;
  const navigation = surfaceNavigationSequence;
  if (!await ensurePersonalPlan({ collection: true }) || navigation !== surfaceNavigationSequence
    || projectionKey !== activeProjectionKey()) return false;
  const day = workflowDate.value;
  todoTimelineMonth.value = day.slice(0, 7);
  todoTimelineWeek.value = taskTimelineWeekForDate(day).key;
  todoTimelineDay.value = day;
  todoMemoSelected.value = false;
  todoIncomingSelected.value = false;
  todoAllSelected.value = "master";
  if (todoMasterSelected.value) planHorizon.value = "short";
  todoWeekSelected.value = false;
  collapsedTaskIds.value = revealSelectedTodoTimelineDay(collapsedTaskIds.value);
  const node = canvasTreeRoot.value.children.find((root) => root.id === TODO_TIMELINE_ROOT_ID)?.children[0];
  if (node) selectTreeNode(node.id, node);
  await nextTick();
  if (disposed || projectionKey !== activeProjectionKey() || !todoFullTreeSelected.value) return false;
  await mindMapCanvasRef.value?.focusNodeControl?.(TODO_TIMELINE_ROOT_ID);
  if (contextMenu && node) openNodeContextMenu({ ...contextMenu, node, childCount: node.children.length });
  return true;
}

async function selectTodoIncoming() {
  return selectTodoAll();
}

async function selectTodoArchived() {
  if (!await prepareSurfaceNavigation()) return false;
  emit("request-view-change", "archive");
  return true;
}

async function changeTodoTimelineSelection(monthKey, weekKey = "") {
  const month = todoTimelineMonths.value.find((month) => month.key === monthKey);
  if (!month || (weekKey && !month.weeks.some((week) => week.key === weekKey))) return;
  if (!await prepareSurfaceNavigation()) return;
  if (inlineMetaEditor.value.open || loading.value) return;
  todoTimelineMonth.value = monthKey;
  todoMemoSelected.value = false;
  todoAllSelected.value = false;
  todoIncomingSelected.value = false;
  todoWeekSelected.value = false;
  todoTimelineWeek.value = weekKey || activeTodoTimelineWeek.value?.key || "";
  todoTimelineDay.value = activeTodoTimelineDay.value?.date || "";
  collapsedTaskIds.value = revealSelectedTodoTimelineDay(collapsedTaskIds.value);
  const dayId = `todo-timeline:day:${monthKey}:${todoTimelineDay.value}`;
  selectTreeNode(dayId, findTreeBranch(treeRoot.value, dayId));
  closeNodeContextMenu();
  return true;
}

function changeTodoTimelineMonth(monthKey) {
  if (/^\d{4}-(0[1-9]|1[0-2])$/.test(monthKey)) browseTodoCalendar(calendarMonthStart(monthKey));
}

function browseTodoCalendar(start) {
  if (calendarDate(start)) todoCalendarStart.value = calendarWeekStart(start);
}

function anchorTodoCalendarForTaskDrag({ date } = {}) {
  if (hasTodoTimeline.value && calendarDate(date)) {
    browseTodoCalendar(shiftCalendarDate(calendarWeekStart(date), -14));
  }
}

async function arrangeTodoTask({ sourceId, date } = {}) {
  if (!hasTodoTimeline.value || !calendarDate(date) || loading.value || inlineMetaEditor.value.open
    || mutationBlockedByUndo({ allowTaskQueue: true })) return;
  // Calendar drops arrange occurrences, never edit the shared task's dates.
  // An old workspace response must not revive the retired date-patch fallback.
  if (!workspace.value.personalDailyArrangements) {
    showNotice("当前视图不支持日期安排，请刷新后重试");
    return;
  }
  // Wait for the destination revision before moving onto a date exposed by
  // a calendar scroll. An unloaded map can't supply the empty-map revision.
  const projection = activeProjectionKey(), session = sessionContextKey();
  if (!planCoversDay(workspace.value.personalPlan, date)
    && !await ensurePersonalPlan({ collection: todoFullTreeSelected.value, calendarStart: activeTodoCalendarStart.value,
      forceCalendar: true })) return;
  if (disposed || projection !== activeProjectionKey() || session !== sessionContextKey()
    || !planCoversDay(workspace.value.personalPlan, date)) return;
  const source = findTreeBranch(canvasTreeRoot.value, sourceId);
  if (source?.timelineDailyIncoming) return referenceDailyIncoming({ sourceId,
    targetId: `todo-timeline:day:${date.slice(0, 7)}:${date}`, calendarDate: date,
    operation: "timeline-incoming-reference", placement: "inside" });
  if (!timelineEditablePosition(source) || source?.optimisticPending || viewingOtherPersonalWork.value || treeInteractionBusy.value) return;
  const sourceDaily = !todoFullTreeSelected.value;
  if (sourceDaily && source.timelineDate === date) return;
  if (workspace.value.queuedTreeOperations) {
    const previewNodes = treePreviewRoots(canvasTreeRoot.value, [sourceId]);
    const calendarMove = { sourceDate: source.timelineDate, targetDate: date,
      sourceDailyArrangement: sourceDaily, sources: [timelineNodeReference(source)] };
    return enqueueTreeChange("calendar", { targetId: `todo-timeline:day:${date.slice(0, 7)}:${date}`, calendarMove }, {
      mode: sourceDaily ? "cut" : "copy", sourceId, kind: source.kind,
      includeDescendants: true, previewNodes,
    });
  }
  const context = createNodeMoveContext();
  nodeMoveBusy.value = true;
  try {
    const response = await taskApi.moveTodoTimelineNodes({ effectiveDate: date, sourceDate: source.timelineDate,
      ...timelineRevision(date, true), sourceDailyArrangement: sourceDaily,
      sourceRevision: timelineRevision(source.timelineDate, sourceDaily), sources: [timelineNodeReference(source)],
      target: { kind: "day" }, placement: "inside" });
    if (nodeMoveContextIsCurrent(context)) { applyTimelineResponse(response); registerUndoFromResponse(response, "移动日期安排"); }
    else await refreshProjectionAfterStaleMove();
  } catch (reason) {
    reportError(reason, "日期安排保存失败");
    if (reason?.code === "TODO_TIMELINE_CONFLICT") await loadWorkspace({ silent: true });
  } finally { if (context.operation === nodeMoveOperation) nodeMoveBusy.value = false; }
}

watch(todoTimelineDay, (date) => {
  if (calendarDate(date) && !calendarContains(activeTodoCalendarStart.value, date)) {
    todoCalendarStart.value = calendarMonthStart(date.slice(0, 7));
  }
});

async function changeTodoTimelineWeek({ date } = {}) {
  if (!calendarDate(date)) return;
  const projectionKey = activeProjectionKey();
  if (!await prepareSurfaceNavigation()) return;
  if (disposed || loading.value || inlineMetaEditor.value.open || projectionKey !== activeProjectionKey()) return;
  const navigation = surfaceNavigationSequence;
  if (!await ensurePersonalPlan({ date }) || navigation !== surfaceNavigationSequence
    || projectionKey !== activeProjectionKey()) return;
  const week = taskTimelineWeekForDate(date);
  // Keep a single month namespace for all seven days, including cross-month weeks.
  todoTimelineMonth.value = week.startDate.slice(0, 7);
  todoTimelineWeek.value = week.key;
  todoTimelineDay.value = week.startDate;
  todoMemoSelected.value = false;
  todoAllSelected.value = false;
  todoIncomingSelected.value = false;
  todoWeekSelected.value = true;
  const collapsed = revealSelectedTodoTimelineWeek(collapsedTaskIds.value);
  for (const day of activeTodoTimelineWeek.value?.days || []) {
    collapsed.delete(`todo-timeline:day:${todoTimelineMonth.value}:${day.date}`);
  }
  collapsedTaskIds.value = collapsed;
  const id = `todo-timeline:day:${todoTimelineMonth.value}:${week.startDate}`;
  selectTreeNode(id, findTreeBranch(treeRoot.value, id));
  await nextTick();
  if (disposed || projectionKey !== activeProjectionKey() || !todoWeekSelected.value) return;
  await mindMapCanvasRef.value?.focusNodeControl?.(TODO_TIMELINE_ROOT_ID);
}

async function showTodoTimelineToday() {
  if (!hasTodoTimeline.value) return;
  refreshWorkflowDateIfNeeded();
  const today = todoTimelineProjection.value.today;
  const monthKey = today.slice(0, 7);
  // A plan can be open on a different year or loaded without today's week.
  if (workspace.value.personalPlan) {
    await changeTodoTimelineDay({ date: today });
    if (todoTimelineDay.value === today) todoCalendarStart.value = calendarMonthStart(monthKey);
    return;
  }
  if (!await changeTodoTimelineSelection(monthKey, todoTimelineProjection.value.currentWeek?.key)) return;
  todoTimelineDay.value = today;
  todoCalendarStart.value = calendarMonthStart(monthKey);
  const timelineRoot = findTreeBranch(treeRoot.value, TODO_TIMELINE_ROOT_ID);
  collapsedTaskIds.value = todoTimelineTodayCollapsedIds(
    timelineRoot,
    collapsedTaskIds.value,
    `todo-timeline:day:${monthKey}:${today}`,
  );
  const dayId = `todo-timeline:day:${monthKey}:${today}`;
  selectTreeNode(dayId, findTreeBranch(treeRoot.value, dayId));
}

function initializeProjectionCollapse(projectionKey = activeProjectionKey()) {
  const normalizedKey = String(projectionKey || "");
  if (
    !normalizedKey
    || normalizedKey !== activeProjectionKey()
    || loadedProjectionKey.value !== normalizedKey
    || collapseInitializedProjectionKey === normalizedKey
    || (todoArchiveSelected.value && (!archiveAccessReady.value || !manualArchive.loaded.value))
  ) return;
  const owner = mindMapPreferenceOwner.value;
  const exitState = loadTaskViewExitState(owner, normalizedKey);
  const savedState = exitState?.collapse || (isPersonalWork.value
    ? loadPersonalWorkCollapseState(owner, normalizedKey)
    : loadTaskMindMapCollapseState(owner, normalizedKey));
  const retiredOutgoingSelection = isPersonalWork.value && savedState?.personalTaskMode === "outgoing";
  if (exitState && !taskLocationNavigationNodeId.value) {
    focusedViewBoardKey.value = exitState.pane.focusedBoardKey || "";
    taskViewModes.value = restoreTaskViewModes(taskViewModes.value, exitState.pane.viewModes,
      activeView.value, personalWorkOwnerId.value);
    viewBoardStates.value = exitState.pane.boards || {};
    if (isPersonalWork.value) restoreTaskPoolPaneState(exitState.pane.taskPool);
    treeZoom.value = exitState.pane.zoom;
    initialTreeViewport.value = retiredOutgoingSelection ? null : exitState.pane.viewport;
  }
  if (hasTodoTimeline.value) {
    // Date browsing re-enters at today; full-tree tabs restore their selected
    // mode and their own folding independently of the dated projection.
    const today = taskWorkflowTodayDateOnly();
    workflowDate.value = today;
    todoTimelineMonth.value = today.slice(0, 7);
    todoTimelineWeek.value = taskTimelineWeekForDate(today).key;
    todoTimelineDay.value = today;
    todoMemoSelected.value = activeView.value !== "personal"
      && (savedState?.memoSelected === true || savedState?.personalTaskMode === "memo");
    // Retired outgoing-summary state now opens the permanent task tree.
    todoAllSelected.value = activeView.value !== "personal" && !todoMemoSelected.value
      && ["master", "all", "incoming", "outgoing", "long"].includes(savedState?.personalTaskMode) ? "master" : false;
    personalTaskGroups.value = { all: "active", incoming: "active" };
    collectionTaskFilters.value = defaultCollectionFilters();
    todoIncomingSelected.value = false;
    todoWeekSelected.value = false;
    todoCalendarStart.value = calendarMonthStart(todoTimelineMonth.value);
  }
  const initialCollapsedIds = new Set(initialCollapsedTreeNodeIds(treeRoot.value));
  if (hasTodoTimeline.value) {
    const today = todoTimelineProjection.value.today;
    const monthKey = activeTodoTimelineMonth.value;
    const weekKey = activeTodoTimelineWeek.value?.key || "";
    [
      TODO_TIMELINE_MONTH_ID,
      weekKey ? `todo-timeline:week:${monthKey}:${weekKey}` : "",
      `todo-timeline:day:${monthKey}:${today}`,
    ].filter(Boolean).forEach((nodeId) => initialCollapsedIds.delete(nodeId));
  }
  const restoredCollapsedIds = restorePersonalTaskCollapse(restoreTaskMindMapCollapsedIds(
    treeRoot.value,
    initialCollapsedIds,
    savedState,
  ), owner, normalizedKey);
  if (hasTodoTimeline.value) {
    // Calendar cards are fixed open. Reveal today while keeping label/task
    // folding, including when older state folded a calendar card.
    todoTimelineDay.value = selectedTodoTimelineDay(activeTodoTimelineWeek.value?.days || [], {
      date: todoTimelineDay.value, monthKey: activeTodoTimelineMonth.value,
      collapsedIds: restoredCollapsedIds, today: workflowDate.value,
    })?.date || "";
    const revealed = revealSelectedTodoTimelineDay(restoredCollapsedIds);
    collapsedTaskIds.value = constrainTodoTimelineCollapsedIds(treeRoot.value, revealed);
  } else collapsedTaskIds.value = restoredCollapsedIds;
  collapseStateOwner = owner;
  collapseInitializedProjectionKey = normalizedKey;
  if (isPersonalWork.value) {
    saveTaskMindMapCollapseState(owner, normalizedKey,
      captureProjectionCollapseState(collapsedTaskIds.value));
  }
  if (exitState && !taskLocationNavigationNodeId.value) restorePaneSelection(exitState.pane);
  if (isPersonalWork.value && savedState?.personalTaskMode === "archived" && !taskLocationNavigationNodeId.value) {
    // Migrate the old calendar selection once; work-plan navigation stays dated.
    const archiveKey = `archive:${personalWorkOwnerId.value}`;
    if (!loadTaskMindMapCollapseState(owner, archiveKey) && !loadTaskViewExitState(owner, archiveKey)) {
      const isArchiveNode = id => id === ARCHIVE_ROOT_ID || /^archive-(label|record):/.test(id || "");
      const collapse = {
        expandedNodeIds: savedState.expandedNodeIds.filter(isArchiveNode),
        collapsedNodeIds: savedState.collapsedNodeIds.filter(isArchiveNode),
      };
      saveTaskMindMapCollapseState(owner, archiveKey, collapse);
      if (exitState) saveTaskViewExitState(owner, archiveKey, { collapse, pane: {
        ...exitState.pane, viewModes: {}, boards: {}, taskPool: undefined,
        collapsedIds: exitState.pane.collapsedIds.filter(isArchiveNode),
        selectedTreeNodeIds: exitState.pane.selectedTreeNodeIds.filter(isArchiveNode),
        selectedFixedRootId: isArchiveNode(exitState.pane.selectedFixedRootId) ? exitState.pane.selectedFixedRootId : "",
        selectedTaskId: "", selectedTaskNodeId: "", selectedCategoryId: "",
      } });
    }
    if (exitState) saveTaskViewExitState(owner, normalizedKey, { ...exitState,
      collapse: { ...exitState.collapse, personalTaskMode: "" } });
    nextTick(() => {
      if (!disposed && activeProjectionKey() === normalizedKey) emit("request-view-change", "archive");
    });
  }
}

function persistActiveWorkspaceView() {
  if (props.detailOnly) return;
  if (
    disposed || !props.sessionReady || !hasSessionIdentity(props.session)
    || (props.paneMode ? !props.paneActive : splitActive.value && focusedPane.value !== "left")
  ) return;
  saveTaskLastView(mindMapPreferenceOwner.value, mindMapView.value);
}

// View choice belongs to navigation, not to the asynchronous workspace or
// folding initialization. A quick exit must keep the tab already selected.
watch([activeView, focusedPane, splitActive, () => props.paneActive], persistActiveWorkspaceView, { flush: "post" });

// A synchronous watcher can re-enter when calendar focus closes another date.
// Track the committed state ourselves: Vue's old value can be the intermediate
// request with both dates open, causing the next click to reopen the wrong date.
let committedCollapsedTaskIds = collapsedTaskIds.value;
watch([collapsedTaskIds, () => hasTodoTimeline.value ? treeRoot.value : null, todoMemoSelected], ([collapsedIds]) => {
  const previousCollapsedIds = committedCollapsedTaskIds;
  committedCollapsedTaskIds = collapsedIds;
  // Save actual folding changes immediately, including recursive/focus-mode
  // actions. Reset and late responses must not overwrite another view/user.
  if (
    disposed || normalizedMindMapSearchTokens.value.length || !props.sessionReady || !collapseStateOwner
    || collapseStateOwner !== mindMapPreferenceOwner.value
    || collapseInitializedProjectionKey !== activeProjectionKey()
    || collapseInitializedProjectionKey !== loadedProjectionKey.value
  ) return;
  if (personalTaskCollapseTree !== treeRoot.value || personalTaskCollapseMode !== selectedPersonalTaskMode()) {
    const restored = restorePersonalTaskCollapse(collapsedIds, collapseStateOwner, collapseInitializedProjectionKey);
    if (restored.size !== collapsedIds.size || [...restored].some((id) => !collapsedIds.has(id))) {
      collapsedTaskIds.value = restored;
      return;
    }
  }
  if (hasTodoTimeline.value) {
    const constrained = constrainTodoTimelineCollapsedIds(treeRoot.value, collapsedIds, previousCollapsedIds, {
      weekSelectionId: todoWeekSelected.value
        ? `todo-timeline:week:${activeTodoTimelineMonth.value}:${activeTodoTimelineWeek.value?.key}` : "",
    });
    committedCollapsedTaskIds = constrained;
    if (constrained.size !== collapsedIds.size || [...constrained].some((id) => !collapsedIds.has(id))) {
      collapsedTaskIds.value = constrained;
      return;
    }
  }
  saveTaskMindMapCollapseState(
    collapseStateOwner,
    collapseInitializedProjectionKey,
    captureProjectionCollapseState(collapsedIds),
  );
  const taskMode = selectedPersonalTaskMode();
  if (taskMode) saveTaskMindMapCollapseState(
    collapseStateOwner,
    `${collapseInitializedProjectionKey}:task-groups:${taskMode}`,
    capturePersonalTaskCollapseState(completeCanvasTreeRoot.value, collapsedIds),
  );
}, { flush: "sync" });

// Browsing is independent of folding: update just its saved position without
// traversing the complete task tree for every wheel gesture.
watch(todoCalendarStart, () => {
  if (disposed || !props.sessionReady || !hasTodoTimeline.value || !collapseStateOwner
    || collapseStateOwner !== mindMapPreferenceOwner.value
    || collapseInitializedProjectionKey !== activeProjectionKey()
    || collapseInitializedProjectionKey !== loadedProjectionKey.value) return;
  const saved = loadTaskMindMapCollapseState(collapseStateOwner, collapseInitializedProjectionKey);
  if (saved) saveTaskMindMapCollapseState(collapseStateOwner, collapseInitializedProjectionKey,
    { ...saved, calendarStart: activeTodoCalendarStart.value });
});

function applyMindMapFocusMode(nodeId, { collapseFocusedNode = false } = {}) {
  if (activeView.value === TODO_TIMELINE_VIEW || !mindMapFocusMode.value) return false;
  const focusRoot = isPersonalWork.value
    ? treeRoot.value.children.find((root) => findTreeBranch(root, nodeId)) : treeRoot.value;
  if (!focusRoot || focusRoot.timelineProjection) return false;
  const focusedCollapsedIds = focusModeCollapsedTreeNodeIds(focusRoot, nodeId);
  if (!focusedCollapsedIds) return false;

  const next = new Set(focusedCollapsedIds);
  if (isPersonalWork.value) {
    for (const id of collapsedTaskIds.value) if (!findTreeBranch(focusRoot, id)) next.add(id);
  }
  if (collapseFocusedNode) next.add(String(nodeId));
  const current = collapsedTaskIds.value;
  if (
    current.size === next.size
    && [...next].every((collapsedId) => current.has(collapsedId))
  ) return true;
  collapsedTaskIds.value = next;
  return true;
}

// Search always indexes the complete tree, never its temporary path projection.
const searchableTreeRoot = computed(() => hasTodoTimeline.value ? withoutAutomaticMemoBranches(treeRoot.value) : treeRoot.value);
const todoTimelineSearchIndex = computed(() => {
  if (!hasTodoTimeline.value || !projectionIsCurrent.value) return [];
  const taskIds = new Set(workspace.value.todoTaskIds);
  return buildTodoTimelineSearchIndex(workspace.value.tasks.filter((task) => taskIds.has(task.id)
    && (workspace.value.personalMasterTree || taskBelongsToPersonalWork(task, personalWorkOwnerId.value))), workflowDate.value,
  { versions: workspace.value.todoTimelineVersions, today: workflowDate.value,
    dailyArrangements: workspace.value.personalDailyArrangements === true,
    masterTree: workspace.value.personalMasterTree === true,
    currentUserId: personalWorkOwnerId.value, includeIncoming: false });
});
const todoTimelineSearchResults = computed(() => normalizedMindMapSearchTokens.value.length
  ? searchTodoTimelineIndex(todoTimelineSearchIndex.value, normalizedMindMapSearchTokens.value) : []);
const mindMapSearchResults = computed(() => {
  if (hasTodoTimeline.value && todoFullTreeSelected.value) {
    return findMindMapSearchResults(completeCanvasTreeRoot.value, normalizedMindMapSearchTokens.value, tasksById.value);
  }
  const current = findMindMapSearchResults(searchableTreeRoot.value, normalizedMindMapSearchTokens.value, tasksById.value)
    .filter((result) => !result.nodeId.startsWith("todo-timeline:week:"));
  return hasTodoTimeline.value
    ? [...current.filter((result) => result.kind === "map" || result.ancestorIds.includes(MEMO_ROOT_ID)), ...todoTimelineSearchResults.value]
    : current;
});
const mindMapSearchListRoots = computed(() => {
  const roots = new Set();
  const visit = node => {
    if (node.taskViewMode === "list") roots.add(node.id);
    (node.children || []).forEach(visit);
  };
  visit(workflowFilteredCanvasTreeRoot.value);
  return new Map(mindMapSearchResults.value.flatMap(result => {
    const rootId = [result.nodeId, ...result.ancestorIds].find(id => roots.has(id));
    return rootId ? [[result.nodeId, { rootId, kind: result.kind }]] : [];
  }));
});
watch(() => normalizedMindMapSearchTokens.value.length > 0, async active => {
  // Path search is temporary. Restore the ordinary map's position when it is
  // cleared, and never persist the pruned layout as the user's resting view.
  if (active) {
    mindMapSearchViewport = { projection: activeProjectionKey(), zoom: treeZoom.value,
      viewport: mindMapCanvasRef.value?.captureViewport?.(selectedTreeNodeId.value),
      boards: JSON.parse(JSON.stringify(viewBoardStates.value)) };
    return;
  }
  const previous = mindMapSearchViewport;
  searchCollapsedTaskIds.value = null;
  mindMapSearchViewport = null;
  if (!previous || previous.projection !== activeProjectionKey()) return;
  viewBoardStates.value = boardStatesOutsideMindMapSearch(previous);
  treeZoom.value = previous.zoom;
  await nextTick();
  if (!disposed && !normalizedMindMapSearchTokens.value.length && previous.projection === activeProjectionKey()) {
    await mindMapCanvasRef.value?.restoreViewportAfterLayout?.(previous.viewport, selectedTreeNodeId.value);
  }
}, { flush: "sync" });
watch(mindMapSearchQuery, () => { searchCollapsedTaskIds.value = null; }, { flush: "sync" });
function boardStatesOutsideMindMapSearch(snapshot = mindMapSearchViewport) {
  const current = viewBoardStates.value;
  if (snapshot?.projection !== activeProjectionKey()) return current;
  const states = { ...(snapshot.boards || {}), ...current };
  for (const [id, saved] of Object.entries(snapshot.boards || {})) {
    const live = states[id];
    // Shrinking search results clamps DOM scrollTop. Keep that temporary scroll
    // separate, while preserving any intentional local filter changes.
    if (['subject', 'relationship', 'horizon', 'assignee', 'search', 'taskSearch'].every(key => (saved[key] || '') === (live[key] || ''))) {
      states[id] = { ...live, peopleScroll: saved.peopleScroll, columns: { ...saved.columns } };
    }
  }
  return states;
}
function endMindMapSearchForNavigation() {
  viewBoardStates.value = boardStatesOutsideMindMapSearch();
  // Navigation owns the next viewport. Do not let the clear-query watcher race
  // its explicit destination with an asynchronous restoration of the old map.
  mindMapSearchViewport = null;
  closeMindMapSearch({ refocus: false });
}
function canvasSearchNodeId(nodeId) {
  if (hasTodoTimeline.value && [TODO_TIMELINE_ROOT_ID, TODO_TIMELINE_MONTH_ID].includes(nodeId)) {
    return TODO_TIMELINE_ROOT_ID;
  }
  const listed = mindMapSearchListRoots.value.get(nodeId);
  // Text groups have no card in list mode. Highlight their containing root
  // without replacing the user's list with the editable tree.
  return listed && listed.kind !== "task" ? listed.rootId : nodeId;
}
const mindMapSearchMatchIds = computed(() => mindMapSearchResults.value.map((result) => canvasSearchNodeId(result.nodeId)));
const mindMapSearchCanvasCurrentId = computed(() => canvasSearchNodeId(mindMapSearchCurrentId.value));
const mindMapSearchCurrentIndex = computed(() => mindMapSearchResults.value.findIndex(
  (result) => result.nodeId === mindMapSearchCurrentId.value,
));
const mindMapSearchCounter = computed(() => (
  normalizedMindMapSearchTokens.value.length
    ? `${mindMapSearchCurrentIndex.value + 1}/${mindMapSearchResults.value.length}`
    : ""
));
const mindMapSearchStatus = computed(() => (
  mindMapSearchResults.value.length
    ? `第 ${mindMapSearchCurrentIndex.value + 1} 个，共 ${mindMapSearchResults.value.length} 个匹配节点`
    : "没有匹配的节点"
));

function clearMindMapSearch() {
  cancelMindMapSearchFocus();
  mindMapSearchQuery.value = "";
  mindMapSearchCurrentId.value = "";
}

function openMindMapSearch() {
  closeMindMapMoreSettings({ refocus: false });
  mindMapSearchOpen.value = true;
  nextTick(() => {
    mindMapSearchInputRef.value?.focus?.({ preventScroll: true });
    mindMapSearchInputRef.value?.select?.();
  });
}

function closeMindMapSearch({ refocus = true } = {}) {
  clearMindMapSearch();
  mindMapSearchOpen.value = false;
  if (refocus) nextTick(() => mindMapSearchTriggerRef.value?.focus?.({ preventScroll: true }));
}

function toggleMindMapSearch() {
  if (mindMapSearchOpen.value) closeMindMapSearch();
  else openMindMapSearch();
}

function openMindMapDisplaySettings() {
  focusSplitPane(props.paneMode ? "right" : "left");
  closeMindMapSearch({ refocus: false });
  closeNodeContextMenu();
  mindMapDisplaySettingsOpen.value = true;
}

watch([activeView, departmentViewId, contentTab], () => {
  closeMindMapMoreSettings({ refocus: false });
  mindMapDisplaySettingsOpen.value = false;
});

function closeMindMapMoreSettings({ refocus = true } = {}) {
  mindMapDisplaySettingsOpen.value = false;
  if (refocus) {
    nextTick(() => mindMapMoreSettingsTriggerRef.value?.focus?.({ preventScroll: true }));
  }
}

function persistMindMapPreferences() {
  saveTaskMindMapPreferences(mindMapPreferenceOwner.value, {
    focusMode: mindMapFocusMode.value,
    showGlobalMinimap: showGlobalMinimap.value,
    taskMode: taskMode.value,
    showTaskWorkflowState: showTaskWorkflowState.value,
    showTaskPlanningHorizon: showTaskPlanningHorizon.value,
    showTaskSource: showTaskSource.value,
    showTaskAssignee: showTaskAssignee.value,
    showTaskEstimatedCompletionDate: showTaskEstimatedCompletionDate.value,
    workflowFilterStates: mindMapWorkflowFilters.value,
  }, activeView.value);
}

function updateMindMapFocusModePreference(event) {
  if (activeView.value === TODO_TIMELINE_VIEW) return;
  mindMapFocusMode.value = event.currentTarget.checked === true;
  persistMindMapPreferences();
}

function updateGlobalMinimapPreference(event) {
  showGlobalMinimap.value = event.currentTarget.checked === true;
  persistMindMapPreferences();
}

function updateTaskModePreference(event) {
  taskMode.value = event.currentTarget.checked === true;
  persistMindMapPreferences();
}

function updateTaskWorkflowStatePreference(event) {
  showTaskWorkflowState.value = event.currentTarget.checked === true;
  persistMindMapPreferences();
}

function updateTaskPlanningHorizonPreference(event) {
  showTaskPlanningHorizon.value = event.currentTarget.checked === true;
  persistMindMapPreferences();
}

function updateTaskSourcePreference(event) {
  showTaskSource.value = event.currentTarget.checked === true;
  persistMindMapPreferences();
}

function updateTaskAssigneePreference(event) {
  showTaskAssignee.value = event.currentTarget.checked === true;
  if (
    !showTaskAssignee.value
    && inlineMetaEditor.value.open
    && inlineMetaEditor.value.field === "assignee"
    && inlineMetaEditor.value.source !== "titleMention"
  ) cancelInlineTaskMetaEditor({ restoreFocus: false });
  persistMindMapPreferences();
}

function updateTaskEstimatedCompletionDatePreference(event) {
  showTaskEstimatedCompletionDate.value = event.currentTarget.checked === true;
  if (
    !showTaskEstimatedCompletionDate.value
    && inlineMetaEditor.value.open
    && ["startDate", "estimatedCompletionDate"].includes(inlineMetaEditor.value.field)
  ) cancelInlineTaskMetaEditor({ restoreFocus: false });
  persistMindMapPreferences();
}

function hasBlockingTaskDialog(event) {
  if (event.target instanceof Element && event.target.closest('dialog[open], [role="dialog"], [role="alertdialog"]')) return true;
  return [...document.querySelectorAll('dialog[open], [role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"]')]
    .some(element => !element.closest('[aria-hidden="true"], [inert]') && element.getClientRects().length > 0);
}

function handleMindMapSearchShortcut(event) {
  if ((props.paneMode && !props.paneActive) || (!props.paneMode && splitActive.value && focusedPane.value === "right")) return;
  const key = String(event.key || "").toLowerCase();
  if (
    event.defaultPrevented
    || event.repeat
    || event.isComposing
    || event.keyCode === 229
    || event.altKey
    || event.shiftKey
    || (!event.ctrlKey && !event.metaKey)
    || (key !== "f" && event.code !== "KeyF")
    || contentTab.value !== "mindmap"
    || selectionAction.value || hasBlockingTaskDialog(event)
  ) return;
  event.preventDefault();
  openMindMapSearch();
}

function cancelMindMapSearchFocus() {
  window.clearTimeout(mindMapSearchFocusTimer);
  mindMapSearchFocusTimer = null;
}

async function locateMindMapSearchResult(
  result = mindMapSearchResults.value.find((item) => item.nodeId === mindMapSearchCurrentId.value),
) {
  if (
    disposed
    || !result
    || loading.value
    || !projectionIsCurrent.value
    || contentTab.value !== "mindmap"
  ) return;
  // Lists handle the matching card's highlight and internal scroll themselves.
  // Searching must not change root mode, folding, local filters or canvas pan.
  if (mindMapSearchListRoots.value.has(result.nodeId)) return;
  await nextTick();
  const canvas = mindMapCanvasRef.value;
  void canvas?.locateSearchResult?.(canvasSearchNodeId(result.nodeId), []);
}

function navigateMindMapSearch(direction = 1) {
  cancelMindMapSearchFocus();
  mindMapSearchCurrentId.value = nextMindMapSearchResultId(
    mindMapSearchResults.value,
    mindMapSearchCurrentId.value,
    direction,
  );
  locateMindMapSearchResult();
}

function handleMindMapSearchKeydown(event) {
  if (event.isComposing || event.keyCode === 229 || event.key !== "Enter") return;
  event.preventDefault();
  event.stopPropagation();
  navigateMindMapSearch(event.shiftKey ? -1 : 1);
}

function applyMindMapPreferences(preferences) {
  mindMapFocusMode.value = preferences?.focusMode === true;
  showGlobalMinimap.value = preferences?.showGlobalMinimap === true;
  taskMode.value = preferences?.taskMode === true;
  showTaskWorkflowState.value = preferences?.showTaskWorkflowState !== false;
  showTaskPlanningHorizon.value = preferences?.showTaskPlanningHorizon !== false;
  showTaskSource.value = preferences?.showTaskSource !== false;
  showTaskAssignee.value = preferences?.showTaskAssignee !== false;
  showTaskEstimatedCompletionDate.value = preferences?.showTaskEstimatedCompletionDate !== false;
  mindMapWorkflowFilters.value = normalizeMindMapWorkflowFilterStates(preferences?.workflowFilterStates);
}

watch([mindMapPreferenceOwner, activeView], ([owner, viewId]) => {
  closeMindMapMoreSettings({ refocus: false });
  mindMapDisplaySettingsOpen.value = false;
  applyMindMapPreferences(loadTaskMindMapPreferences(owner, viewId));
}, { immediate: true });

const unsubscribeMindMapPreferences = subscribeTaskMindMapPreferences(({ owner, viewId, preferences }) => {
  if (owner === mindMapPreferenceOwner.value && viewId === activeView.value) applyMindMapPreferences(preferences);
});

watch([contentTab], () => {
  if (contentTab.value !== "mindmap") {
    closeMindMapMoreSettings({ refocus: false });
  }
});

watch(
  [
    () => normalizedMindMapSearchTokens.value.join("\u0000"),
    () => mindMapSearchMatchIds.value.join("\u0000"),
    () => contentTab.value === "mindmap"
      && !loading.value
      && projectionIsCurrent.value,
  ],
  ([query, resultIds, ready], [previousQuery, previousResultIds, previouslyReady] = []) => {
    cancelMindMapSearchFocus();
    const results = mindMapSearchResults.value;
    if (!query || !results.length) {
      mindMapSearchCurrentId.value = "";
      return;
    }
    const previousId = mindMapSearchCurrentId.value;
    if (query !== previousQuery || !results.some((result) => result.nodeId === previousId)) {
      mindMapSearchCurrentId.value = results[0].nodeId;
    }
    if (ready && (
      !previouslyReady
      || query !== previousQuery
      || resultIds !== previousResultIds
      || previousId !== mindMapSearchCurrentId.value
    )) {
      mindMapSearchFocusTimer = window.setTimeout(() => {
        mindMapSearchFocusTimer = null;
        locateMindMapSearchResult();
      }, 180);
    }
  },
  { flush: "post" },
);

watch(treeRoot, (root) => {
  if (selectedFixedRootId.value && !findTreeBranch(root, selectedFixedRootId.value)) {
    selectedFixedRootId.value = "";
  }
  const nextSelectedIds = selectedTreeNodeIds.value.filter((id) => findTreeBranch(root, id));
  if (
    nextSelectedIds.length !== selectedTreeNodeIds.value.length
    || nextSelectedIds.some((id, index) => id !== selectedTreeNodeIds.value[index])
  ) {
    selectedTreeNodeIds.value = nextSelectedIds;
  }
});
const visualNodeByEntity = computed(() => {
  const nodes = new Map();
  const visit = (node) => {
    if (!node) return;
    if (node.entityId && ["category", "task"].includes(node.kind)) {
      const treeId = String(node.sourceId || node.id || "");
      if (treeId) nodes.set(treeId, node);
      if (node.kind === "category") nodes.set(`category:${node.entityId}`, node);
      else if (!nodes.has(`task-entity:${node.entityId}`)) {
        nodes.set(`task-entity:${node.entityId}`, node);
      }
    }
    (node.children || []).forEach(visit);
  };
  visit(treeRoot.value);
  return nodes;
});
const visualParentById = computed(() => {
  const parents = new Map();
  const visit = (node) => {
    (node?.children || []).forEach((child) => {
      parents.set(child.sourceId || child.id, node);
      visit(child);
    });
  };
  visit(treeRoot.value);
  return parents;
});

function treeAwareEntity(value, kind) {
  if (!value) return value;
  if (kind === "task") {
    const nodeId = String(value.nodeId || "");
    return (nodeId ? visualNodeByEntity.value.get(treeNodeId("task", nodeId)) : null)
      || visualNodeByEntity.value.get(`task-entity:${value.taskId || value.id}`)
      || value;
  }
  return visualNodeByEntity.value.get(`category:${value.id}`) || value;
}

function sameProjectedTree(left, leftKind, right, rightKind) {
  return sameTreeNamespace(
    treeAwareEntity(left, leftKind),
    treeAwareEntity(right, rightKind),
  );
}

function isTaskInReadOnlyCategory(task) {
  return Boolean(
    task?.isProjectionContext
    || task?.canCreateNode !== true,
  );
}

const parentOptions = computed(() => {
  const blocked = new Set();
  if (editorDraft.value.nodeId) {
    const childrenByParent = new Map();
    taskNodeEntries.value.forEach((task) => {
      if (!childrenByParent.has(task.parentNodeId)) childrenByParent.set(task.parentNodeId, []);
      childrenByParent.get(task.parentNodeId).push(task.nodeId);
    });
    const visit = (id) => {
      if (blocked.has(id)) return;
      blocked.add(id);
      (childrenByParent.get(id) || []).forEach(visit);
    };
    visit(editorDraft.value.nodeId);
  }
  return viewTasks.value
    .filter((task) => (
      task.nodeId !== editorDraft.value.nodeId
      && !blocked.has(task.nodeId)
      && (sameProjectedTree(task, "task", editorDraft.value, "task") || task.nodeId === editorDraft.value.parentId)
      && (!isTaskInReadOnlyCategory(task) || task.nodeId === editorDraft.value.parentId)
    ))
    .map((task) => ({
      id: task.nodeId,
      label: task.content || "未命名任务",
      categoryId: task.categoryId || "",
    }));
});

function currentWriteContext(task = null) {
  return writeContext({
    ...mapWriteContext(workspace.value),
    revision: workspace.value.revision,
    orgRevision: workspace.value.orgRevision,
    version: task?.version,
  });
}

function enqueueTaskEdit(task, payload, { baseline } = {}) {
  // Rendered occurrences use nodeId as `id`; business writes always use
  // taskId. Never let placement fields or a reference's rights replace the
  // shared task record in another pane.
  const taskId = String(task.taskId || task.id);
  const base = { ...(accessibleTasksById.value.get(taskId) || task.task || task),
    ...(taskDetailRecord.value?.id === taskId && Number(taskDetailRecord.value.version) >= Number(task.version)
      ? taskDetailRecord.value : {}),
    id: taskId, version: task.version };
  const optimistic = { ...payload };
  if ("participantUserIds" in payload) {
    optimistic.participants = payload.participantUserIds.map((id) => ({ userId: id,
      userName: allEmployees.value.find((person) => person.id === id)?.name
        || base.participants?.find((person) => person.userId === id)?.userName || id }));
  }
  if ("assigneeUserIds" in payload) {
    const assignees = payload.assigneeUserIds.map((id) => ({ userId: id,
      userName: allEmployees.value.find((person) => person.id === id)?.name || "" }));
    Object.assign(optimistic, { assignees, assigneeUserIds: assignees.map((person) => person.userId),
      assigneeUserNames: assignees.map((person) => person.userName),
      assigneeUserId: assignees[0]?.userId || "", assigneeUserName: assignees[0]?.userName || "" });
  }
  if ("assigneeDepartmentId" in payload) {
    optimistic.assigneeDepartmentId = String(payload.assigneeDepartmentId || "");
    optimistic.assigneeDepartmentName = allDepartments.value.find((department) => (
      department.id === optimistic.assigneeDepartmentId))?.name || "";
  }
  if ("recipients" in payload) {
    optimistic.recipients = payload.recipients.map((recipient) => ({ ...recipient,
      name: (task.recipients || []).find((old) => old.type === recipient.type && old.id === recipient.id)?.name
        || (recipient.type === "employee" ? allEmployees.value.find((person) => person.id === recipient.id)?.name : "") || "" }));
  }
  for (const key of ["startDate", "estimatedCompletionDate"]) {
    if (key in optimistic) optimistic[key] ||= "";
  }
  taskSaveQueue.enqueue({ task: base, payload, optimistic, baseline, getContext: () => currentWriteContext() });
  return taskSaveQueue.project(base);
}

function currentNodeWriteContext(node = null) {
  return writeContext({
    ...mapWriteContext(workspace.value),
    revision: workspace.value.revision,
    orgRevision: workspace.value.orgRevision,
    version: node?.nodeVersion ?? node?.version,
  });
}

function inlineTaskDateValue(value) {
  const raw = String(value || "").trim();
  const match = raw.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})/);
  return match
    ? `${match[1]}-${String(match[2]).padStart(2, "0")}-${String(match[3]).padStart(2, "0")}`
    : "";
}

function todayDateOnly() {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map(({ type, value }) => [type, value]));
  return `${values.year}-${values.month}-${values.day}`;
}

const inlineMetaFieldLabel = computed(() => (
  inlineMetaEditor.value.field === "assignee" ? "分配对象"
    : inlineMetaEditor.value.field === "startDate" ? "开始日期" : "要求完成日期"
));

function prepareInlineTaskAssignment(target, assignmentValue, { includeRecipients = false } = {}) {
  const assignment = parseInlineAssignmentValue(assignmentValue);
  if (!assignment.type || !assignment.id) {
    return { error: "请选择有效的部门或人员" };
  }
  const requiredType = taskAssignmentType(target);
  if (requiredType !== "either" && assignment.type !== requiredType) return { error: requiredType === "department"
    ? "公司任务只能分配给部门" : "部门和个人任务只能分配给人员" };
  if (assignment.type === "department") {
    if (!workspace.value.capabilities.departmentAssignment) return { error: "部门分配功能需配套发布后台后才能保存" };
    if (assignment.id === assignmentSourceDepartment(target)) return { error: "部门不能将任务分配给本部门" };
    const department = allDepartments.value.find((item) => item.id === assignment.id
      && item.selectable !== false && item.enabled !== false);
    if (!department) return { error: "所选部门不存在或已停用" };
    const recipients = includeRecipients && target?.originScope === "company"
      ? [{ type: "department", id: department.id, name: department.name }]
      : [...(target?.recipients || [])];
    return { assignment, assigneeUserId: "", assigneeDepartmentId: department.id,
      assigneeDepartmentName: department.name, recipients,
      payload: { assigneeUserIds: [], assigneeUserId: null, assigneeDepartmentId: department.id,
        ...(includeRecipients ? { recipients: recipients.map(({ type, id }) => ({ type, id })) } : {}) } };
  }
  const assigneeUserId = assignment.id;
  const recipients = (Array.isArray(target?.recipients) ? target.recipients : [])
    .map((recipient) => ({ ...recipient }));
  const employee = allEmployees.value.find((item) => item.id === assignment.id);
  if (!employee || employee.enabled === false) {
    return { error: "所选人员不存在或已停用" };
  }
  // Existing tasks assign people independently of legacy recipients. Creation
  // flows keep their original recipient defaults and explicit selections.
  if (includeRecipients && !recipients.some((recipient) => (
    recipient.type === "employee" && String(recipient.id) === assignment.id
  ))) {
    recipients.push({ type: "employee", id: employee.id, name: employee.name });
  }

  return {
    assignment,
    assigneeUserId,
    assigneeDepartmentId: "",
    assigneeDepartmentName: "",
    recipients,
    payload: {
      assigneeUserIds: assigneeUserId ? [assigneeUserId] : [],
      assigneeUserId: assigneeUserId || null,
      ...(workspace.value.capabilities.departmentAssignment ? { assigneeDepartmentId: null } : {}),
      ...(includeRecipients ? { recipients: recipients.map((recipient) => ({
        type: recipient.type,
        id: recipient.id,
      })) } : {}),
    },
  };
}

function failTitleMentionSave(draft, message) {
  const originalContent = String(draft.originalContent || "");
  const taskId = String(draft.taskId || "");
  inlineMetaEditor.value = blankInlineTaskMetaEditor();
  inlineMetaInteractionOpen.value = false;
  if (
    nodeRename.value.mode === "rename"
    && nodeRename.value.kind === "task"
    && nodeRename.value.entityId === taskId
  ) {
    nodeRename.value.value = originalContent;
    setInlineNodeRenameError(message, { selectAll: true });
    return;
  }
  showNotice(message);
}

function toggleTaskPlanningHorizon(target) {
  if (!target || isLabelNode(target) || target.canEditTask !== true || target.canEdit === false
    || target.isProjectionContext || viewingOtherPersonalWork.value || saving.value || taskSaveState.value.error
    || mutationBlockedByUndo({ allowTaskQueue: true })) return;
  enqueueTaskEdit(target, { planningHorizon: target.planningHorizon === "long" ? "short" : "long" });
}

function toggleTaskCompletionConfirmation(target) {
  if (!target || isLabelNode(target) || target.canEditTask !== true || target.canEdit === false
    || target.canEditCompletionConfirmation !== true
    || (target.workflowStage === "pending_confirmation" && target.pendingAction === "complete")
    || target.isProjectionContext || viewingOtherPersonalWork.value || saving.value || taskSaveState.value.error
    || workflowActionOpen.value || workflowActionSaving.value || workflowActionWaiting.value
    || taskTransferOpen.value || taskTransferSaving.value
    || mutationBlockedByUndo({ allowTaskQueue: true })) return;
  enqueueTaskEdit(target, { completionConfirmationRequired: target.completionConfirmationRequired !== true });
}

function openInlineTaskMetaEditor(payload = {}) {
  if (mutationBlockedByUndo({ allowTaskQueue: true })) return;
  if (["planningHorizon", "completionConfirmationRequired"].includes(payload.field)) {
    if (payload.phase !== "commit") return;
    const occurrence = parseTreeNodeId(payload.nodeId);
    const target = occurrence.kind === "task" ? projectedTaskByNodeId.value.get(occurrence.id) : null;
    if (!target || String(target.taskId || target.id) !== String(payload.entityId || "")) return;
    if (payload.field === "planningHorizon") toggleTaskPlanningHorizon(target);
    else toggleTaskCompletionConfirmation(target);
    return;
  }
  const dateField = ["startDate", "estimatedCompletionDate"].includes(payload.field);
  const field = dateField ? payload.field : "assignee";
  const phase = String(payload.phase || "open");
  const taskId = String(payload.entityId || "").trim();
  const titleRenameActive = (
    nodeRename.value.mode === "rename"
    && nodeRename.value.kind === "task"
    && nodeRename.value.entityId === taskId
  );
  // Metadata is edited on the clicked occurrence, independently of selection.
  // Do not select it first: that would also reset another task's detail draft.
  if (!taskId) return;
  const nodeId = String(payload.nodeId || treeNodeId("task", selectedTaskNodeId.value || taskId));

  if (field === "assignee" && phase === "commit") {
    const draft = inlineMetaEditor.value;
    if (!draft.open || draft.field !== "assignee" || draft.taskId !== taskId || draft.nodeId !== nodeId || draft.saving) return;
    handleInlineAssigneeChange(payload.value);
    return;
  }
  if (field === "assignee" && phase === "cancel") {
    const draft = inlineMetaEditor.value;
    if (!draft.open || draft.field !== "assignee" || draft.taskId !== taskId || draft.nodeId !== nodeId) return;
    cancelInlineTaskMetaEditor({ restoreFocus: payload.restoreFocus !== false });
    return;
  }

  const target = projectedTaskById.value.get(taskId)
    || workspace.value.tasks.find((task) => task.id === taskId)
    || null;
  if (!target || target.canEdit === false || target.isProjectionContext || viewingOtherPersonalWork.value) return;
  if (field === "assignee" && (!taskPermissionsMatchMode(target) || target.canTransferTask === false)) return;
  if (field === "estimatedCompletionDate" && target.canEditRequiredCompletionDate === false) return;

  const assignment = taskInlineAssignment(target);

  if (dateField && phase === "commit") {
    const draft = inlineMetaEditor.value;
    if (!draft.open || draft.field !== field || draft.taskId !== taskId || draft.nodeId !== nodeId || draft.saving) return;
    draft[field] = inlineTaskDateValue(payload.value);
    void saveInlineTaskMetaEditor();
    return;
  }
  if (dateField && phase === "blur") {
    const trigger = payload.trigger;
    queueMicrotask(() => {
      const draft = inlineMetaEditor.value;
      if (
        draft.open
        && draft.field === field
        && draft.taskId === taskId
        && draft.nodeId === nodeId
        && !draft.saving
        && document.activeElement !== trigger
      ) resetInlineTaskMetaEditor({ restoreFocus: titleRenameActive });
    });
    return;
  }

  inlineMetaInteractionOpen.value = true;
  if (
    dateField
    && inlineMetaEditor.value.open
    && inlineMetaEditor.value.field === field
    && inlineMetaEditor.value.taskId === taskId
    && inlineMetaEditor.value.nodeId === nodeId
  ) return;
  inlineMetaEditor.value = {
    ...blankInlineTaskMetaEditor(),
    open: true,
    field,
    taskId,
    nodeId,
    assignmentValue: assignment.value,
    originalAssignmentValue: assignment.value,
    startDate: inlineTaskDateValue(target.startDate),
    estimatedCompletionDate: inlineTaskDateValue(target.estimatedCompletionDate),
    baseline: JSON.parse(JSON.stringify(target)),
  };
}

function cancelInlineTaskMetaEditor({ restoreFocus = true } = {}) {
  if (inlineMetaEditor.value.saving) return;
  resetInlineTaskMetaEditor({ restoreFocus });
}

function handleInlineAssigneeChange(value) {
  const draft = inlineMetaEditor.value;
  if (!draft.open || draft.field !== "assignee" || draft.saving) return;
  const assignment = parseInlineAssignmentValue(value);
  if (!assignment.type || !assignment.id) {
    draft.error = "请选择有效的分配对象";
    return;
  }
  draft.assignmentValue = inlineAssignmentValue(assignment.type, assignment.id);
  void saveInlineTaskMetaEditor();
}

async function saveInlineTaskMetaEditor() {
  const draft = inlineMetaEditor.value;
  if (!draft.open || draft.saving || !draft.taskId) return;
  if (mutationBlockedByUndo({ allowTaskQueue: true })) return;
  const titleMention = draft.source === "titleMention";
  const taskId = draft.taskId;
  const target = projectedTaskById.value.get(taskId)
    || workspace.value.tasks.find((task) => task.id === taskId)
    || null;
  if (!target || target.canEdit === false || target.isProjectionContext) {
    const message = "当前任务已不可编辑，请刷新后重试";
    if (titleMention) failTitleMentionSave(draft, message);
    else draft.error = message;
    return;
  }

  const currentAssignment = taskInlineAssignment(target);
  const assignmentUpdate = draft.field === "assignee"
    ? prepareInlineTaskAssignment(target, draft.assignmentValue)
    : null;
  if (assignmentUpdate?.error) {
    if (titleMention) failTitleMentionSave(draft, assignmentUpdate.error);
    else draft.error = assignmentUpdate.error;
    return;
  }
  const nextAssignment = assignmentUpdate?.assignment || currentAssignment;
  const nextAssigneeUserId = assignmentUpdate?.assigneeUserId || "";
  const dateField = ["startDate", "estimatedCompletionDate"].includes(draft.field);
  const nextDate = dateField ? inlineTaskDateValue(draft[draft.field]) : "";
  const currentDate = dateField ? inlineTaskDateValue(target[draft.field]) : "";
  if (
    (!titleMention && draft.field === "assignee" && nextAssignment.value === currentAssignment.value)
    || (dateField && nextDate === currentDate)
  ) {
    resetInlineTaskMetaEditor({ restoreFocus: true });
    return;
  }

  const nextContent = titleMention ? normalizeTaskTitle(draft.content).trim() : "";
  if (titleMention && !nextContent) {
    failTitleMentionSave(draft, "请填写任务标题");
    return;
  }
  const updatePayload = draft.field === "assignee"
    ? {
      ...assignmentUpdate.payload,
      ...(titleMention ? { content: nextContent } : {}),
    }
    : { [draft.field]: nextDate || null };
  draft.saving = true;
  draft.error = "";
  if (titleMention) nodeRename.value.saving = true;
  try {
    const item = enqueueTaskEdit(target, updatePayload, { baseline: draft.baseline });
    const persistedTitle = item.content;
    if (nodeDetailEditing.value && nodeDetailEditKind.value === "task" && editorDraft.value.id === taskId) {
      const savedAssigneeIds = nextAssigneeUserId ? [nextAssigneeUserId] : [];
      if (draft.field === "assignee") {
        editorDraft.value.assigneeUserIds = savedAssigneeIds;
        editorDraft.value.assigneeDepartmentId = assignmentUpdate.assigneeDepartmentId || "";
        editorDraft.value.assigneeDepartmentName = assignmentUpdate.assigneeDepartmentName || "";
        if (titleMention) editorDraft.value.content = persistedTitle;
      } else editorDraft.value[draft.field] = nextDate;
      nodeDetailEditTarget.value = {
        ...nodeDetailEditTarget.value,
        writeContext: currentWriteContext(item),
        baseline: {
          ...(nodeDetailEditTarget.value.baseline || {}),
          ...(draft.field === "assignee"
            ? {
              assigneeUserIds: savedAssigneeIds,
              assigneeDepartmentId: assignmentUpdate.assigneeDepartmentId || "",
              ...(titleMention ? { content: persistedTitle } : {}),
            }
            : { [draft.field]: nextDate }),
        },
      };
      try {
        const snapshot = JSON.parse(nodeDetailEditSnapshot.value || "{}");
        if (draft.field === "assignee") {
          snapshot.assigneeUserIds = savedAssigneeIds;
          snapshot.assigneeDepartmentId = assignmentUpdate.assigneeDepartmentId || "";
          if (titleMention) snapshot.content = persistedTitle;
        }
        else snapshot[draft.field] = nextDate;
        nodeDetailEditSnapshot.value = JSON.stringify(snapshot);
      } catch {
        // Keep the previous snapshot so other unsaved detail changes are never
        // accidentally marked as saved if a legacy snapshot is malformed.
      }
    }
    if (titleMention) {
      const renameDraft = nodeRename.value;
      if (
        renameDraft.mode === "rename"
        && renameDraft.kind === "task"
        && renameDraft.entityId === taskId
      ) finishInlineNodeRename(renameDraft, taskId, nodeRenameSaveIntent());
      else resetInlineTaskMetaEditor({ restoreFocus: false });
    } else resetInlineTaskMetaEditor({ restoreFocus: true });
  } catch (reason) {
    draft.saving = false;
    const message = reason?.message || `${inlineMetaFieldLabel.value}保存失败，请重试`;
    if (titleMention) {
      failTitleMentionSave(draft, message);
      return;
    }
    if (dateField) {
      showNotice(message);
      resetInlineTaskMetaEditor({ restoreFocus: true });
      return;
    }
    draft.error = message;
  }
}

const canCreateCurrent = computed(() => {
  const capabilities = workspace.value.capabilities;
  if (activeView.value === "company") return capabilities.canCreateCompanyTask;
  if (activeView.value === "department") return capabilities.canCreateDepartmentTask;
  return capabilities.canCreatePersonalTask;
});
const canCreateRootCategory = computed(() => (
  workspace.value.capabilities.isCompanyAdmin
  || workspace.value.capabilities.canCreateRootCategory
));
const canCreateCategory = computed(() => (
  localProjectionRoot.value?.canCreateCategory === true
));
const canCreateTaskAtLocalRoot = computed(() => (
  canCreateCurrent.value && localProjectionRoot.value?.canCreateTask === true
));

function categoryCreationPlacement(
  parentId = "",
  parentHidden = false,
  rootTarget = null,
  parentNodeId = "",
) {
  if (parentHidden) return null;
  const normalizedParentId = String(parentId || "").trim();
  const normalizedParentNodeId = String(parentNodeId || "").trim();
  if (normalizedParentNodeId) {
    const parentTask = projectedTaskByNodeId.value.get(normalizedParentNodeId)
      || (String(rootTarget?.nodeId || "") === normalizedParentNodeId ? rootTarget : null);
    return parentTask?.canCreateNode === true
      ? {
        parentId: "",
        parentNodeId: normalizedParentNodeId,
        namespace: treeNamespace(parentTask),
      }
      : null;
  }
  if (!normalizedParentId) {
    const root = rootTarget?.fixedRoot
      ? rootTarget
      : writableRootForNamespace(rootTarget || localProjectionRoot.value);
    return root?.canCreateCategory === true
      ? { parentId: "", parentNodeId: "", namespace: treeNamespace(root) }
      : null;
  }
  const parent = projectedCategoryById.value.get(normalizedParentId);
  return parent?.canManage === true
    ? { parentId: parent.id, parentNodeId: "", namespace: treeNamespace(parent) }
    : null;
}

function contextCategoryCreationPlacement(kind, target, relation) {
  if (relation === "child") {
    if (kind === "map") return categoryCreationPlacement("", false, target);
    if (kind === "category" && target?.canManage === true) {
      return { parentId: target.id, parentNodeId: "", namespace: treeNamespace(target) };
    }
    if (kind === "task") {
      return categoryCreationPlacement("", false, target, target.nodeId);
    }
    return null;
  }
  if (relation !== "sibling") return null;
  if (kind === "category") {
    return categoryCreationPlacement(
      target.parentId,
      target.parentHidden,
      target,
      target.parentNodeId,
    );
  }
  if (kind === "task") {
    if (target.parentId) {
      return categoryCreationPlacement("", false, target, target.parentId);
    }
    if (target.categoryHidden) return null;
    return categoryCreationPlacement(target.categoryId, false, target);
  }
  return null;
}

function canCreateTaskUnder(parent, namespace = null) {
  if (!canCreateCurrent.value) return false;
  if (!parent) {
    const root = writableRootForNamespace(namespace || localProjectionRoot.value);
    return root?.canCreateTask === true;
  }
  if (parent.kind === "category") return parent.canManage === true;
  if (parent.kind === "task") return parent.canCreateNode === true;
  return false;
}

function contextTaskCreationPlacement(kind, target, relation) {
  let parent = null;
  let namespace = treeNamespace(target);
  if (relation === "child") {
    if (kind === "category") parent = { ...target, kind: "category" };
    else if (kind === "task") parent = { ...target, kind: "task" };
    else if (kind !== "map") return null;
  } else if (relation === "sibling") {
    if (kind === "category") {
      if (target.parentHidden) return null;
      if (target.parentId) {
        const parentCategory = projectedCategoryById.value.get(target.parentId);
        if (!parentCategory) return null;
        parent = { ...parentCategory, kind: "category" };
        namespace = treeNamespace(parentCategory);
      }
    } else if (kind === "task") {
      if (target.parentId) {
        const parentTask = projectedTaskByNodeId.value.get(target.parentId);
        if (!parentTask || !visibleTaskIds.value.has(parentTask.nodeId)) return null;
        parent = { ...parentTask, kind: "task" };
        namespace = treeNamespace(parentTask);
      } else if (target.categoryHidden) {
        return null;
      } else if (target.categoryId) {
        const parentCategory = projectedCategoryById.value.get(target.categoryId);
        if (!parentCategory) return null;
        parent = { ...parentCategory, kind: "category" };
        namespace = treeNamespace(parentCategory);
      }
    } else {
      return null;
    }
  } else {
    return null;
  }
  return canCreateTaskUnder(parent, namespace) ? { parent, namespace } : null;
}

const nodeContextTarget = computed(() => {
  const {
    kind, entityId, surface, taskId, treeId, timelineType,
  } = nodeContextMenu.value;
  if (String(treeId).startsWith("archive-") || treeId === ARCHIVE_ROOT_ID) return findTreeBranch(treeRoot.value, treeId);
  if (timelineType || (
    hasTodoTimeline.value && String(treeId).startsWith("task:todo-timeline:") && surface !== "detail"
  )) return findTreeBranch(treeRoot.value, treeId) || null;
  if (kind === "category") {
    return projectedCategoryById.value.get(entityId) || null;
  }
  if (kind === "task") {
    if (surface === "detail") {
      const task = selectedTask.value;
      return task && String(task.taskId || task.id || "") === taskId ? task : null;
    }
    return projectedTaskByNodeId.value.get(entityId) || null;
  }
  if (kind !== "map") return null;
  return projectionRootById.value.get(treeId)
    || findTreeBranch(treeRoot.value, treeId)
    || null;
});

const nodeContextMenuLabel = computed(() => (
  nodeContextSelectionIds.value.length > 1
    ? `已选 ${nodeContextSelectionIds.value.length} 个节点的整体操作`
    : nodeContextMenu.value.surface === "detail"
    ? "任务更多操作"
    : nodeContextMenu.value.surface === "branch"
      ? `${nodeContextMenu.value.title || "节点"}逐级展开与收起操作`
    : `${nodeContextMenu.value.title || "节点"}操作`
));

const nodeContextSelectionIds = computed(() => (
  nodeContextMenu.value.surface !== "detail"
    ? copySelectionIds(nodeContextMenu.value.treeId, false)
    : []
));

function selectedContentTasks(nodes) {
  const tasks = new Map();
  for (const node of nodes) {
    if (!node || node.kind !== "task" || isLabelNode(node) || node.quickCreatePending) continue;
    const task = tasksById.value.get(String(node.taskId || node.entityId || ""));
    if (task) tasks.set(task.id, task);
  }
  return [...tasks.values()];
}

function canGroupSelection(nodes, kind = "category") {
  if (!nodes.length || nodes.length > 100 || nodes.some((node) => !node || node.quickCreatePending || node.departmentGroup
    || node.fixedRoot || node.isProjectionContext)) return false;
  const parent = visualParentById.value.get(nodes[0].id);
  if (!parent || nodes.some((node) => visualParentById.value.get(node.id)?.id !== parent.id)) return false;
  if (nodes.every((node) => node.timelineProjection)) {
    return nodes.every(timelineEditablePosition)
      && nodes.every((node) => node.timelineDate === nodes[0].timelineDate)
      && (kind !== "task" || nodes.every((node) => !timelineIsPast(node)))
      && !parent.timelineUncategorized && !parent.timelineIncomingGroup;
  }
  if (nodes.some((node) => node.timelineProjection || node.kind !== "task" || node.virtual)) return false;
  const sources = localBatchTransferSources(nodes.map((node) => node.id), "move");
  if (!sources || sources.some((source) => source.sourceTreeKey !== sources[0].sourceTreeKey)) return false;
  // Personal department placement may visually group nodes from distinct trees.
  // A new shared label must never turn that private layout into a cross-tree move.
  const records = nodes.map((node) => projectedTaskByNodeId.value.get(parseTreeNodeId(node.id).id));
  const containerKey = (node) => `${node?.parentId || ''}:${node?.categoryId || ''}`;
  return records.every((node) => node && containerKey(node) === containerKey(records[0]))
    && (parent.kind === "map" ? (kind === "task" ? parent.canCreateTask === true : parent.canCreateCategory === true)
      : parent.kind === "task" ? parent.canCreateNode === true : parent.canManage === true);
}

function parentCreationOption(kind, nodes) {
  return { id: `create-parent-${kind}`, label: "父级",
    disabled: !canGroupSelection(nodes, kind) || workspaceMutationBusy.value || loading.value };
}

function addSelectionEditGroup(nodes, addGroup) {
  const tasks = selectedContentTasks(nodes);
  const allowed = tasks.length > 0 && tasks.length <= 100 && tasks.every((task) => task.canEditTask === true);
  const disabled = workspaceMutationBusy.value || loading.value;
  const actions = [];
  if (tasks.length) actions.push(
    { id: "batch-assignee", label: "设置负责人", icon: UserRound, disabled: disabled || !allowed },
    { id: "batch-dates", label: "设置日期", icon: Pencil, disabled: disabled || !allowed },
  );
  addGroup("selection-edit", "整体编辑", actions);
  if (["category", "task"].some((kind) => canGroupSelection(nodes, kind))) addGroup("selection-create", "新增节点", ["category", "task"].map((kind) => ({
    id: `create-child-${kind}`, label: kind === "category" ? "新增标签" : "新增任务",
    icon: kind === "category" ? FolderPlus : Plus, disabled: true,
    options: [
      { id: `create-child-${kind}`, label: "子级", disabled: true },
      { id: `create-sibling-${kind}`, label: "同级", disabled: true },
      parentCreationOption(kind, nodes),
    ],
  })), { framed: true });
}

function selectionConversion(nodes, displayType) {
  if (nodes.length < 2 || nodes.length > 100 || nodes.some((node) => !node || node.quickCreatePending
    || node.fixedRoot || node.departmentGroup || node.isProjectionContext)) return null;
  const dated = nodes.every((node) => node.timelineProjection);
  if (dated ? nodes.some((node) => !timelineEditablePosition(node) || node.timelineDate !== nodes[0].timelineDate)
    : nodes.some((node) => node.timelineProjection || node.virtual || node.kind !== "task")) return null;
  const changes = nodes.filter((node) => (node.kind === "task" && !isLabelNode(node) ? "task" : "label") !== displayType);
  if (!changes.length) return null;
  const allowed = changes.every((node) => {
    if (node.removalBlockedReason) return false;
    if (!dated) return node.canConvertNode === true && node.canEditTask === true;
    const taskId = node.timelineContentTaskId || (node.kind === "task" ? node.taskId || node.entityId : "");
    if (displayType === "task" && timelineIsPast(node)) return false;
    const task = taskId ? tasksById.value.get(String(taskId)) : null;
    return taskId ? task?.canEditTask === true && (node.isOriginal !== true || task.canDeleteTask === true)
      : displayType === "task";
  });
  return { changes, dated, allowed };
}

function addSelectionConversionGroup(nodes, addGroup) {
  const actions = ["task", "label"].flatMap((displayType) => {
    const plan = selectionConversion(nodes, displayType);
    return plan ? [{ id: `batch-to-${displayType}`, label: displayType === "task" ? "批量转为任务" : "批量转为标签",
      icon: displayType === "task" ? ListTodo : Type,
      disabled: !plan.allowed || workspaceMutationBusy.value || loading.value }] : [];
  });
  addGroup("selection-convert", "批量转换", actions);
}

async function convertSelection(ids, displayType) {
  if (mutationBlockedByUndo() || workspaceMutationBusy.value || loading.value) return;
  const nodes = ids.map((id) => findTreeBranch(treeRoot.value, id));
  const plan = selectionConversion(nodes, displayType);
  if (!plan?.allowed) return;
  const context = createNodeMoveContext();
  const conversionContext = deletionContext();
  nodeMoveBusy.value = true;
  let committed = false;
  try {
    const day = nodes[0].timelineDate;
    const taskVersions = taskConversionVersions(plan.changes, tasksById.value);
    const response = plan.dated
      ? await taskApi.actOnTodoTimelineNodes({ action: "convert", displayType, effectiveDate: day,
        sources: plan.changes.map(timelineNodeReference), taskVersions, ...timelineRevision(day), ...currentWriteContext(),
        dayTaskIds: [...new Set(todoTimelineTaskPlacements.value.filter((node) => node.timelineDate === day).map((node) => node.taskId))] })
      : await taskApi.convertSelectedNodes(localBatchTransferSources(plan.changes.map((node) => node.id), "move"), displayType,
        { ...currentWriteContext(), taskVersions });
    committed = true;
    if (!nodeMoveContextIsCurrent(context)) { await refreshProjectionAfterStaleMove(); return; }
    if (!plan.dated) mergeResponseContext(response);
    registerUndoFromResponse(response, "切换节点形态");
    let nextIds = ids;
    if (plan.dated) {
      const roots = responseEnvelope(response).roots || [];
      const collapsed = new Set(collapsedTaskIds.value);
      nextIds = nodes.map((node) => {
        if (!plan.changes.includes(node)) return node.id;
        const source = timelineNodeReference(node);
        const ref = roots.find((row) => row.sourceKind === source.kind && String(row.sourceId) === source.id);
        if (!ref) return node.id;
        const month = node.id.match(/^(?:task:)?todo-timeline:(?:category:)?(\d{4}-\d{2}):/)?.[1] || day.slice(0, 7);
        const nextId = displayType === "task" ? `task:todo-timeline:${month}:${day}:node:${ref.id}`
          : `todo-timeline:category:${month}:${day}:${ref.id}`;
        if (collapsed.has(node.id)) collapsed.add(nextId);
        else collapsed.delete(nextId);
        return nextId;
      });
      collapsedTaskIds.value = collapsed;
      await reconcileTimelineConversion(response, context);
    } else if (!await refreshTaskSurfaces()) {
      showNotice("转换已保存，但页面刷新失败，请手动刷新", "warning");
    }
    await nextTick();
    if (!nodeMoveContextIsCurrent(context)) return;
    applyTreeNodeSelection({ ids: nextIds });
    emit("updated", workspace.value);
  } catch (reason) {
    if (!nodeMoveContextIsCurrent(context)) return;
    if (committed) showNotice("转换已保存，但页面刷新失败，请手动刷新", "warning");
    else await reportConversionError(reason, "批量转换失败", conversionContext);
  } finally {
    if (context.operation === nodeMoveOperation) nodeMoveBusy.value = false;
  }
}

function cancelNodeCut() {
  if (nodeClipboard.value.mode === "cut" && !nodeMoveBusy.value) resetNodeClipboard();
}

function openSelectionAction(actionId, ids, trigger) {
  if (workspaceMutationBusy.value || undoBusy.value || loading.value || nodeDetailEditDirty.value
    || nodeRename.value.nodeId || inlineMetaEditor.value.open) return;
  const nodes = ids.map((id) => findTreeBranch(treeRoot.value, id));
  const groupKind = actionId === "create-parent-task" ? "task" : "category";
  const mode = actionId.startsWith("create-parent-") ? "group" : actionId === "batch-assignee" ? "assignee" : "dates";
  const tasks = selectedContentTasks(nodes);
  if (mode === "group" ? !canGroupSelection(nodes, groupKind)
    : !tasks.length || tasks.length > 100 || tasks.some((task) => task.canEditTask !== true)) return;
  const day = nodes[0]?.timelineProjection ? nodes[0].timelineDate : "";
  selectionActionReturnFocus.value = trigger || null;
  selectionActionError.value = "";
  selectionActionBlocked.value = false;
  selectionActionDirty.value = false;
  selectionAction.value = {
    mode, ids, day, displayType: groupKind === "task" ? "task" : "label", context: currentWriteContext(),
    count: mode === "group" ? nodes.length : tasks.length,
    skippedCount: nodes.filter((node) => !node || node.kind !== "task" || isLabelNode(node)).length,
    tasks: tasks.map((task) => ({ id: task.id, version: task.version })),
    canEditRequiredCompletionDate: tasks.every(task => task.canEditRequiredCompletionDate !== false),
    sources: mode !== "group" ? [] : day ? nodes.map(timelineNodeReference) : localBatchTransferSources(ids, "move"),
    ...(day ? { timelineContext: timelineRevision(day), fullTree: todoFullTreeSelected.value,
      dayTaskIds: [...new Set(todoTimelineTaskPlacements.value.filter((node) => node.timelineDate === day).map((node) => node.taskId))] } : {}),
  };
}

function closeSelectionAction() {
  if (selectionActionBusy.value) return;
  selectionAction.value = null;
  selectionActionDirty.value = false;
}

async function submitSelectionAction(values) {
  const action = selectionAction.value;
  if (!action || selectionActionBusy.value || selectionActionBlocked.value || workspaceMutationBusy.value || undoBusy.value) return;
  const context = createNodeMoveContext();
  const undoTicket = createUndoRegistrationTicket();
  selectionActionBusy.value = true;
  nodeMoveBusy.value = true;
  selectionActionError.value = "";
  let committed = false;
  try {
    let response;
    if (values.assigneeDepartmentId && !workspace.value.capabilities.departmentAssignment) {
      selectionActionError.value = "部门分配功能需配套发布后台后才能保存";
      return;
    }
    if (action.mode !== "group") response = await taskApi.updateSelectedTasks(action.tasks, values, action.context);
    else if (action.day) response = await taskApi.actOnTodoTimelineNodes({ action: "group", name: values.name,
      displayType: action.displayType, fullTree: action.fullTree,
      effectiveDate: action.day, sources: action.sources, dayTaskIds: action.dayTaskIds,
      ...action.context, ...action.timelineContext });
    else response = await taskApi.groupSelectedNodes(action.sources, values.name, action.context, action.displayType);
    committed = true;
    if (!nodeMoveContextIsCurrent(context)) { await refreshProjectionAfterStaleMove(); return; }
    mergeResponseContext(response);
    const envelope = responseEnvelope(response);
    if (action.mode !== "group") {
      for (const task of envelope.items || envelope.tasks || []) upsertTaskProjection(task, { insertIfMissing: false });
    }
    applyDocumentResponse(response);
    selectionAction.value = null;
    selectionActionDirty.value = false;
    let groupId = "";
    if (action.mode === "group" && action.day) {
      applyTimelineResponse(response);
      registerUndoFromResponse(response, action.displayType === "task" ? "新建父任务" : "新建父标签", undoTicket);
      groupId = action.displayType === "task"
        ? `task:todo-timeline:${activeTodoTimelineMonth.value}:${action.day}:node:${envelope.roots?.[0]?.id}`
        : `todo-timeline:category:${activeTodoTimelineMonth.value}:${action.day}:${envelope.roots?.[0]?.id}`;
    } else {
      if (action.mode === "group") registerUndoFromResponse(response, action.displayType === "task" ? "新建父任务" : "新建父标签", undoTicket);
      else clearUndoAction();
      const refreshed = action.mode !== "group" && envelope.documentStorageVersion
        ? true : await refreshTaskSurfaces();
      if (!refreshed) showNotice("修改已保存，但页面刷新失败，请手动刷新", "warning");
      if (action.mode === "group") groupId = treeNodeId("task", envelope.nodeId);
    }
    if (groupId && findTreeBranch(treeRoot.value, groupId)) {
      const collapsed = new Set(collapsedTaskIds.value);
      collapsed.delete(groupId);
      collapsedTaskIds.value = collapsed;
      selectTreeNode(groupId, findTreeBranch(treeRoot.value, groupId));
      await nextTick();
      await mindMapCanvasRef.value?.focusNodeControl?.(groupId);
    }
    emit("updated", workspace.value);
  } catch (reason) {
    if (!nodeMoveContextIsCurrent(context)) return;
    if (committed) {
      selectionAction.value = null;
      selectionActionDirty.value = false;
      showNotice("修改已保存，但页面刷新失败，请手动刷新", "warning");
    } else {
      const uncertain = !reason?.status || Number(reason.status) >= 500;
      selectionActionBlocked.value = uncertain || Number(reason.status) === 409;
      selectionActionError.value = uncertain ? "无法确认保存结果，请关闭窗口并刷新核对，避免重复操作。"
        : reason?.message || "保存失败，请重试";
    }
  } finally {
    selectionActionBusy.value = false;
    if (context.operation === nodeMoveOperation) nodeMoveBusy.value = false;
  }
}

const nodeContextActionGroups = computed(() => {
  const menu = nodeContextMenu.value;
  const target = nodeContextTarget.value;
  if (!menu.open || !target) return [];

  const groups = [];
  const addGroup = (id, label, actions, { framed = false, tone = "default" } = {}) => {
    if (menu.surface === "list") {
      actions = actions.filter(action => ["detail", "cycle-toggle", "copy-current", "copy-subtree",
        "reference-current", "reference-subtree"].includes(action.id));
    }
    if (actions.length) groups.push({ id, label, actions, framed, tone });
  };
  const addCycleSwitch = () => {
    if (target.kind !== "task" || isLabelNode(target) || target.isProjectionContext || target.detailsRedacted) return;
    addGroup("cycle", "任务周期", [{ id: "cycle-toggle", label: "切换形态", icon: RotateCcw,
      horizon: target.planningHorizon === "long" ? "long" : "short",
      disabled: viewingOtherPersonalWork.value || target.canEditTask !== true || target.canEdit === false
        || saving.value || Boolean(taskSaveState.value.error) }]);
  };

  if (target.manualArchive) {
    if (target.archiveRecordId && target.canViewDetails) addGroup("archive-detail", "归档快照", [{ id: "archive-detail", label: "详情", icon: Eye }]);
    if (manualArchive.editable.value && menu.surface !== "branch") {
      if (target.canCreateCategory) addGroup("archive-label", "归档标签", [{ id: "archive-label-child", label: "新增分类", icon: FolderPlus,
        options: target.archiveLabelId ? [{ id: "archive-label-child", label: "子级", shortcut: "Tab" },
          { id: "archive-label-sibling", label: "同级", shortcut: "Enter" }] : null }]);
      if (!target.fixedRoot && !target.archiveSystemRole) {
        if (target.archiveTrashed) addGroup("archive-restore", "恢复归档", [{ id: "archive-restore", label: "恢复", icon: Undo2 }]);
        addGroup("archive-delete", "删除归档", [{ id: "archive-delete",
          label: target.archiveTrashed ? "彻底删除" : "移入回收站", icon: Trash2, tone: "danger" }]);
      }
    }
    return groups;
  }

  if (nodeContextSelectionIds.value.length > 1) {
    if (menu.surface === "branch") return groups;
    const ids = nodeContextSelectionIds.value;
    const branches = ids.map((id) => findTreeBranch(treeRoot.value, id));
    addSelectionConversionGroup(branches, addGroup);
    addSelectionEditGroup(branches, addGroup);
    if (branches.every((node) => node?.timelineProjection) && menu.surface !== "branch") {
      addTimelineClipboardGroup(branches, addGroup);
      addGroup("danger", "删除操作", [{ id: "delete-selection", label: "删除/移除全部", icon: Trash2,
        tone: "danger", disabled: !canDeleteNodeSelection(branches) || workspaceMutationBusy.value }], { tone: "danger" });
      return groups;
    }
    const transferable = branches.every((node) => node && !node.virtual && !node.isProjectionContext
      && !node.timelineProjection && !node.timelineType && ["category", "task"].includes(node.kind));
    const canCopy = transferable && Boolean(localBatchTransferSources(ids, "copy"));
    const canCut = transferable && Boolean(localBatchTransferSources(ids, "move"));
    const isTask = (node) => node?.kind === "task" && !isLabelNode(node);
    const containsTask = (node) => isTask(node) || (node?.children || []).some(containsTask);
    const allReference = canCopy && branches.some(containsTask);
    if (menu.surface !== "branch") {
      addGroup("clipboard", "整体剪贴板操作", [{
        id: "copy-subtree", label: "复制", icon: Copy, disabled: !canCopy,
        options: [
          { id: "copy-current", label: "当前", disabled: true },
          { id: "copy-subtree", label: "全级", disabled: !canCopy, shortcut: "Ctrl+C" },
        ],
      }, {
        id: "reference-subtree", label: "引用", icon: Link2,
        disabled: !allReference,
        options: [
          { id: "reference-current", label: "当前", disabled: true },
          { id: "reference-subtree", label: "全级", disabled: !allReference },
        ],
      }, { id: "cut", label: "剪切", icon: Scissors, shortcut: "Ctrl+X", disabled: !canCut,
        options: [{ id: "cut", label: "全级", shortcut: "Ctrl+X", disabled: !canCut }] }], { framed: true });
    }
    addGroup("danger", "删除操作", [{ id: "delete-selection", label: "删除/移除全部", icon: Trash2,
      tone: "danger", disabled: !canDeleteNodeSelection(branches) || workspaceMutationBusy.value }], { tone: "danger" });
    return groups;
  }

  if (menu.surface === "detail") {
    const detailActions = [];
    const canRemoveNode = canDeleteCurrentTaskNode(target);
    const canDeleteTask = target.canDeleteTask === true;
    if (canRemoveNode || canDeleteTask) detailActions.push({
      id: "delete-task",
      label: taskDeleteActionLabel(target),
      icon: Trash2,
      tone: "danger",
      disabled: saving.value,
      title: canRemoveNode && canDeleteTask
        ? "移除当前位置，或删除本体并将引用转为文本"
        : canRemoveNode ? "仅可移除当前引用位置" : "删除本体，引用转为文本",
    });
    addGroup("detail-danger", "更多操作", detailActions, { tone: "danger" });
    return groups;
  }

  if (menu.surface === "branch") {
    if (
      target.timelineProjection
        ? isTodoTimelineTimeNode(target) || target.id === TODO_TIMELINE_ROOT_ID
        : mindMapFocusMode.value
    ) return groups;
    addGroup("branch", "逐级展开与收起", [
      { id: "expand-descendants", label: "展开逐级", icon: ChevronsUpDown },
      { id: "collapse-descendants", label: "收起逐级", icon: ChevronsDownUp },
    ]);
    return groups;
  }

  const singleBranch = findTreeBranch(treeRoot.value, menu.treeId);

  if (target.timelineProjection) {
    if (target.kind === "task") {
      addGroup("detail", "详情操作", [{ id: "detail", label: "详情", icon: Eye }]);
      addCycleSwitch();
    }
    if (target.timelineOutgoingEntry) return groups;
    if (timelineEditablePosition(target)) {
      const editable = target.kind !== "task" || target.canEditTask === true;
      const contentEditable = !target.timelineContentTaskId
        || tasksById.value.get(target.timelineContentTaskId)?.canEditTask === true;
      const originalEditable = target.isOriginal !== true || target.canDeleteTask === true
        || tasksById.value.get(String(target.timelineContentTaskId || target.taskId || target.entityId))?.canDeleteTask === true;
      if (editable && contentEditable && originalEditable) addGroup("edit", "节点操作", [
        { id: target.kind === "task" ? "timeline-to-label" : "timeline-to-task",
          label: target.kind === "task" ? "转为标签" : "转为任务", icon: target.kind === "task" ? Type : ListTodo,
          disabled: Boolean(target.removalBlockedReason) || (target.kind !== "task" && timelineIsPast(target)),
          title: target.removalBlockedReason },
      ], { framed: true });
    }
    if (!viewingOtherPersonalWork.value && (target.timelineType === "day" || target.timelineMemoRoot
      || (isPersonalTaskGroup(target) && target.timelineTaskGroup === "active" && !target.timelineIncomingGroup)
      || (target.timelineType === "task-horizon-group" && target.timelineTaskGroup === "active"
        && ["short", "all"].includes(target.timelineTaskHorizon) && !target.timelineIncomingGroup)
      || timelineEditablePosition(target))) {
      addGroup("timeline-create", "新增节点", ["category", "task"].map((kind) => ({
        id: `create-timeline-${kind}`, label: kind === "category" ? "新增标签" : "新增任务",
        disabled: kind === "task" && timelineIsPast(target),
        icon: kind === "category" ? FolderPlus : Plus,
        options: target.timelineMemoRoot || ["day", "task-horizon-group"].includes(target.timelineType) || isPersonalTaskGroup(target) ? null : [
          { id: `create-timeline-${kind}-child`, label: "子级", disabled: kind === "task" && timelineIsPast(target), shortcut: kind === shortcutCreateKind.value ? "Tab" : undefined },
          { id: `create-timeline-${kind}-sibling`, label: "同级", disabled: kind === "task" && timelineIsPast(target), shortcut: kind === shortcutCreateKind.value ? "Enter" : undefined },
          parentCreationOption(kind, [singleBranch]),
        ],
      })), { framed: true });
    }
    addTimelineClipboardGroup([target], addGroup);
    if (target.kind === "task") {
      if (canDeleteCurrentTaskNode(target) || target.canDeleteTask === true || target.removalBlockedReason) {
        addGroup("danger", "删除操作", [{ id: "delete-task", label: taskDeleteActionLabel(target), icon: Trash2,
          tone: "danger", disabled: workspaceMutationBusy.value || Boolean(target.removalBlockedReason),
          title: target.removalBlockedReason }], { tone: "danger" });
      }
    } else if (timelineEditablePosition(target)) addGroup("danger", "移除操作", [{
      id: "delete-timeline-category", label: "删除本标签", icon: Trash2, tone: "danger",
    }], { tone: "danger" });
    return groups;
  }

  if (menu.kind === "task" && !isLabelNode(target)) {
    addGroup("detail", "详情操作", [{ id: "detail", label: "详情", icon: Eye }]);
    addCycleSwitch();
  }
  if (target.departmentGroup && target.canManagePermissions) {
    addGroup("department-permissions", "部门权限", [{ id: "department-permissions", label: "设置部门权限", icon: ShieldCheck }]);
  }
  if (canManageCompanyRootPermissions(target)) {
    addGroup("company-permissions", "公司任务权限", [{
      id: "company-permissions", label: "权限管理", icon: ShieldCheck,
      disabled: departmentPermissionBusy.value,
    }]);
  }
  if (target.departmentGroup) {
    addGroup("department-visibility", "个人显示", [{
      id: "hide-department", label: "隐藏部门", icon: EyeOff,
      disabled: departmentPreferenceBusy.value || workspaceMutationBusy.value || undoBusy.value || loading.value,
    }]);
  }
  if (menu.kind === "task" && target.canEditTask === true && !target.isProjectionContext) {
    const actions = [];
    if ((target.canConvertNode === true || target.removalBlockedReason) && !target.timelineProjection) {
      actions.push({
        id: isLabelNode(target) ? "enable-task" : "convert-to-label",
        label: isLabelNode(target) ? "转为任务" : "转为标签",
        icon: isLabelNode(target) ? ListTodo : Type,
        disabled: Boolean(target.removalBlockedReason), title: target.removalBlockedReason,
      });
    }
    addGroup("edit", "节点操作", actions, { framed: true });
  }
  if (target.isProjectionContext) {
    return groups;
  }

  const clipboardActions = [];
  if (
    (menu.kind === "category" && target.canManage === true)
    || (
      menu.kind === "task"
      && workspace.value.hasTaskNodeContract
      && !target.legacyNode
      && target.canViewDetails !== false
    )
  ) {
    clipboardActions.push({
      id: "copy-current",
      label: "复制",
      icon: Copy,
      shortcut: "Ctrl+C",
      options: [
        { id: "copy-current", label: "当前", shortcut: "Ctrl+C" },
        { id: "copy-subtree", label: "全级" },
      ],
    });
    const referenceRoots = copySelectionIds(menu.treeId, false)
      .map((id) => findTreeBranch(treeRoot.value, id));
    const isReferenceTask = (node) => node?.kind === "task" && !isLabelNode(node)
      && !node.virtual && !node.isProjectionContext && node.canViewDetails !== false;
    const hasReferenceTask = (node) => isReferenceTask(node)
      || (node?.children || []).some(hasReferenceTask);
    const currentAllowed = referenceRoots.length > 0 && referenceRoots.every(isReferenceTask);
    const subtreeAllowed = referenceRoots.some(hasReferenceTask);
    clipboardActions.push({
      id: currentAllowed ? "reference-current" : "reference-subtree",
      label: "引用",
      icon: Link2,
      disabled: !subtreeAllowed,
      options: [
        { id: "reference-current", label: "当前", disabled: !currentAllowed },
        { id: "reference-subtree", label: "全级", disabled: !subtreeAllowed },
      ],
    });
  }
  if (
    (menu.kind === "category" && target.canManage === true)
    || (menu.kind === "task" && target.canMoveNode !== false)
  ) {
    clipboardActions.push({
      id: "cut",
      label: "剪切",
      icon: Scissors,
      shortcut: "Ctrl+X",
      options: [{ id: "cut", label: "全级", shortcut: "Ctrl+X" }],
    });
  }
  const clipboard = nodeClipboard.value;
  const targetCanAcceptClipboard = Boolean(
    clipboard.mode
    && ["category", "task"].includes(clipboard.kind)
    && canContainKind(menu.kind, clipboard.kind)
    && (
      (menu.kind === "map" && (
        clipboard.kind === "category"
          ? target.canCreateCategory === true
          : target.canCreateTask === true
      ))
      || (menu.kind === "category" && target.canManage === true)
      || (menu.kind === "task" && target.canCreateNode === true)
    )
    && (
      clipboard.kind !== "category"
      || clipboard.mode === "copy"
      || (
        Boolean(clipboard.sourceTreeKey)
        && clipboard.sourceTreeKey === treeNamespaceKey(treeAwareEntity(target, menu.kind))
      )
    )
  );
  if (targetCanAcceptClipboard) {
    clipboardActions.push({
      id: "paste",
      label: "粘贴",
      icon: ClipboardPaste,
      shortcut: "Ctrl+V",
    });
  }
  if (menu.kind === "category" && target.canManage === true) {
    addGroup("edit", "节点操作", [
      { id: "convert-to-task", label: "转为任务", icon: ListTodo },
    ], { framed: true });
  }
  const createActions = [];
  for (const { kind, label, icon, placement } of [
    { kind: "category", label: "新增标签", icon: FolderPlus, placement: contextCategoryCreationPlacement },
    { kind: "task", label: "新增任务", icon: Plus, placement: contextTaskCreationPlacement },
  ]) {
    const canCreateChild = Boolean(placement(menu.kind, target, "child"));
    const canCreateSibling = menu.kind !== "map" && Boolean(placement(menu.kind, target, "sibling"));
    if (!canCreateChild && !canCreateSibling && !canGroupSelection([singleBranch], kind)) continue;
    createActions.push({
      id: `create-child-${kind}`,
      label,
      icon,
      disabled: !canCreateChild,
      shortcut: kind === shortcutCreateKind.value && menu.kind !== "map" ? "Tab" : undefined,
      options: menu.kind === "map" ? null : [
        {
          id: `create-child-${kind}`,
          label: "子级",
          disabled: !canCreateChild,
          shortcut: kind === shortcutCreateKind.value ? "Tab" : undefined,
        },
        {
          id: `create-sibling-${kind}`,
          label: "同级",
          disabled: !canCreateSibling,
          shortcut: kind === shortcutCreateKind.value ? "Enter" : undefined,
        },
        parentCreationOption(kind, [singleBranch]),
      ],
    });
  }
  addGroup("create", "新增节点", createActions, { framed: true });

  addGroup("clipboard", "剪贴板操作", clipboardActions, { framed: true });

  const deleteActions = [];
  if (menu.kind === "task" && isLabelNode(target) && target.canRemoveNode === true) {
    deleteActions.push({ id: "delete-label-selection", label: "删除标签", icon: Trash2, tone: "danger" });
  } else if (menu.kind === "category" && target.canManage === true) {
    deleteActions.push({ id: "delete", label: "删除本标签", icon: Trash2, tone: "danger" });
  } else if (
    menu.kind === "task"
    && !isLabelNode(target)
    && (canDeleteCurrentTaskNode(target) || target.canDeleteTask === true || target.removalBlockedReason)
    && !saving.value
  ) {
    deleteActions.push({ id: "delete-task", label: taskDeleteActionLabel(target), icon: Trash2, tone: "danger",
      disabled: Boolean(target.removalBlockedReason), title: target.removalBlockedReason });
  }
  addGroup("danger", "删除操作", deleteActions, { tone: "danger" });

  return groups;
});

const workspaceMutationBusy = computed(() => Boolean(
  taskSavesPending.value
  || reminderSaving.value || taskRelationsBusy.value || archiveFreezing.value
  || saving.value
  || nodeMoveBusy.value
  || collectionActionState.value.busy
  || workflowActionSaving.value
  || workflowActionWaiting.value
  || taskTransferSaving.value
  || taskAttachmentUploading.value
  || inlineMetaEditor.value.saving
  || nodeRename.value.saving,
));

const collectionInteractionState = computed(() => (
  undoBusy.value
    ? { ...collectionActionState.value, busy: true, action: "undo" }
    : collectionActionState.value
));

const historyControlsReady = computed(() => Boolean(
  !undoBusy.value
  && !loading.value
  && !workspaceMutationBusy.value
  && !inlineMetaEditor.value.open
  && !nodeRename.value.mode
  && (!nodeDetailEditing.value || (nodeDetailEditKind.value === "task"
    && !detailTaskDraftDirty.value && !detailNodeTitleEditing.value))
  && !editorOpen.value
  && !categoryEditorOpen.value
  && !workflowActionOpen.value
  && !taskTransferOpen.value
  && !selectionAction.value
  && !pendingDelete.value.type,
));

const canUndoLastAction = computed(() => Boolean(historyControlsReady.value
  && lastUndoAction.value.token && lastUndoAction.value.revision === String(workspace.value.revision || "")));
const canRedoLastAction = computed(() => Boolean(historyControlsReady.value
  && lastRedoAction.value.token && lastRedoAction.value.revision === String(workspace.value.revision || "")));

const undoControlTitle = computed(() => (
  lastUndoAction.value.token
    ? `撤销：${lastUndoAction.value.label}（Ctrl+Z）`
    : "暂无可撤销操作"
));
const redoControlTitle = computed(() => (lastRedoAction.value.token
  ? `恢复：${lastRedoAction.value.label}（Ctrl+Shift+Z）` : "暂无可恢复操作"));

function isTextEditingTarget(target) {
  if (!(target instanceof Element)) return false;
  if (target.isContentEditable) return true;
  return Boolean(target.closest(
    "input, textarea, select, [role='textbox'], [contenteditable]:not([contenteditable='false'])",
  ));
}

function handleUndoShortcut(event) {
  if ((props.paneMode && !props.paneActive) || (!props.paneMode && splitActive.value && focusedPane.value === "right")) return;
  const key = String(event.key || "").toLowerCase();
  const direction = (key === "z" && event.shiftKey) || key === "y" ? "redo" : "undo";
  if (
    event.defaultPrevented
    || !["z", "y"].includes(key)
    || (!event.ctrlKey && !event.metaKey)
    || event.altKey
    || event.repeat
    || event.isComposing
    || isTextEditingTarget(event.target)
    || !(direction === "undo" ? lastUndoAction.value.token : lastRedoAction.value.token)
    || hasBlockingTaskDialog(event)
  ) return;
  event.preventDefault();
  if (direction === "undo" && canUndoLastAction.value) void undoLastOperation();
  if (direction === "redo" && canRedoLastAction.value) void redoLastOperation();
}

function handlePageHide() {
  setTaskAdministratorMode(false);
  if (!props.paneMode) persistOpenPaneExitStates();
  persistActiveWorkspaceView();
  clearUndoAction();
}

async function undoLastOperation() {
  return performHistoryAction("undo");
}

async function redoLastOperation() {
  return performHistoryAction("redo");
}

async function performHistoryAction(direction) {
  if (!(direction === "undo" ? canUndoLastAction.value : canRedoLastAction.value)) return;
  const action = { ...(direction === "undo" ? lastUndoAction.value : lastRedoAction.value) };
  const verb = direction === "undo" ? "撤销" : "恢复";
  const contextVersion = undoContextVersion;
  undoBusy.value = true;
  try {
    const response = await taskApi.undoLastOperation(action.token, {
      revision: workspace.value.revision,
      orgRevision: workspace.value.orgRevision,
      continuationTokens: taskHistoryContinuationTokens(operationHistory.value, direction),
    });
    if (disposed) return;
    mergeResponseContext(response);
    if (contextVersion === undoContextVersion) {
      const inverse = responseEnvelope(response).inverse;
      operationHistory.value = completeTaskHistoryAction(operationHistory.value, direction,
        inverse?.token ? { ...inverse, label: action.label } : null, String(responseEnvelope(response).revision || ""));
    }
    const refreshed = await refreshTaskSurfaces({
      includeCollection: contentTab.value === "collection",
    });
    if (disposed) return;
    showNotice(
      refreshed
        ? `已${verb}：${action.label}`
        : `已${verb}：${action.label}，但页面刷新失败，请手动刷新`,
      refreshed ? "success" : "warning",
    );
  } catch (reason) {
    if (disposed) return;
    const terminalFailure = [400, 403, 404, 409, 410].includes(Number(reason?.status || 0))
      || String(reason?.code || "").startsWith("UNDO_");
    if (terminalFailure && contextVersion === undoContextVersion) {
      clearUndoAction();
      mergeResponseContext(reason?.data || {});
      await refreshTaskSurfaces({ includeCollection: contentTab.value === "collection" });
    }
    showNotice(reason?.message || `${verb}失败，请稍后重试`, terminalFailure ? "warning" : "error");
  } finally {
    undoBusy.value = false;
  }
}

let surfaceNavigationSequence = 0;
async function prepareSurfaceNavigation({ waitForAllSaves = false } = {}) {
  if (selectionAction.value) return false;
  if (nodeDetailSaving.value) return false;
  if (!requestActiveTaskProcessClose()) return false;
  const sequence = ++surfaceNavigationSequence;
  const sessionKey = sessionContextKey(props.session);
  const projectionKey = activeProjectionKey();
  if (nodeRename.value.saving || workflowActionWaiting.value || workflowActionSaving.value) return false;
  if (nodeRename.value.nodeId) {
    await saveInlineNodeRename({ reason: "blur" });
    if (nodeRename.value.nodeId) return false;
  }
  if ((waitForAllSaves && taskSavesPending.value) || pendingQuickCreates.value.length) {
    if (!await taskSaveQueue.whenIdle()) return false;
  }
  return !disposed && sequence === surfaceNavigationSequence && props.sessionReady
    && sessionKey === sessionContextKey(props.session) && projectionKey === activeProjectionKey()
    && !nodeRename.value.nodeId;
}

async function reloadCurrentSurface() {
  if (!await prepareSurfaceNavigation({ waitForAllSaves: true })) return;
  clearUndoAction();
  if (contentTab.value === "collection") {
    void Promise.all([loadWorkspace(), loadTaskCollection()]);
    return;
  }
  if (todoArchiveSelected.value) {
    if (await loadWorkspace() && archiveAccessReady.value) await manualArchive.load({ force: true });
    return;
  }
  loadWorkspace();
}

const allTagOptions = computed(() => {
  const output = [];
  const visit = (nodes, depth = 0, inherited = []) => {
    (nodes || []).forEach((tag) => {
      output.push({ ...tag, depth, inheritedManagers: inherited });
      visit(tag.children || [], depth + 1, [...inherited, ...(tag.directManagers || [])]);
    });
  };
  visit(workspace.value.tags);
  return output;
});

const tagOptions = computed(() => allTagOptions.value);

function canAssignTag(tag) {
  if (!tag?.id) return true;
  if (workspace.value.capabilities.isCompanyAdmin) return true;
  // Older API responses have no per-tag capability. Treat those options as
  // unavailable instead of allowing a save that the server will reject.
  return tag.canManage === true;
}

function canAssignTagId(tagId) {
  if (!tagId) return true;
  return canAssignTag(tagOptions.value.find((tag) => tag.id === tagId));
}

const categoryParentOptions = computed(() => {
  const blocked = new Set();
  if (categoryDraft.value.id) {
    const childrenByParent = new Map();
    allCategories.value.forEach((category) => {
      if (!childrenByParent.has(category.parentId)) childrenByParent.set(category.parentId, []);
      childrenByParent.get(category.parentId).push(category.id);
    });
    const visit = (categoryId) => {
      if (blocked.has(categoryId)) return;
      blocked.add(categoryId);
      (childrenByParent.get(categoryId) || []).forEach(visit);
    };
    visit(categoryDraft.value.id);
  }
  return allCategories.value.filter((category) => (
    !blocked.has(category.id)
    && (
      sameProjectedTree(category, "category", categoryDraft.value, "category")
      || category.id === categoryDraft.value.parentId
    )
    && (category.canManage === true || category.id === categoryDraft.value.parentId)
  ));
});
const managerCandidates = computed(() => [
  ...permissionDepartments.value.map((department) => ({ ...department, type: "department" })),
  ...allEmployees.value.map((person) => ({ ...person, type: "employee" })),
]);
const permissionDepartments = computed(() => {
  if (!workspace.value.permissionDepartments) return allDepartments.value;
  return flattenApplicationDepartments(workspace.value.permissionDepartments);
});
const employeePickerOptions = computed(() => allEmployees.value.map((person) => ({
  ...directoryOptionFields(person),
  value: person.id,
  label: person.name,
})));
function buildAssigneePickerOptions({ source = {}, currentValue = "", sources = [source] } = {}) {
  const requiredType = taskAssignmentType(source);
  const excludedDepartments = new Set(sources.map(assignmentSourceDepartment));
  const storedAssignment = taskInlineAssignment(source);
  const current = parseInlineAssignmentValue(currentValue || storedAssignment.value);
  const directory = current.type === "department" ? allDepartments.value : allEmployees.value;
  const directoryLabel = directory.find((person) => person.id === current.id)?.name;
  const currentLabel = directoryLabel
    || (storedAssignment.value === current.value ? storedAssignment.label : "")
    || current.id;
  const currentOption = current.value && (requiredType === "either" || current.type === requiredType)
    ? [{
      ...directoryOptionFields(directory.find((item) => item.id === current.id) || { id: current.id }, current.type),
      value: current.value,
      label: currentLabel,
      type: current.type,
      groupKey: "current",
      groupLabel: "当前选项",
      searchText: current.type === "department" ? "当前 部门" : "当前 人",
    }]
    : [];
  const employeeOptions = allEmployees.value
    .map((person) => ({
      ...directoryOptionFields(person),
      value: inlineAssignmentValue("employee", person.id),
      label: person.name,
      type: "employee",
      groupKey: "employee",
      groupLabel: "人",
      searchText: `人 人员 ${person.name}`,
    }))
    .filter((option) => option.value !== current.value);
  const departmentOptions = allDepartments.value.filter(item => item.selectable !== false && item.enabled !== false).map((department) => ({
    ...directoryOptionFields(department, "department"),
    value: inlineAssignmentValue("department", department.id), label: department.name,
    type: "department", groupKey: "department", groupLabel: "部门",
    searchText: `部门 ${department.name}`,
  }));
  // A selected department stays in its configured slot. Retain an unavailable
  // historical value only as a trailing snapshot so unrelated edits still work.
  const currentDepartment = currentOption.filter(option => option.type === "department"
    && !departmentOptions.some(department => department.value === option.value));
  return [...currentOption.filter(option => option.type !== "department"), ...departmentOptions,
    ...currentDepartment, ...employeeOptions].filter(option =>
    (requiredType === "either" || option.type === requiredType)
    && (option.type !== "department" || !excludedDepartments.has(parseInlineAssignmentValue(option.value).id)));
}
const taskAssigneePickerOptions = computed(() => buildAssigneePickerOptions({
  source: editorDraft.value,
  currentValue: taskAssigneeSelection.value,
}));
const batchAssignmentTasks = computed(() => (selectionAction.value?.tasks || [])
  .map(item => accessibleTasksById.value.get(item.id)).filter(Boolean));
const batchAssignmentTypes = computed(() => new Set(batchAssignmentTasks.value.map(taskAssignmentType).filter(type => type !== "either")));
const batchAssignmentMixed = computed(() => batchAssignmentTypes.value.size > 1);
const batchAssigneeOptions = computed(() => batchAssignmentMixed.value ? []
  : buildAssigneePickerOptions({ source: batchAssignmentTasks.value.find(task => taskAssignmentType(task) !== "either")
    || batchAssignmentTasks.value[0] || {}, sources: batchAssignmentTasks.value, currentValue: "" }));
const selectedTaskTransferOptions = computed(() => {
  if (!taskTransferCanSubmit.value) return [];
  const task = taskTransferTask.value || {};
  const currentAssignmentValue = taskInlineAssignment(task).value;
  return buildAssigneePickerOptions({
    source: task,
    currentValue: currentAssignmentValue,
  }).filter((option) => option.value !== currentAssignmentValue);
});
// The inline picker and transfer dialog use the same independent assignment
// capability, directory rules, version checks and response handling.
provide(taskCardAssignmentKey, {
  editor: computed(() => taskTransferOpen.value && taskTransferInline.value ? {
    nodeId: taskTransferCardContext.value?.inlineNodeId || detailTaskLayoutNode.value?.id,
    options: selectedTaskTransferOptions.value,
    saving: taskTransferSaving.value || undoBusy.value,
    error: taskTransferError.value,
  } : null),
  select: value => submitTaskTransfer({ assignmentValue: value }),
  cancel: closeTaskTransfer,
});
const EMPTY_INLINE_ASSIGNEE_OPTIONS = Object.freeze([]);
const inlineAssigneePickerOptions = computed(() => {
  // A selection change must not send a new picker array to every idle card.
  if (!inlineMetaEditor.value.open && !nodeRename.value.nodeId) return EMPTY_INLINE_ASSIGNEE_OPTIONS;
  const renameTaskId = nodeRename.value.kind === "task" && nodeRename.value.mode === "rename"
    ? nodeRename.value.entityId
    : "";
  const taskId = inlineMetaEditor.value.taskId || renameTaskId;
  const task = projectedTaskById.value.get(taskId)
    || workspace.value.tasks.find((item) => item.id === taskId)
    || null;
  const storedAssignment = taskInlineAssignment(task || {});
  return buildAssigneePickerOptions({
    source: task || nodeRename.value.createContext?.namespace || {},
    currentValue: inlineMetaEditor.value.originalAssignmentValue || storedAssignment.value,
  });
});
const departmentPickerOptions = computed(() => allDepartments.value.map((department) => ({
  ...directoryOptionFields(department, "department"),
  value: department.id,
  label: department.name,
})));
const sendableDepartmentPickerOptions = computed(() => sendableDepartments.value.map((department) => ({
  ...directoryOptionFields(department, "department"),
  value: department.id,
  label: department.name,
})));
const categoryParentPickerOptions = computed(() => categoryParentOptions.value.map((category) => ({
  value: category.id,
  label: `${"　".repeat(category.depth || 0)}${category.name}`,
})));
const taskCategoryPickerOptions = computed(() => allCategories.value
  .filter((category) => (
    (
      sameProjectedTree(category, "category", editorDraft.value, "task")
      || category.id === editorDraft.value.categoryId
    )
    && (category.canManage === true || category.id === editorDraft.value.categoryId)
  ))
  .map((category) => ({
    value: category.id,
    label: `${"　".repeat(category.depth || 0)}${category.name}`,
  })));
const taskParentPickerOptions = computed(() => parentOptions.value.map((task) => ({
  value: task.id,
  label: task.label,
})));
const taskTagPickerOptions = computed(() => tagOptions.value
  .filter((tag) => canAssignTag(tag) || tag.id === editorDraft.value.tagId)
  .map((tag) => ({
    value: tag.id,
    label: `${"　".repeat(tag.depth || 0)}${tag.name}`,
  })));
const viewPermissionPickerOptions = computed(() => managerCandidates.value.map((candidate) => ({
  ...directoryOptionFields(candidate, candidate.type),
  value: `${candidate.type}:${candidate.id}`,
  label: candidate.name,
  type: candidate.type,
  members: candidate.members || [],
  groupKey: candidate.type,
  groupLabel: candidate.type === "department" ? "部门" : "人员",
  searchText: `${candidate.type === "department" ? "部门" : "人员"} ${candidate.name}`,
})));
const departmentPermissionPickerOptions = computed(() => [
  ...(departmentPermissionEditing.value?.departments || allDepartments.value).map((department) => ({
    ...directoryOptionFields(department, "department"),
    value: `department:${department.id}`, label: department.name, type: "department",
    groupKey: "department", groupLabel: "部门", members: department.members || [],
    searchText: `${department.authDepartmentId || department.id} ${department.pinyin || ''} ${department.pinyinInitials || ''}`,
  })),
  ...(departmentPermissionEditing.value?.employees || allEmployees.value).map((person) => ({
    ...directoryOptionFields(person),
    value: `employee:${person.id}`, label: person.name, type: "employee",
    groupKey: "employee", groupLabel: "人员",
    searchText: `${person.id} ${person.pinyin || ''} ${person.pinyinInitials || ''}`,
  })),
]);
const recipientDepartmentSelection = computed({
  get: () => editorDraft.value.recipients
    .filter((recipient) => recipient.type === "department")
    .map((recipient) => recipient.id),
  set: (ids) => {
    const people = editorDraft.value.recipients.filter((recipient) => recipient.type !== "department");
    const departments = editorDraft.value.originScope === "company"
      ? [...new Set(Array.isArray(ids) ? ids : [])].map((id) => ({ type: "department", id: String(id) }))
      : [];
    editorDraft.value.recipients = [...people, ...departments];
  },
});
const recipientEmployeeSelection = computed({
  get: () => editorDraft.value.recipients
    .filter((recipient) => recipient.type === "employee")
    .map((recipient) => recipient.id),
  set: (ids) => {
    const departments = editorDraft.value.recipients.filter((recipient) => recipient.type !== "employee");
    const people = [...new Set(Array.isArray(ids) ? ids : [])]
      .map((id) => ({ type: "employee", id: String(id) }));
    editorDraft.value.recipients = [...departments, ...people];
  },
});
async function selectContentTab(tabId, { focus = false } = {}) {
  const nextTab = CONTENT_TAB_IDS.includes(tabId) ? tabId : "mindmap";
  if (contentTab.value === nextTab) return;
  if (!continueAfterTaskProcessClose(() => selectContentTab(nextTab, { focus }))) return;
  if (nodeDetailSaving.value || nodeDetailEditDirty.value) {
    showNotice("请先保存或取消当前详情的修改", "warning");
    return;
  }
  if (!await prepareSurfaceNavigation()) return;
  if (nextTab !== "mindmap" && splitActive.value && (secondaryDetailDirty.value || secondaryDetailSaving.value)) {
    showNotice("请先保存或取消右侧详情的修改", "warning");
    return;
  }
  if (nextTab !== "mindmap") {
    persistOpenPaneExitStates({ closingSecondary: true });
    clearClosedViewProcessDrafts("right");
    secondaryView.value = "";
  }
  if (nextTab !== "mindmap") viewManagerOpen.value = false;
  closeViewContextMenu();
  clearUndoAction();
  closeNodeContextMenu();
  resetNodeRename();
  resetInlineTaskMetaEditor({ restoreFocus: false });
  const previousProjection = activeProjectionKey();
  if (todoArchiveSelected.value && nextTab !== "mindmap") {
    mindMapView.value = "personal";
    emit("view-change", "personal");
  }
  contentTab.value = nextTab;
  if (previousProjection !== activeProjectionKey()) {
    resetProjectionCollapse();
    selectedTaskId.value = "";
    selectedTaskNodeId.value = "";
    selectedCategoryId.value = "";
    closeNodeDetail();
    await loadWorkspace();
    if (contentTab.value !== nextTab || disposed) return;
  }
  if (nextTab === "mindmap") {
    const placement = visibleTasks.value.find((task) => task.taskId === selectedTaskId.value)
      || visibleTasks.value[0]
      || null;
    selectedTaskNodeId.value = placement?.nodeId || "";
    selectedTaskId.value = placement?.taskId || "";
    if (!placement && !selectedCategoryId.value) {
      selectedCategoryId.value = projectedCategoryRows.value[0]?.id || "";
    }
    if (nodeDetailOpen.value) nodeDetailPathAnchorId.value = selectedDetailTreeNodeId.value;
  } else if (nextTab === "collection") {
    selectedCategoryId.value = "";
    selectedTaskNodeId.value = "";
    nodeDetailPathAnchorId.value = "";
    void loadTaskCollection();
  } else {
    selectedCategoryId.value = "";
    const placement = timelineOccurrenceByTaskId.value.get(selectedTaskId.value) || null;
    selectedTaskNodeId.value = placement?.nodeId || "";
    if (!placement) selectedTaskId.value = "";
    if (nodeDetailOpen.value && placement) nodeDetailPathAnchorId.value = selectedDetailTreeNodeId.value;
  }
  if (focus) {
    nextTick(() => document.getElementById(`task-workspace-tab-${nextTab}`)?.focus?.());
  }
}

function handleContentTabKeydown(event, tabId) {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  let nextTab = "";
  if (["ArrowRight", "ArrowLeft"].includes(event.key)) {
    const currentIndex = Math.max(0, CONTENT_TAB_IDS.indexOf(tabId));
    const direction = event.key === "ArrowRight" ? 1 : -1;
    nextTab = CONTENT_TAB_IDS[(currentIndex + direction + CONTENT_TAB_IDS.length) % CONTENT_TAB_IDS.length];
  } else if (event.key === "Home") [nextTab] = CONTENT_TAB_IDS;
  else if (event.key === "End") nextTab = CONTENT_TAB_IDS.at(-1);
  if (!nextTab) return;
  event.preventDefault();
  selectContentTab(nextTab, { focus: true });
}

function openTimelineTask(task) {
  const taskId = String(task?.taskId || task?.id || "");
  const placement = projectedTaskByNodeId.value.get(task?.nodeId) || timelineOccurrenceByTaskId.value.get(taskId);
  if (!placement) return;
  selectTreeNode(treeNodeId("task", placement.nodeId), placement, { openDetail: true });
}

function createBoardTask() {
  const target = boardCreateTarget.value;
  if (!target) return;
  if (target.timelineProjection) beginTimelineQuickNodeCreate(target, "task", "child");
  else beginQuickNodeCreate({ id: target.id, node: target, createKind: "task", relation: "child" });
}

function saveBoardTask() {
  // Board Enter always starts another task, independent of mind-map task mode.
  saveQuickNodeCreate({ reason: "submit" });
  if (!nodeRename.value.nodeId) createBoardTask();
}

function handleCollectionSelect({ task, taskId } = {}) {
  const id = String(taskId || task?.id || "");
  if (!id || !collectionTasksById.value.has(id)) return;
  cancelNodeDetailEdit({ restoreFocus: false });
  selectedCategoryId.value = "";
  selectedTaskNodeId.value = "";
  selectedTaskId.value = id;
  nodeDetailPathAnchorId.value = "";
}

async function handleCollectionEdit(payload = {}) {
  if (collectionActionState.value.busy || mutationBlockedByUndo()) return;
  handleCollectionSelect(payload);
  const task = collectionTasksById.value.get(String(payload.taskId || payload.task?.id || ""));
  if (!task) return;
  nodeDetailPathAnchorId.value = "";
  nodeDetailOpen.value = true;
  collectionActionState.value = {
    busy: true,
    action: "edit",
    taskId: task.id,
    error: "",
  };
  try {
    const loaded = await loadTaskDetail(task, { force: true });
    if (!loaded) throw new Error(taskDetailError.value || "任务详情加载失败");
    if (task.canEditTask !== false && task.canEdit !== false) await openEditTask(task);
  } catch (reason) {
    collectionActionState.value = {
      busy: false,
      action: "",
      taskId: "",
      error: reason?.message || "任务详情加载失败",
    };
    return;
  }
  collectionActionState.value = { busy: false, action: "", taskId: "", error: "" };
}

async function handleCollectionAddReference({ taskId } = {}) {
  const normalizedTaskId = String(taskId || "");
  if (!normalizedTaskId || collectionActionState.value.busy || mutationBlockedByUndo()) return;
  if (!collectionWorkspace.value.hasTaskNodeContract || !workspace.value.hasTaskNodeContract) {
    showNotice("服务端尚未启用多位置任务节点");
    return;
  }
  if (!currentTaskTreeContext.value.canCreateNode) {
    showNotice("当前任务树不允许新增任务位置");
    return;
  }
  collectionActionState.value = {
    busy: true,
    action: "add",
    taskId: normalizedTaskId,
    error: "",
  };
  const undoTicket = createUndoRegistrationTicket();
  try {
    const response = await taskApi.createTaskNode({
      taskId: normalizedTaskId,
      parentNodeId: null,
      categoryId: null,
      ...currentTaskTreeContext.value,
    }, currentWriteContext());
    mergeResponseContext(response);
    registerUndoFromResponse(response, "添加任务位置", undoTicket);
    const refreshed = await refreshTaskSurfaces({ includeCollection: true });
    showNotice(
      refreshed ? "已添加到当前任务树" : "任务位置已添加，但列表刷新失败，请手动刷新",
      refreshed ? "success" : "warning",
    );
    collectionActionState.value = { busy: false, action: "", taskId: "", error: "" };
  } catch (reason) {
    collectionActionState.value = {
      busy: false,
      action: "",
      taskId: "",
      error: reason?.message || "添加任务位置失败",
    };
  }
}

async function handleCollectionDelete({ task, taskId, positionCount = 0 } = {}) {
  if (collectionActionState.value.busy || mutationBlockedByUndo()) return;
  const target = collectionTasksById.value.get(String(taskId || task?.id || ""));
  if (!target) return;
  collectionActionState.value = {
    busy: true,
    action: "delete",
    taskId: target.id,
    error: "",
  };
  const result = await deleteTask({ ...target, taskId: target.id, positionCount });
  collectionActionState.value = result.ok
    ? { busy: false, action: "", taskId: "", error: "" }
    : {
      busy: false,
      action: "",
      taskId: "",
      error: result.error || "任务删除失败，请刷新后重试",
    };
}

function selectView(view) {
  if (nodeDetailSaving.value) return;
  view = normalizeTaskWorkspaceView(view);
  if (pendingQuickCreates.value.length) {
    showNotice("新增节点正在保存，请保存完成后切换视图");
    return;
  }
  clearPendingViewTabClick();
  if (!VIEW_OPTIONS.some((item) => item.id === view) && !isCustomView(view)) return;
  const ownUserId = signedInUserId();
  const archiveOwner = view === "archive" && ["personal", "archive"].includes(activeView.value)
    ? activePersonalViewUserId() : ownUserId;
  const restoringOwnPersonal = view === "personal"
    && activePersonalViewUserId() !== ownUserId;
  if (activeView.value === view && !restoringOwnPersonal && (view !== "archive" || contentTab.value === "mindmap")) return;
  if (!continueAfterTaskProcessClose(() => selectView(view))) return;
  persistViewExitState();
  endMindMapSearchForNavigation();
  pendingViewDelete.value = null;
  clearUndoAction();
  cancelTaskLocationNavigation();
  resetNodeRename();
  invalidateNodeMoveContext();
  closeNodeDetail();
  archiveSnapshotId.value = "";
  closeNodeContextMenu();
  closeViewContextMenu();
  authorizedExternalDepartmentId.value = "";
  personalViewUserId.value = view === "archive" ? archiveOwner
    : view === "personal" || isCustomView(view) ? ownUserId : "";
  const viewChanged = activeView.value !== view;
  if (view === "archive") contentTab.value = "mindmap";
  activeView.value = view;
  treeZoom.value = 1;
  resetProjectionCollapse();
  resetTaskEditor();
  resetCategoryEditor();
  selectedCategoryId.value = "";
  selectedTaskId.value = "";
  selectedTaskNodeId.value = "";
  if (viewChanged) emit("view-change", view);
  if (view === "department") emit("department-change", departmentViewId.value);
  return loadWorkspace();
}

function focusSplitPane(side) {
  if (props.paneMode) {
    emit("pane-focus");
  } else if (splitActive.value) {
    focusedPane.value = side;
  }
}

function openViewInPane(viewId, side) {
  if (!VIEW_OPTIONS.some((item) => item.id === viewId) && !isCustomView(viewId)) return;
  closeViewContextMenu();
  const viewChanges = viewId !== (side === "right" ? secondaryView.value : activeView.value);
  if (viewChanges && !continueAfterTaskProcessClose(() => openViewInPane(viewId, side))) return;
  if (side === "right") {
    if (!secondaryView.value) return;
    if (!secondaryPaneRef.value?.canOpenTaskSource()) return;
    focusedPane.value = "right";
    secondaryPaneRef.value?.selectView?.(viewId);
    return;
  }
  if (secondaryDetailDirty.value || secondaryDetailSaving.value) {
    showNotice("请先保存或取消右侧详情的修改", "warning");
    return;
  }
  focusedPane.value = "left";
  if (activeView.value !== viewId) emit("request-view-change", viewId);
}

function openViewAlongside(viewId) {
  if (props.paneMode || contentTab.value !== "mindmap") return;
  closeViewManager();
  closeViewContextMenu();
  if (secondaryView.value) {
    openViewInPane(viewId, "right");
    return;
  }
  secondaryView.value = viewId;
  focusedPane.value = "right";
  splitRatio.value = 0.5;
}

function canOpenTaskSource() {
  if (nodeDetailEditDirty.value || nodeDetailSaving.value || saving.value || taskSavesPending.value
    || reminderDirty.value
    || nodeRename.value.nodeId || inlineMetaEditor.value.open || selectionAction.value
    || taskTransferSaving.value || taskLocationNavigationNodeId.value) {
    showNotice("请先保存或取消目标窗口正在进行的编辑，再定位来源", "warning");
    return false;
  }
  return true;
}

async function openTaskSourceAlongside(request, fromSide) {
  if (!request?.taskId || sourceNavigationBusy.value || props.paneMode
    || contentTab.value !== "mindmap") return;
  const context = sessionContextKey(props.session);
  const leftView = activeProjectionKey(), rightView = secondaryView.value;
  const current = () => !disposed && props.sessionReady && context === sessionContextKey(props.session)
    && leftView === activeProjectionKey() && rightView === secondaryView.value;
  sourceNavigationBusy.value = request.taskId;
  try {
    const response = await taskApi.getTask(request.taskId, { personalWorkUserId: request.personalWorkUserId });
    if (!current()) return;
    const task = normalizeTask(responseItem(response));
    if (task.id !== request.taskId || !task.isTask || task.detailsRedacted || task.canViewDetails === false) {
      throw new Error("原任务已不存在或当前账号无权查看");
    }
    if (task.sourceViewId && !["personal", "todo_timeline", "memo"].includes(task.sourceViewKey)) {
      await loadUserViews();
      if (!current()) return;
    }
    const destination = { ...taskSourceDestination(task, userViews.value), sourceNavigation: true,
      nodeId: task.originalNodeId || `source:${task.id}`, taskId: task.id, canNavigate: true };
    const targetSide = fromSide === "left" ? "right" : "left";
    const destinationPane = viewPanes.get(targetSide);
    // Source navigation always targets the opposite pane, even for the same view.
    if (destinationPane && !destinationPane.canOpenTaskSource()) return;
    const createdPane = targetSide === "right" && !secondaryView.value;
    if (createdPane) {
      openViewAlongside(destination.targetView);
      await nextTick();
    }
    const target = viewPanes.get(targetSide);
    const opened = await target?.navigateTaskLocation(destination, { sourceTask: task });
    if (disposed || context !== sessionContextKey(props.session)) return;
    if (opened) focusedPane.value = targetSide;
    else if (createdPane && secondaryPaneRef.value === target) {
      secondaryView.value = "";
      focusedPane.value = "left";
    }
  } catch (reason) {
    if (current()) showNotice(reason?.message || "来源定位失败，请重试", "warning");
  } finally {
    sourceNavigationBusy.value = "";
  }
}

function openViewFromContext(side) {
  const viewId = viewContextMenu.value.viewId;
  closeViewContextMenu({ restoreFocus: true });
  if (viewId) openViewInPane(viewId, side);
}

function openParallelFromContext() {
  const viewId = viewContextMenu.value.viewId;
  closeViewContextMenu({ restoreFocus: true });
  if (viewId) openViewAlongside(viewId);
}

function dismissDetailForSplit() {
  if (!nodeDetailOpen.value) return true;
  if (nodeDetailSaving.value || nodeDetailEditDirty.value) {
    requestCloseNodeDetail();
    return false;
  }
  closeNodeDetail();
  return true;
}

function handleSecondaryDetailOpen() {
  if (!dismissDetailForSplit()) {
    secondaryPaneRef.value?.dismissDetailForSplit?.();
    showNotice("请先处理当前详情的修改", "warning");
    return;
  }
  closeViewManager();
  focusedPane.value = "right";
}

watch(nodeDetailOpen, (open) => {
  if (props.paneMode) emit("pane-detail-state", open);
  if (!open) return;
  if (props.paneMode) {
    emit("pane-detail-open");
  } else if (splitActive.value && !secondaryPaneRef.value?.dismissDetailForSplit?.()) {
    closeNodeDetail();
    showNotice("请先处理当前详情的修改", "warning");
  } else if (splitActive.value) {
    closeViewManager();
    focusedPane.value = "left";
  }
}, { flush: "sync" });

watch([splitActive, nodeDetailOpen, secondaryDetailOpen], ([split, ownOpen, otherOpen]) => {
  if (props.paneMode) return;
  document.body.classList.toggle("task-split-detail-open", Boolean(split && (ownOpen || otherOpen)));
  nextTick(() => {
    document.querySelectorAll('[data-platform-detail-presentation="drawer"][aria-labelledby="task-node-detail-title"]')
      .forEach((drawer) => drawer.setAttribute("aria-modal", split && (ownOpen || otherOpen) ? "false" : "true"));
  });
}, { flush: "post" });

function capturePaneState() {
  const prefix = `personal-root:${encodeURIComponent(personalWorkOwnerId.value)}:`;
  const viewModes = activeView.value === "personal"
    ? Object.fromEntries(Object.entries(taskViewModes.value).filter(([key]) => key.startsWith(prefix))) : {};
  const collectModes = node => {
    if (!node) return;
    if (isTaskViewRoot(node, activeView.value)) {
      const key = taskViewModeKey(node, activeView.value, personalWorkOwnerId.value);
      viewModes[key] = taskViewModes.value[key] === "list" ? "list" : "mindmap";
    }
    (node.children || []).forEach(collectModes);
  };
  collectModes(canvasTreeRoot.value);
  return {
    viewModes,
    focusedBoardKey: activeViewBoardKey.value,
    boards: JSON.parse(JSON.stringify(boardStatesOutsideMindMapSearch())),
    ...(isPersonalWork.value ? { taskPool: { open: taskPoolOpen.value } } : {}),
    zoom: mindMapSearchViewport?.projection === activeProjectionKey() ? mindMapSearchViewport.zoom : treeZoom.value,
    viewport: mindMapSearchViewport?.projection === activeProjectionKey()
      ? mindMapSearchViewport.viewport : mindMapCanvasRef.value?.captureViewport?.(),
    collapsedIds: [...collapsedTaskIds.value],
    selectedTaskId: selectedTaskId.value,
    selectedTaskNodeId: selectedTaskNodeId.value,
    selectedCategoryId: selectedCategoryId.value,
    selectedFixedRootId: selectedFixedRootId.value,
    selectedTreeNodeIds: [...selectedTreeNodeIds.value],
  };
}

async function restorePaneState(state) {
  if (!state) return;
  await nextTick();
  if (state.viewModes) taskViewModes.value = restoreTaskViewModes(taskViewModes.value, state.viewModes,
    activeView.value, personalWorkOwnerId.value);
  viewBoardStates.value = state.boards || {};
  focusedViewBoardKey.value = state.focusedBoardKey || "";
  if (isPersonalWork.value) restoreTaskPoolPaneState(state.taskPool);
  collapsedTaskIds.value = new Set(state.collapsedIds);
  treeZoom.value = state.zoom;
  restorePaneSelection(state);
  await nextTick();
  await mindMapCanvasRef.value?.restoreViewportAfterLayout?.(state.viewport, selectedTreeNodeId.value);
}

function restorePaneSelection(state) {
  selectedTaskNodeId.value = projectedTaskByNodeId.value.has(state.selectedTaskNodeId) ? state.selectedTaskNodeId : "";
  selectedTaskId.value = selectedTaskNodeId.value ? state.selectedTaskId : "";
  selectedCategoryId.value = projectedCategoryById.value.has(state.selectedCategoryId) ? state.selectedCategoryId : "";
  selectedFixedRootId.value = findTreeBranch(treeRoot.value, state.selectedFixedRootId) ? state.selectedFixedRootId : "";
  const restoredSelectedIds = (state.selectedTreeNodeIds || [])
    .map((id) => String(id || ""))
    .filter((id) => id && findTreeBranch(treeRoot.value, id));
  if (selectedTreeNodeId.value && !restoredSelectedIds.includes(selectedTreeNodeId.value)) {
    restoredSelectedIds.push(selectedTreeNodeId.value);
  }
  selectedTreeNodeIds.value = restoredSelectedIds;
}

function persistViewExitState({ unmount = false } = {}) {
  if (props.detailOnly) return;
  if (exitStateSavedForUnmount || disposed || contentTab.value !== "mindmap" || !props.sessionReady
    || !collapseStateOwner || collapseStateOwner !== mindMapPreferenceOwner.value
    || collapseInitializedProjectionKey !== activeProjectionKey()
    || loadedProjectionKey.value !== activeProjectionKey() || !mindMapCanvasRef.value) return;
  const collapse = captureProjectionCollapseState(collapsedTaskIds.value);
  const pane = capturePaneState();
  saveTaskViewExitState(collapseStateOwner, activeProjectionKey(), { collapse, pane });
  saveTaskMindMapCollapseState(collapseStateOwner, activeProjectionKey(), collapse);
  const mode = selectedPersonalTaskMode();
  if (mode) saveTaskMindMapCollapseState(collapseStateOwner, `${activeProjectionKey()}:task-groups:${mode}`,
    capturePersonalTaskCollapseState(completeCanvasTreeRoot.value, collapsedTaskIds.value));
  saveTaskViewModeSnapshot(collapseStateOwner, pane.viewModes, activeView.value, personalWorkOwnerId.value);
  if (unmount) exitStateSavedForUnmount = true;
}

function persistOpenPaneExitStates({ unmount = false, closingSecondary = false } = {}) {
  // If both panes leave together, save the focused pane last. A parent unmount
  // must not let its child's later lifecycle callback overwrite that choice.
  if (focusedPane.value === "right" && splitActive.value) {
    persistViewExitState({ unmount });
    secondaryPaneRef.value?.persistViewExitState?.({ unmount: unmount || closingSecondary });
  } else {
    secondaryPaneRef.value?.persistViewExitState?.({ unmount: unmount || closingSecondary });
    persistViewExitState({ unmount });
  }
}

function hasSplitPaneEditor() {
  return Boolean(nodeRename.value.nodeId || inlineMetaEditor.value.open || editorOpen.value
    || categoryEditorOpen.value || selectionAction.value || taskLocationNavigationNodeId.value
    || reminderDirty.value || reminderSaving.value || taskRelationsBusy.value || archiveFreezing.value);
}

function administratorModeSwitchBlocked() {
  return Boolean(administratorModeReloading.value || loading.value || collectionLoading.value
    || workspaceMutationBusy.value || undoBusy.value || taskSaveState.value.error
    || hasSplitPaneEditor() || nodeDetailEditDirty.value || detailNodeTitleEditing.value
    || workflowActionOpen.value || taskTransferOpen.value || taskDetailLoading.value
    || treePermissionDirty.value || viewEditDirty.value || pendingQuickCreates.value.length
    || departmentPreferenceBusy.value || departmentPermissionBusy.value || viewManagerBusy.value);
}

function changeAdministratorMode(value) {
  if (!administratorModeAvailable.value || !administratorModeSupported.value) return;
  if (administratorModeControls.blocked()) {
    showNotice("请先完成当前编辑或操作，再切换管理员模式", "warning");
    return;
  }
  setTaskAdministratorMode(value === true);
}

watch(taskAdministratorMode, async () => {
  if (disposed) return;
  invalidateReads();
  taskDetailLoadSequence++;
  poolRead++;
  departmentWorkRead++;
  const generation = taskAdministratorModeGeneration();
  administratorModeReloading.value = true;
  await nextTick();
  try {
    if (disposed || generation !== taskAdministratorModeGeneration()
      || !props.sessionReady || !administratorModeSupported.value) return;
    await refreshTaskSurfaces();
    if (disposed || generation !== taskAdministratorModeGeneration()) return;
    await Promise.allSettled([
      loadTaskPool(), loadDepartmentWork(),
      nodeDetailOpen.value && selectedTaskId.value
        ? loadTaskDetail({ id: selectedTaskId.value }, { force: true }) : Promise.resolve(),
    ]);
  } finally {
    if (generation === taskAdministratorModeGeneration()) administratorModeReloading.value = false;
  }
}, { flush: "sync" });

watch(() => workspace.value.capabilities, capabilities => {
  if (taskAdministratorMode.value
    && (!capabilities?.isCompanyAdmin || !capabilities?.taskAdministratorModeSupported)) setTaskAdministratorMode(false);
});

// Navigation and pane focus are temporary scope boundaries, not saved view state.
watch([activeView, contentTab, departmentViewId, personalViewUserId,
  () => props.paneMode ? props.paneActive : !splitActive.value || focusedPane.value === "left"],
() => setTaskAdministratorMode(false), { flush: "sync" });

async function closeSplitPane(side) {
  if (taskSavesPending.value) { showNotice("请等待修改保存后再关闭并列视图"); return; }
  if (!splitActive.value) return;
  if (!continueAfterTaskProcessClose(() => closeSplitPane(side))) return;
  if (nodeDetailSaving.value || secondaryDetailSaving.value || nodeDetailEditDirty.value || secondaryDetailDirty.value) {
    showNotice("请先保存或取消当前详情的修改", "warning");
    return;
  }
  if (hasSplitPaneEditor() || secondaryPaneRef.value?.hasSplitPaneEditor?.()) {
    showNotice("请先保存或取消当前窗口的编辑", "warning");
    return;
  }
  clearClosedViewProcessDrafts(side);
  if (side === "left") {
    persistViewExitState();
    endMindMapSearchForNavigation();
    const remainingState = secondaryPaneRef.value?.capturePaneState?.();
    const remainingView = secondaryView.value;
    secondaryPaneRef.value?.dismissDetailForSplit?.();
    secondaryView.value = "";
    focusedPane.value = "left";
    const loaded = remainingView !== activeView.value
      ? await selectView(remainingView)
      : await loadWorkspace({ silent: true });
    if (loaded) await restorePaneState(remainingState);
  } else {
    secondaryPaneRef.value?.dismissDetailForSplit?.();
    secondaryView.value = "";
    focusedPane.value = "left";
  }
}

function clearClosedViewProcessDrafts(side) {
  const left = activeProjectionKey();
  const right = secondaryPaneRef.value?.taskProcessViewKey();
  if (left !== right) viewProcessDrafts.delete(side === "left" ? left : right);
}

function resizeSplitPane(event) {
  if (event.pointerId !== splitPointerId) return;
  const width = splitContentRef.value?.getBoundingClientRect();
  if (!width || width.width <= 0) return;
  const minimum = Math.min(SPLIT_MIN_PANE_WIDTH, width.width / 2);
  const offset = event.clientX - width.left;
  splitRatio.value = Math.max(minimum / width.width, Math.min(1 - minimum / width.width, offset / width.width));
  // Keep the pane at its minimum width while the pointer continues beyond it.
  // Narrow-screen resizing keeps its existing behavior.
  splitCloseSide.value = window.matchMedia("(min-width: 768px)").matches
    ? offset <= minimum - SPLIT_CLOSE_DISTANCE ? "left"
      : offset >= width.width - minimum + SPLIT_CLOSE_DISTANCE ? "right" : ""
    : "";
}

function finishSplitResize(event) {
  if (event.pointerId !== splitPointerId) return;
  resizeSplitPane(event);
  const closeSide = splitCloseSide.value;
  stopSplitResize();
  if (closeSide) void closeSplitPane(closeSide);
}

function cancelSplitPointer(event) {
  if (event.pointerId === splitPointerId) stopSplitResize();
}

function cancelSplitResizeWithEscape(event) {
  if (event.key !== "Escape" || splitPointerId === null) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  stopSplitResize();
}

function stopSplitResize() {
  const target = splitPointerTarget, pointerId = splitPointerId;
  splitPointerId = null;
  splitPointerTarget = null;
  splitCloseSide.value = "";
  window.removeEventListener("pointermove", resizeSplitPane);
  window.removeEventListener("pointerup", finishSplitResize);
  window.removeEventListener("pointercancel", cancelSplitPointer);
  window.removeEventListener("blur", stopSplitResize);
  window.removeEventListener("keydown", cancelSplitResizeWithEscape, true);
  target?.removeEventListener("lostpointercapture", cancelSplitPointer);
  if (pointerId !== null && target?.hasPointerCapture?.(pointerId)) target.releasePointerCapture(pointerId);
  document.body.classList.remove("task-split-resizing");
}

function startSplitResize(event) {
  if (event.button !== 0 || !splitActive.value) return;
  event.preventDefault();
  stopSplitResize();
  splitPointerId = event.pointerId;
  splitPointerTarget = event.currentTarget;
  splitPointerTarget.setPointerCapture?.(event.pointerId);
  splitPointerTarget.addEventListener("lostpointercapture", cancelSplitPointer);
  document.body.classList.add("task-split-resizing");
  window.addEventListener("pointermove", resizeSplitPane);
  window.addEventListener("pointerup", finishSplitResize);
  window.addEventListener("pointercancel", cancelSplitPointer);
  window.addEventListener("blur", stopSplitResize);
  window.addEventListener("keydown", cancelSplitResizeWithEscape, true);
}

function adjustSplitPane(event) {
  if (!splitActive.value) return;
  const step = event.key === "ArrowLeft" ? -0.05 : event.key === "ArrowRight" ? 0.05 : 0;
  if (!step) return;
  event.preventDefault();
  const width = splitContentRef.value?.clientWidth || 1000;
  const minimum = Math.min(SPLIT_MIN_PANE_WIDTH / width, 0.5);
  splitRatio.value = Math.max(minimum, Math.min(1 - minimum, splitRatio.value + step));
}

function handleSecondaryUpdated(snapshot) {
  syncTimelineSnapshot(snapshot);
  const revision = String(snapshot?.revision || "");
  if (revision && revision !== String(workspace.value.revision || "")) requestWorkflowStructureRefresh();
}

function handleSecondaryClipboardChange(value) {
  if (JSON.stringify(value) === JSON.stringify(nodeClipboard.value)) return;
  if (value?.mode === "copy") saveTaskNodeClipboard(nodeClipboardOwner(), value);
  else if (nodeClipboard.value.mode === "copy") clearTaskNodeClipboard(nodeClipboardOwner());
  nodeClipboardOperation += 1;
  nodeClipboard.value = { ...value };
}

function previewCrossPaneCopy(payload) {
  if (viewingOtherPersonalWork.value || workspaceMutationBusy.value || todoArchiveSelected.value) {
    clearCrossPaneCopy();
    return null;
  }
  const sourceKind = Array.isArray(payload?.sourceKinds) && payload.sourceKinds.includes("category")
    ? "category"
    : payload?.sourceKind;
  return mindMapCanvasRef.value?.previewExternalCopyDrop?.({ ...payload, sourceKind }) || null;
}

function clearCrossPaneCopy() {
  mindMapCanvasRef.value?.clearExternalCopyDrop?.();
}

function handleCrossPanePreview(payload) {
  if (viewingOtherPersonalWork.value || todoArchiveSelected.value) return;
  if (previewPoolReturn(payload)) return;
  const transfer = { ...payload, copyBehavior: crossViewCopyBehavior(payload.sourceIds || []) };
  if (props.paneMode) emit("pane-cross-preview", transfer);
  else secondaryPaneRef.value?.previewCrossPaneCopy?.(transfer);
}

function handleCrossPanePreviewEnd() {
  taskPoolDropState.value = "";
  if (props.paneMode) emit("pane-cross-preview-end");
  else secondaryPaneRef.value?.clearCrossPaneCopy?.();
}

function acceptCrossPaneCopy(payload) {
  const destination = previewCrossPaneCopy(payload);
  clearCrossPaneCopy();
  if (destination && payload.clipboard?.mode === "copy") {
    const target = findTreeBranch(treeRoot.value, destination.targetId);
    if (target?.manualArchive) return;
    if (payload.clipboard.domain === "timeline" || target?.timelineProjection) {
      void referenceAcrossViewPositions(destination, payload.clipboard);
    } else {
      void handleNodePaste(destination, payload.clipboard);
    }
  }
}

watch(() => workspace.value.revision, (revision) => {
  if (splitActive.value && revision) secondaryPaneRef.value?.syncRevision?.(String(revision));
});

let pendingTimelineSnapshot = null;
function syncTimelineSnapshot(snapshot) {
  if (!snapshot?.todoTimelineVersions?.length) return;
  if (!props.sessionReady || String(snapshot.user?.id || "") !== currentUserId.value) return;
  if (!isPersonalWork.value || !snapshot.personalWork
    || String(snapshot.treeUserId || snapshot.userId || snapshot.user?.id || "") !== activePersonalViewUserId()) return;
  if (workspaceMutationBusy.value || nodeRename.value.nodeId || nodeDetailEditDirty.value) {
    pendingTimelineSnapshot = { snapshot, sessionKey: sessionContextKey(props.session) };
    return;
  }
  let changed = false;
  const mergeVersions = (previous, incoming) => {
    const existing = new Map((previous || []).map((row) => [row.effectiveDate, row]));
    for (const row of incoming || []) {
      const old = existing.get(row.effectiveDate);
      if (!old || Number(row.version) > Number(old.version)) {
        existing.set(row.effectiveDate, row);
        changed = true;
      }
    }
    return [...existing.values()].sort((a, b) => a.effectiveDate.localeCompare(b.effectiveDate));
  };
  const versions = mergeVersions(workspace.value.todoTimelineVersions, snapshot.todoTimelineVersions);
  const collectionVersions = mergeVersions(workspace.value.personalCollectionVersions, snapshot.personalCollectionVersions);
  if (!changed) return;
  const current = todoTimelineStateForDate({ versions, today: workflowDate.value }, workflowDate.value);
  workspace.value = { ...workspace.value, todoTimelineVersions: versions,
    personalCollectionVersions: collectionVersions,
    todoTaskIds: workspace.value.todoTaskIds.filter((id) => !(snapshot.staleDayTaskIds || []).includes(id)),
    todoCategories: current.categories || [], todoTaskCategories: current.taskCategories || [] };
}
watch(() => [workspaceMutationBusy.value, nodeRename.value.nodeId, nodeDetailEditDirty.value], () => {
  if (!pendingTimelineSnapshot || workspaceMutationBusy.value || nodeRename.value.nodeId || nodeDetailEditDirty.value) return;
  const pending = pendingTimelineSnapshot;
  pendingTimelineSnapshot = null;
  if (pending.sessionKey === sessionContextKey(props.session)) syncTimelineSnapshot(pending.snapshot);
});
watch(() => workspace.value.todoTimelineVersions, () => {
  if (splitActive.value) secondaryPaneRef.value?.syncTimelineSnapshot?.(workspace.value);
});

function syncRevision(revision) {
  if (revision && revision !== String(workspace.value.revision || "")) requestWorkflowStructureRefresh();
}

// Workflow writes can create positions without returning their documents.
// The shared task queue already advances both panes' revisions, so revision
// equality alone cannot prove that either pane has the new tree structure.
let pendingWorkflowStructureRefresh = null;
let workflowStructureRefreshRunning = false;
const workflowStructureRefreshBlocked = computed(() => workspaceMutationBusy.value || undoBusy.value
  || Boolean(nodeRename.value.mode) || nodeDetailEditDirty.value || inlineMetaEditor.value.open
  || detailNodeTitleEditing.value || Boolean(selectionAction.value) || editorOpen.value || categoryEditorOpen.value);

function requestWorkflowStructureRefresh() {
  pendingWorkflowStructureRefresh = { session: sessionContextKey(props.session), projection: activeProjectionKey() };
  void flushWorkflowStructureRefresh();
}

async function flushWorkflowStructureRefresh() {
  const pending = pendingWorkflowStructureRefresh;
  if (!pending || workflowStructureRefreshRunning) return;
  const isCurrent = () => !disposed && props.sessionReady
    && pending.session === sessionContextKey(props.session) && pending.projection === activeProjectionKey();
  if (!isCurrent()) { pendingWorkflowStructureRefresh = null; return; }
  if (workflowStructureRefreshBlocked.value) return;
  pendingWorkflowStructureRefresh = null;
  workflowStructureRefreshRunning = true;
  try {
    await refreshTaskSurfaces({ beforeApply: () => {
      if (!isCurrent()) return false;
      if (workflowStructureRefreshBlocked.value) {
        pendingWorkflowStructureRefresh ||= pending;
        return false;
      }
      return true;
    } });
  } finally {
    workflowStructureRefreshRunning = false;
    if (pendingWorkflowStructureRefresh) void flushWorkflowStructureRefresh();
  }
}

watch(() => [workflowStructureRefreshBlocked.value, sessionContextKey(props.session), activeProjectionKey()],
  () => { void flushWorkflowStructureRefresh(); });

async function loadUserViews() {
  if (props.paneMode && Array.isArray(props.viewItems)) {
    userViews.value = props.viewItems.filter((item) => !["others", TODO_TIMELINE_VIEW].includes(item.id));
    return;
  }
  const currentSettings = captureSettingsContext();
  const sequence = ++userViewsLoadSequence;
  const isCurrent = () => currentSettings() && sequence === userViewsLoadSequence;
  try {
    const response = await taskApi.listViews();
    if (!isCurrent()) return;
    userViews.value = Array.isArray(response?.items)
      ? response.items.filter((item) => !["others", TODO_TIMELINE_VIEW].includes(item.id)) : [];
    if ((activeView.value === "personal" || isCustomView(activeView.value))
      && !userViews.value.some((item) => item.id === activeView.value)) {
      emit("request-view-change", userViews.value.find((item) => !item.hidden)?.id || "company");
    }
  } catch (reason) {
    if (isCurrent()) {
      viewManagerError.value = reason?.message || "视图列表加载失败";
    }
  }
}

function loadViewsAndWorkspace() {
  if (props.detailOnly) return;
  const isCurrent = captureSettingsContext();
  const view = activeView.value;
  if (isCustomView(activeView.value)) {
    void loadUserViews().then(() => {
      if (isCurrent() && activeView.value === view && userViews.value.some((item) => item.id === view)) loadWorkspace();
    });
  } else {
    void loadUserViews();
    loadWorkspace();
  }
}

function closeViewContextMenu({ restoreFocus = false } = {}) {
  const trigger = viewContextMenuTrigger;
  viewContextMenuTrigger = null;
  viewContextMenu.value = { viewId: "", x: 0, y: 0 };
  if (restoreFocus && trigger?.isConnected) nextTick(() => trigger.focus?.());
}

async function positionViewContextMenu() {
  await nextTick();
  const menu = viewContextMenuRef.value;
  if (!menu || !viewContextMenu.value.viewId) return;
  const rect = menu.getBoundingClientRect();
  viewContextMenu.value = {
    ...viewContextMenu.value,
    x: Math.max(8, Math.min(window.innerWidth - rect.width - 8, viewContextMenu.value.x)),
    y: Math.max(8, viewContextMenu.value.y - rect.height - 8),
  };
  await nextTick();
  menu.querySelector('[role="menuitem"]')?.focus?.();
}

function openViewContextMenu(event, view) {
  if (loading.value || viewManagerBusy.value || viewTabRename.value.id === view.id) return;
  clearPendingViewTabClick();
  event.preventDefault();
  event.stopPropagation();
  closeNodeContextMenu();
  closeViewContextMenu();
  viewContextMenuTrigger = event.currentTarget.matches("button")
    ? event.currentTarget
    : event.currentTarget.querySelector(".mvp-view-manager-name");
  const rect = event.currentTarget.getBoundingClientRect();
  const keyboard = event.type === "keydown";
  viewContextMenu.value = {
    viewId: view.id,
    x: keyboard ? rect.left + rect.width / 2 : event.clientX,
    y: keyboard ? rect.top : event.clientY,
  };
  void positionViewContextMenu();
}

function handleViewTabMenuKeydown(event, view) {
  if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) {
    openViewContextMenu(event, view);
  }
}

function handleViewContextMenuKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    closeViewContextMenu({ restoreFocus: true });
  } else if (event.key === "Tab") {
    closeViewContextMenu();
  } else if (["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) {
    event.preventDefault();
    viewContextMenuRef.value?.querySelector('[role="menuitem"]')?.focus?.();
  }
}

function handleOutsideViewContextMenu(event) {
  if (viewContextMenu.value.viewId && !viewContextMenuRef.value?.contains(event.target)) {
    closeViewContextMenu();
  }
}

async function loadViewDeletionPreview() {
  const state = pendingViewDelete.value;
  if (!state || viewManagerBusy.value || state.loading) return;
  state.loading = true;
  state.error = "";
  state.preview = null;
  try {
    const response = await taskApi.previewViewDeletion(state.viewId);
    if (disposed || pendingViewDelete.value !== state) return;
    const preview = responseEnvelope(response);
    if (!preview.previewDigest || !preview.counts || !Array.isArray(preview.sourceContents)
      || !Array.isArray(preview.externalReferences) || !Array.isArray(preview.labels)) {
      throw new Error("删除清单暂不可用，请稍后重试");
    }
    state.preview = preview;
  } catch (reason) {
    if (disposed || pendingViewDelete.value !== state) return;
    state.error = Number(reason?.status) === 404
      ? "视图已不存在或服务暂未提供删除清单，请刷新后重试"
      : reason?.message || "删除清单加载失败，请重试";
  } finally {
    if (pendingViewDelete.value === state) state.loading = false;
  }
}

function cancelViewDelete() {
  if (!viewManagerBusy.value) pendingViewDelete.value = null;
}

async function deleteUserView(view) {
  if (!canDeleteUserView(view) || viewManagerBusy.value || !view.preview?.previewDigest || view.loading) return;
  if (view.preview.taskDeletionPreservesReferences !== true) {
    showNotice("服务端更新后才可删除，避免旧服务清除其他位置的引用", "warning");
    return;
  }
  if (mutationBlockedByUndo()) return;
  const isCurrent = captureSettingsContext();
  let replacementViewId = "";
  viewManagerBusy.value = true;
  viewManagerError.value = "";
  view.error = "";
  try {
    const response = await taskApi.deleteView(view.viewId, {
      revision: view.preview.revision,
      orgRevision: view.preview.orgRevision,
      previewDigest: view.preview.previewDigest,
      confirmContent: true,
    });
    if (!isCurrent() || pendingViewDelete.value !== view) return;
    mergeResponseContext(response);
    pendingViewDelete.value = null;
    clearUndoAction();
    resetNodeClipboard();
    const deletedProjectionPrefix = `custom:${customViewId(view.id)}:`;
    for (const key of viewProcessDrafts.keys()) {
      if (key.startsWith(deletedProjectionPrefix)) viewProcessDrafts.delete(key);
    }
    userViews.value = userViews.value.filter((item) => item.id !== view.id);
    if (secondaryView.value === view.id) {
      secondaryView.value = "";
      focusedPane.value = "left";
    }
    if (activeView.value === view.id) {
      replacementViewId = userViews.value.find((item) => !item.hidden && item.id !== secondaryView.value)?.id
        || (secondaryView.value === "company" ? "personal" : "company");
    } else if (Number(response.contentCount) > 0 || Number(response.deletedCounts?.tasks) > 0
      || Number(response.deletedCounts?.labels) > 0) {
      void loadWorkspace();
    }
    showNotice(`已删除视图「${view.name}」`, "success");
  } catch (reason) {
    if (!isCurrent() || pendingViewDelete.value !== view) return;
    view.error = reason?.message || "删除视图失败，请重试";
    if (["VIEW_DELETE_PREVIEW_CHANGED", "VIEW_DELETE_CONFIRM_REQUIRED", "REVISION_CONFLICT", "ORG_REVISION_CONFLICT"].includes(reason?.code)) {
      view.preview = null;
      view.error = "删除范围或权限信息已变化，请重新加载清单，核对后再确认。";
    }
  } finally {
    if (isCurrent()) viewManagerBusy.value = false;
  }
  if (replacementViewId) {
    // Let the parent receive the cleared saving state before requesting navigation.
    await nextTick();
    if (isCurrent()) emit("request-view-change", replacementViewId);
  }
}

function requestDeleteViewFromMenu() {
  const view = userViews.value.find((item) => item.id === viewContextMenu.value.viewId);
  const trigger = viewContextMenuTrigger;
  closeViewContextMenu();
  if (trigger?.isConnected) trigger.focus?.();
  if (!canDeleteUserView(view) || viewManagerBusy.value) return;
  if (nodeDetailEditDirty.value || editorOpen.value || categoryEditorOpen.value || saving.value
    || taskSavesPending.value || pendingQuickCreates.value.length) {
    showNotice("请先保存或取消当前编辑，再删除视图", "error");
    return;
  }
  viewDeleteFocusSelector.value = `[data-ai-action='task.view.${view.id}'], .mvp-view-tab`;
  pendingViewDelete.value = { ...view, preview: null, error: "", loading: false };
  void loadViewDeletionPreview();
}

function requestRenameViewFromMenu() {
  const view = userViews.value.find((item) => item.id === viewContextMenu.value.viewId);
  const trigger = viewContextMenuTrigger;
  const fromManager = Boolean(trigger?.closest?.(".mvp-view-manager-row"));
  closeViewContextMenu();
  if (!canRenameUserView(view)) return;
  beginViewTabRename(view, fromManager || view.hidden ? "manager" : "tab");
}

function confirmViewDelete() {
  const view = pendingViewDelete.value;
  if (view) void deleteUserView(view);
}

function openNewViewTab() {
  if (loading.value || viewManagerBusy.value || newViewTabOpen.value) return;
  const nextNumber = userViews.value.reduce((largest, view) => {
    const match = /^视图(\d+)$/.exec(String(view.name || "").trim());
    const number = match ? Number(match[1]) : 0;
    return Number.isSafeInteger(number) ? Math.max(largest, number) : largest;
  }, 0) + 1;
  newViewTabName.value = `视图${nextNumber}`;
  newViewTabOpen.value = true;
  newViewTabError.value = "";
  nextTick(() => {
    newViewTabInputRef.value?.focus();
    newViewTabInputRef.value?.select();
    newViewTabInputRef.value?.scrollIntoView({ block: "nearest", inline: "nearest" });
  });
}

function cancelNewViewTab({ restoreFocus = false } = {}) {
  if (viewManagerBusy.value) return;
  newViewTabOpen.value = false;
  newViewTabName.value = "";
  newViewTabError.value = "";
  if (restoreFocus) nextTick(() => newViewTabTriggerRef.value?.focus());
}

function handleNewViewTabKeydown(event) {
  if (event.isComposing || event.keyCode === 229) return;
  if (event.key === "Enter") {
    event.preventDefault();
    void createUserView({ fromTab: true });
  } else if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    cancelNewViewTab({ restoreFocus: true });
  }
}

async function createUserView({ fromTab = false } = {}) {
  if (fromTab && !newViewTabOpen.value) return;
  const name = (fromTab ? newViewTabName.value : newViewName.value).trim();
  if (viewManagerBusy.value) return;
  if (!name) {
    if (fromTab) cancelNewViewTab({ restoreFocus: true });
    return;
  }
  let createdViewId = "";
  const isCurrent = captureSettingsContext();
  viewManagerBusy.value = true;
  viewManagerError.value = "";
  newViewTabError.value = "";
  try {
    const response = await taskApi.createView(name);
    if (!isCurrent()) return;
    if (fromTab) {
      newViewTabOpen.value = false;
      newViewTabName.value = "";
    } else newViewName.value = "";
    await loadUserViews();
    if (!isCurrent()) return;
    createdViewId = response.item.id;
  } catch (reason) {
    if (!isCurrent()) return;
    viewManagerError.value = reason?.message || "新增视图失败";
    if (fromTab) {
      newViewTabError.value = viewManagerError.value;
      showNotice(viewManagerError.value, "error");
    }
  } finally {
    if (isCurrent()) viewManagerBusy.value = false;
    if (isCurrent() && fromTab && newViewTabError.value) {
      await nextTick();
      if (!isCurrent()) return;
      newViewTabInputRef.value?.focus();
      newViewTabInputRef.value?.select();
    }
  }
  if (createdViewId) {
    await nextTick();
    if (!isCurrent()) return;
    emit("request-view-change", createdViewId);
    if (fromTab) nextTick(() => isCurrent() && document.querySelector(`[data-ai-action="task.view.${createdViewId}"]`)?.focus());
  }
}

function beginViewRename(view) {
  if (view.fixed || view.canEditView === false || viewManagerBusy.value) return;
  viewEditError.value = "";
  viewEditing.value = view;
}

function beginViewTabRename(view, surface = "tab") {
  if (!canRenameUserView(view) || loading.value || viewManagerBusy.value
    || newViewTabOpen.value || viewTabRename.value.id) return;
  clearPendingViewTabClick();
  const width = surface === "tab"
    ? Array.from(viewListRef.value?.querySelectorAll(".mvp-view-tab") || [])
      .find((tab) => tab.dataset.aiAction === `task.view.${view.id}`)?.getBoundingClientRect().width
    : undefined;
  viewTabRename.value = { id: view.id, surface, value: view.name, error: "", width };
  nextTick(() => {
    viewTabRenameInput?.focus();
    viewTabRenameInput?.select();
  });
}

function clearPendingViewTabClick() {
  if (pendingViewTabClick !== null) window.clearTimeout(pendingViewTabClick);
  pendingViewTabClick = null;
}

function handleViewTabClick(event, view) {
  if (event.detail > 1) {
    clearPendingViewTabClick();
    return;
  }
  clearPendingViewTabClick();
  if (focusedViewId.value === view.id) return;
  if (!canRenameUserView(view) || !event.detail) {
    openViewInPane(view.id, splitActive.value ? focusedPane.value : "left");
    return;
  }
  pendingViewTabClick = window.setTimeout(() => {
    pendingViewTabClick = null;
    if (!disposed && !viewTabRename.value.id && focusedViewId.value !== view.id) {
      openViewInPane(view.id, splitActive.value ? focusedPane.value : "left");
    }
  }, 230);
}

function cancelViewTabRename({ restoreFocus = false } = {}) {
  if (viewManagerBusy.value) return;
  const draft = viewTabRename.value;
  viewTabRename.value = { id: "", surface: "", value: "", error: "" };
  if (restoreFocus && draft.id) nextTick(() => focusViewRenameTrigger(draft));
}

function focusViewRenameTrigger(draft) {
  const selector = draft.surface === "manager"
    ? `#task-view-manager [data-view-id="${draft.id}"] .mvp-view-manager-name`
    : `[data-ai-action="task.view.${draft.id}"]`;
  document.querySelector(selector)?.focus();
}

function handleViewTabRenameKeydown(event) {
  if (event.isComposing || event.keyCode === 229) return;
  if (event.key === "Enter") {
    event.preventDefault();
    event.stopPropagation();
    void saveViewTabRename({ restoreFocus: true });
  } else if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    cancelViewTabRename({ restoreFocus: true });
  }
}

async function saveViewTabRename({ restoreFocus = false } = {}) {
  const draft = viewTabRename.value;
  if (!draft.id || viewManagerBusy.value) return;
  const isCurrent = captureSettingsContext();
  const view = userViews.value.find((item) => item.id === draft.id);
  if (!canRenameUserView(view)) {
    cancelViewTabRename({ restoreFocus });
    return;
  }
  const name = draft.value.trim();
  if (!name) {
    if (!restoreFocus) cancelViewTabRename();
    else {
      draft.error = "请填写视图名称";
      nextTick(() => { viewTabRenameInput?.focus(); viewTabRenameInput?.select(); });
    }
    return;
  }
  if (name === view.name) {
    cancelViewTabRename({ restoreFocus });
    return;
  }
  viewManagerBusy.value = true;
  draft.error = "";
  try {
    const response = await taskApi.updateView(view.viewId, { name });
    if (!isCurrent() || viewTabRename.value !== draft) return;
    userViews.value = userViews.value.map((item) => item.id === view.id ? response.item : item);
    viewTabRename.value = { id: "", surface: "", value: "", error: "" };
    if (restoreFocus) nextTick(() => focusViewRenameTrigger(draft));
  } catch (reason) {
    if (isCurrent() && viewTabRename.value === draft) {
      draft.error = reason?.message || "视图名称保存失败，请重试";
    }
  } finally {
    if (isCurrent()) viewManagerBusy.value = false;
    if (isCurrent() && viewTabRename.value === draft && draft.error) {
      await nextTick();
      if (!isCurrent()) return;
      viewTabRenameInput?.focus();
      viewTabRenameInput?.select();
    }
  }
}

function canManageCompanyRootPermissions(target) {
  return activeView.value === "company" && target?.kind === "map"
    && target.id === projectionRootIdForScope("company")
    && workspace.value.capabilities.canManageCompanyPermissions === true;
}

async function openDepartmentPermissions(target, { trigger = document.activeElement } = {}) {
  if (!target.canManagePermissions || departmentPermissionBusy.value) return;
  const currentSession = captureSettingsContext();
  const projection = activeProjectionKey();
  const isCurrent = () => currentSession() && projection === activeProjectionKey();
  treePermissionTrigger.value = trigger;
  departmentPermissionNested.value = target.fromDepartmentSettings === true;
  departmentPermissionBusy.value = true;
  departmentPermissionError.value = "";
  try {
    const response = target.companyMode
      ? await taskApi.getCompanyTreePermissions()
      : await taskApi.getDepartmentTreePermissions(target.treeDepartmentId);
    if (!isCurrent()) return;
    const departments = response.departments
      ? flattenApplicationDepartments(response.departments.map(normalizeDepartment)) : allDepartments.value;
    const department = departments.find((row) => row.id === target.treeDepartmentId);
    departmentPermissionEditing.value = {
      ...response, departments, companyMode: target.companyMode === true,
      employees: response.employees ? response.employees.map(normalizeMember) : allEmployees.value,
      members: department?.members || response.managers || [],
    };
  } catch (reason) {
    if (!isCurrent()) return;
    showNotice(reason?.message || "加载权限失败", "error");
    if (trigger?.isConnected) nextTick(() => trigger.focus?.({ preventScroll: true }));
  } finally {
    if (currentSession()) departmentPermissionBusy.value = false;
  }
}

async function saveDepartmentPermissions({ permissions }) {
  const draft = departmentPermissionEditing.value;
  if (!draft || departmentPermissionBusy.value) return;
  const currentSession = captureSettingsContext();
  const isCurrent = () => currentSession() && departmentPermissionEditing.value === draft;
  departmentPermissionBusy.value = true;
  departmentPermissionError.value = "";
  try {
    const payload = {
      permissions, revision: draft.revision, orgRevision: draft.orgRevision,
    };
    const response = draft.companyMode
      ? await taskApi.updateCompanyTreePermissions(payload)
      : await taskApi.updateDepartmentTreePermissions(draft.id, payload);
    if (!isCurrent()) return;
    mergeResponseContext(response);
    departmentPermissionEditing.value = null;
    await loadWorkspace({ silent: true });
  } catch (reason) {
    if (!isCurrent()) return;
    departmentPermissionError.value = reason?.message || "保存权限失败";
  } finally {
    if (currentSession()) departmentPermissionBusy.value = false;
  }
}

async function saveDepartmentPreferences(items, { reportFailure = false, movingDepartment = false } = {}) {
  if (departmentPreferenceBusy.value || (nodeMoveBusy.value && !movingDepartment)) return false;
  departmentPreferenceBusy.value = true;
  departmentPreferenceError.value = "";
  const context = activeProjectionKey();
  const currentSession = captureSettingsContext();
  const isCurrent = () => currentSession() && context === activeProjectionKey();
  try {
    await taskApi.updateDepartmentTreePreferences(items.map((item) => ({ id: item.id, hidden: item.hidden })));
    if (isCurrent()) {
      const current = new Map(workspace.value.departmentRoots.map((item) => [item.id, item]));
      workspace.value.departmentRoots = items.map((item, sortOrder) => ({ ...current.get(item.id), hidden: item.hidden, sortOrder }));
      if (items.some((item) => item.id === authorizedExternalDepartmentId.value && item.hidden)) {
        authorizedExternalDepartmentId.value = "";
      }
    }
    return isCurrent();
  } catch (reason) {
    if (isCurrent()) {
      departmentPreferenceError.value = reason?.message || "保存部门显示设置失败";
      if (reportFailure) reportError(reason, departmentPreferenceError.value);
    }
    return false;
  } finally {
    if (currentSession()) departmentPreferenceBusy.value = false;
  }
}

async function hideDepartment(target) {
  if (!target?.departmentGroup || activeView.value !== "department"
    || departmentPreferenceBusy.value || workspaceMutationBusy.value || undoBusy.value || loading.value) return;
  const parentId = visualParentById.value.get(target.id)?.id;
  const items = [...workspace.value.departmentRoots]
    .sort((a, b) => Number(a.sortOrder || 0) - Number(b.sortOrder || 0))
    .map((item) => item.id === target.treeDepartmentId ? { ...item, hidden: true } : item);
  if (!await saveDepartmentPreferences(items, { reportFailure: true })) return;
  clearTreeNodeSelection();
  if (parentId && findTreeBranch(treeRoot.value, parentId)) focusTreeNode(parentId);
}

async function saveViewEdit({ name, permissions }) {
  const view = viewEditing.value;
  if (!view || viewManagerBusy.value) return;
  const currentSession = captureSettingsContext();
  const isCurrent = () => currentSession() && viewEditing.value === view;
  viewManagerBusy.value = true;
  viewEditError.value = "";
  try {
    const response = await taskApi.updateView(view.viewId, {
      ...(canRenameUserView(view) ? { name } : {}), permissions, ...currentWriteContext(),
    });
    if (!isCurrent()) return;
    mergeResponseContext(response);
    userViews.value = userViews.value.map((item) => item.id === view.id ? response.item : item);
    viewEditing.value = null;
    void loadWorkspace({ silent: true });
  } catch (reason) {
    if (!isCurrent()) return;
    viewEditError.value = reason?.message || "保存视图失败";
  } finally {
    if (currentSession()) viewManagerBusy.value = false;
  }
}

async function toggleUserView(view) {
  if (viewManagerBusy.value) return;
  const isCurrent = captureSettingsContext();
  if (!view.hidden && userViews.value.filter((item) => !item.hidden).length <= 1) {
    viewManagerError.value = "至少保留一个显示的视图";
    return;
  }
  viewManagerBusy.value = true;
  viewManagerError.value = "";
  try {
    const response = await taskApi.updateView(view.viewId || userViews.value.find((item) => item.id === view.id)?.viewId, {
      hidden: !view.hidden,
    });
    if (!isCurrent()) return;
    userViews.value = userViews.value.map((item) => item.id === view.id ? response.item : item);
  } catch (reason) {
    if (!isCurrent()) return;
    viewManagerError.value = reason?.message || "视图设置失败";
  } finally {
    if (isCurrent()) viewManagerBusy.value = false;
  }
}

async function saveUserViewOrder(ordered) {
  if (viewManagerBusy.value) return;
  if (ordered.every((item, index) => item.id === userViews.value[index]?.id)) return;
  const previous = userViews.value;
  const isCurrent = captureSettingsContext();
  userViews.value = ordered;
  viewManagerBusy.value = true;
  viewManagerError.value = "";
  try {
    const response = await taskApi.orderViews(ordered.map((item) => item.id));
    if (!isCurrent()) return;
    userViews.value = response.items;
  } catch (reason) {
    if (!isCurrent()) return;
    userViews.value = previous;
    viewManagerError.value = reason?.message || "调整顺序失败";
  } finally {
    if (isCurrent()) viewManagerBusy.value = false;
  }
}

function shiftUserView(view, offset) {
  if (viewManagerBusy.value) return;
  const group = viewManagerRows.value.filter((item) => item.hidden === view.hidden);
  const index = group.findIndex((item) => item.id === view.id);
  const other = index + offset;
  if (index < 0 || other < 0 || other >= group.length) return;
  [group[index], group[other]] = [group[other], group[index]];
  const ordered = view.hidden
    ? [...viewManagerRows.value.filter((item) => !item.hidden), ...group]
    : [...group, ...viewManagerRows.value.filter((item) => item.hidden)];
  void saveUserViewOrder(ordered);
}

function resetViewDrag() {
  viewDragSourceId.value = "";
  viewDropTarget.value = { id: "", position: "" };
}

function closeViewManager({ restoreFocus = false } = {}) {
  viewManagerOpen.value = false;
  closeViewContextMenu();
  resetViewDrag();
  if (restoreFocus) nextTick(() => viewManagerTriggerRef.value?.focus());
}

function toggleViewManager() {
  if (viewManagerOpen.value) closeViewManager();
  else {
    viewManagerError.value = "";
    viewManagerOpen.value = true;
  }
}

function startViewDrag(event, view) {
  if (viewManagerBusy.value) {
    event.preventDefault();
    return;
  }
  viewDragSourceId.value = view.id;
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", view.id);
}

function viewDropPosition(event) {
  const bounds = event.currentTarget.getBoundingClientRect();
  return event.clientY < bounds.top + bounds.height / 2 ? "before" : "after";
}

function overViewDropTarget(event, view) {
  if (!viewDragSourceId.value || viewManagerBusy.value) return;
  if (userViews.value.find((item) => item.id === viewDragSourceId.value)?.hidden !== view.hidden) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "move";
  const position = viewDropPosition(event);
  if (viewDropTarget.value.id !== view.id || viewDropTarget.value.position !== position) {
    viewDropTarget.value = { id: view.id, position };
  }
}

function dropView(event, view) {
  if (!viewDragSourceId.value || viewManagerBusy.value) return;
  if (userViews.value.find((item) => item.id === viewDragSourceId.value)?.hidden !== view.hidden) return;
  event.preventDefault();
  const sourceId = viewDragSourceId.value;
  const position = viewDropPosition(event);
  resetViewDrag();
  const ordered = [...viewManagerRows.value];
  const from = ordered.findIndex((item) => item.id === sourceId);
  if (from < 0) return;
  const [item] = ordered.splice(from, 1);
  const targetIndex = ordered.findIndex((entry) => entry.id === view.id);
  if (targetIndex < 0) return;
  ordered.splice(targetIndex + (position === "after" ? 1 : 0), 0, item);
  void saveUserViewOrder(ordered);
}

function selectDepartmentScope(departmentId, { notify = true } = {}) {
  const normalizedId = String(departmentId || "").trim();
  const nextId = !departmentDirectoryReady
    ? normalizedId
    : departmentViewOptions.value.find((department) => department.id === normalizedId)?.id
      || departmentViewOptions.value[0]?.id || "";
  if (departmentViewId.value === nextId) return;
  departmentViewId.value = nextId;
  if (notify) emit("department-change", nextId);
}

function defaultTaskOrigin(namespace = null) {
  const originScope = activeView.value === "company"
    ? "company"
    : activeView.value === "department" ? "department" : "person";
  const originDepartmentId = originScope === "department"
    ? [namespace?.treeDepartmentId, departmentViewId.value, sendableDepartmentIds.value[0]]
      .find((id) => sendableDepartmentIds.value.includes(String(id || ""))) || ""
    : "";
  return { originScope, originDepartmentId };
}

function defaultTaskAssigneeUserId(namespace) {
  return namespace?.treeScope === "person" ? currentUserId.value : "";
}

function openCreateTask(parent = null, namespaceTarget = null) {
  if (mutationBlockedByUndo()) return;
  if (!canCreateCurrent.value) {
    showNotice("当前账号没有创建此范围任务的权限");
    return;
  }
  if (parent?.kind === "category" && parent.canManage !== true) {
    showNotice("当前视图不允许在此标签下新增任务");
    return;
  }
  if (parent?.kind === "task" && parent.canCreateNode !== true) {
    showNotice("当前视图不允许在此标签任务下新增子任务");
    return;
  }
  const parentEntity = parent ? treeAwareEntity(parent, parent.kind) : null;
  const namespace = treeNamespace(parentEntity || namespaceTarget || localProjectionRoot.value);
  const root = writableRootForNamespace(namespace);
  if (!parent && root?.canCreateTask !== true) {
    showNotice("当前固定根不允许新增任务");
    return;
  }
  if (!namespace.treeScope || !root) {
    showNotice("当前任务树归属无效，请刷新后重试");
    return;
  }
  closeNodeDetail();
  closeNodeContextMenu();
  resetTaskAttachmentEdit();
  taskAttachments.value = [];
  persistedCreateTask.value = null;
  editorMode.value = "create";
  const origin = defaultTaskOrigin(namespace);
  const creationDate = todayDateOnly();
  const assigneeUserId = defaultTaskAssigneeUserId(namespace);
  editorDraft.value = {
    ...blankTaskDraft(),
    assigneeUserIds: assigneeUserId ? [assigneeUserId] : [],
    startDate: creationDate,
    estimatedCompletionDate: "",
    parentId: parent?.kind === "task" ? parent.nodeId : "",
    categoryId: parent?.kind === "category" ? parent.id : (parent?.categoryId || ""),
    categoryHidden: parent?.kind === "task" ? Boolean(parent.categoryHidden) : false,
    ...origin,
    ...namespace,
  };
  editorOpen.value = true;
}

// A workbench detail uses the regular editor without loading any task tree.
// The assignment directory is requested only when an editing action needs it.
function loadDetailDirectory() {
  if (!props.detailOnly || detailDirectoryReady) return Promise.resolve(true);
  if (detailDirectoryRequest) return detailDirectoryRequest;
  const context = sessionContextKey(props.session);
  const request = taskApi.getDirectory().then((payload) => {
    if (disposed || !props.sessionReady || detailDirectoryRequest !== request || context !== sessionContextKey(props.session)) return false;
    const directory = responseEnvelope(payload);
    workspace.value.departments = (directory.taskDepartments || directory.departments || []).map(normalizeDepartment);
    directoryEmployees.value = normalizeWorkspace({ employees: directory.employees || [] }, props.session).employees;
    mergeResponseContext(directory);
    detailDirectoryReady = true;
    return true;
  }).catch((reason) => {
    if (!disposed && context === sessionContextKey(props.session)) showNotice(reason?.message || "分配目录加载失败，请重试", "warning");
    return false;
  }).finally(() => { if (detailDirectoryRequest === request) detailDirectoryRequest = null; });
  detailDirectoryRequest = request;
  return request;
}

async function openEditTask(task = selectedTask.value) {
  if (mutationBlockedByUndo({ allowTaskQueue: true })) return;
  if (!task) return;
  if (
    workflowActionOpen.value
    || workflowActionSaving.value
    || taskTransferOpen.value
    || taskTransferSaving.value
  ) return;
  if (task.canEditTask === false || task.canEdit === false) {
    showNotice("当前账号只能查看此任务");
    return;
  }
  const taskId = String(task.taskId || task.id || "");
  const editContext = sessionContextKey(props.session);
  const detailReady = taskDetailRecord.value?.id === taskId
    || await loadTaskDetail(task, { force: Boolean(taskDetailError.value) });
  if (!detailReady || taskDetailRecord.value?.id !== taskId) {
    showNotice(taskDetailError.value || "任务详情尚未加载，请重试");
    return;
  }
  if (props.detailOnly && (!await loadDetailDirectory() || selectedTaskId.value !== taskId || !nodeDetailOpen.value)) return;
  if (disposed || editContext !== sessionContextKey(props.session)
    || selectedTaskId.value !== taskId || !detailTaskCanEdit.value) return;
  if (nodeDetailEditing.value && nodeDetailEditTarget.value.id === taskId) {
    detailNodeTitleBaseline.value = editorDraft.value.content;
    detailNodeTitleEditing.value = true;
    return;
  }
  initializeTaskDetailDraft(task, { focusTitle: true });
}

function initializeTaskDetailDraft(task, { focusTitle = false } = {}) {
  if (!task || !detailTaskCanEdit.value) return;
  const taskId = String(task.taskId || task.id || "");
  if (taskId !== selectedTaskId.value) return;
  const taskForEdit = selectedTaskDetail.value;
  nodeDetailSaveError.value = "";
  closeNodeContextMenu();
  editorOpen.value = false;
  categoryEditorOpen.value = false;
  editorMode.value = "edit";
  resetTaskAttachmentEdit();
  const recipients = taskForEdit.recipients.map((recipient) => ({ type: recipient.type, id: recipient.id }));
  // Legacy recipients are not editable in this drawer. Preserve them without
  // cleaning, validating or resubmitting them during unrelated content edits.
  const hasNodePlacement = Boolean(task.nodeId) && task.timelineProjection !== true;
  const namespace = hasNodePlacement
    ? treeNamespace(treeAwareEntity(task, "task"))
    : {
      treeScope: "",
      treeDepartmentId: "",
      treeUserId: "",
      projectionRootId: "",
    };
  editorDraft.value = {
    id: taskId,
    sourceScope: taskForEdit.sourceScope,
    sourceDepartmentId: taskForEdit.sourceDepartmentId,
    assigneeDepartmentId: taskForEdit.assigneeDepartmentId || "",
    assigneeDepartmentName: taskForEdit.assigneeDepartmentName || "",
    nodeId: task.nodeId || "",
    content: taskForEdit.content,
    participantUserIds: [...(taskForEdit.participantUserIds || [])],
    detailHtml: taskForEdit.detailHtml || "",
    assigneeUserIds: singleAssigneeIds(
      taskForEdit.assigneeUserIds?.length
        ? taskForEdit.assigneeUserIds
        : [taskForEdit.assigneeUserId],
    ),
    startDate: taskForEdit.startDate || "",
    estimatedCompletionDate: taskForEdit.estimatedCompletionDate || "",
    planningHorizon: taskForEdit.planningHorizon || "short",
    taskLabels: [...(taskForEdit.taskLabels || [])],
    taskLabelText: "",
    completionConfirmationRequired: taskForEdit.completionConfirmationRequired === true,
    parentId: hasNodePlacement ? task.parentNodeId || task.parentId || "" : "",
    categoryId: hasNodePlacement ? task.categoryId || "" : "",
    categoryHidden: hasNodePlacement && Boolean(task.categoryHidden),
    tagId: taskForEdit.tagId,
    originScope: taskForEdit.originScope,
    originDepartmentId: taskForEdit.originDepartmentId,
    ...namespace,
    recipients,
  };
  if (hasNodePlacement && (!nodeDetailOpen.value || !nodeDetailPathAnchorId.value)) {
    nodeDetailPathAnchorId.value = treeNodeId("task", task.nodeId);
  }
  nodeDetailOpen.value = true;
  nodeDetailEditing.value = true;
  detailNodeTitleBaseline.value = editorDraft.value.content;
  detailNodeTitleEditing.value = focusTitle;
  nodeDetailEditKind.value = "task";
  nodeDetailEditSnapshot.value = taskDetailEditFingerprint(editorDraft.value);
  nodeDetailEditTarget.value = {
    kind: "task",
    id: taskId,
    nodeId: hasNodePlacement ? task.nodeId : "",
    // The detail request can advance both the workspace snapshot and the
    // TaskItem version. Use that fresh business record for task edits while
    // keeping placement writes tied to this occurrence's node version.
    writeContext: currentWriteContext(taskForEdit),
    nodeWriteContext: currentNodeWriteContext(task),
    baseline: {
      assigneeDepartmentId: taskForEdit.assigneeDepartmentId || "",
      content: taskForEdit.content || "",
      participantUserIds: [...(taskForEdit.participantUserIds || [])],
      detailHtml: taskForEdit.detailHtml || "",
      assigneeUserIds: singleAssigneeIds(
        taskForEdit.assigneeUserIds?.length
          ? taskForEdit.assigneeUserIds
          : [taskForEdit.assigneeUserId],
      ),
      startDate: taskForEdit.startDate || "",
      estimatedCompletionDate: taskForEdit.estimatedCompletionDate || "",
      planningHorizon: taskForEdit.planningHorizon || "short",
      taskLabels: [...(taskForEdit.taskLabels || [])],
      completionConfirmationRequired: taskForEdit.completionConfirmationRequired === true,
      parentId: hasNodePlacement ? task.parentNodeId || task.parentId || "" : "",
      categoryId: hasNodePlacement ? task.categoryId || "" : "",
      tagId: taskForEdit.tagId || "",
    },
  };
  if (focusTitle) nextTick(() => {
    document.getElementById("task-node-detail-panel-info")
      ?.querySelector?.("input:not([disabled]), textarea:not([disabled]), [contenteditable='true']")
      ?.focus?.({ preventScroll: true });
  });
}

function closeEditor() {
  if (saving.value) return;
  resetTaskEditor();
}

function handleTaskEditorOpenChange(open) {
  if (open) {
    editorOpen.value = true;
    return;
  }
  closeEditor();
}

watch(() => editorDraft.value.originScope, (scope) => {
  if (editorMode.value !== "create" || scope === "company") return;
  editorDraft.value.recipients = editorDraft.value.recipients.filter((recipient) => recipient.type === "employee");
});

watch(() => editorDraft.value.parentId, (parentId) => {
  if (!parentId) return;
  const parent = taskNodeEntries.value.find((task) => task.nodeId === parentId);
  editorDraft.value.categoryId = parent?.categoryId || "";
  editorDraft.value.categoryHidden = Boolean(parent?.categoryHidden);
  Object.assign(editorDraft.value, treeNamespace(treeAwareEntity(parent, "task")));
});

function createTaskPayload() {
  const draft = editorDraft.value;
  const assigneeUserIds = singleAssigneeIds(draft.assigneeUserIds);
  const payload = {
    content: normalizeTaskTitle(draft.content).trim(),
    detailHtml: sanitizeRichHtml(draft.detailHtml || ""),
    participantUserIds: normalizedAssigneeIds(draft.participantUserIds),
    assigneeUserIds,
    assigneeUserId: assigneeUserIds[0] || null,
    ...(workspace.value.capabilities.departmentAssignment ? { assigneeDepartmentId: draft.assigneeDepartmentId || null } : {}),
    startDate: draft.startDate || null,
    estimatedCompletionDate: draft.estimatedCompletionDate || null,
    planningHorizon: draft.planningHorizon === "long" ? "long" : "short",
    completionConfirmationRequired: draft.completionConfirmationRequired === true,
    parentNodeId: draft.parentId || null,
    // Legacy deployments still read parentId as a TaskItem id. Synthetic
    // legacy node ids intentionally equal task ids, so this remains safe.
    parentId: draft.parentId || null,
    tagId: draft.tagId || null,
    originScope: draft.originScope,
    originDepartmentId: draft.originScope === "department" ? (draft.originDepartmentId || null) : null,
    treeScope: draft.treeScope,
    treeDepartmentId: draft.treeScope === "department" ? (draft.treeDepartmentId || null) : null,
    treeUserId: draft.treeScope === "person" ? (draft.treeUserId || null) : null,
    treeViewId: draft.treeViewId || null,
    projectionRootId: draft.projectionRootId,
    recipients: draft.recipients.map((recipient) => ({ type: recipient.type, id: recipient.id })),
  };
  if (workspace.value.capabilities.canEditTaskLabels) payload.taskLabels = draftTaskLabels(draft);
  if (!draft.parentId) payload.categoryId = draft.categoryId || null;
  return payload;
}

function createdTaskBusinessPayload() {
  const payload = createTaskPayload();
  // A persisted create already owns its first TaskTreeNode. Retrying business
  // fields or attachments must not submit placement through the task endpoint.
  [
    "parentNodeId",
    "parentId",
    "categoryId",
    "treeScope",
    "treeDepartmentId",
    "treeUserId",
    "treeViewId",
    "projectionRootId",
    "sortOrder",
  ].forEach((key) => delete payload[key]);
  return payload;
}

function handleTaskAttachmentInvalid(message) {
  taskAttachmentError.value = String(message || "附件格式无效");
}

function dismissTaskAttachmentError() {
  taskAttachmentError.value = "";
}

async function persistTaskAttachments(taskId, initialContext = {}) {
  const normalizedTaskId = String(taskId || "").trim();
  if (!normalizedTaskId) return false;
  if (!removedTaskAttachmentIds.value.length && !pendingTaskFiles.value.length) return true;
  let mutationContext = writeContext(initialContext);
  taskAttachmentUploading.value = true;
  taskAttachmentError.value = "";
  try {
    for (const attachmentId of [...removedTaskAttachmentIds.value]) {
      const response = await taskApi.deleteTaskAttachment(attachmentId, mutationContext);
      mergeResponseContext(response);
      mutationContext = writeContext({
        revision: response?.revision ?? workspace.value.revision,
        orgRevision: response?.orgRevision ?? workspace.value.orgRevision,
        version: response?.version,
      });
      removedTaskAttachmentIds.value = removedTaskAttachmentIds.value
        .filter((candidate) => String(candidate) !== String(attachmentId));
    }
    if (pendingTaskFiles.value.length) {
      const response = await taskApi.uploadTaskAttachment(
        normalizedTaskId,
        [...pendingTaskFiles.value],
        mutationContext,
      );
      mergeResponseContext(response);
      mutationContext = writeContext({
        revision: response?.revision ?? workspace.value.revision,
        orgRevision: response?.orgRevision ?? workspace.value.orgRevision,
        version: response?.version,
      });
      pendingTaskFiles.value = [];
    }
    await refreshTaskAttachments(normalizedTaskId);
    return true;
  } catch (reason) {
    try {
      await refreshTaskAttachments(normalizedTaskId);
    } catch {
      // Preserve the original upload/delete failure; a later detail refresh can
      // reconcile the attachment list without hiding the actionable error.
    }
    taskAttachmentError.value = reason?.message || "附件保存失败，请重试";
    return false;
  } finally {
    taskAttachmentUploading.value = false;
  }
}

async function saveTask() {
  if (saving.value || mutationBlockedByUndo({ allowTaskQueue: editorMode.value === "edit" })) return;
  const content = normalizeTaskTitle(editorDraft.value.content).trim();
  editorDraft.value.content = content;
  if (!content) {
    showNotice("请填写任务标题");
    return;
  }
  // Creation-only fields must never block editing an existing task. The
  // drawer has no sender/recipient controls and PATCH preserves those fields.
  if (editorMode.value === "create") {
    if (editorDraft.value.originScope === "department" && !editorDraft.value.originDepartmentId) {
      showNotice("请选择发起部门");
      return;
    }
    if (editorDraft.value.originScope !== "company"
      && editorDraft.value.recipients.some((recipient) => recipient.type === "department")) {
      showNotice("部门和个人发起的任务只能发送给具体人员");
      return;
    }
    if (!editorDraft.value.recipients.length) {
      showNotice("请选择至少一个接收对象");
      return;
    }
  }
  const currentTask = editorMode.value === "edit"
    ? (editorDraft.value.nodeId
      ? tasksById.value.get(editorDraft.value.id)
      : accessibleTasksById.value.get(editorDraft.value.id))
    : null;
  const currentNode = editorMode.value === "edit" && editorDraft.value.nodeId
    ? taskNodeEntries.value.find((task) => task.nodeId === editorDraft.value.nodeId)
    : null;
  const editTarget = editorMode.value === "edit" ? nodeDetailEditTarget.value : null;
  if (editorMode.value === "edit" && (
    editTarget?.kind !== "task"
    || editTarget.id !== editorDraft.value.id
    || !currentTask
    || currentTask.canEditTask === false
    || currentTask.canEdit === false
    || (editTarget.nodeId && !currentNode)
  )) {
    closeNodeDetail();
    showNotice("当前任务已不存在或编辑权限已变化，请重新打开详情");
    return;
  }
  const baselineTask = editTarget?.baseline || currentTask;
  const validatesTreePlacement = editorMode.value === "create" || Boolean(editTarget?.nodeId);
  const draftRoot = writableRootForNamespace(editorDraft.value);
  if (validatesTreePlacement && (!draftRoot || !editorDraft.value.treeScope)) {
    showNotice("当前任务树归属无效，请刷新后重试");
    return;
  }
  const selectedParentTask = editorDraft.value.parentId
    ? projectedTaskByNodeId.value.get(editorDraft.value.parentId)
    : null;
  if (validatesTreePlacement && editorDraft.value.parentId && (
    !selectedParentTask
    || !sameProjectedTree(selectedParentTask, "task", editorDraft.value, "task")
  )) {
    showNotice("任务不能移动到其他固定根");
    return;
  }
  const selectedTaskCategory = editorDraft.value.categoryId
    ? allCategories.value.find((category) => category.id === editorDraft.value.categoryId)
    : null;
  if (validatesTreePlacement && !editorDraft.value.parentId && editorDraft.value.categoryId && (
    !selectedTaskCategory
    || !sameProjectedTree(selectedTaskCategory, "category", editorDraft.value, "task")
  )) {
    showNotice("任务不能移动到其他固定根的标签");
    return;
  }
  if (editorMode.value === "create"
    && !editorDraft.value.parentId
    && !editorDraft.value.categoryId
    && draftRoot.canCreateTask !== true) {
    showNotice("当前固定根不允许新增任务");
    return;
  }
  if (validatesTreePlacement
    && editorMode.value === "edit"
    && !editorDraft.value.parentId
    && !editorDraft.value.categoryId
    && Boolean(baselineTask?.parentId || baselineTask?.categoryId)
    && draftRoot.canAcceptDrop !== true) {
    showNotice("当前固定根不允许接收任务");
    return;
  }
  const categoryChanged = validatesTreePlacement && (
    !baselineTask
    || (!editorDraft.value.parentId && editorDraft.value.categoryId !== (baselineTask.categoryId || ""))
  );
  if (editorDraft.value.categoryId && categoryChanged) {
    const category = selectedTaskCategory;
    if (!category || category.canManage !== true) {
      showNotice("当前视图不允许在所选标签下新增或移动任务");
      return;
    }
  }
  const tagChanged = !baselineTask || editorDraft.value.tagId !== baselineTask.tagId;
  if (tagChanged && baselineTask?.tagId && !canAssignTagId(baselineTask.tagId)) {
    showNotice("当前账号没有原标签的管理权限，不能解除或替换它");
    return;
  }
  if (editorDraft.value.tagId && tagChanged && !canAssignTagId(editorDraft.value.tagId)) {
    showNotice("当前账号没有该标签的管理权限");
    return;
  }
  if (editorMode.value === "create"
    && editorDraft.value.originScope === "department"
    && !sendableDepartmentIds.value.includes(editorDraft.value.originDepartmentId)) {
    showNotice("当前账号不能代表所选部门发出任务");
    return;
  }
  const wasEditing = editorMode.value === "edit";
  const saveSessionKey = sessionContextKey(props.session);
  let refreshSucceeded = true;
  let successMessage = "";
  if (wasEditing) nodeDetailSaveError.value = "";
  saving.value = true;
  try {
    if (editorMode.value === "create") {
      const response = persistedCreateTask.value?.id
        ? await updateTaskWithDirectoryRetry(
          persistedCreateTask.value.id,
          createdTaskBusinessPayload(),
          currentWriteContext(persistedCreateTask.value),
          { shouldRetry: () => !disposed && editorMode.value === "create" && saving.value
            && sessionContextKey(props.session) === saveSessionKey },
        )
        : await taskApi.createTask(createTaskPayload(), currentWriteContext());
      const responseTask = normalizeTask(responseItem(response));
      const responseNodeId = String(responseEnvelope(response)?.node?.id || "");
      const item = upsertTaskProjection(responseTask);
      if (!item?.id) throw new Error("任务保存结果格式错误");
      mergeResponseContext(response);
      persistedCreateTask.value = { ...responseTask, ...item };
      editorDraft.value.id = item.id;
      const attachmentsSaved = await persistTaskAttachments(
        item.id,
        currentWriteContext(persistedCreateTask.value),
      );
      refreshSucceeded = await refreshTaskSurfaces();
      if (refreshSucceeded) {
        selectedCategoryId.value = "";
        selectedTaskId.value = item.id;
        selectedTaskNodeId.value = responseNodeId
          || visibleTasks.value.find((task) => task.taskId === item.id)?.nodeId
          || "";
        persistedCreateTask.value = {
          ...persistedCreateTask.value,
          nodeId: selectedTaskNodeId.value,
          ...(workspace.value.tasks.find((task) => task.id === item.id) || {}),
        };
      }
      if (!attachmentsSaved) {
        showNotice("任务已创建，但部分附件保存失败，请在当前窗口重试", "warning");
        return;
      }
      successMessage = "任务已发送";
    } else {
      const taskId = editorDraft.value.id;
      const hadAttachmentChanges = Boolean(removedTaskAttachmentIds.value.length || pendingTaskFiles.value.length);
      const orgRevisionBeforeSave = String(workspace.value.orgRevision || "");
      const revisionBeforeSave = Number(workspace.value.revision);
      const updatePayload = content !== baselineTask?.content ? { content } : {};
      const detailHtml = sanitizeRichHtml(editorDraft.value.detailHtml || "");
      if (detailHtml !== sanitizeRichHtml(baselineTask?.detailHtml || "")) {
        updatePayload.detailHtml = detailHtml;
      }
      const nextAssigneeUserIds = singleAssigneeIds(editorDraft.value.assigneeUserIds);
      const nextParticipantUserIds = normalizedAssigneeIds(editorDraft.value.participantUserIds);
      if (assigneeSignature(nextParticipantUserIds) !== assigneeSignature(baselineTask?.participantUserIds)) {
        updatePayload.participantUserIds = nextParticipantUserIds;
      }
      if (assigneeSignature(nextAssigneeUserIds) !== assigneeSignature(baselineTask?.assigneeUserIds)) {
        updatePayload.assigneeUserIds = nextAssigneeUserIds;
        updatePayload.assigneeUserId = nextAssigneeUserIds[0] || null;
      }
      if ((editorDraft.value.assigneeDepartmentId || "") !== (baselineTask?.assigneeDepartmentId || "")) {
        updatePayload.assigneeDepartmentId = editorDraft.value.assigneeDepartmentId || null;
        updatePayload.assigneeUserIds = nextAssigneeUserIds;
        updatePayload.assigneeUserId = nextAssigneeUserIds[0] || null;
      }
      if (editorDraft.value.startDate !== (baselineTask?.startDate || "")) {
        updatePayload.startDate = editorDraft.value.startDate || null;
      }
      if (editorDraft.value.estimatedCompletionDate !== (baselineTask?.estimatedCompletionDate || "")) {
        updatePayload.estimatedCompletionDate = editorDraft.value.estimatedCompletionDate || null;
      }
      const nextTaskLabels = draftTaskLabels(editorDraft.value);
      const nextPlanningHorizon = editorDraft.value.planningHorizon === "long" ? "long" : "short";
      if (nextPlanningHorizon !== (baselineTask?.planningHorizon || "short")) {
        updatePayload.planningHorizon = nextPlanningHorizon;
      }
      if (JSON.stringify(nextTaskLabels) !== JSON.stringify(baselineTask?.taskLabels || [])) {
        updatePayload.taskLabels = nextTaskLabels;
      }
      if (
        (editorDraft.value.completionConfirmationRequired === true)
        !== (baselineTask?.completionConfirmationRequired === true)
      ) {
        updatePayload.completionConfirmationRequired = (
          editorDraft.value.completionConfirmationRequired === true
        );
      }
      if (editorDraft.value.tagId !== (baselineTask?.tagId || "")) {
        updatePayload.tagId = editorDraft.value.tagId || null;
      }
      const refreshesTaskProcess = [
        "assigneeDepartmentId",
        "assigneeUserIds",
        "assigneeUserId",
        "startDate",
        "estimatedCompletionDate",
      ].some((key) => Object.prototype.hasOwnProperty.call(updatePayload, key));
      // Explicit detail saves stay in the draft until the server confirms
      // success, and must not overtake queued edits from another surface.
      waitingForTaskSaves.value = true;
      let queueSaved;
      try { queueSaved = await taskSaveQueue.whenIdle(); }
      finally { waitingForTaskSaves.value = false; }
      if (!queueSaved) return;
      const detailSaveIsCurrent = () => !disposed && props.sessionReady && nodeDetailOpen.value
        && nodeDetailEditing.value && editorMode.value === "edit"
        && nodeDetailEditTarget.value === editTarget && editorDraft.value.id === taskId
        && selectedTaskId.value === taskId && sessionContextKey(props.session) === saveSessionKey;
      if (!detailSaveIsCurrent() || !detailTaskCanEdit.value) return;
      const latestTask = taskSaveQueue.project(tasksById.value.get(taskId)
        || accessibleTasksById.value.get(taskId) || currentTask);
      const comparableDetailField = (task, key) => {
        if (key === "assigneeUserIds" || key === "assigneeUserId") {
          return singleAssigneeIds(task.assigneeUserIds?.length ? task.assigneeUserIds : [task.assigneeUserId]);
        }
        if (key === "participantUserIds") return normalizedAssigneeIds(task[key]).sort();
        if (key === "detailHtml") return sanitizeRichHtml(task[key] || "");
        if (key === "planningHorizon") return task[key] === "long" ? "long" : "short";
        if (key === "completionConfirmationRequired") return task[key] === true;
        if (key === "taskLabels") return task[key] || [];
        return task[key] || "";
      };
      const changedFields = new Set(Object.keys(updatePayload));
      const desiredTask = { ...editorDraft.value, ...updatePayload };
      // Assigning a person and assigning a department are one operation even
      // when one of their payload fields was unchanged in the original draft.
      if (["assigneeUserIds", "assigneeUserId", "assigneeDepartmentId"].some(key => changedFields.has(key))) {
        changedFields.add("assigneeUserIds");
        changedFields.add("assigneeDepartmentId");
      }
      if (Number(latestTask?.version) > Number(editTarget.writeContext.version)
        && [...changedFields].some(key => {
          const latest = JSON.stringify(comparableDetailField(latestTask, key));
          return latest !== JSON.stringify(comparableDetailField(baselineTask, key))
            && latest !== JSON.stringify(comparableDetailField(desiredTask, key));
        })) {
        throw new Error("同一字段已被其他人修改，未覆盖对方内容；请保留所需内容后放弃本轮修改，再重新编辑");
      }
      const response = await updateTaskWithDirectoryRetry(
        taskId,
        updatePayload,
        {
          ...editTarget.writeContext,
          ...currentWriteContext(),
          version: Math.max(Number(latestTask?.version || 0), Number(editTarget.writeContext.version)),
        },
        {
          shouldRetry: () => detailSaveIsCurrent() && detailTaskCanEdit.value,
        },
      );
      if (!detailSaveIsCurrent()) return;
      if ((responseEnvelope(response).unavailableTaskIds || []).map(String).includes(taskId)) {
        mergeResponseContext(response);
        applyDocumentResponse(response);
        emit("updated", workspace.value);
        return;
      }
      const responseTask = normalizeTask(responseItem(response));
      const item = upsertTaskProjection(responseTask, {
        insertIfMissing: Boolean(editTarget.nodeId),
      });
      if (!item?.id) throw new Error("任务保存结果格式错误");
      mergeResponseContext(response);
      applyDocumentResponse(response);
      if (refreshesTaskProcess) refreshTaskProcessRecords();
      const nodePlacementChanged = Boolean(editTarget.nodeId) && (
        editorDraft.value.parentId !== (baselineTask?.parentId || "")
        || (!editorDraft.value.parentId
          && editorDraft.value.categoryId !== (baselineTask?.categoryId || ""))
      );
      if (nodePlacementChanged) {
        const undoTicket = createUndoRegistrationTicket();
        const target = {
          placement: "inside",
          parentNodeId: editorDraft.value.parentId || null,
          parentId: editorDraft.value.parentId || null,
          categoryId: editorDraft.value.parentId ? null : (editorDraft.value.categoryId || null),
          targetType: editorDraft.value.parentId
            ? "task"
            : editorDraft.value.categoryId ? "category" : null,
          targetNodeId: editorDraft.value.parentId || null,
          targetId: editorDraft.value.parentId || editorDraft.value.categoryId || null,
          ...treeNamespace(editorDraft.value),
        };
        const moveResponse = !workspace.value.hasTaskNodeContract || currentNode?.legacyNode
          ? await taskApi.moveTask(taskId, target, currentNodeWriteContext(currentNode))
          : await taskApi.moveTaskNode(
            editTarget.nodeId,
            target,
            {
              ...editTarget.nodeWriteContext,
              ...currentWriteContext(),
            },
        );
        mergeResponseContext(moveResponse);
        registerUndoFromResponse(moveResponse, "移动任务节点", undoTicket);
      }
      taskDetailRecord.value = { ...selectedTaskDetail.value, ...responseTask };
      taskAttachments.value = normalizedTaskAttachments(responseTask);
      nodeDetailEditTarget.value = {
        ...editTarget,
        writeContext: currentWriteContext(item),
        baseline: {
          content,
          detailHtml,
          assigneeUserIds: nextAssigneeUserIds,
          assigneeDepartmentId: responseTask.assigneeDepartmentId || "",
          participantUserIds: nextParticipantUserIds,
          startDate: editorDraft.value.startDate || "",
          estimatedCompletionDate: editorDraft.value.estimatedCompletionDate || "",
          taskLabels: [...(responseTask.taskLabels || [])],
          planningHorizon: responseTask.planningHorizon || "short",
          completionConfirmationRequired: editorDraft.value.completionConfirmationRequired === true,
          parentId: editorDraft.value.parentId || "",
          categoryId: editorDraft.value.categoryId || "",
          tagId: editorDraft.value.tagId || "",
        },
        nodeWriteContext: currentNodeWriteContext({
          ...currentNode,
          nodeVersion: nodePlacementChanged
            ? Number(currentNode?.nodeVersion || 0) + 1
            : currentNode?.nodeVersion,
        }),
      };
      const attachmentsSaved = await persistTaskAttachments(
        taskId,
        nodeDetailEditTarget.value.writeContext,
      );
      // PATCH returns the complete, permission-checked task. Content/date
      // changes already update every reference and the calendar locally.
      // Reload only when placement, access/directory or attachments can have
      // changed independently of that response.
      const needsProjectionRefresh = nodePlacementChanged || hadAttachmentChanges
        || (!responseEnvelope(response).documentStorageVersion
          && ["assigneeUserIds", "assigneeUserId", "assigneeDepartmentId"].some((key) => key in updatePayload))
        || orgRevisionBeforeSave !== String(workspace.value.orgRevision || "")
        || Number(workspace.value.revision) > revisionBeforeSave + 1
        || item.canViewDetails === false || item.detailsRedacted === true;
      refreshSucceeded = needsProjectionRefresh ? await refreshTaskSurfaces() : true;
      if (!needsProjectionRefresh) emit("updated", workspace.value);
      if (refreshSucceeded) {
        selectedTaskId.value = taskId;
        const refreshedTask = accessibleTasksById.value.get(taskId);
        if (refreshedTask) {
          nodeDetailEditTarget.value = {
            ...nodeDetailEditTarget.value,
            writeContext: currentWriteContext(refreshedTask),
          };
        }
      }
      if (!attachmentsSaved) {
        nodeDetailEditSnapshot.value = taskDetailEditFingerprint(
          { ...editorDraft.value, detailHtml },
          { pendingFiles: [], removedIds: [] },
        );
        showNotice("任务信息已保存，但部分附件保存失败，请重试", "warning");
        return;
      }
      if (needsProjectionRefresh && refreshSucceeded && nodeDetailOpen.value) {
        await loadTaskDetail(accessibleTasksById.value.get(taskId), { force: true });
      }
      successMessage = "任务已保存";
    }
    if (wasEditing) {
      nodeDetailEditing.value = false;
      nodeDetailEditKind.value = "";
      nodeDetailEditSnapshot.value = "";
      nodeDetailEditTarget.value = blankNodeDetailEditTarget();
      editorMode.value = "create";
      editorDraft.value = blankTaskDraft();
      resetTaskAttachmentEdit();
    } else {
      resetTaskEditor();
    }
    if (!refreshSucceeded) {
      if (wasEditing) closeNodeDetail();
      showNotice(`${successMessage}，但工作区刷新失败，请点击重试`, "warning");
    } else {
      if (wasEditing && nodeDetailOpen.value) focusNodeDetailEditAction("task");
    }
  } catch (reason) {
    if (wasEditing) {
      if (!disposed && nodeDetailOpen.value && selectedTaskId.value === editTarget?.id
        && sessionContextKey(props.session) === saveSessionKey) {
        nodeDetailSaveError.value = reason?.message || "任务保存失败，请重试";
      }
    } else reportError(reason, "任务保存失败");
  } finally {
    saving.value = false;
  }
}

function documentPositionCapabilities(positionId) {
  return documentCapabilitiesByPosition.value.get(String(positionId || "")) || {};
}

function taskDeleteActionLabel(task) {
  return task?.isReference ? "移除引用" : "删除任务";
}

function taskNodeDeleteContext(task) {
  const nodeBranch = task?.nodeId
    ? findTreeBranch(treeRoot.value, treeNodeId("task", task.nodeId))
    : null;
  return {
    ...task,
    ...(task?.timelineProjection ? {
      kind: "task",
      hasLinkedNodes: Number(task.timelineLocationCount) > 1,
      nodeRemovalScope: "",
    } : {}),
    nodeChildCount: Array.isArray(nodeBranch?.children) ? nodeBranch.children.length : 0,
    // The backend only supplies the global count to users entitled to remove
    // the shared task. Do not infer unseen linked positions from a projection.
    locationCount: Math.max(0, Number(task?.deletionLocationCount) || 0),
  };
}

function canDeleteCurrentTaskNode(task) {
  if (task?.removalBlockedReason) return false;
  if (task?.timelineProjection) {
    return timelineEditablePosition(task) && task.isReference === true;
  }
  return Boolean(
    workspace.value.hasTaskNodeContract
    && task?.nodeId
    && !task.legacyNode
    && task.canRemoveNode === true
    && task.isReference === true,
  );
}

function openTaskDeleteChoices(task = selectedTask.value) {
  if (mutationBlockedByUndo() || !task) return;
  if (!canDeleteCurrentTaskNode(task) && task.canDeleteTask !== true) return;
  pendingDelete.value = { type: "task-choice", target: taskNodeDeleteContext(task) };
}

function canDeleteNodeSelection(nodes) {
  if (!nodes.length || nodes.some((node) => !node || node.isProjectionContext)) return false;
  const dated = nodes[0].timelineProjection === true;
  return nodes.every((node) => {
    if ((node.timelineProjection === true) !== dated) return false;
    if (dated) {
      if (!timelineEditablePosition(node) || node.timelineDate !== nodes[0].timelineDate) return false;
      return node.kind !== "task" || (node.isReference === true ? canDeleteCurrentTaskNode(node) : node.canDeleteTask === true);
    }
    if (node.virtual || node.kind !== "task" || node.legacyNode) return false;
    return isLabelNode(node) ? node.canRemoveNode === true
      : node.isReference === true ? canDeleteCurrentTaskNode(node) : node.canDeleteTask === true;
  });
}

async function deleteWholeNodeSelection(targets, removalContext = null) {
  if (mutationBlockedByUndo() || workspaceMutationBusy.value || !canDeleteNodeSelection(targets)) return;
  if (targets.some(node => node.kind === "task" && !isLabelNode(node) && node.isReference !== true)
    && !referencePreservingDeletionReady()) return;
  if (removalContext?.removalToken) return deleteNodeSelection(targets, removalContext);
  if (targets[0].timelineProjection) {
    const deleted = await runTimelineMutation(targets[0], {
      action: "delete-selection", sources: targets.map((node) => ({ ...timelineNodeReference(node), taskVersion: node.version })),
      ...currentWriteContext(),
    });
    if (deleted) {
      clearTreeNodeSelection();
      resetNodeClipboard();
      const refreshed = await loadWorkspace({ silent: true });
      if (!refreshed) showNotice("操作已完成，画布刷新失败，请手动刷新", "warning");
    }
    return;
  }
  const undoTicket = createUndoRegistrationTicket();
  const deleteContext = deletionContext();
  saving.value = true;
  try {
    const response = await taskApi.deleteSelectedNodes(targets.map((node) => ({
      kind: "task", id: node.nodeId, nodeVersion: node.nodeVersion, taskVersion: node.version,
      sourceTreeKey: treeNamespaceKey(treeAwareEntity(node, "task")),
    })), removalContext || currentWriteContext());
    mergeResponseContext(response);
    registerUndoFromResponse(response, "整体删除/移除", undoTicket);
    const result = responseEnvelope(response);
    const removedIds = new Set((result.removedNodeIds || []).map(String));
    const deletedIds = new Set((result.deletedTaskIds || []).map(String));
    if (removedIds.has(selectedTaskNodeId.value) || deletedIds.has(selectedTaskId.value)) closeNodeDetail();
    if ([nodeClipboard.value, ...(nodeClipboard.value.sources || [])].some((source) => (
      removedIds.has(source.sourceNodeId) || deletedIds.has(source.taskId)
    ))) resetNodeClipboard();
    clearTreeNodeSelection();
    const refreshed = await loadWorkspace({ silent: true });
    if (!refreshed) showNotice("操作已完成，画布刷新失败，请手动刷新", "warning");
  } catch (reason) {
    await reportDeletionError(reason, "整体删除/移除失败", deleteContext);
  } finally {
    saving.value = false;
  }
}

async function deleteNodeSelection(targets, removalContext = null) {
  if (mutationBlockedByUndo() || workspaceMutationBusy.value || !targets?.length) return;
  const labelsOnly = targets.every(isLabelNode);
  const undoTicket = createUndoRegistrationTicket();
  const deleteContext = deletionContext();
  saving.value = true;
  try {
    const response = await taskApi.removeTaskNodes(targets.map((node) => ({
      kind: "task", id: node.nodeId, nodeVersion: node.nodeVersion,
      sourceTreeKey: treeNamespaceKey(treeAwareEntity(node, "task")),
    })), removalContext || currentWriteContext());
    mergeResponseContext(response);
    registerUndoFromResponse(response, labelsOnly ? "删除标签" : "整体移除节点", undoTicket);
    const removedIds = new Set(targets.map((node) => `task:${node.nodeId}`));
    if ([nodeClipboard.value, ...(nodeClipboard.value.sources || [])].some((source) => removedIds.has(source.sourceId))) resetNodeClipboard();
    if (removedIds.has(selectedTreeNodeId.value)) clearTreeNodeSelection();
    const refreshed = await loadWorkspace({ silent: true });
    showNotice(refreshed ? labelsOnly ? "标签已删除" : `已整体移除 ${targets.length} 个节点`
      : "操作已完成，画布刷新失败，请手动刷新", refreshed ? "success" : "warning");
  } catch (reason) {
    await reportDeletionError(reason, "整体移除失败", deleteContext);
  } finally {
    saving.value = false;
  }
}

async function deleteTaskNode(task, removalContext = null) {
  if (mutationBlockedByUndo()) return;
  if (task?.timelineProjection) {
    if (!canDeleteCurrentTaskNode(task)) return;
    const removed = await runTimelineMutation(task, { action: "remove", sources: [timelineNodeReference(task)] });
    if (removed && selectedTaskNodeId.value === task.nodeId) {
      closeNodeDetail();
      clearTreeNodeSelection();
    }
    return;
  }
  if (
    !workspace.value.hasTaskNodeContract
    || !task?.nodeId
    || task.legacyNode
    || !canDeleteCurrentTaskNode(task)
  ) return;
  const undoTicket = createUndoRegistrationTicket();
  const deleteContext = deletionContext();
  saving.value = true;
  try {
    const response = await taskApi.removeTaskNode(
      task.nodeId,
      { ...currentNodeWriteContext(task), ...removalContext },
    );
    mergeResponseContext(response);
    registerUndoFromResponse(response, "从此处移除任务节点", undoTicket);
    if (nodeClipboard.value.sourceNodeId === task.nodeId) resetNodeClipboard();
    if (selectedTaskNodeId.value === task.nodeId) {
      closeNodeDetail();
      selectedTaskId.value = "";
      selectedTaskNodeId.value = "";
    }
    const refreshed = await loadWorkspace({ silent: true });
    showNotice(refreshed ? "已从当前位置移除，任务内容仍保留在任务合集"
      : "操作已完成，画布刷新失败，请手动刷新", refreshed ? "success" : "warning");
  } catch (reason) {
    await reportDeletionError(reason, "从当前位置移除失败", deleteContext);
  } finally {
    saving.value = false;
  }
}

function referencePreservingDeletionReady() {
  if (workspace.value.taskDeletionPreservesReferences === true) return true;
  showNotice("服务端更新后才可删除本体，避免旧服务清除其他位置的引用", "warning");
  return false;
}

async function deleteTask(task, confirmationContext = null) {
  if (mutationBlockedByUndo()) {
    return { ok: false, error: "正在撤销上一步操作，请稍候" };
  }
  if (!task || task.canDeleteTask !== true) {
    return { ok: false, error: "没有删除此任务的权限" };
  }
  if (!referencePreservingDeletionReady()) return { ok: false, error: "删除规则等待服务端更新" };
  const taskId = String(task.taskId || task.id || "");
  const undoTicket = createUndoRegistrationTicket();
  const deleteContext = deletionContext();
  saving.value = true;
  try {
    const response = await taskApi.deleteTask(taskId, {
      ...currentWriteContext(task),
      ...confirmationContext,
      ...(task.timelineProjection ? { todoPosition: { ...timelineNodeReference(task), effectiveDate: task.timelineDate,
        dailyArrangement: workspace.value.personalDailyArrangements === true && !todoFullTreeSelected.value } }
        : task.nodeId ? { sourceNodeId: task.nodeId } : {}),
    });
    mergeResponseContext(response);
    registerUndoFromResponse(response, "删除任务", undoTicket);
    if (nodeClipboard.value.kind === "task" && nodeClipboard.value.taskId === taskId) {
      resetNodeClipboard();
    }
    if (selectedTaskId.value === taskId) {
      closeNodeDetail();
      selectedTaskId.value = "";
      selectedTaskNodeId.value = "";
    }
    const refreshed = await refreshTaskSurfaces();
    showNotice(
      refreshed ? "本体已删除，引用已转为独立文本" : "操作已完成，但列表刷新失败，请手动刷新",
      refreshed ? "success" : "warning",
    );
    return { ok: true, error: "" };
  } catch (reason) {
    await reportDeletionError(reason, "任务删除失败", deleteContext);
    return { ok: false, error: reason?.message || "任务删除失败" };
  } finally {
    saving.value = false;
  }
}

function createNodeMoveContext() {
  return {
    operation: ++nodeMoveOperation,
    contextVersion: nodeMoveContextVersion,
    clipboardOperation: nodeClipboardOperation,
    projectionKey: activeProjectionKey(),
    sessionKey: sessionContextKey(props.session),
  };
}

function nodeMoveContextIsCurrent(context) {
  return Boolean(
    context
    && !disposed
    && context.operation === nodeMoveOperation
    && context.contextVersion === nodeMoveContextVersion
    && context.projectionKey === activeProjectionKey()
    && context.sessionKey === sessionContextKey(props.session),
  );
}

async function refreshProjectionAfterStaleMove() {
  if (disposed || !props.sessionReady || !hasSessionIdentity(props.session)) return;
  await loadWorkspace({ silent: true });
}

function transferDestinationContext(destination) {
  return transferDestinationVersions(destination, (id) => projectedTaskByNodeId.value.get(id));
}

async function refreshAfterTransferConflict(reason) {
  // A rejected operation is never replayed. Refresh the canvas so the next
  // deliberate drag starts with current positions and permissions.
  if (isTransferContextConflict(reason)) await loadWorkspace({ silent: true });
}

async function moveNode(
  { sourceId, targetId, sourceKind, targetKind, placement = "inside" },
  moveContext,
  { onCommitted } = {},
) {
  const sourceRef = parseTreeNodeId(sourceId);
  const targetRef = parseTreeNodeId(targetId);
  const normalizedSourceKind = sourceRef.kind || sourceKind;
  const normalizedTargetKind = targetRef.kind || targetKind;
  const normalizedPlacement = ["before", "after"].includes(placement)
    ? placement
    : "inside";
  const targetRoot = normalizedTargetKind === "map"
    ? projectionRootById.value.get(targetId) || findTreeBranch(treeRoot.value, targetId)
    : null;
  const targetCategory = normalizedTargetKind === "category"
    ? projectedCategoryById.value.get(targetRef.id)
    : null;
  const targetTask = normalizedTargetKind === "task"
    ? projectedTaskByNodeId.value.get(targetRef.id)
    : null;
  if (
    !["category", "task"].includes(normalizedSourceKind)
    || (!targetRoot && !targetCategory && !targetTask)
    || (normalizedPlacement !== "inside" && targetRoot)
  ) return false;

  const source = normalizedSourceKind === "category"
    ? projectedCategoryById.value.get(sourceRef.id)
    : projectedTaskByNodeId.value.get(sourceRef.id);
  if (
    !source
    || (normalizedSourceKind === "category" && source.canManage !== true)
    || (normalizedSourceKind === "task" && source.canMoveNode === false)
  ) return false;

  const sourceTreeNode = treeAwareEntity(source, normalizedSourceKind);
  const targetTreeNode = targetRoot
    || treeAwareEntity(targetCategory, "category")
    || treeAwareEntity(targetTask, "task");
  const dropContainer = normalizedPlacement === "inside"
    ? targetTreeNode
    : visualParentById.value.get(targetTreeNode?.sourceId || targetTreeNode?.id);
  const sourceContainer = visualParentById.value.get(
    sourceTreeNode?.sourceId || sourceTreeNode?.id,
  );
  const changesContainer = normalizedPlacement === "inside"
    || (sourceContainer?.sourceId || sourceContainer?.id) !== (dropContainer?.sourceId || dropContainer?.id);
  if (
    !targetTreeNode
    || !dropContainer
    || !sameTreeNamespace(sourceTreeNode, targetTreeNode)
    || !sameTreeNamespace(sourceTreeNode, dropContainer)
    || !canContainKind(dropContainer.kind, normalizedSourceKind)
  ) {
    showNotice(normalizedSourceKind === "category" ? "标签不能移动到该层级" : "任务不能移动到该层级");
    return false;
  }
  if (changesContainer && dropContainer.fixedRoot && (
    dropContainer.canAcceptDrop !== true
    || (normalizedSourceKind === "category" && dropContainer.canCreateCategory !== true)
    || (normalizedSourceKind === "task" && dropContainer.canCreateTask !== true)
  )) return false;
  if (
    normalizedSourceKind === "category"
    && changesContainer
    && dropContainer.kind === "map"
    && sourceTreeNode.canMoveToRoot !== true
  ) return false;
  if (changesContainer && dropContainer.kind === "category" && dropContainer.canManage !== true) return false;
  if (
    changesContainer
    && (dropContainer.isProjectionContext
    || (dropContainer.kind === "task" && dropContainer.canCreateNode !== true))
  ) return false;

  const targetEntityId = targetCategory?.id || targetTask?.nodeId || null;
  const relativePlacement = {
    placement: normalizedPlacement,
    targetType: normalizedTargetKind,
    targetId: targetEntityId,
  };
  const targetNamespace = treeNamespace(dropContainer);
  const containerEntityId = dropContainer.kind === "task"
    ? dropContainer.nodeId || ""
    : dropContainer.entityId || "";
  const parentId = dropContainer.kind === "task" ? containerEntityId : null;
  const categoryId = dropContainer.kind === "category"
    ? containerEntityId
    : dropContainer.kind === "task" ? dropContainer.categoryId || null : null;

  if (normalizedSourceKind === "category") {
    let response;
    const undoTicket = createUndoRegistrationTicket();
    try {
      response = await taskApi.updateCategory(source.id, {
        parentId: dropContainer.kind === "category" ? containerEntityId : null,
        parentNodeId: dropContainer.kind === "task" ? containerEntityId : null,
        placement: normalizedPlacement,
        targetType: targetEntityId ? normalizedTargetKind : null,
        targetId: targetEntityId,
        targetNodeId: normalizedTargetKind === "task" ? targetEntityId : null,
        ...targetNamespace,
      }, currentWriteContext());
    } catch (reason) {
      if (nodeMoveContextIsCurrent(moveContext)) reportError(reason, "标签移动失败");
      return false;
    }

    if (!nodeMoveContextIsCurrent(moveContext)) {
      await refreshProjectionAfterStaleMove();
      return true;
    }
    onCommitted?.();
    mergeResponseContext(response);
    registerUndoFromResponse(response, "移动标签", undoTicket);
    try {
      const projectionItem = reconcileRelativeProjectionOrder(
        "category",
        responseItem(response),
        relativePlacement,
      );
      const item = upsertCategoryProjection(projectionItem);
      if (item) mergeResponseContext(response);
      if (normalizedPlacement === "inside") {
        expandNodeDestination(targetId);
      }
      await loadWorkspace({ silent: true });
      if (!nodeMoveContextIsCurrent(moveContext)) {
        await refreshProjectionAfterStaleMove();
        return true;
      }
      selectedTaskId.value = "";
      selectedTaskNodeId.value = "";
      selectedCategoryId.value = source.id;
    } catch (reason) {
      if (nodeMoveContextIsCurrent(moveContext)) await loadWorkspace({ silent: true });
    }
    return true;
  }

  let response;
  const undoTicket = createUndoRegistrationTicket();
  try {
    const target = {
      parentNodeId: parentId,
      parentId,
      categoryId,
      placement: normalizedPlacement,
      targetType: targetEntityId ? normalizedTargetKind : null,
      targetId: targetEntityId,
      ...targetNamespace,
    };
    response = !workspace.value.hasTaskNodeContract || source.legacyNode
      ? await taskApi.moveTask(source.taskId, target, currentNodeWriteContext(source))
      : await taskApi.moveTaskNode(source.nodeId, {
        ...target,
        targetNodeId: normalizedTargetKind === "task" ? targetEntityId : null,
        ...transferDestinationContext(target),
      }, currentNodeWriteContext(source));
  } catch (reason) {
    if (nodeMoveContextIsCurrent(moveContext)) {
      reportError(reason, "任务移动失败");
      await refreshAfterTransferConflict(reason);
    }
    return false;
  }

  if (!nodeMoveContextIsCurrent(moveContext)) {
    await refreshProjectionAfterStaleMove();
    return true;
  }
  onCommitted?.();
  mergeResponseContext(response);
  registerUndoFromResponse(response, "移动任务节点", undoTicket);
  try {
    mergeResponseContext(response);
    if (normalizedPlacement === "inside") {
      expandNodeDestination(targetId);
    }
    await loadWorkspace({ silent: true });
    if (!nodeMoveContextIsCurrent(moveContext)) {
      await refreshProjectionAfterStaleMove();
      return true;
    }
    selectedCategoryId.value = "";
    selectedTaskNodeId.value = source.nodeId;
    selectedTaskId.value = source.taskId;
  } catch (reason) {
    // The server transaction is already committed. Recover from authoritative
    // data without turning a successful move into a retryable paste failure.
    if (nodeMoveContextIsCurrent(moveContext)) await loadWorkspace({ silent: true });
  }
  return true;
}

function localBatchTransferSources(sourceIds = [], mode = "move") {
  const sources = [];
  const seen = new Set();
  for (const sourceId of sourceIds) {
    const sourceRef = parseTreeNodeId(sourceId);
    if (!["category", "task"].includes(sourceRef.kind) || seen.has(sourceId)) continue;
    const source = sourceRef.kind === "category"
      ? projectedCategoryById.value.get(sourceRef.id)
      : projectedTaskByNodeId.value.get(sourceRef.id);
    const sourceTreeNode = treeAwareEntity(source, sourceRef.kind);
    const allowed = sourceRef.kind === "category"
      ? source?.canManage === true
      : mode === "move"
        ? source?.canMoveNode !== false
        : Boolean(source && !source.legacyNode && source.canViewDetails !== false);
    if (
      !source
      || !allowed
      || sourceTreeNode?.virtual
      || sourceTreeNode?.isProjectionContext
    ) return null;
    seen.add(sourceId);
    sources.push({
      kind: sourceRef.kind,
      id: sourceRef.kind === "task" ? String(source.nodeId || sourceRef.id) : String(source.id || sourceRef.id),
      sourceTreeKey: treeNamespaceKey(sourceTreeNode),
      nodeVersion: sourceRef.kind === "task" ? source.nodeVersion ?? null : null,
      title: sourceRef.kind === "category"
        ? source.name || "未命名标签"
        : source.content || "未命名任务",
    });
  }
  return sources.length ? sources : null;
}

async function transferNodeBatch(
  payload,
  moveContext,
  { sourceOverride = null, announceCrossTreeCopy = false } = {},
) {
  const mode = payload.operation === "copy" ? "copy" : "move";
  const sources = Array.isArray(sourceOverride) && sourceOverride.length
    ? sourceOverride
    : localBatchTransferSources(payload.sourceIds || [payload.sourceId], mode);
  if (!sources) {
    showNotice("选中的节点不能整体执行当前操作");
    return false;
  }
  const destinationKind = sources.some((source) => source.kind === "category")
    ? "category"
    : "task";
  const destination = resolveNodeDestination({ ...payload,
    sourceIds: sources.map((source) => treeNodeId(source.kind, source.id)) }, destinationKind);
  if (!destination) {
    showNotice("当前目标位置不能接收选中的全部节点");
    return false;
  }
  if (announceCrossTreeCopy || mode === "copy") {
    showNotice(`跨固定根拖动已自动改为复制，原节点保留，正在复制 ${sources.length} 个节点及各自全部下级`);
  }

  const undoTicket = createUndoRegistrationTicket();
  let response;
  try {
    response = await taskApi.batchTransferTreeNodes({
      mode,
      ...(mode === "copy" ? { copyBehavior: "independent", includeDescendants: true } : {}),
      sources,
      parentNodeId: destination.parentNodeId,
      categoryId: destination.categoryId,
      targetType: destination.targetType,
      targetCategoryId: destination.targetCategoryId,
      targetNodeId: destination.targetNodeId,
      targetId: destination.targetId,
      placement: destination.placement,
      departmentPositions: destination.departmentPositions,
      ...destination.namespace,
      ...transferDestinationContext(destination),
    }, currentWriteContext());
  } catch (reason) {
    if (nodeMoveContextIsCurrent(moveContext)) {
      reportError(reason, mode === "copy" ? "选中节点复制失败" : "选中节点移动失败");
      await refreshAfterTransferConflict(reason);
    }
    return false;
  }

  if (!nodeMoveContextIsCurrent(moveContext)) {
    await refreshProjectionAfterStaleMove();
    return true;
  }
  mergeResponseContext(response);
  registerUndoFromResponse(
    response,
    mode === "copy" ? "批量复制节点" : "批量移动节点",
    undoTicket,
  );
  expandNodeDestination(payload.targetId);
  const workspaceReloaded = await loadWorkspace({ silent: true });
  const actionLabel = mode === "copy" ? "复制" : "移动";
  if (!workspaceReloaded) {
    showNotice(`节点已整体${actionLabel}，但画布刷新失败，请手动刷新`, "warning");
  } else if (mode === "copy") {
    showNotice(`已整体复制 ${sources.length} 个节点及各自全部下级`, "success");
  }
  return true;
}

async function handleExternalBatchCopy(destination, sources) {
  if (mutationBlockedByUndo() || nodeMoveBusy.value) return false;
  const moveContext = createNodeMoveContext();
  nodeMoveBusy.value = true;
  try {
    return await transferNodeBatch({
      ...destination,
      operation: "copy",
      sourceIds: sources.map((source) => treeNodeId(source.kind, source.id)),
    }, moveContext, {
      sourceOverride: sources,
      announceCrossTreeCopy: true,
    });
  } finally {
    if (moveContext.operation === nodeMoveOperation) nodeMoveBusy.value = false;
  }
}

function timelineRevision(day, daily = workspace.value.personalDailyArrangements === true && !todoFullTreeSelected.value) {
  const state = timelineStateForDate(day, daily);
  return { baseEffectiveDate: state.effectiveDate || "0001-01-01", baseVersion: state.version || 0,
    dailyArrangement: daily,
    fullTree: todoFullTreeSelected.value };
}

function timelineNodeReference(node) {
  if (isPersonalTaskGroup(node) || node?.timelineType === "task-horizon-group") return { kind: "day" };
  if (node?.timelineNodeId) return { kind: "category", id: String(node.timelineNodeId) };
  if (node?.kind === "task") return { kind: "task", id: String(node.taskId || node.entityId || ""),
    ...(node.timelineIncomingEntry ? { incomingEntry: true } : {}),
    ...(node.timelineOtherReference ? { otherReference: true } : {}) };
  if (node?.timelineUncategorized) return { kind: "other" };
  if (node?.timelineType === "day") return { kind: "day" };
  return { kind: "category", id: String(node?.timelineCategoryId || "") };
}

function timelineEditablePosition(node) {
  return Boolean(node?.timelineProjection && node.timelineMoveEnabled
    && !node.timelineIncomingEntry && !node.timelineIncomingGroup && !node.timelineUncategorized);
}

function timelinePasteablePosition(node) {
  return Boolean(!viewingOtherPersonalWork.value && node && !node.timelineIncomingGroup && !node.timelineIncomingEntry
    && (timelineEditablePosition(node) || node.timelineMemoRoot || node.timelineType === "day" || isPersonalTaskGroup(node)
      || (node.timelineType === "task-horizon-group" && node.timelineTaskGroup === "active"
        && ["short", "all"].includes(node.timelineTaskHorizon))));
}

function canRemoveTimelineSelection(nodes) {
  if (!nodes.length || nodes.some((node) => !timelineEditablePosition(node))) return false;
  return nodes.every((node) => node.kind !== "task"
    || node.isReference === true);
}

function timelineIsPast(node) {
  return Boolean(node?.timelineDate && node.timelineDate < workflowDate.value);
}

function timelineCopyablePosition(node) {
  return !node?.personalSummary && !node?.timelineDailyIncoming && !viewingOtherPersonalWork.value && (timelineEditablePosition(node) || Boolean(node?.timelineProjection
    && node.kind === "task" && node.canViewDetails !== false));
}

function timelineHasTask(node) {
  return node?.kind === "task" || (node?.children || []).some(timelineHasTask);
}

function addTimelineClipboardGroup(nodes, addGroup) {
  const multiple = nodes.length > 1;
  const copyable = nodes.every(timelineCopyablePosition)
    && nodes.every((node) => node.timelineDate === nodes[0].timelineDate);
  const referenceCurrent = !multiple && copyable && nodes[0].kind === "task";
  const referenceFull = copyable && nodes.some(timelineHasTask);
  const actions = [];
  if (nodes.some(timelineCopyablePosition)) actions.push({
    id: multiple ? "copy-subtree" : "copy-current", label: "复制", icon: Copy, disabled: !copyable,
    options: [
      { id: "copy-current", label: "当前", disabled: multiple || !copyable, shortcut: multiple ? undefined : "Ctrl+C" },
      { id: "copy-subtree", label: "全级", disabled: !copyable, shortcut: multiple ? "Ctrl+C" : undefined },
    ],
  }, {
    id: referenceCurrent ? "reference-current" : "reference-subtree", label: "引用", icon: Link2,
    disabled: !referenceFull,
    options: [
      { id: "reference-current", label: "当前", disabled: !referenceCurrent },
      { id: "reference-subtree", label: "全级", disabled: !referenceFull },
    ],
  }, { id: "cut", label: "剪切",
    icon: Scissors, shortcut: "Ctrl+X", disabled: !copyable || !nodes.every(timelineEditablePosition),
    options: [{ id: "cut", label: "全级", shortcut: "Ctrl+X", disabled: !copyable || !nodes.every(timelineEditablePosition) }] });
  const clipboard = nodeClipboard.value;
  if (!multiple && (clipboard.domain === "timeline" || clipboard.copyBehavior === "reference") && clipboard.mode
    && timelinePasteablePosition(nodes[0])) {
    actions.push({ id: "paste", label: "粘贴", icon: ClipboardPaste, shortcut: "Ctrl+V" });
  }
  addGroup("clipboard", "剪贴板操作", actions, { framed: true });
}

function setTimelineClipboard(payload, mode) {
  if (mutationBlockedByUndo({ allowTaskQueue: true }) || nodeMoveBusy.value || saving.value) return;
  const ids = copySelectionIds(payload.sourceId, false);
  const includeDescendants = mode === "cut" || ids.length > 1
    || payload.includeDescendants === true || payload.copyScope === "subtree";
  const nodes = copySelectionIds(payload.sourceId, includeDescendants)
    .map((id) => findTreeBranch(treeRoot.value, id));
  if (!nodes.length || nodes.some((node) => !(mode === "cut" ? timelineEditablePosition(node) : timelineCopyablePosition(node)))
    || nodes.some((node) => node.timelineDate !== nodes[0].timelineDate)) {
    showNotice("请选择同一天的标签或任务");
    return;
  }
  if (payload.copyBehavior === "reference" && !(includeDescendants
    ? nodes.some(timelineHasTask) : nodes.every((node) => node.kind === "task"))) return;
  const sources = nodes.map((node) => ({ mode, domain: "timeline", kind: node.kind,
    entityId: String(timelineNodeReference(node).id), sourceId: node.id,
    reference: timelineNodeReference(node), sourceDate: node.timelineDate, title: node.title,
    sourceDailyArrangement: workspace.value.personalDailyArrangements === true && !todoFullTreeSelected.value,
    sourceRevision: timelineRevision(node.timelineDate),
    sourceMapVersions: mapWriteContext(workspace.value).mapVersions,
    sourceTaskVersions: mapWriteContext(workspace.value).taskVersions,
    timelineTaskGroup: node.timelineTaskGroup,
    includeDescendants, copyScope: includeDescendants ? "subtree" : "current" }));
  nodeClipboardOperation += 1;
  clearTaskNodeClipboard(nodeClipboardOwner());
  nodeClipboard.value = { ...sources[0], sources, selectedIds: ids,
    copyBehavior: payload.copyBehavior === "reference" ? "reference" : "independent" };
  if (mode === "copy") saveTaskNodeClipboard(nodeClipboardOwner(), nodeClipboard.value);
  showNotice(mode === "cut" ? "已剪切，粘贴后移动" : "已复制，可粘贴到工作计划的标签或任务下", "success");
}

async function runTimelineMutation(target, payload, queued = false) {
  if (mutationBlockedByUndo({ allowTaskQueue: queued }) || nodeMoveBusy.value || saving.value) return false;
  if (payload.action === "convert" && payload.displayType === "task" && timelineIsPast(target)) {
    showNotice("过去日期不能新增任务，可新增标签或整理已有任务");
    return false;
  }
  const context = createNodeMoveContext();
  const deleteContext = deletionContext();
  const undoTicket = createUndoRegistrationTicket();
  nodeMoveBusy.value = true;
  try {
    const day = target.timelineDate;
    const response = await taskApi.actOnTodoTimelineNodes({ effectiveDate: day,
      dayTaskIds: [...new Set(todoTimelineTaskPlacements.value.filter((node) => node.timelineDate === day).map((node) => node.taskId))],
      ...timelineRevision(day), ...payload,
      ...(payload.action === "convert" ? { ...currentWriteContext(),
        taskVersions: taskConversionVersions([target], tasksById.value) } : {}) });
    if (!nodeMoveContextIsCurrent(context)) { await refreshProjectionAfterStaleMove(); return true; }
    if (payload.action !== "convert") applyTimelineResponse(response);
    registerUndoFromResponse(response, payload.action === "convert" ? "转换节点" : "脑图操作", undoTicket);
    if (payload.action === "convert") {
      await reconcileTimelineConversion(response, context);
      if (!nodeMoveContextIsCurrent(context)) return true;
      const ref = responseEnvelope(response).roots?.[0];
      const monthKey = target.id.match(/^(?:task:)?todo-timeline:(?:category:)?(\d{4}-\d{2}):/)?.[1] || day.slice(0, 7);
      if (ref?.id) {
        const nextId = payload.displayType === "task"
          ? `task:todo-timeline:${monthKey}:${day}:node:${ref.id}`
          : `todo-timeline:category:${monthKey}:${day}:${ref.id}`;
        const collapsed = new Set(collapsedTaskIds.value);
        if (collapsed.has(target.id)) collapsed.add(nextId);
        else collapsed.delete(nextId);
        collapsedTaskIds.value = collapsed;
        const nextNode = findTimelineDisplayNode(nextId, target.timelineTaskHorizon, target.timelineAssigneeBranch);
        if (nextNode) selectTreeNode(nextNode.id, nextNode, { openDetail: false });
      }
    } else if (responseEnvelope(response).reloadWorkspace && !await refreshTaskSurfaces()) {
      showNotice("转换已保存，但页面刷新失败，请手动刷新", "warning");
    }
    return true;
  } catch (reason) {
    if (payload.action === "convert") await reportConversionError(reason, "时序节点转换失败", deleteContext);
    else if (["remove", "delete", "delete-selection"].includes(payload.action)) {
      await reportDeletionError(reason, "时序节点操作失败", deleteContext);
    }
    else {
      reportError(reason, "时序节点操作失败");
      if (reason?.code === "TODO_TIMELINE_CONFLICT") await loadWorkspace({ silent: true });
    }
    return false;
  } finally {
    if (context.operation === nodeMoveOperation) nodeMoveBusy.value = false;
  }
}

async function pasteTimelineClipboard(payload, clipboard) {
  const clipboardOperation = nodeClipboardOperation;
  const target = findTreeBranch(treeRoot.value, payload.targetId);
  const sources = clipboard.sources || [clipboard];
  if (target && clipboard.mode === "cut") {
    const currentSources = sources.map((source) => timelineClipboardGroupSource(source));
    const error = personalTaskGroupMoveError(currentSources, target);
    if (error) { showNotice(error); return false; }
  }
  if (!timelinePasteablePosition(target)) {
    showNotice("请选择工作计划中的标签或任务");
    return false;
  }
  if (clipboard.mode !== "cut" && clipboard.copyBehavior !== "reference" && timelineIsPast(target)) {
    const hasTasks = sources.some((source) => {
      const node = findTreeBranch(treeRoot.value, source.sourceId);
      return node && (clipboard.includeDescendants ? timelineHasTask(node) : node.kind === "task");
    });
    if (hasTasks) {
      showNotice("过去日期不能复制出新任务，可引用已有任务");
      return false;
    }
  }
  let saved;
  if (clipboard.mode === "cut") {
    if (mutationBlockedByUndo({ allowTaskQueue: payload._queued === true }) || nodeMoveBusy.value || saving.value) return false;
    const context = createNodeMoveContext();
    nodeMoveBusy.value = true;
    try {
      const day = target.timelineDate;
      const response = await taskApi.moveTodoTimelineNodes({ effectiveDate: day,
        sourceMapVersions: clipboard.sourceMapVersions, sourceTaskVersions: clipboard.sourceTaskVersions,
        sourceDate: clipboard.sourceDate, targetDate: day, ...timelineRevision(day),
        sourceDailyArrangement: clipboard.sourceDailyArrangement ?? false,
        sourceRevision: clipboard.sourceRevision || timelineRevision(clipboard.sourceDate, clipboard.sourceDailyArrangement === true),
        sources: sources.map((source) => source.reference), target: timelineNodeReference(target), placement: "inside" });
      if (nodeMoveContextIsCurrent(context)) { applyTimelineResponse(response); registerUndoFromResponse(response, "移动日期安排"); }
      else await refreshProjectionAfterStaleMove();
      saved = true;
    } catch (reason) { reportError(reason, "移动失败"); }
    finally { if (context.operation === nodeMoveOperation) nodeMoveBusy.value = false; }
    if (saved) { nodeClipboardOperation += 1; nodeClipboard.value = blankNodeClipboard(); }
  } else {
    saved = await runTimelineMutation(target, { action: clipboard.copyBehavior === "reference" ? "reference" : "copy",
      sourceMapVersions: clipboard.sourceMapVersions, sourceTaskVersions: clipboard.sourceTaskVersions,
      fullTree: true,
      sourceDate: clipboard.sourceDate, sources: sources.map((source) => source.reference),
      sourceDailyArrangement: clipboard.sourceDailyArrangement ?? false,
      sourceRevision: timelineRevision(clipboard.sourceDate, clipboard.sourceDailyArrangement === true),
      target: timelineNodeReference(target), includeDescendants: clipboard.includeDescendants }, payload._queued === true);
    if (saved && !payload._queued && clipboardOperation === nodeClipboardOperation) {
      nodeClipboard.value = advanceMapClipboard(nodeClipboard.value, mapWriteContext(workspace.value));
      saveTaskNodeClipboard(nodeClipboardOwner(), nodeClipboard.value);
    }
    if (saved) showNotice(clipboard.copyBehavior === "reference" ? "引用成功" : "复制成功", "success");
  }
  if (saved) expandNodeDestination(payload.targetId);
  return saved;
}

function timelineClipboardGroupSource(source) {
  const current = findTreeBranch(treeRoot.value, source.sourceId);
  if (current?.timelineTaskGroup) return current;
  // A cut made from a dated projection still refers to this same shared tree.
  // Resolve its current branch instead of trusting an old clipboard grouping.
  const reference = source.reference;
  let match = null;
  const visit = (node) => {
    if (!node || match) return;
    if (node.timelineTaskGroup && !isPersonalTaskGroup(node)) {
      const candidate = timelineNodeReference(node);
      if (candidate.kind === reference?.kind && candidate.id === reference?.id) match = node;
    }
    (node.children || []).forEach(visit);
  };
  visit(treeRoot.value);
  return match || current || source;
}

async function moveTimelineNodes(payload, moveContext) {
  const sourceIds = uniqueExternalAssigneeIds(payload.sourceIds?.length ? payload.sourceIds : [payload.sourceId]);
  const sources = sourceIds.map((id) => findTreeBranch(treeRoot.value, String(id || "")));
  const target = findTreeBranch(treeRoot.value, String(payload.targetId || ""));
  const day = sources[0]?.timelineDate;
  const groupError = personalTaskGroupMoveError(sources, target);
  if (groupError) { showNotice(groupError); return false; }
  if (target?.timelineIncomingGroup || target?.timelineIncomingEntry) {
    showNotice("他人交办我的为动态分组，请整理到当天日志的标签或任务下");
    return false;
  }
  if (!day || sources.some((node) => !node?.timelineMoveEnabled || node.timelineDate !== day)
    || !target?.timelineProjection || (!workspace.value.personalDailyArrangements && target.timelineDate !== day)) {
    showNotice("只能整理同一天的时序节点");
    return false;
  }
  try {
    const response = await taskApi.moveTodoTimelineNodes({
      effectiveDate: target.timelineDate, sourceDate: day, targetDate: target.timelineDate,
      sources: sources.map(timelineNodeReference), target: timelineNodeReference(target),
      dayTaskIds: [...new Set(todoTimelineTaskPlacements.value.filter((node) => node.timelineDate === day).map((node) => node.taskId))],
      placement: payload.placement || "inside", ...timelineRevision(target.timelineDate),
      sourceRevision: timelineRevision(day),
    });
    if (!nodeMoveContextIsCurrent(moveContext)) {
      await refreshProjectionAfterStaleMove();
      return true;
    }
    applyTimelineResponse(response);
    const expanded = new Set(collapsedTaskIds.value);
    // Apply after the new tree restores its folding memory, including a leaf
    // that has just gained its first child. Relative sorting leaves it alone.
    if (!payload.placement || payload.placement === "inside") expanded.delete(target.id);
    sources.forEach((source) => {
      if (!source.timelineIncomingEntry || source.kind !== "task") return;
      const primaryId = treeNodeId("task", `todo-timeline:${source.nodeId.split(":")[1]}:${day}:${source.taskId}`);
      let parent = visualParentById.value.get(primaryId);
      while (parent) {
        expanded.delete(parent.id);
        parent = visualParentById.value.get(parent.id);
      }
    });
    collapsedTaskIds.value = expanded;
    registerUndoFromResponse(response, "移动日期安排");
    // The acknowledged snapshot already contains the final order. Rebuilding
    // locally avoids both a full workspace reload and a transient wrong parent.
    return true;
  } catch (reason) {
    if (nodeMoveContextIsCurrent(moveContext)) {
      reportError(reason, "时序节点移动失败");
      if (reason?.code === "TODO_TIMELINE_CONFLICT") await loadWorkspace({ silent: true });
    }
    return false;
  }
}

async function referenceDailyIncoming(payload) {
  if (!workspace.value.dailyIncomingReferences || !workspace.value.personalDailyArrangements
    || viewingOtherPersonalWork.value || todoFullTreeSelected.value) return false;
  if (!payload._queued && workspace.value.queuedTreeOperations) return enqueueTreeChange("incoming", payload);
  if (mutationBlockedByUndo({ allowTaskQueue: payload._queued === true }) || nodeMoveBusy.value) return false;
  const sources = (payload.sourceIds || [payload.sourceId]).map((id) => findTreeBranch(treeRoot.value, id));
  const target = findTreeBranch(treeRoot.value, payload.targetId);
  const day = payload.calendarDate || target?.timelineDate;
  if (!sources.length || sources.some((node) => !node?.timelineDailyIncoming || !node.timelineMoveEnabled)
    || !calendarDate(day) || (!payload.calendarDate && !timelinePasteablePosition(target))) return false;
  const context = createNodeMoveContext();
  nodeMoveBusy.value = true;
  try {
    const response = await taskApi.referenceAcrossViews({ sourceInbox: { userId: personalWorkOwnerId.value },
      sources: sources.map((node) => ({ kind: "task", id: node.taskId, effectiveDate: node.timelineDate })),
      includeDescendants: false, placement: payload.placement || "inside",
      targetTimeline: { effectiveDate: day, ...timelineRevision(day, true),
        target: payload.calendarDate ? { kind: "day" } : timelineNodeReference(target) },
    }, currentWriteContext());
    if (!nodeMoveContextIsCurrent(context)) { await refreshProjectionAfterStaleMove(); return true; }
    mergeResponseContext(response);
    applyTimelineResponse(response);
    registerUndoFromResponse(response, "引用到日期安排");
    if (!payload.placement || payload.placement === "inside") expandNodeDestination(payload.targetId);
    return true;
  } catch (reason) {
    if (nodeMoveContextIsCurrent(context)) reportError(reason, "待办提醒安排失败");
    return false;
  } finally { if (context.operation === nodeMoveOperation) nodeMoveBusy.value = false; }
}

async function moveDepartmentLayout(payload, moveContext) {
  if (activeView.value !== "department" || departmentPreferenceBusy.value) return false;
  const source = findTreeBranch(treeRoot.value, payload.sourceId);
  const target = findTreeBranch(treeRoot.value, payload.targetId);
  if (!source?.canMoveDepartment) return false;
  const placement = payload.placement || "inside";
  const parents = new Map([...visualParentById.value].map(([id, parent]) => [id, parent.id]));
  const evaluation = departmentLayoutDrop(source, target, parents, placement);
  if (evaluation.state !== "valid") {
    showNotice(evaluation.message);
    return false;
  }
  const items = departmentRootOrder(workspace.value.departmentRoots,
    treeRoot.value.children.filter(node => node.departmentGroup).map(node => node.treeDepartmentId),
    source.treeDepartmentId, target.treeDepartmentId, placement);
  if (!items || !await saveDepartmentPreferences(items, { reportFailure: true, movingDepartment: true })) return false;
  if (!nodeMoveContextIsCurrent(moveContext)) return true;
  clearUndoAction();
  selectTreeNode(source.id, source);
  return true;
}

function canQueueTreeMove(payload) {
  if (!workspace.value.queuedTreeOperations || viewingOtherPersonalWork.value || payload.reset) return false;
  // Department root order is a personal preference, not a shared tree command.
  if (payload.operation === "department-layout") return false;
  if (payload.operation === "timeline-move") return true;
  return (payload.sourceIds || [payload.sourceId]).every((id) => {
    const ref = parseTreeNodeId(id);
    return ref.kind === "task" && projectedTaskByNodeId.value.get(ref.id)?.legacyNode !== true;
  });
}

function canQueueTreePaste(clipboard) {
  return workspace.value.queuedTreeOperations && !viewingOtherPersonalWork.value && clipboard?.mode
    && (clipboard.domain === "timeline" || (clipboard.kind === "task" && Boolean(clipboard.copyBehavior || clipboard.mode === "cut")));
}

function localDocumentPosition(node) {
  if (!workspace.value.taskMapLocalEdits || !node || node.manualArchive || node.optimisticPending
    || node.timelineIncomingEntry || node.timelineIncomingGroup || viewingOtherPersonalWork.value) return null;
  const position = [node.timelineNodeId, node.nodeId, node.entityId, node.id]
    .map(parseMapPosition).find(Boolean);
  let map = position && workspace.value.taskMapDocuments.find(item => item.id === position.mapId);
  if (!map && node.timelineProjection) {
    const kind = node.timelineMemoRoot || todoMemoSelected.value ? "memo" : todoFullTreeSelected.value ? "collection" : "daily";
    map = workspace.value.taskMapDocuments.find(item => item.kind === kind
      && item.ownerUserId === personalWorkOwnerId.value && (kind !== "daily" || item.effectiveDate === node.timelineDate));
  }
  if (!map && node.kind === "map") {
    const namespace = treeNamespace(node);
    map = workspace.value.taskMapDocuments.find(item => item.kind === "tree"
      && item.scope === namespace.treeScope && String(item.departmentId || "") === String(namespace.treeDepartmentId || "")
      && String(item.viewId || "") === String(namespace.treeViewId || "")
      && String(item.ownerUserId || "") === String(namespace.treeUserId || ""));
  }
  if (!map?.canManage) return null;
  const id = position?.nodeId || map.document.rootId;
  const row = map.document.nodes.find(item => item.id === id);
  return row ? { map, row } : null;
}

function tryLocalDocumentMove(payload) {
  if (payload.reset || payload.operation === "copy" || payload.operation === "department-layout"
    || taskSaveState.value.error || mutationBlockedByUndo({ allowTaskQueue: true })) return false;
  const sourceIds = payload.sourceIds?.length ? payload.sourceIds : [payload.sourceId];
  const positions = sourceIds.map(id => localDocumentPosition(findTreeBranch(treeRoot.value, id)));
  const target = localDocumentPosition(findTreeBranch(treeRoot.value, payload.targetId));
  if (!target || !positions.length || positions.some(position => !position || position.map.id !== target.map.id)) return false;
  if (positions.some(({ map, row }) => map.nodeCapabilities?.[row.id]?.canMoveNode !== true)) return false;
  try {
    mapLocalEdits.enqueue(target.map, { action: "move", nodeIds: positions.map(position => position.row.id),
      targetId: target.row.id, placement: payload.placement || "inside" }, currentWriteContext());
    if (!payload.placement || payload.placement === "inside") expandNodeDestination(payload.targetId);
    if (nodeClipboard.value.mode === "cut" && sourceIds.includes(nodeClipboard.value.sourceId)) resetNodeClipboard();
  } catch (reason) { showNotice(reason.message); }
  return true;
}

function saveLocalTextCreate(draft, value, intent) {
  if (draft.kind !== "category" || draft.createContext?.queuedAnchorId) return false;
  const anchor = findTreeBranch(treeRoot.value, draft.createContext?.anchorNodeId);
  const position = localDocumentPosition(anchor);
  if (!position || position.map.nodeCapabilities?.[position.row.id]?.canCreateNode !== true) return false;
  const nodeId = crypto.randomUUID();
  try {
    mapLocalEdits.enqueue(position.map, { action: "create-text", id: nodeId, text: value,
      targetId: position.row.id, placement: draft.createContext.relation === "sibling" ? "after" : "inside" }, currentWriteContext());
    if (draft.createContext.relation === "child") expandNodeDestination(anchor.id);
    resetNodeRename();
    const canonical = `map:${position.map.id}:${nodeId}`;
    const locate = node => node?.nodeId === canonical || node?.timelineNodeId === canonical || node?.entityId === canonical ? node
      : (node?.children || []).map(locate).find(Boolean);
    const created = locate(treeRoot.value);
    if (created) {
      selectTreeNode(created.id, created);
      if (intent.followupRelation) beginQuickNodeCreate({ id: created.id, node: created,
        relation: intent.followupRelation, createKind: shortcutCreateKind.value });
      else if (intent.reason !== "blur") focusTreeNode(created.id);
    }
  } catch (reason) { setInlineNodeRenameError(reason.message); }
  return true;
}

function enqueueTreeChange(kind, payload, clipboard = null) {
  if (mutationBlockedByUndo({ allowTaskQueue: true }) || saving.value || taskSaveState.value.error) return false;
  const target = findTreeBranch(canvasTreeRoot.value, payload.targetId);
  if ((!target && !["calendar", "pool", "task-reference"].includes(kind) && !payload.calendarDate) || target?.optimisticPending) return false;
  const command = createTreeCommand(baseTaskApi.runTreeOperation);
  const clipboardIsLocal = clipboard === nodeClipboard.value;
  const clipboardVersion = nodeClipboardOperation;
  const identity = sessionContextKey();
  const projection = loadedProjectionKey.value;
  const sources = clipboard?.sources?.length ? clipboard.sources : clipboard ? [clipboard] : [];
  const ids = clipboard ? sources.map((source) => source.sourceId) : payload.sourceIds || [payload.sourceId];
  let roots = clipboard?.previewNodes || treePreviewRoots(canvasTreeRoot.value, ids);
  if (roots.some((node) => node.optimisticPending)) return false;
  if (!roots.length && clipboard) roots = sources.map((source, index) => ({
    id: source.sourceId || `clipboard:${index}`, kind: source.kind || "task",
    title: source.title || "待保存节点", content: source.title || "待保存节点", children: [],
  }));
  if (!roots.length) return false;
  if (clipboard && clipboard.includeDescendants !== true && clipboard.copyScope !== "subtree") {
    roots = roots.map((node) => ({ ...node, children: [] }));
  }
  // Reminder positions are immutable: optimistic feedback adds a reference.
  if (kind === "incoming") roots = roots.map((node) => ({ ...node, children: [],
    timelineIncomingEntry: false, timelineDailyIncoming: false, isOriginal: false, isReference: true }));
  const preview = { id: command.operationId, targetId: payload.targetId, roots, hideSourcesIfTargetHidden: kind === "calendar" || Boolean(payload.calendarDate),
    copyBehavior: ["incoming", "reference", "pool", "task-reference"].includes(kind) ? "reference"
      : clipboard?.copyBehavior || payload.copyBehavior || "independent",
    placement: payload.placement || "inside", mode: kind === "incoming" ? "copy"
      : (clipboard ? clipboard.mode === "cut" : payload.operation !== "copy") ? "move" : "copy" };
  // Dates/cross-view copies can receive new position identities. Only an
  // ordinary move within the same real tree is safe to keep interactive.
  preview.preserveIdentity = kind === "move" && preview.mode === "move"
    && !target?.timelineProjection && !target?.manualArchive
    && roots.every(node => !node.timelineProjection && !node.manualArchive
      && !node.optimisticPending && sameTreeNamespace(node, target));
  if (["pool", "task-reference"].includes(kind)) {
    preview.hideSourcesIfTargetHidden = true;
    preview.mode = "copy";
    // Local reception is an explicit card action. Dragging only adds a
    // reference, so pending local tasks remain visible while it saves.
    if (kind === "task-reference" && payload.recipient) preview.poolTaskIds = [String(payload.task.id)];
  }
  const submittedPayload = { ...payload, _queued: true };
  const submittedClipboard = clipboard ? JSON.parse(JSON.stringify(clipboard)) : null;
  const removePreview = () => { treePreviews.value = treePreviews.value.filter((item) => item.id !== preview.id); };
  treePreviews.value = [...treePreviews.value, preview];
  if (preview.placement === "inside") expandNodeDestination(payload.targetId);
  taskSaveQueue.enqueueOperation({ kind: "structure", maxRetries: 3, shouldRetry: retryableTreeError,
    onDiscard: removePreview,
    run: async ({ isCurrent }) => {
      command.isCurrent = isCurrent;
      if (!isCurrent()) return;
      if (disposed || identity !== sessionContextKey() || projection !== loadedProjectionKey.value) {
        throw new Error("页面或登录身份已变化，请核对未保存的操作");
      }
      treeCommandExecuting.value = true;
      treeExecutionOwner = command;
      const reconcilePreview = () => {
        if (!isCurrent() || disposed || identity !== sessionContextKey() || projection !== loadedProjectionKey.value) return false;
        // Retire this preview in the same render that installs its saved nodes,
        // whether they arrive in the write response or a fallback workspace read.
        // Keep any pool exclusion until its refresh succeeds, and leave other
        // queued operations and real repeated references untouched.
        treePreviews.value = treePreviews.value.map(item => item.id === preview.id ? { ...item, reconciled: true } : item);
        return true;
      };
      try {
        if (command.submitted) await command.resume();
        else {
          activeTreeCommand = command;
          try {
            if (kind === "calendar") {
              const move = submittedPayload.calendarMove;
              const response = await taskApi.moveTodoTimelineNodes({ ...move, effectiveDate: move.targetDate,
                ...timelineRevision(move.targetDate, true),
                sourceRevision: timelineRevision(move.sourceDate, move.sourceDailyArrangement),
                target: { kind: "day" }, placement: "inside" });
              registerUndoFromResponse(response, "移动日期安排");
            }
            else if (kind === "pool") await changeTaskPool(submittedPayload, { beforeApply: reconcilePreview });
            else if (kind === "task-reference") await writeTaskReference(submittedPayload, { beforeApply: reconcilePreview });
            else if (kind === "incoming") await referenceDailyIncoming(submittedPayload);
            else if (kind === "move") await handleNodeMove(submittedPayload);
            else if (kind === "reference") await referenceAcrossViewPositions(submittedPayload, submittedClipboard);
            else await handleNodePaste(submittedPayload, submittedClipboard);
          } finally { if (activeTreeCommand === command) activeTreeCommand = null; }
          if (command.failure) throw command.failure;
          if (!command.submitted) throw new Error("节点或落点已变化，请撤去预览后重新操作");
        }
        if (!isCurrent()) return;
        // The document response is already the authorized server snapshot.
        // Old servers retain their explicit read/reconciliation fallback.
        const refreshed = applyDocumentResponse(command.result, { beforeApply: reconcilePreview }) || await loadWorkspace({ silent: true, throwOnError: true,
          beforeApply: reconcilePreview,
        });
        if (!isCurrent()) return;
        if (!refreshed) throw new Error("页面已变化，操作结果尚未核对，请重试刷新");
        // A resumed command skips the original handler. Reveal its committed
        // child before an unrelated pool refresh can block or fail.
        if (preview.placement === "inside") expandNodeDestination(payload.targetId);
        if (kind === "pool" || (kind === "task-reference" && payload.recipient)) {
          const recipient = kind === "pool" ? submittedPayload.request.recipient : submittedPayload.recipient;
          if (recipient.kind === "department") await loadDepartmentWork({ throwOnError: true });
          else await loadTaskPool({ throwOnError: true });
        }
        removePreview();
        if (clipboardIsLocal && clipboard && clipboardVersion === nodeClipboardOperation) {
          if (clipboard.mode === "cut") resetNodeClipboard();
          else {
            nodeClipboard.value = advanceMapClipboard(nodeClipboard.value, responseEnvelope(command.result));
            if (!props.paneMode) saveTaskNodeClipboard(nodeClipboardOwner(), nodeClipboard.value);
          }
        }
        return { revision: workspace.value.revision, orgRevision: workspace.value.orgRevision };
      } finally {
        if (treeExecutionOwner === command) { treeExecutionOwner = null; treeCommandExecuting.value = false; }
      }
    },
  });
  return true;
}

async function handleNodeMove(payload = {}) {
  if ([payload.sourceId, payload.targetId].some(id => findTreeBranch(treeRoot.value, id)?.manualArchive)) {
    if (!manualArchive.editable.value || mutationBlockedByUndo({ allowTaskQueue: true }) || taskSaveState.value.error) return false;
    const sources = (payload.sourceIds?.length ? payload.sourceIds : [payload.sourceId]).map(id => findTreeBranch(treeRoot.value, id));
    const parentOf = id => {
      const visit = node => node.children?.some(child => child.id === id) ? node
        : (node.children || []).map(visit).find(Boolean);
      return visit(treeRoot.value);
    };
    const move = archiveDrop(sources, findTreeBranch(treeRoot.value, payload.targetId), payload.placement || "inside", parentOf);
    if (!move || move.error) { showNotice(move?.error || "归档落点无效"); return false; }
    void manualArchive.mutate(move).catch(reason => showNotice(reason?.message || "归档移动失败，请重试"));
    expandNodeDestination(payload.targetId);
    return true;
  }
  if (payload.operation === "timeline-incoming-reference") return referenceDailyIncoming(payload);
  if (!payload._queued && tryLocalDocumentMove(payload)) return true;
  if (!payload._queued && canQueueTreeMove(payload)) return enqueueTreeChange("move", payload);
  if (mutationBlockedByUndo({ allowTaskQueue: payload._queued === true })) return false;
  if (nodeMoveBusy.value) {
    showNotice("节点正在移动，请稍候");
    return false;
  }

  const moveContext = createNodeMoveContext();
  const sourceRef = parseTreeNodeId(payload.sourceId);
  let committedCutNode = false;
  nodeMoveBusy.value = true;
  try {
    if (payload.operation === "department-layout") {
      return await moveDepartmentLayout(payload, moveContext);
    }
    if (payload.operation === "timeline-move") {
      return await moveTimelineNodes(payload, moveContext);
    }
    if (activeView.value === "department" && ["task", "category"].includes(sourceRef.kind)) {
      const moved = await transferNodeBatch(payload, moveContext, {
        announceCrossTreeCopy: payload.operation === "copy",
      });
      if (moved && payload.operation !== "copy" && nodeClipboard.value.mode === "cut"
          && nodeClipboard.value.kind === sourceRef.kind && nodeClipboard.value.entityId === sourceRef.id
          && moveContext.clipboardOperation === nodeClipboardOperation) resetNodeClipboard();
      return moved;
    }
    if (Array.isArray(payload.sourceIds) && payload.sourceIds.length > 1) {
      return await transferNodeBatch(payload, moveContext, {
        announceCrossTreeCopy: payload.operation === "copy",
      });
    }
    if (payload.operation === "copy") {
      return await copyNodeAcrossFixedRoots(payload, moveContext);
    }
    const moved = await moveNode(payload, moveContext, {
      onCommitted: () => {
        if (
          ["category", "task"].includes(sourceRef.kind)
          && nodeClipboard.value.mode === "cut"
          && nodeClipboard.value.kind === sourceRef.kind
          && nodeClipboard.value.entityId === sourceRef.id
          && moveContext.clipboardOperation === nodeClipboardOperation
        ) {
          nodeClipboard.value = blankNodeClipboard();
          committedCutNode = true;
        }
      },
    });
    if (committedCutNode && moveContext.clipboardOperation === nodeClipboardOperation) {
      nodeClipboardOperation += 1;
    }
    return moved;
  } finally {
    if (moveContext.operation === nodeMoveOperation) nodeMoveBusy.value = false;
  }
}

function handleNodeCut(payload = {}) {
  if (findTreeBranch(treeRoot.value, payload.sourceId)?.timelineProjection) {
    setTimelineClipboard(payload, "cut");
    return;
  }
  if (mutationBlockedByUndo({ allowTaskQueue: true })) return;
  if (nodeMoveBusy.value) {
    showNotice("节点正在移动，请稍候");
    return;
  }
  const selectedIds = copySelectionIds(payload.sourceId, false);
  if (selectedIds.length > 1) {
    if (!localBatchTransferSources(selectedIds, "move")) {
      showNotice("选中的节点不能整体剪切");
      return;
    }
    const sources = copySelectionIds(payload.sourceId, true).map((sourceId) => copyClipboardForNode({ sourceId }));
    if (sources.some((source) => !source)) return;
    nodeClipboardOperation += 1;
    clearTaskNodeClipboard(nodeClipboardOwner());
    nodeClipboard.value = { ...sources[0], mode: "cut", sources, selectedIds, copyScope: "subtree", includeDescendants: true };
    showNotice(`已剪切 ${selectedIds.length} 个选中节点，粘贴成功后整体移动`, "success");
    return;
  }
  const sourceRef = parseTreeNodeId(payload.sourceId);
  const sourceKind = ["category", "task"].includes(sourceRef.kind)
    ? sourceRef.kind
    : payload.sourceKind;
  const source = sourceKind === "category"
    ? projectedCategoryById.value.get(sourceRef.id)
    : sourceKind === "task"
      ? projectedTaskByNodeId.value.get(sourceRef.id)
      : null;
  const sourceTreeNode = treeAwareEntity(source, sourceKind);
  const kindLabel = sourceKind === "category" ? "标签" : "任务";
  if (
    !source
    || (sourceKind === "category" ? source.canManage !== true : source.canMoveNode === false)
    || sourceTreeNode?.virtual
    || sourceTreeNode?.isProjectionContext
  ) {
    showNotice(`当前${kindLabel}不允许移动`);
    return;
  }

  nodeClipboardOperation += 1;
  if (nodeClipboard.value.mode === "copy") clearTaskNodeClipboard(nodeClipboardOwner());
  nodeClipboard.value = {
    mode: "cut",
    sourceMapVersions: mapWriteContext(workspace.value).mapVersions,
    sourceTaskVersions: mapWriteContext(workspace.value).taskVersions,
    copyScope: "subtree",
    includeDescendants: true,
    sourceId: treeNodeId(sourceKind, sourceKind === "task" ? source.nodeId : source.id),
    sourceNodeId: sourceKind === "task" ? source.nodeId : "",
    sourceTreeKey: treeNamespaceKey(sourceTreeNode),
    sourceNodeVersion: sourceKind === "task" ? source.nodeVersion ?? null : null,
    entityId: sourceKind === "task" ? source.nodeId : source.id,
    taskId: sourceKind === "task" ? source.taskId : "",
    kind: sourceKind,
    title: sourceKind === "category"
      ? source.name || payload.sourceTitle || "未命名标签"
      : source.content || payload.sourceTitle || "未命名任务",
    projectionKey: activeProjectionKey(),
  };
  showNotice(
    `已剪切${kindLabel}“${compactNodeTitle(nodeClipboard.value.title, `未命名${kindLabel}`)}”`,
    "success",
  );
}

function copyClipboardForNode(payload = {}) {
  if (mutationBlockedByUndo({ allowTaskQueue: true })) return;
  if (nodeMoveBusy.value) {
    showNotice("节点正在处理，请稍候");
    return;
  }
  const sourceRef = parseTreeNodeId(payload.sourceId);
  const sourceKind = ["category", "task"].includes(sourceRef.kind)
    ? sourceRef.kind
    : payload.sourceKind;
  if (!["category", "task"].includes(sourceKind)) {
    showNotice("请先选中要复制的任务或标签");
    return;
  }
  if (sourceKind === "task" && !workspace.value.hasTaskNodeContract) {
    showNotice("服务端尚未启用多位置任务节点");
    return;
  }
  const source = sourceKind === "category"
    ? projectedCategoryById.value.get(sourceRef.id)
    : projectedTaskByNodeId.value.get(sourceRef.id);
  const canCopy = sourceKind === "category"
    ? source?.canManage === true
    : Boolean(source && !source.legacyNode && source.canViewDetails !== false);
  if (!canCopy || source.isProjectionContext || treeAwareEntity(source, sourceKind)?.virtual) {
    showNotice(`当前${sourceKind === "category" ? "标签" : "任务"}不允许复制`);
    return;
  }
  const includeDescendants = payload.includeDescendants === true || payload.copyScope === "subtree";
  const copyScope = includeDescendants ? "subtree" : "current";
  return {
    mode: "copy",
    sourceMapVersions: mapWriteContext(workspace.value).mapVersions,
    sourceTaskVersions: mapWriteContext(workspace.value).taskVersions,
    copyBehavior: payload.copyBehavior === "reference" ? "reference" : "independent",
    copyScope,
    includeDescendants,
    sourceId: treeNodeId(sourceKind, sourceKind === "task" ? source.nodeId : source.id),
    sourceNodeId: sourceKind === "task" ? source.nodeId : "",
    sourceTreeKey: treeNamespaceKey(treeAwareEntity(source, sourceKind)),
    sourceNodeVersion: sourceKind === "task" ? source.nodeVersion ?? null : null,
    entityId: sourceKind === "task" ? source.nodeId : source.id,
    taskId: sourceKind === "task" ? source.taskId : "",
    kind: sourceKind,
    displayType: isLabelNode(source) ? "label" : "task",
    title: sourceKind === "category"
      ? source.name || payload.sourceTitle || "未命名标签"
      : source.content || payload.sourceTitle || "未命名任务",
    projectionKey: activeProjectionKey(),
  };
}

function copySelectionIds(sourceId, includeDescendants) {
  const selected = new Set(selectedTreeNodeIds.value.includes(sourceId)
    ? selectedTreeNodeIds.value : [sourceId]);
  const ordered = [];
  const visited = new Set();
  function visit(node, covered = false) {
    if (!node) return;
    const id = String(node.sourceId || node.id || "");
    const picked = selected.has(id);
    if (picked) {
      visited.add(id);
      if (!covered) ordered.push(id);
    }
    for (const child of node.children || []) visit(child, covered || (includeDescendants && picked));
  }
  visit(treeRoot.value);
  // Do not silently discard a selected entry that disappeared from the tree.
  for (const id of selected) if (!visited.has(id)) ordered.push(id);
  return uniqueExternalAssigneeIds(ordered);
}

function handleNodeCopy(payload = {}) {
  if (findTreeBranch(treeRoot.value, payload.sourceId)?.timelineProjection) {
    setTimelineClipboard(payload, "copy");
    return;
  }
  // Check the original selection before removing descendants covered by a
  // selected ancestor: a parent/child selection is still a full-branch copy.
  const includeDescendants = copySelectionIds(payload.sourceId, false).length > 1
    || payload.includeDescendants === true || payload.copyScope === "subtree";
  const copyBehavior = payload.copyBehavior === "reference" ? "reference" : "independent";
  const sourceIds = copySelectionIds(payload.sourceId, includeDescendants);
  const sources = sourceIds.map((sourceId) => copyClipboardForNode({
    ...payload, sourceId, includeDescendants, copyScope: includeDescendants ? "subtree" : "current",
  }));
  if (!sources.length || sources.some((source) => !source)) return;
  if (copyBehavior === "reference") {
    if (!includeDescendants && sources.some((source) => source.kind !== "task" || source.displayType === "label")) {
      showNotice("标签不能引用当前节点，请选择全级引用");
      return;
    }
    const containsTask = (node) => Boolean(node && (
      (node.kind === "task" && !isLabelNode(node) && node.canViewDetails !== false && !node.isProjectionContext)
      || (includeDescendants && (node.children || []).some(containsTask))
    ));
    if (!sourceIds.some((id) => containsTask(findTreeBranch(treeRoot.value, id)))) {
      showNotice("所选范围没有可引用的任务");
      return;
    }
  }
  const clipboard = { ...sources[0], copyBehavior, sources };
  nodeClipboardOperation += 1;
  nodeClipboard.value = clipboard;
  if (!props.paneMode) saveTaskNodeClipboard(nodeClipboardOwner(), nodeClipboard.value);
  showNotice(
    `已选择${copyBehavior === "reference" ? "引用" : "复制"}${sources.length > 1 ? ` ${sources.length} 个节点` : `“${compactNodeTitle(clipboard.title, "节点")}”`}（${includeDescendants ? "全级" : "当前"}），可连续粘贴`,
    "success",
  );
}

function crossViewCopyBehavior(ids) {
  const hasTask = (node) => node && ((node.kind === "task" && !isLabelNode(node))
    || (node.children || []).some(hasTask));
  return ids.some((id) => hasTask(findTreeBranch(treeRoot.value, id))) ? "reference" : "independent";
}

function handleCrossPaneDrop(payload = {}) {
  if (todoArchiveSelected.value) return;
  if (previewPoolReturn(payload)) {
    taskPoolDropState.value = "";
    return returnSelectedToPool(payload.sourceIds || [payload.sourceId]);
  }
  if (mutationBlockedByUndo() || nodeMoveBusy.value || viewingOtherPersonalWork.value) return;
  const ids = copySelectionIds(payload.sourceId, true);
  const nodes = ids.map((id) => findTreeBranch(treeRoot.value, id));
  const copyBehavior = crossViewCopyBehavior(ids);
  let sources;
  if (nodes.some((node) => node?.timelineProjection)) {
    if (nodes.some((node) => !timelineCopyablePosition(node) || node.timelineDate !== nodes[0].timelineDate)) return;
    sources = nodes.map((node) => ({ mode: "copy", domain: "timeline", kind: node.kind,
      sourceMapVersions: mapWriteContext(workspace.value).mapVersions,
      sourceTaskVersions: mapWriteContext(workspace.value).taskVersions,
      sourceId: node.id, reference: timelineNodeReference(node), sourceDate: node.timelineDate,
      sourceDailyArrangement: workspace.value.personalDailyArrangements === true && !todoFullTreeSelected.value,
      sourceRevision: timelineRevision(node.timelineDate), includeDescendants: true, copyScope: "subtree" }));
  } else {
    sources = ids.map((sourceId) => copyClipboardForNode({ ...payload, sourceId, copyBehavior,
      copyScope: "subtree", includeDescendants: true }));
  }
  if (!sources.length || sources.some((source) => !source)) return;
  const clipboard = { ...sources[0], sources, copyBehavior, previewNodes: treePreviewRoots(treeRoot.value, ids) };
  const transfer = { ...payload, clipboard };
  if (props.paneMode) emit("pane-cross-drop", transfer);
  else secondaryPaneRef.value?.acceptCrossPaneCopy?.(transfer);
}

async function referenceAcrossViewPositions(payload, clipboard) {
  if (!payload._queued && canQueueTreePaste(clipboard)) return enqueueTreeChange("reference", payload, clipboard);
  if (mutationBlockedByUndo({ allowTaskQueue: payload._queued === true }) || nodeMoveBusy.value || viewingOtherPersonalWork.value) return false;
  if (!workspace.value.crossViewReferences) {
    showNotice("服务端尚未启用跨视图引用，请在本次后端发布后重试");
    return false;
  }
  const target = findTreeBranch(treeRoot.value, payload.targetId);
  const timelineTarget = target?.timelineProjection;
  const placement = payload.placement || "inside";
  if (timelineTarget && (!timelinePasteablePosition(target)
    || (placement !== "inside" && !supportsRelativeTreeDrop(target)))) return false;
  const sources = clipboard.sources?.length ? clipboard.sources : [clipboard];
  const fromTimeline = clipboard.domain === "timeline";
  const fromDepartmentPool = clipboard.domain === "department-pool";
  const destination = timelineTarget ? null : resolveNodeDestination({ ...payload, operation: "copy",
    sourceIds: sources.map((source) => source.sourceId) }, clipboard.kind);
  if (!timelineTarget && !destination) return false;
  const context = createNodeMoveContext();
  nodeMoveBusy.value = true;
  try {
    const response = await taskApi.referenceAcrossViews({
      sourceMapVersions: clipboard.sourceMapVersions, sourceTaskVersions: clipboard.sourceTaskVersions,
      includeDescendants: clipboard.includeDescendants !== false,
      sources: sources.map((source) => fromTimeline ? source.reference : fromDepartmentPool
        ? ({ kind: "task", id: source.entityId, taskVersion: source.taskVersion }) : ({ kind: source.kind,
        id: source.entityId, sourceTreeKey: source.sourceTreeKey, nodeVersion: source.sourceNodeVersion })),
      ...(fromTimeline ? { sourceTimeline: { effectiveDate: clipboard.sourceDate,
        ...clipboard.sourceRevision, dailyArrangement: clipboard.sourceDailyArrangement === true } } : {}),
      ...(fromDepartmentPool ? { sourceDepartmentInbox: { departmentId: clipboard.departmentId } } : {}),
      ...(timelineTarget ? { targetTimeline: { effectiveDate: target.timelineDate,
        ...timelineRevision(target.timelineDate), target: timelineNodeReference(target) }, placement }
        : { ...destination.namespace, parentNodeId: destination.parentNodeId, categoryId: destination.categoryId,
          targetType: destination.targetType, targetId: destination.targetId, targetNodeId: destination.targetNodeId,
          targetCategoryId: destination.targetCategoryId, placement: destination.placement,
          departmentPositions: destination.departmentPositions, ...transferDestinationContext(destination) }),
    }, currentWriteContext());
    if (!nodeMoveContextIsCurrent(context)) { await refreshProjectionAfterStaleMove(); return true; }
    mergeResponseContext(response);
    if (response.timelineVersion) applyTimelineResponse(response);
    registerUndoFromResponse(response, "跨视图引用");
    expandNodeDestination(payload.targetId);
    if (!await loadWorkspace({ silent: true })) showNotice("引用已保存，但画布刷新失败，请手动刷新", "warning");
    if (fromDepartmentPool) void loadDepartmentWork();
    return true;
  } catch (reason) {
    if (nodeMoveContextIsCurrent(context)) {
      reportError(reason, "跨视图引用失败");
      if (reason?.code === "TODO_TIMELINE_CONFLICT") await loadWorkspace({ silent: true });
      else await refreshAfterTransferConflict(reason);
    }
    return false;
  } finally {
    if (context.operation === nodeMoveOperation) nodeMoveBusy.value = false;
  }
}

function resolveNodeDestination(payload = {}, sourceKind = "task") {
  if (findTreeBranch(treeRoot.value, String(payload.targetId || ""))?.timelineProjection) return null;
  const targetRef = parseTreeNodeId(payload.targetId);
  const targetKind = targetRef.kind || payload.targetKind || "";
  const placement = ["before", "after"].includes(payload.placement)
    ? payload.placement
    : "inside";
  const target = targetKind === "map"
    ? projectionRootById.value.get(payload.targetId)
      || findTreeBranch(treeRoot.value, payload.targetId)
    : targetKind === "category"
      ? projectedCategoryById.value.get(targetRef.id) || null
      : targetKind === "task"
        ? projectedTaskByNodeId.value.get(targetRef.id) || null
        : null;
  const targetTreeNode = treeAwareEntity(target, targetKind);
  const dropContainer = placement === "inside"
    ? targetTreeNode
    : visualParentById.value.get(targetTreeNode?.sourceId || targetTreeNode?.id) || null;
  if (
    !target
    || !targetTreeNode
    || !dropContainer
    || target.isProjectionContext
    || dropContainer.isProjectionContext
    || (placement !== "inside" && !supportsRelativeTreeDrop(targetTreeNode))
    || !canContainKind(dropContainer.kind, sourceKind)
  ) return null;
  if (
    dropContainer.kind === "map"
    && (
      dropContainer.canAcceptDrop !== true
      || (sourceKind === "category"
        ? dropContainer.canCreateCategory !== true
        : dropContainer.canCreateTask !== true)
    )
  ) return null;
  if (
    dropContainer.kind === "category"
    && (sourceKind === "category"
      ? dropContainer.canManage !== true
      : dropContainer.canManage !== true && dropContainer.canCreateNode !== true)
  ) return null;
  if (
    dropContainer.kind === "task"
    && dropContainer.canCreateNode !== true
  ) return null;
  const namespace = treeNamespace(dropContainer);
  const containerEntityId = dropContainer.kind === "task"
    ? dropContainer.nodeId || ""
    : dropContainer.kind === "category" ? dropContainer.entityId || dropContainer.id || "" : "";
  let targetEntityId = targetKind === "task"
    ? target.nodeId || ""
    : targetKind === "category" ? target.id || "" : "";
  let writeTargetKind = targetKind;
  let writePlacement = placement;
  let departmentPositions;
  if (activeView.value === "department" && (payload.sourceId || payload.sourceIds?.length)) {
    const sourceNodes = (payload.sourceIds || [payload.sourceId])
      .map((id) => findTreeBranch(treeRoot.value, id) || { id });
    const plan = planTreeDropOrder(sourceNodes, targetTreeNode, dropContainer,
      (id) => visualParentById.value.get(id), placement, payload.operation === "copy" ? "copy" : "move");
    departmentPositions = plan.departmentPositions;
    if (targetTreeNode.departmentGroup && placement !== "inside") {
      const anchorRef = parseTreeNodeId(plan.anchor?.id || dropContainer.id);
      writeTargetKind = anchorRef.kind || "map";
      targetEntityId = anchorRef.id || "";
      writePlacement = plan.placement;
    }
  }
  return {
    target,
    dropContainer,
    targetKind: writeTargetKind,
    placement: writePlacement,
    departmentPositions,
    namespace,
    treeKey: treeNamespaceKey(namespace),
    parentId: sourceKind === "category" && dropContainer.kind === "category"
      ? containerEntityId
      : null,
    parentNodeId: dropContainer.kind === "task" ? containerEntityId : null,
    categoryId: dropContainer.kind === "category"
      ? containerEntityId
      : dropContainer.kind === "task" ? dropContainer.categoryId || null : null,
    targetType: writeTargetKind === "map" ? null : writeTargetKind,
    targetCategoryId: writeTargetKind === "category" ? targetEntityId : null,
    targetNodeId: writeTargetKind === "task" ? targetEntityId : null,
    targetId: targetEntityId || null,
  };
}

async function executeNodeCopy(clipboard, destination, { successVerb = "已复制到当前树" } = {}) {
  const includeDescendants = clipboard.includeDescendants === true || clipboard.copyScope === "subtree";
  const undoTicket = createUndoRegistrationTicket();
  if (clipboard.copyBehavior) {
    const action = clipboard.copyBehavior === "reference" ? "引用" : "复制";
    const sources = clipboard.sources?.length ? clipboard.sources : [clipboard];
    const response = await taskApi.batchTransferTreeNodes({
      mode: "copy", copyBehavior: clipboard.copyBehavior, includeDescendants,
      sourceMapVersions: clipboard.sourceMapVersions, sourceTaskVersions: clipboard.sourceTaskVersions,
      sources: sources.map((source) => ({
        kind: source.kind, id: source.entityId, sourceTreeKey: source.sourceTreeKey,
        nodeVersion: source.sourceNodeVersion,
      })),
      parentNodeId: destination.parentNodeId, categoryId: destination.categoryId,
      targetType: destination.targetType, targetCategoryId: destination.targetCategoryId,
      targetNodeId: destination.targetNodeId, targetId: destination.targetId,
      placement: destination.placement, ...destination.namespace,
      ...transferDestinationContext(destination),
    }, currentWriteContext());
    registerUndoFromResponse(response, `${action}节点`, undoTicket);
    const envelope = responseEnvelope(response);
    const root = envelope?.roots?.[0];
    return {
      response,
      clipboard: advanceMapClipboard({ ...clipboard, sources }, envelope),
      focusNodeId: root ? treeNodeId(root.kind, root.id) : "",
      successMessage: `已${action} ${responseEnvelope(response)?.sourceCount || sources.length} 个节点（${includeDescendants ? "全级" : "当前"}）`,
    };
  }
  const response = clipboard.kind === "category"
    ? await taskApi.copyCategory(clipboard.entityId, {
      sourceTreeKey: clipboard.sourceTreeKey,
      includeDescendants,
      copyScope: includeDescendants ? "subtree" : "current",
      parentId: destination.parentId,
      parentNodeId: destination.parentNodeId,
      targetType: destination.targetType,
      targetCategoryId: destination.targetCategoryId,
      targetNodeId: destination.targetNodeId,
      targetId: destination.targetId,
      placement: destination.placement,
      ...destination.namespace,
    }, currentWriteContext())
    : await taskApi.createTaskNode({
      taskId: clipboard.taskId,
      sourceNodeId: clipboard.sourceNodeId,
      sourceNodeVersion: clipboard.sourceNodeVersion,
      sourceTreeKey: clipboard.sourceTreeKey,
      includeDescendants,
      parentNodeId: destination.parentNodeId,
      categoryId: destination.categoryId,
      targetType: destination.targetType,
      targetNodeId: destination.targetNodeId,
      targetId: destination.targetId,
      placement: destination.placement,
      ...destination.namespace,
    }, currentWriteContext());
  registerUndoFromResponse(
    response,
    clipboard.kind === "category" ? "复制标签" : "复制任务节点",
    undoTicket,
  );
  const responseData = responseEnvelope(response);
  if (clipboard.kind === "category") {
    const createdCategoryId = String(
      responseData?.item?.id
      || responseData?.categoryId
      || responseData?.category_id
      || responseData?.createdCategoryIds?.[0]
      || responseData?.created_category_ids?.[0]
      || "",
    );
    const rawCategoryCount = Number(
      responseData?.createdCategoryCount
      ?? responseData?.created_category_count,
    );
    const rawNodeCount = Number(
      responseData?.createdNodeCount
      ?? responseData?.created_node_count,
    );
    const categoryCount = Number.isFinite(rawCategoryCount) && rawCategoryCount > 0
      ? Math.trunc(rawCategoryCount)
      : 1;
    const taskNodeCount = Number.isFinite(rawNodeCount) && rawNodeCount >= 0
      ? Math.trunc(rawNodeCount)
      : 0;
    return {
      response,
      focusNodeId: createdCategoryId ? treeNodeId("category", createdCategoryId) : "",
      successMessage: includeDescendants
        ? `标签“${compactNodeTitle(clipboard.title, "未命名标签")}”及全部下级${successVerb}，共新增 ${categoryCount} 个标签、${taskNodeCount} 个任务节点`
        : `标签“${compactNodeTitle(clipboard.title, "未命名标签")}”${successVerb}，共新增 ${categoryCount} 个标签`,
    };
  }

  const createdNodeId = String(responseData?.node?.id || "");
  const responseCreatedCount = Number(
    responseData?.createdCount
    ?? responseData?.created_count
    ?? responseData?.createdNodeCount
    ?? responseData?.created_node_count,
  );
  const createdCount = Number.isFinite(responseCreatedCount) && responseCreatedCount > 0
    ? Math.trunc(responseCreatedCount)
    : 1;
  return {
    response,
    focusNodeId: createdNodeId ? treeNodeId("task", createdNodeId) : "",
    successMessage: includeDescendants
      ? `任务“${compactNodeTitle(clipboard.title, "未命名任务")}”及全部下级${successVerb}，共新增 ${createdCount} 个任务节点`
      : `任务“${compactNodeTitle(clipboard.title, "未命名任务")}”${successVerb}，共新增 ${createdCount} 个任务节点`,
  };
}

async function copyNodeAcrossFixedRoots(payload = {}, moveContext) {
  const sourceRef = parseTreeNodeId(payload.sourceId);
  const sourceKind = sourceRef.kind || payload.sourceKind;
  const source = sourceKind === "category"
    ? projectedCategoryById.value.get(sourceRef.id)
    : sourceKind === "task" ? projectedTaskByNodeId.value.get(sourceRef.id) : null;
  const canCopy = sourceKind === "category"
    ? source?.canManage === true
    : Boolean(source && !source.legacyNode && source.canViewDetails !== false);
  const destination = resolveNodeDestination(payload, sourceKind);
  const kindLabel = sourceKind === "category" ? "标签" : "任务";
  if (!canCopy || !destination) {
    showNotice(`当前${kindLabel}或目标位置没有复制权限`);
    return false;
  }

  const sourceTreeNode = treeAwareEntity(source, sourceKind);
  const clipboard = {
    mode: "copy",
    copyBehavior: "independent",
    copyScope: "subtree",
    includeDescendants: true,
    sourceId: treeNodeId(sourceKind, sourceKind === "task" ? source.nodeId : source.id),
    sourceNodeId: sourceKind === "task" ? source.nodeId : "",
    sourceTreeKey: treeNamespaceKey(sourceTreeNode),
    sourceNodeVersion: sourceKind === "task" ? source.nodeVersion ?? null : null,
    entityId: sourceKind === "task" ? source.nodeId : source.id,
    taskId: sourceKind === "task" ? source.taskId : "",
    kind: sourceKind,
    title: sourceKind === "category"
      ? source.name || payload.sourceTitle || "未命名标签"
      : source.content || payload.sourceTitle || "未命名任务",
  };
  showNotice("跨固定根拖动已自动改为复制，原节点保留，正在复制当前节点及全部下级");

  try {
    const result = await executeNodeCopy(clipboard, destination, { successVerb: "复制成功" });
    if (!nodeMoveContextIsCurrent(moveContext)) {
      await refreshProjectionAfterStaleMove();
      showNotice(result.successMessage, "success");
      return true;
    }
    mergeResponseContext(result.response);
    expandNodeDestination(payload.targetId);
    const workspaceReloaded = await loadWorkspace({ silent: true });
    showNotice(
      workspaceReloaded
        ? result.successMessage
        : `${result.successMessage}，但画布刷新失败，请手动刷新`,
      workspaceReloaded ? "success" : "warning",
    );
    await nextTick();
    if (result.focusNodeId) await mindMapCanvasRef.value?.focusNodeControl?.(result.focusNodeId);
    return true;
  } catch (reason) {
    if (nodeMoveContextIsCurrent(moveContext)) {
      reportError(reason, `${kindLabel}复制失败`);
      await refreshAfterTransferConflict(reason);
    }
    return false;
  }
}

async function handleNodePaste(payload = {}, clipboardOverride = null) {
  if (findTreeBranch(treeRoot.value, payload.targetId)?.manualArchive) {
    showNotice("归档中只能新建标签，请通过任务右键菜单保存归档记录"); return;
  }
  const queuedClipboard = clipboardOverride || nodeClipboard.value;
  if (!payload._queued && canQueueTreePaste(queuedClipboard)) return enqueueTreeChange("paste", payload, queuedClipboard);
  if (mutationBlockedByUndo({ allowTaskQueue: payload._queued === true })) return;
  if (nodeMoveBusy.value) return;
  const clipboard = { ...(clipboardOverride && (clipboardOverride.mode === "copy" || payload._queued) ? clipboardOverride : nodeClipboard.value) };
  const timelineTarget = findTreeBranch(treeRoot.value, payload.targetId)?.timelineProjection === true;
  if ((clipboard.domain === "timeline") !== timelineTarget && clipboard.mode === "copy"
    && clipboard.copyBehavior === "reference") return referenceAcrossViewPositions(payload, clipboard);
  if (clipboard.domain === "timeline") return pasteTimelineClipboard(payload, clipboard);
  if (!clipboard.mode || !clipboard.sourceId || !clipboard.entityId || !["category", "task"].includes(clipboard.kind)) {
    showNotice("当前没有待粘贴的任务或标签");
    return;
  }
  const kindLabel = clipboard.kind === "category" ? "标签" : "任务";
  const destination = resolveNodeDestination(payload, clipboard.kind);
  if (!destination) {
    showNotice(`当前节点不能接收该${kindLabel}`);
    return;
  }
  if (clipboard.mode === "copy" && clipboard.kind === "task" && !workspace.value.hasTaskNodeContract) {
    showNotice("服务端尚未启用多位置任务节点");
    return;
  }
  if (
    clipboard.mode === "cut"
    && clipboard.kind === "category"
    && (
      !clipboard.sourceTreeKey
      || !destination.treeKey
      || clipboard.sourceTreeKey !== destination.treeKey
    )
  ) {
    showNotice("标签只能在当前树内剪切移动");
    return;
  }

  const clipboardOperation = nodeClipboardOperation;
  const pasteSession = sessionContextKey();
  const pasteContextVersion = nodeMoveContextVersion;
  nodeMoveBusy.value = true;
  try {
    let focusNodeId = "";
    if (clipboard.mode === "copy") {
      const result = await executeNodeCopy(clipboard, destination);
      if (!clipboardOverride && clipboardOperation !== nodeClipboardOperation) {
        mergeResponseContext(result.response);
        await loadWorkspace({ silent: true });
        showNotice(`${result.successMessage}，剪贴板已更新`, "success");
        return;
      }
      mergeResponseContext(result.response);
      if (result.clipboard && !clipboardOverride) {
        nodeClipboard.value = result.clipboard;
        if (!props.paneMode) saveTaskNodeClipboard(nodeClipboardOwner(), nodeClipboard.value);
      }
      focusNodeId = result.focusNodeId;
      expandNodeDestination(payload.targetId);
      const workspaceReloaded = await loadWorkspace({ silent: true });
      showNotice(
        workspaceReloaded
          ? `${result.successMessage}，可继续粘贴`
          : `${result.successMessage}，画布刷新失败，请手动刷新；剪贴板仍可继续粘贴`,
        workspaceReloaded ? "success" : "warning",
      );
    } else if (clipboard.sources?.length > 1) {
      const undoTicket = createUndoRegistrationTicket();
      const response = await taskApi.batchTransferTreeNodes({
        mode: "move",
        sourceMapVersions: clipboard.sourceMapVersions, sourceTaskVersions: clipboard.sourceTaskVersions,
        sources: clipboard.sources.map((source) => ({
          kind: source.kind, id: source.entityId, sourceTreeKey: source.sourceTreeKey, nodeVersion: source.sourceNodeVersion,
        })),
        parentNodeId: destination.parentNodeId, categoryId: destination.categoryId,
        placement: destination.placement, ...destination.namespace,
        targetType: destination.targetType, targetId: destination.targetId,
        targetNodeId: destination.targetNodeId, targetCategoryId: destination.targetCategoryId,
        ...transferDestinationContext(destination),
      }, currentWriteContext());
      mergeResponseContext(response);
      registerUndoFromResponse(response, "整体移动节点", undoTicket);
      if (clipboardOperation === nodeClipboardOperation) resetNodeClipboard();
      expandNodeDestination(payload.targetId);
      await loadWorkspace({ silent: true });
    } else {
      const crossTreeTaskCut = clipboard.kind === "task"
        && Boolean(clipboard.sourceTreeKey)
        && Boolean(destination.treeKey)
        && clipboard.sourceTreeKey !== destination.treeKey;
      const localSource = clipboard.kind === "category"
        ? projectedCategoryById.value.get(clipboard.entityId)
        : projectedTaskByNodeId.value.get(clipboard.sourceNodeId || clipboard.entityId);
      if (clipboard.kind === "category" && !localSource) {
        showNotice("标签只能在当前树内剪切移动");
        return;
      }
      if (localSource && !crossTreeTaskCut) {
        const moveContext = createNodeMoveContext();
        const moved = await moveNode({
          ...payload,
          sourceId: clipboard.sourceId,
          sourceKind: clipboard.kind,
          placement: "inside",
        }, moveContext);
        if (!moved || clipboardOperation !== nodeClipboardOperation) return;
      } else {
        if (!workspace.value.hasTaskNodeContract) {
          showNotice("服务端尚未启用跨视图任务节点移动");
          return;
        }
        const undoTicket = createUndoRegistrationTicket();
        const response = await taskApi.moveTaskNode(clipboard.sourceNodeId, {
          sourceMapVersions: clipboard.sourceMapVersions, sourceTaskVersions: clipboard.sourceTaskVersions,
          parentNodeId: destination.parentNodeId,
          categoryId: destination.categoryId,
          targetType: destination.targetKind === "map" ? null : destination.targetKind,
          targetNodeId: destination.targetNodeId,
          targetId: destination.targetId,
          placement: "inside",
          ...destination.namespace,
          ...transferDestinationContext(destination),
        }, currentNodeWriteContext({ nodeVersion: clipboard.sourceNodeVersion }));
        if (clipboardOperation !== nodeClipboardOperation) return;
        mergeResponseContext(response);
        registerUndoFromResponse(response, "移动任务节点", undoTicket);
        await loadWorkspace({ silent: true });
      }
      nodeClipboard.value = blankNodeClipboard();
      nodeClipboardOperation += 1;
      focusNodeId = treeNodeId("task", clipboard.sourceNodeId) || clipboard.sourceId;
    }
    await nextTick();
    if (focusNodeId) await mindMapCanvasRef.value?.focusNodeControl?.(focusNodeId);
  } catch (reason) {
    reportError(
      reason,
      clipboard.mode === "copy"
        ? `节点${clipboard.copyBehavior === "reference" ? "引用" : "复制"}失败`
        : "节点移动失败",
    );
    await refreshAfterTransferConflict(reason);
  } finally {
    if (pasteSession === sessionContextKey() && pasteContextVersion === nodeMoveContextVersion) nodeMoveBusy.value = false;
  }
}

function handleNodeMoveRejected(payload = {}) {
  showNotice(payload.message || "当前节点不能移动到该位置");
}

function expandTaskLocationAncestors(nodeId) {
  const next = new Set(collapsedTaskIds.value);
  const visited = new Set();
  let currentId = findTimelineDisplayNode(treeNodeId("task", nodeId))?.id || treeNodeId("task", nodeId);
  // The memo is a display-only parent of the master inboxes; do not replace the
  // canonical parent map used by writes merely to reveal this visual ancestor.
  const displayedMemo = findTreeBranch(completeCanvasTreeRoot.value, MEMO_ROOT_ID);
  if (displayedMemo && findTreeBranch(displayedMemo, currentId)) next.delete(MEMO_ROOT_ID);
  while (currentId && !visited.has(currentId)) {
    visited.add(currentId);
    const parent = visualParentById.value.get(currentId);
    const parentId = String(parent?.sourceId || parent?.id || "");
    if (!parentId) break;
    next.delete(parentId);
    currentId = parentId;
  }
  collapsedTaskIds.value = next;
}

function syncTaskLocationProjection(location) {
  const targetView = location.targetView;
  const nextPersonalUserId = targetView === "personal" ? location.sourceNavigation ? location.treeUserId : signedInUserId()
    : isCustomView(targetView) ? signedInUserId() : personalViewUserId.value;
  const personalUserChanged = targetView === "personal"
    && activePersonalViewUserId() !== String(nextPersonalUserId || "");
  const viewChanged = activeView.value !== targetView;

  if (targetView === "personal" || isCustomView(targetView)) personalViewUserId.value = String(nextPersonalUserId || "");
  if (viewChanged) {
    activeView.value = targetView;
    emit("view-change", targetView);
  }
  return personalUserChanged || viewChanged;
}

async function restoreTaskLocationNavigation(previous, sequence) {
  const departmentChanged = departmentViewId.value !== previous.departmentViewId;
  const viewChanged = mindMapView.value !== previous.mindMapView;
  personalViewUserId.value = previous.personalViewUserId;
  authorizedExternalDepartmentId.value = previous.authorizedExternalDepartmentId;
  departmentViewId.value = previous.departmentViewId;
  mindMapView.value = previous.mindMapView;
  contentTab.value = previous.contentTab;
  if (departmentChanged) emit("department-change", previous.departmentViewId);
  if (viewChanged) emit("view-change", previous.mindMapView);

  if (loadedProjectionKey.value !== activeProjectionKey()) {
    if (!await loadWorkspace({ silent: true })) {
      nodeDetailOpen.value = false;
      return;
    }
  }
  if (sequence !== taskLocationNavigationSequence) return;
  await nextTick();
  initializeProjectionCollapse();
  if (hasTodoTimeline.value && previous.timelineDay) {
    // A failed location jump rolls back to the source date and calendar range,
    // rather than applying the default for a new visit.
    todoTimelineMonth.value = previous.timelineMonth;
    todoTimelineWeek.value = previous.timelineWeek;
    todoTimelineDay.value = previous.timelineDay;
    todoCalendarStart.value = previous.calendarStart;
  }
  todoMemoSelected.value = previous.memoSelected === true;
  todoAllSelected.value = previous.allSelected === "master" || previous.outgoingSelected === true ? "master" : previous.allSelected === true;
  collectionTaskFilters.value = previous.collectionTaskFilters || defaultCollectionFilters();
  personalTaskGroup.value = previous.personalTaskGroup || "active";
  todoIncomingSelected.value = previous.incomingSelected === true;
  todoWeekSelected.value = previous.weekSelected === true;
  selectedTaskId.value = previous.selectedTaskId;
  selectedTaskNodeId.value = previous.selectedTaskNodeId;
  selectedCategoryId.value = previous.selectedCategoryId;
  nodeDetailPathAnchorId.value = previous.pathAnchorId;
  nodeDetailOpen.value = previous.detailOpen;
  if (previous.sourcePaneState) {
    await restorePaneState(previous.sourcePaneState);
    sourceLocatedNodeId.value = previous.sourceLocatedNodeId;
    if (previous.searchState?.query) {
      const search = previous.searchState;
      mindMapSearchOpen.value = search.open;
      mindMapSearchQuery.value = search.query;
      mindMapSearchViewport = search.snapshot;
      mindMapSearchCurrentId.value = search.currentId;
      viewBoardStates.value = search.boards;
      treeZoom.value = search.zoom;
      await nextTick();
      cancelMindMapSearchFocus();
      await mindMapCanvasRef.value?.restoreViewportAfterLayout?.(search.viewport, selectedTreeNodeId.value);
    }
    return;
  }
  expandTaskLocationAncestors(previous.selectedTaskNodeId);
  await nextTick();
  if (previous.detailOpen) await mindMapCanvasRef.value?.focusDetailNodeControl?.(treeNodeId("task", previous.selectedTaskNodeId));
  else await mindMapCanvasRef.value?.focusNodeControl?.(treeNodeId("task", previous.selectedTaskNodeId));
}

async function locateAcceptedNode(location) {
  if (acceptanceLocating.value || !location || !canOpenTaskSource()) return false;
  const context = sessionContextKey();
  acceptanceLocating.value = true;
  try {
    const opened = await navigateTaskLocation(location, { locationTask: { id: location.taskId }, revealOnly: true, focusTarget: false });
    if (disposed || context !== sessionContextKey()) return false;
    if (opened) {
      acceptanceHighlights.reveal({ mapId: location.acceptancePosition.mapId,
        documentNodeId: location.acceptancePosition.nodeId });
    }
    return Boolean(opened);
  } finally {
    acceptanceLocating.value = false;
  }
}

async function navigateTaskLocation(location, { sourceTask = null, locationTask = null, revealOnly = false, focusTarget = true } = {}) {
  if (props.detailOnly) {
    emit("source-navigate", { taskId: String(location?.taskId || selectedTaskId.value || "") });
    return true;
  }
  if (!location?.nodeId || !location.canNavigate || saving.value || taskLocationNavigationNodeId.value) return false;
  if ((sourceTask || locationTask) && !canOpenTaskSource()) return false;
  location = { ...location };
  const expectedTaskId = String(sourceTask?.id || locationTask?.id || selectedTaskId.value || "");
  if (!expectedTaskId || String(location.taskId || "") !== expectedTaskId) return;
  if (!await prepareSurfaceNavigation({ waitForAllSaves: true })) return;
  if (!sourceTask && !locationTask && (String(selectedTaskId.value || "") !== expectedTaskId || !nodeDetailOpen.value)) return;

  const sequence = ++taskLocationNavigationSequence;
  const previous = {
    activeView: activeView.value,
    mindMapView: mindMapView.value,
    departmentViewId: departmentViewId.value,
    personalViewUserId: personalViewUserId.value,
    authorizedExternalDepartmentId: authorizedExternalDepartmentId.value,
    contentTab: contentTab.value,
    selectedTaskId: selectedTaskId.value,
    selectedTaskNodeId: selectedTaskNodeId.value,
    selectedCategoryId: selectedCategoryId.value,
    pathAnchorId: nodeDetailPathAnchorId.value,
    detailOpen: nodeDetailOpen.value,
    memoSelected: todoMemoSelected.value,
    allSelected: todoAllSelected.value,
    collectionTaskFilters: Object.fromEntries(Object.entries(collectionTaskFilters.value).map(([mode, filters]) => [mode, { ...filters }])),
    incomingSelected: todoIncomingSelected.value,
    weekSelected: todoWeekSelected.value,
    ...(sourceTask || revealOnly || normalizedMindMapSearchTokens.value.length ? { sourcePaneState: capturePaneState(), sourceLocatedNodeId: sourceLocatedNodeId.value,
      searchState: { query: mindMapSearchQuery.value, open: mindMapSearchOpen.value,
        currentId: mindMapSearchCurrentId.value, snapshot: mindMapSearchViewport,
        zoom: treeZoom.value, viewport: mindMapCanvasRef.value?.captureViewport?.(),
        boards: JSON.parse(JSON.stringify(viewBoardStates.value)) } } : {}),
    ...(hasTodoTimeline.value ? {
      personalTaskGroup: personalTaskGroup.value,
      timelineMonth: activeTodoTimelineMonth.value,
      timelineWeek: activeTodoTimelineWeek.value?.key || "",
      timelineDay: activeTodoTimelineDay.value?.date || "",
      calendarStart: activeTodoCalendarStart.value,
    } : {}),
  };
  if (selectedTask.value?.timelineProjection) {
    taskLocationTimelineContext.value = { taskId: expectedTaskId,
      date: selectedTask.value.timelineDate, monthKey: activeTodoTimelineMonth.value,
      master: todoMasterSelected.value,
      memo: todoMemoSelected.value,
      fullTree: todoFullTreeSelected.value, incoming: todoIncomingSelected.value };
  }
  taskLocationNavigationNodeId.value = location.nodeId;
  taskLocationNavigationSnapshot.value = sourceTask || locationTask || (selectedTask.value
    ? { ...selectedTask.value }
    : taskWithoutTreePlacement(collectionTasksById.value.get(expectedTaskId) || {}));
  cancelNodeDetailEdit({ restoreFocus: false });
  closeNodeContextMenu();
  resetNodeRename();
  resetInlineTaskMetaEditor({ restoreFocus: false });
  if (contentTab.value !== "mindmap") clearUndoAction();
  contentTab.value = "mindmap";

  try {
    const projectionChanged = location.targetProjectionKey !== activeProjectionKey()
      || !projectionIsCurrent.value;
    if (projectionChanged) {
      persistViewExitState();
      clearUndoAction();
      invalidateNodeMoveContext();
      resetProjectionCollapse();
      treeZoom.value = 1;
      syncTaskLocationProjection(location);
    }
    endMindMapSearchForNavigation();
    if (projectionChanged || sourceTask || revealOnly || workspace.value.personalPlan) {
      // Even an already-open source must recheck its current location and ACL.
      const loaded = await loadWorkspace({ silent: true, plan: { personalPlan: "location" } });
      if (!loaded) throw new Error(errorMessage.value || "目标任务视图加载失败");
    }
    if (sequence !== taskLocationNavigationSequence) return;

    // Visibility is a personal display preference, not an access restriction.
    // Reveal an authorized hidden department for this navigation without saving
    // a new visibility preference or changing its permissions.
    if (location.treeScope === "department") authorizedExternalDepartmentId.value = location.treeDepartmentId;
    // Finish restoring the destination view's saved folding state before
    // opening this path, otherwise its deferred initialization folds it again.
    await nextTick();
    initializeProjectionCollapse();
    if (sourceTask?.originalPosition?.kind === "pool" && isPersonalWork.value) {
      // A parked original still has a detail entry when completed or already
      // represented in the plan; navigation must not repopulate the pool.
      taskPoolOpen.value = true;
      // The view refresh also schedules a pool read. Let this navigation own
      // the read, otherwise the scheduled request can supersede it before
      // the returned cards have reached the drawer.
      window.clearTimeout(poolRefreshTimer);
      if (workspace.value.taskPool) await loadTaskPool({ throwOnError: true });
      if (sequence !== taskLocationNavigationSequence) return false;
      await nextTick();
      if (await taskPoolRef.value?.locateTask?.(expectedTaskId)) {
        nodeDetailOpen.value = false;
        return true;
      }
      await openTaskDetailFromReminder(sourceTask);
      showNotice("任务本体保存在任务池，当前不在待安排列表中", "info");
      return true;
    }
    if (sourceTask && isPersonalWork.value) {
      const position = personalTaskSourcePosition(workspace.value, sourceTask, workflowDate.value);
      if (position) Object.assign(location, position);
      else if (workspace.value.personalDailyArrangements || workspace.value.personalUnifiedTree) {
        throw new Error("来源工作计划中已没有该任务的本体位置");
      } else location.timelineTaskId = expectedTaskId;
    }
    let destinationNodeId = location.nodeId;
    if (isPersonalWork.value) {
      todoMemoSelected.value = location.memo === true;
      todoAllSelected.value = !todoMemoSelected.value && (location.master || location.fullTree || location.incoming || location.outgoing) ? "master" : false;
      todoIncomingSelected.value = false;
      todoWeekSelected.value = false;
    }
    if (location.timeline) {
      todoTimelineMonth.value = location.timelineMonthKey || location.timelineDate.slice(0, 7);
      todoTimelineDay.value = location.timelineDate;
      todoTimelineWeek.value = taskTimelineWeekForDate(location.timelineDate).key;
      taskLocationTimelineContext.value = { taskId: expectedTaskId,
        date: location.timelineDate, monthKey: todoTimelineMonth.value,
        master: todoMasterSelected.value,
        memo: todoMemoSelected.value,
        fullTree: todoFullTreeSelected.value, incoming: todoIncomingSelected.value };
      await nextTick();
    }
    // The same saved position can occur on several dates in the logical
    // collection tree, or in both months that contain a boundary week.
    const timelineDate = location.timeline ? location.timelineDate : activeTodoTimelineDay.value?.date;
    const timelineMonth = activeTodoTimelineMonth.value;
    const onDestinationDay = task => task.timelineDate === timelineDate && task.timelineMonthKey === timelineMonth;
    if (sourceTask && !location.timelineTaskId) {
      const candidates = [...projectedTaskByNodeId.value.values()].filter(task => String(task.taskId || task.id) === expectedTaskId
        && task.canViewDetails !== false && !task.detailsRedacted && task.isOriginal === true
        && (location.treeScope !== "department" || String(task.treeDepartmentId) === location.treeDepartmentId)
        && (!location.timeline || onDestinationDay(task))
        && (!location.timelineNodeId || task.timelineNodeId === location.timelineNodeId));
      const target = candidates.find(task => task.nodeId === sourceTask.originalNodeId) || candidates[0];
      if (!target) throw new Error("来源视图中的任务位置已不存在或当前账号无权访问");
      destinationNodeId = target.nodeId;
    }
    if (location.timelineTaskId) {
      const task = tasksById.value.get(location.timelineTaskId);
      const collectionMode = ["all", "incoming", "outgoing"].find((mode) => personalTaskMembership(task, mode, currentUserId.value));
      if (!task || (!taskBelongsToPersonalWork(task, currentUserId.value) && !collectionMode)) throw new Error("该任务不在当前工作计划中");
      const start = task.startDate || workflowDate.value;
      const date = ["completed", "terminated"].includes(task.workflowStage)
        ? [task.timelineEndDate || start, start].sort().at(-1) : start > workflowDate.value ? start : workflowDate.value;
      todoTimelineMonth.value = date.slice(0, 7);
      todoTimelineDay.value = date;
      todoTimelineWeek.value = taskTimelineWeekForDate(date).key;
      await nextTick();
      const root = findTreeBranch(treeRoot.value, `todo-timeline:day:${date.slice(0, 7)}:${date}`);
      let occurrence = sortTaskLocations(datedTaskLocations(root, expectedTaskId, date))[0];
      if (!occurrence && collectionMode) {
        // Retired collection locations resolve through the complete plan tree.
        todoAllSelected.value = "master";
        todoIncomingSelected.value = false;
        await nextTick();
        // Search the complete saved day, including memo, before choosing its
        // entry. The plan canvas intentionally excludes the memo branch.
        const collection = findTreeBranch(treeRoot.value, `todo-timeline:day:${date.slice(0, 7)}:${date}`);
        occurrence = datedTaskLocations(collection, expectedTaskId, date)[0];
        taskLocationTimelineContext.value = { taskId: expectedTaskId, date,
          monthKey: todoTimelineMonth.value, fullTree: true,
          master: todoMasterSelected.value,
          incoming: todoIncomingSelected.value };
      }
      if (!occurrence) throw new Error("该日期没有可定位的任务卡片");
      destinationNodeId = occurrence.nodeId;
    }
    if (location.acceptancePosition) {
      await nextTick();
      const expected = location.acceptancePosition;
      const canonical = `map:${expected.mapId}:${expected.nodeId}`;
      const accepted = [...projectedTaskByNodeId.value.values()].find(task =>
        String(task.taskId || task.id) === expectedTaskId && task.canViewDetails !== false && !task.detailsRedacted
        && (!task.timelineProjection || onDestinationDay(task))
        && (task.nodeId === canonical || task.timelineNodeId === canonical));
      if (!accepted) throw new Error("接收的任务节点已移动、移除或无权查看，请刷新后查看");
      destinationNodeId = accepted.nodeId;
    }
    const target = projectedTaskByNodeId.value.get(destinationNodeId);
    if (!target || String(target.taskId || target.id || "") !== expectedTaskId) {
      throw new Error("该任务位置已不存在或当前账号无权访问");
    }
    if (isPersonalWork.value && todoFullTreeSelected.value) {
      const memoTarget = Boolean(findTreeBranch(currentMemoNode(), treeNodeId("task", destinationNodeId)));
      todoMemoSelected.value = memoTarget;
      todoAllSelected.value = memoTarget ? false : "master";
      if (taskLocationTimelineContext.value?.taskId === expectedTaskId) {
        taskLocationTimelineContext.value = { ...taskLocationTimelineContext.value, memo: memoTarget, master: !memoTarget };
      }
    }
    selectedCategoryId.value = "";
    selectedTaskNodeId.value = destinationNodeId;
    selectedTaskId.value = expectedTaskId;
    const displayNode = findTimelineDisplayNode(treeNodeId("task", destinationNodeId));
    if (isPersonalWork.value && todoFullTreeSelected.value
      && !findTreeBranch(completeCanvasTreeRoot.value, displayNode?.id || treeNodeId("task", destinationNodeId))) {
      throw new Error("该位置已不在当前入口显示，请通过任务池或来源视图查看");
    }
    if (todoFullTreeSelected.value && displayNode?.timelineTaskGroup) personalTaskGroup.value = displayNode.timelineTaskGroup;
    const displayNodeId = displayNode?.id
      || treeNodeId("task", destinationNodeId);
    // Source navigation reveals the original tree even when the root was a
    // list. Fold once along this path; do not enable the focus-mode preference.
    if (sourceTask || revealOnly) revealTaskViewTreePosition(displayNodeId);
    revealMyTaskResult(displayNodeId);
    selectedTreeNodeIds.value = [displayNodeId];
    nodeDetailPathAnchorId.value = displayNodeId;
    nodeDetailOpen.value = !sourceTask && !revealOnly;
    expandTaskLocationAncestors(destinationNodeId);
    taskLocationNavigationSnapshot.value = null;
    if (sourceTask || revealOnly) sourceLocatedNodeId.value = displayNodeId;
    if (sourceTask) {
      sourceLocatedNodeId.value = displayNodeId;
      const pathCollapsed = focusModeCollapsedTreeNodeIds(workflowFilteredCanvasTreeRoot.value, displayNodeId);
      if (!pathCollapsed) throw new Error("来源路径已变化，请重新定位");
      collapsedTaskIds.value = new Set([...pathCollapsed, displayNodeId]);
    }
    await nextTick();
    if (sourceTask || revealOnly) {
      if (!await mindMapCanvasRef.value?.locateSourceNode?.(displayNodeId, { focus: focusTarget })) throw new Error("来源节点暂时无法定位，请重试");
    } else await mindMapCanvasRef.value?.focusDetailNodeControl?.(displayNodeId);
    return true;
  } catch (reason) {
    if (sequence !== taskLocationNavigationSequence) return;
    await restoreTaskLocationNavigation(previous, sequence);
    if (sequence !== taskLocationNavigationSequence) return;
    // Refresh the authorized index after deletion or revoked access; do not
    // leave an inaccessible original or reference listed from the old cache.
    if (!sourceTask && !revealOnly) await loadTaskCollection({ silent: true });
    if (sequence !== taskLocationNavigationSequence) return;
    showNotice(reason?.message || "任务位置定位失败", "error");
    return false;
  } finally {
    if (sequence === taskLocationNavigationSequence) {
      taskLocationNavigationNodeId.value = "";
      taskLocationNavigationSnapshot.value = null;
    }
  }
}


function selectTask(nodeId) {
  const task = projectedTaskByNodeId.value.get(String(nodeId || ""));
  if (!task) return;
  selectedFixedRootId.value = "";
  cancelNodeDetailEdit({ restoreFocus: false });
  selectedCategoryId.value = "";
  resetCategoryEditor();
  selectedTaskNodeId.value = task.nodeId;
  selectedTaskId.value = task.taskId;
}

function openNodeHistory(event) {
  if (!canOpenNodeHistory.value || saving.value) return;
  closeNodeContextMenu();
  historyTriggerElement.value = event?.currentTarget || document.activeElement;
  const task = selectedTaskDetail.value || selectedTask.value;
  historyTarget.value = {
    kind: "task",
    id: String(task?.taskId || task?.id || ""),
    nodeId: selectedTask.value?.timelineProjection
      ? "timeline"
      : String(selectedTask.value?.nodeId || ""),
    title: task?.content || "任务记录",
  };
  historyOpen.value = Boolean(historyTarget.value.kind && historyTarget.value.id);
}

function resetNodeHistory() {
  historyOpen.value = false;
  historyTarget.value = blankHistoryTarget();
  historyTriggerElement.value = null;
}

function closeNodeHistory() {
  resetNodeHistory();
}

function closeNodeDetail() {
  taskWorkflowStatusPanelRef.value?.discardDraft?.();
  externalActionsRef.value?.discardDraft?.();
  cancelTaskLocationNavigation();
  closeNodeContextMenu();
  resetNodeHistory();
  resetTaskTransfer();
  nodeDetailPendingNavigation.value = null;
  cancelNodeDetailEdit({ restoreFocus: false });
  nodeDetailOpen.value = false;
  nodeDetailPathAnchorId.value = "";
  clearTaskDetailData();
  const focusTarget = nodeDetailReturnFocus;
  nodeDetailReturnFocus = null;
  if (focusTarget?.isConnected) nextTick(() => focusTarget.focus?.({ preventScroll: true }));
  if (props.detailOnly) emit("detail-closed");
}

function requestCloseNodeDetail() {
  if (saving.value || nodeDetailSaving.value) return;
  if (detailWorkflowActionOpen.value && !continueAfterTaskProcessClose(requestCloseNodeDetail)) return;
  nodeDetailPendingNavigation.value = null;
  if (nodeDetailEditDirty.value) {
    nodeDetailDiscardAction.value = "close";
    nodeDetailDiscardConfirmOpen.value = true;
    return;
  }
  closeNodeDetail();
}

function handleNodeDetailOpenChange(open) {
  if (open) {
    if (!selectedTask.value) return;
    if (!nodeDetailPathAnchorId.value) {
      nodeDetailPathAnchorId.value = selectedDetailTreeNodeId.value;
    }
    nodeDetailOpen.value = true;
    return;
  }
  requestCloseNodeDetail();
}

function cancelNodeDetailEdit({ restoreFocus = true } = {}) {
  if (!nodeDetailEditing.value) return;
  const focusSelector = nodeDetailEditKind.value === "category"
    ? '[data-ai-action="task.category.edit"]'
    : '[data-ai-action="task.edit"]';
  nodeDetailEditing.value = false;
  nodeDetailSaveError.value = "";
  nodeDetailEditKind.value = "";
  nodeDetailEditSnapshot.value = "";
  nodeDetailEditTarget.value = blankNodeDetailEditTarget();
  editorMode.value = "create";
  editorDraft.value = blankTaskDraft();
  resetTaskAttachmentEdit();
  categoryDraft.value = blankCategoryDraft();
  if (restoreFocus) nextTick(() => document.querySelector(focusSelector)?.focus?.());
}

function focusNodeDetailEditAction(kind) {
  if (kind === "task") {
    focusDetailNodeTitle();
    return;
  }
  const selector = kind === "category"
    ? '[data-ai-action="task.category.edit"]'
    : '[data-ai-action="task.edit"]';
  nextTick(() => document.querySelector(selector)?.focus?.());
}

function requestCancelNodeDetailEdit() {
  if (saving.value || !nodeDetailEditing.value) return;
  nodeDetailPendingNavigation.value = null;
  if (nodeDetailEditDirty.value) {
    nodeDetailDiscardAction.value = "cancel";
    nodeDetailDiscardConfirmOpen.value = true;
    return;
  }
  cancelNodeDetailEdit();
}

function keepNodeDetailEditing() {
  nodeDetailDiscardConfirmOpen.value = false;
  nodeDetailDiscardAction.value = "";
  nodeDetailPendingNavigation.value = null;
}

function discardNodeDetailChanges() {
  const action = nodeDetailDiscardAction.value;
  const pendingNavigation = nodeDetailPendingNavigation.value;
  nodeDetailDiscardConfirmOpen.value = false;
  nodeDetailDiscardAction.value = "";
  nodeDetailPendingNavigation.value = null;
  taskWorkflowStatusPanelRef.value?.discardDraft?.();
  cardWorkflowStatusPanelRef.value?.discardDraft?.();
  externalActionsRef.value?.discardDraft?.();
  detailWorkflowDraftDirty.value = cardWorkflowDraftDirty.value = false;
  cancelNodeDetailEdit({
    restoreFocus: action !== "close" && action !== "navigate" && action !== "navigate-location",
  });
  if (action === "close") closeNodeDetail();
  else if (action === "navigate-location" && pendingNavigation?.location) {
    void navigateTaskLocation(pendingNavigation.location);
  } else if (action === "select-person" && pendingNavigation?.personId) {
    void selectPersonalWorkPerson(pendingNavigation.personId);
  }
}


function saveNodeDetailEdit() {
  if (!nodeDetailEditing.value) return;
  if (nodeDetailEditKind.value === "category") {
    saveCategory();
    return;
  }
  if (selectedTask.value) saveTask();
}

function clearTreeNodeSelection() {
  if (inlineMetaEditor.value.open || nodeDetailSaving.value) return false;
  if (nodeDetailEditDirty.value) {
    showNotice("请先保存或取消当前详情的修改", "warning");
    return false;
  }
  if (nodeDetailOpen.value) closeNodeDetail();
  selectedFixedRootId.value = "";
  selectedTaskId.value = "";
  selectedTaskNodeId.value = "";
  selectedCategoryId.value = "";
  selectedTreeNodeIds.value = [];
  resetCategoryEditor();
  closeNodeContextMenu();
  return true;
}

function applyTreeNodeSelection(payload = {}) {
  if (inlineMetaEditor.value.open || nodeDetailSaving.value) return false;
  const ids = [...new Set(
    (Array.isArray(payload.ids) ? payload.ids : [])
      .map((id) => String(id || "").trim())
      .filter((id) => {
        const node = id && findTreeBranch(treeRoot.value, id);
        return node && !node.timelineUnavailable;
      }),
  )];
  if (!ids.length) return clearTreeNodeSelection();

  const requestedPrimaryId = String(payload.primaryId || "");
  const primaryId = ids.includes(requestedPrimaryId) ? requestedPrimaryId : ids[0];
  selectedTreeNodeIds.value = ids;
  if (primaryId === selectedTreeNodeId.value) return true;
  selectTreeNode(primaryId, findTreeBranch(treeRoot.value, primaryId), {
    preserveMultiSelection: true,
  });
  return selectedTreeNodeId.value === primaryId;
}

function toggleTreeNodeSelection(id) {
  const normalizedId = String(id || "").trim();
  if (!normalizedId || !findTreeBranch(treeRoot.value, normalizedId)) return false;
  const ids = [...canvasSelectedTreeNodeIds.value];
  const existingIndex = ids.indexOf(normalizedId);
  if (existingIndex >= 0) {
    ids.splice(existingIndex, 1);
    return applyTreeNodeSelection({
      ids,
      primaryId: selectedTreeNodeId.value === normalizedId
        ? ids.at(-1) || ""
        : selectedTreeNodeId.value,
    });
  }
  ids.push(normalizedId);
  return applyTreeNodeSelection({ ids, primaryId: normalizedId });
}

function selectTreeNode(id, node = null, {
  openDetail = false,
  preserveDetailPath = false,
  additive = false,
  preserveMultiSelection = false,
} = {}) {
  if (inlineMetaEditor.value.open || nodeDetailSaving.value) return;
  const normalizedId = String(id || "");
  const archiveNode = node || findTreeBranch(treeRoot.value, normalizedId);
  focusDepartmentPool(archiveNode);
  if (archiveNode?.dailyWorkReload) { void dailyRemindersRef.value?.reload(); return; }
  if (archiveNode?.dailyWorkTask) {
    void openTaskDetailFromReminder({ ...archiveNode, id: archiveNode.taskId });
    return;
  }
  if (archiveNode?.manualArchive) {
    selectedFixedRootId.value = normalizedId;
    selectedTreeNodeIds.value = [normalizedId];
    closeNodeContextMenu();
    if (openDetail && archiveNode.archiveRecord) void openArchiveTask(archiveNode.archiveRecord);
    return;
  }
  if ((node || findTreeBranch(treeRoot.value, normalizedId))?.timelineUnavailable) return;
  if (additive) {
    toggleTreeNodeSelection(normalizedId);
    return;
  }
  const previousPreserveState = preserveTreeMultiSelection;
  if (preserveMultiSelection || node?.timelineTaskHorizon || node?.timelineAssigneeBranch) preserveTreeMultiSelection = true;
  try {
    // The selection watcher is synchronous. Protect the displayed occurrence
    // before changing it, including reselecting a moved, already-active task.
    if (!preserveMultiSelection) selectedTreeNodeIds.value = normalizedId ? [normalizedId] : [];
    if (
      node?.quickCreatePending
      || projectionRootById.value.has(normalizedId)
      || (node?.fixedRoot && String(node.id || "") === normalizedId)
      || (isTodoTimelineStructureNode(node) && String(node.id || "") === normalizedId)
    ) {
      selectedFixedRootId.value = normalizedId;
      closeNodeContextMenu();
      return;
    }
    const parsed = parseTreeNodeId(normalizedId);
    const kind = parsed.kind || node?.kind || "";
    const entityId = parsed.id || String(node?.entityId || "");
    let selected = false;
    if (kind === "category") {
      const category = projectedCategoryById.value.get(entityId);
      if (category) {
        selectCategory(category);
        selected = true;
      }
    } else if (kind === "task" && visibleTaskIds.value.has(entityId)) {
      selectTask(entityId);
      selected = true;
    }
    const textOnly = kind === "category" || isLabelNode(node || projectedTaskByNodeId.value.get(entityId));
    if (selected && textOnly && nodeDetailOpen.value) {
      closeNodeDetail();
    } else if (selected && nodeDetailOpen.value && !preserveDetailPath) {
      nodeDetailPathAnchorId.value = selectedDetailTreeNodeId.value;
    }
    if (selected && openDetail && kind === "task" && !textOnly) {
      closeNodeContextMenu();
      if (!preserveDetailPath || !nodeDetailPathAnchorId.value) {
        nodeDetailPathAnchorId.value = selectedDetailTreeNodeId.value;
      }
      nodeDetailOpen.value = true;
    }
  } finally {
    preserveTreeMultiSelection = previousPreserveState;
  }
}

function closeNodeContextMenu({ restoreFocus = false } = {}) {
  const trigger = nodeContextMenuTrigger;
  nodeContextMenuTrigger = null;
  if (nodeContextMenu.value.open) nodeContextMenu.value = blankNodeContextMenu();
  if (restoreFocus && trigger?.isConnected) nextTick(() => trigger.focus?.());
}

async function positionNodeContextMenu() {
  await nextTick();
  const menu = nodeContextMenuRef.value;
  if (!menu || !nodeContextMenu.value.open) return;
  const rect = menu.getBoundingClientRect();
  const maxX = Math.max(NODE_CONTEXT_MENU_MARGIN, window.innerWidth - rect.width - NODE_CONTEXT_MENU_MARGIN);
  const maxY = Math.max(NODE_CONTEXT_MENU_MARGIN, window.innerHeight - rect.height - NODE_CONTEXT_MENU_MARGIN);
  const x = Math.min(maxX, Math.max(NODE_CONTEXT_MENU_MARGIN, nodeContextMenu.value.x));
  const y = Math.min(maxY, Math.max(NODE_CONTEXT_MENU_MARGIN, nodeContextMenu.value.y));
  if (x !== nodeContextMenu.value.x || y !== nodeContextMenu.value.y) {
    nodeContextMenu.value = { ...nodeContextMenu.value, x, y };
    await nextTick();
  }
  const firstEnabledItem = nodeContextMenuRef.value?.querySelector?.('[role^="menuitem"]:not(:disabled)');
  (firstEnabledItem || nodeContextMenuRef.value)?.focus?.();
}

function openNodeContextMenu(payload = {}) {
  if (payload.node?.timelineUnavailable || findTreeBranch(treeRoot.value, String(payload.id || ""))?.timelineUnavailable) return;
  if (payload.node?.timelineType === "day"
    && !todoWeekSelected.value
    && (todoMemoSelected.value || payload.node.timelineDate !== activeTodoTimelineDay.value?.date)) {
    void changeTodoTimelineDay({ date: payload.node.timelineDate, contextMenu: payload });
    return;
  }
  closeViewContextMenu();
  const node = payload.node || {};
  const parsed = parseTreeNodeId(payload.id);
  const kind = parsed.kind || node.kind || "";
  if (!new Set(["map", "category", "task"]).has(kind)) return;
  const surface = ["branch", "list"].includes(payload.surface) ? payload.surface : "node";
  if (surface === "branch" && (
    node.timelineProjection
      ? isTodoTimelineTimeNode(node) || node.id === TODO_TIMELINE_ROOT_ID
      : mindMapFocusMode.value
  )) {
    closeNodeContextMenu();
    return;
  }

  closeNodeContextMenu();
  // Right-clicking any member keeps both the selection and its primary node.
  // Switching the primary can close a label/task drawer and disturb the group.
  if (!canvasSelectedTreeNodeIds.value.includes(String(payload.id || ""))) {
    selectTreeNode(payload.id, node, { openDetail: false });
  }

  const triggerRect = payload.trigger?.getBoundingClientRect?.();
  const fallbackX = triggerRect ? triggerRect.left + Math.min(triggerRect.width, 28) : NODE_CONTEXT_MENU_MARGIN;
  const fallbackY = triggerRect ? triggerRect.top + Math.min(triggerRect.height, 28) : NODE_CONTEXT_MENU_MARGIN;
  nodeContextMenuTrigger = payload.trigger || null;
  nodeContextMenu.value = {
    open: true,
    surface,
    x: Number.isFinite(payload.clientX) ? payload.clientX : fallbackX,
    y: Number.isFinite(payload.clientY) ? payload.clientY : fallbackY,
    treeId: String(payload.id || node.sourceId || node.id || ""),
    kind,
    entityId: parsed.id || String(node.entityId || ""),
    taskId: kind === "task" ? String(node.taskId || "") : "",
    title: String(node.title || "节点"),
    childCount: Math.max(0, Number(payload.childCount || 0)),
    timelineType: String(node.timelineType || ""),
  };
  void positionNodeContextMenu();
}

function toggleTaskDetailMoreMenu(event) {
  const task = selectedTask.value;
  if (!task || task.isProjectionContext || detailTaskDraftDirty.value || saving.value) return;
  if (nodeContextMenu.value.open && nodeContextMenu.value.surface === "detail") {
    closeNodeContextMenu({ restoreFocus: true });
    return;
  }

  closeNodeContextMenu();
  const trigger = event?.currentTarget || null;
  const triggerRect = trigger?.getBoundingClientRect?.();
  nodeContextMenuTrigger = trigger;
  nodeContextMenu.value = {
    ...blankNodeContextMenu(),
    open: true,
    surface: "detail",
    x: triggerRect ? triggerRect.left : NODE_CONTEXT_MENU_MARGIN,
    y: triggerRect ? triggerRect.bottom + 6 : NODE_CONTEXT_MENU_MARGIN,
    treeId: task.nodeId ? treeNodeId("task", task.nodeId) : "",
    kind: "task",
    entityId: String(task.nodeId || ""),
    taskId: String(task.taskId || task.id || ""),
    title: String(task.content || "未命名任务"),
  };
  void positionNodeContextMenu();
}

async function convertCategoryToTask(category) {
  if (mutationBlockedByUndo()) return;
  const categoryId = String(category?.id || "").trim();
  if (!categoryId || category?.canManage !== true || nodeMoveBusy.value) return;

  nodeMoveBusy.value = true;
  try {
    const response = await taskApi.convertCategoryToTask(
      categoryId,
      currentWriteContext(),
    );
    const envelope = responseEnvelope(response);
    mergeResponseContext(envelope);
    const createdNodeId = String(envelope.node?.id || envelope.node?.nodeId || "").trim();
    const createdTaskId = String(
      envelope.task?.id || envelope.item?.id || envelope.node?.taskId || "",
    ).trim();
    if (!createdNodeId || !createdTaskId) {
      throw new Error("标签转为任务的返回结果格式错误");
    }

    selectedCategoryId.value = "";
    const refreshed = await loadWorkspace({ silent: true });
    if (refreshed) {
      const treeId = treeNodeId("task", createdNodeId);
      const createdTask = projectedTaskByNodeId.value.get(createdNodeId) || null;
      selectTreeNode(treeId, createdTask);
      await nextTick();
      await mindMapCanvasRef.value?.focusNodeControl?.(treeId);
    }
    showNotice(
      refreshed ? "已转为任务" : "已转为任务，但工作区刷新失败，请手动刷新",
      refreshed ? "success" : "warning",
    );
  } catch (reason) {
    reportError(reason, "标签转为任务失败");
  } finally {
    nodeMoveBusy.value = false;
  }
}

async function reportConversionError(reason, fallback, context) {
  if (!deletionContextIsCurrent(context)) return;
  const refreshable = new Set(["REVISION_CONFLICT", "ORG_REVISION_CONFLICT", "TASK_VERSION_CONFLICT",
    "TASK_NODE_VERSION_CONFLICT", "CONVERSION_TARGET_CONFLICT", "TODO_TIMELINE_CONFLICT", "BATCH_SOURCE_TREE_CONFLICT"]);
  if (refreshable.has(reason?.code) || isMapContextError(reason)) {
    if (deletionRefreshHasDraft()) {
      showNotice("相关数据已变化，本次未转换。请先保存或取消当前编辑，再刷新核对", "warning");
      return;
    }
    const refreshed = await refreshTaskSurfaces({
      beforeApply: () => deletionContextIsCurrent(context) && !deletionRefreshHasDraft(),
    });
    if (!deletionContextIsCurrent(context)) return;
    if (refreshed) {
      showNotice("相关任务或位置已变化，页面已更新，请核对后重新操作", "warning");
      return;
    }
  }
  reportError(reason, fallback);
}

async function setNodePresentation(target, displayType) {
  if (mutationBlockedByUndo() || nodeMoveBusy.value || target?.canConvertNode !== true) return;
  const nodeId = String(target.nodeId || target.id || "");
  const conversionContext = deletionContext();
  nodeMoveBusy.value = true;
  try {
    const response = await taskApi.setNodePresentation(nodeId, displayType, {
      ...currentWriteContext(), nodeVersion: target.nodeVersion,
      taskVersions: taskConversionVersions([target], tasksById.value),
    });
    if (!deletionContextIsCurrent(conversionContext)) return;
    const envelope = responseEnvelope(response);
    if (String(envelope.node?.id) !== nodeId) throw new Error("节点转换结果不匹配，请刷新后重试");
    mergeResponseContext(response);
    upsertTaskProjection(envelope.task || envelope.item);
    const nextNode = normalizeTaskNode(envelope.node);
    [workspace.value, collectionWorkspace.value].forEach((state) => {
      const existing = state.nodes?.find((node) => node.id === nodeId);
      if (existing) Object.assign(existing, nextNode);
    });
    if (displayType === "label" && selectedTaskNodeId.value === nodeId && nodeDetailOpen.value) closeNodeDetail();
    if (envelope.reloadWorkspace && !await refreshTaskSurfaces()) {
      showNotice("转换已保存，但页面刷新失败，请手动刷新", "warning");
    }
    emit("updated", workspace.value);
    showNotice(displayType === "label" ? "已转为标签" : "已转为任务", "success");
  } catch (reason) {
    await reportConversionError(reason, "节点转换失败", conversionContext);
  } finally {
    nodeMoveBusy.value = false;
  }
}

function runNodeContextAction(actionId) {
  const menu = { ...nodeContextMenu.value };
  const target = nodeContextTarget.value;
  const selectionIds = [...nodeContextSelectionIds.value];
  const trigger = nodeContextMenuTrigger;
  closeNodeContextMenu();
  if (!target) return;
  if (actionId === "cycle-toggle") {
    if (target.kind === "task") toggleTaskPlanningHorizon(target);
    return;
  }
  if (target.manualArchive) {
    if (actionId === "archive-detail") void openArchiveTask(target.archiveRecord);
    if (actionId.startsWith("archive-label-")) beginArchiveLabelCreate(target, actionId.endsWith("sibling") ? "sibling" : "child");
    if (actionId === "archive-delete" && !viewingOtherPersonalWork.value) pendingDelete.value = { type: "archive", target };
    if (actionId === "archive-restore" && manualArchive.editable.value) void manualArchive.mutate(target.archiveRecordId
      ? { action: "restore-record", recordId: target.archiveRecordId }
      : { action: "restore-label", labelId: target.archiveLabelId }).catch(reason => showNotice(reason?.message || "恢复失败"));
    return;
  }

  if (["batch-to-task", "batch-to-label"].includes(actionId)) {
    void convertSelection(selectionIds, actionId === "batch-to-task" ? "task" : "label");
    return;
  }

  if (["batch-assignee", "batch-dates", "create-parent-category", "create-parent-task"].includes(actionId)) {
    openSelectionAction(actionId, selectionIds.length ? selectionIds : [menu.treeId], trigger);
    return;
  }

  if (actionId === "delete-selection") {
    const nodes = selectionIds.map((id) => findTreeBranch(treeRoot.value, id));
    if (!workspaceMutationBusy.value && canDeleteNodeSelection(nodes)) pendingDelete.value = { type: "delete-selection", target: nodes };
    return;
  }

  if (actionId === "remove-timeline-nodes") {
    const nodes = selectionIds.map((id) => findTreeBranch(treeRoot.value, id)).filter((node) => node?.kind === "task");
    if (canRemoveTimelineSelection(nodes)) pendingDelete.value = { type: "timeline-nodes", target: nodes };
    return;
  }
  if (actionId === "delete-timeline-labels") {
    const nodes = selectionIds.map((id) => findTreeBranch(treeRoot.value, id)).filter((node) => node?.kind !== "task");
    if (nodes.length && nodes.every(timelineEditablePosition)) pendingDelete.value = { type: "timeline-labels", target: nodes };
    return;
  }
  if (actionId === "delete-label-selection") {
    const nodes = (selectionIds.length ? selectionIds : [menu.treeId]).map((id) => projectedTaskByNodeId.value.get(parseTreeNodeId(id).id))
      .filter((node) => node && isLabelNode(node));
    if (nodes.length && nodes.every((node) => node.canRemoveNode === true)) pendingDelete.value = { type: "label-selection", target: nodes };
    return;
  }
  if (["timeline-to-task", "timeline-to-label"].includes(actionId)) {
    if (target.removalBlockedReason) { showNotice(target.removalBlockedReason); return; }
    void runTimelineMutation(target, { action: "convert", sources: [timelineNodeReference(target)],
      displayType: actionId === "timeline-to-task" ? "task" : "label" });
    return;
  }

  if (selectionIds.length > 1) {
    if (actionId === "remove-selection") {
      const targets = selectionIds.map((id) => projectedTaskByNodeId.value.get(parseTreeNodeId(id).id)).filter((node) => node && !isLabelNode(node));
      if (targets.every((node) => node?.canRemoveNode === true)) {
        pendingDelete.value = { type: "node-selection", target: targets };
      }
      return;
    }
    if (["expand-descendants", "collapse-descendants"].includes(actionId)) return;
    if (!["copy-current", "copy-subtree", "reference-current", "reference-subtree", "cut"].includes(actionId)) return;
  }

  if (actionId === "company-permissions") {
    if (canManageCompanyRootPermissions(target)) {
      void openDepartmentPermissions({ companyMode: true, canManagePermissions: true }, { trigger });
    }
  } else if (actionId === "department-permissions") {
    void openDepartmentPermissions(target, { trigger });
  } else if (actionId === "hide-department") {
    void hideDepartment(target);
  } else if (actionId === "detail" && menu.kind === "task") {
    nodeDetailReturnFocus = trigger?.isConnected ? trigger : null;
    selectTreeNode(menu.treeId, target, { openDetail: true });
  } else if (actionId === "rename-task" && menu.kind === "task") {
    beginInlineNodeRename({ kind: "task", entityId: target.taskId, nodeId: menu.treeId, node: target });
  } else if (["enable-task", "convert-to-label"].includes(actionId) && menu.kind === "task") {
    void setNodePresentation(target, actionId === "enable-task" ? "task" : "label");
  } else if (actionId === "rename-root" && target.canRenameRoot === true) {
    beginInlineNodeRename({
      kind: "view-root",
      entityId: target.renameViewId,
      nodeId: target.id,
    });
  } else if (actionId === "rename-category" && menu.kind === "category" && target.canManage === true) {
    beginInlineNodeRename({
      kind: "category",
      entityId: target.id,
      nodeId: menu.treeId,
      node: target,
    });
  } else if (actionId === "expand-descendants") {
    setTreeBranchCollapsed(menu.treeId, false);
  } else if (actionId === "collapse-descendants") {
    setTreeBranchCollapsed(menu.treeId, true);
  } else if (
    [
      "create-timeline-category",
      "create-timeline-category-child",
      "create-timeline-category-sibling",
    ].includes(actionId)
    && (['day', 'category', 'task-horizon-group'].includes(target.timelineType)
      || isPersonalTaskGroup(target) || menu.kind === "task")
  ) {
    beginTimelineQuickNodeCreate(
      target,
      "category",
      actionId.endsWith("-sibling") ? "sibling" : "child",
    );
  } else if (
    actionId === "rename-timeline-category"
    && target.timelineType === "category"
    && !target.timelineUncategorized
  ) {
    beginInlineNodeRename({
      kind: "category",
      entityId: target.timelineCategoryId,
      nodeId: menu.treeId,
      node: target,
    });
  } else if (
    actionId === "delete-timeline-category"
    && target.timelineType === "category"
    && !target.timelineUncategorized
  ) {
    removeTodoTimelineCategory(target);
  } else if (
    [
      "create-timeline-task",
      "create-timeline-task-child",
      "create-timeline-task-sibling",
    ].includes(actionId)
    && (["day", "category", "task-horizon-group"].includes(target.timelineType)
      || isPersonalTaskGroup(target) || target.timelineProjection && menu.kind === "task")
  ) {
    beginTimelineQuickNodeCreate(
      target,
      "task",
      actionId.endsWith("-sibling") ? "sibling" : "child",
    );
  } else if (["copy-current", "copy-subtree", "reference-current", "reference-subtree"].includes(actionId)) {
    handleNodeCopy({
      sourceId: menu.treeId,
      sourceKind: menu.kind,
      sourceTitle: menu.title,
      copyBehavior: actionId.startsWith("reference-") ? "reference" : "independent",
      copyScope: actionId.endsWith("subtree") ? "subtree" : "current",
      includeDescendants: actionId.endsWith("subtree"),
    });
  } else if (actionId === "cut") {
    handleNodeCut({
      sourceId: menu.treeId,
      sourceKind: menu.kind,
      sourceTitle: menu.title,
    });
    nextTick(() => mindMapCanvasRef.value?.focusNodeControl?.(menu.treeId));
  } else if (actionId === "paste") {
    void handleNodePaste({
      targetId: menu.treeId,
      targetKind: menu.kind,
      targetTitle: menu.title,
      placement: "inside",
    });
  } else if (actionId === "create-sibling-category") {
    const placement = contextCategoryCreationPlacement(menu.kind, target, "sibling");
    if (placement) {
      beginQuickNodeCreate({
        id: menu.treeId,
        node: target,
        createKind: "category",
        relation: "sibling",
      });
    }
  } else if (actionId === "create-child-category") {
    const placement = contextCategoryCreationPlacement(menu.kind, target, "child");
    if (placement) {
      beginQuickNodeCreate({
        id: menu.treeId,
        node: target,
        createKind: "category",
        relation: "child",
      });
    }
  } else if (actionId === "create-sibling-task") {
    const placement = contextTaskCreationPlacement(menu.kind, target, "sibling");
    if (placement) {
      beginQuickNodeCreate({
        id: menu.treeId,
        node: target,
        createKind: "task",
        relation: "sibling",
      });
    }
  } else if (actionId === "create-child-task") {
    const placement = contextTaskCreationPlacement(menu.kind, target, "child");
    if (placement) {
      beginQuickNodeCreate({
        id: menu.treeId,
        node: target,
        createKind: "task",
        relation: "child",
      });
    }
  } else if (actionId === "convert-to-task" && menu.kind === "category") {
    void convertCategoryToTask(target);
  } else if (actionId === "delete") {
    if (menu.kind === "category") removeCategory(target);
  } else if (["delete-task", "remove-node"].includes(actionId) && menu.kind === "task") {
    openTaskDeleteChoices(target);
  }
}

function handleNodeContextMenuKeydown(event) {
  if (!nodeContextMenu.value.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    closeNodeContextMenu({ restoreFocus: true });
    return;
  }
  if (event.key === "Tab") {
    closeNodeContextMenu();
    return;
  }
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    const row = document.activeElement?.closest(".node-context-menu-item.is-option-row");
    if (!row || !event.currentTarget.contains(row)) return;
    const options = [...row.querySelectorAll('[role="menuitem"]:not(:disabled)')];
    const current = options.indexOf(document.activeElement);
    if (current < 0) return;
    event.preventDefault();
    event.stopPropagation();
    const direction = event.key === "ArrowRight" ? 1 : -1;
    options[(current + direction + options.length) % options.length]?.focus();
    return;
  }
  if (!new Set(["ArrowDown", "ArrowUp", "Home", "End"]).has(event.key)) return;
  const items = [...event.currentTarget.querySelectorAll('[role^="menuitem"]:not(:disabled)')];
  if (!items.length) return;
  event.preventDefault();
  const currentIndex = items.indexOf(document.activeElement);
  let nextIndex = currentIndex;
  if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = items.length - 1;
  else if (event.key === "ArrowDown") nextIndex = currentIndex < 0 ? 0 : (currentIndex + 1) % items.length;
  else nextIndex = currentIndex < 0 ? items.length - 1 : (currentIndex - 1 + items.length) % items.length;
  items[nextIndex]?.focus();
}

function handleOutsideNodeContextMenu(event) {
  if (!nodeContextMenu.value.open || nodeContextMenuRef.value?.contains(event.target)) return;
  if (
    nodeContextMenu.value.surface === "detail"
    && nodeContextMenuTrigger?.contains?.(event.target)
  ) return;
  closeNodeContextMenu();
}

function handleOutsideInlineTaskMetaEditor(event) {
  if (!inlineMetaEditor.value.open) return;
  const target = event.target;
  if (
    target?.closest?.("[data-inline-assignee-editor]")
    || target?.closest?.(".task-inline-assignee-menu")
    || target?.closest?.(".starter-detail-select-menu")
  ) return;
  if (inlineMetaEditor.value.saving) {
    event.preventDefault();
    event.stopImmediatePropagation?.();
    return;
  }
  const taskId = inlineMetaEditor.value.taskId;
  const currentRenameForm = target?.closest?.(".mind-node-rename, .is-task-title-editing");
  if (currentRenameForm?.dataset?.entityId === taskId) {
    resetInlineTaskMetaEditor({
      restoreFocus: !target?.closest?.(".mind-node-meta-trigger"),
    });
    return;
  }

  resetInlineTaskMetaEditor({ restoreFocus: false });
  queueMicrotask(() => {
    if (
      nodeRename.value.mode === "rename"
      && nodeRename.value.kind === "task"
      && nodeRename.value.entityId === taskId
      && !nodeRename.value.saving
    ) void saveInlineNodeRename({ reason: "blur" });
  });
}

function handleNodeContextViewportChange(event) {
  // Scrolling a constrained menu (including keyboard focus scrolling) does not
  // move its anchor. Only scrolling outside it should dismiss the menu.
  if (event?.type === "scroll" && (
    nodeContextMenuRef.value?.contains(event.target)
    || viewContextMenuRef.value?.contains(event.target)
  )) return;
  if (nodeContextMenu.value.open) closeNodeContextMenu();
  if (viewContextMenu.value.viewId) closeViewContextMenu();
}

function updateTreeZoom(value) {
  const next = Number(value);
  if (Number.isFinite(next)) treeZoom.value = Math.min(2, Math.max(0.3, Number(next.toFixed(2))));
}

function toggleTreeNode(nodeId, { source = "" } = {}) {
  if (!nodeId || findTreeBranch(treeRoot.value, nodeId)?.timelineUnavailable) return;
  if (normalizedMindMapSearchTokens.value.length) {
    const next = new Set(canvasCollapsedTaskIds.value);
    if (next.has(nodeId)) next.delete(nodeId); else next.add(nodeId);
    searchCollapsedTaskIds.value = next;
    return;
  }
  const collapsed = collapsedTaskIds.value.has(nodeId);
  if (
    source === "branch-control"
    && mindMapFocusMode.value
    && applyMindMapFocusMode(nodeId, { collapseFocusedNode: !collapsed })
  ) return;
  const next = new Set(collapsedTaskIds.value);
  if (collapsed) next.delete(nodeId);
  else next.add(nodeId);
  collapsedTaskIds.value = next;
}

function findTreeBranch(node, nodeId) {
  if (!node) return null;
  if (String(node.id || node.sourceId || "") === nodeId) return node;
  for (const child of node.children || []) {
    const match = findTreeBranch(child, nodeId);
    if (match) return match;
  }
  return null;
}

function findTimelineDisplayNode(nodeId, preferredHorizon = "short", preferredAssigneeGroup = "") {
  for (const root of [canvasTreeRoot.value, completeCanvasTreeRoot.value, treeRoot.value]) {
    const node = (preferredAssigneeGroup && findTreeBranch(root, `${nodeId}:external-assignee-${preferredAssigneeGroup}`))
      || findTreeBranch(root, nodeId) || [preferredHorizon, "short", "long"]
      .map((horizon) => findTreeBranch(root, `${nodeId}:horizon-${horizon}`)).find(Boolean)
      || EXTERNAL_ASSIGNEE_GROUPS.map(({ key }) => findTreeBranch(root, `${nodeId}:external-assignee-${key}`)).find(Boolean);
    if (node) return node;
  }
  return null;
}

function collectCollapsibleBranchIds(node, output = []) {
  if (!node || node.quickCreate === true) return output;
  const children = Array.isArray(node.children) ? node.children : [];
  if (children.length) output.push(String(node.id || node.sourceId || ""));
  children.forEach((child) => collectCollapsibleBranchIds(child, output));
  return output;
}

function setTreeBranchCollapsed(nodeId, collapsed) {
  const normalizedNodeId = String(nodeId || "");
  if (!normalizedNodeId) return;
  if (nodeRename.value.nodeId || inlineMetaEditor.value.open) {
    showNotice("请先完成当前节点编辑");
    return;
  }
  const branch = findTreeBranch(treeRoot.value, normalizedNodeId);
  const branchIds = collectCollapsibleBranchIds(branch).filter(Boolean);
  if (!branchIds.length) return;

  const searching = normalizedMindMapSearchTokens.value.length > 0;
  const next = new Set(searching ? canvasCollapsedTaskIds.value : collapsedTaskIds.value);
  branchIds.forEach((id) => {
    if (collapsed) next.add(id);
    else next.delete(id);
  });
  if (searching) searchCollapsedTaskIds.value = next;
  else collapsedTaskIds.value = next;
  focusTreeNode(normalizedNodeId);
}

function formatDate(value) {
  return formatDateOnly(value);
}

function taskParentName(task) {
  if (!task?.parentId) return "无";
  return projectedTaskByNodeId.value.get(task.parentId)?.content || "父任务不可见";
}

function taskOriginLabel(task) {
  if (task.originScope === "department") return task.originDepartmentName || "部门";
  if (task.originScope === "person") return task.originUserName || "个人";
  return "公司";
}

function selectCategory(category) {
  if (!category || category.canView === false) return;
  selectedFixedRootId.value = "";
  cancelNodeDetailEdit({ restoreFocus: false });
  selectedTaskId.value = "";
  selectedTaskNodeId.value = "";
  selectedCategoryId.value = category.id;
  resetCategoryEditor();
}

function quickCreatePlacement(createKind, anchorKind, target, relation) {
  if (!target || target.isProjectionContext || !["child", "sibling"].includes(relation)) return null;
  if (createKind === "category") {
    return contextCategoryCreationPlacement(anchorKind, target, relation);
  }
  if (createKind === "task") {
    return contextTaskCreationPlacement(anchorKind, target, relation);
  }
  return null;
}

function quickCreateAnchorNodeId(kind, entityId) {
  const normalizedId = String(entityId || "").trim();
  return kind === "map" ? normalizedId : treeNodeId(kind, normalizedId);
}

function quickCreateAnchorTarget(kind, entityId) {
  const normalizedId = String(entityId || "").trim();
  if (kind === "map") return projectionRootById.value.get(normalizedId)
    || findTreeBranch(treeRoot.value, normalizedId)
    || null;
  if (kind === "category") return projectedCategoryById.value.get(normalizedId) || null;
  if (kind === "task") return projectedTaskByNodeId.value.get(normalizedId) || null;
  return null;
}

function quickTaskRecipients(target) {
  const recipients = [];
  const seen = new Set();
  (target?.recipients || []).forEach((recipient) => {
    const type = recipient?.type === "department" ? "department" : "employee";
    const id = String(recipient?.id || "").trim();
    // Quick creation does not automatically copy department recipients from
    // the parent task; recipients are independent of the person assigned.
    if (!id || type === "department") return;
    const key = `${type}:${id}`;
    if (seen.has(key)) return;
    seen.add(key);
    recipients.push({ type, id });
  });
  if (!recipients.length && currentUserId.value) {
    recipients.push({ type: "employee", id: currentUserId.value });
  }
  return recipients;
}

function quickCreateUnavailableMessage(createKind, relation, anchorKind = createKind) {
  if (anchorKind === "map") {
    return createKind === "category"
      ? "当前视图不允许在此固定根下新增标签"
      : "当前固定根不允许新增任务";
  }
  if (createKind === "category") {
    return relation === "child"
      ? "当前视图不允许在此标签下新增子标签"
      : "当前视图不允许在此层级新增同级标签";
  }
  if (relation === "child") {
    return anchorKind === "category"
      ? "当前账号不能在此标签下新增任务"
      : "当前账号不能在此任务下新增子任务";
  }
  return "当前账号不能在此层级新增同级任务";
}

function beginTimelineQuickNodeCreate(target, createKind, relation = "child") {
  if (viewingOtherPersonalWork.value) return;
  if (target?.timelineMemoRoot && relation !== "child") return;
  if (target?.timelineTaskArchiveRoot) target = target.children.find((node) => node.timelineTaskGroup === "active");
  if (isPersonalTaskGroup(target) && target.timelineTaskGroup === "active" && relation === "child") {
    target = target.children.find((node) => node.timelineTaskHorizon === "short");
  }
  if ((isPersonalTaskGroup(target) || target?.timelineType === "task-horizon-group")
    && (target.timelineTaskGroup !== "active" || relation !== "child")) return;
  // Incoming entries and their source groups are computed projections. New
  // structure belongs to an explicitly selected position in the daily log.
  if (target?.timelineIncomingGroup || target?.timelineIncomingEntry) return;
  if (createKind === "task" && timelineIsPast(target)) {
    showNotice("过去日期不能新增任务，可新增标签或整理已有任务");
    return;
  }
  if (
    !hasTodoTimeline.value
    || !["category", "task"].includes(createKind)
    || !target?.timelineDate
    || mutationBlockedByUndo({ allowTaskQueue: true })
    || saving.value
    || nodeRename.value.nodeId
    || inlineMetaEditor.value.open
  ) return;
  if (
    createKind === "category"
    && (
      !["day", "category", "task-horizon-group"].includes(target.timelineType) && !isPersonalTaskGroup(target)
      && (target.kind !== "task" || target.canViewDetails === false || target.isProjectionContext)
    )
  ) return;
  if (relation === "sibling" && target.timelineType !== "category"
    && target.kind !== "task") return;
  if (nodeDetailEditDirty.value) {
    showNotice("请先保存或取消详情中的修改");
    return;
  }

  const anchorNodeId = String(target.sourceId || target.id || "");
  if (!anchorNodeId) return;
  const namespace = treeNamespace({
    treeScope: "person",
    treeUserId: currentUserId.value,
    projectionRootId: projectionRootIdForScope("person"),
  });
  closeNodeContextMenu();
  closeNodeDetail();
  if (relation === "child") {
    const expanded = new Set(collapsedTaskIds.value);
    expanded.delete(anchorNodeId);
    collapsedTaskIds.value = expanded;
  }

  revealTaskViewTreePosition(anchorNodeId);
  const nodeId = `${QUICK_CREATE_NODE_PREFIX}:${createKind}:${++quickCreateNodeSequence}`;
  nodeRenameSequence += 1;
  nodeRename.value = {
    ...blankNodeRename(),
    mode: "create",
    kind: createKind,
    nodeId,
    value: "",
    createContext: timelineQuickCreateContext(target, relation, anchorNodeId, namespace),
  };
}

function timelineQuickCreateContext(target, relation, anchorNodeId, namespace) {
  return {
    todoTimeline: true,
    relation,
    anchorKind: "map",
    anchorEntityId: anchorNodeId,
    anchorNodeId,
    namespace,
    timelineDate: target.timelineDate,
    timelineTaskHorizon: target.timelineTaskHorizon,
    timelineAssigneeBranch: target.timelineAssigneeBranch,
    timelineIncomingEntry: target.timelineIncomingEntry === true,
    timelineOtherProjectionRootId: target.timelineIncomingEntry || (relation === "sibling" && target.timelineOtherReference)
      ? "" : target.timelineOtherProjectionRootId || "",
    timelineMonthKey: anchorNodeId.match(/^(?:task:)?todo-timeline:(?:(?:day|category):)?(\d{4}-\d{2}):/)?.[1]
      || target.timelineDate.slice(0, 7),
    todoParentCategoryId: target.timelineNodeId && relation === "child" ? String(target.timelineNodeId) : target.timelineType === "category"
      ? String((relation === "child" ? target.timelineCategoryId : target.timelineParentCategoryId) || "")
      : target.kind === "task" && relation === "sibling" ? String(target.todoTimelineCategoryId || "") : "",
    todoParentTaskId: target.timelineNodeId && relation === "child" ? "" : target.kind === "task"
      ? String((relation === "child" ? target.taskId || target.entityId : target.timelineParentTaskId) || "")
      : relation === "sibling" ? String(target.timelineParentTaskId || "") : "",
    todoParentOther: relation === "child" ? target.timelineUncategorized === true
      : target.timelineParentOther === true || (target.kind === "task" && !target.timelineParentDay && !target.timelineParentTaskId && !target.todoTimelineCategoryId),
    todoParentDay: relation === "child" ? ["day", "task-horizon-group"].includes(target.timelineType)
      || isPersonalTaskGroup(target) : target.timelineParentDay === true,
    todoAfterCategoryId: relation === "sibling" ? String(target.timelineCategoryId || "") : "",
    todoAfterNode: relation === "sibling" ? timelineNodeReference(target) : null,
    todoCategoryId: target.timelineNodeId && relation === "child" ? String(target.timelineNodeId) : target.timelineType === "category"
      ? String((relation === "child" ? target.timelineCategoryId : target.timelineParentCategoryId) || "")
      : target.kind === "task" && relation === "sibling" ? String(target.todoTimelineCategoryId || "") : "",
    originScope: "person",
    originDepartmentId: "",
    recipients: currentUserId.value
      ? [{ type: "employee", id: currentUserId.value }]
      : [],
  };
}

const archiveSnapshotId = ref("");
const archiveSnapshotRecord = computed(() => manualArchive.data.value.records.find(
  record => record.id === archiveSnapshotId.value) || null);
watch(() => [personalWorkOwnerId.value, props.sessionReady, sessionContextKey(props.session),
  todoArchiveSelected.value && projectionIsCurrent.value],
  () => { archiveSnapshotId.value = ""; }, { flush: "sync" });
async function openArchiveTask(record) {
  if (!record?.id || !["available", "legacy-unfrozen"].includes(record.status)) return;
  if (nodeDetailEditDirty.value || !await prepareSurfaceNavigation()) return;
  closeNodeDetail();
  archiveSnapshotId.value = record.id;
}
async function freezeArchiveRecord(record) {
  if (!record?.id || archiveFreezing.value || !manualArchive.editable.value) return;
  archiveFreezing.value = true;
  try { await manualArchive.mutate({ action: "freeze-record", recordId: record.id }); }
  catch (reason) { showNotice(reason?.message || "快照保存失败，请重试", "error"); }
  finally { archiveFreezing.value = false; }
}

function beginArchiveLabelCreate(target, relation = "child") {
  if (!target?.manualArchive || !target.canCreateCategory || !manualArchive.editable.value
    || nodeRename.value.nodeId || treeInteractionBusy.value) return;
  if (target.fixedRoot && relation !== "child") return;
  closeNodeContextMenu(); closeNodeDetail();
  const anchorId = target.sourceId || target.id;
  if (relation === "child") collapsedTaskIds.value = new Set([...collapsedTaskIds.value].filter(id => id !== anchorId));
  nodeRename.value = { ...blankNodeRename(), mode: "create", kind: "category", manualArchive: true,
    nodeId: `${QUICK_CREATE_NODE_PREFIX}:category:${++quickCreateNodeSequence}`,
    createContext: { anchorNodeId: anchorId, relation, archiveParentId: relation === "child"
      ? target.archiveLabelId || "" : target.archiveParentId || "", namespace: {} } };
}

function beginArchiveLabelRename(node, initialInput) {
  if (!node?.archiveLabelId || !node.canInlineRename || !manualArchive.editable.value || nodeRename.value.nodeId || treeInteractionBusy.value) return;
  closeNodeContextMenu();
  selectedFixedRootId.value = node.id;
  nodeRename.value = { ...blankNodeRename(), mode: "rename", kind: "category", manualArchive: true,
    nodeId: node.id, entityId: node.archiveLabelId, value: node.title, originalValue: node.title, initialInput };
}

function saveArchiveLabel(options) {
  const draft = nodeRename.value, title = draft.value.trim();
  if (!title) { if (options.reason === "blur") resetNodeRename(); else setInlineNodeRenameError("请填写标签名称"); return; }
  const intent = nodeRenameSaveIntent(options);
  const labelId = draft.mode === "create" ? crypto.randomUUID() : draft.entityId;
  const parentId = draft.mode === "create" ? draft.createContext.archiveParentId
    : manualArchive.data.value.labels.find(label => label.id === labelId)?.parentId;
  const payload = draft.mode === "create" ? { action: "create-label", clientId: labelId, title, parentId: parentId || null }
    : { action: "rename-label", labelId, title };
  if (draft.mode === "create" || title !== draft.originalValue) {
    void manualArchive.mutate(payload).catch(reason => showNotice(reason?.message || "标签保存失败，请重试"));
  }
  resetNodeRename();
  const nodeId = archiveLabelNodeId(labelId);
  selectedFixedRootId.value = nodeId;
  const next = { manualArchive: true, canCreateCategory: true, id: nodeId, sourceId: nodeId, archiveLabelId: labelId, archiveParentId: parentId || "" };
  if (intent.followupRelation) beginArchiveLabelCreate(next, intent.followupRelation);
  else if (intent.reason !== "blur") focusTreeNode(nodeId);
}

function beginQuickNodeCreate(payload = {}) {
  const archiveTarget = payload.node || findTreeBranch(treeRoot.value, payload.id);
  if (archiveTarget?.manualArchive) {
    beginArchiveLabelCreate(archiveTarget, payload.relation === "sibling" ? "sibling" : "child"); return;
  }
  const pending = pendingQuickCreates.value.find((draft) => draft.nodeId === payload.id);
  if (pending) {
    if (!nodeRename.value.nodeId) beginQueuedQuickNodeCreate(pending, payload.relation, payload.createKind);
    return;
  }
  if (hasTodoTimeline.value && (payload.node?.timelineProjection
    || findTreeBranch(treeRoot.value, payload.id)?.timelineProjection)) {
    const nodeId = String(payload.id || payload.node?.sourceId || payload.node?.id || "");
    const target = findTreeBranch(treeRoot.value, nodeId);
    const createKind = payload.createKind === "task" ? "task" : "category";
    if (selectedTreeNodeId.value !== nodeId) return;
    if (
      target?.timelineType === "category" || ((["day", "task-horizon-group"].includes(target?.timelineType)
        || isPersonalTaskGroup(target)) && payload.relation === "child")
    ) beginTimelineQuickNodeCreate(target, createKind, payload.relation === "child" ? "child" : "sibling");
    else if (
      target?.kind === "task"
    ) beginTimelineQuickNodeCreate(target, createKind, payload.relation === "child" ? "child" : "sibling");
    return;
  }
  if (mutationBlockedByUndo({ allowTaskQueue: true })) return;
  if (saving.value || nodeRename.value.nodeId || inlineMetaEditor.value.open) return;
  if (nodeDetailEditDirty.value) {
    showNotice("请先保存或取消详情中的修改");
    return;
  }

  const requestedNodeId = String(payload.id || payload.node?.sourceId || payload.node?.id || "").trim();
  const parsed = parseTreeNodeId(requestedNodeId);
  const anchorKind = parsed.kind || String(payload.node?.kind || "");
  const createKind = ["category", "task"].includes(payload.createKind)
    ? payload.createKind
    : anchorKind;
  let entityId = parsed.id || String(
    anchorKind === "map"
      ? payload.node?.id || requestedNodeId
      : anchorKind === "task" ? payload.node?.nodeId : payload.node?.entityId,
  ).trim();
  let anchorNodeId = requestedNodeId || quickCreateAnchorNodeId(anchorKind, entityId);
  const relation = payload.relation === "child" ? "child" : "sibling";
  if (
    !entityId
    || !["map", "category", "task"].includes(anchorKind)
    || !["category", "task"].includes(createKind)
    || (anchorKind !== "map" && selectedTreeNodeId.value !== anchorNodeId)
  ) return;

  const target = quickCreateAnchorTarget(anchorKind, entityId);
  const placement = quickCreatePlacement(createKind, anchorKind, target, relation);
  if (!placement) {
    showNotice(quickCreateUnavailableMessage(createKind, relation, anchorKind));
    return;
  }

  const namespace = quickCreateWriteNamespace(placement.namespace);
  const createContext = {
    relation,
    anchorKind,
    anchorEntityId: entityId,
    anchorNodeId,
    namespace,
  };
  if (createKind === "category") {
    createContext.parentId = placement.parentId || "";
    createContext.parentNodeId = placement.parentNodeId || "";
  } else {
    const parent = placement.parent;
    const origin = defaultTaskOrigin(namespace);
    createContext.parentId = parent?.kind === "task" ? parent.nodeId : "";
    createContext.categoryId = parent?.kind === "category" ? parent.id : (parent?.categoryId || "");
    createContext.originScope = origin.originScope;
    createContext.originDepartmentId = origin.originDepartmentId;
    createContext.recipients = quickTaskRecipients(target);
    if (origin.originScope === "department" && !origin.originDepartmentId) {
      showNotice("当前账号没有可用于快捷新增任务的发起部门");
      return;
    }
    if (!createContext.recipients.length) {
      showNotice("当前任务没有可继承的接收对象");
      return;
    }
  }

  closeNodeContextMenu();
  closeNodeDetail();
  if (relation === "child") {
    const expanded = new Set(collapsedTaskIds.value);
    expanded.delete(anchorNodeId);
    expanded.delete(requestedNodeId);
    collapsedTaskIds.value = expanded;
  }

  revealTaskViewTreePosition(anchorNodeId);
  const nodeId = `${QUICK_CREATE_NODE_PREFIX}:${createKind}:${++quickCreateNodeSequence}`;
  nodeRenameSequence += 1;
  nodeRename.value = {
    ...blankNodeRename(),
    mode: "create",
    kind: createKind,
    nodeId,
    value: "",
    createContext,
  };
}

function inlineRenameTarget(kind, entityId, nodeId = "") {
  if (kind === "view-root") {
    const root = localProjectionRoot.value;
    return root?.renameViewId === entityId ? root : null;
  }
  if (kind === "task") return projectedTaskById.value.get(entityId) || null;
  if (kind === "category") {
    if (hasTodoTimeline.value && nodeId.startsWith("todo-timeline:")) {
      const timelineDate = nodeId.match(/^todo-timeline:category:\d{4}-\d{2}:(\d{4}-\d{2}-\d{2}):/)?.[1];
      const category = timelineStateForDate(timelineDate).categories.find((item) => item.id === entityId);
      if (category) return { ...category, timelineDate, canManage: true, todoTimelineCategory: true };
    }
    return projectedCategoryById.value.get(entityId) || null;
  }
  return null;
}

function canInlineRename(kind, target, visualNode = null) {
  if (!target || target.isProjectionContext || visualNode?.isProjectionContext) return false;
  if (kind === "view-root") return target.canRenameRoot === true;
  if (kind === "task") return target.canEdit !== false;
  return kind === "category" && target.canManage === true
    && (!target.contentTaskId || tasksById.value.get(target.contentTaskId)?.canEditTask === true);
}

function beginInlineNodeRename(payload = {}) {
  const archiveNode = findTreeBranch(treeRoot.value, payload.nodeId);
  if (archiveNode?.manualArchive) { beginArchiveLabelRename(archiveNode, payload.initialInput); return; }
  if (mutationBlockedByUndo({ allowTaskQueue: true })) return;
  if (nodeRename.value.saving || saving.value || inlineMetaEditor.value.open) return;
  const parsed = parseTreeNodeId(payload.nodeId);
  const kind = String(payload.kind || parsed.kind || "").trim();
  const entityId = String(payload.entityId || parsed.id || "").trim();
  const nodeId = String(payload.nodeId || treeNodeId(kind, entityId));
  const target = inlineRenameTarget(kind, entityId, nodeId);
  const visualNode = visualNodeByEntity.value.get(nodeId)
    || visualNodeByEntity.value.get(`${kind}:${entityId}`);
  const timelineCategory = kind === "category"
    && target?.todoTimelineCategory === true
    && visualNode?.timelineType === "category"
    && visualNode?.timelineUncategorized !== true;
  if (
    !entityId
    || (parsed.kind && parsed.kind !== kind)
    || (kind === "view-root" && target?.id !== nodeId)
    || !canInlineRename(kind, target, visualNode)
  ) return;

  closeNodeContextMenu();
  if (kind === "view-root") {
    selectedFixedRootId.value = nodeId;
    selectedTaskId.value = "";
    selectedTaskNodeId.value = "";
    selectedCategoryId.value = "";
  } else if (kind === "task") {
    selectedCategoryId.value = "";
    selectedTaskId.value = entityId;
    selectedTaskNodeId.value = parsed.id || String(payload.nodeTreeId || visualNode?.nodeId || "");
  } else {
    selectedTaskId.value = "";
    selectedTaskNodeId.value = "";
    selectedCategoryId.value = timelineCategory ? "" : entityId;
  }
  const value = String(kind === "task"
    ? normalizeTaskTitle(target.content)
    : kind === "view-root" ? target.title : target.name || "");
  revealTaskViewTreePosition(nodeId);
  nodeRenameSequence += 1;
  nodeRename.value = {
    mode: "rename",
    kind,
    entityId,
    nodeId,
    value,
    originalValue: value.trim(),
    allowEmpty: kind === "category" || (kind === "task" && target.isTask === false),
    initialInput: payload.initialInput,
    baseline: kind === "task" ? JSON.parse(JSON.stringify(target)) : null,
    timelineCategory,
    timelineDate: target.timelineDate,
    saving: false,
    error: "",
  };
}

function updateInlineNodeRename(value) {
  if (
    (!nodeRename.value.entityId && nodeRename.value.mode !== "create")
    || nodeRename.value.saving
  ) return;
  const nextValue = String(value ?? "");
  nodeRename.value.value = nodeRename.value.kind === "task"
    ? normalizeTaskTitle(nextValue)
    : nextValue;
  nodeRename.value.error = "";
}

function saveInlineTaskMentionAssignment(payload = {}) {
  const draft = nodeRename.value;
  if (
    draft.kind !== "task"
    || !draft.nodeId
    || draft.nodeId !== String(payload.nodeId || "")
    || draft.saving
    || inlineMetaEditor.value.open
  ) return;

  const assignmentValue = String(payload.assignmentValue || "").trim();
  const content = normalizeTaskTitle(payload.content).trim();
  const originalContent = String(payload.originalContent ?? draft.value ?? "");
  if (!content) {
    draft.value = originalContent;
    setInlineNodeRenameError("请填写任务标题", { selectAll: true });
    return;
  }

  if (draft.mode === "create") {
    const createContext = draft.createContext || {};
    const assignmentUpdate = prepareInlineTaskAssignment({
      ...createContext.namespace,
      originScope: createContext.originScope,
      recipients: createContext.recipients,
    }, assignmentValue, { includeRecipients: true });
    if (assignmentUpdate.error) {
      draft.value = originalContent;
      setInlineNodeRenameError(assignmentUpdate.error, { selectAll: true });
      return;
    }
    draft.value = content;
    draft.assignmentValue = assignmentValue;
    draft.mentionOriginalValue = originalContent;
    void saveQuickNodeCreate({ reason: "submit" });
    return;
  }

  const taskId = String(draft.entityId || "");
  const target = projectedTaskById.value.get(taskId)
    || workspace.value.tasks.find((task) => task.id === taskId)
    || null;
  if (!target || target.canEdit === false || target.isProjectionContext) {
    draft.value = originalContent;
    setInlineNodeRenameError("当前任务已不可编辑，请刷新后重试", { selectAll: true });
    return;
  }
  const assignmentUpdate = prepareInlineTaskAssignment(target, assignmentValue);
  if (assignmentUpdate.error) {
    draft.value = originalContent;
    setInlineNodeRenameError(assignmentUpdate.error, { selectAll: true });
    return;
  }

  inlineMetaInteractionOpen.value = true;
  draft.value = content;
  inlineMetaEditor.value = {
    ...blankInlineTaskMetaEditor(),
    open: true,
    field: "assignee",
    source: "titleMention",
    taskId,
    nodeId: draft.nodeId,
    assignmentValue,
    originalAssignmentValue: taskInlineAssignment(target).value,
    content,
    originalContent,
    baseline: draft.baseline || JSON.parse(JSON.stringify(target)),
  };
  void saveInlineTaskMetaEditor();
}

function nodeRenameSaveIntent(options = {}) {
  const reason = ["blur", "tab", "enter"].includes(options?.reason)
    ? options.reason
    : "submit";
  return {
    reason,
    // Editing shortcuts commit only. Creation belongs to the selected state.
    followupRelation: "",
  };
}

function setInlineNodeRenameError(message, { selectAll = false } = {}) {
  const draft = nodeRename.value;
  draft.saving = false;
  draft.error = message;
  if (selectAll) draft.selectAllRequest = Number(draft.selectAllRequest || 0) + 1;
}

function cancelInlineNodeRename(options = {}) {
  if (nodeRename.value.saving) return;
  resetNodeRename({ restoreFocus: options.restoreFocus === true });
}

function finishInlineNodeRename(draft, entityId, intent, treeEntityId = "") {
  if (draft.kind === "view-root") {
    const keepSelection = intent.reason !== "blur";
    if (keepSelection) selectedFixedRootId.value = draft.nodeId;
    resetNodeRename();
    if (intent.followupRelation === "child") {
      beginQuickNodeCreate({
        id: draft.nodeId,
        node: localProjectionRoot.value,
        relation: "child",
        createKind: shortcutCreateKind.value,
      });
    }
    if (keepSelection && !nodeRename.value.nodeId) focusTreeNode(draft.nodeId);
    return;
  }
  if (draft.timelineCategory) {
    const nodeId = draft.nodeId;
    const keepSelection = intent.reason !== "blur";
    resetNodeRename();
    const anchor = findTreeBranch(treeRoot.value, nodeId);
    if (intent.followupRelation && anchor) {
      beginTimelineQuickNodeCreate(anchor, shortcutCreateKind.value, intent.followupRelation);
    }
    if (keepSelection && !nodeRename.value.nodeId) focusTreeNode(nodeId);
    return;
  }
  const canonicalNodeId = draft.kind === "task"
    ? treeNodeId("task", treeEntityId || parseTreeNodeId(draft.nodeId).id)
    : treeNodeId("category", treeEntityId || entityId);
  const nodeId = findTimelineDisplayNode(canonicalNodeId,
    draft.nodeId.match(/:horizon-(all|short|long)$/)?.[1],
    draft.nodeId.match(/:external-assignee-(mine|unassigned|outgoing)$/)?.[1])?.id || canonicalNodeId;
  const keepSelection = intent.reason !== "blur";
  if (keepSelection) {
    selectedFixedRootId.value = "";
    selectedTaskId.value = draft.kind === "task" ? entityId : "";
    selectedTaskNodeId.value = draft.kind === "task"
      ? (treeEntityId || parseTreeNodeId(nodeId).id)
      : "";
    selectedCategoryId.value = draft.kind === "category" ? entityId : "";
  }
  resetNodeRename();

  if (!intent.followupRelation) {
    if (keepSelection) focusTreeNode(nodeId);
    return;
  }

  beginQuickNodeCreate({
    id: nodeId,
    relation: intent.followupRelation,
    createKind: shortcutCreateKind.value,
  });
  if (!nodeRename.value.nodeId) focusTreeNode(nodeId);
}

function quickTaskCreatePayload(content, placement, createContext, assignmentUpdate = null) {
  const parent = placement.parent;
  const parentId = parent?.kind === "task" ? parent.nodeId : "";
  const categoryId = parent?.kind === "category" ? parent.id : (parent?.categoryId || "");
  const assigneeUserId = assignmentUpdate
    ? assignmentUpdate.assigneeUserId || ""
    : defaultTaskAssigneeUserId(placement.namespace);
  const recipients = assignmentUpdate?.recipients || createContext.recipients || [];
  const payload = {
    content,
    planningHorizon: "short",
    taskLabels: [],
    assigneeUserIds: assigneeUserId ? [assigneeUserId] : [],
    assigneeUserId: assigneeUserId || null,
    ...(assignmentUpdate?.assigneeDepartmentId ? { assigneeDepartmentId: assignmentUpdate.assigneeDepartmentId } : {}),
    parentNodeId: parentId || null,
    parentId: parentId || null,
    tagId: null,
    originScope: createContext.originScope,
    originDepartmentId: createContext.originScope === "department"
      ? createContext.originDepartmentId || null
      : null,
    treeScope: placement.namespace.treeScope,
    treeDepartmentId: placement.namespace.treeScope === "department"
      ? placement.namespace.treeDepartmentId || null
      : null,
    treeUserId: placement.namespace.treeScope === "person"
      ? placement.namespace.treeUserId || null
      : null,
    treeViewId: placement.namespace.treeViewId || null,
    projectionRootId: placement.namespace.projectionRootId,
    recipients: recipients.map((recipient) => ({
      type: recipient.type,
      id: recipient.id,
    })),
  };
  if (!parentId) payload.categoryId = categoryId || null;
  return payload;
}


async function createQuickNodeWithDirectoryRetry(draft, isCurrent, payload) {
  const previousWorkspace = workspace.value;
  const requestContext = sessionContextKey(props.session);
  const projectionKey = workspaceProjectionRequest().key;
  let expectedLoadSequence = workspaceLoadSequence;
  const shouldRetry = () => !disposed
    && props.sessionReady
    && isCurrent()
    && requestContext === sessionContextKey(props.session)
    && projectionKey === workspaceProjectionRequest().key
    && expectedLoadSequence === workspaceLoadSequence;
  const write = (context) => draft.kind === "category" && !workspace.value.unifiedNodes
    ? taskApi.createCategory(payload, context)
    : taskApi.createTask(payload, context);
  return createNodeWithDirectoryRetry(write, currentWriteContext(), {
    shouldRetry,
    refreshContext: async () => {
      let validationError;
      expectedLoadSequence = workspaceLoadSequence + 1;
      const refreshed = await loadWorkspace({
        silent: true,
        beforeApply: (nextWorkspace) => {
          if (!shouldRetry()) return false;
          const createContext = draft.createContext || {};
          try {
            assertQuickCreatePlacement(previousWorkspace, nextWorkspace, {
              createKind: draft.kind,
              anchorKind: createContext.anchorKind || draft.kind,
              anchorId: createContext.anchorEntityId,
              payload,
            });
            return true;
          } catch (reason) {
            validationError = reason;
            return false;
          }
        },
      });
      if (!refreshed) {
        throw validationError || new Error(errorMessage.value || "新增位置重新核对失败，已保留输入，请重试");
      }
      return currentWriteContext();
    },
  });
}

function beginQueuedQuickNodeCreate(anchor, relation = "sibling", kind = shortcutCreateKind.value) {
  const nodeId = `${QUICK_CREATE_NODE_PREFIX}:${kind}:${++quickCreateNodeSequence}`;
  const anchorNodeId = savedQuickCreateIds.value.get(anchor.nodeId) || anchor.nodeId;
  nodeRenameSequence += 1;
  nodeRename.value = {
    ...blankNodeRename(), mode: "create", kind, nodeId, value: "",
    createContext: { ...anchor.createContext, relation, anchorNodeId,
      queuedAnchorId: anchor.nodeId },
  };
  if (relation === "child") {
    const expanded = new Set(collapsedTaskIds.value);
    expanded.delete(anchorNodeId);
    collapsedTaskIds.value = expanded;
  }
}

function resolvedQuickCreateContext(draft) {
  const context = draft.createContext;
  if (!context.queuedAnchorId) return context;
  const anchorNodeId = savedQuickCreateIds.value.get(context.queuedAnchorId);
  const target = anchorNodeId && findTreeBranch(treeRoot.value, anchorNodeId);
  if (!target) throw new Error("上级或相邻节点尚未保存，后续输入已保留");
  if (context.todoTimeline) {
    return timelineQuickCreateContext(target, context.relation, anchorNodeId, context.namespace);
  }
  const anchorKind = parseTreeNodeId(anchorNodeId).kind;
  const anchorEntityId = parseTreeNodeId(anchorNodeId).id;
  return { ...context, queuedAnchorId: "", anchorNodeId, anchorKind, anchorEntityId,
    recipients: quickTaskRecipients(target) };
}

function queuedQuickCreatePayload(draft, context) {
  if (context.todoTimeline) {
    if (draft.kind === "category") return {
      effectiveDate: context.timelineDate, ...timelineRevision(context.timelineDate),
      parentId: context.todoParentCategoryId || null,
      parentTaskId: context.todoParentTaskId || null,
      parentOther: context.todoParentOther === true,
      afterCategoryId: context.todoAfterCategoryId || null,
      afterNode: context.todoAfterNode,
    };
    const assigneeUserId = draft.assignmentUpdate
      ? draft.assignmentUpdate.assigneeUserId || "" : currentUserId.value;
    return {
      content: draft.value, assigneeUserIds: assigneeUserId ? [assigneeUserId] : [],
      planningHorizon: "short",
      taskLabels: [],
      assigneeUserId: assigneeUserId || null, parentNodeId: null, parentId: null, categoryId: null, tagId: null,
      originScope: "person", treeScope: "person", treeDepartmentId: null,
      treeUserId: currentUserId.value || null, treeViewId: null,
      projectionRootId: projectionRootIdForScope("person"),
      recipients: (draft.assignmentUpdate?.recipients || context.recipients || []).map(({ type, id }) => ({ type, id })),
      startDate: context.timelineDate, estimatedCompletionDate: null,
      todoTimelineCategoryId: context.todoCategoryId || null,
      todoTimelineParentTaskId: context.todoParentTaskId || null,
      todoTimelineParentDay: context.todoParentDay === true,
      todoTimelineParentOther: context.todoParentOther === true,
      todoTimelineRevision: timelineRevision(context.timelineDate),
      todoTimelineAfterNode: context.todoAfterNode, todoTimelineDate: context.timelineDate,
    };
  }
  const target = quickCreateAnchorTarget(context.anchorKind, context.anchorEntityId);
  const placement = quickCreatePlacement(draft.kind, context.anchorKind, target, context.relation);
  if (!placement) throw new Error(quickCreateUnavailableMessage(draft.kind, context.relation, context.anchorKind));
  const namespace = quickCreateWriteNamespace(placement.namespace, context.namespace);
  const relative = context.relation === "sibling" ? {
    placement: "after", targetType: context.anchorKind, targetId: context.anchorEntityId,
    targetNodeId: context.anchorKind === "task" ? context.anchorEntityId : null,
  } : {};
  if (draft.kind === "category") return {
    name: draft.value,
    ...(workspace.value.unifiedNodes ? { content: draft.value, displayType: "label", originScope: "person" } : {}),
    parentId: placement.parentId || null, parentNodeId: placement.parentNodeId || null,
    treeScope: namespace.treeScope,
    treeDepartmentId: namespace.treeScope === "department" ? namespace.treeDepartmentId || null : null,
    treeUserId: namespace.treeScope === "person" ? namespace.treeUserId || null : null,
    treeViewId: namespace.treeViewId || null, projectionRootId: namespace.projectionRootId, ...relative,
  };
  const origin = defaultTaskOrigin(namespace);
  return { ...quickTaskCreatePayload(draft.value, { ...placement, namespace },
    { ...context, ...origin }, draft.assignmentUpdate), ...relative };
}

function discardQuickCreate(job) {
  pendingQuickCreates.value = pendingQuickCreates.value.filter((draft) => draft.nodeId !== job.nodeId);
  if (nodeRename.value.createContext?.queuedAnchorId === job.nodeId) resetNodeRename();
  if (selectedFixedRootId.value === job.nodeId) selectedFixedRootId.value = "";
  if (job.response || job.uncertain) void nextTick(() => {
    if (!disposed) return loadWorkspace({ silent: true });
  });
}

async function persistQueuedQuickCreate(job, { context, retry, isCurrent }) {
  const active = () => isCurrent() && !disposed && props.sessionReady
    && job.sessionKey === sessionContextKey(props.session)
    && job.projectionKey === workspaceProjectionRequest().key;
  if (!active()) throw new Error("新增位置已切换，输入已保留，请返回原视图后重试");
  job.error = "";
  mergeResponseContext(context);
  if (job.uncertain) throw new Error("网络中断，无法确认这项新增是否已保存；请核对后放弃本轮未确认输入，避免重复新增");
  if (!job.response) {
    if (retry && !job.documentRequest) {
      const previousWorkspace = workspace.value;
      const refreshed = await loadWorkspace({ silent: true,
        beforeApply: (nextWorkspace) => {
          if (!active()) return false;
          if (job.lastContext && !job.lastContext.todoTimeline) assertQuickCreatePlacement(
            previousWorkspace, nextWorkspace, {
              createKind: job.kind, anchorKind: job.lastContext.anchorKind,
              anchorId: job.lastContext.anchorEntityId, payload: job.lastPayload,
            });
          return true;
        } });
      if (!active()) return;
      if (!refreshed) throw new Error(errorMessage.value || "新增位置核对失败，输入已保留");
    }
    const createContext = job.documentRequest ? job.lastContext : resolvedQuickCreateContext(job);
    const payload = job.documentRequest ? job.lastPayload : queuedQuickCreatePayload(job, createContext);
    job.lastContext = createContext;
    job.lastPayload = payload;
    try {
      if (workspace.value.documentStorageVersion) {
        if (!job.documentRequest) {
          job.documentMethod = createContext.todoTimeline && job.kind === "category" ? "createTodoCategory"
            : job.kind === "category" && !workspace.value.unifiedNodes ? "createCategory" : "createTask";
          job.documentArgs = job.documentMethod === "createTodoCategory" ? [job.value, payload] : [payload, currentWriteContext()];
          const request = mapCommandRequest(job.documentMethod, job.documentArgs, workspace.value);
          job.documentRequest = JSON.parse(JSON.stringify({ ...request.payload, operationId: crypto.randomUUID() }));
        }
        const result = await baseTaskApi.runMapCommand(job.documentRequest);
        if (!active()) return;
        job.response = adaptMapResponse(result, job.documentMethod, job.documentArgs);
      } else job.response = createContext.todoTimeline
        ? job.kind === "category"
          ? await taskApi.createTodoCategory(job.value, payload)
          : await taskApi.createTask(payload, currentWriteContext())
        : await createQuickNodeWithDirectoryRetry({ ...job, createContext }, active, payload);
    } catch (reason) {
      // A lost POST response is not proof that the transaction failed. Never
      // retry an uncertain creation by title: identical titles are legitimate.
      if (!job.documentRequest && (!Number(reason?.status) || Number(reason.status) >= 500)) job.uncertain = true;
      throw reason;
    }
    if (!active()) return;
  }
  const response = job.response;
  mergeResponseContext(response);
  const createdId = String(responseItem(response)?.id || "");
  if (!createdId) throw new Error("新增已返回，但缺少节点编号；请核对保存结果，输入仍保留");
  const hadKeyboardFocus = document.activeElement?.closest?.('[data-node-id]')?.dataset.nodeId === job.nodeId;
  if (job.kind === "task" || (!job.lastContext.todoTimeline && workspace.value.unifiedNodes)) {
    upsertTaskProjection(responseItem(response));
  }
  // Keep submitted previews and the live editor while the authoritative
  // tree is reconciled. A retry after this point only repeats the read.
  const refreshed = applyDocumentResponse(response) || await loadWorkspace({ silent: true });
  if (!active()) return;
  if (!refreshed) throw new Error("节点已创建，但画布同步失败；重试会重新同步，不会重复创建");
  const createContext = job.lastContext;
  let createdNodeId;
  if (createContext.todoTimeline) {
    createdNodeId = job.kind === "category"
      ? `todo-timeline:category:${createContext.timelineMonthKey}:${createContext.timelineDate}:${createdId}`
      : `task:todo-timeline:${createContext.timelineMonthKey}:${createContext.timelineDate}:${createdId}`;
    if (response.documentPositionId && job.kind === "task") {
      const locate = node => node?.timelineNodeId === response.documentPositionId ? node
        : (node?.children || []).map(locate).find(Boolean);
      createdNodeId = locate(treeRoot.value)?.id || createdNodeId;
    }
  } else {
    const serverNodeId = String(responseEnvelope(response).node?.id || "");
    createdNodeId = workspace.value.unifiedNodes || job.kind === "task"
      ? treeNodeId("task", serverNodeId || (workspace.value.nodes || []).find((node) => node.taskId === createdId)?.id || createdId)
      : treeNodeId("category", createdId);
  }
  const createdNode = findTimelineDisplayNode(createdNodeId, createContext.timelineTaskHorizon,
    createContext.timelineAssigneeBranch);
  if (!createdNode) {
    throw new Error("节点已创建，但暂未定位到新位置；输入已保留，请重试同步");
  }
  createdNodeId = createdNode.id;
  if (createContext.timelineAssigneeBranch
    && createdNode.timelineAssigneeBranch !== createContext.timelineAssigneeBranch
    && nodeRename.value.createContext?.queuedAnchorId === job.nodeId) {
    // A label added under a carried parent may only belong to another group.
    // Remount the continuing editor there so moving its DOM does not trigger
    // blur-to-cancel (or an unintended blur-to-save while the user is typing).
    nodeRename.value = { ...nodeRename.value,
      nodeId: `${QUICK_CREATE_NODE_PREFIX}:${nodeRename.value.kind}:${++quickCreateNodeSequence}` };
  }
  savedQuickCreateIds.value.set(job.nodeId, createdNodeId);
  const expanded = new Set(collapsedTaskIds.value);
  if (createContext.relation === "child") {
    expanded.delete(createContext.anchorNodeId);
  }
  if (!expanded.has(job.nodeId)) expanded.delete(createdNodeId);
  expanded.delete(job.nodeId);
  collapsedTaskIds.value = expanded;
  pendingQuickCreates.value = pendingQuickCreates.value.filter((draft) => draft.nodeId !== job.nodeId);
  if (selectedFixedRootId.value === job.nodeId) {
    selectTreeNode(createdNodeId, findTreeBranch(treeRoot.value, createdNodeId));
  }
  if (hadKeyboardFocus && !nodeRename.value.nodeId) {
    void mindMapCanvasRef.value?.focusNodeControl?.(createdNodeId);
  }
  return responseEnvelope(response);
}

function saveQuickNodeCreate(options = {}) {
  const draft = nodeRename.value;
  if (draft.mode !== "create" || !draft.nodeId || draft.saving) return;
  if (mutationBlockedByUndo({ allowTaskQueue: true })) return;
  const intent = nodeRenameSaveIntent(options);
  const value = draft.kind === "task" ? normalizeTaskTitle(draft.value).trim() : String(draft.value || "").trim();
  if (!value && draft.kind !== "category") {
    if (intent.reason === "blur") resetNodeRename();
    else setInlineNodeRenameError(draft.kind === "task" ? "请填写任务标题" : "请填写标签名称",
      { selectAll: Boolean(intent.followupRelation) });
    return;
  }
  const createContext = draft.createContext || {};
  const assignmentUpdate = draft.kind === "task" && draft.assignmentValue
    ? prepareInlineTaskAssignment({ ...createContext.namespace, originScope: createContext.originScope, recipients: createContext.recipients },
      draft.assignmentValue, { includeRecipients: true })
    : null;
  if (assignmentUpdate?.error) {
    if (draft.mentionOriginalValue) draft.value = draft.mentionOriginalValue;
    draft.assignmentValue = "";
    draft.mentionOriginalValue = "";
    setInlineNodeRenameError(assignmentUpdate.error, { selectAll: true });
    return;
  }
  if (!createContext.queuedAnchorId) {
    try { queuedQuickCreatePayload({ ...draft, value, assignmentUpdate }, createContext); }
    catch (reason) { setInlineNodeRenameError(reason.message); return; }
  }
  if (saveLocalTextCreate(draft, value, intent)) return;
  pendingQuickCreates.value.push({
    ...JSON.parse(JSON.stringify(draft)), value, assignmentUpdate, queued: true, saving: false, error: "",
    sessionKey: sessionContextKey(props.session), projectionKey: workspaceProjectionRequest().key,
  });
  const job = pendingQuickCreates.value.at(-1);
  resetNodeRename();
  selectedFixedRootId.value = job.nodeId;
  if (intent.followupRelation) beginQueuedQuickNodeCreate(job, intent.followupRelation);
  else if (intent.reason !== "blur") focusTreeNode(job.nodeId);
  taskSaveQueue.enqueueOperation({
    run: (options) => persistQueuedQuickCreate(job, options),
    maxRetries: workspace.value.documentStorageVersion ? 3 : 0,
    shouldRetry: retryableTreeError,
    onError: (error) => { job.error = error; },
    onDiscard: () => discardQuickCreate(job),
  });
}

async function saveInlineNodeRename(options = {}) {
  if (options.reason === "blur" && props.detailSuspended) return;
  const draft = nodeRename.value;
  if (draft.manualArchive) { saveArchiveLabel(options); return; }
  if (inlineMetaEditor.value.open || inlineMetaEditor.value.saving) return;
  if (mutationBlockedByUndo({ allowTaskQueue: workspace.value.taskMapLocalEdits || draft.mode === "create" || (draft.kind === "task" && !draft.timelineCategory) })) return;
  if (draft.mode === "create") {
    await saveQuickNodeCreate(options);
    return;
  }
  if (!draft.kind || !draft.entityId || draft.saving) return;

  const intent = nodeRenameSaveIntent(options);
  if (draft.kind === "view-root" && intent.followupRelation === "sibling") intent.followupRelation = "";
  const value = draft.kind === "task"
    ? normalizeTaskTitle(draft.value).trim()
    : String(draft.value || "").trim();
  if (!value && !draft.allowEmpty) {
    if (intent.reason === "blur") resetNodeRename();
    else {
      setInlineNodeRenameError(
        draft.kind === "task" ? "请填写任务标题" : "请填写标签名称",
        { selectAll: Boolean(intent.followupRelation) },
      );
    }
    return;
  }

  const target = inlineRenameTarget(draft.kind, draft.entityId, draft.nodeId);
  const visualNode = visualNodeByEntity.value.get(draft.nodeId)
    || visualNodeByEntity.value.get(`${draft.kind}:${draft.entityId}`);
  if (!canInlineRename(draft.kind, target, visualNode)) {
    setInlineNodeRenameError(
      `当前${draft.kind === "task" ? "任务已不存在或编辑权限已变化" : "标签已不存在或当前视图已不允许编辑"}，请刷新后重试`,
      { selectAll: Boolean(intent.followupRelation) },
    );
    return;
  }

  if (value === draft.originalValue) {
    finishInlineNodeRename(draft, draft.entityId, intent);
    return;
  }

  const localText = localDocumentPosition(visualNode);
  if (localText?.row.type === "text" && localText.map.nodeCapabilities?.[localText.row.id]?.canEditText === true) {
    if (localText.row.text !== draft.originalValue && localText.row.text !== value) {
      setInlineNodeRenameError("这段文字已在其他位置修改，当前输入已保留，请核对后重新编辑");
      return;
    }
    try {
      mapLocalEdits.enqueue(localText.map, { action: "rename-text", id: localText.row.id, text: value }, currentWriteContext());
      finishInlineNodeRename(draft, draft.entityId, intent);
    } catch (reason) { setInlineNodeRenameError(reason.message); }
    return;
  }

  if (draft.kind === "task" && !draft.timelineCategory) {
    enqueueTaskEdit(target, { content: value }, { baseline: draft.baseline });
    finishInlineNodeRename(draft, draft.entityId, intent);
    return;
  }

  const sequence = ++nodeRenameSequence;
  const requestContext = sessionContextKey(props.session);
  draft.value = value;
  draft.saving = true;
  draft.error = "";
  try {
    const response = draft.kind === "view-root"
      ? await taskApi.updateView(draft.entityId, { rootName: value })
      : draft.timelineCategory
      ? await taskApi.updateTodoCategory(draft.entityId, { name: value, effectiveDate: draft.timelineDate,
        taskVersion: tasksById.value.get(visualNode?.timelineContentTaskId)?.version, ...timelineRevision(draft.timelineDate) })
      : draft.kind === "task"
      ? await updateTaskWithDirectoryRetry(draft.entityId, { content: value }, currentWriteContext(target), {
        shouldRetry: () => !disposed && sequence === nodeRenameSequence
          && nodeRename.value === draft && requestContext === sessionContextKey(props.session),
      })
      : await updateCategoryWithDirectoryRetry(draft.entityId, { name: value }, currentWriteContext(), {
        shouldRetry: () => !disposed && sequence === nodeRenameSequence
          && nodeRename.value === draft && requestContext === sessionContextKey(props.session),
        isUnchanged: (category) => String(category.name || "") === draft.originalValue,
      });
    if (disposed || sequence !== nodeRenameSequence) return;

    if (draft.kind === "view-root") {
      const updatedView = response.item;
      if (updatedView?.viewId !== draft.entityId || updatedView?.id !== activeView.value) {
        throw new Error("根标签已保存，但视图信息未同步，请刷新后继续");
      }
      userViews.value = userViews.value.map((view) => view.id === updatedView.id ? updatedView : view);
      mergeResponseContext(response);
    } else if (draft.timelineCategory) {
      const updatedCategory = responseItem(response);
      if (!updatedCategory || String(updatedCategory.id || "") !== draft.entityId) {
        throw new Error("标签已保存，但时间图信息未同步，请刷新后继续");
      }
      applyTimelineResponse(response);
    } else {
      if (draft.kind === "task") upsertTaskProjection(responseItem(response));
      else upsertCategoryProjection(responseItem(response));
      mergeResponseContext(response);
    }
    finishInlineNodeRename(draft, draft.entityId, intent);
  } catch (reason) {
    if (disposed || sequence !== nodeRenameSequence) return;
    setInlineNodeRenameError(
      reason?.message || `${draft.kind === "task" ? "任务标题" : "标签名称"}保存失败，请重试`,
      { selectAll: Boolean(intent.followupRelation) },
    );
  }
}

function beginCategoryCreate(parentId = "", namespaceTarget = null) {
  if (mutationBlockedByUndo()) return;
  const normalizedParentId = typeof parentId === "string" ? parentId : "";
  const parent = normalizedParentId
    ? allCategories.value.find((category) => category.id === normalizedParentId)
    : null;
  if (parent && parent.canManage !== true) {
    showNotice("当前视图不允许在此标签下新增子标签");
    return;
  }
  const namespace = treeNamespace(
    parent ? treeAwareEntity(parent, "category") : namespaceTarget || localProjectionRoot.value,
  );
  const root = writableRootForNamespace(namespace);
  if (!parent && root?.canCreateCategory !== true) {
    showNotice("当前视图不允许在根节点下新增标签");
    return;
  }
  if (!namespace.treeScope || !root) {
    showNotice("当前标签树归属无效，请刷新后重试");
    return;
  }
  resetNodeRename();
  closeNodeDetail();
  closeNodeContextMenu();
  categoryDraft.value = {
    ...blankCategoryDraft(),
    parentId: parent?.id || "",
    ...namespace,
  };
  categoryEditorOpen.value = true;
}

function closeCategoryEditor() {
  resetCategoryEditor();
}

async function saveCategory() {
  if (mutationBlockedByUndo()) return;
  const name = categoryDraft.value.name.trim();
  if (!name && !workspace.value.documentStorageVersion) {
    showNotice("请填写标签名称");
    return;
  }
  const current = categoryDraft.value.id
    ? allCategories.value.find((category) => category.id === categoryDraft.value.id)
    : null;
  const editTarget = categoryDraft.value.id ? nodeDetailEditTarget.value : null;
  if (categoryDraft.value.id && (
    editTarget?.kind !== "category"
    || editTarget.id !== categoryDraft.value.id
    || !current
    || current.canManage !== true
  )) {
    closeNodeDetail();
    showNotice("当前标签已不存在或当前视图已不允许编辑，请重新打开详情");
    return;
  }
  const parent = categoryDraft.value.parentId
    ? allCategories.value.find((category) => category.id === categoryDraft.value.parentId)
    : null;
  const baselineCategory = editTarget?.baseline || current;
  const parentChanged = !baselineCategory || categoryDraft.value.parentId !== (baselineCategory.parentId || "");
  if (parent && !sameProjectedTree(parent, "category", categoryDraft.value, "category")) {
    showNotice("标签不能移动到其他固定根");
    return;
  }
  if (categoryDraft.value.parentId && parentChanged && (!parent || parent.canManage !== true)) {
    showNotice("当前视图不允许移动到目标标签");
    return;
  }
  const draftRoot = writableRootForNamespace(categoryDraft.value);
  if (current && parentChanged && !parent && (
    draftRoot?.canAcceptDrop !== true || draftRoot?.canCreateCategory !== true
  )) {
    showNotice("当前固定根不允许接收标签");
    return;
  }
  if (!current && !parent && draftRoot?.canCreateCategory !== true) {
    showNotice("当前视图不允许在根节点下新增标签");
    return;
  }

  saving.value = true;
  try {
    let categoryId = categoryDraft.value.id;
    const isCreate = !categoryId;
    let refreshSucceeded = true;
    let response;
    if (categoryId) {
      const undoTicket = parentChanged ? createUndoRegistrationTicket() : null;
      const updatePayload = { name };
      if (parentChanged) updatePayload.parentId = categoryDraft.value.parentId || null;
      const categorySnapshot = nodeDetailEditSnapshot.value;
      const editSessionKey = sessionContextKey(props.session);
      response = await updateCategoryWithDirectoryRetry(categoryId, updatePayload, {
        ...editTarget.writeContext,
        ...currentWriteContext(),
      }, {
        shouldRetry: () => !disposed && nodeDetailOpen.value && nodeDetailEditing.value
          && nodeDetailEditTarget.value === editTarget
          && categoryDraft.value.id === categoryId
          && sessionContextKey(props.session) === editSessionKey,
        isUnchanged: (category) => categoryDetailEditFingerprint(normalizeCategory(category)) === categorySnapshot,
      });
      const item = upsertCategoryProjection(responseItem(response));
      if (item) {
        mergeResponseContext(response);
        if (undoTicket) registerUndoFromResponse(response, "移动标签", undoTicket);
      }
    } else {
      response = await taskApi.createCategory({
        name,
        parentId: categoryDraft.value.parentId || null,
        treeScope: categoryDraft.value.treeScope,
        treeDepartmentId: categoryDraft.value.treeScope === "department"
          ? categoryDraft.value.treeDepartmentId || null
          : null,
        treeUserId: categoryDraft.value.treeScope === "person"
          ? categoryDraft.value.treeUserId || null
          : null,
        treeViewId: categoryDraft.value.treeViewId || null,
        projectionRootId: categoryDraft.value.projectionRootId,
      }, currentWriteContext());
      const created = upsertCategoryProjection(responseItem(response));
      categoryId = created?.id || "";
      if (created) mergeResponseContext(response);
    }
    refreshSucceeded = await loadWorkspace({ silent: true });
    if (refreshSucceeded) {
      selectedTaskId.value = "";
      selectedTaskNodeId.value = "";
      selectedCategoryId.value = categoryId || "";
    }
    nodeDetailEditing.value = false;
    nodeDetailEditKind.value = "";
    nodeDetailEditSnapshot.value = "";
    nodeDetailEditTarget.value = blankNodeDetailEditTarget();
    closeCategoryEditor();
    const successMessage = isCreate ? "标签已创建" : "标签设置已保存";
    if (!refreshSucceeded) {
      if (!isCreate) closeNodeDetail();
      showNotice(`${successMessage}，但工作区刷新失败，请点击重试`, "warning");
    } else {
      if (!isCreate && nodeDetailOpen.value) focusNodeDetailEditAction("category");
    }
  } catch (reason) {
    reportError(reason, "标签保存失败");
  } finally {
    saving.value = false;
  }
}

function removeCategory(category = selectedCategory.value) {
  if (mutationBlockedByUndo()) return;
  if (!category || category.canManage !== true) return;
  pendingDelete.value = { type: "category", target: category };
}

function removeTodoTimelineCategory(category) {
  const categoryId = String(category?.timelineCategoryId || category?.id || "").trim();
  if (!categoryId || category?.timelineUncategorized || category?.timelineIncomingGroup) return;
  pendingDelete.value = {
    type: "todo-category",
    target: {
      id: categoryId,
      timelineDate: category.timelineDate,
      name: String(category?.title || category?.name || "未命名标签"),
    },
  };
}

async function deleteTodoTimelineCategory(category) {
  const categoryId = String(category?.id || "").trim();
  if (!categoryId) return;
  const context = deletionContext();
  const undoTicket = createUndoRegistrationTicket();
  saving.value = true;
  try {
    const response = await taskApi.deleteTodoCategory(categoryId, category.timelineDate, timelineRevision(category.timelineDate));
    if (!deletionContextIsCurrent(context)) return;
    const removedIds = new Set((response.removedIds || [categoryId]).map(String));
    applyTimelineResponse(response);
    registerUndoFromResponse(response, "删除标签", undoTicket);
    if (
      nodeRename.value.mode === "rename"
      && nodeRename.value.timelineCategory
      && removedIds.has(nodeRename.value.entityId)
    ) resetNodeRename();
    showNotice("标签已删除，原标签任务已保留在当天日志或他人交办我的", "success");
  } catch (reason) {
    await reportDeletionError(reason, "时间图标签删除失败", context);
  } finally {
    saving.value = false;
  }
}

async function deleteCategory(category) {
  if (mutationBlockedByUndo()) return;
  if (!category || category.canManage !== true) return;
  const undoTicket = createUndoRegistrationTicket();
  const context = deletionContext();
  saving.value = true;
  try {
    const response = await taskApi.deleteCategory(category.id, currentWriteContext());
    if (!deletionContextIsCurrent(context)) return;
    mergeResponseContext(response);
    registerUndoFromResponse(response, "删除标签", undoTicket);
    if (nodeClipboard.value.kind === "category" && nodeClipboard.value.entityId === category.id) {
      resetNodeClipboard();
    }
    if (selectedCategoryId.value === category.id) {
      closeNodeDetail();
      selectedCategoryId.value = "";
    }
    if (categoryDraft.value.id === category.id) closeCategoryEditor();
    await loadWorkspace({ silent: true });
    showNotice("标签已删除", "success");
  } catch (reason) {
    await reportDeletionError(reason, "标签删除失败", context);
  } finally {
    saving.value = false;
  }
}

const deleteDialogTitle = computed(() => ({
  "delete-selection": "删除/移除全部选中节点",
  task: "删除任务",
  "task-node": "从此处移除",
  "node-selection": "移除选中节点",
  "timeline-nodes": "从此处移除",
  "timeline-labels": "删除标签",
  "label-selection": "删除标签",
  category: "删除标签",
  "todo-category": "删除时间图标签",
}[pendingDelete.value.type] || "确认删除"));

const deleteDialogMessage = computed(() => {
  const { type, target } = pendingDelete.value;
  if (type === "archive") return target.archiveTrashed
    ? "彻底删除这条归档内容及其下级？仅删除归档记录，不删除任务本体。"
    : "将这条归档内容及其下级移入回收站？之后可以恢复，任务本体和原位置不变。";
  if (type === "delete-selection") {
    const labels = target.filter((node) => node.kind !== "task" || isLabelNode(node));
    const tasks = target.filter((node) => node.kind === "task" && !isLabelNode(node));
    const originals = [...new Map(tasks.filter((node) => node.isReference !== true)
      .map((node) => [String(node.taskId || node.entityId), node])).values()];
    const originalIds = new Set(originals.map(node => String(node.taskId || node.entityId)));
    const references = tasks.filter((node) => node.isReference === true
      && !originalIds.has(String(node.taskId || node.entityId)));
    return `确认处理全部 ${target.length} 个选中节点？` + [
      labels.length ? `删除 ${labels.length} 个标签` : "",
      originals.length ? `删除 ${originals.length} 个任务本体，其全部引用原位转为独立文本并保留下级` : "",
      references.length ? `移除 ${references.length} 个其他选中引用，任务本体保留` : "",
    ].filter(Boolean).join("；") + "。未选中的下级会提升到最近保留的父级，不会跟随父节点一起删除。";
  }
  if (["timeline-labels", "label-selection"].includes(type)) return `确认删除选中的 ${target.length} 个标签？未选中的下级提升到原父级，任务内容保留。${type === "timeline-labels" ? "仅影响所选日期。" : ""}`;
  if (type === "node-selection") return `确认从当前位置移除选中的 ${target.length} 个节点？未选中的下级会提升到最近保留的父级，任务内容和其他引用位置保留，可撤销本次整体操作。`;
  if (type === "timeline-nodes") return `确认移除这 ${target.length} 个位置？下级节点提升到原父级，任务内容和其他位置保留。仅影响所选日期。`;
  if (type === "task") {
    const taskId = String(target?.taskId || target?.id || "");
    const requestedPositionCount = target?.positionCount ?? target?.locationCount;
    const positionCount = requestedPositionCount === undefined || requestedPositionCount === null
      ? (workspace.value.nodes || []).filter((node) => node.taskId === taskId).length
      : Math.max(0, Number(requestedPositionCount) || 0);
    return `确认删除“${target?.content || "未命名任务"}”的本体？涉及 ${positionCount} 个位置，全部引用原位转为独立文本并保留下级；本体下级提升到原父级。`;
  }
  if (type === "task-node") return `确认从当前位置移除“${target?.content || "未命名任务"}”？子节点会提升到当前父级，任务内容仍保留在任务合集。`;
  if (type === "category") return `确认删除标签“${target?.name || "未命名标签"}”？仅没有子标签和任务的标签可以删除。`;
  if (type === "todo-category") return `确认删除时间图标签“${target?.name || "未命名标签"}”及其子标签？任务会保留在日志或“他人交办我的”。仅影响所选日期。`;
  return "确认删除当前内容？";
});

function cancelDelete() {
  pendingDelete.value = { type: "", target: null };
}

function deletionContext() {
  return { session: sessionContextKey(props.session), projection: activeProjectionKey(),
    department: departmentViewId.value, generation: nodeMoveContextVersion };
}

function deletionContextIsCurrent(context) {
  return !disposed && props.sessionReady && context
    && context.session === sessionContextKey(props.session)
    && context.projection === activeProjectionKey()
    && context.department === departmentViewId.value
    && context.generation === nodeMoveContextVersion;
}

function deletionRefreshHasDraft() {
  return nodeDetailEditDirty.value || Boolean(nodeRename.value.mode) || selectionActionDirty.value
    || taskSavesPending.value || editorOpen.value || categoryEditorOpen.value;
}

async function reportDeletionError(reason, fallback, context) {
  if (!deletionContextIsCurrent(context)) return;
  // Only explicit version/identity/permission failures trigger reconciliation.
  // A business 409 such as CATEGORY_CONFLICT keeps its actionable message.
  const conflicts = new Set(["REVISION_CONFLICT", "ORG_REVISION_CONFLICT", "TASK_VERSION_CONFLICT",
    "TASK_NODE_VERSION_CONFLICT", "BATCH_SOURCE_TREE_CONFLICT", "NODE_REMOVAL_CONFLICT",
    "TODO_TIMELINE_CONFLICT",
    "TASK_NODE_NOT_FOUND", "TASK_NOT_FOUND", "TASK_NODE_REMOVE_FORBIDDEN", "TASK_DELETE_FORBIDDEN"]);
  if (!conflicts.has(reason?.code) && !isMapContextError(reason)) { reportError(reason, fallback); return; }
  cancelDelete();
  closeNodeContextMenu();
  if (deletionRefreshHasDraft()) {
    showNotice("相关数据已变化，本次未删除。请先保存或取消当前编辑，再刷新核对", "warning");
    return;
  }
  const refreshed = await refreshTaskSurfaces({
    beforeApply: () => deletionContextIsCurrent(context) && !deletionRefreshHasDraft() });
  if (!deletionContextIsCurrent(context)) return;
  if (refreshed) {
    selectedTreeNodeIds.value = selectedTreeNodeIds.value.filter((id) => findTreeBranch(treeRoot.value, id));
    showNotice("相关数据已更新，本次未删除。请核对后重新操作", "warning");
  } else {
    showNotice("本次未删除，最新数据刷新失败或当前仍有未保存编辑，请处理后手动刷新", "warning");
  }
}

watch(pendingDelete, async (pending) => {
  deletionPreparing.value = false;
  if (!pending.type) return;
  pending.context = deletionContext();
  pending.writeContext = currentWriteContext();
  if (!workspace.value.scopedNodeRemoval) return;
  if (!["task-choice", "task-node", "label-selection", "node-selection", "delete-selection"].includes(pending.type)) return;
  const targets = Array.isArray(pending.target) ? pending.target : [pending.target];
  if (!targets.length || targets.some((node) => !node?.nodeId || node.timelineProjection || node.legacyNode
    || (!isLabelNode(node) && node.isReference !== true))) return;
  deletionPreparing.value = true;
  try {
    const result = responseEnvelope(await taskApi.previewNodeRemoval(targets.map((node) => ({
      kind: "task", id: node.nodeId, nodeVersion: node.nodeVersion,
      taskId: node.taskId || node.entityId || node.id, taskVersion: node.version,
      sourceTreeKey: treeNamespaceKey(treeAwareEntity(node, "task")),
    })), currentWriteContext()));
    if (pendingDelete.value !== pending || !deletionContextIsCurrent(pending.context)) return;
    if (!result.removalToken) throw new Error("删除范围核对失败，请重新操作");
    pending.removalContext = { removalToken: result.removalToken,
      revision: result.revision, orgRevision: result.orgRevision };
  } catch (reason) {
    if (pendingDelete.value !== pending) return;
    cancelDelete();
    await reportDeletionError(reason, "删除范围核对失败，请重试", pending.context);
  } finally {
    if (pendingDelete.value === pending) deletionPreparing.value = false;
  }
}, { flush: "sync" });

async function confirmDelete() {
  if (deletionPreparing.value) return;
  const pending = pendingDelete.value;
  cancelDelete();
  if (!deletionContextIsCurrent(pending.context)) return;
  const confirmationContext = pending.removalContext || pending.writeContext;
  if (pending.type === "archive") {
    try { await manualArchive.mutate(pending.target.archiveRecordId
      ? { action: pending.target.archiveTrashed ? "purge-record" : "remove-record", recordId: pending.target.archiveRecordId }
      : { action: pending.target.archiveTrashed ? "purge-label" : "delete-label", labelId: pending.target.archiveLabelId }); }
    catch (reason) { showNotice(reason?.message || "删除归档失败，请重试"); }
    return;
  }
  if (pending.type === "task") await deleteTask(pending.target, confirmationContext);
  else if (pending.type === "delete-selection") await deleteWholeNodeSelection(pending.target, confirmationContext);
  else if (pending.type === "label-selection") await deleteNodeSelection(pending.target, confirmationContext);
  else if (pending.type === "timeline-labels") await runTimelineMutation(pending.target[0], {
    action: "delete", sources: pending.target.map(timelineNodeReference),
  });
  else if (pending.type === "node-selection") await deleteNodeSelection(pending.target, confirmationContext);
  else if (pending.type === "timeline-nodes") await runTimelineMutation(pending.target[0], {
    action: "remove", sources: pending.target.map(timelineNodeReference),
  });
  else if (pending.type === "task-node") await deleteTaskNode(pending.target, confirmationContext);
  else if (pending.type === "category") await deleteCategory(pending.target);
  else if (pending.type === "todo-category") await deleteTodoTimelineCategory(pending.target);
}

async function confirmTaskDeleteChoice(mode) {
  if (deletionPreparing.value) return;
  const pending = pendingDelete.value;
  if (pending.type !== "task-choice") return;
  cancelDelete();
  if (!deletionContextIsCurrent(pending.context)) return;
  if (mode === "node") await deleteTaskNode(pending.target, pending.removalContext || pending.writeContext);
  else if (mode === "task") await deleteTask(pending.target, pending.writeContext);
}

watch(
  () => departmentViewOptions.value.map((department) => department.id).join("|"),
  () => {
    if (!departmentDirectoryReady) return;
    if (
      activeView.value === "department"
      && authorizedExternalDepartmentId.value
      && authorizedExternalDepartmentId.value === departmentViewId.value
    ) return;
    if (departmentViewOptions.value.some((department) => department.id === departmentViewId.value)) return;
    const nextId = departmentViewOptions.value[0]?.id || "";
    selectDepartmentScope(nextId);
  },
  { immediate: true },
);

watch(
  () => props.initialDepartmentId,
  (departmentId) => selectDepartmentScope(departmentId, { notify: false }),
);

watch(
  () => [String(workspace.value.revision || ""), undoBusy.value],
  ([revision, busy]) => {
    const action = lastUndoAction.value.token ? lastUndoAction.value : lastRedoAction.value;
    if (
      action.token
      && action.revision
      && revision
      && action.revision !== revision
      && !busy
    ) clearUndoAction();
  },
);

watch(
  () => [props.sessionReady, sessionContextKey(props.session)],
  ([ready, nextContext], [wasReady, previousContext] = []) => {
    if (disposed) return;
    if (props.detailOnly) { detailDirectoryReady = false; detailDirectoryRequest = null; }
    if (!ready || !hasSessionIdentity(props.session)) {
      invalidateReads();
      resetWorkspaceForSession();
      loading.value = Boolean(!ready);
      errorMessage.value = "";
      return;
    }
    if (ready === wasReady && nextContext === previousContext) return;

    // Permissions can change without a new session ID (for example, an app
    // administrator edits the current user's rule in another tab). Rebuild
    // every derived collection before fetching the new authorized snapshot.
    invalidateReads();
    resetWorkspaceForSession();
    if (props.detailOnly) {
      detailDirectoryReady = false;
      detailDirectoryRequest = null;
      loading.value = false;
      return;
    }
    if (ready && hasSessionIdentity(props.session)) restoreNodeClipboard();
    loading.value = true;
    userViews.value = [];
    loadViewsAndWorkspace();
    if (contentTab.value === "collection") loadTaskCollection();
  },
);

onMounted(() => {
  workflowDateTimer = window.setInterval(refreshWorkflowDateIfNeeded, 60_000);
  if (props.detailOnly) {
    window.addEventListener("pointerdown", handleOutsideNodeContextMenu, true);
    window.addEventListener("resize", handleNodeContextViewportChange);
    window.addEventListener("scroll", handleNodeContextViewportChange, true);
    window.addEventListener("blur", handleNodeContextViewportChange);
    loading.value = !props.sessionReady;
    return;
  }
  poolPollTimer = window.setInterval(refreshIdleTaskPool, 30_000);
  document.addEventListener("visibilitychange", refreshIdleTaskPool);
  window.addEventListener("storage", handleNodeClipboardStorage);
  if (props.sessionReady && hasSessionIdentity(props.session)) restoreNodeClipboard();
  window.addEventListener("keydown", handleMindMapSearchShortcut, true);
  window.addEventListener("keydown", handleUndoShortcut);
  window.addEventListener("pagehide", handlePageHide);
  window.addEventListener("pointerdown", handleOutsideNodeContextMenu, true);
  window.addEventListener("pointerdown", handleOutsideViewContextMenu, true);
  window.addEventListener("pointerdown", handleOutsideInlineTaskMetaEditor, true);
  window.addEventListener("resize", handleNodeContextViewportChange);
  window.addEventListener("scroll", handleNodeContextViewportChange, true);
  window.addEventListener("blur", handleNodeContextViewportChange);
  if (props.sessionReady && hasSessionIdentity(props.session)) {
    persistActiveWorkspaceView();
    loadViewsAndWorkspace();
    if (contentTab.value === "collection") loadTaskCollection();
  }
  else loading.value = Boolean(!props.sessionReady);
});

// Mount dialogs on first use, then retain them so their close/focus lifecycle
// continues to run. An async component alone would still load on first paint.
function firstUse(open) {
  let used = false;
  return computed(() => { used = open() || used; return used; });
}
const renderSelectionAction = firstUse(() => Boolean(selectionAction.value));
const renderHistory = firstUse(() => historyOpen.value);
const renderViewEdit = firstUse(() => Boolean(viewEditing.value));
const renderTreePermission = firstUse(() => Boolean(departmentPermissionEditing.value));
const renderTaskDelete = firstUse(() => pendingDelete.value.type === "task-choice");

const unsubscribeTaskSaves = taskSaveQueue.subscribe((event) => {
  taskSaveState.value = { pendingCount: event.pendingCount, saving: event.saving, error: event.error,
    retryAttempt: event.retryAttempt, structurePendingCount: event.structurePendingCount, quietSaving: event.quietSaving };
  if (disposed) return;
  if (event.phase === "unavailable") removeUnavailableTask(event.taskId);
  if (props.detailOnly && ["saved", "confirmed", "unavailable"].includes(event.phase)) emit("updated", workspace.value);
  if (event.phase === "structure-discarded") void loadWorkspace({ silent: true });
  if (event.item) {
    const foreignMode = (event.item.taskAdministratorMode === true) !== taskAdministratorMode.value;
    event = { ...event, item: bindTaskAdministratorScope(event.item, administratorContext) };
    if (foreignMode && ["saved", "confirmed"].includes(event.phase)) {
      // Synchronize business changes without borrowing the other pane's role.
      void refreshTaskSurfaces();
    }
    const position = parseMapPosition(event.taskId);
    if (position && event.item.isTask === false) {
      const map = workspace.value.taskMapDocuments?.find(map => map.id === position.mapId);
      const row = map?.document.nodes.find(row => row.id === position.nodeId);
      if (row && row.type === "text" && Number(event.item.version) >= Number(row.version || 1)) {
        row.text = event.item.content;
        row.version = event.item.version;
      }
    }
    const existing = workspace.value.tasks.some((task) => task.id === event.taskId);
    upsertTaskProjection(event.item, { insertIfMissing: existing, fromQueue: true });
    // Pools live outside the map projection. A confirmed workflow change in
    // either pane must update them immediately, before their next poll.
    updatePoolTaskProjection(event.item);
    if (taskDetailRecord.value?.id === event.taskId) {
      taskDetailRecord.value = { ...taskDetailRecord.value, ...event.item };
    }
    if (event.phase === "saved" && nodeDetailEditTarget.value.id === event.taskId) {
      // The other pane can save this same task while this editor still owns
      // an older draft. Refresh surrounding map context, not its edit base.
      nodeDetailEditTarget.value.writeContext = { ...currentWriteContext(event.item), ...event.context,
        version: nodeDetailEditTarget.value.writeContext.version };
    }
    if (event.phase === "discarded") {
      if (nodeRename.value.mode === "rename" && nodeRename.value.kind === "task"
        && nodeRename.value.entityId === event.taskId) {
        nodeRename.value.originalValue = event.item.content;
        nodeRename.value.baseline = JSON.parse(JSON.stringify(event.item));
      }
      if (nodeDetailEditing.value && nodeDetailEditTarget.value.id === event.taskId) {
        // A user may reopen the editor while a save is failed. Discarding
        // the queue must preserve that new draft and compare it against the
        // restored server values, rather than marking it already saved.
        const fields = ["content", "assigneeUserIds", "participantUserIds", "startDate", "estimatedCompletionDate",
          "planningHorizon", "completionConfirmationRequired"];
        const baseline = Object.fromEntries(fields.map((key) => [key, event.item[key]]));
        nodeDetailEditTarget.value = { ...nodeDetailEditTarget.value,
          writeContext: { ...currentWriteContext(event.item), ...event.context },
          baseline: { ...nodeDetailEditTarget.value.baseline, ...baseline } };
        try {
          const snapshot = JSON.parse(nodeDetailEditSnapshot.value);
          const restored = JSON.parse(taskDetailEditFingerprint({ ...editorDraft.value, ...baseline }));
          fields.forEach((key) => { snapshot[key] = restored[key]; });
          nodeDetailEditSnapshot.value = JSON.stringify(snapshot);
        } catch { /* A malformed legacy snapshot remains dirty. */ }
      }
    }
    if (["saved", "confirmed"].includes(event.phase) && selectedTaskId.value === event.taskId) refreshTaskProcessRecords();
  }
  mergeResponseContext(event.context);
});

const taskSaveWriter = Symbol("workspace-writer");
watch(() => !waitingForTaskSaves.value && Boolean(saving.value || (nodeMoveBusy.value && !treeCommandExecuting.value)
  || collectionActionState.value.busy || workflowActionSaving.value || taskTransferSaving.value
  || dailyReminderSaving.value || taskRelationsBusy.value
  || taskAttachmentUploading.value || inlineMetaEditor.value.saving || nodeRename.value.saving
  || departmentPermissionBusy.value || departmentPreferenceBusy.value || viewManagerBusy.value || undoBusy.value),
  (busy) => taskSaveQueue.setExternalBusy(taskSaveWriter, busy), { flush: "sync" });

async function discardQueuedTaskChanges() {
  const hadStructure = taskSaveState.value.structurePendingCount > 0;
  if (!taskSaveQueue.discard()) return;
  discardQueuedChangesOpen.value = false;
  if (hadStructure) {
    await loadWorkspace({ silent: true });
    await secondaryPaneRef.value?.reload?.({ silent: true });
  }
}

function discardNavigationDrafts() {
  if (props.detailOnly) cancelNodeDetailEdit({ restoreFocus: false });
  taskWorkflowStatusPanelRef.value?.discardDraft?.();
  cardWorkflowStatusPanelRef.value?.discardDraft?.();
  detailWorkflowDraftDirty.value = cardWorkflowDraftDirty.value = false;
  dailyRemindersRef.value?.discardDraft?.();
  departmentReminderDialogRef.value?.discard?.();
  selectionAction.value = null;
  selectionActionDirty.value = false;
  resetNodeRename();
  secondaryPaneRef.value?.discardNavigationDrafts?.();
}

onBeforeUnmount(() => {
  departmentProcessEditor.release();
  if (!inheritedProcessDraftScope) viewProcessDrafts.clear();
  if (props.paneMode) persistViewExitState({ unmount: true });
  else persistOpenPaneExitStates({ unmount: true });
  poolRead++; window.clearTimeout(poolRefreshTimer);
  persistActiveWorkspaceView();
  stopSplitResize();
  if (!props.paneMode) document.body.classList.remove("task-split-detail-open");
  clearPendingViewTabClick();
  stopViewScrollHold();
  window.clearTimeout(viewListDragClickTimer);
  viewListResizeObserver?.disconnect();
  disposed = true;
  administratorContext.dispose();
  unsubscribeTaskSaves();
  unsubscribeMapEdits();
  unsubscribeMindMapPreferences();
  taskSaveQueue.setExternalBusy(taskSaveWriter, false);
  taskSaveQueue.setExternalBusy(taskWorkflowWriter, false);
  if (!inheritedTaskSaveQueue) taskSaveQueue.reset();
  if (!inheritedMapLocalEdits) mapLocalEdits.clear();
  cancelMindMapSearchFocus();
  clearUndoAction();
  invalidateNodeMoveContext();
  invalidateReads();
  resetNodeRename();
  window.clearInterval(workflowDateTimer);
  window.clearInterval(poolPollTimer);
  document.removeEventListener("visibilitychange", refreshIdleTaskPool);
  workflowDateTimer = null;
  window.removeEventListener("keydown", handleMindMapSearchShortcut, true);
  window.removeEventListener("storage", handleNodeClipboardStorage);
  window.removeEventListener("keydown", handleUndoShortcut);
  window.removeEventListener("pagehide", handlePageHide);
  window.removeEventListener("pointerdown", handleOutsideNodeContextMenu, true);
  window.removeEventListener("pointerdown", handleOutsideViewContextMenu, true);
  window.removeEventListener("pointerdown", handleOutsideInlineTaskMetaEditor, true);
  window.removeEventListener("resize", handleNodeContextViewportChange);
  window.removeEventListener("scroll", handleNodeContextViewportChange, true);
  window.removeEventListener("blur", handleNodeContextViewportChange);
});

defineExpose({ reload: loadWorkspace, selectView, selectContentTab, selectDepartmentScope, dismissDetailForSplit, syncRevision, syncTimelineSnapshot, requestWorkflowStructureRefresh, capturePaneState, persistViewExitState, previewCrossPaneCopy, clearCrossPaneCopy, acceptCrossPaneCopy, acceptListReferenceDrop, previewPoolDrop, acceptPoolDrop, discardNavigationDrafts, canOpenTaskSource, navigateTaskLocation, hasSplitPaneEditor, administratorModeSwitchBlocked, taskProcessViewKey: activeProjectionKey });
</script>

<template>
  <section class="task-workspace-mvp" :class="{ 'is-detail-only': detailOnly, 'is-secondary-pane': paneMode, 'has-split-detail': splitActive && (nodeDetailOpen || secondaryDetailOpen) }" :data-ai-surface="detailOnly ? 'task.dashboard.detail-host' : paneMode ? 'task.mindmap.right-pane' : 'task-management-workspace'" @pointerdown.capture="paneMode && focusSplitPane('right')" @focusin.capture="paneMode && focusSplitPane('right')">
    <template v-if="!detailOnly">
    <div ref="splitContentRef" class="mvp-workspace-content" :class="{ 'is-split': splitActive }" :style="splitActive ? { '--mvp-split-left': `${splitRatio * 100}%` } : undefined">
    <header v-if="!paneMode" class="mvp-header">
      <nav class="mvp-content-tabs" aria-label="任务内容视图">
        <div role="tablist" aria-label="任务内容视图">
          <button
            id="task-workspace-tab-mindmap"
            type="button"
            class="mvp-content-tab"
            :class="{ active: contentTab === 'mindmap' }"
            role="tab"
            :tabindex="contentTab === 'mindmap' ? 0 : -1"
            :aria-selected="contentTab === 'mindmap'"
            aria-controls="task-workspace-panel-mindmap"
            data-ai-action="task.content.tab.mindmap"
            @click="selectContentTab('mindmap')"
            @keydown="handleContentTabKeydown($event, 'mindmap')"
          >任务脑图</button>
          <button
            id="task-workspace-tab-timeline"
            type="button"
            class="mvp-content-tab"
            :class="{ active: contentTab === 'timeline' }"
            role="tab"
            :tabindex="contentTab === 'timeline' ? 0 : -1"
            :aria-selected="contentTab === 'timeline'"
            aria-controls="task-workspace-panel-timeline"
            data-ai-action="task.content.tab.timeline"
            @click="selectContentTab('timeline')"
            @keydown="handleContentTabKeydown($event, 'timeline')"
          >时间看板</button>
          <button
            id="task-workspace-tab-collection"
            type="button"
            class="mvp-content-tab"
            :class="{ active: contentTab === 'collection' }"
            role="tab"
            :tabindex="contentTab === 'collection' ? 0 : -1"
            :aria-selected="contentTab === 'collection'"
            aria-controls="task-workspace-panel-collection"
            data-ai-action="task.content.tab.collection"
            @click="selectContentTab('collection')"
            @keydown="handleContentTabKeydown($event, 'collection')"
          >任务合集</button>
        </div>
      </nav>
      <button v-if="administratorModeAvailable && contentTab !== 'mindmap'" type="button" class="mvp-administrator-mode-badge"
        :class="{ 'is-active': taskAdministratorMode }" :aria-pressed="taskAdministratorMode"
        data-ai-action="task.administrator-mode.quick-toggle" :disabled="administratorModeSwitchDisabled"
        :aria-label="taskAdministratorMode ? '退出管理员模式' : '开启管理员模式'"
        @click="administratorModeControls.change(!taskAdministratorMode)">
        <ShieldCheck :size="14" aria-hidden="true" />管理员模式
      </button>
      <TaskSaveStatus v-if="!nodeDetailOpen && !secondaryDetailOpen" :state="taskSaveState"
        @retry="taskSaveQueue.retry()" @discard="discardQueuedChangesOpen = true" />
    </header>

    <div v-if="contentTab !== 'timeline'" class="mvp-action-bar" @pointerdown.capture="!paneMode && focusSplitPane('left')">
      <div
        v-if="contentTab === 'mindmap'"
        class="mvp-mindmap-search-shell"
      >
        <button
          type="button"
          ref="mindMapSearchTriggerRef"
          class="mvp-button mvp-mindmap-search-trigger"
          :class="{ 'is-open': mindMapSearchOpen }"
          :aria-controls="paneMode ? 'task-mindmap-search-popover-right' : 'task-mindmap-search-popover'"
          :aria-expanded="mindMapSearchOpen"
          aria-keyshortcuts="Control+F Meta+F"
          data-ai-action="task.mindmap.search.toggle"
          @click="toggleMindMapSearch"
        ><Search :size="15" aria-hidden="true" /><span>搜索</span></button>
        <div
          v-if="mindMapSearchOpen"
          :id="paneMode ? 'task-mindmap-search-popover-right' : 'task-mindmap-search-popover'"
          class="mvp-mindmap-popover mvp-mindmap-search"
          role="search"
          aria-label="脑图节点搜索"
          data-ai-surface="task.mindmap.search.popover"
          @keydown.esc.stop.prevent="closeMindMapSearch()"
        >
          <label class="sr-only" :for="paneMode ? 'task-mindmap-search-right' : 'task-mindmap-search'">搜索节点名称、任务详情或人员</label>
          <Search :size="15" aria-hidden="true" />
          <input
            :id="paneMode ? 'task-mindmap-search-right' : 'task-mindmap-search'"
            ref="mindMapSearchInputRef"
            v-model="mindMapSearchQuery"
            type="search"
            name="taskMindMapQuery"
            autocomplete="off"
            placeholder="搜索节点"
            aria-label="搜索节点名称、任务详情或人员"
            :aria-describedby="paneMode ? 'task-mindmap-search-status-right' : 'task-mindmap-search-status'"
            data-ai-field="task.mindmap.search"
            @keydown="handleMindMapSearchKeydown"
          />
          <span
            class="mvp-mindmap-search-counter"
            :class="{ 'has-no-results': normalizedMindMapSearchTokens.length && !mindMapSearchResults.length }"
            :title="normalizedMindMapSearchTokens.length ? mindMapSearchStatus : undefined"
            data-ai-status="task.mindmap.search.position"
          >{{ mindMapSearchCounter }}</span>
          <button
            type="button"
            class="mvp-mindmap-search-control"
            aria-label="上一个搜索结果"
            title="上一个结果"
            data-ai-action="task.mindmap.search.previous"
            :disabled="!mindMapSearchResults.length || loading"
            @click="navigateMindMapSearch(-1)"
          ><ChevronUp :size="15" aria-hidden="true" /></button>
          <button
            type="button"
            class="mvp-mindmap-search-control"
            aria-label="下一个搜索结果"
            title="下一个结果"
            data-ai-action="task.mindmap.search.next"
            :disabled="!mindMapSearchResults.length || loading"
            @click="navigateMindMapSearch(1)"
          ><ChevronDown :size="15" aria-hidden="true" /></button>
          <button
            type="button"
            class="mvp-mindmap-search-control mvp-mindmap-search-close"
            aria-label="关闭节点搜索"
            title="关闭搜索"
            data-ai-action="task.mindmap.search.close"
            @click="closeMindMapSearch()"
          ><X :size="14" aria-hidden="true" /></button>
          <span :id="paneMode ? 'task-mindmap-search-status-right' : 'task-mindmap-search-status'" class="sr-only" role="status" aria-live="polite" aria-atomic="true">{{ normalizedMindMapSearchTokens.length ? mindMapSearchStatus : '' }}</span>
        </div>
      </div>
      <div class="mvp-history-controls" role="group" aria-label="撤销与恢复">
        <button type="button" class="mvp-icon-button mvp-history-button"
          :title="undoControlTitle" aria-label="撤销" aria-keyshortcuts="Control+Z Meta+Z"
          data-ai-action="task.undo" :aria-busy="undoBusy ? 'true' : 'false'"
          :disabled="!canUndoLastAction" @click="undoLastOperation"><Undo2 :size="17" aria-hidden="true" /></button>
        <button type="button" class="mvp-icon-button mvp-history-button"
          :title="redoControlTitle" aria-label="恢复" aria-keyshortcuts="Control+Shift+Z Meta+Shift+Z Control+Y"
          data-ai-action="task.redo" :aria-busy="undoBusy ? 'true' : 'false'"
          :disabled="!canRedoLastAction" @click="redoLastOperation"><Redo2 :size="17" aria-hidden="true" /></button>
      </div>
      <button v-if="poolDepartmentId" ref="departmentDispatchTriggerRef" type="button" class="mvp-button" aria-haspopup="dialog" :aria-expanded="departmentDispatchOpen"
        @click="openDepartmentDispatch(poolDepartmentId)"><ListTodo :size="15" aria-hidden="true"/>交办提醒</button>
      <button v-else-if="personalDispatchAvailable" ref="personalDispatchTriggerRef" type="button" class="mvp-button" aria-haspopup="dialog" :aria-expanded="personalDispatchOpen"
        :disabled="treeInteractionBusy" @click="openPersonalDispatch"><ListTodo :size="15" aria-hidden="true"/>进度登记</button>
        <button v-if="contentTab === 'mindmap'"
          type="button"
          ref="mindMapMoreSettingsTriggerRef"
          class="mvp-button mvp-mindmap-search-trigger"
          :class="{ 'is-open': mindMapDisplaySettingsOpen }"
          aria-haspopup="dialog"
          :aria-controls="mindMapSettingsDialogId"
          :aria-expanded="mindMapDisplaySettingsOpen"
          data-ai-action="task.mindmap.more-settings.toggle"
          @click="openMindMapDisplaySettings"
        ><Settings2 :size="15" aria-hidden="true" /><span>设置</span></button>
      <TaskDisplaySettings :id="mindMapSettingsDialogId" :open="mindMapDisplaySettingsOpen" :view-name="currentView.name || currentView.tabLabel"
        :scope-label="administratorModeAvailable ? `${currentView.name || currentView.tabLabel} · 显示设置按视图保存` : undefined"
        :footer-hint="administratorModeAvailable ? '显示设置自动保存；管理员模式离开页面后关闭' : undefined"
        :sections="mindMapSettingsSections" :busy="departmentPreferenceBusy || departmentPermissionBusy"
        :covered="departmentPermissionNested && Boolean(departmentPermissionEditing)"
        :return-focus="mindMapMoreSettingsTriggerRef" @close="mindMapDisplaySettingsOpen = false">
        <template #display>
          <fieldset class="mvp-mindmap-setting-group">
            <legend class="sr-only">脑图显示</legend>
          <label class="mvp-mindmap-setting-option">
            <input
              type="checkbox"
              :checked="activeView === TODO_TIMELINE_VIEW || mindMapFocusMode"
              :disabled="activeView === TODO_TIMELINE_VIEW"
              data-ai-action="task.mindmap.more-settings.focus-mode"
              @change="updateMindMapFocusModePreference"
            />
            <span>专注模式</span>
          </label>
          <label class="mvp-mindmap-setting-option">
            <input
              type="checkbox"
              :checked="showGlobalMinimap"
              data-ai-action="task.mindmap.more-settings.global-minimap"
              @change="updateGlobalMinimapPreference"
            />
            <span>全局缩略图</span>
          </label>
          <label class="mvp-mindmap-setting-option">
            <input
              type="checkbox"
              :checked="taskMode"
              data-ai-action="task.mindmap.more-settings.task-mode"
              @change="updateTaskModePreference"
            />
            <span>任务模式</span>
          </label>
          </fieldset>
        </template>
        <template #task-information>
          <fieldset class="mvp-mindmap-setting-group">
            <legend class="sr-only">任务信息</legend>
            <label class="mvp-mindmap-setting-option">
              <input
                type="checkbox"
                :checked="showTaskWorkflowState"
                data-ai-action="task.mindmap.more-settings.task-workflow-state"
                @change="updateTaskWorkflowStatePreference"
              />
              <span>任务状态</span>
            </label>
            <label class="mvp-mindmap-setting-option">
              <input type="checkbox" :checked="showTaskPlanningHorizon"
                data-ai-action="task.mindmap.more-settings.task-planning-horizon"
                @change="updateTaskPlanningHorizonPreference" />
              <span>任务周期</span>
            </label>
            <label class="mvp-mindmap-setting-option">
              <input
                type="checkbox"
                :checked="showTaskAssignee"
                data-ai-action="task.mindmap.more-settings.task-assignee"
                @change="updateTaskAssigneePreference"
              />
              <span>任务负责人</span>
            </label>
            <label class="mvp-mindmap-setting-option">
              <input
                type="checkbox"
                :checked="showTaskEstimatedCompletionDate"
                data-ai-action="task.mindmap.more-settings.task-estimated-completion-date"
                @change="updateTaskEstimatedCompletionDatePreference"
              />
              <span>要求完成时间</span>
            </label>
            <label class="mvp-mindmap-setting-option">
              <input type="checkbox" :checked="showTaskSource"
                data-ai-action="task.mindmap.more-settings.task-source"
                @change="updateTaskSourcePreference" />
              <span>任务来源</span>
            </label>
          </fieldset>
        </template>
        <template #departments>
          <DepartmentTreeSettings v-if="activeView === 'department'" embedded
            :items="workspace.departmentRoots" :departments="workspace.departments"
            :busy="departmentPreferenceBusy || nodeMoveBusy || departmentPermissionBusy"
            :covered="departmentPermissionNested && Boolean(departmentPermissionEditing)"
            :error="departmentPreferenceError" @change="saveDepartmentPreferences"
            @manage="item => openDepartmentPermissions({ treeDepartmentId: item.id, canManagePermissions: item.canManagePermissions, fromDepartmentSettings: true })" />
        </template>
        <template #shortcuts><TaskShortcutHelp /></template>
        <template #administrator-mode>
          <label class="mvp-mindmap-setting-option">
            <input type="checkbox" :checked="taskAdministratorMode" :disabled="administratorModeSwitchDisabled"
              :aria-describedby="paneMode ? 'task-administrator-mode-help-right' : 'task-administrator-mode-help'" data-ai-action="task.administrator-mode.toggle"
              @change="administratorModeControls.change($event.target.checked)" />
            <span>开启管理员模式</span>
          </label>
          <p :id="paneMode ? 'task-administrator-mode-help-right' : 'task-administrator-mode-help'" class="mvp-administrator-mode-help">
            开启后使用管理员流程操作，带盾牌的按钮代表管理员权限。接收、登记和普通审批请先退出此模式。
            仅当前视图生效；切换视图、窗口或离开页面后自动关闭，也可在右上角直接开启。
          </p>
          <p v-if="!administratorModeSupported" class="mvp-administrator-mode-help" role="status">服务更新后可开启管理员模式。</p>
          <p v-else-if="administratorModeSwitchDisabled" class="mvp-administrator-mode-help" role="status">请等待加载完成，或先完成当前编辑和操作。</p>
        </template>
      </TaskDisplaySettings>
    </div>

    <div v-if="errorMessage" class="mvp-error" role="alert">
      <span>{{ errorMessage }}</span>
      <button type="button" class="mvp-text-button" data-ai-action="task.retry" @click="reloadCurrentSurface">重试</button>
      <button type="button" class="mvp-icon-button" aria-label="关闭错误" title="关闭错误" @click="errorMessage = ''"><X :size="15" /></button>
    </div>
    <div v-if="loading && contentTab !== 'mindmap'" class="mvp-loading" role="status"><LoaderCircle :size="22" class="mvp-spin" />正在加载任务工作区…</div>

    <template v-if="!loading || contentTab === 'mindmap'">
      <section
        v-if="contentTab === 'mindmap'"
        :id="paneMode ? 'task-workspace-panel-mindmap-right' : 'task-workspace-panel-mindmap'"
        class="mvp-workspace-grid"
        :role="paneMode ? 'region' : 'tabpanel'"
        :aria-label="paneMode ? '右侧任务脑图' : undefined"
        :aria-labelledby="paneMode ? undefined : 'task-workspace-tab-mindmap'"
        @pointerdown.capture="!paneMode && focusSplitPane('left')"
        @focusin.capture="!paneMode && focusSplitPane('left')"
      >
        <div v-if="loading" class="mvp-loading" role="status"><LoaderCircle :size="22" class="mvp-spin" />正在加载任务工作区…</div>
        <section v-else class="mvp-tree-panel" aria-label="任务层级结构">
          <header v-if="paneMode || splitActive" class="mvp-split-pane-heading" :class="{ 'is-focused': paneMode ? paneActive : focusedPane === 'left' }">
            <span class="mvp-split-pane-name">{{ currentView.name || currentView.tabLabel }}</span>
            <button type="button" class="mvp-split-pane-close" :aria-label="`关闭${paneMode ? '右侧' : '左侧'}视图`" :title="`关闭${paneMode ? '右侧' : '左侧'}视图`" @click="paneMode ? emit('pane-close') : closeSplitPane('left')"><X :size="15" aria-hidden="true" /></button>
          </header>
          <div class="mvp-tree-canvas">
            <div v-if="todoArchiveSelected && (archiveLoading || archiveError)" class="task-archive-status" :role="archiveError ? 'alert' : 'status'">
              {{ archiveError || '正在加载归档…' }}
              <button v-if="archiveError" type="button" @click="reloadCurrentSurface">重试</button>
            </div>
            <div class="mvp-tree-canvas-controls">
              <TaskWorkflowFilter v-if="!todoArchiveSelected"
                :key="`${mindMapPreferenceOwner}:${activeView}:${departmentViewId}:${personalViewUserId}:${contentTab}`"
                v-model="displayedWorkflowFilters" :exclude-unassigned="responsibleBoardActive" />
              <button v-if="administratorModeAvailable" type="button" class="mvp-administrator-mode-badge"
                :class="{ 'is-active': taskAdministratorMode }" :aria-pressed="taskAdministratorMode"
                data-ai-action="task.administrator-mode.quick-toggle" :disabled="administratorModeSwitchDisabled"
                :aria-label="taskAdministratorMode ? '退出管理员模式' : '开启管理员模式'"
                @click="administratorModeControls.change(!taskAdministratorMode)">
                <ShieldCheck :size="14" aria-hidden="true" />管理员模式
              </button>
            </div>
            <MindMapCanvas
              ref="mindMapCanvasRef"
              virtualize
              type-to-edit
              :node="workflowFilteredCanvasTreeRoot"
              :workflow-filter-states="canvasWorkflowFilterStates"
              :workflow-filter-today="workflowDate"
              :show-global-minimap="showGlobalMinimap"
              :show-task-workflow-state="showTaskWorkflowState"
              :show-task-planning-horizon="showTaskPlanningHorizon"
              :show-task-source="showTaskSource"
              :show-task-assignee="showTaskAssignee"
              :show-task-estimated-completion-date="showTaskEstimatedCompletionDate"
              :selected-id="selectedTreeNodeId"
              :selected-ids="canvasSelectedTreeNodeIds"
              :search-active="normalizedMindMapSearchTokens.length > 0"
              :search-match-ids="mindMapSearchMatchIds"
              :search-current-id="mindMapSearchCanvasCurrentId"
              :branch-context-menu-enabled="hasTodoTimeline || !mindMapFocusMode"
              :cut-node-id="nodeClipboard.mode === 'cut' ? nodeClipboard.sourceId : ''"
              :cut-node-ids="canvasCutNodeIds"
              :clipboard-source-id="nodeClipboard.sourceId"
              :clipboard-source-tree-key="nodeClipboard.sourceTreeKey"
              :clipboard-mode="nodeClipboard.mode"
              :clipboard-kind="nodeClipboard.kind"
              :clipboard-busy="(nodeMoveBusy && !treeCommandExecuting) || undoBusy"
              :supports-task-nodes="workspace.hasTaskNodeContract"
              :detail-open="nodeDetailOpen && Boolean(selectedTask)"
              :detail-focus-id="nodeDetailOpen && selectedTask ? selectedDetailTreeNodeId : ''"
              :node-rename="nodeRename"
              :shortcut-create-kind="todoArchiveSelected ? 'category' : shortcutCreateKind"
              :inline-meta-editor="inlineMetaEditor"
              :assignee-options="inlineAssigneePickerOptions"
              :rename-meta-open="inlineMetaInteractionOpen"
              :rename-meta-saving="inlineMetaEditor.saving"
              :workflow-saving-task-id="workflowSavingTaskId"
              :view-mode-busy="viewModeBusy"
              :collapsed-ids="canvasCollapsedTaskIds"
              :zoom="treeZoom"
              :initial-viewport="initialTreeViewport"
              :label="`${currentView.label}任务与标签树`"
              :drag-enabled="!inlineMetaEditor.open && !treeInteractionBusy && !departmentPreferenceBusy && !undoBusy"
              :external-drop-enabled="paneMode || splitActive || taskPoolVisible || Boolean(poolDepartmentId)"
              @select="selectTreeNode"
              @timeline-month-change="changeTodoTimelineMonth"
              @timeline-week-change="changeTodoTimelineWeek"
              @timeline-day-change="changeTodoTimelineDay"
              @timeline-calendar-browse="browseTodoCalendar"
              @timeline-person-change="selectPersonalWorkPerson"
              @timeline-task-drag-start="anchorTodoCalendarForTaskDrag"
              @timeline-task-reschedule="arrangeTodoTask"
              @timeline-memo="selectTodoMemo"
              @timeline-all="selectTodoAll"
              @personal-task-group-change="changePersonalTaskGroup"
              @personal-task-filter-change="changeMyTaskFilter"
              @timeline-incoming="selectTodoIncoming"
              @timeline-archived="selectTodoArchived"
              @timeline-today="showTodoTimelineToday"
              @selection-change="applyTreeNodeSelection"
              @toggle="toggleTreeNode"
              @view-mode-change="toggleTaskViewMode"
              @move="handleNodeMove"
              @move-rejected="handleNodeMoveRejected"
              @node-copy="handleNodeCopy"
              @node-cut="handleNodeCut"
              @node-paste="handleNodePaste"
              @external-drag="handleCrossPanePreview"
              @external-drag-end="handleCrossPanePreviewEnd"
              @external-drop="handleCrossPaneDrop"
              @list-reference-drag="dragListReference"
              @zoom-change="updateTreeZoom"
              @context-menu="openNodeContextMenu"
              @dismiss-context-menu="closeNodeContextMenu"
              @node-quick-create="beginQuickNodeCreate"
              @node-rename-start="beginInlineNodeRename"
              @node-rename-input="updateInlineNodeRename"
              @node-rename-save="saveInlineNodeRename"
              @node-rename-cancel="cancelInlineNodeRename"
              @node-assignee-mention-select="saveInlineTaskMentionAssignment"
              @node-meta-edit="openInlineTaskMetaEditor"
              @node-cancel-cut="cancelNodeCut"
              @task-complete="openTaskCompletionFromCard"
              @task-accept="openTaskCompletionFromCard"
            >
              <template #outgoing-board="{ layoutNode, resize, contextMenu, startReferenceDrag, dragEnabled, draggingId, suppressSelectId }">
                <TaskOutgoingBoard :layout-node="layoutNode" :tasks="layoutNode.source.viewTaskBoard ? layoutNode.source.viewTasks : personalBoardTasks(layoutNode.source)"
                  :view-state="viewBoardStates[layoutNode.source.viewStateKey || layoutNode.id]"
                  @view-state-change="viewBoardStates[layoutNode.source.viewStateKey || layoutNode.id] = $event"
                  @activate="layoutNode.source.viewTaskBoard && (focusedViewBoardKey = layoutNode.source.viewStateKey || layoutNode.id)"
                  :view-list="Boolean(layoutNode.source.viewTaskBoard)" :departments="allDepartments" :show-assignee="showTaskAssignee"
                  :reference-drag-enabled="dragEnabled && Boolean(workspace.documentStorageVersion && workspace.crossViewReferences)"
                  :dragging-id="draggingId" :suppress-select-id="suppressSelectId"
                  @reference-drag-start="startReferenceDrag"
                  :current-user-id="currentUserId" :current-user-name="currentUserName"
                  :show-workflow-state="showTaskWorkflowState"
                  :show-planning-horizon="showTaskPlanningHorizon" :show-source="showTaskSource"
                  :inline-meta-editor="inlineMetaEditor" :assignee-options="inlineAssigneePickerOptions"
                  :rename-meta-saving="inlineMetaEditor.saving"
                  @node-meta-edit="openInlineTaskMetaEditor"
                  :workflow-filter-states="layoutNode.source.viewTaskBoard ? boardWorkflowFilters(layoutNode.source.viewStateKey || layoutNode.id) : mindMapWorkflowFilters"
                  :all-tasks="layoutNode.source.viewTaskBoard ? layoutNode.source.allViewTasks || layoutNode.source.viewTasks : personalBoardTasks(layoutNode.source)" :employees="workspace.employees" :today="workflowDate"
                  :scope-key="`${sessionContextKey()}:${layoutNode.source.viewStateKey || layoutNode.id}`" :selected-task-id="selectedTaskId"
                  :search-node-id="mindMapSearchCanvasCurrentId"
                  :busy="loading || saving || workflowActionSaving || workflowActionWaiting || nodeMoveBusy"
                  :show-estimated-completion-date="showTaskEstimatedCompletionDate"
                  @open-task="task => task.dailyWorkTask ? openTaskDetailFromReminder({ ...task, id: task.taskId }) : openTimelineTask(task)" @complete="openTaskCompletionFromCard"
                  @task-accept="openTaskCompletionFromCard"
                  @node-resize="resize"
                  @task-context-menu="contextMenu" />
              </template>
            </MindMapCanvas>
          </div>
        </section>
        <TaskPoolPanel v-if="taskPoolVisible && !loading" ref="taskPoolRef" :open="taskPoolOpen"
          :departments="workspace.departments" :items="taskPoolNodeItems"
          :acceptance-supported="taskPool.acceptanceSupported === true" :recipient="personalPoolRecipient"
          :independent-acceptance-supported="taskPool.independentAcceptanceSupported === true"
          :enabled="workspace.taskPool" :read-only="viewingOtherPersonalWork" :loading="taskPoolLoading" :error="taskPoolError"
          :busy="treeInteractionBusy || loading" :pending-ids="taskPoolPendingIds" :storage-key="taskPoolStorageKey" :owner-user-id="personalWorkOwnerId"
          :drop-state="taskPoolDropState"
          :today="workflowDate" :workflow-filter-states="mindMapWorkflowFilters" :workflow-saving-task-id="workflowSavingTaskId"
          :show-task-workflow-state="showTaskWorkflowState" :show-task-assignee="showTaskAssignee"
          :show-task-planning-horizon="showTaskPlanningHorizon" :show-task-source="showTaskSource"
          :show-task-estimated-completion-date="showTaskEstimatedCompletionDate"
          @toggle="toggleTaskPool" @refresh="loadTaskPool" @seen="markPoolSeen"
          @drag="dragPoolItem" @detail="openTaskDetailFromPool"
          @task-complete="openTaskCompletionFromCard" @task-accept="openTaskCompletionFromCard" />
        <TaskPoolPanel v-if="poolDepartmentId && !loading" department :open="departmentPoolOpen" :enabled="workspace.departmentWork"
          :departments="workspace.departments"
          :acceptance-supported="departmentWork[poolDepartmentId]?.pool?.acceptanceSupported === true"
          :independent-acceptance-supported="departmentWork[poolDepartmentId]?.pool?.independentAcceptanceSupported === true"
          :recipient="{ kind: 'department', id: poolDepartmentId }" :pending-ids="taskPoolPendingIds"
          :items="departmentPoolItems(poolDepartmentId)" :loading="departmentWorkLoading" :error="departmentWorkError"
          :busy="treeInteractionBusy" :read-only="!departmentWork[poolDepartmentId]?.canArrange"
          :storage-key="`${departmentWorkKey}:${poolDepartmentId}`"
          :today="workflowDate" :workflow-filter-states="mindMapWorkflowFilters" :workflow-saving-task-id="workflowSavingTaskId"
          :show-task-workflow-state="showTaskWorkflowState" :show-task-assignee="showTaskAssignee" :show-task-estimated-completion-date="showTaskEstimatedCompletionDate"
          :show-task-planning-horizon="showTaskPlanningHorizon" :show-task-source="showTaskSource"
          @toggle="departmentPoolOpen = $event"
          @refresh="loadDepartmentWork" @drag="dragDepartmentPoolItem($event, poolDepartmentId)"
          @detail="id => openTaskDetailFromReminder(departmentWork[poolDepartmentId]?.pool.items.find(item => String(item.task.id) === String(id))?.task)"
          @task-complete="openTaskCompletionFromCard" @task-accept="openTaskCompletionFromCard">
          <template #heading><div class="department-pool-heading"><strong>任务池</strong>
            <span class="department-pool-picker">
              <Building2 :size="14" class="department-pool-picker-icon" aria-hidden="true" />
              <select aria-label="任务池部门" :value="poolDepartmentId" @change="departmentPoolSelection = $event.target.value">
                <option v-for="row in departmentPoolOptions" :key="row.id" :value="row.id">{{ row.name }}</option>
              </select>
              <ChevronDown :size="14" class="department-pool-picker-chevron" aria-hidden="true" />
            </span></div></template>
        </TaskPoolPanel>
        <DepartmentDispatchDialog v-if="dispatchDepartmentId && departmentDispatchOpen" :departments="departmentPoolOptions" :department-id="dispatchDepartmentId"
          :groups="dispatchGroups" :loading="departmentWorkLoading" :error="departmentWorkError" :busy="treeInteractionBusy"
          :today="workflowDate" :show-dates="showTaskEstimatedCompletionDate" @close="departmentDispatchOpen = false"
          :show-planning-horizon="showTaskPlanningHorizon" :show-source="showTaskSource"
          :show-workflow-state="showTaskWorkflowState" :show-assignee="showTaskAssignee"
          @department="departmentDispatchSelection = $event" @detail="actOnDispatch($event)" @progress="actOnDispatch($event, true)" @retry="loadDepartmentWork"
          @task-complete="actOnDispatchCardTask" @task-accept="actOnDispatchCardTask"/>
        <DepartmentDispatchDialog v-if="personalDispatchOpen && personalDispatchAvailable" scope="personal"
          :groups="personalProgressCardGroups" :read-only="viewingOtherPersonalWork" :loading="dailyReminderState.initialLoading" :error="dailyReminderState.error"
          :busy="treeInteractionBusy || reminderSaving || nodeDetailEditDirty" :today="workflowDate"
          :show-dates="showTaskEstimatedCompletionDate" :show-planning-horizon="showTaskPlanningHorizon" :show-source="showTaskSource"
          :show-workflow-state="showTaskWorkflowState" :show-assignee="showTaskAssignee"
          @close="personalDispatchOpen = false" @detail="actOnDispatch($event)" @retry="dailyRemindersRef?.reload()"
          @reminder-action="actOnPersonalReminder" @task-complete="actOnDispatchCardTask" @task-accept="actOnDispatchCardTask"/>
        <TaskReminderResponseDialog ref="departmentReminderDialogRef" :open="Boolean(departmentReminderTarget)"
          :item="departmentReminderTarget?.item" response="progress" :busy="departmentReminderSaving"
          :blocked="departmentReminderBlocked" :error="departmentReminderError" :fallback-focus="mindMapCanvasRef?.$el"
          @cancel="closeDepartmentReminder" @submit="submitDepartmentReminder" @dirty-change="departmentReminderDirty = $event" />
        <TaskReminderGroup ref="dailyRemindersRef" headless auto-page
          :fallback-focus="mindMapCanvasRef?.$el"
          :enabled="dailyCollaborationVisible && Boolean(workspace.taskReminders)" :read-only="viewingOtherPersonalWork"
          :owner-user-id="personalWorkOwnerId" :storage-key="`${taskPoolStorageKey}:daily:${workflowDate}`"
          :response-scope-key="taskPoolStorageKey"
          :revision="`${workspace.revision}:${reminderRefreshVersion}`" :today="workflowDate"
          :suspended="loading || !projectionIsCurrent || !sessionReady || treeInteractionBusy"
          @state="dailyReminderState = $event" @dirty-change="dailyReminderDirty = $event"
          @saving-change="dailyReminderSaving = $event" @responded="handleReminderResponded"
          @detail="openTaskDetailFromReminder" />
      </section>
      <section
        v-else-if="contentTab === 'timeline'"
        id="task-workspace-panel-timeline"
        class="mvp-timeline-panel"
        role="tabpanel"
        aria-labelledby="task-workspace-tab-timeline"
      >
        <TaskTimelineBoard
          :tasks="timelineTasks"
          :hidden-stages="mindMapWorkflowFilters.includes('archived') ? [] : ['archived']"
          :calendar="boardCalendar"
          :today="workflowDate"
          v-model:group="boardTaskGroup"
          :can-create="Boolean(boardCreateTarget)"
          :busy="loading || saving || workflowActionSaving || workflowActionWaiting || nodeMoveBusy"
          :draft="nodeRename"
          :pending="pendingQuickCreates"
          :show-workflow-state="showTaskWorkflowState"
          :show-planning-horizon="showTaskPlanningHorizon" :show-source="showTaskSource"
          :show-assignee="showTaskAssignee"
          :show-estimated-completion-date="showTaskEstimatedCompletionDate"
          :selected-task-id="selectedTaskId"
          @open-task="openTimelineTask"
          @complete="openTaskCompletionFromCard"
          @task-accept="openTaskCompletionFromCard"
          @create="createBoardTask"
          @draft-input="nodeRename.value = $event"
          @draft-save="saveBoardTask"
          @draft-cancel="resetNodeRename"
          @browse="browseTodoCalendar"
          @person="selectPersonalWorkPerson"
          @day="changeTodoTimelineDay"
          @week="changeTodoTimelineWeek"
          @today="showTodoTimelineToday"
          @all="selectTodoAll"
          @personal-task-filter-change="changeMyTaskFilter"
          @incoming="selectTodoIncoming"
          @archived="selectTodoArchived"
          @memo="selectTodoMemo"
          @drag-start="anchorTodoCalendarForTaskDrag"
          @reschedule="arrangeTodoTask"
        />
      </section>
      <TaskCollectionView
        v-else-if="contentTab === 'collection'"
        id="task-workspace-panel-collection"
        class="mvp-collection-panel"
        role="tabpanel"
        aria-labelledby="task-workspace-tab-collection"
        :tasks="collectionWorkspace.tasks.filter((task) => task.isTask !== false)"
        :nodes="collectionWorkspace.nodes"
        :categories="collectionWorkspace.categories"
        :loading="collectionLoading"
        :error="collectionError"
        :supports-task-nodes="collectionWorkspace.hasTaskNodeContract && workspace.hasTaskNodeContract"
        :current-tree-context="currentTaskTreeContext"
        :selected-task-id="selectedTaskId"
        :search-query="collectionSearchQuery"
        :filter="collectionFilter"
        :workflow-filter="collectionWorkflowFilter"
        :action-state="collectionInteractionState"
        @update:search-query="collectionSearchQuery = $event"
        @update:filter="collectionFilter = $event"
        @update:workflow-filter="collectionWorkflowFilter = $event"
        @select-task="handleCollectionSelect"
        @edit-task="handleCollectionEdit"
        @add-reference="handleCollectionAddReference"
        @request-delete-task="handleCollectionDelete"
        @retry="reloadCurrentSurface"
      />
    </template>

    <div v-if="splitActive" class="mvp-split-divider" role="separator" aria-label="调整左右视图宽度" aria-orientation="vertical" tabindex="0" :aria-valuenow="Math.round(splitRatio * 100)" aria-valuemin="25" aria-valuemax="75" @pointerdown="startSplitResize" @keydown="adjustSplitPane"><span aria-hidden="true" /></div>
    <div v-if="splitActive && splitCloseSide" class="mvp-split-close-preview" :class="`is-${splitCloseSide}`"
      role="status" aria-live="polite" aria-atomic="true" data-ai-status="task.split.close-preview" :data-close-side="splitCloseSide">
      <span><X :size="20" aria-hidden="true" />松开关闭窗口</span>
    </div>
    <TaskWorkspace
      v-if="splitActive"
      ref="secondaryPaneRef"
      class="mvp-split-secondary"
      :session="session"
      :session-ready="sessionReady"
      :initial-view="secondaryView"
      :detail-suspended="detailSuspended"
      :pane-active="focusedPane === 'right'"
      :shared-clipboard="nodeClipboard"
      :view-items="userViews"
      pane-mode
      @view-change="secondaryView = $event"
      @request-view-change="openViewInPane($event, 'right')"
      @pane-focus="focusedPane = 'right'"
      @pane-detail-open="handleSecondaryDetailOpen"
      @pane-detail-state="secondaryDetailOpen = $event"
      @pane-close="closeSplitPane('right')"
      @clipboard-change="handleSecondaryClipboardChange"
      @pane-cross-preview="previewCrossPaneCopy"
      @pane-cross-preview-end="clearCrossPaneCopy"
      @pane-cross-drop="acceptCrossPaneCopy"
      @source-navigate="openTaskSourceAlongside($event, 'right')"
      @detail-dirty-change="secondaryDetailDirty = $event"
      @detail-saving-change="secondaryDetailSaving = $event"
      @updated="handleSecondaryUpdated"
      @toast="emit('toast', $event)"
      @error="emit('error', $event)"
    />

    <nav v-if="!paneMode && contentTab === 'mindmap'" class="mvp-view-bar" aria-label="任务脑图视图" data-ai-surface="task.mindmap.views">
      <div class="mvp-view-scroll-controls" aria-label="移动视图标签">
        <button type="button" aria-label="向左移动视图" title="向左移动视图" :disabled="!viewScrollEdges.left" @pointerdown="startViewScrollHold($event, -1)" @pointerup="stopViewScrollHold" @pointerleave="stopViewScrollHold" @pointercancel="stopViewScrollHold" @click="clickViewScrollArrow($event, -1)"><ChevronLeft :size="16" aria-hidden="true" /></button>
        <button type="button" aria-label="向右移动视图" title="向右移动视图" :disabled="!viewScrollEdges.right" @pointerdown="startViewScrollHold($event, 1)" @pointerup="stopViewScrollHold" @pointerleave="stopViewScrollHold" @pointercancel="stopViewScrollHold" @click="clickViewScrollArrow($event, 1)"><ChevronRight :size="16" aria-hidden="true" /></button>
      </div>
      <div
        ref="viewListRef"
        class="mvp-view-list"
        :class="{ 'is-dragging': viewListDragging }"
        @scroll.passive="updateViewScrollEdges"
        @pointerdown="startViewListDrag"
        @pointermove="moveViewListDrag"
        @pointerup="endViewListDrag"
        @pointercancel="endViewListDrag"
        @lostpointercapture="endViewListDrag"
        @click.capture="suppressViewListDragClick"
        @dblclick.capture="suppressViewListDragClick"
      >
        <template v-for="view in visibleViewTabs" :key="view.id">
          <input
            v-if="viewTabRename.id === view.id && viewTabRename.surface === 'tab'"
            :ref="(el) => { viewTabRenameInput = el; }"
            v-model="viewTabRename.value"
            class="mvp-view-tab-input"
            :style="viewTabRename.width ? { flexBasis: `${viewTabRename.width}px` } : undefined"
            type="text"
            maxlength="60"
            :aria-label="`修改${view.name}表名`"
            :aria-invalid="Boolean(viewTabRename.error)"
            :aria-describedby="viewTabRename.error ? 'task-view-tab-rename-error' : undefined"
            :disabled="viewManagerBusy"
            data-ai-field="task.view.inline-name"
            @input="viewTabRename.error = ''"
            @keydown="handleViewTabRenameKeydown"
            @blur="saveViewTabRename()"
          />
          <button
            v-else
            type="button"
            class="mvp-view-tab"
            :class="{ active: focusedViewId === view.id, 'is-other-pane': splitActive && (focusedPane === 'left' ? secondaryView : activeView) === view.id && focusedViewId !== view.id }"
            :aria-label="view.label || view.name"
            :aria-current="focusedViewId === view.id ? 'page' : undefined"
            aria-haspopup="menu"
            :aria-expanded="viewContextMenu.viewId === view.id"
            :data-ai-action="`task.view.${view.id}`"
            :disabled="loading"
            @click="handleViewTabClick($event, view)"
            @dblclick.stop.prevent="clearPendingViewTabClick(); beginViewTabRename(view)"
            @contextmenu="openViewContextMenu($event, view)"
            @keydown="handleViewTabMenuKeydown($event, view)"
          ><span class="mvp-view-tab-label">{{ view.name || view.tabLabel }}</span></button>
        </template>
        <input
          v-if="newViewTabOpen"
          ref="newViewTabInputRef"
          v-model="newViewTabName"
          class="mvp-view-tab-input"
          type="text"
          maxlength="60"
          aria-label="新视图名称"
          placeholder="视图名称"
          :aria-invalid="Boolean(newViewTabError)"
          :aria-describedby="newViewTabError ? 'task-new-view-tab-error' : undefined"
          :disabled="viewManagerBusy"
          @input="newViewTabError = ''"
          @keydown="handleNewViewTabKeydown"
          @blur="createUserView({ fromTab: true })"
        />
        <span v-if="newViewTabError" id="task-new-view-tab-error" class="sr-only" role="alert">{{ newViewTabError }}</span>
        <button
          ref="newViewTabTriggerRef"
          type="button"
          class="mvp-view-add"
          aria-label="新增视图"
          title="新增视图"
          :disabled="loading || viewManagerBusy"
          @click="openNewViewTab"
        ><Plus :size="16" aria-hidden="true" /></button>
      </div>
      <p v-if="viewTabRename.error && viewTabRename.surface === 'tab'" id="task-view-tab-rename-error" class="mvp-view-tab-error" role="alert">{{ viewTabRename.error }}</p>
      <div class="mvp-view-manager-anchor">
        <button type="button" ref="viewManagerTriggerRef" class="mvp-view-manage-trigger" :class="{ 'is-open': viewManagerOpen }" :aria-expanded="viewManagerOpen" aria-controls="task-view-manager" :disabled="splitActive && (nodeDetailOpen || secondaryDetailOpen)" @click="toggleViewManager">
          <Settings2 :size="14" aria-hidden="true" />视图管理
        </button>
      </div>
    </nav>
    </div>

    <aside
      v-if="!paneMode"
      id="task-view-manager"
      class="mvp-view-manager-panel"
      :class="{ 'is-open': viewManagerOpen && contentTab === 'mindmap' }"
      :aria-hidden="!viewManagerOpen || contentTab !== 'mindmap'"
      :inert="!viewManagerOpen || contentTab !== 'mindmap'"
      aria-labelledby="task-view-manager-title"
      data-ai-surface="task.view-manager"
      @keydown.esc.stop.prevent="closeViewManager({ restoreFocus: true })"
    >
      <div class="mvp-view-manager">
        <div class="mvp-view-manager-header">
          <h2 id="task-view-manager-title" class="mvp-view-manager-heading">视图管理</h2>
          <button type="button" class="mvp-view-manager-close" aria-label="关闭视图管理" title="关闭视图管理" @click="closeViewManager({ restoreFocus: true })"><X :size="16" aria-hidden="true" /></button>
        </div>
        <div class="mvp-view-manager-items" role="list" aria-label="视图顺序">
            <div
              v-for="view in viewManagerRows"
              :key="view.id"
              class="mvp-view-manager-row"
              :class="{
                'is-hidden': view.hidden,
                'is-active': focusedViewId === view.id,
                'is-dragging': viewDragSourceId === view.id,
                'drop-before': viewDropTarget.id === view.id && viewDropTarget.position === 'before',
                'drop-after': viewDropTarget.id === view.id && viewDropTarget.position === 'after',
              }"
              role="listitem"
              :data-view-id="view.id"
              @contextmenu="openViewContextMenu($event, view)"
              @dragover="overViewDropTarget($event, view)"
              @drop="dropView($event, view)"
            >
              <button
                type="button"
                class="mvp-view-drag-handle"
                :aria-label="`拖动${view.name}调整顺序；按 Alt 加上下方向键调整`"
                title="拖动调整顺序"
                :disabled="viewManagerBusy"
                :draggable="!viewManagerBusy"
                @dragstart.stop="startViewDrag($event, view)"
                @dragend="resetViewDrag"
                @keydown.alt.up.prevent="shiftUserView(view, -1)"
                @keydown.alt.down.prevent="shiftUserView(view, 1)"
              ><GripVertical :size="17" aria-hidden="true" /></button>
              <input
                v-if="viewTabRename.id === view.id && viewTabRename.surface === 'manager'"
                :ref="(el) => { viewTabRenameInput = el; }"
                v-model="viewTabRename.value"
                class="mvp-view-manager-name-input"
                type="text"
                maxlength="60"
                :aria-label="`修改${view.name}表名`"
                :aria-invalid="Boolean(viewTabRename.error)"
                :aria-describedby="viewTabRename.error ? 'task-view-manager-rename-error' : undefined"
                :disabled="viewManagerBusy"
                data-ai-field="task.view.inline-name"
                @input="viewTabRename.error = ''"
                @keydown="handleViewTabRenameKeydown"
                @blur="saveViewTabRename()"
              />
              <button
                v-else
                type="button"
                class="mvp-view-manager-name"
                :aria-label="`切换到${view.name}视图`"
                :aria-current="focusedViewId === view.id ? 'page' : undefined"
                aria-haspopup="menu"
                :aria-expanded="viewContextMenu.viewId === view.id"
                :title="view.name"
                :disabled="loading"
                @click="handleViewTabClick($event, view)"
                @dblclick.stop.prevent="clearPendingViewTabClick(); beginViewTabRename(view, 'manager')"
                @keydown="handleViewTabMenuKeydown($event, view)"
              >{{ view.name }}</button>
              <button v-if="view.id === 'company' && workspace.capabilities.canManageCompanyPermissions" type="button" class="mvp-view-icon" aria-label="公司任务权限管理" data-ai-action="task.company.permissions" :disabled="viewManagerBusy || departmentPermissionBusy" @click="openDepartmentPermissions({ companyMode: true, canManagePermissions: workspace.capabilities.canManageCompanyPermissions })"><ShieldCheck :size="14" /></button>
              <button v-if="view.canEditView !== false && !view.fixed" type="button" class="mvp-view-icon" :aria-label="`编辑${view.name}`" title="编辑视图" :disabled="viewManagerBusy" @click="beginViewRename(view)"><Pencil :size="14" /></button>
              <button type="button" class="mvp-view-icon" :aria-label="`${view.hidden ? '显示' : '隐藏'}${view.name}`" :title="view.hidden ? '显示' : '隐藏'" :disabled="viewManagerBusy" @click="toggleUserView(view)"><EyeOff v-if="view.hidden" :size="15" /><Eye v-else :size="15" /></button>
            </div>
        </div>
        <form class="mvp-view-create" @submit.prevent="createUserView()">
          <input v-model="newViewName" maxlength="60" aria-label="新视图名称" placeholder="新视图名称" :disabled="viewManagerBusy" />
          <button type="submit" :disabled="!newViewName.trim() || viewManagerBusy" aria-label="新增视图" title="新增视图"><Plus :size="16" aria-hidden="true" /></button>
        </form>
        <p v-if="viewTabRename.error && viewTabRename.surface === 'manager'" id="task-view-manager-rename-error" class="mvp-view-manager-error" role="alert">{{ viewTabRename.error }}</p>
        <p v-if="viewManagerError" class="mvp-view-manager-error" role="alert">{{ viewManagerError }}</p>
      </div>
    </aside>

    <TaskViewEditDialog
      v-if="renderTreePermission"
      :nested="departmentPermissionNested"
      :department-mode="!departmentPermissionEditing?.companyMode"
      :company-mode="departmentPermissionEditing?.companyMode === true"
      :open="Boolean(departmentPermissionEditing)"
      :view="departmentPermissionEditing"
      :return-focus-target="treePermissionTrigger"
      :options="departmentPermissionPickerOptions"
      :busy="departmentPermissionBusy"
      :error="departmentPermissionError"
      @cancel="departmentPermissionEditing = null"
      @submit="saveDepartmentPermissions"
      @dirty-change="treePermissionDirty = $event"
    />

    <TaskViewEditDialog
      v-if="!paneMode && renderViewEdit"
      :open="Boolean(viewEditing)"
      :view="viewEditing"
      :options="viewPermissionPickerOptions"
      :busy="viewManagerBusy"
      :error="viewEditError"
      @cancel="viewEditing = null"
      @submit="saveViewEdit"
      @dirty-change="viewEditDirty = $event"
    />

    <Teleport to="body">
      <div
        v-if="viewContextMenu.viewId"
        ref="viewContextMenuRef"
        class="node-context-menu is-view-menu"
        role="menu"
        aria-label="视图操作"
        :style="{ left: `${viewContextMenu.x}px`, top: `${viewContextMenu.y}px` }"
        data-ai-surface="task.view.context-menu"
        @pointerdown.stop
        @contextmenu.prevent
        @keydown="handleViewContextMenuKeydown"
      >
        <template v-if="!splitActive">
          <button type="button" role="menuitem" data-ai-action="task.view.open-alongside" @click="openParallelFromContext">
            <Copy :size="15" aria-hidden="true" /><span>并列打开</span>
          </button>
        </template>
        <template v-else>
          <button type="button" role="menuitem" data-ai-action="task.view.open-left" @click="openViewFromContext('left')">
            <ChevronLeft :size="15" aria-hidden="true" /><span>左侧打开</span>
          </button>
          <button type="button" role="menuitem" data-ai-action="task.view.open-right" @click="openViewFromContext('right')">
            <ChevronRight :size="15" aria-hidden="true" /><span>右侧打开</span>
          </button>
        </template>
        <button v-if="!menuViewIsFixed" type="button" role="menuitem" data-ai-action="task.view.rename" @click="requestRenameViewFromMenu">
          <Pencil :size="15" aria-hidden="true" /><span>修改表名</span>
        </button>
        <button v-if="menuViewCanDelete" type="button" role="menuitem" class="danger" data-ai-action="task.view.delete" @click="requestDeleteViewFromMenu">
          <Trash2 :size="15" aria-hidden="true" /><span>删除视图</span>
        </button>
      </div>
    </Teleport>

    </template>
    <Teleport to="body">
      <div
        v-if="nodeContextMenu.open && nodeContextActionGroups.length"
        :id="nodeContextMenu.surface === 'detail' ? 'task-detail-more-menu' : undefined"
        ref="nodeContextMenuRef"
        class="node-context-menu"
        :class="{
          'is-detail-menu': nodeContextMenu.surface === 'detail',
          'is-branch-menu': nodeContextMenu.surface === 'branch',
        }"
        role="menu"
        tabindex="-1"
        :aria-label="nodeContextMenuLabel"
        :style="{ left: `${nodeContextMenu.x}px`, top: `${nodeContextMenu.y}px` }"
        :data-ai-surface="nodeContextMenu.surface === 'detail'
          ? 'task.detail.more-menu'
          : nodeContextMenu.surface === 'branch'
            ? 'task.node.branch-menu'
            : 'task.node.context-menu'"
        @pointerdown.stop
        @contextmenu.prevent
        @keydown="handleNodeContextMenuKeydown"
      >
        <div v-if="nodeContextSelectionIds.length > 1" class="node-context-selection-label" role="presentation">
          已选 {{ nodeContextSelectionIds.length }} 个节点
        </div>
        <div
          v-for="group in nodeContextActionGroups"
          :key="group.id"
          class="node-context-menu-group"
          :class="{ 'is-framed': group.framed, 'is-danger': group.tone === 'danger' }"
          :role="group.framed ? 'group' : 'none'"
          :aria-label="group.framed ? group.label : undefined"
        >
          <div
            v-for="action in group.actions"
            :key="action.id"
            class="node-context-menu-item"
            :class="{ 'is-option-row': action.options?.length }"
            role="none"
          >
            <button
              type="button"
              :role="action.id === 'cycle-toggle' ? 'menuitemcheckbox' : 'menuitem'"
              :aria-checked="action.id === 'cycle-toggle' ? action.horizon === 'long' : undefined"
              :aria-label="action.id === 'cycle-toggle' ? `切换形态，当前${action.horizon === 'long' ? '长期' : '短期'}，切换为${action.horizon === 'long' ? '短期' : '长期'}` : undefined"
              tabindex="-1"
              :class="{ danger: action.tone === 'danger' || group.tone === 'danger' }"
              :disabled="action.disabled === true || undoBusy"
              :title="action.title || undefined"
              :aria-keyshortcuts="action.shortcut || undefined"
              :data-ai-action="nodeContextMenu.surface === 'detail'
                ? `task.detail.more.${action.id}`
                : nodeContextMenu.surface === 'branch'
                  ? `task.node.branch.${action.id}`
                  : `task.node.context.${action.id}`"
              @click="runNodeContextAction(action.id)"
            >
              <component :is="action.icon" :size="15" aria-hidden="true" />
              <span>{{ action.label }}</span>
              <span v-if="action.id === 'cycle-toggle'" class="node-cycle-switch" aria-hidden="true">
                <span :class="{ active: action.horizon === 'short' }">短期</span>
                <span :class="{ active: action.horizon === 'long' }">长期</span>
              </span>
              <kbd v-if="action.shortcut && !action.options?.length" class="node-context-menu-shortcut" aria-hidden="true">{{ action.shortcut }}</kbd>
            </button>
            <button
              v-for="option in action.options || []"
              :key="option.id"
              type="button"
              role="menuitem"
              tabindex="-1"
              class="node-context-menu-option"
              :aria-label="`${action.label}：${option.label}`"
              :aria-keyshortcuts="option.shortcut || undefined"
              :disabled="option.disabled === true || undoBusy"
              :data-ai-action="`task.node.context.${option.id}.option`"
              @click="runNodeContextAction(option.id)"
            >{{ option.label }}</button>
          </div>
        </div>
      </div>
    </Teleport>


    <PlatformDetailDrawer
      :open="nodeDetailOpen && Boolean(selectedTask)"
      restore-focus-prevent-scroll
      :suspended="props.detailSuspended || Boolean(pendingDelete.type) || Boolean(pendingViewDelete) || nodeDetailDiscardConfirmOpen || discardQueuedChangesOpen || workflowActionOpen || (taskTransferOpen && !taskTransferInline) || historyOpen || detailProcessPreviewOpen"
      :close-on-backdrop="!saving && !workflowActionSaving && !taskTransferSaving"
      :close-on-escape="!saving && !workflowActionSaving && !taskTransferSaving"
      labelled-by="task-node-detail-title"
      @update:open="handleNodeDetailOpenChange"
    >
      <header class="mvp-drawer-header">
        <div class="mvp-drawer-heading">
          <span v-if="selectedTask?.isProjectionContext" class="mvp-eyebrow">任务路径</span>
          <div class="mvp-drawer-title-line">
            <h2 id="task-node-detail-title" class="is-task-title" :title="selectedTask?.content || '未命名任务'">{{ selectedTask?.content || '未命名任务' }}</h2>
          </div>
          <p v-if="selectedTask && !selectedTask.isProjectionContext && !selectedTask.detailsRedacted" class="mvp-drawer-created-at">
            <span>创建日期</span>
            <time :datetime="String(selectedTaskDetail?.createdAt || '')">{{ formatDateOnly(selectedTaskDetail?.createdAt, '未设置') }}</time>
          </p>
        </div>
        <div class="mvp-drawer-header-actions">
          <button
            v-if="!viewingOtherPersonalWork && selectedTaskDetail?.isTask !== false && selectedTaskDetail?.canViewDetails !== false && !selectedTaskDetail?.detailsRedacted && !selectedTask?.isProjectionContext"
            type="button"
            class="mvp-icon-button mvp-task-follow-button"
            :class="{ 'is-followed': selectedTaskFollow.followed }"
            :aria-label="selectedTaskFollow.followed ? '取消关注任务' : '关注任务'"
            :aria-pressed="selectedTaskFollow.followed"
            :aria-busy="selectedTaskFollow.pending"
            :disabled="selectedTaskFollow.pending || taskDetailLoading || Boolean(taskDetailError)"
            data-ai-action="task.follow.toggle"
            @click="toggleSelectedTaskFollow"
          ><Star :size="18" aria-hidden="true" /></button>
          <button
            v-if="canOpenNodeHistory"
            type="button"
            class="mvp-button"
            data-ai-action="task.history.open"
            :disabled="saving"
            @click="openNodeHistory"
          ><History :size="15" aria-hidden="true" />历史记录</button>
          <button
            v-if="selectedTask && !selectedTask.isProjectionContext && !detailTaskDraftDirty"
            type="button"
            class="mvp-button"
            data-ai-action="task.detail.more.toggle"
            aria-haspopup="menu"
            aria-controls="task-detail-more-menu"
            :aria-expanded="nodeContextMenu.open && nodeContextMenu.surface === 'detail' ? 'true' : 'false'"
            :disabled="saving"
            @click="toggleTaskDetailMoreMenu"
          >更多操作<ChevronDown :size="14" aria-hidden="true" /></button>
          <button type="button" class="mvp-icon-button" aria-label="关闭节点详情" title="关闭" :disabled="saving" @click="requestCloseNodeDetail"><X :size="17" /></button>
        </div>
      </header>

      <TaskSaveStatus :state="taskSaveState" :show-pending="false" @retry="taskSaveQueue.retry()" @discard="discardQueuedChangesOpen = true" />

      <form class="mvp-node-detail-shell" :class="{ 'is-saving': saving }" autocomplete="off" novalidate @submit.prevent>

        <fieldset ref="nodeDetailBodyRef" class="mvp-node-detail-body" :disabled="saving || undoBusy">
          <section v-if="selectedTask?.isProjectionContext || selectedTask?.detailsRedacted" class="mvp-detail-section" aria-labelledby="task-path-section-title" data-ai-surface="task.projection-context-detail">
            <header class="mvp-detail-section-heading">
              <span aria-hidden="true" />
              <h3 id="task-path-section-title">路径节点</h3>
            </header>
            <div class="mvp-node-detail-grid">
              <div class="mvp-detail-block is-wide is-task-title" data-detail-field="task-content">
                <span class="mvp-detail-label">标题</span>
                <div class="mvp-detail-title-value">
                  <p class="mvp-detail-value is-content mvp-task-title-preview">{{ selectedTask.content || '-' }}</p>
                </div>
              </div>
              <div class="mvp-editor-readonly mvp-projection-context-note is-wide" role="status">
                当前任务仅用于补全被投影任务的上级路径。详细信息未在当前视图提供，也不能在这里新增、编辑、移动或删除。
              </div>
            </div>
          </section>

          <template v-else-if="selectedTask">
            <div
              id="task-node-detail-panel-info"
              class="mvp-node-detail-tab-panel is-task-info-panel"
              role="region"
              aria-label="任务详情内容"
              :aria-busy="taskDetailLoading ? 'true' : undefined"
              tabindex="0"
            >
            <section class="mvp-detail-section" aria-label="任务信息">
              <div v-if="taskDetailError" class="mvp-task-detail-load-state is-error" role="alert">
                <span>{{ taskDetailError }}</span>
                <button type="button" class="mvp-text-button" data-ai-action="task.detail.retry" @click="loadTaskDetail(selectedTask, { force: true })">重试</button>
              </div>
              <TaskWorkflowStatusPanel
                v-if="!taskDetailLoading && !taskDetailError"
                ref="taskWorkflowStatusPanelRef"
                :suspended="props.detailSuspended || nodeDetailDiscardConfirmOpen"
                :task="selectedTaskDetail"
                :revision="workspace.revision"
                :org-revision="workspace.orgRevision"
                :disabled="detailTaskDraftDirty || saving || workflowActionSaving || taskTransferOpen || taskTransferSaving || undoBusy"
                :before-action="waitForWorkflowSaves"
                :can-direct-terminate="selectedTaskCanDirectTerminate"
                :can-request-terminate="selectedTaskCanRequestTerminate"
                actions-target="#task-detail-workflow-actions"
                @action-open-change="handleDetailWorkflowActionOpenChange"
                @dirty-change="detailWorkflowDraftDirty = $event"
                @saving-change="handleDetailWorkflowSavingChange"
                @waiting-change="handleDetailWorkflowWaitingChange"
                @item-updated="handleWorkflowItemUpdated"
                @record-created="handleWorkflowRecordCreated"
                @toast="handleWorkflowToast"
              />
              <ExternalTaskActions v-if="selectedTaskDetail?.recordOrigin === 'external' && !viewingOtherPersonalWork"
                ref="externalActionsRef" :key="selectedTaskDetail.id" :task="selectedTaskDetail" :people="allEmployees"
                :disabled="detailTaskDraftDirty || saving || props.detailSuspended"
                @busy-change="externalActionBusy = $event"
                @dirty-change="externalDraftDirty = $event"
                @updated="() => { externalActionBusy = false; refreshExternalTaskSurface(); }" />
              <div class="mvp-node-detail-grid">
                <div class="mvp-task-detail-card" data-ai-surface="task.detail.card" role="group" aria-label="任务摘要">
                  <MindMapNode v-if="detailTaskLayoutNode" :layout-node="detailTaskLayoutNode" flow-layout variant="detail"
                    :selected-id="detailNodeTitleEditing ? detailTaskLayoutNode.id : ''"
                    :context-menu-enabled="false" :branch-context-menu-enabled="false"
                    :direct-metadata-edit="nodeDetailEditing" :suppress-rename="detailNodeBusy"
                    :suppress-select="detailNodeBusy" :workflow-saving="detailNodeBusy"
                    :node-rename="detailNodeRename" :inline-meta-editor="detailNodeMetaEditor"
                    :assignee-options="taskAssigneePickerOptions" :rename-meta-saving="saving" :today="workflowDate"
                    @node-rename-start="beginDetailNodeTitleEdit" @node-rename-input="editorDraft.content = $event"
                    @node-rename-save="finishDetailNodeTitleEdit" @node-rename-cancel="cancelDetailNodeTitleEdit"
                    @node-meta-edit="handleDetailNodeMetaEdit" @node-assignee-mention-select="handleDetailNodeMention"
                    @task-complete="$event.action === 'transfer' ? openTaskTransfer($event.trigger) : openWorkflowAction($event.action, $event.trigger)"
                    @task-accept="openWorkflowAction('accepted', $event.trigger)" />
                </div>

                <div class="mvp-detail-block is-wide is-inline-meta" data-detail-field="task-labels">
                  <span class="mvp-detail-label">任务标签</span>
                  <div class="mvp-detail-meta-value">
                    <TaskLabelsInput v-if="nodeDetailEditing" v-model="editorDraft.taskLabels" v-model:pending="editorDraft.taskLabelText"
                      :disabled="detailNodeBusy || !detailTaskCanEdit || !selectedTaskDetail?.taskLabelsSupported" />
                    <TaskLabelsInput v-else :model-value="selectedTaskDetail?.taskLabels || []" readonly />
                    <p v-if="nodeDetailEditing && !selectedTaskDetail?.taskLabelsSupported" class="mvp-detail-label" role="status">当前服务暂不支持编辑任务标签</p>
                  </div>
                </div>

                <div class="mvp-detail-block is-wide" data-detail-field="task-detail">
                  <span class="mvp-detail-label mvp-task-rich-editor-label">详情</span>
                  <PlatformRichTextEditor
                    v-if="nodeDetailEditing"
                    v-model="editorDraft.detailHtml"
                    editor-id="task-detail-rich-text"
                    :disabled="detailNodeBusy || !detailTaskCanEdit"
                    :show-toolbar="false"
                    :show-paste-button="true"
                    placeholder="请输入任务详情，可直接粘贴图片"
                    aria-label="任务详情"
                    class="mvp-task-rich-editor"
                    data-ai-field="task.detail.rich-text"
                  />
                  <PlatformRichTextEditor
                    v-else-if="!taskDetailLoading && !taskDetailError"
                    :model-value="selectedTaskDetailHtml"
                    compact
                    disabled
                    :show-toolbar="false"
                    :show-paste-button="false"
                    placeholder="暂无详情"
                    aria-label="任务详情"
                    class="mvp-rich-text-readonly"
                    data-ai-surface="task.detail.rich-text"
                  />
                  <p v-else class="mvp-detail-value is-muted">任务详情暂不可用</p>
                </div>

                <div class="mvp-detail-block is-wide" data-detail-field="task-attachments">
                  <TaskAttachmentField
                    input-id="task-detail-attachments"
                    :existing-attachments="taskAttachments"
                    :pending-files="pendingTaskFiles"
                    :removed-attachment-ids="removedTaskAttachmentIds"
                    :editing="nodeDetailEditing"
                    :disabled="detailNodeBusy || (nodeDetailEditing && !detailTaskCanEdit)"
                    :uploading="taskAttachmentUploading"
                    :error="taskAttachmentError"
                    data-ai-field="task.detail.attachments"
                    @update:pending-files="pendingTaskFiles = $event"
                    @update:removed-attachment-ids="removedTaskAttachmentIds = $event"
                    @dismiss-error="dismissTaskAttachmentError"
                    @invalid="handleTaskAttachmentInvalid"
                  />
                </div>
              </div>
            </section>
              <TaskRelationsPanel
                v-if="!taskDetailLoading && !taskDetailError"
                :task-id="selectedTaskDetail.taskId || selectedTaskDetail.id"
                :read-only="viewingOtherPersonalWork"
                :subject-user-id="viewingOtherPersonalWork ? personalWorkOwnerId : ''"
                :disabled="detailTaskDraftDirty || saving || workflowActionOpen || workflowActionSaving || undoBusy"
                @open-task="openTaskDetailFromReminder"
                @busy-change="taskRelationsBusy = $event"
                @response-context="mergeResponseContext"
              />
              <TaskProcessPanel
                v-if="!taskDetailLoading && !taskDetailError"
                :task="selectedTaskDetail"
                :active="nodeDetailOpen"
                :read-only="viewingOtherPersonalWork"
                :subject-user-id="viewingOtherPersonalWork ? personalWorkOwnerId : ''"
                :disabled="detailTaskDraftDirty || saving || workflowActionOpen || workflowActionSaving || undoBusy"
                :refresh-token="taskProcessRefreshToken"
                @request-action="openWorkflowAction"
                @records-state="handleTaskProcessRecordsState"
                @preview-change="detailProcessPreviewOpen = $event"
                @response-context="mergeResponseContext"
              />
            </div>

          </template>

        </fieldset>

        <div v-if="nodeDetailSaveError" class="mvp-task-detail-load-state is-error" role="alert">{{ nodeDetailSaveError }}</div>
        <footer class="mvp-node-detail-actions">
          <template v-if="detailTaskDraftDirty || (nodeDetailEditing && saving)">
            <button type="button" class="mvp-button primary" data-ai-action="task.editor.submit" :disabled="saving || undoBusy || !detailTaskCanEdit" @click="saveNodeDetailEdit"><LoaderCircle v-if="saving" :size="15" class="mvp-spin" /><Check v-else :size="15" />{{ saving ? '保存中' : '保存' }}</button>
          </template>
          <div v-else-if="selectedTask?.isProjectionContext" class="mvp-detail-context-footer" role="status">只读路径节点</div>
          <div
            id="task-detail-workflow-actions"
            v-show="!detailTaskDraftDirty && !saving && selectedTask && !selectedTask.isProjectionContext && !selectedTask.detailsRedacted"
            class="mvp-node-detail-workflow-actions"
          >
            <button
              v-if="selectedTaskCanTransfer"
              type="button"
              class="mvp-task-transfer-action"
              aria-haspopup="dialog"
              :disabled="detailTaskDraftDirty || saving || workflowActionOpen || workflowActionSaving || taskTransferSaving || undoBusy"
              data-ai-action="task.transfer.open"
              :data-task-administrator-action="selectedTaskDetail?.taskAdministratorMode === true ? 'transfer' : undefined"
              @click="openTaskTransfer"
            ><ShieldCheck v-if="selectedTaskDetail?.taskAdministratorMode === true" :size="12" aria-label="管理员操作" />{{ selectedTaskDetail?.workflowState === 'unassigned' ? '分配' : '转交' }}</button>
          </div>
        </footer>
      </form>
    </PlatformDetailDrawer>

    <TaskSelectionActionDialog
      v-if="renderSelectionAction"
      :open="Boolean(selectionAction)" :mode="selectionAction?.mode || 'group'"
      :display-type="selectionAction?.displayType || 'label'"
      :count="selectionAction?.count || 0" :skipped-count="selectionAction?.skippedCount || 0"
      :options="batchAssigneeOptions" :department-assignment="workspace.capabilities.departmentAssignment"
      :can-edit-required-completion-date="selectionAction?.canEditRequiredCompletionDate !== false"
      :assignment-hint="batchAssignmentMixed ? '公司任务和部门／个人任务请分开设置分配对象；也可以统一清空。' : ''"
      :busy="selectionActionBusy" :error="selectionActionError"
      :blocked="selectionActionBlocked" :return-focus="selectionActionReturnFocus"
      @dirty-change="selectionActionDirty = $event" @cancel="closeSelectionAction" @submit="submitSelectionAction"
    />
    <TaskTransferDialog
      v-if="taskTransferTask"
      :open="taskTransferOpen && !taskTransferInline"
      :task="taskTransferTask"
      :options="selectedTaskTransferOptions"
      :model-value="taskTransferSelection"
      :busy="taskTransferSaving || undoBusy"
      :error="taskTransferError"
      @update:model-value="updateTaskTransferSelection"
      @cancel="closeTaskTransfer"
      @submit="submitTaskTransfer"
    />

    <TaskHistoryDrawer
      v-if="renderHistory"
      :open="historyOpen"
      :target-kind="historyTarget.kind"
      :target-id="historyTarget.id"
      :node-id="historyTarget.nodeId"
      :title="historyTarget.title"
      :subject-user-id="viewingOtherPersonalWork ? personalWorkOwnerId : ''"
      :trigger-element="historyTriggerElement"
      @close="closeNodeHistory"
      @response-context="mergeResponseContext"
    />

    <TaskArchiveSnapshot v-if="archiveSnapshotRecord" :open="Boolean(archiveSnapshotRecord)"
      :record="archiveSnapshotRecord" :owner-user-id="personalWorkOwnerId"
      :identity-key="sessionContextKey(session)"
      :read-only="viewingOtherPersonalWork" :freezing="archiveFreezing"
      @close="!archiveFreezing && (archiveSnapshotId = '')" @freeze="freezeArchiveRecord" />
    <UnsavedChangesDialog
      :open="nodeDetailDiscardConfirmOpen"
      :layer="360"
      :title="nodeDetailDiscardAction === 'close' ? '关闭并放弃修改？' : nodeDetailDiscardAction === 'navigate-location' ? '切换位置并放弃修改？' : nodeDetailDiscardAction === 'navigate' ? '切换节点并放弃修改？' : nodeDetailDiscardAction === 'select-person' ? '切换人员并放弃修改？' : '放弃本次修改？'"
      :message="nodeDetailDiscardAction === 'navigate-location' ? '当前详情中的修改尚未保存，切换任务位置后本次修改不会保留。' : nodeDetailDiscardAction === 'navigate' ? '当前详情中的修改尚未保存，切换节点后本次修改不会保留。' : nodeDetailDiscardAction === 'select-person' ? '当前详情中的修改尚未保存，切换人员后本次修改不会保留。' : '当前详情中的修改尚未保存，放弃后本次修改不会保留。'"
      cancel-text="继续编辑"
      confirm-text="确认放弃"
      @cancel="keepNodeDetailEditing"
      @confirm="discardNodeDetailChanges"
    />

    <PlatformDetailDrawer :open="editorOpen" :close-on-backdrop="!saving" :close-on-escape="!saving" labelled-by="task-mvp-editor-title" @update:open="handleTaskEditorOpenChange">
      <header class="mvp-drawer-header"><div><span class="mvp-eyebrow">发送任务</span><h2 id="task-mvp-editor-title">创建一条任务</h2></div><button type="button" class="mvp-icon-button" aria-label="关闭" title="关闭" :disabled="saving" @click="closeEditor"><X :size="17" /></button></header>
      <form class="mvp-drawer-form mvp-task-create-form" :aria-busy="saving || undoBusy ? 'true' : undefined" autocomplete="off" novalidate @submit.prevent="saveTask">
        <section class="mvp-detail-section" aria-labelledby="task-create-info-title">
          <header class="mvp-detail-section-heading"><span aria-hidden="true" /><h3 id="task-create-info-title">任务信息</h3></header>
          <div class="mvp-node-detail-grid">
            <label class="mvp-field is-wide" for="task-workspace-title"><span>标题</span><textarea id="task-workspace-title" data-ai-field="task.title" v-model="editorDraft.content" v-task-title-rows class="mvp-task-title-input" name="taskTitle" rows="1" autocomplete="off" :disabled="saving" placeholder="请输入任务标题" /></label>
            <div class="mvp-field"><label for="task-workspace-assignee">分配对象</label><ExampleDetailEditPicker v-model="taskAssigneeSelection" input-id="task-workspace-assignee" :options="taskAssigneePickerOptions" compact :disabled="saving" aria-label="分配对象" placeholder="请选择部门或人员" search-placeholder="搜索名称、ID或拼音" empty-text="暂无可选分配对象" menu-width-class="w-full" data-ai-field="task.assignee" /></div>
            <div class="mvp-field"><label for="task-workspace-start-date">开始日期</label><ExampleDateField id="task-workspace-start-date" v-model="editorDraft.startDate" name="taskStartDate" type="date" :disabled="saving" data-ai-field="task.start-date" /></div>
            <div class="mvp-field"><label for="task-workspace-estimated-completion-date">要求完成日期</label><ExampleDateField id="task-workspace-estimated-completion-date" v-model="editorDraft.estimatedCompletionDate" name="taskEstimatedCompletionDate" type="date" :disabled="saving || (editorMode === 'edit' && selectedTaskDetail?.canEditRequiredCompletionDate === false)" data-ai-field="task.estimated-completion-date" /></div>
            <div class="mvp-task-classification-grid is-wide">
            <div class="mvp-field">
              <span>任务周期</span>
              <div class="mvp-completion-confirmation-options" role="radiogroup" aria-label="任务周期" data-ai-field="task.planning-horizon">
                <label v-for="option in TASK_PLANNING_HORIZONS" :key="option.value" class="mvp-completion-confirmation-option">
                  <input v-model="editorDraft.planningHorizon" type="radio" :name="`taskCreatePlanningHorizon-${paneMode ? 'right' : 'left'}`" :value="option.value" :disabled="saving" />
                  <span>{{ option.label }}</span>
                </label>
              </div>
            </div>
            <div class="mvp-field" data-ai-field="task.completion-confirmation">
              <span>任务类型</span>
              <div class="mvp-completion-confirmation-options" role="radiogroup" aria-label="任务类型">
                <label class="mvp-completion-confirmation-option">
                  <input v-model="editorDraft.completionConfirmationRequired" type="radio" name="taskCreateCompletionConfirmation" :value="true" :disabled="saving" />
                  <span>需要确认</span>
                </label>
                <label class="mvp-completion-confirmation-option">
                  <input v-model="editorDraft.completionConfirmationRequired" type="radio" name="taskCreateCompletionConfirmation" :value="false" :disabled="saving" />
                  <span>无需确认</span>
                </label>
              </div>
              <small class="mvp-field-note">需要确认时，负责人提交完成后由发起人审核。</small>
            </div>
            </div>
            <div class="mvp-field is-wide">
              <span>任务标签</span>
              <TaskLabelsInput v-model="editorDraft.taskLabels" v-model:pending="editorDraft.taskLabelText"
                :disabled="saving || !workspace.capabilities.canEditTaskLabels" />
              <p v-if="!workspace.capabilities.canEditTaskLabels" class="mvp-detail-label" role="status">当前服务暂不支持编辑任务标签</p>
            </div>
            <div class="mvp-field is-wide"><span class="mvp-task-rich-editor-label">详情</span><PlatformRichTextEditor v-model="editorDraft.detailHtml" editor-id="task-create-rich-text" :show-toolbar="false" :show-paste-button="true" :disabled="saving" placeholder="请输入任务详情，可直接粘贴图片" aria-label="任务详情" class="mvp-task-rich-editor" data-ai-field="task.detail" /></div>
            <div class="mvp-field is-wide"><TaskAttachmentField input-id="task-create-attachments" :existing-attachments="taskAttachments" :pending-files="pendingTaskFiles" :removed-attachment-ids="removedTaskAttachmentIds" editing :disabled="saving" :uploading="taskAttachmentUploading" :error="taskAttachmentError" data-ai-field="task.attachments" @update:pending-files="pendingTaskFiles = $event" @update:removed-attachment-ids="removedTaskAttachmentIds = $event" @dismiss-error="dismissTaskAttachmentError" @invalid="handleTaskAttachmentInvalid" /></div>
          </div>
        </section>

        <section class="mvp-detail-section" aria-labelledby="task-create-other-title">
          <header class="mvp-detail-section-heading"><span aria-hidden="true" /><h3 id="task-create-other-title">其他信息</h3></header>
          <div class="mvp-node-detail-grid">
            <div class="mvp-field"><span>父任务</span><ExampleDetailEditPicker v-model="editorDraft.parentId" :options="taskParentPickerOptions" :disabled="saving" data-ai-field="task.parent" aria-label="父任务" placeholder="不作为子任务" search-placeholder="搜索任务" empty-text="暂无可选任务" menu-width-class="w-full" /><small class="mvp-field-note">选择父任务后，当前任务只能作为它的子任务。</small></div>
            <div class="mvp-field"><span>所属标签</span><ExampleDetailEditPicker v-model="editorDraft.categoryId" :options="taskCategoryPickerOptions" :disabled="saving || Boolean(editorDraft.parentId)" data-ai-field="task.category" aria-label="所属标签" :placeholder="editorDraft.categoryHidden ? '所属标签不可见' : '作为未归类任务'" search-placeholder="搜索标签" empty-text="暂无可用标签" menu-width-class="w-full" /><small class="mvp-field-note">{{ editorDraft.parentId ? '所属标签由父任务继承，不会单独提交。' : '标签仅用于组织脑图结构。' }}</small></div>
            <div class="mvp-field"><span>标签</span><ExampleDetailEditPicker v-model="editorDraft.tagId" :options="taskTagPickerOptions" :disabled="saving" data-ai-field="task.tag" aria-label="任务标签" placeholder="不绑定标签" search-placeholder="搜索标签" empty-text="暂无可用标签" menu-width-class="w-full" /></div>
            <div class="mvp-field">
              <fieldset class="mvp-choice-field"><legend>发起主体</legend><label class="mvp-radio-row"><input v-model="editorDraft.originScope" type="radio" value="company" :disabled="saving || !workspace.capabilities.canCreateCompanyTask" /><span>公司</span><small>公司负责人发出</small></label><label class="mvp-radio-row"><input v-model="editorDraft.originScope" type="radio" value="department" :disabled="saving || !workspace.capabilities.canCreateDepartmentTask" /><span>部门</span><small>以所属部门身份发出</small></label><label class="mvp-radio-row"><input v-model="editorDraft.originScope" type="radio" value="person" :disabled="saving || !workspace.capabilities.canCreatePersonalTask" /><span>个人</span><small>以个人身份发出</small></label></fieldset>
              <div v-if="editorDraft.originScope === 'department'" class="mvp-detail-subfield"><span>发起部门</span><ExampleDetailEditPicker v-model="editorDraft.originDepartmentId" :options="sendableDepartmentPickerOptions" :disabled="saving" aria-label="发起部门" placeholder="请选择部门" search-placeholder="搜索部门" empty-text="暂无可选部门" menu-width-class="w-full" /></div>
            </div>
            <fieldset class="mvp-choice-field"><legend>接收部门</legend><ExampleDetailEditPicker v-model="recipientDepartmentSelection" :options="departmentPickerOptions" :disabled="saving || editorDraft.originScope !== 'company'" multiple aria-label="接收部门" :placeholder="editorDraft.originScope === 'company' ? '请选择接收部门' : '仅公司发起的任务可发送给部门'" search-placeholder="搜索部门" empty-text="暂无部门" menu-width-class="w-full" /><p class="mvp-field-note">{{ editorDraft.originScope === 'company' ? '所选部门全员可见' : '部门和个人发起的任务只能发送给具体人员' }}</p></fieldset>
            <fieldset class="mvp-choice-field"><legend>接收人员</legend><ExampleDetailEditPicker v-model="recipientEmployeeSelection" :options="employeePickerOptions" :disabled="saving" multiple aria-label="接收人员" placeholder="请选择接收人员" search-placeholder="搜索人员" empty-text="暂无可选人员" menu-width-class="w-full" /></fieldset>
          </div>
        </section>
        <div class="mvp-drawer-actions"><button type="button" class="mvp-button" data-ai-action="task.editor.cancel" :disabled="saving || undoBusy" @click="closeEditor">取消</button><button type="submit" class="mvp-button primary" data-ai-action="task.editor.submit" :disabled="saving || undoBusy"><LoaderCircle v-if="saving" :size="15" class="mvp-spin" /><Send v-else :size="15" />{{ persistedCreateTask ? '重试保存附件' : '发送任务' }}</button></div>
      </form>
    </PlatformDetailDrawer>

    <PlatformDetailDrawer :open="categoryEditorOpen" labelled-by="task-category-editor-title" @update:open="categoryEditorOpen = $event">
      <header class="mvp-drawer-header"><div><span class="mvp-eyebrow">{{ categoryDraft.id ? '标签设置' : categoryDraft.parentId ? '新建子标签' : '新建标签' }}</span><h2 id="task-category-editor-title">{{ categoryDraft.id ? categoryDraft.name || '未命名标签' : '创建标签节点' }}</h2></div><button type="button" class="mvp-icon-button" aria-label="关闭标签编辑" title="关闭" @click="closeCategoryEditor"><X :size="17" /></button></header>
      <form class="mvp-drawer-form" autocomplete="off" novalidate @submit.prevent="saveCategory">
        <div class="mvp-editor-readonly category-rule-note"><Folder :size="15" aria-hidden="true" /><span>标签是用于组织脑图结构的纯文本目录。</span></div>
        <label class="mvp-field" for="task-category-name"><span>标签名称</span><input id="task-category-name" v-model="categoryDraft.name" data-ai-field="task.category.name" name="taskCategoryName" type="text" autocomplete="off" placeholder="请输入标签名称" /></label>
        <div class="mvp-field"><span>上级标签</span><ExampleDetailEditPicker v-model="categoryDraft.parentId" :options="categoryParentPickerOptions" data-ai-field="task.category.parent" aria-label="上级标签" :placeholder="categoryDraft.parentHidden ? '上级标签不可见' : '放在根节点下'" search-placeholder="搜索标签" empty-text="暂无可选标签" menu-width-class="w-full" /><small class="mvp-field-note">需要放到任务下面时，请在脑图中直接新增或移动标签节点。</small></div>
        <div class="mvp-drawer-actions category-drawer-actions"><button v-if="categoryDraft.id" type="button" class="mvp-button danger-ghost" data-ai-action="task.category.delete" :disabled="saving || undoBusy" @click="removeCategory(selectedCategory)"><Trash2 :size="15" />删除标签</button><span /><button type="button" class="mvp-button" data-ai-action="task.category.cancel" :disabled="undoBusy" @click="closeCategoryEditor">取消</button><button type="submit" class="mvp-button primary" data-ai-action="task.category.save" :disabled="saving || undoBusy"><LoaderCircle v-if="saving" :size="15" class="mvp-spin" /><Check v-else :size="15" />{{ categoryDraft.id ? '保存设置' : '创建标签' }}</button></div>
      </form>
    </PlatformDetailDrawer>

    <TaskWorkflowStatusPanel
      v-if="cardWorkflowTask"
      ref="cardWorkflowStatusPanelRef"
      :suspended="props.detailSuspended || nodeDetailDiscardConfirmOpen"
      :task="cardWorkflowTask"
      :revision="workspace.revision"
      :org-revision="workspace.orgRevision"
      :disabled="saving || nodeMoveBusy || cardWorkflowActionSaving || taskTransferOpen || taskTransferSaving || undoBusy"
      :before-action="waitForWorkflowSaves"
      controller-only
      :can-direct-terminate="cardWorkflowTask.availableProcessActions?.some(action => ['aborted_by_creator', 'abort_approved', 'abort_rejected'].includes(action)) === true"
      :can-request-terminate="cardWorkflowTask.availableProcessActions?.includes('abort_requested') === true"
      @action-open-change="handleCardWorkflowActionOpenChange"
      @dirty-change="cardWorkflowDraftDirty = $event"
      @saving-change="handleCardWorkflowSavingChange"
      @waiting-change="handleCardWorkflowWaitingChange"
      @item-updated="handleWorkflowItemUpdated"
      @record-created="handleWorkflowRecordCreated"
      @toast="handleWorkflowToast"
    />

    <TaskDeleteDialog
      v-if="renderTaskDelete"
      :open="pendingDelete.type === 'task-choice'"
      :preparing="deletionPreparing"
      :task="pendingDelete.target"
      :can-remove-node="canDeleteCurrentTaskNode(pendingDelete.target)"
      :has-linked-nodes="pendingDelete.target?.hasLinkedNodes === true"
      :can-delete-task="pendingDelete.target?.canDeleteTask === true"
      :node-child-count="pendingDelete.target?.nodeChildCount || 0"
      :location-count="pendingDelete.target?.locationCount || 0"
      @cancel="cancelDelete"
      @confirm="confirmTaskDeleteChoice"
    />
    <UnsavedChangesDialog
      :open="discardQueuedChangesOpen"
      title="是否放弃修改"
      :message="taskSaveState.structurePendingCount ? '撤去本地预览并重新读取服务器。已提交的移动或复制会保留；这不是撤销服务器操作。' : '放弃尚未保存的修改和排队新增的节点，已经保存成功的内容会保留。'"
      cancel-text="继续编辑"
      confirm-text="确认放弃"
      @cancel="discardQueuedChangesOpen = false"
      @confirm="discardQueuedTaskChanges"
    />
    <UnsavedChangesDialog
      :open="Boolean(pendingDelete.type) && pendingDelete.type !== 'task-choice'"
      :title="deleteDialogTitle"
      :message="deleteDialogMessage"
      cancel-text="取消"
      :confirm-disabled="deletionPreparing"
      :confirm-text="deletionPreparing ? '正在核对…' : pendingDelete.type === 'delete-selection' ? '确认删除/移除' : '确认删除'"
      @cancel="cancelDelete"
      @confirm="confirmDelete"
    />
    <TaskViewDeleteDialog
      v-if="pendingViewDelete"
      :state="pendingViewDelete"
      :busy="viewManagerBusy"
      :fallback-focus-selector="viewDeleteFocusSelector"
      @cancel="cancelViewDelete"
      @confirm="confirmViewDelete"
      @reload="loadViewDeletionPreview"
    />
  </section>
</template>

<style scoped src="./task-form-controls.css"></style>
<style scoped>
.mvp-administrator-mode-badge { display: inline-flex; align-items: center; gap: 4px; flex: none; padding: 4px 8px;
  border: 1px solid var(--task-border); border-radius: 6px; background: var(--task-surface-soft); color: var(--task-muted); font: inherit; font-size: 12px; cursor: pointer; }
.mvp-administrator-mode-badge.is-active { border-color: #fdba74; background: #fff7ed; color: #c2410c; }
.mvp-administrator-mode-badge:focus-visible { outline: 2px solid #ea580c; outline-offset: 2px; }
.mvp-administrator-mode-badge:disabled { opacity: .6; cursor: default; }
.mvp-administrator-mode-help { margin: 8px 0 0; color: var(--task-muted, #64748b); font-size: 12px; line-height: 1.7; }
.node-cycle-switch { display: inline-flex; margin-left: auto; padding: 2px; border: 1px solid var(--task-border); border-radius: 6px; background: var(--task-surface-soft); }
.node-cycle-switch > span { padding: 2px 6px; border-radius: 4px; color: var(--task-muted); font-size: 12px; }
.node-cycle-switch > span.active { color: var(--task-primary); background: var(--task-primary-soft, #eff6ff); }
.task-archive-status { position: absolute; z-index: 2; top: 48px; left: 12px; padding: 8px 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; color: #64748b; font-size: 12px; }
.task-archive-status button { margin-left: 8px; border: 0; background: none; color: #2563eb; cursor: pointer; }
.task-workspace-mvp {
  --mvp-ink: #0f172a;
  --mvp-body: #475569;
  --mvp-muted: #64748b;
  --mvp-line: #dbe3ee;
  --mvp-line-strong: #c1cedc;
  --mvp-surface: #fff;
  --mvp-soft: #f8fafc;
  --mvp-blue: #1d4ed8;
  --mvp-blue-soft: #eff6ff;
  --mvp-close-overlay: rgb(220 38 38 / 18%);
  --mvp-close-ink: #b91c1c;
  --mvp-close-line: #fca5a5;
  display: flex;
  position: relative;
  min-width: 0;
  height: 100%;
  min-height: 680px;
  overflow: hidden;
  background: #eef3f9;
  color: var(--mvp-ink);
  font-family: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
}
@media (min-width: 768px) {
  /* Let the canvas shrink inside the desktop viewport; keep the bottom view bar visible. */
  .task-workspace-mvp { min-height: 0; }
}
.mvp-workspace-content { display: flex; flex: 1; min-width: 0; min-height: 0; flex-direction: column; overflow: hidden; }
.task-workspace-mvp.is-detail-only { display: contents; }
.task-workspace-mvp.has-split-detail { box-sizing: border-box; padding-right: min(400px, 34vw); }
:global(body.task-split-detail-open .platform-detail-drawer-root[aria-labelledby="task-node-detail-title"]) { pointer-events: none; }
:global(body.task-split-detail-open .platform-detail-drawer-root[aria-labelledby="task-node-detail-title"] .platform-detail-drawer-backdrop) { background: transparent; pointer-events: none; }
:global(body.task-split-detail-open .platform-detail-drawer-root[aria-labelledby="task-node-detail-title"] .platform-detail-drawer-panel) { width: min(400px, 34vw); pointer-events: auto; }
:global(body.task-split-detail-open .platform-detail-drawer-root[aria-labelledby="task-node-detail-title"] .mvp-task-timeline-grid) { grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 12px; row-gap: 8px; }
.mvp-workspace-content.is-split {
  display: grid;
  grid-template-columns: minmax(0, calc(var(--mvp-split-left) - 3px)) 6px minmax(0, 1fr);
  grid-template-rows: 40px 40px minmax(0, 1fr) 38px;
}
.is-split > .mvp-header { grid-column: 1 / -1; grid-row: 1; }
.is-split > .mvp-action-bar { grid-column: 1; grid-row: 2; }
.is-split > .mvp-workspace-grid { grid-column: 1; grid-row: 3; }
.is-split > .mvp-view-bar { grid-column: 1 / -1; grid-row: 4; }
.is-split > .mvp-error { position: absolute; z-index: 12; top: 80px; left: 0; max-width: var(--mvp-split-left); }
.is-split > .mvp-loading { grid-column: 1; grid-row: 3; }
.mvp-split-secondary { grid-column: 3; grid-row: 2 / 4; min-height: 0; border-left: 1px solid var(--mvp-line); }
.mvp-split-secondary > .mvp-workspace-content { min-height: 0; }
.mvp-split-secondary .mvp-action-bar { gap: 5px; padding-right: 8px; padding-left: 8px; }
.mvp-split-divider { z-index: 2; display: flex; grid-column: 2; grid-row: 2 / 4; align-items: center; justify-content: center; border-right: 1px solid var(--mvp-line); border-left: 1px solid var(--mvp-line); background: #f1f5f9; cursor: col-resize; touch-action: none; }
.mvp-split-divider > span { width: 2px; height: 34px; border-radius: 2px; background: #94a3b8; }
.mvp-split-divider:hover, .mvp-split-divider:focus-visible { outline: 0; background: #dbeafe; }
.mvp-split-divider:hover > span, .mvp-split-divider:focus-visible > span { background: #2563eb; }
.mvp-split-close-preview { z-index: 20; display: flex; grid-column: 3; grid-row: 2 / 4; min-width: 0; min-height: 0; align-items: center; justify-content: center; background: var(--mvp-close-overlay); color: var(--mvp-close-ink); box-shadow: inset 0 0 0 2px var(--mvp-close-line); pointer-events: none; }
.mvp-split-close-preview.is-left { grid-column: 1; }
.mvp-split-close-preview > span { display: inline-flex; align-items: center; gap: 8px; border: 1px solid var(--mvp-close-line); border-radius: 8px; background: var(--mvp-surface); padding: 10px 14px; font-size: 14px; font-weight: 600; white-space: nowrap; }
:global(body.task-split-resizing) { cursor: col-resize !important; user-select: none !important; }
.mvp-split-pane-heading { box-sizing: border-box; display: flex; height: 32px; flex: 0 0 32px; align-items: center; justify-content: space-between; gap: 8px; border-bottom: 1px solid var(--mvp-line); background: #f8fafc; padding: 0 9px 0 13px; color: #64748b; font-size: 12px; }
.mvp-split-pane-heading.is-focused { box-shadow: inset 3px 0 #2563eb; color: #1d4ed8; }
.mvp-split-pane-name { min-width: 0; overflow: hidden; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.mvp-split-pane-close { display: inline-flex; width: 25px; height: 25px; flex: 0 0 25px; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: transparent; color: #64748b; cursor: pointer; }
.mvp-split-pane-close:hover, .mvp-split-pane-close:focus-visible { outline: 0; background: #e2e8f0; color: #0f172a; }

.mvp-header { display: flex; flex: 0 0 40px; align-items: center; border-bottom: 1px solid var(--mvp-line); background: var(--mvp-surface); padding: 0 12px; }
.mvp-content-tabs, .mvp-content-tabs [role="tablist"] { display: flex; min-width: 0; align-items: center; gap: 8px; }
.mvp-content-tab { display: inline-flex; height: 28px; flex: 0 0 auto; align-items: center; border: 0; border-radius: 6px; background: #f1f5f9; padding: 0 10px; color: #475569; cursor: pointer; font-size: 13px; font-weight: 600; letter-spacing: 0; line-height: 20px; white-space: nowrap; transition: background-color 160ms ease, color 160ms ease; }
.mvp-content-tab:hover { background: #e2e8f0; color: #334155; }
.mvp-content-tab.active { background: #0f172a; color: #fff; }
.mvp-content-tab:focus-visible { outline: 2px solid #93c5fd; outline-offset: 2px; }
.mvp-view-bar { --mvp-view-tab-base-width: 80px; position: relative; display: flex; min-width: 0; height: 38px; flex: 0 0 38px; align-items: stretch; gap: 2px; border-top: 1px solid var(--mvp-line); background: #f7f7f8; padding: 0 12px; }
.mvp-view-list { display: flex; flex: 1; min-width: 0; align-items: center; gap: 6px; overflow-x: auto; overflow-y: hidden; scrollbar-width: none; -ms-overflow-style: none; }
.mvp-view-list::-webkit-scrollbar { display: none; width: 0; height: 0; }
.mvp-view-list.is-dragging, .mvp-view-list.is-dragging .mvp-view-tab { cursor: grabbing; }
.mvp-view-tab, .mvp-view-add, .mvp-view-tab-input { display: inline-flex; height: 30px; flex: 0 0 var(--mvp-view-tab-base-width); align-items: center; justify-content: center; border: 1px solid var(--mvp-line); border-radius: 4px; background: var(--mvp-surface); padding: 0 8px; color: var(--mvp-muted); cursor: pointer; font: inherit; font-size: 12px; font-weight: 550; }
.mvp-view-tab { box-sizing: border-box; width: max-content; min-width: var(--mvp-view-tab-base-width); max-width: calc(var(--mvp-view-tab-base-width) * 3); flex: 0 0 auto; }
.mvp-view-tab-label { display: block; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; user-select: none; }
.mvp-view-tab.active { border-color: var(--mvp-blue); background: var(--mvp-blue-soft); color: var(--mvp-blue); font-weight: 650; }
.mvp-view-tab:hover:not(:disabled):not(.active) { border-color: var(--mvp-blue); color: var(--mvp-blue); }
.mvp-view-tab:focus-visible { outline: 2px solid var(--mvp-blue); outline-offset: 2px; }
.mvp-view-tab:disabled { cursor: default; opacity: .5; }
.mvp-view-add { position: sticky; right: 0; z-index: 1; box-sizing: border-box; width: 30px; flex: 0 0 30px; padding: 0; color: var(--mvp-blue); }
.mvp-view-add:hover:not(:disabled) { border-color: var(--mvp-blue); background: var(--mvp-blue-soft); }
.mvp-view-add:focus-visible { outline: 2px solid var(--mvp-blue); outline-offset: 2px; }
.mvp-view-add:disabled { cursor: default; opacity: .5; }
.mvp-view-tab-input { min-width: 0; border-color: var(--mvp-blue); background: var(--mvp-surface); padding: 0 6px; color: var(--mvp-ink); cursor: text; font-weight: 400; text-align: left; }
.mvp-view-tab-input:focus-visible { outline: 2px solid var(--mvp-blue); outline-offset: 2px; }
.mvp-view-tab-input[aria-invalid="true"] { border-color: #dc2626; }
.mvp-view-tab-error { position: absolute; bottom: calc(100% + 6px); left: 12px; z-index: 20; max-width: 260px; margin: 0; border: 1px solid #fecaca; border-radius: 4px; background: #fff; padding: 6px 9px; color: #b91c1c; font-size: 12px; box-shadow: 0 4px 12px rgb(15 23 42 / 10%); }
.mvp-view-manager-anchor { display: flex; align-items: center; flex: 0 0 auto; margin-left: auto; }
.mvp-view-manage-trigger { display: inline-flex; align-items: center; gap: 6px; border: 0; background: transparent; color: var(--mvp-muted); padding: 5px 10px; font: inherit; font-size: 12px; cursor: pointer; }
.mvp-view-manage-trigger:hover, .mvp-view-manage-trigger.is-open { background: var(--mvp-blue-soft); color: var(--mvp-blue); }
.mvp-view-manage-trigger.is-open { font-weight: 650; }
.mvp-view-manage-trigger:focus-visible { outline: 2px solid var(--mvp-blue); outline-offset: -2px; }
.mvp-view-scroll-controls { box-sizing: border-box; display: flex; width: 56px; flex: 0 0 56px; align-items: center; gap: 2px; border-right: 1px solid var(--mvp-line-strong); padding-right: 5px; }
.mvp-view-scroll-controls button { display: inline-flex; width: 24px; height: 26px; flex: 0 0 24px; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: transparent; padding: 0; color: var(--mvp-body); cursor: pointer; }
.mvp-view-scroll-controls button:hover:not(:disabled) { background: var(--mvp-blue-soft); color: var(--mvp-blue); }
.mvp-view-scroll-controls button:focus-visible { outline: 2px solid var(--mvp-blue); outline-offset: 2px; }
.mvp-view-scroll-controls button:disabled { color: #b7c2cf; cursor: default; }
.mvp-view-manager-panel { position: relative; width: 0; min-width: 0; height: 100%; flex: 0 0 auto; overflow: hidden; background: var(--mvp-surface); transition: width 220ms cubic-bezier(0.16, 1, 0.3, 1); }
.mvp-view-manager-panel.is-open { width: 320px; border-left: 1px solid var(--mvp-line); box-shadow: -6px 0 20px rgb(15 23 42 / 6%); }
.mvp-view-manager { display: flex; width: 320px; height: 100%; min-height: 0; flex-direction: column; background: var(--mvp-surface); padding: 18px 14px 14px; color: var(--mvp-ink); }
.mvp-view-manager-header { display: flex; height: 36px; flex: 0 0 36px; align-items: flex-start; justify-content: space-between; border-bottom: 1px solid var(--mvp-line); padding: 0 0 6px 2px; }
.mvp-view-manager-heading { margin: 0; font-size: 14px; font-weight: 650; line-height: 28px; }
.mvp-view-manager-close { display: inline-flex; width: 28px; height: 28px; flex: 0 0 28px; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: transparent; padding: 0; color: var(--mvp-muted); cursor: pointer; }
.mvp-view-manager-close:hover { background: var(--mvp-blue-soft); color: var(--mvp-blue); }
.mvp-view-manager-close:focus-visible { outline: 2px solid var(--mvp-blue); outline-offset: -2px; }
.mvp-view-manager-items { flex: 1; min-height: 0; overflow-y: auto; padding-top: 7px; }
.mvp-view-manager-row { position: relative; display: flex; align-items: center; gap: 4px; min-height: 44px; border-bottom: 1px solid var(--mvp-line); padding: 0 2px; }
.mvp-view-manager-row.is-active { background: var(--mvp-blue-soft); box-shadow: inset 2px 0 0 var(--mvp-blue); }
.mvp-view-manager-row.is-hidden .mvp-view-manager-name { color: #94a3b8; }
.mvp-view-manager-row.is-active .mvp-view-manager-name { color: var(--mvp-blue); font-weight: 650; }
.mvp-view-manager-row.is-dragging { background: var(--mvp-blue-soft); opacity: .6; }
.mvp-view-manager-row.drop-before::before, .mvp-view-manager-row.drop-after::after { position: absolute; right: 0; left: 0; height: 2px; background: var(--mvp-blue); content: ""; }
.mvp-view-manager-row.drop-before::before { top: -1px; }
.mvp-view-manager-row.drop-after::after { bottom: -1px; }
.mvp-view-drag-handle { display: inline-flex; width: 25px; height: 30px; flex: 0 0 25px; align-items: center; justify-content: center; border: 0; border-radius: 4px; background: transparent; color: #94a3b8; cursor: grab; }
.mvp-view-drag-handle:hover:not(:disabled), .mvp-view-drag-handle:focus-visible { background: var(--mvp-blue-soft); color: var(--mvp-blue); }
.mvp-view-drag-handle:disabled { cursor: default; opacity: .4; }
.mvp-view-manager-name { flex: 1; min-width: 0; height: 34px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; border: 0; border-radius: 4px; background: transparent; padding: 0 0 0 2px; color: var(--mvp-ink); cursor: pointer; font: inherit; font-size: 13px; text-align: left; }
.mvp-view-manager-name:hover:not(:disabled) { color: var(--mvp-blue); }
.mvp-view-manager-name:focus-visible { outline: 2px solid var(--mvp-blue); outline-offset: -2px; }
.mvp-view-manager-name:disabled { cursor: default; }
.mvp-view-manager-name-input { box-sizing: border-box; flex: 1; min-width: 0; height: 32px; border: 1px solid var(--mvp-blue); border-radius: 4px; background: var(--mvp-surface); padding: 0 2px; color: var(--mvp-ink); font: inherit; font-size: 13px; text-align: left; }
.mvp-view-manager-name-input:focus-visible { outline: 2px solid var(--mvp-blue); outline-offset: 2px; }
.mvp-view-manager-name-input[aria-invalid="true"] { border-color: #dc2626; }
.mvp-view-icon { display: inline-flex; align-items: center; justify-content: center; flex: 0 0 26px; height: 26px; border: 0; border-radius: 4px; background: transparent; color: var(--mvp-muted); cursor: pointer; }
.mvp-view-icon:hover:not(:disabled) { background: #edf3fb; color: var(--mvp-blue); }
.mvp-view-icon:disabled { opacity: .35; cursor: default; }
.mvp-view-create { display: flex; gap: 6px; padding-top: 10px; }
.mvp-view-create input { flex: 1; min-width: 0; height: 30px; border: 1px solid var(--mvp-line); border-radius: 4px; background: #fff; padding: 0 8px; font: inherit; font-size: 12px; }
.mvp-view-create button { display: inline-flex; align-items: center; justify-content: center; width: 32px; border: 1px solid var(--mvp-line); border-radius: 4px; background: #fff; color: var(--mvp-blue); cursor: pointer; }
.mvp-view-create button:disabled { opacity: .5; cursor: default; }
.mvp-view-manager-error { margin: 7px 2px 0; color: #b42318; font-size: 12px; }
@media (prefers-reduced-motion: reduce) { .mvp-view-manager-panel { transition: none; } }
.mvp-drawer-header h2 { margin: 0; }
.mvp-action-bar { display: flex; flex: 0 0 40px; align-items: center; justify-content: flex-end; gap: 8px; border-bottom: 1px solid var(--mvp-line); background: var(--mvp-surface); padding: 4px 16px; }
.mvp-mindmap-search-shell { position: relative; display: flex; flex: 0 0 auto; align-items: center; }
.mvp-button.mvp-mindmap-search-trigger { height: 30px; border-color: var(--task-control-border); padding: 0 10px; }
.mvp-button.mvp-mindmap-search-trigger.is-open { border-color: #93c5fd; background: var(--mvp-blue-soft); color: #2563eb; }
.mvp-mindmap-popover { --mindmap-popover-width: 336px; --mindmap-popover-height: 45px; --mindmap-search-control-size: 30px; position: absolute; z-index: 20; top: calc(100% + 8px); right: 0; display: flex; width: var(--mindmap-popover-width); min-width: var(--mindmap-popover-width); height: var(--mindmap-popover-height); align-items: center; gap: 5px; border: 1px solid var(--task-control-border); border-radius: 6px; background: var(--mvp-surface); padding: 0 7px; color: var(--mvp-muted); box-shadow: 0 8px 20px rgb(15 23 42 / 14%); transition: border-color 140ms ease, box-shadow 140ms ease; }
.mvp-mindmap-popover:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(96 165 250 / 16%), 0 8px 20px rgb(15 23 42 / 14%); }
.mvp-mindmap-search > svg { flex: 0 0 auto; }
.mvp-mindmap-search input[type="search"] { width: 100%; min-width: 0; height: calc(var(--mindmap-popover-height) - 4px); border: 0; outline: 0; background: transparent; padding: 0; color: #334155; font-size: 12px; font-weight: 500; line-height: 20px; }
.mvp-mindmap-search input[type="search"]::placeholder { color: #94a3b8; }
.mvp-mindmap-search input[type="search"]::-webkit-search-cancel-button { display: none; }
.mvp-mindmap-search-counter { min-width: 44px; flex: 0 0 44px; color: var(--mvp-muted); font-size: 11px; font-variant-numeric: tabular-nums; line-height: 20px; text-align: center; white-space: nowrap; }
.mvp-mindmap-search-counter.has-no-results { color: var(--task-danger); }
.mvp-mindmap-search-control { display: inline-flex; width: var(--mindmap-search-control-size); height: var(--mindmap-search-control-size); flex: 0 0 var(--mindmap-search-control-size); align-items: center; justify-content: center; border: 0; border-radius: 5px; background: transparent; padding: 0; color: var(--mvp-muted); cursor: pointer; }
.mvp-mindmap-search-control:hover:not(:disabled) { background: var(--mvp-soft); color: var(--mvp-ink); }
.mvp-mindmap-search-control:focus-visible { outline: 2px solid #93c5fd; outline-offset: 1px; }
.mvp-mindmap-search-control:disabled { cursor: default; opacity: .35; }
.mvp-mindmap-setting-option { display: flex; min-width: 0; min-height: 40px; align-items: center; gap: 10px; padding: 0 10px; border-radius: 6px; color: var(--task-text); cursor: pointer; font-size: 13px; line-height: 20px; }
.mvp-mindmap-setting-option:hover { background: var(--task-surface-soft); }
.mvp-mindmap-setting-option:has(input:disabled) { cursor: default; color: var(--task-muted); }
.mvp-mindmap-setting-option input { width: 14px; height: 14px; flex: 0 0 14px; margin: 0; accent-color: var(--task-primary); cursor: pointer; }
.mvp-mindmap-setting-group { display: grid; min-width: 0; min-inline-size: 0; grid-template-columns: minmax(0, 1fr); gap: 2px; margin: 0; border: 0; padding: 0; }
.mvp-tree-canvas-controls { position: absolute; z-index: 10; top: 12px; right: 16px; display: flex; max-width: calc(100% - 32px); flex-direction: column; align-items: flex-end; gap: 8px; pointer-events: none; }
.mvp-tree-canvas-controls > * { pointer-events: auto; }
.mvp-history-controls { display: inline-flex; align-items: center; gap: 2px; }
.mvp-history-button { color: var(--mvp-ink); }
.mvp-history-button:disabled { color: var(--mvp-muted); opacity: .45; }
.mvp-history-button:is(:hover, :focus-visible):not(:disabled) { color: #ea580c; border-color: #fed7aa; background: #fff7ed; }
.mvp-error { display: flex; min-height: 42px; flex: 0 0 auto; align-items: center; gap: 8px; border-bottom: 1px solid #fecdd3; background: #fff1f2; padding: 8px 16px; color: #be123c; font-size: 13px; font-weight: 500; line-height: 20px; }
.mvp-error > span { min-width: 0; flex: 1; }
.mvp-error .mvp-icon-button { width: 28px; height: 28px; border-color: transparent; background: transparent; color: inherit; }
.mvp-loading { display: flex; flex: 1; align-items: center; justify-content: center; gap: 9px; color: var(--mvp-muted); font-size: 13px; }
.mvp-spin { animation: mvp-spin 900ms linear infinite; }
@keyframes mvp-spin { to { transform: rotate(360deg); } }
.mvp-workspace-grid { display: grid; min-width: 0; min-height: 0; flex: 1; grid-template-columns: minmax(0, 1fr) auto; overflow: hidden; }
.mvp-workspace-grid:has(> .task-pool-shell){container-type:inline-size}
.mvp-workspace-grid > :deep(.task-pool-shell.is-department){--pool-width:min(var(--pool-default-width), max(192px, 45cqw))}
.department-pool-heading { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 12px; font-size: 14px; }
.department-pool-heading strong { flex: none; font-weight: 600; color: var(--mvp-ink); }
.department-pool-picker { position: relative; flex: none; width: calc(8em + 62px); margin-left: auto; font-size: 13px; }
.department-pool-picker select { box-sizing: border-box; width: 100%; height: 34px; appearance: none; border: 1px solid var(--mvp-line); border-radius: 6px; background: var(--mvp-surface); color: var(--mvp-ink); font: inherit; line-height: 20px; padding: 0 28px 0 32px; cursor: pointer; }
.department-pool-picker select:hover { border-color: #bfdbfe; background: #f8fafc; }
.department-pool-picker select:focus-visible { outline: 2px solid var(--mvp-blue, #2563eb); outline-offset: 2px; }
.department-pool-picker-icon, .department-pool-picker-chevron { position: absolute; top: 50%; transform: translateY(-50%); pointer-events: none; color: var(--mvp-muted); }
.department-pool-picker-icon { left: 10px; }
.department-pool-picker-chevron { right: 9px; }
.mvp-timeline-panel { display: flex; min-width: 0; min-height: 0; flex: 1; overflow: hidden; background: #f7f7f8; }
.mvp-collection-panel { min-width: 0; min-height: 0; flex: 1; }
.mvp-eyebrow { display: block; color: var(--mvp-muted); font-size: 10px; font-weight: 800; letter-spacing: 0; line-height: 15px; text-transform: uppercase; }
.mvp-tree-panel { display: flex; min-width: 0; min-height: 0; flex-direction: column; background: #f7f7f8; }
.mvp-tree-canvas { position: relative; min-height: 0; flex: 1; overflow: hidden; }.mvp-tree-canvas :deep(.mind-canvas) { width: 100%; height: 100%; }
.mvp-recipient-pills { display: flex; min-height: 28px; flex-wrap: wrap; align-items: center; gap: 6px; }
.mvp-recipient-pills span { border: 1px solid #dbeafe; border-radius: 6px; background: #eff6ff; padding: 4px 7px; color: #1d4ed8; font-size: 11px; font-weight: 600; line-height: 16px; }
.mvp-recipient-pills small { color: #94a3b8; font-size: 12px; line-height: 20px; }
.mvp-empty { display: flex; min-height: 180px; align-items: center; justify-content: center; gap: 7px; color: #94a3b8; flex-direction: column; font-size: 12px; font-weight: 500; text-align: center; }.mvp-empty strong { color: #475569; font-size: 13px; font-weight: 600; }.mvp-empty.compact { min-height: 130px; }.mvp-empty.tree-empty { position: absolute; inset: 0; }
.mvp-editor-readonly { margin: 0 0 13px; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; padding: 8px 9px; color: #1d4ed8; font-size: 11px; line-height: 17px; }
.mvp-choice-field { border: 0; padding: 0; }
.mvp-field-note { display: block; margin: 6px 0 8px; color: #94a3b8; font-size: 11px; font-weight: 500; line-height: 16px; }
.mvp-check-row,
.mvp-radio-row { display: flex; min-height: 32px; align-items: center; gap: 7px; border-radius: 5px; padding: 4px 6px; color: #475569; font-size: 12px; font-weight: 500; }
.mvp-check-row:hover,
.mvp-radio-row:hover { background: #f8fafc; }
.mvp-check-row:has(input:disabled),
.mvp-radio-row:has(input:disabled) { cursor: not-allowed; opacity: .62; }
.mvp-check-row input,
.mvp-radio-row input { width: 16px; height: 16px; flex: 0 0 auto; margin: 0; accent-color: #2563eb; }
.mvp-check-row span,
.mvp-radio-row span { min-width: 0; flex: 1; }
.mvp-check-row small,
.mvp-radio-row small { color: #94a3b8; font-size: 11px; }
.mvp-form-actions,
.mvp-drawer-actions { display: flex; align-items: center; gap: 8px; border-top: 1px solid #e2e8f0; padding-top: 13px; }
.mvp-form-actions > span { flex: 1; }
.mvp-muted { padding: 10px 4px 8px; color: #94a3b8; font-size: 12px; font-weight: 600; text-align: center; }
.mvp-drawer-header { display: flex; position: relative; z-index: 2; flex: 0 0 auto; align-items: flex-start; justify-content: space-between; gap: 16px; border-bottom: 1px solid #f3f4f6; background: #fff; padding: 20px 24px; box-shadow: 0 4px 20px -8px rgb(0 0 0 / 5%); }
.mvp-drawer-heading { min-width: 0; flex: 1; }
.mvp-drawer-header-actions { display: flex; flex: 0 0 auto; align-items: center; gap: 8px; }
.mvp-task-follow-button.is-followed { color: #2563eb; }
.mvp-task-follow-button.is-followed > svg { fill: #dbeafe; }
.mvp-drawer-title-line { display: flex; min-width: 0; align-items: center; gap: 8px; margin-top: 1px; }
.mvp-drawer-header h2 { min-width: 0; overflow: hidden; color: #111827; font-size: 16px; font-weight: 700; line-height: 20px; text-overflow: ellipsis; white-space: nowrap; }
.mvp-drawer-header h2.is-task-title { font-size: 20px; line-height: 28px; }
.mvp-drawer-created-at { display: flex; align-items: center; gap: 8px; margin: 4px 0 0; color: #94a3b8; font-size: 12px; font-weight: 400; line-height: 18px; }
.mvp-drawer-created-at time { color: #64748b; }
.mvp-detail-mode-badge { flex: 0 0 auto; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; padding: 2px 7px; color: #2563eb; font-size: 11px; font-weight: 700; line-height: 16px; }
.mvp-drawer-header .mvp-icon-button,
.mvp-drawer-header .mvp-icon-button:hover:not(:disabled) { border-color: transparent; background: #f3f4f6; color: #374151; }
.mvp-node-detail-shell { display: flex; min-height: 0; flex: 1; flex-direction: column; }
.mvp-node-detail-workflow-actions { display: flex; min-width: 0; flex: 0 1 auto; flex-wrap: wrap; align-items: center; justify-content: center; gap: 8px; }
.mvp-node-detail-workflow-actions:empty { display: none; }
.mvp-task-transfer-action { display: inline-flex; height: 36px; flex: 0 0 auto; align-items: center; justify-content: center; gap: 4px; border: 1px solid var(--task-action-transfer); border-radius: 6px; background: var(--task-action-transfer); padding: 0 12px; color: #fff; font-size: 12px; font-weight: 600; line-height: 18px; white-space: nowrap; transition: border-color 150ms ease, background-color 150ms ease, color 150ms ease; }
.mvp-task-transfer-action:hover:not(:disabled) { background: color-mix(in srgb, var(--task-action-transfer) 88%, #000); }
.mvp-task-transfer-action:focus-visible { outline: 2px solid var(--task-action-transfer); outline-offset: 2px; }
.mvp-task-transfer-action:disabled { cursor: not-allowed; opacity: .48; }
.mvp-node-detail-body { --mvp-ink: #0f172a; --mvp-muted: #64748b; display: flex; min-width: 0; min-height: 0; flex: 1; flex-direction: column; gap: 16px; overflow: auto; margin: 0; border: 0; background: #f6f7f9; padding: 12px 24px 24px; scrollbar-color: #cbd5e1 transparent; scrollbar-width: thin; }
.mvp-node-detail-body::-webkit-scrollbar { width: 6px; }
.mvp-node-detail-body::-webkit-scrollbar-track { background: transparent; }
.mvp-node-detail-body::-webkit-scrollbar-thumb { border-radius: 3px; background: #cbd5e1; }
.mvp-node-detail-shell.is-saving .mvp-node-detail-body { cursor: progress; }
.mvp-node-detail-tab-panel { min-width: 0; outline: 0; }
.mvp-node-detail-tab-panel.is-task-info-panel { display: grid; gap: 16px; }
.mvp-node-detail-tab-panel:focus-visible { border-radius: 8px; outline: 2px solid #93c5fd; outline-offset: 2px; }
.mvp-task-process-empty { display: flex; min-height: 240px; align-items: center; justify-content: center; }
.mvp-task-process-empty .mvp-detail-value { margin: 0; }
.mvp-detail-section { border: 1px solid #e5e7eb; border-radius: 8px; background: #fff; padding: 20px; box-shadow: 0 1px 3px rgb(15 23 42 / 5%); }
.mvp-detail-section-heading { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
.mvp-detail-section-heading > span { width: 4px; height: 14px; flex: 0 0 4px; border-radius: 2px; background: #2563eb; }
.mvp-detail-section-heading h3 { margin: 0; color: #111827; font-size: 13px; font-weight: 600; line-height: 18px; }
.mvp-node-detail-grid { --detail-column-gap: 32px; --detail-row-gap: 12px; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--detail-column-gap); row-gap: var(--detail-row-gap); }
.mvp-node-detail-grid .mvp-detail-block.is-wide { grid-column: 1 / -1; }
.mvp-task-detail-card { grid-column: 1 / -1; min-width: 0; }
.mvp-task-timeline-grid { display: grid; min-width: 0; grid-column: 1 / -1; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }
.mvp-task-timeline-grid .mvp-detail-block { min-height: 58px; }
.mvp-task-timeline-grid .mvp-detail-meta-value { justify-content: flex-start; }
.mvp-task-timeline-grid .mvp-detail-meta-value > .mvp-detail-value { text-align: left; }
.mvp-task-timeline-grid .mvp-detail-meta-control { width: 100%; margin-left: 0; }
.mvp-detail-block { min-width: 0; border-bottom: 1px solid #f3f4f6; padding: 8px 0; }
.mvp-detail-label { display: block; margin-bottom: 4px; color: #9ca3af; font-size: 12px; font-weight: 500; line-height: 16px; }
.mvp-detail-value { min-width: 0; margin: 0; color: #1f2937; font-size: 14px; font-weight: 600; line-height: 22px; overflow-wrap: anywhere; }
.mvp-detail-value.is-content { font-weight: 500; white-space: pre-wrap; }
.mvp-detail-title-value { display: flex; min-width: 0; justify-content: flex-start; }
.mvp-detail-value.is-content.mvp-task-title-preview { display: -webkit-box; width: 100%; max-height: 66px; overflow: hidden; font-size: 14px; font-weight: 400; line-height: 22px; text-align: left; text-overflow: ellipsis; -webkit-box-orient: vertical; -webkit-line-clamp: 3; line-clamp: 3; }
.mvp-detail-value.is-muted { color: #94a3b8; font-weight: 500; }
.mvp-detail-value.is-plain { font-weight: 400; }
.mvp-detail-block.is-inline-meta { display: grid; min-height: 42px; grid-template-columns: max-content minmax(0, 1fr); align-items: center; column-gap: 12px; }
.mvp-detail-block.is-inline-meta .mvp-detail-label { margin-bottom: 0; white-space: nowrap; }
.mvp-detail-meta-value { display: flex; min-width: 0; align-items: center; justify-content: flex-end; }
.mvp-detail-meta-control { width: min(100%, 224px); min-width: 0; margin-left: auto; }
.mvp-detail-meta-value > .mvp-detail-value { text-align: right; }
.mvp-task-party-chip { display: inline-flex; min-width: 0; max-width: 100%; align-items: center; gap: 4px; border: 1px solid #d7dee8; border-radius: 6px; background: #f8fafc; padding: 2px 6px; color: #64748b; font-size: 12px; font-weight: 700; line-height: 18px; }
.mvp-task-party-chip > svg { flex: 0 0 auto; }
.mvp-task-party-chip > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mvp-task-party-chip.is-employee { border-color: #dbeafe; background: #eff6ff; color: #2563eb; }
.mvp-task-party-chip.is-department { border-color: #fed7aa; background: #fff7ed; color: #c2410c; }
.mvp-completion-confirmation-value { min-height: 30px; }
.mvp-completion-confirmation-options { display: flex; min-width: 0; flex-wrap: wrap; align-items: center; gap: 6px; }
.mvp-completion-confirmation-option { display: inline-flex; position: relative; height: 28px; flex: 0 0 auto; align-items: center; justify-content: center; border: 1px solid #d7dee8; border-radius: 6px; background: #fff; padding: 0 9px; color: #64748b; cursor: pointer; font-size: 12px; font-weight: 600; line-height: 18px; }
.mvp-completion-confirmation-option input { position: absolute; width: 1px; height: 1px; overflow: hidden; opacity: 0; pointer-events: none; }
.mvp-completion-confirmation-option:hover { border-color: #93c5fd; color: #1d4ed8; }
.mvp-completion-confirmation-option:has(input:checked) { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.mvp-completion-confirmation-option:focus-within { outline: 2px solid #93c5fd; outline-offset: 2px; }
.mvp-completion-confirmation-option:has(input:disabled) { cursor: not-allowed; opacity: .55; }
.mvp-completion-confirmation-option:has(input:disabled):hover { border-color: #d7dee8; color: #64748b; }
.mvp-completion-confirmation-note { color: #94a3b8; font-size: 11px; font-weight: 500; line-height: 16px; }
.mvp-completion-confirmation-badge { display: inline-flex; min-height: 26px; align-items: center; border: 1px solid #d7dee8; border-radius: 6px; background: #f8fafc; padding: 2px 8px; color: #475569; font-size: 12px; font-weight: 600; line-height: 20px; }
.mvp-task-workflow-state-badge { display: inline-flex; min-height: 25px; max-width: 100%; align-items: center; overflow: hidden; border: 1px solid #d7dee8; border-radius: 6px; background: #f8fafc; padding: 2px 8px; color: #64748b; font-size: 11px; font-weight: 650; line-height: 19px; text-overflow: ellipsis; white-space: nowrap; }
.mvp-task-workflow-state-badge.workflow-card-pending { border-color: var(--task-tree-task-pending-border); background: var(--task-tree-task-pending-chip-surface); color: var(--task-tree-task-pending-text); }
.mvp-task-workflow-state-badge.workflow-card-unassigned { border-color: var(--task-tree-task-unassigned-border); background: var(--task-tree-task-unassigned-chip-surface); color: var(--task-tree-task-unassigned-text); }
.mvp-task-workflow-state-badge.workflow-card-processing { border-color: var(--task-tree-task-border); background: var(--task-tree-task-chip-surface); color: var(--task-tree-task-state-text); }
.mvp-task-workflow-state-badge.workflow-card-acceptance { border-color: var(--task-tree-task-acceptance-border); background: var(--task-tree-task-acceptance-chip-surface); color: var(--task-tree-task-acceptance-text); }
.mvp-task-workflow-state-badge.workflow-card-completion { border-color: var(--task-tree-task-completion-border); background: var(--task-tree-task-completion-chip-surface); color: var(--task-tree-task-completion-text); }
.mvp-task-workflow-state-badge.workflow-card-intervention { border-color: var(--task-tree-task-intervention-border); background: var(--task-tree-task-intervention-chip-surface); color: var(--task-tree-task-intervention-text); }
.mvp-task-workflow-state-badge.workflow-card-completed { border-color: var(--task-tree-task-completed-border); background: var(--task-tree-task-completed-chip-surface); color: var(--task-tree-task-completed-text); }
.mvp-task-workflow-state-badge.workflow-card-abandon { border-color: var(--task-tree-task-abandon-border); background: var(--task-tree-task-abandon-chip-surface); color: var(--task-tree-task-abandon-text); }
.mvp-task-workflow-state-badge.workflow-card-terminated { border-color: var(--task-tree-task-terminated-border); background: var(--task-tree-task-terminated-chip-surface); color: var(--task-tree-task-terminated-text); }
.mvp-detail-note { display: block; margin-top: 4px; color: #94a3b8; font-size: 11px; font-weight: 500; line-height: 16px; }
.mvp-task-detail-load-state { display: flex; min-height: 36px; align-items: center; gap: 7px; margin-bottom: 8px; border: 1px solid #dbeafe; border-radius: 6px; background: #eff6ff; padding: 7px 10px; color: #1d4ed8; font-size: 12px; font-weight: 600; line-height: 20px; }
.mvp-task-detail-load-state.is-error { justify-content: space-between; border-color: #fecaca; background: #fef2f2; color: #b91c1c; }
.mvp-detail-control { width: 100%; height: 32px; border: 1px solid #e5e7eb; border-radius: 6px; outline: 0; background: #fff; padding: 5px 8px; color: #0f172a; font-size: 13px; font-weight: 600; line-height: 20px; transition: border-color 160ms ease, box-shadow 160ms ease; }
.mvp-detail-control::placeholder { color: #94a3b8; font-weight: 500; }
.mvp-detail-control:focus { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(96 165 250 / 16%); }
.mvp-task-title-input { box-sizing: border-box; width: 100%; min-width: 0; min-height: 34px; height: auto; max-height: 78px; overflow: auto; resize: none; font-size: 14px; font-weight: 400; line-height: 22px; text-align: left; white-space: pre-wrap; overflow-wrap: anywhere; }
.mvp-task-create-form .mvp-task-title-input { min-height: 34px; resize: none; font-size: 14px; font-weight: 400; line-height: 22px; padding: 5px 8px; }
.mvp-task-classification-grid { display: grid; grid-column: 1 / -1; min-width: 0; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--detail-column-gap); }
.mvp-detail-textarea { height: auto; min-height: 88px; resize: vertical; }
.mvp-detail-recipient-edit-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.mvp-detail-subfield { min-width: 0; }
.mvp-detail-subfield > span { display: block; margin-bottom: 4px; color: #64748b; font-size: 11px; font-weight: 600; line-height: 16px; }
.mvp-projection-context-note { grid-column: 1 / -1; margin: 0; }
.mvp-node-detail-actions { display: flex; flex: 0 0 auto; flex-wrap: wrap; align-items: center; justify-content: center; gap: 10px; border-top: 1px solid #e5e7eb; background: #fff; padding: 14px 24px; }
.mvp-node-detail-actions .mvp-button { min-width: 84px; }
.mvp-detail-context-footer { color: #64748b; font-size: 12px; font-weight: 600; line-height: 32px; }
.mvp-drawer-form { min-height: 0; flex: 1; overflow: auto; background: #f8fafc; padding: 20px 24px 24px; }
.mvp-task-create-form { display: flex; flex-direction: column; gap: 16px; }
.mvp-task-create-form .mvp-detail-section { flex: 0 0 auto; }
.mvp-task-create-form .mvp-node-detail-grid > .mvp-field,
.mvp-task-create-form .mvp-node-detail-grid > .mvp-choice-field { margin-bottom: 0; }
.mvp-field.is-wide { grid-column: 1 / -1; }
.mvp-field > .mvp-task-rich-editor-label,
.mvp-detail-label.mvp-task-rich-editor-label { margin-bottom: 8px; color: #1e293b; font-size: 14px; font-weight: 650; }
.mvp-task-rich-editor :deep(.platform-rich-editor-toolbar) { justify-content: flex-end; }
.mvp-rich-text-readonly :deep(.platform-rich-editor) { background: #f8fafc; }
.mvp-rich-text-readonly :deep(.platform-rich-editor-content.is-disabled) { cursor: default; }
.mvp-drawer-form .mvp-choice-field { border: 1px solid #e5e7eb; border-radius: 6px; background: #fff; padding: 10px; }
.mvp-drawer-form .mvp-choice-field legend { padding: 0 4px; }
.mvp-drawer-actions { justify-content: flex-end; margin-top: 18px; }
.mvp-drawer-actions > span { flex: 1; }
.category-rule-note { display: flex; align-items: flex-start; gap: 8px; }
.category-rule-note svg { flex: 0 0 auto; margin-top: 1px; }
.category-permission-field { margin-bottom: 14px; }
.mvp-inherited-section { margin: 4px 0 16px; border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; padding: 11px; }
.mvp-inherited-section > div:first-child { display: flex; align-items: center; gap: 6px; color: #475569; font-size: 12px; }
.mvp-inherited-section p { margin: 5px 0 9px; color: #64748b; font-size: 11px; line-height: 17px; }
.mvp-inherited-section > small { color: #94a3b8; font-size: 11px; }
.category-drawer-actions { align-items: center; }

.node-context-menu { position: fixed; z-index: 90; width: 220px; max-height: calc(100vh - 16px); overflow-y: auto; border: 1px solid #e5e7eb; border-radius: 8px; background: #fff; padding: 4px; color: #374151; box-shadow: 0 12px 30px rgb(15 23 42 / 16%); outline: 0; }
.node-context-menu-group { display: grid; gap: 1px; }
.node-context-selection-label { padding: 7px 9px; color: var(--mj-text-muted, #64748b); font-size: 12px; line-height: 18px; }
.node-context-menu-group + .node-context-menu-group { margin-top: 4px; }
.node-context-menu-group.is-framed { border: 1px solid #e5e7eb; border-radius: 6px; background: #f8fafc; padding: 2px; }
.node-context-menu-group.is-danger { border-top: 1px solid #f1f5f9; padding-top: 4px; }
.node-context-menu button { display: flex; width: 100%; min-height: 34px; align-items: center; gap: 9px; border: 0; border-radius: 5px; background: transparent; padding: 7px 9px; color: inherit; font-size: 12px; font-weight: 600; letter-spacing: 0; line-height: 18px; text-align: left; }
.node-context-menu-group.is-framed button { background: #fff; }
.node-context-menu-item.is-option-row { display: flex; align-items: center; border-radius: 5px; background: #fff; }
.node-context-menu-item.is-option-row > button:first-child { flex: 1; min-width: 0; width: auto; padding-right: 4px; }
.node-context-menu button.node-context-menu-option { position: relative; flex: 0 0 auto; width: auto; padding-inline: 5px; font-weight: 500; white-space: nowrap; }
.node-context-menu-option + .node-context-menu-option::before { position: absolute; top: 50%; left: 0; height: 12px; border-left: 1px solid #e5e7eb; content: ""; transform: translateY(-50%); }
.node-context-menu button svg { flex: 0 0 auto; color: #64748b; }
.node-context-menu button span { min-width: 0; flex: 1; }
.node-context-menu-shortcut { flex: 0 0 auto; margin-left: auto; color: #94a3b8; font-family: inherit; font-size: 10px; font-weight: 500; line-height: 16px; opacity: .72; }
.node-context-menu button:hover:not(:disabled),
.node-context-menu button:focus-visible,
.node-context-menu-item.is-option-row > button:first-child:is(:hover, :focus-visible):not(:disabled) + .node-context-menu-option:not(:disabled) { background: #eff6ff; color: #1d4ed8; outline: 0; }
.node-context-menu-item.is-option-row > button:first-child:is(:hover, :focus-visible):not(:disabled) { border-top-right-radius: 0; border-bottom-right-radius: 0; }
.node-context-menu-item.is-option-row > button:first-child:is(:hover, :focus-visible):not(:disabled) + .node-context-menu-option:not(:disabled) { border-top-left-radius: 0; border-bottom-left-radius: 0; }
.node-context-menu button:hover:not(:disabled) svg,
.node-context-menu button:focus-visible svg { color: #2563eb; }
.node-context-menu button:disabled { cursor: default; opacity: .45; }
.node-context-menu button.danger { color: #dc2626; }
.node-context-menu button.danger svg { color: #ef4444; }
.node-context-menu button.danger:hover:not(:disabled),
.node-context-menu button.danger:focus-visible { background: #fef2f2; color: #b91c1c; }
.node-context-menu.is-detail-menu { width: 180px; }
.node-context-menu.is-detail-menu .node-context-menu-group.is-danger { border-top: 0; padding-top: 0; }
.node-context-menu.is-branch-menu { width: 180px; }
.node-context-menu.is-view-menu { width: 148px; }

</style>
