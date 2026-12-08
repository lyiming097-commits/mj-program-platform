<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { FolderCog, LoaderCircle, Plus, RotateCcw, Trash2 } from "@lucide/vue";

import { apiDelete, apiGet, apiPost } from "@/api";
import ConfirmDialog from "@/components/reward/ConfirmDialog.vue";
import RewardCategoryManagerDrawer from "@/components/reward/RewardCategoryManagerDrawer.vue";
import RewardTableFilterMenu from "@/components/reward/RewardTableFilterMenu.vue";
import { WORKFLOW_STATES, formatDateTime, normalizeEmployee, statusTone } from "@/lib/reward";
import { loadRewardListPreferences, saveRewardListPreferences } from "@/lib/reward-list-preferences";

const props = defineProps({
  canManage: { type: Boolean, default: false },
  refreshKey: { type: Number, default: 0 },
  preferenceOwner: { type: String, default: "" },
});
const emit = defineEmits(["create", "open"]);

const PAGE_SIZE = 20;
const EMPLOYEE_FILTER_LIMIT = 20;
const EMPLOYEE_FILTER_SEARCH_DELAY_MS = 180;
const LIST_URL_KEYS = ["view", "q", "category", "recipient", "type", "urgency", "state", "handler", "updated", "page"];
const PRIMARY_TABS = [
  { id: "todo", label: "我的待办", countKey: "todoCount" },
  { id: "mine", label: "我发起的" },
  { id: "recipient", label: "奖励我的" },
  { id: "participating", label: "我参与的" },
  { id: "all", label: "全部申请", adminOnly: true },
];
const TABLE_COLUMNS = [
  { key: "sequence", label: "序号", width: 48 },
  { key: "title", label: "申请标题", width: 240 },
  { key: "category", label: "奖励分类", width: 130 },
  { key: "recipient", label: "奖励对象", width: 140 },
  { key: "description", label: "奖励内容", width: 240 },
  { key: "urgency", label: "紧迫程度", width: 100 },
  { key: "workflow", label: "流程状态", width: 140 },
  { key: "handler", label: "当前经办", width: 140 },
  { key: "updatedAt", label: "更新时间", width: 170 },
  { key: "actions", label: "操作", width: 72 },
];
const WORKFLOW_VALUES = new Set(WORKFLOW_STATES.map((item) => item.value));
const ACTIONABLE_WORKFLOW_VALUES = new Set([
  "approval", "material_revision", "execution", "confirmation",
]);
const URGENCY_VALUES = new Set(["normal", "urgent"]);

function defaultViewState() {
  return {
    page: 1,
    keyword: "",
    categoryId: "",
    recipientUserId: "",
    urgency: "",
    workflowState: "",
    handlerUserId: "",
    updatedDate: "",
  };
}

function normalizePage(value) {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : 1;
}

function normalizeViewState(value, tabId = "todo") {
  const source = value && typeof value === "object" && !Array.isArray(value) ? value : {};
  const workflowState = WORKFLOW_VALUES.has(String(source.workflowState || "")) ? String(source.workflowState) : "";
  const rawUpdatedDate = String(source.updatedDate || "").trim();
  const parsedUpdatedDate = /^\d{4}-\d{2}-\d{2}$/.test(rawUpdatedDate)
    ? new Date(`${rawUpdatedDate}T00:00:00Z`)
    : null;
  const updatedDate = parsedUpdatedDate
    && !Number.isNaN(parsedUpdatedDate.getTime())
    && parsedUpdatedDate.toISOString().slice(0, 10) === rawUpdatedDate
    ? rawUpdatedDate
    : "";
  return {
    page: normalizePage(source.page),
    keyword: String(source.keyword || "").slice(0, 200),
    categoryId: /^\d+$/.test(String(source.categoryId || "")) ? String(source.categoryId).slice(0, 64) : "",
    recipientUserId: String(source.recipientUserId || "").trim().slice(0, 64),
    urgency: URGENCY_VALUES.has(String(source.urgency || "")) ? String(source.urgency) : "",
    workflowState: tabId === "todo" && !ACTIONABLE_WORKFLOW_VALUES.has(workflowState) ? "" : workflowState,
    handlerUserId: String(source.handlerUserId || "").trim().slice(0, 64),
    updatedDate,
  };
}

const visiblePrimaryTabs = computed(() => PRIMARY_TABS.filter((tab) => !tab.adminOnly || props.canManage));
const allowedTabIds = computed(() => new Set(visiblePrimaryTabs.value.map((tab) => tab.id)));
const storedPreferences = loadRewardListPreferences(props.preferenceOwner);
const normalStates = reactive(Object.fromEntries(PRIMARY_TABS.map((tab) => [tab.id, normalizeViewState(storedPreferences?.views?.normal?.[tab.id], tab.id)])));
const recycleState = reactive(normalizeViewState(storedPreferences?.views?.recycle, "all"));
const activeTabId = ref(allowedTabIds.value.has(storedPreferences?.activeTabId) ? storedPreferences.activeTabId : "todo");
const recycleMode = ref(Boolean(storedPreferences?.recycleMode) && props.canManage);
const state = reactive(defaultViewState());
const summary = reactive({ todoCount: null, createdCount: 0, recipientCount: 0, participatingCount: 0, allCount: 0 });
const workflowCounts = reactive(Object.fromEntries(WORKFLOW_STATES.map((item) => [item.value, 0])));
const items = ref([]);
const categories = ref([]);
const employeeFilterSearch = reactive({
  recipient: { employees: [], loading: false, error: "", sequence: 0 },
  handler: { employees: [], loading: false, error: "", sequence: 0 },
});
const employeeLabels = reactive(new Map());
const total = ref(0);
const totalPages = ref(1);
const loading = ref(false);
const errorMessage = ref("");
const actionError = ref("");
const categoryManagerOpen = ref(false);
const deleteTarget = ref(null);
const purgeTarget = ref(null);
const deleting = ref(false);
const purging = ref(false);
const restoringId = ref("");
let requestSequence = 0;
let searchTimer = null;
let disposed = false;
const employeeFilterSearchTimers = { recipient: null, handler: null };
const employeeLabelRequests = new Map();

const tableMinWidth = computed(() => TABLE_COLUMNS.reduce((sum, column) => sum + column.width, 0));
const visibleWorkflowStates = computed(() => activeTabId.value === "todo"
  ? WORKFLOW_STATES.filter((item) => ACTIONABLE_WORKFLOW_VALUES.has(item.value))
  : WORKFLOW_STATES);
const categoryOptions = computed(() => categories.value.map((row) => ({ value: String(row.id), label: row.name })));
const recipientEmployeeOptions = computed(() => employeeFilterSearch.recipient.employees.map((employee) => ({
  value: employee.userId,
  label: employee.departmentName ? `${employee.name} · ${employee.departmentName}` : employee.name,
})));
const handlerEmployeeOptions = computed(() => employeeFilterSearch.handler.employees.map((employee) => ({
  value: employee.userId,
  label: employee.departmentName ? `${employee.name} · ${employee.departmentName}` : employee.name,
})));
const selectedRecipientOption = computed(() => selectedEmployeeOption(state.recipientUserId));
const selectedHandlerOption = computed(() => selectedEmployeeOption(state.handlerUserId));
const urgencyOptions = [
  { value: "normal", label: "一般" },
  { value: "urgent", label: "紧急" },
];
const workflowOptions = computed(() => visibleWorkflowStates.value.map((row) => ({ value: row.value, label: row.label })));
const hasFilters = computed(() => Boolean(
  state.keyword
  || state.categoryId
  || state.recipientUserId
  || state.urgency
  || state.workflowState
  || state.handlerUserId
  || state.updatedDate
));
const emptyMessage = computed(() => {
  if (recycleMode.value) return hasFilters.value ? "回收站中没有匹配的奖励申请" : "回收站暂无奖励申请";
  const labels = {
    todo: ["暂无我的待办", "没有匹配的我的待办"],
    mine: ["暂无我发起的奖励申请", "没有匹配的我发起的奖励申请"],
    recipient: ["暂无奖励给我的申请", "没有匹配的奖励给我的申请"],
    participating: ["暂无我参与的奖励申请", "没有匹配的我参与的奖励申请"],
    all: ["暂无奖励申请", "没有匹配的奖励申请"],
  };
  return (labels[activeTabId.value] || labels.todo)[hasFilters.value ? 1 : 0];
});
const visiblePages = computed(() => {
  if (totalPages.value <= 7) return Array.from({ length: totalPages.value }, (_, index) => index + 1);
  const candidates = [...new Set([1, totalPages.value, state.page - 1, state.page, state.page + 1])]
    .filter((value) => value >= 1 && value <= totalPages.value)
    .sort((left, right) => left - right);
  const result = [];
  candidates.forEach((value, index) => {
    if (index && value - candidates[index - 1] > 1) result.push(`ellipsis-${value}`);
    result.push(value);
  });
  return result;
});
const recycleButtonClass = computed(() => [
  "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-sm font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-60",
  recycleMode.value
    ? "border-red-300 bg-red-50 text-red-700 shadow-[0_0_0_3px_rgba(248,113,113,0.18),0_8px_22px_rgba(248,113,113,0.22)] ring-1 ring-red-200"
    : "border-slate-300 bg-white text-slate-700 shadow-sm hover:border-slate-400 hover:bg-slate-50",
]);

function saveCurrentViewState() {
  const target = recycleMode.value ? recycleState : normalStates[activeTabId.value];
  Object.assign(target, normalizeViewState(state, recycleMode.value ? "all" : activeTabId.value));
}

function persistPreferences() {
  saveCurrentViewState();
  saveRewardListPreferences(props.preferenceOwner, {
    activeTabId: activeTabId.value,
    recycleMode: recycleMode.value,
    views: {
      normal: Object.fromEntries(PRIMARY_TABS.map((tab) => [tab.id, { ...normalStates[tab.id] }])),
      recycle: { ...recycleState },
    },
  });
}

function restoreViewState(value, tabId) {
  Object.assign(state, normalizeViewState(value, tabId));
}

function urlHasExplicitState() {
  const query = new URLSearchParams(window.location.search);
  return LIST_URL_KEYS.some((key) => query.has(key));
}

function readUrl() {
  const query = new URLSearchParams(window.location.search);
  const requestedView = String(query.get("view") || "todo").toLowerCase();
  recycleMode.value = requestedView === "recycle" && props.canManage;
  if (!recycleMode.value) activeTabId.value = allowedTabIds.value.has(requestedView) ? requestedView : "todo";
  restoreViewState({
    page: query.get("page") || 1,
    keyword: query.get("q") || "",
    categoryId: query.get("category") || "",
    recipientUserId: query.get("recipient") || "",
    urgency: query.get("urgency") || "",
    workflowState: query.get("state") || "",
    handlerUserId: query.get("handler") || "",
    updatedDate: query.get("updated") || "",
  }, recycleMode.value ? "all" : activeTabId.value);
  saveCurrentViewState();
}

function writeUrl() {
  const url = new URL(window.location.href);
  LIST_URL_KEYS.forEach((key) => url.searchParams.delete(key));
  if (recycleMode.value) url.searchParams.set("view", "recycle");
  else if (activeTabId.value !== "todo") url.searchParams.set("view", activeTabId.value);
  if (state.keyword.trim()) url.searchParams.set("q", state.keyword.trim());
  if (state.categoryId) url.searchParams.set("category", state.categoryId);
  if (state.recipientUserId) url.searchParams.set("recipient", state.recipientUserId);
  if (state.urgency) url.searchParams.set("urgency", state.urgency);
  if (state.workflowState) url.searchParams.set("state", state.workflowState);
  if (state.handlerUserId) url.searchParams.set("handler", state.handlerUserId);
  if (state.updatedDate) url.searchParams.set("updated", state.updatedDate);
  if (state.page > 1) url.searchParams.set("page", String(state.page));
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}`);
}

async function loadSummary() {
  try {
    Object.assign(summary, await apiGet("/api/reward/task-summary"));
  } catch {
    Object.assign(summary, { todoCount: null, createdCount: 0, recipientCount: 0, participatingCount: 0, allCount: 0 });
  }
}

async function loadCategories() {
  try {
    const data = await apiGet("/api/reward/categories");
    categories.value = Array.isArray(data?.items) ? data.items : [];
    if (state.categoryId && !categories.value.some((row) => String(row.id) === state.categoryId)) {
      state.categoryId = "";
      state.page = 1;
      await loadItems({ clearResults: true });
    }
  } catch {
    categories.value = [];
  }
}

function rememberEmployees(rows) {
  rows.forEach((row) => {
    const employee = normalizeEmployee(row);
    if (!employee.userId || !employee.name) return;
    const label = employee.departmentName ? `${employee.name} · ${employee.departmentName}` : employee.name;
    employeeLabels.set(employee.userId, label);
  });
}

function rememberItemEmployees(rows) {
  rows.forEach((item) => rememberEmployees([
    item.creator,
    item.recipient,
    item.executor,
    ...(item.currentHandlers || []),
  ].filter(Boolean)));
}

function selectedEmployeeOption(userId) {
  const normalizedUserId = String(userId || "").trim();
  const label = employeeLabels.get(normalizedUserId);
  return normalizedUserId && label ? { value: normalizedUserId, label } : null;
}

async function requestEmployeeFilterSearch(kind, keyword, sequence) {
  const searchState = employeeFilterSearch[kind];
  if (!searchState) return;
  try {
    const data = await apiGet("/api/reward/directory/employees", {
      keyword,
      limit: EMPLOYEE_FILTER_LIMIT,
      offset: 0,
    });
    if (sequence !== searchState.sequence) return;
    const nextEmployees = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeEmployee)
      .filter((employee) => employee.userId)
      .slice(0, EMPLOYEE_FILTER_LIMIT);
    searchState.employees = nextEmployees;
    rememberEmployees(nextEmployees);
  } catch (error) {
    if (sequence !== searchState.sequence) return;
    searchState.employees = [];
    searchState.error = error instanceof Error ? error.message : "人员目录加载失败，请重新输入";
  } finally {
    if (sequence === searchState.sequence) searchState.loading = false;
  }
}

function queueEmployeeFilterSearch(kind, keyword = "", options = {}) {
  const searchState = employeeFilterSearch[kind];
  if (!searchState) return;
  window.clearTimeout(employeeFilterSearchTimers[kind]);
  employeeFilterSearchTimers[kind] = null;
  const normalizedKeyword = String(keyword || "").trim();
  const sequence = ++searchState.sequence;
  searchState.employees = [];
  searchState.loading = true;
  searchState.error = "";
  const run = () => {
    employeeFilterSearchTimers[kind] = null;
    requestEmployeeFilterSearch(kind, normalizedKeyword, sequence);
  };
  if (options?.immediate) run();
  else employeeFilterSearchTimers[kind] = window.setTimeout(run, EMPLOYEE_FILTER_SEARCH_DELAY_MS);
}

function queueRecipientEmployeeFilterSearch(keyword, options) {
  queueEmployeeFilterSearch("recipient", keyword, options);
}

function queueHandlerEmployeeFilterSearch(keyword, options) {
  queueEmployeeFilterSearch("handler", keyword, options);
}

async function resolveSelectedEmployeeLabel(userId) {
  const normalizedUserId = String(userId || "").trim();
  if (!normalizedUserId || employeeLabels.has(normalizedUserId) || employeeLabelRequests.has(normalizedUserId)) return;
  const request = apiGet("/api/reward/directory/employees", {
    keyword: normalizedUserId,
    limit: EMPLOYEE_FILTER_LIMIT,
    offset: 0,
  }).then((data) => {
    if (disposed) return;
    rememberEmployees((Array.isArray(data?.items) ? data.items : []).map(normalizeEmployee));
  }).catch(() => {}).finally(() => employeeLabelRequests.delete(normalizedUserId));
  employeeLabelRequests.set(normalizedUserId, request);
}

async function loadItems({ clearResults = false } = {}) {
  const sequence = ++requestSequence;
  loading.value = true;
  errorMessage.value = "";
  actionError.value = "";
  if (clearResults) items.value = [];
  writeUrl();
  persistPreferences();
  try {
    const data = await apiGet("/api/reward/applications", {
      scope: recycleMode.value ? "all" : activeTabId.value,
      onlyDeleted: recycleMode.value || undefined,
      keyword: state.keyword.trim() || undefined,
      categoryId: state.categoryId || undefined,
      recipientUserId: state.recipientUserId || undefined,
      urgency: state.urgency || undefined,
      workflowState: state.workflowState || undefined,
      handlerUserId: state.handlerUserId || undefined,
      updatedDate: state.updatedDate || undefined,
      page: state.page,
      pageSize: PAGE_SIZE,
    });
    if (sequence !== requestSequence) return;
    items.value = Array.isArray(data?.items) ? data.items : [];
    rememberItemEmployees(items.value);
    total.value = Math.max(0, Number(data?.total || 0));
    totalPages.value = Math.max(1, Number(data?.totalPages || 1));
    state.page = Math.max(1, Number(data?.page || 1));
    WORKFLOW_STATES.forEach((item) => {
      workflowCounts[item.value] = Math.max(0, Number(data?.workflowCounts?.[item.value] || 0));
    });
    writeUrl();
    persistPreferences();
  } catch (error) {
    if (sequence !== requestSequence) return;
    items.value = [];
    total.value = 0;
    totalPages.value = 1;
    WORKFLOW_STATES.forEach((item) => { workflowCounts[item.value] = 0; });
    errorMessage.value = error instanceof Error ? error.message : "奖励申请加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function selectPrimaryTab(tabId) {
  if (recycleMode.value || !allowedTabIds.value.has(tabId) || activeTabId.value === tabId) return;
  saveCurrentViewState();
  activeTabId.value = tabId;
  restoreViewState(normalStates[tabId], tabId);
  loadItems({ clearResults: true });
}

function toggleRecycle() {
  if (!props.canManage || loading.value) return;
  saveCurrentViewState();
  recycleMode.value = !recycleMode.value;
  restoreViewState(recycleMode.value ? recycleState : normalStates[activeTabId.value], recycleMode.value ? "all" : activeTabId.value);
  loadItems({ clearResults: true });
}

function applyFilter() {
  state.page = 1;
  loadItems({ clearResults: true });
}

function scheduleSearch() {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(applyFilter, 260);
}

function selectWorkflowState(workflowState) {
  state.workflowState = state.workflowState === workflowState ? "" : workflowState;
  applyFilter();
}

function resetFilters() {
  window.clearTimeout(searchTimer);
  Object.assign(state, { ...defaultViewState(), page: 1 });
  loadItems({ clearResults: true });
}

function goToPage(nextPage) {
  const next = Math.min(totalPages.value, Math.max(1, Number(nextPage || 1)));
  if (next === state.page || loading.value) return;
  state.page = next;
  loadItems();
}

function currentHandler(item) {
  return (item.currentHandlers || []).map((row) => row?.name).filter(Boolean).join("、") || "-";
}

function workflowBadgeClass(item) {
  const tone = statusTone(item.workflowState);
  if (tone === "danger") return "border-red-100 bg-red-50 text-red-600";
  if (tone === "success") return "border-emerald-100 bg-emerald-50 text-emerald-700";
  if (tone === "warning") return "border-amber-100 bg-amber-50 text-amber-700";
  return "border-blue-100 bg-blue-50 text-blue-700";
}

function workflowButtonClass(value) {
  if (state.workflowState !== value) return "border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900";
  if (value === "rejected") return "border-red-600 bg-red-600 text-white shadow-sm";
  if (value === "material_revision") return "border-amber-500 bg-amber-500 text-white shadow-sm";
  if (value === "completed") return "border-emerald-600 bg-emerald-600 text-white shadow-sm";
  return "border-blue-600 bg-blue-600 text-white shadow-sm";
}

function tableHeaderCellClass(column, filterRow = false) {
  const background = filterRow ? "bg-white" : "bg-gray-50";
  if (column.key === "sequence") return `sticky left-0 z-40 border-b border-r border-gray-100 ${background} px-1 ${filterRow ? "py-1" : "py-1.5"} text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]`;
  if (column.key === "title") return `sticky left-[48px] z-40 border-b border-r border-gray-100 ${background} px-2.5 ${filterRow ? "py-1" : "py-1.5"} font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]`;
  return `${column.key === "actions" ? "border-b" : "border-b border-r"} border-gray-100 ${background} ${column.key === "actions" ? "px-2" : "px-2.5"} ${filterRow ? "py-1" : "py-1.5"} font-semibold`;
}

function tableBodyCellClass(column) {
  if (column.key === "sequence") return "sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40";
  if (column.key === "title") return "sticky left-[48px] z-20 border-r border-gray-50 bg-white px-3 py-2 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40";
  if (["urgency", "workflow", "actions"].includes(column.key)) return "px-2.5 py-2 text-center";
  if (column.key === "updatedAt") return "whitespace-nowrap px-2.5 py-2 font-mono text-[12px] text-slate-600";
  return "px-2.5 py-2";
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
  const container = event.currentTarget.closest(".reward-list-scroll");
  if (container?.dataset.dragged === "true") {
    container.dataset.dragged = "false";
    return;
  }
  openItem(item);
}

async function confirmDelete() {
  if (!deleteTarget.value?.id || deleting.value) return;
  deleting.value = true;
  actionError.value = "";
  try {
    await apiDelete(`/api/reward/applications/${deleteTarget.value.id}`);
    deleteTarget.value = null;
    await Promise.all([loadItems(), loadSummary()]);
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "删除失败";
  } finally {
    deleting.value = false;
  }
}

async function restoreItem(item) {
  if (!item?.id || restoringId.value) return;
  restoringId.value = String(item.id);
  actionError.value = "";
  try {
    await apiPost(`/api/reward/applications/${item.id}/restore`);
    await Promise.all([loadItems(), loadSummary()]);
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
    await apiDelete(`/api/reward/applications/${purgeTarget.value.id}/purge`);
    purgeTarget.value = null;
    await Promise.all([loadItems(), loadSummary()]);
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "彻底删除失败";
  } finally {
    purging.value = false;
  }
}

function handlePopState() {
  readUrl();
  loadItems({ clearResults: true });
}

watch(() => props.refreshKey, (next, previous) => {
  if (next !== previous) Promise.all([loadItems(), loadSummary()]);
});
watch(() => [state.recipientUserId, state.handlerUserId], ([recipientUserId, handlerUserId]) => {
  resolveSelectedEmployeeLabel(recipientUserId);
  resolveSelectedEmployeeLabel(handlerUserId);
}, { immediate: true });

onMounted(() => {
  if (urlHasExplicitState()) readUrl();
  else restoreViewState(recycleMode.value ? recycleState : normalStates[activeTabId.value], recycleMode.value ? "all" : activeTabId.value);
  Promise.all([loadItems(), loadSummary(), loadCategories()]);
  window.addEventListener("popstate", handlePopState);
});
onBeforeUnmount(() => {
  disposed = true;
  saveCurrentViewState();
  requestSequence += 1;
  window.clearTimeout(searchTimer);
  Object.keys(employeeFilterSearchTimers).forEach((kind) => {
    window.clearTimeout(employeeFilterSearchTimers[kind]);
    employeeFilterSearch[kind].sequence += 1;
  });
  employeeLabelRequests.clear();
  window.removeEventListener("popstate", handlePopState);
});
</script>

<template>
  <div class="reward-list flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" data-reward-list-variant="scaffold">
    <div class="shrink-0 border-b border-slate-200 bg-white">
      <div class="flex gap-2 overflow-x-auto px-3 py-2 sm:px-4">
        <div class="flex shrink-0 gap-2" role="tablist" aria-label="奖励申请范围">
          <button v-for="tab in visiblePrimaryTabs" :id="`reward-tab-${tab.id}`" :key="tab.id" type="button" role="tab" aria-controls="reward-list-panel" class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md px-3 text-sm font-medium transition-colors" :class="!recycleMode && activeTabId === tab.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200 disabled:opacity-50'" :aria-selected="!recycleMode && activeTabId === tab.id" :tabindex="!recycleMode && activeTabId === tab.id ? 0 : -1" :disabled="recycleMode" @click="selectPrimaryTab(tab.id)">
            <span>{{ tab.label }}</span>
            <span v-if="tab.countKey" class="inline-flex min-w-5 items-center justify-center rounded px-1.5 py-0.5 text-xs font-semibold tabular-nums" :class="!recycleMode && activeTabId === tab.id ? 'bg-white/20 text-white' : 'bg-white text-slate-500'" :aria-label="summary[tab.countKey] === null ? '数量暂不可用' : `${summary[tab.countKey]} 条`">{{ summary[tab.countKey] === null ? "--" : summary[tab.countKey] }}</span>
          </button>
        </div>
        <button type="button" class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-600 shadow-sm transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700" @click="categoryManagerOpen = true"><FolderCog class="h-4 w-4" />分类管理</button>
      </div>
      <div v-if="!recycleMode" class="flex gap-1.5 overflow-x-auto border-t border-slate-100 px-3 py-2 [scrollbar-width:none] sm:px-4" role="group" aria-label="流程状态筛选">
        <button v-for="item in visibleWorkflowStates" :key="item.value" type="button" class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md border px-3 text-sm font-medium transition-colors" :class="workflowButtonClass(item.value)" :aria-pressed="state.workflowState === item.value" @click="selectWorkflowState(item.value)"><span>{{ item.label }}</span><span class="inline-flex min-w-5 items-center justify-center rounded px-1.5 py-0.5 text-xs font-semibold tabular-nums" :class="state.workflowState === item.value ? 'bg-white/20 text-white' : 'bg-slate-100 text-slate-500'">{{ workflowCounts[item.value] || 0 }}</span></button>
      </div>
    </div>

    <section id="reward-list-panel" class="min-h-0 flex-1 overflow-hidden p-3 sm:p-4" role="tabpanel" :aria-labelledby="`reward-tab-${activeTabId}`">
      <section class="reward-list-shell flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div class="reward-list-toolbar flex shrink-0 items-center justify-between gap-3 overflow-x-auto border-b border-slate-200 px-3 py-2 [scrollbar-width:none]">
          <div class="flex min-w-0 items-center gap-2"><span v-if="recycleMode" class="rounded-md border border-red-100 bg-red-50 px-2 py-0.5 text-xs font-semibold text-red-600">回收站</span></div>
          <div class="flex shrink-0 items-center gap-2">
            <button v-if="canManage" type="button" :class="recycleButtonClass" :disabled="loading || deleting || purging || Boolean(restoringId)" data-ai-action="reward.recycle.toggle" @click="toggleRecycle"><Trash2 class="h-4 w-4" />{{ recycleMode ? "回收站已选中" : "回收站" }}</button>
            <button v-if="hasFilters" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" data-ai-action="reward.list.reset-filters" @click="resetFilters"><RotateCcw class="h-4 w-4" />重置</button>
            <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="loading || recycleMode" data-ai-action="reward.material.create" @click="emit('create')"><Plus class="h-4 w-4" />申请奖励</button>
          </div>
        </div>
        <div v-if="actionError" class="shrink-0 border-b border-red-100 bg-red-50 px-3 py-2 text-center text-xs font-medium text-red-700" role="alert">{{ actionError }}</div>

        <div class="reward-list-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing [scrollbar-width:none]" @mousedown="startTableDrag" @mousemove="moveTableDrag" @mouseup="endTableDrag" @mouseleave="endTableDrag">
          <table class="reward-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" :style="{ minWidth: `${tableMinWidth}px` }">
            <caption class="sr-only">{{ recycleMode ? "奖励申请回收站" : "奖励申请列表" }}，共 {{ total }} 条</caption>
            <colgroup><col v-for="column in TABLE_COLUMNS" :key="column.key" :style="{ width: `${column.width}px` }" /></colgroup>
            <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
              <tr class="bg-gray-50 text-center text-xs text-gray-500"><th v-for="column in TABLE_COLUMNS" :key="column.key" scope="col" class="whitespace-nowrap" :class="tableHeaderCellClass(column)">{{ column.label }}</th></tr>
              <tr class="bg-white text-center text-xs text-gray-500">
                <th v-for="column in TABLE_COLUMNS" :key="column.key" :class="tableHeaderCellClass(column, true)">
                  <input v-if="column.key === 'title'" v-model="state.keyword" type="search" maxlength="200" class="reward-list-text-filter h-[30px] w-full rounded-lg border bg-white px-2 text-xs font-medium text-slate-700 outline-none transition-all placeholder:text-slate-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder=" " aria-label="搜索申请标题、奖励内容、申请说明或人员" data-ai-action="reward.list.search" @input="scheduleSearch" @keydown.enter.prevent="applyFilter" />
                  <RewardTableFilterMenu v-else-if="column.key === 'category'" v-model="state.categoryId" :options="categoryOptions" searchable search-placeholder="搜索分类" menu-width-class="w-[180px]" aria-label="奖励分类筛选" @change="applyFilter" />
                  <RewardTableFilterMenu v-else-if="column.key === 'recipient'" v-model="state.recipientUserId" :options="recipientEmployeeOptions" :selected-option="selectedRecipientOption" searchable remote-search :loading="employeeFilterSearch.recipient.loading" :error-text="employeeFilterSearch.recipient.error" placeholder="" search-placeholder="搜索奖励对象" menu-width-class="w-[190px]" aria-label="奖励对象筛选" data-ai-filter="reward.recipient" @search="queueRecipientEmployeeFilterSearch" @change="applyFilter" />
                  <RewardTableFilterMenu v-else-if="column.key === 'urgency'" v-model="state.urgency" :options="urgencyOptions" button-trigger menu-width-class="w-[140px]" aria-label="紧迫程度筛选" @change="applyFilter" />
                  <RewardTableFilterMenu v-else-if="column.key === 'workflow'" v-model="state.workflowState" :options="workflowOptions" button-trigger menu-width-class="w-[180px]" aria-label="流程状态筛选" @change="applyFilter" />
                  <RewardTableFilterMenu v-else-if="column.key === 'handler'" v-model="state.handlerUserId" :options="handlerEmployeeOptions" :selected-option="selectedHandlerOption" searchable remote-search :loading="employeeFilterSearch.handler.loading" :error-text="employeeFilterSearch.handler.error" placeholder="" search-placeholder="搜索当前经办" menu-width-class="w-[190px]" aria-label="当前经办筛选" data-ai-filter="reward.handler" @search="queueHandlerEmployeeFilterSearch" @change="applyFilter" />
                  <input v-else-if="column.key === 'updatedAt'" v-model="state.updatedDate" type="date" class="reward-list-text-filter reward-list-date-filter h-[30px] w-full min-w-0 rounded-lg border bg-white px-1.5 text-xs font-medium text-slate-700 outline-none transition-all focus:border-blue-300 focus:ring-2 focus:ring-blue-100" :class="{ 'is-active': state.updatedDate }" aria-label="更新时间筛选" data-ai-filter="reward.updated-date" @change="applyFilter" />
                  <span v-else class="block h-[30px]" aria-hidden="true" />
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading"><td :colspan="TABLE_COLUMNS.length" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400"><span class="inline-flex items-center gap-2" role="status"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载奖励申请...</span></td></tr>
              <tr v-else-if="errorMessage"><td :colspan="TABLE_COLUMNS.length" class="h-72 border-b border-red-100 bg-red-50/30 px-6 text-center text-sm text-red-600" role="alert">{{ errorMessage }}<button type="button" class="ml-3 font-semibold underline" @click="loadItems({ clearResults: true })">重试</button></td></tr>
              <tr v-else-if="!items.length"><td :colspan="TABLE_COLUMNS.length" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400">{{ emptyMessage }}</td></tr>
              <tr v-for="(item, index) in items" v-else :key="item.id" :data-reward-application-id="item.id" class="reward-list-row group cursor-pointer border-t border-gray-50 text-slate-600 transition-colors hover:bg-blue-50/40" tabindex="0" role="button" :aria-label="`查看奖励申请：${item.title}`" @click="handleRowClick($event, item)" @keydown.enter.prevent="openItem(item)" @keydown.space.prevent="openItem(item)">
                <td v-for="column in TABLE_COLUMNS" :key="column.key" :class="tableBodyCellClass(column)">
                  <template v-if="column.key === 'sequence'">{{ (state.page - 1) * PAGE_SIZE + index + 1 }}</template>
                  <template v-else-if="column.key === 'title'"><span class="block truncate text-[13px] font-semibold text-slate-800 group-hover:text-blue-700" :title="item.title">{{ item.title }}</span><span class="mt-0.5 block truncate text-[11px] text-slate-400">RW-{{ String(item.id).padStart(6, "0") }} · {{ item.creator?.name || "-" }}</span></template>
                  <span v-else-if="column.key === 'category'" class="block truncate text-[13px]" :title="item.category?.name || '未分类'">{{ item.category?.name || "未分类" }}</span>
                  <span v-else-if="column.key === 'recipient'" class="block truncate text-[13px] font-medium text-slate-700" :title="item.recipient?.name">{{ item.recipient?.name || "-" }}</span>
                  <span v-else-if="column.key === 'description'" class="block truncate text-[13px] text-slate-600" :title="item.rewardContentText || '未填写'">{{ item.rewardContentText || "未填写" }}</span>
                  <span v-else-if="column.key === 'urgency'" class="inline-flex h-6 items-center rounded-md border px-2 text-xs font-semibold" :class="item.urgency === 'urgent' ? 'border-red-100 bg-red-50 text-red-600' : 'border-slate-200 bg-slate-50 text-slate-600'">{{ item.urgencyLabel }}</span>
                  <template v-else-if="column.key === 'workflow'"><span class="inline-flex h-6 max-w-full items-center truncate rounded-md border px-2 text-xs font-semibold" :class="workflowBadgeClass(item)" :title="item.workflowStateLabel">{{ item.workflowStateLabel }}</span><span class="mt-0.5 block text-[11px] text-slate-400">审批 {{ item.approvalRound }} · 执行 {{ item.executionRound }}</span></template>
                  <span v-else-if="column.key === 'handler'" class="block truncate text-[13px] font-medium text-slate-700" :title="currentHandler(item)">{{ currentHandler(item) }}</span>
                  <template v-else-if="column.key === 'updatedAt'">{{ formatDateTime(item.updatedAt) }}</template>
                  <template v-else-if="column.key === 'actions'">
                    <div v-if="recycleMode" class="flex items-center justify-center gap-1">
                      <button v-if="item.canRestore" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-blue-50 hover:text-blue-600" :disabled="Boolean(restoringId)" title="恢复" :aria-label="`恢复奖励申请：${item.title}`" @click.stop="restoreItem(item)"><LoaderCircle v-if="restoringId === String(item.id)" class="h-4 w-4 animate-spin" /><RotateCcw v-else class="h-4 w-4" /></button>
                      <button v-if="item.canPurge && canManage" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600" title="彻底删除" :aria-label="`彻底删除奖励申请：${item.title}`" @click.stop="purgeTarget = item"><Trash2 class="h-4 w-4" /></button>
                    </div>
                    <button v-else-if="item.canDelete" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600" title="移入回收站" :aria-label="`将奖励申请移入回收站：${item.title}`" @click.stop="deleteTarget = item"><Trash2 class="h-4 w-4" /></button>
                  </template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <footer v-if="!errorMessage" class="relative flex shrink-0 items-center justify-center rounded-b-lg border-t border-gray-100 bg-white px-4 py-2">
          <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">{{ recycleMode ? "回收站" : "共" }} <span class="font-medium text-gray-700">{{ total }}</span> 条 · 每页 {{ PAGE_SIZE }} 条</div>
          <nav class="flex items-center gap-1 rounded-md border border-slate-100 bg-slate-50 p-0.5" aria-label="奖励申请分页">
            <button type="button" class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="state.page <= 1 || loading" @click="goToPage(state.page - 1)">上一页</button>
            <template v-for="entry in visiblePages" :key="entry"><span v-if="String(entry).startsWith('ellipsis-')" class="px-1.5 py-1 text-xs text-slate-400">...</span><button v-else type="button" class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="entry === state.page ? 'bg-white text-blue-600 shadow-sm ring-1 ring-slate-200/50' : 'text-slate-600 hover:bg-white hover:text-blue-600'" :aria-current="entry === state.page ? 'page' : undefined" :disabled="loading" @click="goToPage(entry)">{{ entry }}</button></template>
            <button type="button" class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="state.page >= totalPages || loading" @click="goToPage(state.page + 1)">下一页</button>
          </nav>
        </footer>
      </section>
      <ConfirmDialog :open="Boolean(deleteTarget)" title="移入回收站？" :message="deleteTarget ? `“${deleteTarget.title}”将从正常奖励申请列表移入回收站。` : ''" confirm-text="确认移入" :busy="deleting" :error="actionError" @cancel="deleteTarget = null" @confirm="confirmDelete" />
      <ConfirmDialog :open="Boolean(purgeTarget)" title="彻底删除这条奖励申请？" :message="purgeTarget ? `“${purgeTarget.title}”删除后无法恢复。` : ''" confirm-text="彻底删除" :busy="purging" :error="actionError" @cancel="purgeTarget = null" @confirm="confirmPurge" />
    </section>
    <RewardCategoryManagerDrawer :open="categoryManagerOpen" :can-manage="canManage" @close="categoryManagerOpen = false" @changed="loadCategories" />
  </div>
</template>
