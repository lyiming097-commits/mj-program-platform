<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  CheckCheck,
  ChevronUp,
  ChevronDown,
  FolderCog,
  LoaderCircle,
  Plus,
  RotateCcw,
  Trash2,
} from "@lucide/vue";

import { apiDelete, apiGet, apiPost } from "@/api";
import ConfirmDialog from "@/components/feedback/ConfirmDialog.vue";
import FeedbackCategoryManagerDrawer from "@/components/feedback/FeedbackCategoryManagerDrawer.vue";
import FeedbackDateFilter from "@/components/feedback/FeedbackDateFilter.vue";
import FeedbackTableFilterMenu from "@/components/feedback/FeedbackTableFilterMenu.vue";
import {
  FEEDBACK_ABORTED_STATE,
  FEEDBACK_WORKFLOW_STATES,
  formatDateTime,
  formatElapsedDays,
  normalizeEmployee,
  normalizeFeedbackCategory,
  normalizeFeedbackItem,
} from "@/lib/feedback";
import {
  loadFeedbackListPreferences,
  normalizeCategoryFilter,
  normalizeActionSort,
  normalizeDateSort,
  saveFeedbackListPreferences,
} from "@/lib/feedback-list-preferences";

import { loadDateSortedPreviewPage } from "@/lib/feedback-date-sort";

const props = defineProps({
  activeItemId: { type: [Number, String], default: "" },
  initialPage: { type: Number, default: 1 },
  initialKeyword: { type: String, default: "" },
  initialScope: { type: String, default: "assigned" },
  initialTabId: { type: String, default: "" },
  initialRecycle: { type: Boolean, default: false },
  initialWorkflowStates: { type: Array, default: () => [] },
  initialNeedsConfirmation: { type: Boolean, default: false },
  initialCategoryFilter: { type: String, default: "" },
  initialActionSort: { type: String, default: "" },
  initialDateSort: { type: String, default: "" },
  initialCreatorFilter: { type: String, default: "" },
  initialAssigneeFilter: { type: String, default: "" },
  initialCreatedYear: { type: String, default: "" },
  initialCreatedMonth: { type: String, default: "" },
  initialCreatedDay: { type: String, default: "" },
  initialAcceptedYear: { type: String, default: "" },
  initialAcceptedMonth: { type: String, default: "" },
  initialAcceptedDay: { type: String, default: "" },
  initialExpectedYear: { type: String, default: "" },
  initialExpectedMonth: { type: String, default: "" },
  initialExpectedDay: { type: String, default: "" },
  initialStateExplicit: { type: Boolean, default: false },
  preferenceOwner: { type: String, default: "" },
  refreshVersion: { type: Number, default: 0 },
  canManageApp: { type: Boolean, default: false },
});
const emit = defineEmits(["create", "open", "state-change", "scope-change", "recycle-change"]);
const desktopViewport = window.matchMedia("(min-width: 768px)");
const isDesktopViewport = ref(desktopViewport.matches);

function categoryFilterForViewport(value) {
  const normalized = normalizeCategoryFilter(value);
  return isDesktopViewport.value ? normalized : normalized.split(",")[0];
}

const PAGE_SIZE = 20;
const EMPLOYEE_FILTER_LIMIT = 20;
const EMPLOYEE_FILTER_SEARCH_DELAY_MS = 180;
const ACTION_CLOCK_REFRESH_MS = 60_000;
const CONFIRM_TAB_ID = "confirm";
const EXECUTING_TAB_ID = "executing";
const FOLLOWING_TAB_ID = "following";
const PRIMARY_TABS = [
  { id: EXECUTING_TAB_ID, label: "我执行中", scope: "assigned", needsConfirmation: false, workflowStates: ["processing"], countKey: "inProgressCount" },
  { id: CONFIRM_TAB_ID, label: "等我确认", scope: "all", needsConfirmation: true, workflowStates: [], countKey: "awaitingConfirmationCount" },
  { id: "assigned", label: "我负责的", scope: "assigned", needsConfirmation: false, workflowStates: [] },
  { id: "participating", label: "我参与的", scope: "participating", needsConfirmation: false, workflowStates: [] },
  { id: "mine", label: "我发起的", scope: "mine", needsConfirmation: false, workflowStates: [] },
  { id: FOLLOWING_TAB_ID, label: "我的关注", scope: "following", needsConfirmation: false, workflowStates: [], countKey: "followingUnreadCount" },
  { id: "all", label: "全部任务", scope: "all", needsConfirmation: false, workflowStates: [] },
];
const PRIMARY_TAB_IDS = new Set(PRIMARY_TABS.map((tab) => tab.id));
const SCOPE_VALUES = new Set(PRIMARY_TABS.map((tab) => tab.scope));
function createTaskTableColumns({ actionsWidth = 80, showCreatedAt = false, showActionElapsed = false } = {}) {
  return [
    { key: "sequence", label: "序号", width: 48 },
    { key: "title", label: "标题", width: 250 },
    { key: "category", label: "分类", width: 145 },
    { key: "workflow", label: "任务阶段", width: 135 },
    { key: "creator", label: "发起人", width: 160 },
    { key: "assignee", label: "负责人", width: 170 },
    ...(showActionElapsed ? [{ key: "actionElapsed", label: "操作时间", width: 110, desktopOnly: true }] : []),
    ...(showCreatedAt ? [{ key: "createdAt", label: "创建时间", width: 200, desktopOnly: true }] : []),
    { key: "acceptedAt", label: "接受时间", width: 200, desktopOnly: true },
    { key: "expectedDate", label: "期望完成时间", width: 200 },
    { key: "estimatedDate", label: "预计完成时间", width: 160, desktopOnly: true },
    { key: "estimatedDelay", label: "预计延期天数", width: 130, desktopOnly: true },
    { key: "actions", label: "操作", width: actionsWidth },
  ];
}
const TAB_TABLE_SCHEMAS = {
  assigned: { label: "我负责的", emptyText: "暂无我负责的任务", filterEmptyText: "没有匹配的我负责的任务", columns: createTaskTableColumns() },
  participating: { label: "我参与的", emptyText: "暂无我参与的任务", filterEmptyText: "没有匹配的我参与的任务", columns: createTaskTableColumns() },
  mine: { label: "我发起的", emptyText: "暂无我发起的任务", filterEmptyText: "没有匹配的我发起的任务", columns: createTaskTableColumns() },
  [FOLLOWING_TAB_ID]: { label: "我的关注", emptyText: "暂无关注的任务", filterEmptyText: "没有匹配的关注任务", columns: createTaskTableColumns({ actionsWidth: 128 }) },
  [CONFIRM_TAB_ID]: { label: "等我确认", emptyText: "暂无等我确认的任务", filterEmptyText: "没有匹配的待确认任务", columns: createTaskTableColumns() },
  [EXECUTING_TAB_ID]: { label: "我执行中", emptyText: "暂无我执行中的任务", filterEmptyText: "没有匹配的执行中任务", columns: createTaskTableColumns() },
  all: { label: "全部任务", emptyText: "暂无任务", filterEmptyText: "没有匹配的任务", columns: createTaskTableColumns({ showCreatedAt: true, showActionElapsed: true }) },
};
const WORKFLOW_STATE_VALUES = new Set(FEEDBACK_WORKFLOW_STATES.map((item) => item.value));
const TERMINAL_WORKFLOW_STATES = new Set(["archived", FEEDBACK_ABORTED_STATE.value]);
const CONFIRMATION_WORKFLOW_STATE_VALUES = new Set(["review", "completed", "pending_abort", "leader_intervention"]);
const CONFIRMATION_WORKFLOW_STATES = FEEDBACK_WORKFLOW_STATES.filter((item) => (
  CONFIRMATION_WORKFLOW_STATE_VALUES.has(item.value)
));
function primaryTabForId(tabId) {
  return PRIMARY_TABS.find((tab) => tab.id === tabId)
    || PRIMARY_TABS.find((tab) => tab.id === "assigned");
}
function primaryTabIdForState(scopeValue, needsConfirmationValue, workflowStateValues, preferredTabId = "") {
  if (PRIMARY_TAB_IDS.has(preferredTabId)) return preferredTabId;
  if (scopeValue === "all" && needsConfirmationValue) return CONFIRM_TAB_ID;
  if (
    scopeValue === "assigned"
    && !needsConfirmationValue
    && workflowStateValues.length === 1
    && workflowStateValues[0] === "processing"
  ) {
    return preferredTabId === "assigned" ? "assigned" : EXECUTING_TAB_ID;
  }
  return PRIMARY_TAB_IDS.has(scopeValue) ? scopeValue : "assigned";
}
function normalizeWorkflowForTab(tabId, workflowStateValues) {
  if (tabId === EXECUTING_TAB_ID) return ["processing"];
  const allowedValues = tabId === CONFIRM_TAB_ID
    ? CONFIRMATION_WORKFLOW_STATE_VALUES
    : WORKFLOW_STATE_VALUES;
  const requestedValues = Array.isArray(workflowStateValues)
    ? workflowStateValues
    : String(workflowStateValues || "").split(",");
  const validValues = [...new Set(requestedValues
    .map((value) => String(value || "").trim().toLowerCase())
    .filter((value) => allowedValues.has(value)))];
  return isDesktopViewport.value ? validValues : validValues.slice(0, 1);
}
function hasOnlyTerminalWorkflowStates(values) {
  return values.length > 0 && values.every((value) => TERMINAL_WORKFLOW_STATES.has(value));
}
function sameWorkflowStates(left, right) {
  return left.length === right.length && left.every((value, index) => value === right[index]);
}
const currentYear = new Date().getFullYear();
const allowedYearValues = new Set(Array.from({ length: 8 }, (_, index) => String(currentYear - 2 + index)));

function boundedText(value, maxLength) {
  return String(value || "").slice(0, maxLength);
}

function normalizeFollowableFeedbackItem(value) {
  const item = normalizeFeedbackItem(value);
  return {
    ...item,
    isFollowed: value?.isFollowed === true,
    followUnread: value?.followUnread === true,
    followedAt: String(value?.followedAt || "").trim(),
    followReadAt: String(value?.followReadAt || "").trim(),
  };
}

function normalizedDateParts(source, fallback, prefix = "expected") {
  const rawYear = String(source[`${prefix}Year`] ?? fallback[`${prefix}Year`] ?? "").trim();
  const rawMonth = String(source[`${prefix}Month`] ?? fallback[`${prefix}Month`] ?? "").trim();
  const rawDay = String(source[`${prefix}Day`] ?? fallback[`${prefix}Day`] ?? "").trim();
  const expectedYear = allowedYearValues.has(rawYear) ? rawYear : "";
  const expectedMonth = expectedYear && /^(?:[1-9]|1[0-2])$/.test(rawMonth) ? rawMonth : "";
  const maxDay = expectedYear && expectedMonth
    ? new Date(Number(expectedYear), Number(expectedMonth), 0).getDate()
    : 0;
  const expectedDay = expectedMonth
    && /^\d{1,2}$/.test(rawDay)
    && Number(rawDay) >= 1
    && Number(rawDay) <= maxDay
    ? String(Number(rawDay))
    : "";
  return { [`${prefix}Year`]: expectedYear, [`${prefix}Month`]: expectedMonth, [`${prefix}Day`]: expectedDay };
}

function defaultTableState(tabId) {
  const tab = primaryTabForId(tabId);
  return {
    scope: tab.scope,
    page: 1,
    keyword: "",
    categoryFilter: "",
    actionSort: "",
    dateSort: "",
    workflowFilters: [...tab.workflowStates],
    creatorFilter: "",
    assigneeFilter: "",
    createdYear: "",
    createdMonth: "",
    createdDay: "",
    acceptedYear: "",
    acceptedMonth: "",
    acceptedDay: "",
    expectedYear: "",
    expectedMonth: "",
    expectedDay: "",
    needsConfirmation: tab.needsConfirmation,
  };
}

function normalizeTableState(tabId, value, fallback = defaultTableState(tabId)) {
  const source = value && typeof value === "object" && !Array.isArray(value) ? value : {};
  const tab = primaryTabForId(tabId);
  const dateParts = normalizedDateParts(source, fallback);
  const categoryValue = normalizeCategoryFilter(source.categoryFilter ?? fallback.categoryFilter);
  const normalizedWorkflowFilters = normalizeWorkflowForTab(tab.id, source.workflowFilters ?? fallback.workflowFilters);
  const normalizedDateSort = isDesktopViewport.value ? normalizeDateSort(source.dateSort ?? fallback.dateSort) : "";
  const canFilterCreatedDate = tab.id === "all" && isDesktopViewport.value
    && !hasOnlyTerminalWorkflowStates(normalizedWorkflowFilters);
  return {
    scope: tab.scope,
    page: normalizePage(source.page, normalizePage(fallback.page)),
    keyword: boundedText(source.keyword ?? fallback.keyword, 200),
    categoryFilter: categoryValue,
    dateSort: normalizedDateSort,
    actionSort: !normalizedDateSort && tab.id === "all" && isDesktopViewport.value && !hasOnlyTerminalWorkflowStates(normalizedWorkflowFilters)
      ? normalizeActionSort(source.actionSort ?? fallback.actionSort) : "",
    workflowFilters: normalizedWorkflowFilters,
    creatorFilter: String(source.creatorFilter ?? fallback.creatorFilter ?? "").trim().slice(0, 128),
    assigneeFilter: String(source.assigneeFilter ?? fallback.assigneeFilter ?? "").trim().slice(0, 128),
    ...dateParts,
    ...normalizedDateParts(isDesktopViewport.value ? source : {}, isDesktopViewport.value ? fallback : {}, "accepted"),
    ...normalizedDateParts(
      canFilterCreatedDate ? source : {},
      canFilterCreatedDate ? fallback : {},
      "created",
    ),
    needsConfirmation: tab.id === CONFIRM_TAB_ID
      ? true
      : tab.id === "mine" && Boolean(source.needsConfirmation ?? fallback.needsConfirmation),
  };
}

function serializedTableState(value, tabId) {
  const normalized = normalizeTableState(tabId, value);
  return {
    ...normalized,
    workflowFilters: [...normalized.workflowFilters],
  };
}

const storedPreferences = loadFeedbackListPreferences(props.preferenceOwner);
const normalizedInitialScope = SCOPE_VALUES.has(props.initialScope) ? props.initialScope : "assigned";
const normalizedInitialWorkflowStates = normalizeWorkflowForTab("assigned", props.initialWorkflowStates);
const normalizedInitialNeedsConfirmation = Boolean(props.initialNeedsConfirmation)
  && ["mine", "all"].includes(normalizedInitialScope);
const preferredInitialTabId = PRIMARY_TAB_IDS.has(props.initialTabId) ? props.initialTabId : "";
const requestedInitialTabId = primaryTabIdForState(
  normalizedInitialScope,
  normalizedInitialNeedsConfirmation,
  normalizedInitialWorkflowStates,
  preferredInitialTabId,
);
const rememberedTabId = PRIMARY_TAB_IDS.has(storedPreferences?.activeTabId)
  ? storedPreferences.activeTabId
  : "";
const initialActiveTabId = !props.initialStateExplicit && rememberedTabId
  ? rememberedTabId
  : requestedInitialTabId;
const initialRecycleMode = !props.initialStateExplicit && storedPreferences
  ? Boolean(storedPreferences.recycleMode)
  : Boolean(props.initialRecycle);
const requestedTableState = normalizeTableState(requestedInitialTabId, {
  page: props.initialPage,
  keyword: props.initialKeyword,
  categoryFilter: props.initialCategoryFilter,
  actionSort: props.initialRecycle ? "" : props.initialActionSort,
  dateSort: props.initialDateSort,
  workflowFilters: props.initialWorkflowStates,
  creatorFilter: props.initialCreatorFilter,
  assigneeFilter: props.initialAssigneeFilter,
  createdYear: props.initialCreatedYear,
  createdMonth: props.initialCreatedMonth,
  createdDay: props.initialCreatedDay,
  acceptedYear: props.initialAcceptedYear,
  acceptedMonth: props.initialAcceptedMonth,
  acceptedDay: props.initialAcceptedDay,
  expectedYear: props.initialExpectedYear,
  expectedMonth: props.initialExpectedMonth,
  expectedDay: props.initialExpectedDay,
  needsConfirmation: props.initialNeedsConfirmation,
});
const initialNormalStates = Object.fromEntries(PRIMARY_TABS.map((tab) => {
  const isRequestedView = props.initialStateExplicit
    && !props.initialRecycle
    && tab.id === requestedInitialTabId;
  const remembered = storedPreferences?.views?.normal?.[tab.id];
  const state = isRequestedView
    ? requestedTableState
    : normalizeTableState(tab.id, remembered, defaultTableState(tab.id));
  return [tab.id, state];
}));
const initialRecycleStates = Object.fromEntries(PRIMARY_TABS.map((tab) => {
  const isRequestedView = props.initialStateExplicit
    && props.initialRecycle
    && tab.id === requestedInitialTabId;
  const remembered = storedPreferences?.views?.recycle?.[tab.id];
  const state = isRequestedView
    ? requestedTableState
    : normalizeTableState(tab.id, remembered, defaultTableState(tab.id));
  return [tab.id, state];
}));
const initialViewState = initialRecycleMode
  ? initialRecycleStates[initialActiveTabId]
  : initialNormalStates[initialActiveTabId];

const rows = ref([]);
const loading = ref(true);
const errorMessage = ref("");
const actionError = ref("");
const page = ref(initialViewState.page);
const total = ref(0);
const totalPages = ref(1);
const workflowCounts = ref(Object.fromEntries(FEEDBACK_WORKFLOW_STATES.map((item) => [item.value, 0])));
const taskSummary = ref({
  awaitingConfirmationCount: null,
  inProgressCount: null,
  followingUnreadCount: null,
});
const keyword = ref(initialViewState.keyword);
const activeTabId = ref(initialActiveTabId);
const scope = ref(primaryTabForId(initialActiveTabId).scope);
const recycleMode = ref(initialRecycleMode);
const needsConfirmation = ref(initialRecycleMode ? false : initialViewState.needsConfirmation);
const categoryFilter = ref(categoryFilterForViewport(initialViewState.categoryFilter));
const actionSort = ref(initialRecycleMode ? "" : initialViewState.actionSort);
const dateSort = ref(initialViewState.dateSort);
const categorySelection = computed({
  get: () => isDesktopViewport.value
    ? categoryFilter.value.split(",").filter(Boolean)
    : categoryFilter.value,
  set: (value) => { categoryFilter.value = categoryFilterForViewport(value); },
});
const workflowFilters = ref([...initialViewState.workflowFilters]);
const creatorFilter = ref(initialViewState.creatorFilter);
const assigneeFilter = ref(initialViewState.assigneeFilter);
const createdYear = ref(initialViewState.createdYear);
const createdMonth = ref(initialViewState.createdMonth);
const createdDay = ref(initialViewState.createdDay);
const acceptedYear = ref(initialViewState.acceptedYear);
const acceptedMonth = ref(initialViewState.acceptedMonth);
const acceptedDay = ref(initialViewState.acceptedDay);
const expectedYear = ref(initialViewState.expectedYear);
const expectedMonth = ref(initialViewState.expectedMonth);
const expectedDay = ref(initialViewState.expectedDay);
const employeeFilterSearch = reactive({
  creator: { employees: [], keyword: "", loading: false, error: "", sequence: 0 },
  assignee: { employees: [], keyword: "", loading: false, error: "", sequence: 0 },
});
const employeeLabels = reactive(new Map());
const categories = ref([]);
const categoryManagerOpen = ref(false);
const deleteTarget = ref(null);
const purgeTarget = ref(null);
const deleting = ref(false);
const purging = ref(false);
const restoringId = ref("");
const readingId = ref("");
const tabTableStates = reactive(initialNormalStates);
const recycleTableStates = reactive(initialRecycleStates);
let requestSequence = 0;
let taskSummaryRequestSequence = 0;
let searchTimer = null;
let disposed = false;
const employeeFilterSearchTimers = { creator: null, assignee: null };
const employeeLabelRequests = new Map();

const normalizedKeyword = computed(() => keyword.value.trim());
const hasFilters = computed(() => Boolean(
  normalizedKeyword.value
  || categoryFilter.value
  || (activeTabId.value !== EXECUTING_TAB_ID && workflowFilters.value.length)
  || creatorFilter.value
  || assigneeFilter.value
  || createdYear.value
  || createdMonth.value
  || createdDay.value
  || acceptedYear.value
  || acceptedMonth.value
  || acceptedDay.value
  || expectedYear.value
  || expectedMonth.value
  || expectedDay.value
));
const requestNeedsConfirmation = computed(() => !recycleMode.value && needsConfirmation.value);
const recycleButtonClass = computed(() => [
  "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-sm font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-60",
  recycleMode.value
    ? "border-red-300 bg-red-50 text-red-700 shadow-[0_0_0_3px_rgba(248,113,113,0.18),0_8px_22px_rgba(248,113,113,0.22)] ring-1 ring-red-200"
    : "border-slate-300 bg-white text-slate-700 shadow-sm hover:border-slate-400 hover:bg-slate-50",
]);
const creatorEmployeeOptions = computed(() => employeeFilterSearch.creator.employees.map((employee) => ({ value: employee.userId, label: employee.name })));
const assigneeEmployeeOptions = computed(() => employeeFilterSearch.assignee.employees.map((employee) => ({ value: employee.userId, label: employee.name })));
const selectedCreatorOption = computed(() => selectedEmployeeOption(creatorFilter.value));
const selectedAssigneeOption = computed(() => selectedEmployeeOption(assigneeFilter.value));
const categoryOptions = computed(() => categories.value.map((category) => ({ value: String(category.id), label: category.name })));
const visibleWorkflowStates = computed(() => (
  activeTabId.value === CONFIRM_TAB_ID ? CONFIRMATION_WORKFLOW_STATES : FEEDBACK_WORKFLOW_STATES
));
const workflowOptions = computed(() => visibleWorkflowStates.value.map((item) => ({ ...item })));
const yearOptions = computed(() => Array.from({ length: 8 }, (_, index) => String(currentYear - 2 + index)));
const expectedDate = computed(() => (
  expectedYear.value && expectedMonth.value && expectedDay.value
    ? `${expectedYear.value}-${String(expectedMonth.value).padStart(2, "0")}-${String(expectedDay.value).padStart(2, "0")}`
    : ""
));
const activeTableSchema = computed(() => TAB_TABLE_SCHEMAS[activeTabId.value] || TAB_TABLE_SCHEMAS.assigned);
const isTerminalWorkflowView = computed(() => hasOnlyTerminalWorkflowStates(workflowFilters.value));
const showCreatedAt = computed(() => isDesktopViewport.value && activeTabId.value === "all" && !isTerminalWorkflowView.value);
const showActionElapsed = computed(() => isDesktopViewport.value && activeTabId.value === "all" && !recycleMode.value && !isTerminalWorkflowView.value);
const actionNow = ref(Date.now());
let actionClockTimer = null;
let serverClockOffset = 0;
function refreshActionClock() {
  actionNow.value = Date.now() + serverClockOffset;
}
watch(showActionElapsed, (visible) => {
  window.clearInterval(actionClockTimer);
  actionClockTimer = null;
  if (visible) {
    refreshActionClock();
    actionClockTimer = window.setInterval(refreshActionClock, ACTION_CLOCK_REFRESH_MS);
  }
}, { immediate: true });
function updateDesktopViewport(event) {
  isDesktopViewport.value = event.matches;
  const nextCategoryFilter = categoryFilterForViewport(categoryFilter.value);
  const nextWorkflowFilters = normalizeWorkflowForTab(activeTabId.value, workflowFilters.value);
  const clearActionSort = !event.matches && Boolean(actionSort.value);
  const clearDateSort = !event.matches && Boolean(dateSort.value);
  const shouldClearAcceptedDate = !event.matches && Boolean(acceptedYear.value);
  const shouldClearCreatedDate = !event.matches && Boolean(createdYear.value);
  if (nextCategoryFilter !== categoryFilter.value || !sameWorkflowStates(nextWorkflowFilters, workflowFilters.value) || clearActionSort || clearDateSort || shouldClearCreatedDate || shouldClearAcceptedDate) {
    categoryFilter.value = nextCategoryFilter;
    workflowFilters.value = nextWorkflowFilters;
    if (clearActionSort) actionSort.value = "";
    if (clearDateSort) dateSort.value = "";
    applyFilter();
  }
}
const activeColumns = computed(() => activeTableSchema.value.columns.filter((column) => (
  (!column.desktopOnly || isDesktopViewport.value)
  && (column.key !== "actionElapsed" || showActionElapsed.value)
  && (column.key !== "createdAt" || !isTerminalWorkflowView.value)
)));
const tableMinWidth = computed(() => activeColumns.value.reduce((width, column) => width + column.width, 0));
const emptyMessage = computed(() => {
  if (recycleMode.value) return "回收站暂无任务";
  if (activeTabId.value === CONFIRM_TAB_ID) return hasFilters.value ? TAB_TABLE_SCHEMAS.confirm.filterEmptyText : TAB_TABLE_SCHEMAS.confirm.emptyText;
  if (activeTabId.value === EXECUTING_TAB_ID) return hasFilters.value ? TAB_TABLE_SCHEMAS.executing.filterEmptyText : TAB_TABLE_SCHEMAS.executing.emptyText;
  if (needsConfirmation.value) {
    return hasFilters.value ? "没有匹配的待确认提议" : "暂无待我确认的提议";
  }
  if (hasFilters.value) return activeTableSchema.value.filterEmptyText;
  return activeTableSchema.value.emptyText;
});
const visiblePages = computed(() => {
  if (totalPages.value <= 7) return Array.from({ length: totalPages.value }, (_, index) => index + 1);
  const candidates = [...new Set([1, totalPages.value, page.value - 1, page.value, page.value + 1])]
    .filter((value) => value >= 1 && value <= totalPages.value).sort((left, right) => left - right);
  const result = [];
  candidates.forEach((value, index) => {
    if (index && value - candidates[index - 1] > 1) result.push(`ellipsis-${value}`);
    result.push(value);
  });
  return result;
});

function normalizePage(value, fallback = 1) {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : fallback;
}

function normalizeTaskCount(value) {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed >= 0 ? parsed : null;
}

function taskCountText(value) {
  return value === null ? "--" : String(value);
}

function taskCountDescription(value) {
  return value === null ? "数量暂不可用" : `${value} 条`;
}

function emitListState() {
  saveActiveViewState();
  emit("state-change", {
    tabId: activeTabId.value,
    page: page.value,
    keyword: keyword.value,
    scope: scope.value,
    recycle: recycleMode.value,
    workflowStates: [...workflowFilters.value],
    needsConfirmation: needsConfirmation.value,
    categoryFilter: categoryFilter.value,
    actionSort: actionSort.value,
    dateSort: dateSort.value,
    creatorFilter: creatorFilter.value,
    assigneeFilter: assigneeFilter.value,
    createdYear: createdYear.value,
    createdMonth: createdMonth.value,
    createdDay: createdDay.value,
    acceptedYear: acceptedYear.value,
    acceptedMonth: acceptedMonth.value,
    acceptedDay: acceptedDay.value,
    expectedYear: expectedYear.value,
    expectedMonth: expectedMonth.value,
    expectedDay: expectedDay.value,
  });
}

function tableStateCollection(recycle = recycleMode.value) {
  return recycle ? recycleTableStates : tabTableStates;
}

function persistListPreferences() {
  saveFeedbackListPreferences(props.preferenceOwner, {
    activeTabId: activeTabId.value,
    recycleMode: recycleMode.value,
    views: {
      normal: Object.fromEntries(PRIMARY_TABS.map((tab) => [
        tab.id,
        serializedTableState(tabTableStates[tab.id], tab.id),
      ])),
      recycle: Object.fromEntries(PRIMARY_TABS.map((tab) => [
        tab.id,
        serializedTableState(recycleTableStates[tab.id], tab.id),
      ])),
    },
  });
}

function saveActiveViewState(tabId = activeTabId.value, recycle = recycleMode.value) {
  const state = tableStateCollection(recycle)[tabId];
  if (!state) return;
  Object.assign(state, normalizeTableState(tabId, {
    scope: scope.value,
    page: page.value,
    keyword: keyword.value,
    categoryFilter: categoryFilter.value,
    actionSort: actionSort.value,
    dateSort: dateSort.value,
    workflowFilters: [...workflowFilters.value],
    creatorFilter: creatorFilter.value,
    assigneeFilter: assigneeFilter.value,
    createdYear: createdYear.value,
    createdMonth: createdMonth.value,
    createdDay: createdDay.value,
    acceptedYear: acceptedYear.value,
    acceptedMonth: acceptedMonth.value,
    acceptedDay: acceptedDay.value,
    expectedYear: expectedYear.value,
    expectedMonth: expectedMonth.value,
    expectedDay: expectedDay.value,
    needsConfirmation: needsConfirmation.value,
  }));
  persistListPreferences();
}

function restoreActiveViewState(tabId, recycle = recycleMode.value) {
  const state = tableStateCollection(recycle)[tabId];
  if (!state) return;
  const tab = primaryTabForId(tabId);
  const normalizedState = normalizeTableState(tab.id, state);
  Object.assign(state, normalizedState);
  scope.value = tab.scope;
  page.value = normalizedState.page;
  keyword.value = normalizedState.keyword;
  categoryFilter.value = categoryFilterForViewport(normalizedState.categoryFilter);
  actionSort.value = recycle ? "" : normalizedState.actionSort;
  dateSort.value = normalizedState.dateSort;
  workflowFilters.value = [...normalizedState.workflowFilters];
  creatorFilter.value = normalizedState.creatorFilter;
  assigneeFilter.value = normalizedState.assigneeFilter;
  createdYear.value = normalizedState.createdYear;
  createdMonth.value = normalizedState.createdMonth;
  createdDay.value = normalizedState.createdDay;
  acceptedYear.value = normalizedState.acceptedYear;
  acceptedMonth.value = normalizedState.acceptedMonth;
  acceptedDay.value = normalizedState.acceptedDay;
  expectedYear.value = normalizedState.expectedYear;
  expectedMonth.value = normalizedState.expectedMonth;
  expectedDay.value = normalizedState.expectedDay;
  needsConfirmation.value = recycle
    ? false
    : normalizedState.needsConfirmation;
}

function activeViewMatches(tabId, recycle, state) {
  return activeTabId.value === tabId
    && recycleMode.value === recycle
    && scope.value === state.scope
    && page.value === state.page
    && keyword.value === state.keyword
    && categoryFilter.value === state.categoryFilter
    && actionSort.value === (recycle ? "" : state.actionSort)
    && dateSort.value === state.dateSort
    && sameWorkflowStates(workflowFilters.value, state.workflowFilters)
    && creatorFilter.value === state.creatorFilter
    && assigneeFilter.value === state.assigneeFilter
    && createdYear.value === state.createdYear
    && createdMonth.value === state.createdMonth
    && createdDay.value === state.createdDay
    && acceptedYear.value === state.acceptedYear
    && acceptedMonth.value === state.acceptedMonth
    && acceptedDay.value === state.acceptedDay
    && expectedYear.value === state.expectedYear
    && expectedMonth.value === state.expectedMonth
    && expectedDay.value === state.expectedDay
    && needsConfirmation.value === (recycle ? false : state.needsConfirmation);
}

function hydrateRememberedTableStates(preferences) {
  PRIMARY_TABS.forEach((tab) => {
    const normalState = preferences?.views?.normal?.[tab.id];
    const recycleState = preferences?.views?.recycle?.[tab.id];
    if (normalState) {
      Object.assign(
        tabTableStates[tab.id],
        normalizeTableState(tab.id, normalState, tabTableStates[tab.id]),
      );
    }
    if (recycleState) {
      Object.assign(
        recycleTableStates[tab.id],
        normalizeTableState(tab.id, recycleState, recycleTableStates[tab.id]),
      );
    }
  });
}

function requestedViewFromProps() {
  let requestedScope = SCOPE_VALUES.has(props.initialScope) ? props.initialScope : "assigned";
  if (props.initialNeedsConfirmation && !["mine", "all"].includes(requestedScope)) {
    requestedScope = "mine";
  }
  const requestedWorkflowStates = normalizeWorkflowForTab("assigned", props.initialWorkflowStates);
  const requestedRecycle = Boolean(props.initialRecycle);
  const requestedConfirmation = Boolean(props.initialNeedsConfirmation)
    && ["mine", "all"].includes(requestedScope)
    && !requestedRecycle;
  const preferredTabId = PRIMARY_TAB_IDS.has(props.initialTabId) ? props.initialTabId : "";
  const tabId = primaryTabIdForState(
    requestedScope,
    requestedConfirmation,
    requestedWorkflowStates,
    preferredTabId,
  );
  return {
    tabId,
    recycle: requestedRecycle,
    state: normalizeTableState(tabId, {
      page: props.initialPage,
      keyword: props.initialKeyword,
      categoryFilter: props.initialCategoryFilter,
      actionSort: props.initialRecycle ? "" : props.initialActionSort,
      dateSort: props.initialDateSort,
      workflowFilters: requestedWorkflowStates,
      creatorFilter: props.initialCreatorFilter,
      assigneeFilter: props.initialAssigneeFilter,
      createdYear: props.initialCreatedYear,
      createdMonth: props.initialCreatedMonth,
      createdDay: props.initialCreatedDay,
      acceptedYear: props.initialAcceptedYear,
      acceptedMonth: props.initialAcceptedMonth,
      acceptedDay: props.initialAcceptedDay,
      expectedYear: props.initialExpectedYear,
      expectedMonth: props.initialExpectedMonth,
      expectedDay: props.initialExpectedDay,
      needsConfirmation: requestedConfirmation,
    }),
  };
}

function workflowBadgeClass(item) {
  if (item.workflowState === FEEDBACK_ABORTED_STATE.value) return "border-red-100 bg-red-50 text-red-600";
  if (item.workflowState === "pending_abort") return "border-orange-100 bg-orange-50 text-orange-700";
  if (item.workflowState === "archived") return "border-emerald-100 bg-emerald-50 text-emerald-700";
  if (item.workflowState === "completed") return "border-cyan-100 bg-cyan-50 text-cyan-700";
  if (item.workflowState === "processing") return "border-blue-100 bg-blue-50 text-blue-700";
  return "border-amber-100 bg-amber-50 text-amber-700";
}

function workflowButtonClass(value) {
  if (!workflowFilters.value.includes(value)) {
    return "border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900";
  }
  if (value === "aborted") return "border-red-600 bg-red-600 text-white shadow-sm";
  if (value === "pending_abort") return "border-orange-500 bg-orange-500 text-white shadow-sm";
  return "border-blue-600 bg-blue-600 text-white shadow-sm";
}

function tableHeaderCellClass(column, filterRow = false) {
  const background = filterRow ? "bg-white" : "bg-gray-50";
  if (column.key === "sequence") {
    return `sticky left-0 z-40 border-b border-r border-gray-100 ${background} px-1 ${filterRow ? "py-1" : "py-1.5"} text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]`;
  }
  if (column.key === "title") {
    return `sticky left-[48px] z-40 border-b border-r border-gray-100 ${background} px-2.5 ${filterRow ? "py-1" : "py-1.5"} font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]`;
  }
  return `${column.key === "actions" ? "border-b" : "border-b border-r"} border-gray-100 ${background} ${column.key === "actions" ? "px-2" : "px-2.5"} ${filterRow ? "py-1" : "py-1.5"} font-semibold`;
}

function tableBodyCellClass(column) {
  if (column.key === "sequence") return "sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40";
  if (column.key === "title") return "sticky left-[48px] z-20 border-r border-gray-50 bg-white px-3 py-2 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40";
  if (column.key === "workflow" || column.key === "actions") return "px-2.5 py-2 text-center";
  if (column.key === "actionElapsed") return "whitespace-nowrap px-2.5 py-2 text-center tabular-nums text-[12px] text-slate-600";
  if (column.key === "createdAt" || column.key === "expectedDate" || column.key === "estimatedDate") return "whitespace-nowrap px-2.5 py-2 font-mono text-[12px] text-slate-600";
  return "px-2.5 py-2";
}

function rememberEmployees(items) {
  items.forEach((employee) => {
    if (employee?.userId && employee?.name) employeeLabels.set(employee.userId, employee.name);
  });
}

function rememberRowEmployees(items) {
  items.forEach((item) => {
    if (item.creatorUserId && item.creatorName) employeeLabels.set(item.creatorUserId, item.creatorName);
    if (item.assigneeUserId && item.assigneeName) employeeLabels.set(item.assigneeUserId, item.assigneeName);
  });
}

function selectedEmployeeOption(userId) {
  const normalizedUserId = String(userId || "").trim();
  const label = employeeLabels.get(normalizedUserId);
  return normalizedUserId && label ? { value: normalizedUserId, label } : null;
}

async function requestEmployeeFilterSearch(kind, keyword, sequence) {
  const state = employeeFilterSearch[kind];
  if (!state) return;
  try {
    const data = await apiGet("/api/feedback/directory/employees", {
      keyword,
      limit: EMPLOYEE_FILTER_LIMIT,
      offset: 0,
    });
    if (sequence !== state.sequence) return;
    const nextEmployees = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeEmployee)
      .filter((employee) => employee.userId)
      .slice(0, EMPLOYEE_FILTER_LIMIT);
    state.employees = nextEmployees;
    rememberEmployees(nextEmployees);
  } catch (error) {
    if (sequence !== state.sequence) return;
    state.employees = [];
    state.error = error instanceof Error ? error.message : "人员目录加载失败，请重新输入";
  } finally {
    if (sequence === state.sequence) state.loading = false;
  }
}

function queueEmployeeFilterSearch(kind, keyword = "", options = {}) {
  const state = employeeFilterSearch[kind];
  if (!state) return;
  window.clearTimeout(employeeFilterSearchTimers[kind]);
  employeeFilterSearchTimers[kind] = null;
  const normalizedKeyword = String(keyword || "").trim();
  const sequence = ++state.sequence;
  state.keyword = normalizedKeyword;
  state.employees = [];
  state.loading = true;
  state.error = "";
  const run = () => {
    employeeFilterSearchTimers[kind] = null;
    requestEmployeeFilterSearch(kind, normalizedKeyword, sequence);
  };
  if (options?.immediate) run();
  else employeeFilterSearchTimers[kind] = window.setTimeout(run, EMPLOYEE_FILTER_SEARCH_DELAY_MS);
}

function queueCreatorEmployeeFilterSearch(keyword, options) {
  queueEmployeeFilterSearch("creator", keyword, options);
}

function queueAssigneeEmployeeFilterSearch(keyword, options) {
  queueEmployeeFilterSearch("assignee", keyword, options);
}

async function resolveSelectedEmployeeLabel(userId) {
  const normalizedUserId = String(userId || "").trim();
  if (!normalizedUserId || employeeLabels.has(normalizedUserId) || employeeLabelRequests.has(normalizedUserId)) return;
  const request = apiGet("/api/feedback/directory/employees", {
    keyword: normalizedUserId,
    limit: EMPLOYEE_FILTER_LIMIT,
    offset: 0,
  }).then((data) => {
    if (disposed) return;
    const matches = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeEmployee)
      .filter((employee) => employee.userId);
    rememberEmployees(matches);
  }).catch(() => {}).finally(() => employeeLabelRequests.delete(normalizedUserId));
  employeeLabelRequests.set(normalizedUserId, request);
}

async function loadCategories() {
  try {
    const data = await apiGet("/api/feedback/categories");
    categories.value = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeFeedbackCategory)
      .filter((category) => category.id && category.name);
    const categoryIds = new Set(categories.value.map((category) => String(category.id)));
    const availableCategoryFilter = (value) => normalizeCategoryFilter(value)
      .split(",").filter((id) => categoryIds.has(id)).join(",");
    let preferencesChanged = false;
    let activeFilterCleared = false;
    [
      [false, tabTableStates],
      [true, recycleTableStates],
    ].forEach(([isRecycle, states]) => {
      PRIMARY_TABS.forEach((tab) => {
        const state = states[tab.id];
        if (!state?.categoryFilter) return;
        const nextFilter = availableCategoryFilter(state.categoryFilter);
        if (nextFilter === state.categoryFilter) return;
        state.categoryFilter = nextFilter;
        state.page = 1;
        preferencesChanged = true;
        if (isRecycle === recycleMode.value && tab.id === activeTabId.value) {
          activeFilterCleared = true;
        }
      });
    });
    const nextCategoryFilter = availableCategoryFilter(categoryFilter.value);
    if (nextCategoryFilter !== categoryFilter.value) {
      categoryFilter.value = nextCategoryFilter;
      page.value = 1;
      activeFilterCleared = true;
    }
    if (preferencesChanged) persistListPreferences();
    return activeFilterCleared;
  } catch {
    categories.value = [];
  }
  return false;
}

async function loadTaskSummary() {
  const sequence = ++taskSummaryRequestSequence;
  try {
    const data = await apiGet("/api/feedback/task-summary");
    if (sequence !== taskSummaryRequestSequence) return;
    taskSummary.value = {
      awaitingConfirmationCount: normalizeTaskCount(data?.awaitingConfirmationCount),
      inProgressCount: normalizeTaskCount(data?.inProgressCount),
      followingUnreadCount: normalizeTaskCount(data?.followingUnreadCount),
    };
  } catch {
    if (sequence !== taskSummaryRequestSequence) return;
    taskSummary.value = {
      awaitingConfirmationCount: null,
      inProgressCount: null,
      followingUnreadCount: null,
    };
  }
}

async function loadRows({ clearResults = false } = {}) {
  window.clearTimeout(searchTimer);
  searchTimer = null;
  const sequence = ++requestSequence;
  const requestedPage = normalizePage(page.value);
  loading.value = true;
  errorMessage.value = "";
  if (clearResults) rows.value = [];
  try {
    const query = {
      page: requestedPage,
      pageSize: PAGE_SIZE,
      keyword: normalizedKeyword.value,
      scope: scope.value,
      needsConfirmation: requestNeedsConfirmation.value ? 1 : undefined,
      categoryId: categoryFilter.value || undefined,
      actionSort: showActionElapsed.value && actionSort.value || undefined,
      dateSort: isDesktopViewport.value && dateSort.value || undefined,
      workflowState: workflowFilters.value.length ? workflowFilters.value.join(",") : undefined,
      creatorUserId: creatorFilter.value || undefined,
      assigneeUserId: assigneeFilter.value || undefined,
      createdDateYear: showCreatedAt.value && createdYear.value || undefined,
      createdDateMonth: showCreatedAt.value && createdMonth.value || undefined,
      createdDateDay: showCreatedAt.value && createdDay.value || undefined,
      acceptedDateYear: isDesktopViewport.value && acceptedYear.value || undefined,
      acceptedDateMonth: isDesktopViewport.value && acceptedMonth.value || undefined,
      acceptedDateDay: isDesktopViewport.value && acceptedDay.value || undefined,
      expectedCompletionDate: expectedDate.value || undefined,
      expectedDateYear: expectedYear.value || undefined,
      expectedDateMonth: expectedMonth.value || undefined,
      expectedDateDay: expectedDay.value || undefined,
      onlyDeleted: recycleMode.value ? 1 : undefined,
    };
    let data = await apiGet("/api/feedback/items", query);
    if (sequence !== requestSequence) return;
    if (import.meta.env.DEV && query.dateSort && data.dateSort !== query.dateSort) {
      data = await loadDateSortedPreviewPage(apiGet, query, data, () => sequence === requestSequence);
    }
    if (sequence !== requestSequence) return;
    const serverTime = Date.parse(data?.serverTime || "");
    if (Number.isFinite(serverTime)) serverClockOffset = serverTime - Date.now();
    refreshActionClock();
    rows.value = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeFollowableFeedbackItem)
      .filter((item) => item.id > 0);
    rememberRowEmployees(rows.value);
    total.value = Math.max(0, Number(data?.total || 0));
    totalPages.value = Math.max(1, Number(data?.totalPages || Math.ceil(total.value / PAGE_SIZE) || 1));
    workflowCounts.value = Object.fromEntries(FEEDBACK_WORKFLOW_STATES.map((item) => [
      item.value,
      Math.max(0, Number(data?.workflowCounts?.[item.value] || 0)),
    ]));
    page.value = Math.min(totalPages.value, normalizePage(data?.page, requestedPage));
    emitListState();
  } catch (error) {
    if (sequence !== requestSequence) return;
    rows.value = [];
    total.value = 0;
    totalPages.value = 1;
    workflowCounts.value = Object.fromEntries(FEEDBACK_WORKFLOW_STATES.map((item) => [item.value, 0]));
    errorMessage.value = error instanceof Error ? error.message : "提议列表加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function applyFilter() {
  page.value = 1;
  if (!showActionElapsed.value) actionSort.value = "";
  if (!isDesktopViewport.value) dateSort.value = "";
  if (!showCreatedAt.value) clearCreatedDate();
  if (!isDesktopViewport.value) clearAcceptedDate();
  emitListState();
  loadRows({ clearResults: true });
}

function scheduleSearch() {
  window.clearTimeout(searchTimer);
  page.value = 1;
  emitListState();
  searchTimer = window.setTimeout(() => loadRows({ clearResults: true }), 280);
}

function columnSortDirection(column) {
  if (column.key === "actionElapsed") return actionSort.value;
  const field = column.key === "expectedDate" ? "expected" : column.key === "estimatedDate" ? "estimated" : "";
  return field && dateSort.value.startsWith(`${field}-`) ? dateSort.value.split("-")[1] : "";
}

function isSortableColumn(column) {
  return isDesktopViewport.value && ["actionElapsed", "expectedDate", "estimatedDate"].includes(column.key);
}

function columnSortTitle(column, direction) {
  const order = column.key === "actionElapsed"
    ? (direction === "asc" ? "从短到长" : "从长到短")
    : (direction === "asc" ? "从早到晚，空日期在最后" : "从晚到早，空日期在最后");
  return `${direction === "asc" ? "升序" : "降序"}：${order}，再次点击取消`;
}

function setColumnSort(column, direction) {
  if (!isSortableColumn(column)) return;
  if (column.key === "actionElapsed") {
    actionSort.value = actionSort.value === direction ? "" : direction;
    dateSort.value = "";
  } else {
    const field = column.key === "expectedDate" ? "expected" : "estimated";
    const nextSort = `${field}-${direction}`;
    dateSort.value = dateSort.value === nextSort ? "" : nextSort;
    actionSort.value = "";
  }
  applyFilter();
}

function resetFilters() {
  keyword.value = "";
  categoryFilter.value = "";
  actionSort.value = "";
  dateSort.value = "";
  workflowFilters.value = activeTabId.value === EXECUTING_TAB_ID ? ["processing"] : [];
  creatorFilter.value = "";
  assigneeFilter.value = "";
  clearCreatedDate();
  clearAcceptedDate();
  expectedYear.value = "";
  expectedMonth.value = "";
  expectedDay.value = "";
  applyFilter();
}

function clearCreatedDate() {
  createdYear.value = "";
  createdMonth.value = "";
  createdDay.value = "";
}

function setCreatedDate(parts) {
  createdYear.value = parts.year;
  createdMonth.value = parts.month;
  createdDay.value = parts.day;
  applyFilter();
}

function clearAcceptedDate() {
  acceptedYear.value = "";
  acceptedMonth.value = "";
  acceptedDay.value = "";
}

function setAcceptedDate(parts) {
  acceptedYear.value = parts.year;
  acceptedMonth.value = parts.month;
  acceptedDay.value = parts.day;
  applyFilter();
}

function setExpectedDate(parts) {
  expectedYear.value = parts.year;
  expectedMonth.value = parts.month;
  expectedDay.value = parts.day;
  applyFilter();
}

function selectPrimaryTab(tabId) {
  if (recycleMode.value || !PRIMARY_TAB_IDS.has(tabId) || activeTabId.value === tabId) return;
  saveActiveViewState();
  activeTabId.value = tabId;
  restoreActiveViewState(tabId, false);
  emit("scope-change", scope.value);
  emitListState();
  loadRows({ clearResults: true });
}

function selectConfirmationView(value) {
  if (recycleMode.value || activeTabId.value !== "mine" || needsConfirmation.value === value) return;
  needsConfirmation.value = value;
  applyFilter();
}

function selectWorkflowState(value) {
  if (
    recycleMode.value
    || activeTabId.value === EXECUTING_TAB_ID
    || !normalizeWorkflowForTab(activeTabId.value, [value]).includes(value)
  ) return;
  if (!isDesktopViewport.value) {
    if (workflowFilters.value[0] !== value) setWorkflowFilters([value]);
    return;
  }
  setWorkflowFilters(workflowFilters.value.includes(value)
    ? workflowFilters.value.filter((selected) => selected !== value)
    : [...workflowFilters.value, value]);
}

function setWorkflowFilters(values) {
  workflowFilters.value = normalizeWorkflowForTab(activeTabId.value, values);
  applyFilter();
}

function toggleRecycle() {
  if (deleting.value || purging.value || restoringId.value || readingId.value) return;
  saveActiveViewState();
  recycleMode.value = !recycleMode.value;
  restoreActiveViewState(activeTabId.value, recycleMode.value);
  deleteTarget.value = null;
  purgeTarget.value = null;
  emit("recycle-change", recycleMode.value);
  emitListState();
  loadRows({ clearResults: true });
}

async function handleCategoriesChanged() {
  const filterCleared = await loadCategories();
  if (filterCleared) {
    page.value = 1;
    emitListState();
  }
  await loadRows({ clearResults: true });
}

function goToPage(nextPage) {
  const normalized = Math.min(totalPages.value, Math.max(1, Number(nextPage || 1)));
  if (normalized === page.value || loading.value) return;
  page.value = normalized;
  emitListState();
  loadRows();
}

function openItem(item) {
  if (item?.id) emit("open", item.id);
}

async function markFollowRead(item) {
  if (
    activeTabId.value !== FOLLOWING_TAB_ID
    || recycleMode.value
    || !item?.id
    || item.workflowState !== "archived"
    || !item.followUnread
    || readingId.value
  ) return;
  const itemId = String(item.id);
  readingId.value = itemId;
  actionError.value = "";
  try {
    const data = await apiPost(`/api/feedback/items/${item.id}/follow/read`);
    if (disposed) return;
    const targetIndex = rows.value.findIndex((row) => String(row.id) === itemId);
    if (targetIndex >= 0) {
      const follow = data?.follow || {};
      rows.value[targetIndex] = {
        ...rows.value[targetIndex],
        isFollowed: follow.isFollowed !== false,
        followUnread: follow.followUnread === true,
        followedAt: String(follow.followedAt || rows.value[targetIndex].followedAt || "").trim(),
        followReadAt: String(follow.followReadAt || "").trim(),
      };
    }
    if (taskSummary.value.followingUnreadCount !== null) {
      taskSummary.value.followingUnreadCount = Math.max(
        0,
        taskSummary.value.followingUnreadCount - 1,
      );
    }
    loadTaskSummary();
  } catch (error) {
    if (!disposed) {
      actionError.value = error instanceof Error ? error.message : "标记已阅失败";
    }
  } finally {
    if (!disposed && readingId.value === itemId) readingId.value = "";
  }
}

function startTableDrag(event) {
  if (event.button !== 0 || event.target?.closest?.("button,input,textarea,select,a")) return;
  const container = event.currentTarget;
  container.dataset.isDown = "true";
  container.dataset.dragged = "false";
  container.dataset.startX = String(event.pageX);
  container.dataset.scrollLeft = String(container.scrollLeft);
}

function moveTableDrag(event) {
  const container = event.currentTarget;
  if (container.dataset.isDown !== "true") return;
  const walk = (event.pageX - Number(container.dataset.startX || 0)) * 1.2;
  if (Math.abs(walk) > 5) {
    container.dataset.dragged = "true";
    event.preventDefault();
  }
  container.scrollLeft = Number(container.dataset.scrollLeft || 0) - walk;
}

function endTableDrag(event) {
  event.currentTarget.dataset.isDown = "false";
}

function handleRowClick(event, item) {
  if (event.target?.closest?.("button,a,input")) return;
  const container = event.currentTarget.closest(".feedback-list-scroll");
  if (container?.dataset.dragged === "true") {
    container.dataset.dragged = "false";
    return;
  }
  openItem(item);
}

function requestDelete(item) {
  if (recycleMode.value || !item?.canDelete) return;
  actionError.value = "";
  deleteTarget.value = item;
}

function requestPurge(item) {
  if (!recycleMode.value || !item?.canPurge || !props.canManageApp) return;
  actionError.value = "";
  purgeTarget.value = item;
}

async function confirmDelete() {
  if (!deleteTarget.value?.id || deleting.value) return;
  deleting.value = true;
  actionError.value = "";
  try {
    await apiDelete(`/api/feedback/items/${deleteTarget.value.id}`);
    deleteTarget.value = null;
    await Promise.all([loadRows(), loadTaskSummary()]);
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "删除失败";
  } finally {
    deleting.value = false;
  }
}

async function restoreItem(item) {
  if (!item?.id || !item.canRestore || restoringId.value) return;
  restoringId.value = String(item.id);
  actionError.value = "";
  try {
    await apiPost(`/api/feedback/items/${item.id}/restore`);
    await Promise.all([loadRows(), loadTaskSummary()]);
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "恢复失败";
  } finally {
    restoringId.value = "";
  }
}

async function confirmPurge() {
  if (!purgeTarget.value?.id || purging.value) return;
  purging.value = true;
  actionError.value = "";
  try {
    await apiDelete(`/api/feedback/items/${purgeTarget.value.id}/purge`);
    purgeTarget.value = null;
    await Promise.all([loadRows(), loadTaskSummary()]);
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "彻底删除失败";
  } finally {
    purging.value = false;
  }
}

watch(() => props.refreshVersion, (nextVersion, previousVersion) => {
  if (nextVersion !== previousVersion) {
    loadRows();
    loadTaskSummary();
  }
});
watch([creatorFilter, assigneeFilter], ([creatorUserId, assigneeUserId]) => {
  resolveSelectedEmployeeLabel(creatorUserId);
  resolveSelectedEmployeeLabel(assigneeUserId);
}, { immediate: true });
watch(
  () => [
    props.initialPage,
    props.initialKeyword,
    props.initialScope,
    props.initialTabId,
    props.initialRecycle,
    props.initialWorkflowStates.join(","),
    props.initialNeedsConfirmation,
    props.initialCategoryFilter,
    props.initialActionSort,
    props.initialDateSort,
    props.initialCreatorFilter,
    props.initialAssigneeFilter,
    props.initialCreatedYear,
    props.initialCreatedMonth,
    props.initialCreatedDay,
    props.initialAcceptedYear,
    props.initialAcceptedMonth,
    props.initialAcceptedDay,
    props.initialExpectedYear,
    props.initialExpectedMonth,
    props.initialExpectedDay,
    props.initialStateExplicit,
  ],
  () => {
    if (!props.initialStateExplicit) {
      const remembered = loadFeedbackListPreferences(props.preferenceOwner);
      if (remembered) hydrateRememberedTableStates(remembered);
      const nextTabId = PRIMARY_TAB_IDS.has(remembered?.activeTabId)
        ? remembered.activeTabId
        : activeTabId.value;
      const nextRecycle = remembered
        ? Boolean(remembered.recycleMode)
        : recycleMode.value;
      const nextState = normalizeTableState(
        nextTabId,
        tableStateCollection(nextRecycle)[nextTabId],
      );
      const changed = !activeViewMatches(nextTabId, nextRecycle, nextState);
      if (!changed) return;
      window.clearTimeout(searchTimer);
      searchTimer = null;
      activeTabId.value = nextTabId;
      recycleMode.value = nextRecycle;
      restoreActiveViewState(nextTabId, nextRecycle);
      emit("scope-change", scope.value);
      emit("recycle-change", recycleMode.value);
      emitListState();
      loadRows({ clearResults: true });
      return;
    }

    const requested = requestedViewFromProps();
    if (activeViewMatches(requested.tabId, requested.recycle, requested.state)) return;
    window.clearTimeout(searchTimer);
    searchTimer = null;
    saveActiveViewState();
    Object.assign(
      tableStateCollection(requested.recycle)[requested.tabId],
      requested.state,
    );
    activeTabId.value = requested.tabId;
    recycleMode.value = requested.recycle;
    restoreActiveViewState(requested.tabId, requested.recycle);
    persistListPreferences();
    emit("scope-change", scope.value);
    emit("recycle-change", recycleMode.value);
    loadRows({ clearResults: true });
  },
);
onMounted(() => {
  desktopViewport.addEventListener("change", updateDesktopViewport);
  loadCategories().then((filterCleared) => {
    if (!filterCleared) return;
    page.value = 1;
    emitListState();
    loadRows({ clearResults: true });
  });
  loadRows();
  loadTaskSummary();
});
onBeforeUnmount(() => {
  desktopViewport.removeEventListener("change", updateDesktopViewport);
  window.clearInterval(actionClockTimer);
  disposed = true;
  saveActiveViewState();
  requestSequence += 1;
  taskSummaryRequestSequence += 1;
  window.clearTimeout(searchTimer);
  Object.keys(employeeFilterSearchTimers).forEach((kind) => {
    window.clearTimeout(employeeFilterSearchTimers[kind]);
    employeeFilterSearch[kind].sequence += 1;
  });
  employeeLabelRequests.clear();
});
</script>

<template>
  <div class="feedback-list flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" data-feedback-list-variant="scaffold">
    <div class="shrink-0 border-b border-slate-200 bg-white">
      <div class="flex gap-2 overflow-x-auto px-3 py-2 [contain:paint] sm:px-4">
        <div class="flex shrink-0 gap-2" role="tablist" aria-label="提议范围">
          <button v-for="tab in PRIMARY_TABS" :id="`feedback-tab-${tab.id}`" :key="tab.id" type="button" role="tab" aria-controls="feedback-list-panel" class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md px-3 text-sm font-medium transition-colors" :class="!recycleMode && activeTabId === tab.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200 disabled:opacity-50'" :aria-label="tab.label" :aria-describedby="tab.countKey ? `feedback-tab-${tab.id}-count-description` : undefined" :aria-selected="!recycleMode && activeTabId === tab.id" :tabindex="!recycleMode && activeTabId === tab.id ? 0 : -1" :disabled="recycleMode" @click="selectPrimaryTab(tab.id)">
            <span>{{ tab.label }}</span>
            <template v-if="tab.countKey">
              <span class="inline-flex min-w-5 items-center justify-center rounded px-1.5 py-0.5 text-xs font-semibold tabular-nums" :class="!recycleMode && activeTabId === tab.id ? 'bg-white/20 text-white' : 'bg-white text-slate-500'" aria-hidden="true">{{ taskCountText(taskSummary[tab.countKey]) }}</span>
              <span :id="`feedback-tab-${tab.id}-count-description`" class="sr-only" aria-live="polite">{{ taskCountDescription(taskSummary[tab.countKey]) }}</span>
            </template>
          </button>
        </div>
        <button type="button" class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-600 shadow-sm transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700" @click="categoryManagerOpen = true"><FolderCog class="h-4 w-4" />分类管理</button>
      </div>
      <div v-if="!recycleMode && activeTabId !== EXECUTING_TAB_ID" class="flex gap-1.5 overflow-x-auto border-t border-slate-100 px-3 py-2 [scrollbar-width:none] sm:px-4" role="group" aria-label="任务阶段筛选">
        <button v-for="item in visibleWorkflowStates" :key="item.value" type="button" class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md border px-3 text-sm font-medium transition-colors" :class="workflowButtonClass(item.value)" :aria-pressed="workflowFilters.includes(item.value)" @click="selectWorkflowState(item.value)">
          <span>{{ item.label }}</span>
          <span class="inline-flex min-w-5 items-center justify-center rounded px-1.5 py-0.5 text-xs font-semibold tabular-nums" :class="workflowFilters.includes(item.value) ? 'bg-white/20 text-white' : 'bg-slate-100 text-slate-500'">{{ workflowCounts[item.value] || 0 }}</span>
        </button>
      </div>
    </div>

    <section id="feedback-list-panel" class="feedback-list-panel min-h-0 flex-1 overflow-hidden p-3 sm:p-4" role="tabpanel" :aria-labelledby="`feedback-tab-${activeTabId}`">
      <section class="feedback-list-shell flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div class="feedback-list-toolbar flex shrink-0 items-center justify-between gap-3 overflow-x-auto border-b border-slate-200 px-3 py-2 [scrollbar-width:none]">
          <div class="flex min-w-0 items-center gap-2">
            <div v-if="activeTabId === 'mine' && !recycleMode" class="inline-flex h-8 shrink-0 items-center rounded-md border border-slate-200 bg-slate-50 p-0.5" role="group" aria-label="提议确认视图">
              <button type="button" class="h-7 rounded-[4px] px-3 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50" :class="needsConfirmation ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:bg-white hover:text-slate-900'" :aria-pressed="needsConfirmation" @click="selectConfirmationView(true)">待我确认</button>
              <button type="button" class="h-7 rounded-[4px] px-3 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50" :class="!needsConfirmation ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:bg-white hover:text-slate-900'" :aria-pressed="!needsConfirmation" @click="selectConfirmationView(false)">全部提议</button>
            </div>
            <span v-if="recycleMode" class="rounded-md border border-red-100 bg-red-50 px-2 py-0.5 text-xs font-semibold text-red-600">回收站</span>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <button type="button" :class="recycleButtonClass" :disabled="loading || deleting || purging || Boolean(restoringId) || Boolean(readingId)" @click="toggleRecycle"><Trash2 class="h-4 w-4" />{{ recycleMode ? "回收站已选中" : "回收站" }}</button>
            <button v-if="hasFilters || actionSort || dateSort" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetFilters"><RotateCcw class="h-4 w-4" />重置</button>
            <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="loading || recycleMode" @click="emit('create')"><Plus class="h-4 w-4" />新增</button>
          </div>
        </div>
        <div v-if="actionError" class="shrink-0 border-b border-red-100 bg-red-50 px-3 py-2 text-center text-xs font-medium text-red-700" role="alert">{{ actionError }}</div>

        <div class="feedback-list-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing [scrollbar-width:none]" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag">
          <table class="feedback-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" :style="{ minWidth: `${tableMinWidth}px` }">
            <caption class="sr-only">{{ recycleMode ? `${activeTableSchema.label}回收站` : `${activeTableSchema.label}任务表` }}</caption>
            <colgroup><col v-for="column in activeColumns" :key="column.key" :style="{ width: `${column.width}px` }" /></colgroup>
            <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
              <tr class="bg-gray-50 text-center text-xs text-gray-500">
                <th v-for="column in activeColumns" :key="column.key" scope="col" class="whitespace-nowrap" :class="tableHeaderCellClass(column)" :aria-label="column.label" :aria-sort="isSortableColumn(column) ? (columnSortDirection(column) === 'asc' ? 'ascending' : columnSortDirection(column) === 'desc' ? 'descending' : 'none') : undefined">
                  <span v-if="isSortableColumn(column)" class="inline-flex items-center justify-center gap-1 align-middle">
                    <span>{{ column.label }}</span>
                    <span class="inline-flex flex-col">
                      <button v-for="direction in ['asc', 'desc']" :key="direction" type="button" class="inline-flex h-3 w-5 items-center justify-center rounded-sm hover:bg-blue-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500" :class="columnSortDirection(column) === direction ? 'text-blue-600' : 'text-slate-400'" :aria-label="`${column.label}${direction === 'asc' ? '升序' : '降序'}`" :aria-pressed="columnSortDirection(column) === direction" :title="columnSortTitle(column, direction)" @click="setColumnSort(column, direction)">
                        <component :is="direction === 'asc' ? ChevronUp : ChevronDown" class="h-3 w-3" aria-hidden="true" />
                      </button>
                    </span>
                  </span>
                  <template v-else>{{ column.label }}</template>
                </th>
              </tr>
              <tr class="bg-white text-center text-xs text-gray-500">
                <th v-for="column in activeColumns" :key="column.key" :class="tableHeaderCellClass(column, true)">
                  <input v-if="column.key === 'title'" v-model="keyword" type="search" maxlength="200" class="feedback-list-text-filter h-[30px] w-full rounded-lg border bg-white px-2 text-xs font-medium text-slate-700 outline-none transition-all placeholder:text-slate-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder=" " aria-label="搜索标题或详情" @input="scheduleSearch" @keydown.enter.prevent="applyFilter" />
                  <FeedbackTableFilterMenu v-else-if="column.key === 'category'" :key="`category-${isDesktopViewport}`" v-model="categorySelection" :options="categoryOptions" searchable :multiple="isDesktopViewport" :commit-on-select="!isDesktopViewport" placeholder="" search-placeholder="搜索分类" menu-width-class="w-[180px]" aria-label="分类筛选" @change="applyFilter" />
                  <span v-else-if="column.key === 'workflow' && activeTabId === EXECUTING_TAB_ID" class="inline-flex h-[30px] w-full items-center justify-center rounded-lg border border-blue-100 bg-blue-50 px-2 text-xs font-semibold text-blue-700">处理中</span>
                  <FeedbackTableFilterMenu v-else-if="column.key === 'workflow'" :key="`workflow-${isDesktopViewport}`" :model-value="isDesktopViewport ? workflowFilters : (workflowFilters[0] || '')" :options="workflowOptions" button-trigger :multiple="isDesktopViewport" :commit-on-select="!isDesktopViewport" hide-scrollbar placeholder="" menu-width-class="w-[180px]" aria-label="任务阶段筛选" @change="setWorkflowFilters" />
                  <FeedbackTableFilterMenu v-else-if="column.key === 'creator'" v-model="creatorFilter" :options="creatorEmployeeOptions" :selected-option="selectedCreatorOption" searchable remote-search commit-on-select :loading="employeeFilterSearch.creator.loading" :error-text="employeeFilterSearch.creator.error" placeholder="" search-placeholder="搜索发起人" menu-width-class="w-[190px]" aria-label="发起人筛选" @search="queueCreatorEmployeeFilterSearch" @change="applyFilter" />
                  <FeedbackTableFilterMenu v-else-if="column.key === 'assignee'" v-model="assigneeFilter" :options="assigneeEmployeeOptions" :selected-option="selectedAssigneeOption" searchable remote-search commit-on-select :loading="employeeFilterSearch.assignee.loading" :error-text="employeeFilterSearch.assignee.error" placeholder="" search-placeholder="搜索负责人" menu-width-class="w-[190px]" aria-label="负责人筛选" @search="queueAssigneeEmployeeFilterSearch" @change="applyFilter" />
                  <FeedbackDateFilter v-else-if="column.key === 'createdAt'" :year="createdYear" :month="createdMonth" :day="createdDay" :year-options="yearOptions" label-prefix="创建时间" @change="setCreatedDate" />
                  <FeedbackDateFilter v-else-if="column.key === 'acceptedAt'" :year="acceptedYear" :month="acceptedMonth" :day="acceptedDay" :year-options="yearOptions" label-prefix="接受时间" @change="setAcceptedDate" />
                  <FeedbackDateFilter v-else-if="column.key === 'expectedDate'" :year="expectedYear" :month="expectedMonth" :day="expectedDay" :year-options="yearOptions" @change="setExpectedDate" />
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading"><td :colspan="activeColumns.length" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400"><span class="inline-flex items-center gap-2"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载...</span></td></tr>
              <tr v-else-if="errorMessage"><td :colspan="activeColumns.length" class="h-72 border-b border-slate-100 px-5 text-center"><div class="inline-flex flex-col items-center gap-3 text-sm text-red-700"><span>{{ errorMessage }}</span><button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 font-medium hover:bg-red-50" @click="loadRows"><RotateCcw class="h-4 w-4" />重试</button></div></td></tr>
              <tr v-else-if="!rows.length"><td :colspan="activeColumns.length" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400">{{ emptyMessage }}</td></tr>
              <tr v-for="(item, index) in rows" v-else :key="item.id" :data-feedback-item-id="item.id" class="feedback-list-row group cursor-pointer border-t border-gray-50 text-slate-600 transition-colors hover:bg-blue-50/40" :class="{ 'is-detail-open': String(activeItemId) === String(item.id) }" tabindex="0" role="button" :aria-label="`查看提议：${item.title}`" @click="handleRowClick($event, item)" @keydown.enter.self.prevent="openItem(item)" @keydown.space.self.prevent="openItem(item)">
                <td v-for="column in activeColumns" :key="column.key" :class="tableBodyCellClass(column)">
                  <template v-if="column.key === 'sequence'">{{ (page - 1) * PAGE_SIZE + index + 1 }}</template>
                  <template v-else-if="column.key === 'title'"><div class="break-words text-[13px] font-semibold leading-5 text-blue-700" :title="item.title">{{ item.title || "-" }}</div><div v-if="recycleMode && item.deletedAt" class="mt-1 text-xs text-red-500">删除于 {{ formatDateTime(item.deletedAt) }}</div></template>
                  <span v-else-if="column.key === 'category'" class="block truncate text-center text-[13px] font-medium text-slate-700" :title="item.categoryName || '-'">{{ item.categoryName || "-" }}</span>
                  <span v-else-if="column.key === 'workflow'" class="inline-flex h-6 max-w-full items-center truncate rounded-md border px-2 text-xs font-semibold" :class="workflowBadgeClass(item)" :title="item.workflowStateLabel">{{ item.workflowStateLabel }}</span>
                  <span v-else-if="column.key === 'creator'" class="block truncate text-[13px] font-medium text-slate-700" :title="item.creatorName">{{ item.creatorName || "-" }}</span>
                  <span v-else-if="column.key === 'assignee'" class="block truncate text-[13px] font-medium text-slate-700" :title="item.assigneeName">{{ item.assigneeName || "-" }}</span>
                  <template v-else-if="column.key === 'actionElapsed'">
                    <span v-if="item.workflowState !== 'archived'" :title="`最近操作时间：${formatDateTime(item.lastActionAt)}`">{{ formatElapsedDays(item.lastActionAt, actionNow) }}</span>
                    <template v-else>-</template>
                  </template>
                  <template v-else-if="column.key === 'createdAt'">{{ formatDateTime(item.createdAt) }}</template>
                  <template v-else-if="column.key === 'acceptedAt'">{{ formatDateTime(item.acceptedAt) }}</template>
                  <template v-else-if="column.key === 'expectedDate'">{{ item.expectedCompletionDate || "-" }}</template>
                  <template v-else-if="column.key === 'estimatedDate'">{{ item.estimatedCompletionDate || "-" }}</template>
                  <span v-else-if="column.key === 'estimatedDelay'" class="block text-center text-xs tabular-nums" :class="item.estimatedDelayDays > 0 ? 'text-amber-700' : 'text-slate-600'">{{ item.estimatedDelayDays === null ? '-' : `${item.estimatedDelayDays} 天` }}</span>
                  <template v-else-if="column.key === 'actions'">
                    <div v-if="recycleMode" class="flex items-center justify-center gap-1">
                      <button v-if="item.canRestore" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-blue-50 hover:text-blue-600" :disabled="Boolean(restoringId)" title="恢复" aria-label="恢复" @click.stop="restoreItem(item)"><LoaderCircle v-if="restoringId === String(item.id)" class="h-4 w-4 animate-spin" /><RotateCcw v-else class="h-4 w-4" /></button>
                      <button v-if="item.canPurge && canManageApp" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600" title="彻底删除" aria-label="彻底删除" @click.stop="requestPurge(item)"><Trash2 class="h-4 w-4" /></button>
                    </div>
                    <div v-else class="flex items-center justify-center gap-1">
                      <button
                        v-if="activeTabId === FOLLOWING_TAB_ID && item.workflowState === 'archived' && item.followUnread"
                        type="button"
                        class="inline-flex h-8 min-w-[58px] shrink-0 items-center justify-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100 disabled:cursor-not-allowed disabled:opacity-60"
                        :disabled="Boolean(readingId)"
                        :aria-busy="readingId === String(item.id)"
                        :aria-label="`将“${item.title}”标记为已阅`"
                        @click.stop="markFollowRead(item)"
                      >
                        <LoaderCircle v-if="readingId === String(item.id)" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                        <CheckCheck v-else class="h-3.5 w-3.5" aria-hidden="true" />
                        {{ readingId === String(item.id) ? "标记中" : "已阅" }}
                      </button>
                      <button v-if="item.canDelete" type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600" title="移入回收站" aria-label="移入回收站" @click.stop="requestDelete(item)"><Trash2 class="h-4 w-4" /></button>
                    </div>
                  </template>
                  <template v-else>-</template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <footer v-if="!errorMessage" class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
          <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">{{ recycleMode ? "回收站" : "共" }} <span class="font-medium text-gray-700">{{ total }}</span> 条 · 每页 {{ PAGE_SIZE }} 条</div>
          <div class="flex items-center gap-1 rounded-md border border-slate-100 bg-slate-50 p-0.5">
            <button type="button" class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="page <= 1 || loading" @click="goToPage(page - 1)">上一页</button>
            <template v-for="entry in visiblePages" :key="entry">
              <span v-if="String(entry).startsWith('ellipsis-')" class="px-1.5 py-1 text-xs text-slate-400">...</span>
              <button v-else type="button" class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="entry === page ? 'bg-white text-blue-600 shadow-sm ring-1 ring-slate-200/50' : 'text-slate-600 hover:bg-white hover:text-blue-600'" :aria-current="entry === page ? 'page' : undefined" :disabled="loading" @click="goToPage(entry)">{{ entry }}</button>
            </template>
            <button type="button" class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="page >= totalPages || loading" @click="goToPage(page + 1)">下一页</button>
          </div>
        </footer>
      </section>
      <ConfirmDialog :open="Boolean(deleteTarget)" title="移入回收站？" :message="deleteTarget ? `“${deleteTarget.title}”将从正常提议列表移入回收站。` : ''" confirm-text="确认移入" :busy="deleting" :error="actionError" @cancel="deleteTarget = null" @confirm="confirmDelete" />
      <ConfirmDialog :open="Boolean(purgeTarget)" title="彻底删除这条提议？" :message="purgeTarget ? `“${purgeTarget.title}”删除后无法恢复。` : ''" confirm-text="彻底删除" :busy="purging" :error="actionError" @cancel="purgeTarget = null" @confirm="confirmPurge" />
    </section>
    <FeedbackCategoryManagerDrawer :open="categoryManagerOpen" :can-manage="canManageApp" @close="categoryManagerOpen = false" @changed="handleCategoriesChanged" />
  </div>
</template>
