<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  FolderCog,
  LoaderCircle,
  Plus,
  RotateCcw,
  Trash2,
} from "@lucide/vue";

import { apiDelete, apiGet, apiPost } from "@/api";
import ConfirmDialog from "@/components/help/ConfirmDialog.vue";
import HelpCategoryManagerDrawer from "@/components/help/HelpCategoryManagerDrawer.vue";
import HelpTableFilterMenu from "@/components/help/HelpTableFilterMenu.vue";
import {
  HELP_CANCELLED_STATE,
  HELP_WORKFLOW_STATES,
  formatDateTime,
  normalizeEmployee,
  normalizeHelpCategory,
  normalizeHelpItem,
} from "@/lib/help";
import {
  loadHelpListPreferences,
  saveHelpListPreferences,
} from "@/lib/help-list-preferences";

const props = defineProps({
  activeItemId: { type: [Number, String], default: "" },
  initialPage: { type: Number, default: 1 },
  initialKeyword: { type: String, default: "" },
  initialScope: { type: String, default: "responsible" },
  initialTabId: { type: String, default: "" },
  initialRecycle: { type: Boolean, default: false },
  initialWorkflowStates: { type: Array, default: () => [] },
  initialNeedsConfirmation: { type: Boolean, default: false },
  initialCategoryFilter: { type: String, default: "" },
  initialRequesterFilter: { type: String, default: "" },
  initialHelperFilter: { type: String, default: "" },
  initialExpectedYear: { type: String, default: "" },
  initialExpectedMonth: { type: String, default: "" },
  initialExpectedDay: { type: String, default: "" },
  initialStateExplicit: { type: Boolean, default: false },
  preferenceOwner: { type: String, default: "" },
  refreshVersion: { type: Number, default: 0 },
  canManageApp: { type: Boolean, default: false },
});
const emit = defineEmits(["create", "open", "state-change", "scope-change", "recycle-change"]);

const PAGE_SIZE = 20;
const CONFIRM_TAB_ID = "confirm";
const HELPING_TAB_ID = "helping";
const PRIMARY_TABS = [
  { id: HELPING_TAB_ID, label: "我帮助中", scope: "responsible", needsConfirmation: false, workflowStates: ["helping"], countKey: "inProgressCount" },
  { id: CONFIRM_TAB_ID, label: "等我确认", scope: "all", needsConfirmation: true, workflowStates: [], countKey: "awaitingConfirmationCount" },
  { id: "responsible", label: "我负责的", scope: "responsible", needsConfirmation: false, workflowStates: [] },
  { id: "participating", label: "我参与的", scope: "participating", needsConfirmation: false, workflowStates: [] },
  { id: "mine", label: "我发起的", scope: "mine", needsConfirmation: false, workflowStates: [] },
  { id: "all", label: "全部求助", scope: "all", needsConfirmation: false, workflowStates: [] },
];
const PRIMARY_TAB_IDS = new Set(PRIMARY_TABS.map((tab) => tab.id));
const SCOPE_VALUES = new Set(PRIMARY_TABS.map((tab) => tab.scope));
function createHelpTableColumns() {
  return [
    { key: "sequence", label: "序号", width: 48 },
    { key: "title", label: "标题", width: 250 },
    { key: "category", label: "分类", width: 145 },
    { key: "workflow", label: "求助状态", width: 135 },
    { key: "requester", label: "求助人", width: 160 },
    { key: "helper", label: "帮助负责人", width: 170 },
    { key: "expectedDate", label: "期望解决时间", width: 200 },
    { key: "actions", label: "操作", width: 80 },
  ];
}
const TAB_TABLE_SCHEMAS = {
  responsible: { label: "我负责的", emptyText: "暂无我负责的求助", filterEmptyText: "没有匹配的我负责的求助", columns: createHelpTableColumns() },
  participating: { label: "我参与的", emptyText: "暂无我参与的求助", filterEmptyText: "没有匹配的我参与的求助", columns: createHelpTableColumns() },
  mine: { label: "我发起的", emptyText: "暂无我发起的求助", filterEmptyText: "没有匹配的我发起的求助", columns: createHelpTableColumns() },
  [CONFIRM_TAB_ID]: { label: "等我确认", emptyText: "暂无等我确认的求助", filterEmptyText: "没有匹配的待确认求助", columns: createHelpTableColumns() },
  [HELPING_TAB_ID]: { label: "我帮助中", emptyText: "暂无我帮助中的求助", filterEmptyText: "没有匹配的帮助中求助", columns: createHelpTableColumns() },
  all: { label: "全部求助", emptyText: "暂无求助", filterEmptyText: "没有匹配的求助", columns: createHelpTableColumns() },
};
const WORKFLOW_STATE_VALUES = new Set(HELP_WORKFLOW_STATES.map((item) => item.value));
const CONFIRMATION_WORKFLOW_STATE_VALUES = new Set(["requested", "resolution_pending", "cancel_pending"]);
const CONFIRMATION_WORKFLOW_STATES = HELP_WORKFLOW_STATES.filter((item) => (
  CONFIRMATION_WORKFLOW_STATE_VALUES.has(item.value)
));
function primaryTabForId(tabId) {
  return PRIMARY_TABS.find((tab) => tab.id === tabId)
    || PRIMARY_TABS.find((tab) => tab.id === "responsible");
}
function primaryTabIdForState(scopeValue, needsConfirmationValue, workflowStateValues, preferredTabId = "") {
  if (PRIMARY_TAB_IDS.has(preferredTabId)) return preferredTabId;
  if (scopeValue === "all" && needsConfirmationValue) return CONFIRM_TAB_ID;
  if (
    scopeValue === "responsible"
    && !needsConfirmationValue
    && workflowStateValues.length === 1
    && workflowStateValues[0] === "helping"
  ) {
    return preferredTabId === "responsible" ? "responsible" : HELPING_TAB_ID;
  }
  return PRIMARY_TAB_IDS.has(scopeValue) ? scopeValue : "responsible";
}
function normalizeWorkflowForTab(tabId, workflowStateValues) {
  if (tabId === HELPING_TAB_ID) return ["helping"];
  const allowedValues = tabId === CONFIRM_TAB_ID
    ? CONFIRMATION_WORKFLOW_STATE_VALUES
    : WORKFLOW_STATE_VALUES;
  const requestedValues = Array.isArray(workflowStateValues)
    ? workflowStateValues
    : String(workflowStateValues || "").split(",");
  const firstValidValue = requestedValues
    .map((value) => String(value || "").trim().toLowerCase())
    .find((value) => allowedValues.has(value));
  return firstValidValue ? [firstValidValue] : [];
}
function sameWorkflowStates(left, right) {
  return left.length === right.length && left.every((value, index) => value === right[index]);
}
const currentYear = new Date().getFullYear();
const allowedYearValues = new Set(Array.from({ length: 8 }, (_, index) => String(currentYear - 2 + index)));

function boundedText(value, maxLength) {
  return String(value || "").slice(0, maxLength);
}

function normalizedDateParts(source, fallback) {
  const rawYear = String(source.expectedYear ?? fallback.expectedYear ?? "").trim();
  const rawMonth = String(source.expectedMonth ?? fallback.expectedMonth ?? "").trim();
  const rawDay = String(source.expectedDay ?? fallback.expectedDay ?? "").trim();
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
  return { expectedYear, expectedMonth, expectedDay };
}

function defaultTableState(tabId) {
  const tab = primaryTabForId(tabId);
  return {
    scope: tab.scope,
    page: 1,
    keyword: "",
    categoryFilter: "",
    workflowFilters: [...tab.workflowStates],
    requesterFilter: "",
    helperFilter: "",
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
  const categoryValue = String(source.categoryFilter ?? fallback.categoryFilter ?? "").trim();
  return {
    scope: tab.scope,
    page: normalizePage(source.page, normalizePage(fallback.page)),
    keyword: boundedText(source.keyword ?? fallback.keyword, 200),
    categoryFilter: /^\d+$/.test(categoryValue) ? categoryValue.slice(0, 64) : "",
    workflowFilters: normalizeWorkflowForTab(
      tab.id,
      source.workflowFilters ?? fallback.workflowFilters,
    ),
    requesterFilter: String(source.requesterFilter ?? fallback.requesterFilter ?? "").trim().slice(0, 128),
    helperFilter: String(source.helperFilter ?? fallback.helperFilter ?? "").trim().slice(0, 128),
    ...dateParts,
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

const storedPreferences = loadHelpListPreferences(props.preferenceOwner);
const normalizedInitialScope = SCOPE_VALUES.has(props.initialScope) ? props.initialScope : "responsible";
const normalizedInitialWorkflowStates = normalizeWorkflowForTab("responsible", props.initialWorkflowStates);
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
  workflowFilters: props.initialWorkflowStates,
  requesterFilter: props.initialRequesterFilter,
  helperFilter: props.initialHelperFilter,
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
const workflowCounts = ref(Object.fromEntries(HELP_WORKFLOW_STATES.map((item) => [item.value, 0])));
const taskSummary = ref({
  awaitingConfirmationCount: null,
  inProgressCount: null,
});
const keyword = ref(initialViewState.keyword);
const activeTabId = ref(initialActiveTabId);
const scope = ref(primaryTabForId(initialActiveTabId).scope);
const recycleMode = ref(initialRecycleMode);
const needsConfirmation = ref(initialRecycleMode ? false : initialViewState.needsConfirmation);
const categoryFilter = ref(initialViewState.categoryFilter);
const workflowFilters = ref([...initialViewState.workflowFilters]);
const requesterFilter = ref(initialViewState.requesterFilter);
const helperFilter = ref(initialViewState.helperFilter);
const expectedYear = ref(initialViewState.expectedYear);
const expectedMonth = ref(initialViewState.expectedMonth);
const expectedDay = ref(initialViewState.expectedDay);
const employees = ref([]);
const categories = ref([]);
const categoryManagerOpen = ref(false);
const deleteTarget = ref(null);
const purgeTarget = ref(null);
const deleting = ref(false);
const purging = ref(false);
const restoringId = ref("");
const tabTableStates = reactive(initialNormalStates);
const recycleTableStates = reactive(initialRecycleStates);
let requestSequence = 0;
let taskSummaryRequestSequence = 0;
let searchTimer = null;

const normalizedKeyword = computed(() => keyword.value.trim());
const hasFilters = computed(() => Boolean(
  normalizedKeyword.value
  || categoryFilter.value
  || (activeTabId.value !== HELPING_TAB_ID && workflowFilters.value.length)
  || requesterFilter.value
  || helperFilter.value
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
const employeeOptions = computed(() => employees.value.map((employee) => ({ value: employee.userId, label: employee.name })));
const categoryOptions = computed(() => categories.value.map((category) => ({ value: String(category.id), label: category.name })));
const visibleWorkflowStates = computed(() => (
  activeTabId.value === CONFIRM_TAB_ID ? CONFIRMATION_WORKFLOW_STATES : HELP_WORKFLOW_STATES
));
const workflowOptions = computed(() => visibleWorkflowStates.value.map((item) => ({ ...item })));
const yearOptions = computed(() => Array.from({ length: 8 }, (_, index) => String(currentYear - 2 + index)));
const monthOptions = computed(() => Array.from({ length: 12 }, (_, index) => String(index + 1)));
const dayOptions = computed(() => {
  const year = Number(expectedYear.value) || currentYear;
  const month = Number(expectedMonth.value);
  const count = month ? new Date(year, month, 0).getDate() : 31;
  return Array.from({ length: count }, (_, index) => String(index + 1));
});
const expectedDate = computed(() => (
  expectedYear.value && expectedMonth.value && expectedDay.value
    ? `${expectedYear.value}-${String(expectedMonth.value).padStart(2, "0")}-${String(expectedDay.value).padStart(2, "0")}`
    : ""
));
const activeTableSchema = computed(() => TAB_TABLE_SCHEMAS[activeTabId.value] || TAB_TABLE_SCHEMAS.responsible);
const activeColumns = computed(() => activeTableSchema.value.columns);
const tableMinWidth = computed(() => activeColumns.value.reduce((width, column) => width + column.width, 0));
const emptyMessage = computed(() => {
  if (recycleMode.value) return "回收站暂无求助";
  if (activeTabId.value === CONFIRM_TAB_ID) return hasFilters.value ? TAB_TABLE_SCHEMAS.confirm.filterEmptyText : TAB_TABLE_SCHEMAS.confirm.emptyText;
  if (activeTabId.value === HELPING_TAB_ID) return hasFilters.value ? TAB_TABLE_SCHEMAS.helping.filterEmptyText : TAB_TABLE_SCHEMAS.helping.emptyText;
  if (needsConfirmation.value) {
    return hasFilters.value ? "没有匹配的待确认求助" : "暂无待我确认的求助";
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
    requesterFilter: requesterFilter.value,
    helperFilter: helperFilter.value,
    expectedYear: expectedYear.value,
    expectedMonth: expectedMonth.value,
    expectedDay: expectedDay.value,
  });
}

function tableStateCollection(recycle = recycleMode.value) {
  return recycle ? recycleTableStates : tabTableStates;
}

function persistListPreferences() {
  saveHelpListPreferences(props.preferenceOwner, {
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
    workflowFilters: [...workflowFilters.value],
    requesterFilter: requesterFilter.value,
    helperFilter: helperFilter.value,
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
  categoryFilter.value = normalizedState.categoryFilter;
  workflowFilters.value = [...normalizedState.workflowFilters];
  requesterFilter.value = normalizedState.requesterFilter;
  helperFilter.value = normalizedState.helperFilter;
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
    && sameWorkflowStates(workflowFilters.value, state.workflowFilters)
    && requesterFilter.value === state.requesterFilter
    && helperFilter.value === state.helperFilter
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
  let requestedScope = SCOPE_VALUES.has(props.initialScope) ? props.initialScope : "responsible";
  if (props.initialNeedsConfirmation && !["mine", "all"].includes(requestedScope)) {
    requestedScope = "mine";
  }
  const requestedWorkflowStates = normalizeWorkflowForTab("responsible", props.initialWorkflowStates);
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
      workflowFilters: requestedWorkflowStates,
      requesterFilter: props.initialRequesterFilter,
      helperFilter: props.initialHelperFilter,
      expectedYear: props.initialExpectedYear,
      expectedMonth: props.initialExpectedMonth,
      expectedDay: props.initialExpectedDay,
      needsConfirmation: requestedConfirmation,
    }),
  };
}

function workflowBadgeClass(item) {
  if (item.workflowState === HELP_CANCELLED_STATE.value) return "border-red-100 bg-red-50 text-red-600";
  if (item.workflowState === "cancel_pending") return "border-orange-100 bg-orange-50 text-orange-700";
  if (item.workflowState === "resolved") return "border-emerald-100 bg-emerald-50 text-emerald-700";
  if (item.workflowState === "resolution_pending") return "border-cyan-100 bg-cyan-50 text-cyan-700";
  if (item.workflowState === "helping") return "border-blue-100 bg-blue-50 text-blue-700";
  return "border-amber-100 bg-amber-50 text-amber-700";
}

function workflowButtonClass(value) {
  if (!workflowFilters.value.includes(value)) {
    return "border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900";
  }
  if (value === "cancelled") return "border-red-600 bg-red-600 text-white shadow-sm";
  if (value === "cancel_pending") return "border-orange-500 bg-orange-500 text-white shadow-sm";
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
  if (column.key === "expectedDate") return "whitespace-nowrap px-2.5 py-2 font-mono text-[12px] text-slate-600";
  return "px-2.5 py-2";
}

async function loadEmployees() {
  try {
    const data = await apiGet("/api/help/directory/employees", { keyword: "", limit: 100, offset: 0 });
    employees.value = (Array.isArray(data?.items) ? data.items : []).map(normalizeEmployee).filter((employee) => employee.userId);
  } catch {
    employees.value = [];
  }
}

async function loadCategories() {
  try {
    const data = await apiGet("/api/help/categories");
    categories.value = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeHelpCategory)
      .filter((category) => category.id && category.name);
    const categoryIds = new Set(categories.value.map((category) => String(category.id)));
    let preferencesChanged = false;
    let activeFilterCleared = false;
    [
      [false, tabTableStates],
      [true, recycleTableStates],
    ].forEach(([isRecycle, states]) => {
      PRIMARY_TABS.forEach((tab) => {
        const state = states[tab.id];
        if (!state?.categoryFilter || categoryIds.has(state.categoryFilter)) return;
        state.categoryFilter = "";
        state.page = 1;
        preferencesChanged = true;
        if (isRecycle === recycleMode.value && tab.id === activeTabId.value) {
          activeFilterCleared = true;
        }
      });
    });
    if (categoryFilter.value && !categoryIds.has(categoryFilter.value)) {
      categoryFilter.value = "";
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
    const data = await apiGet("/api/help/task-summary");
    if (sequence !== taskSummaryRequestSequence) return;
    taskSummary.value = {
      awaitingConfirmationCount: normalizeTaskCount(data?.awaitingConfirmationCount),
      inProgressCount: normalizeTaskCount(data?.inProgressCount),
    };
  } catch {
    if (sequence !== taskSummaryRequestSequence) return;
    taskSummary.value = {
      awaitingConfirmationCount: null,
      inProgressCount: null,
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
    const data = await apiGet("/api/help/items", {
      page: requestedPage,
      pageSize: PAGE_SIZE,
      keyword: normalizedKeyword.value,
      scope: scope.value,
      needsConfirmation: requestNeedsConfirmation.value ? 1 : undefined,
      categoryId: categoryFilter.value || undefined,
      workflowState: workflowFilters.value.length ? workflowFilters.value.join(",") : undefined,
      requesterUserId: requesterFilter.value || undefined,
      helperUserId: helperFilter.value || undefined,
      expectedResolutionDate: expectedDate.value || undefined,
      expectedDateYear: expectedYear.value || undefined,
      expectedDateMonth: expectedMonth.value || undefined,
      expectedDateDay: expectedDay.value || undefined,
      onlyDeleted: recycleMode.value ? 1 : undefined,
    });
    if (sequence !== requestSequence) return;
    rows.value = (Array.isArray(data?.items) ? data.items : []).map(normalizeHelpItem).filter((item) => item.id > 0);
    total.value = Math.max(0, Number(data?.total || 0));
    totalPages.value = Math.max(1, Number(data?.totalPages || Math.ceil(total.value / PAGE_SIZE) || 1));
    workflowCounts.value = Object.fromEntries(HELP_WORKFLOW_STATES.map((item) => [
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
    workflowCounts.value = Object.fromEntries(HELP_WORKFLOW_STATES.map((item) => [item.value, 0]));
    errorMessage.value = error instanceof Error ? error.message : "求助列表加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function applyFilter() {
  page.value = 1;
  emitListState();
  loadRows({ clearResults: true });
}

function scheduleSearch() {
  window.clearTimeout(searchTimer);
  page.value = 1;
  emitListState();
  searchTimer = window.setTimeout(() => loadRows({ clearResults: true }), 280);
}

function resetFilters() {
  keyword.value = "";
  categoryFilter.value = "";
  workflowFilters.value = activeTabId.value === HELPING_TAB_ID ? ["helping"] : [];
  requesterFilter.value = "";
  helperFilter.value = "";
  expectedYear.value = "";
  expectedMonth.value = "";
  expectedDay.value = "";
  applyFilter();
}

function setExpectedPart(part, value) {
  if (part === "year") {
    expectedYear.value = value;
    expectedMonth.value = "";
    expectedDay.value = "";
  } else if (part === "month") {
    expectedMonth.value = value;
    expectedDay.value = "";
  } else {
    expectedDay.value = value;
  }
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
    || activeTabId.value === HELPING_TAB_ID
    || !normalizeWorkflowForTab(activeTabId.value, [value]).includes(value)
  ) return;
  if (workflowFilters.value[0] === value) return;
  workflowFilters.value = [value];
  applyFilter();
}

function setWorkflowFilters(values) {
  workflowFilters.value = normalizeWorkflowForTab(activeTabId.value, values);
  applyFilter();
}

function toggleRecycle() {
  if (deleting.value || purging.value || restoringId.value) return;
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
  const container = event.currentTarget.closest(".help-list-scroll");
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
    await apiDelete(`/api/help/items/${deleteTarget.value.id}`);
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
    await apiPost(`/api/help/items/${item.id}/restore`);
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
    await apiDelete(`/api/help/items/${purgeTarget.value.id}/purge`);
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
    props.initialRequesterFilter,
    props.initialHelperFilter,
    props.initialExpectedYear,
    props.initialExpectedMonth,
    props.initialExpectedDay,
    props.initialStateExplicit,
  ],
  () => {
    if (!props.initialStateExplicit) {
      const remembered = loadHelpListPreferences(props.preferenceOwner);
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
  loadEmployees();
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
  saveActiveViewState();
  requestSequence += 1;
  taskSummaryRequestSequence += 1;
  window.clearTimeout(searchTimer);
});
</script>

<template>
  <div class="help-list flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" data-help-list-variant="workspace">
    <div class="shrink-0 border-b border-slate-200 bg-white">
      <div class="flex gap-2 overflow-x-auto px-3 py-2 sm:px-4">
        <div class="flex shrink-0 gap-2" role="tablist" aria-label="求助视图">
          <button v-for="tab in PRIMARY_TABS" :id="`help-tab-${tab.id}`" :key="tab.id" type="button" role="tab" aria-controls="help-list-panel" class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md px-3 text-sm font-medium transition-colors" :class="!recycleMode && activeTabId === tab.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200 disabled:opacity-50'" :aria-label="tab.label" :aria-describedby="tab.countKey ? `help-tab-${tab.id}-count-description` : undefined" :aria-selected="!recycleMode && activeTabId === tab.id" :tabindex="!recycleMode && activeTabId === tab.id ? 0 : -1" :disabled="recycleMode" @click="selectPrimaryTab(tab.id)">
            <span>{{ tab.label }}</span>
            <template v-if="tab.countKey">
              <span class="inline-flex min-w-5 items-center justify-center rounded px-1.5 py-0.5 text-xs font-semibold tabular-nums" :class="!recycleMode && activeTabId === tab.id ? 'bg-white/20 text-white' : 'bg-white text-slate-500'" aria-hidden="true">{{ taskCountText(taskSummary[tab.countKey]) }}</span>
              <span :id="`help-tab-${tab.id}-count-description`" class="sr-only" aria-live="polite">{{ taskCountDescription(taskSummary[tab.countKey]) }}</span>
            </template>
          </button>
        </div>
        <button type="button" class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-600 shadow-sm transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700" @click="categoryManagerOpen = true"><FolderCog class="h-4 w-4" />分类管理</button>
      </div>
      <div v-if="!recycleMode && activeTabId !== HELPING_TAB_ID" class="flex gap-1.5 overflow-x-auto border-t border-slate-100 px-3 py-2 [scrollbar-width:none] sm:px-4" role="group" aria-label="求助状态筛选">
        <button v-for="item in visibleWorkflowStates" :key="item.value" type="button" class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md border px-3 text-sm font-medium transition-colors" :class="workflowButtonClass(item.value)" :aria-pressed="workflowFilters.includes(item.value)" @click="selectWorkflowState(item.value)">
          <span>{{ item.label }}</span>
          <span class="inline-flex min-w-5 items-center justify-center rounded px-1.5 py-0.5 text-xs font-semibold tabular-nums" :class="workflowFilters.includes(item.value) ? 'bg-white/20 text-white' : 'bg-slate-100 text-slate-500'">{{ workflowCounts[item.value] || 0 }}</span>
        </button>
      </div>
    </div>

    <section id="help-list-panel" class="help-list-panel min-h-0 flex-1 overflow-hidden p-3 sm:p-4" role="tabpanel" :aria-labelledby="`help-tab-${activeTabId}`">
      <section class="help-list-shell flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div class="help-list-toolbar flex shrink-0 items-center justify-between gap-3 overflow-x-auto border-b border-slate-200 px-3 py-2 [scrollbar-width:none]">
          <div class="flex min-w-0 items-center gap-2">
            <div v-if="activeTabId === 'mine' && !recycleMode" class="inline-flex h-8 shrink-0 items-center rounded-md border border-slate-200 bg-slate-50 p-0.5" role="group" aria-label="求助确认视图">
              <button type="button" class="h-7 rounded-[4px] px-3 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50" :class="needsConfirmation ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:bg-white hover:text-slate-900'" :aria-pressed="needsConfirmation" @click="selectConfirmationView(true)">待我确认</button>
              <button type="button" class="h-7 rounded-[4px] px-3 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50" :class="!needsConfirmation ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600 hover:bg-white hover:text-slate-900'" :aria-pressed="!needsConfirmation" @click="selectConfirmationView(false)">全部求助</button>
            </div>
            <span v-if="recycleMode" class="rounded-md border border-red-100 bg-red-50 px-2 py-0.5 text-xs font-semibold text-red-600">回收站</span>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <button type="button" :class="recycleButtonClass" :disabled="loading || deleting || purging || Boolean(restoringId)" @click="toggleRecycle"><Trash2 class="h-4 w-4" />{{ recycleMode ? "回收站已选中" : "回收站" }}</button>
            <button v-if="hasFilters" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetFilters"><RotateCcw class="h-4 w-4" />重置</button>
            <button type="button" data-ai-action="help.create" class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="loading || recycleMode" @click="emit('create')"><Plus class="h-4 w-4" />发起求助</button>
          </div>
        </div>
        <div v-if="actionError" class="shrink-0 border-b border-red-100 bg-red-50 px-3 py-2 text-center text-xs font-medium text-red-700" role="alert">{{ actionError }}</div>

        <div class="help-list-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing [scrollbar-width:none]" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag">
          <table class="help-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" :style="{ minWidth: `${tableMinWidth}px` }">
            <caption class="sr-only">{{ recycleMode ? `${activeTableSchema.label}回收站` : `${activeTableSchema.label}求助表` }}</caption>
            <colgroup><col v-for="column in activeColumns" :key="column.key" :style="{ width: `${column.width}px` }" /></colgroup>
            <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
              <tr class="bg-gray-50 text-center text-xs text-gray-500">
                <th v-for="column in activeColumns" :key="column.key" class="whitespace-nowrap" :class="tableHeaderCellClass(column)">{{ column.label }}</th>
              </tr>
              <tr class="bg-white text-center text-xs text-gray-500">
                <th v-for="column in activeColumns" :key="column.key" :class="tableHeaderCellClass(column, true)">
                  <input v-if="column.key === 'title'" v-model="keyword" type="search" maxlength="200" class="help-list-text-filter h-[30px] w-full rounded-lg border bg-white px-2 text-xs font-medium text-slate-700 outline-none transition-all placeholder:text-slate-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder=" " aria-label="搜索标题或详情" @input="scheduleSearch" @keydown.enter.prevent="applyFilter" />
                  <HelpTableFilterMenu v-else-if="column.key === 'category'" v-model="categoryFilter" :options="categoryOptions" searchable commit-on-select placeholder="" search-placeholder="搜索分类" menu-width-class="w-[180px]" aria-label="分类筛选" @change="applyFilter" />
                  <span v-else-if="column.key === 'workflow' && activeTabId === HELPING_TAB_ID" class="inline-flex h-[30px] w-full items-center justify-center rounded-lg border border-blue-100 bg-blue-50 px-2 text-xs font-semibold text-blue-700">帮助中</span>
                  <HelpTableFilterMenu v-else-if="column.key === 'workflow'" :model-value="workflowFilters[0] || ''" :options="workflowOptions" button-trigger commit-on-select hide-scrollbar placeholder="" menu-width-class="w-[180px]" aria-label="求助状态筛选" @change="setWorkflowFilters" />
                  <HelpTableFilterMenu v-else-if="column.key === 'requester'" v-model="requesterFilter" :options="employeeOptions" searchable commit-on-select placeholder="" search-placeholder="搜索求助人" menu-width-class="w-[190px]" aria-label="求助人筛选" @change="applyFilter" />
                  <HelpTableFilterMenu v-else-if="column.key === 'helper'" v-model="helperFilter" :options="employeeOptions" searchable commit-on-select placeholder="" search-placeholder="搜索帮助负责人" menu-width-class="w-[190px]" aria-label="帮助负责人筛选" @change="applyFilter" />
                  <div v-else-if="column.key === 'expectedDate'" class="flex items-center justify-center gap-1"><HelpTableFilterMenu :model-value="expectedYear" :options="yearOptions" searchable commit-on-select placeholder="年" search-placeholder="搜索年份" menu-width-class="w-[82px]" aria-label="年份筛选" @change="setExpectedPart('year', $event)" /><HelpTableFilterMenu :model-value="expectedMonth" :options="monthOptions" searchable commit-on-select placeholder="月" search-placeholder="搜索月份" menu-width-class="w-[62px]" :disabled="!expectedYear" aria-label="月份筛选" @change="setExpectedPart('month', $event)" /><HelpTableFilterMenu :model-value="expectedDay" :options="dayOptions" searchable commit-on-select placeholder="日" search-placeholder="搜索日期" menu-width-class="w-[62px]" :disabled="!expectedYear || !expectedMonth" align-right aria-label="日期筛选" @change="setExpectedPart('day', $event)" /></div>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading"><td :colspan="activeColumns.length" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400"><span class="inline-flex items-center gap-2"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载...</span></td></tr>
              <tr v-else-if="errorMessage"><td :colspan="activeColumns.length" class="h-72 border-b border-slate-100 px-5 text-center"><div class="inline-flex flex-col items-center gap-3 text-sm text-red-700"><span>{{ errorMessage }}</span><button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 font-medium hover:bg-red-50" @click="loadRows"><RotateCcw class="h-4 w-4" />重试</button></div></td></tr>
              <tr v-else-if="!rows.length"><td :colspan="activeColumns.length" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400">{{ emptyMessage }}</td></tr>
              <tr v-for="(item, index) in rows" v-else :key="item.id" :data-help-item-id="item.id" class="help-list-row group cursor-pointer border-t border-gray-50 text-slate-600 transition-colors hover:bg-blue-50/40" :class="{ 'is-detail-open': String(activeItemId) === String(item.id) }" tabindex="0" role="button" :aria-label="`查看求助：${item.title}`" @click="handleRowClick($event, item)" @keydown.enter.prevent="openItem(item)" @keydown.space.prevent="openItem(item)">
                <td v-for="column in activeColumns" :key="column.key" :class="tableBodyCellClass(column)">
                  <template v-if="column.key === 'sequence'">{{ (page - 1) * PAGE_SIZE + index + 1 }}</template>
                  <template v-else-if="column.key === 'title'"><div class="break-words text-[13px] font-semibold leading-5 text-blue-700" :title="item.title">{{ item.title || "-" }}</div><div v-if="recycleMode && item.deletedAt" class="mt-1 text-xs text-red-500">删除于 {{ formatDateTime(item.deletedAt) }}</div></template>
                  <span v-else-if="column.key === 'category'" class="block truncate text-center text-[13px] font-medium text-slate-700" :title="item.categoryName || '-'">{{ item.categoryName || "-" }}</span>
                  <span v-else-if="column.key === 'workflow'" class="inline-flex h-6 max-w-full items-center truncate rounded-md border px-2 text-xs font-semibold" :class="workflowBadgeClass(item)" :title="item.workflowStateLabel">{{ item.workflowStateLabel }}</span>
                  <span v-else-if="column.key === 'requester'" class="block truncate text-[13px] font-medium text-slate-700" :title="item.requesterName">{{ item.requesterName || "-" }}</span>
                  <span v-else-if="column.key === 'helper'" class="block truncate text-[13px] font-medium text-slate-700" :title="item.helperName">{{ item.helperName || "-" }}</span>
                  <template v-else-if="column.key === 'expectedDate'">{{ item.expectedResolutionDate || "-" }}</template>
                  <template v-else-if="column.key === 'actions'"><div v-if="recycleMode" class="flex items-center justify-center gap-1"><button v-if="item.canRestore" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-blue-50 hover:text-blue-600" :disabled="Boolean(restoringId)" title="恢复" aria-label="恢复" @click.stop="restoreItem(item)"><LoaderCircle v-if="restoringId === String(item.id)" class="h-4 w-4 animate-spin" /><RotateCcw v-else class="h-4 w-4" /></button><button v-if="item.canPurge && canManageApp" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600" title="彻底删除" aria-label="彻底删除" @click.stop="requestPurge(item)"><Trash2 class="h-4 w-4" /></button></div><button v-else-if="item.canDelete" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600" title="移入回收站" aria-label="移入回收站" @click.stop="requestDelete(item)"><Trash2 class="h-4 w-4" /></button></template>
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
      <ConfirmDialog :open="Boolean(deleteTarget)" title="移入回收站？" :message="deleteTarget ? `“${deleteTarget.title}”将从正常求助列表移入回收站。` : ''" confirm-text="确认移入" :busy="deleting" :error="actionError" @cancel="deleteTarget = null" @confirm="confirmDelete" />
      <ConfirmDialog :open="Boolean(purgeTarget)" title="彻底删除这条求助？" :message="purgeTarget ? `“${purgeTarget.title}”删除后无法恢复。` : ''" confirm-text="彻底删除" :busy="purging" :error="actionError" @cancel="purgeTarget = null" @confirm="confirmPurge" />
    </section>
    <HelpCategoryManagerDrawer :open="categoryManagerOpen" :can-manage="canManageApp" @close="categoryManagerOpen = false" @changed="handleCategoriesChanged" />
  </div>
</template>
