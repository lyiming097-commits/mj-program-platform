<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  LoaderCircle,
  Plus,
  RotateCcw,
  Trash2,
} from "@lucide/vue";

import { apiDelete, apiGet, apiPatch, apiPost } from "@/api";
import ExampleDateCascadeFilter from "@/components/examples/ExampleDateCascadeFilter.vue";
import ExampleDetailDrawer from "@/components/examples/ExampleDetailDrawer.vue";
import ExampleHistoryDrawer from "@/components/examples/ExampleHistoryDrawer.vue";
import TableFilterMenu from "@/components/examples/TableFilterMenu.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useModalFocus } from "@/composables/useModalFocus";

const props = defineProps({ suspended: { type: Boolean, default: false } });
const emit = defineEmits(["dirty-change", "busy-change"]);
const deleteDialog = ref(null);

const PAGE_SIZE = 20;
const NEW_ROW_ID = "__starter_new_example__";
const DEFAULT_DATE_YEAR = String(new Date().getFullYear());
const DEFAULT_SINGLE_CHOICES = ["启用", "停用", "草稿"];
const DEFAULT_MULTI_CHOICES = ["重点", "待跟进", "普通", "进行中", "已完成"];
const DEFAULT_SEARCHABLE_CHOICES = ["全国", "华东区域", "华南区域", "华北区域", "西南区域"];

const rows = ref([]);
const loading = ref(true);
const errorMessage = ref("");
const operationError = ref("");
const page = ref(1);
const total = ref(0);
const totalPages = ref(1);
const selectedRow = ref(null);
const selectedRowNumber = ref(0);
const recycleMode = ref(false);
const editingRowId = ref(null);
const savingRowId = ref(null);
const deletingRowId = ref(null);
const restoringRowId = ref(null);
const deleteTarget = ref(null);
const historyOpen = ref(false);
const historyLoading = ref(false);
const historyError = ref("");
const historyItems = ref([]);
const historyTarget = ref(null);
const editDiscardConfirmOpen = ref(false);
const editDiscardAction = ref("");
const editDraft = reactive({
  searchableChoice: "",
  singleChoice: "",
  searchText: "",
  dateField: "",
  multiChoices: [],
});
const fieldErrors = reactive({
  searchableChoice: "",
  singleChoice: "",
  searchText: "",
  dateField: "",
  multiChoices: "",
});
const filterOptions = reactive({
  searchableChoices: [],
  singleChoices: [],
  multiChoices: [],
  dateYears: [],
});
const filters = reactive({
  searchableChoice: "",
  singleChoice: "",
  searchText: "",
  multiChoices: [],
  dateYear: DEFAULT_DATE_YEAR,
  dateMonth: "",
  dateDay: "",
});

let requestSequence = 0;
let searchTimer = null;

const hasFilters = computed(() => Boolean(
  filters.searchableChoice
  || filters.singleChoice
  || filters.searchText.trim()
  || filters.multiChoices.length
  || filters.dateYear !== DEFAULT_DATE_YEAR
  || filters.dateMonth
  || filters.dateDay
));
const isEditing = computed(() => Boolean(editingRowId.value));
const busy = computed(() => Boolean(savingRowId.value || deletingRowId.value || restoringRowId.value));
watch(isEditing, (value) => emit("dirty-change", value));
watch(busy, (value) => emit("busy-change", value));
useModalFocus(computed(() => Boolean(deleteTarget.value)), deleteDialog, { onEscape: closeDeleteConfirm });

defineExpose({ discard: () => { cancelEdit(); selectedRow.value = null; } });
const isCreating = computed(() => editingRowId.value === NEW_ROW_ID);
const recycleButtonClass = computed(() => [
  "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-sm font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-60",
  recycleMode.value
    ? "border-red-300 bg-red-50 text-red-700 shadow-[0_0_0_3px_rgba(248,113,113,0.18),0_8px_22px_rgba(248,113,113,0.22)] ring-1 ring-red-200"
    : "border-slate-300 bg-white text-slate-700 shadow-sm hover:border-slate-400 hover:bg-slate-50",
]);
const editableSearchableChoices = computed(() => uniqueOptions([
  ...DEFAULT_SEARCHABLE_CHOICES,
  ...filterOptions.searchableChoices,
  editDraft.searchableChoice,
]));
const editableSingleChoices = computed(() => uniqueOptions([
  ...DEFAULT_SINGLE_CHOICES,
  ...filterOptions.singleChoices,
  editDraft.singleChoice,
]));
const editableMultiChoices = computed(() => uniqueOptions([
  ...DEFAULT_MULTI_CHOICES,
  ...filterOptions.multiChoices,
  ...editDraft.multiChoices,
]));
const dateFilterValue = computed(() => ({
  year: filters.dateYear,
  month: filters.dateMonth,
  day: filters.dateDay,
}));
const visiblePages = computed(() => {
  if (totalPages.value <= 7) {
    return Array.from({ length: totalPages.value }, (_, index) => index + 1);
  }
  const candidates = new Set([
    1,
    totalPages.value,
    page.value - 1,
    page.value,
    page.value + 1,
  ]);
  const sorted = [...candidates]
    .filter((value) => value >= 1 && value <= totalPages.value)
    .sort((left, right) => left - right);
  const result = [];
  sorted.forEach((value, index) => {
    if (index && value - sorted[index - 1] > 1) result.push(`ellipsis-${value}`);
    result.push(value);
  });
  return result;
});

function normalizedStrings(value) {
  return [...new Set((Array.isArray(value) ? value : [])
    .map((item) => String(item || "").trim())
    .filter(Boolean))];
}

function uniqueOptions(values) {
  return [...new Set(values.map((item) => String(item || "").trim()).filter(Boolean))];
}

function normalizeRow(item) {
  return {
    id: item?.id,
    searchableChoice: String(item?.searchableChoice || ""),
    singleChoice: String(item?.singleChoice || ""),
    searchText: String(item?.searchText || ""),
    dateField: String(item?.dateField || ""),
    multiChoices: normalizedStrings(item?.multiChoices),
    deleted: Boolean(item?.deleted),
    deletedBy: String(item?.deletedBy || ""),
    deletedAt: String(item?.deletedAt || ""),
    createdAt: String(item?.createdAt || ""),
    updatedAt: String(item?.updatedAt || ""),
  };
}

async function loadRows() {
  window.clearTimeout(searchTimer);
  searchTimer = null;
  const sequence = ++requestSequence;
  loading.value = true;
  errorMessage.value = "";
  try {
    const data = await apiGet("/api/prototype-management/examples/table", {
      page: page.value,
      pageSize: PAGE_SIZE,
      searchableChoice: filters.searchableChoice,
      singleChoice: filters.singleChoice,
      searchText: filters.searchText.trim(),
      multiChoices: filters.multiChoices.join(","),
      dateYear: filters.dateYear,
      dateMonth: filters.dateMonth,
      dateDay: filters.dateDay,
      deleted: recycleMode.value ? "1" : "0",
    });
    if (sequence !== requestSequence) return;
    rows.value = (Array.isArray(data?.items) ? data.items : []).map(normalizeRow);
    page.value = Math.max(1, Number(data?.page || 1));
    total.value = Math.max(0, Number(data?.total || 0));
    totalPages.value = Math.max(1, Number(data?.totalPages || 1));
    const options = data?.filterOptions || {};
    filterOptions.searchableChoices = normalizedStrings(options.searchableChoices);
    filterOptions.singleChoices = normalizedStrings(options.singleChoices);
    filterOptions.multiChoices = normalizedStrings(options.multiChoices);
    filterOptions.dateYears = normalizedStrings(options.dateYears);
  } catch (error) {
    if (sequence !== requestSequence) return;
    rows.value = [];
    page.value = 1;
    total.value = 0;
    totalPages.value = 1;
    errorMessage.value = error instanceof Error ? error.message : "示例数据加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function applyFilter() {
  if (isEditing.value) return;
  window.clearTimeout(searchTimer);
  page.value = 1;
  loadRows();
}

function scheduleTextFilter() {
  if (isEditing.value) return;
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(applyFilter, 260);
}

function resetFilters() {
  if (isEditing.value) return;
  filters.searchableChoice = "";
  filters.singleChoice = "";
  filters.searchText = "";
  filters.multiChoices = [];
  filters.dateYear = DEFAULT_DATE_YEAR;
  filters.dateMonth = "";
  filters.dateDay = "";
  page.value = 1;
  loadRows();
}

function setDateFilter(value = {}) {
  if (isEditing.value) return;
  filters.dateYear = String(value.year || "").trim();
  filters.dateMonth = String(value.month || "").trim();
  filters.dateDay = String(value.day || "").trim();
  applyFilter();
}

function goToPage(nextPage) {
  if (isEditing.value) return;
  const normalized = Math.min(totalPages.value, Math.max(1, Number(nextPage || 1)));
  if (normalized === page.value) return;
  page.value = normalized;
  loadRows();
}

function openRowDetail(row, index) {
  selectedRow.value = row;
  selectedRowNumber.value = (page.value - 1) * PAGE_SIZE + index + 1;
}

function closeRowDetail() {
  if (isEditing.value) {
    requestDiscardEdit("close");
    return;
  }
  selectedRow.value = null;
  selectedRowNumber.value = 0;
}

function isEditingRow(row) {
  return editingRowId.value === row?.id;
}

function startCreate() {
  if (isEditing.value || loading.value || recycleMode.value) return;
  operationError.value = "";
  resetFieldErrors();
  const draftRow = {
    id: NEW_ROW_ID,
    isNew: true,
    searchableChoice: "",
    singleChoice: "",
    searchText: "",
    dateField: "",
    multiChoices: [],
    deleted: false,
    deletedBy: "",
    deletedAt: "",
    createdAt: "",
    updatedAt: "",
  };
  selectedRow.value = draftRow;
  selectedRowNumber.value = 0;
  editingRowId.value = NEW_ROW_ID;
  editDraft.searchableChoice = draftRow.searchableChoice;
  editDraft.singleChoice = draftRow.singleChoice;
  editDraft.searchText = draftRow.searchText;
  editDraft.dateField = draftRow.dateField;
  editDraft.multiChoices = [...draftRow.multiChoices];
}

function startEdit(row) {
  if (recycleMode.value || !row?.id || savingRowId.value || deletingRowId.value) return;
  operationError.value = "";
  resetFieldErrors();
  editingRowId.value = row.id;
  editDraft.searchableChoice = row.searchableChoice;
  editDraft.singleChoice = row.singleChoice;
  editDraft.searchText = row.searchText;
  editDraft.dateField = row.dateField;
  editDraft.multiChoices = [...row.multiChoices];
}

function cancelEdit() {
  editingRowId.value = null;
  editDraft.searchableChoice = "";
  editDraft.singleChoice = "";
  editDraft.searchText = "";
  editDraft.dateField = "";
  editDraft.multiChoices = [];
  resetFieldErrors();
  operationError.value = "";
  editDiscardConfirmOpen.value = false;
  editDiscardAction.value = "";
}

function requestDiscardEdit(action = "cancel") {
  if (!isEditing.value || savingRowId.value) return;
  editDiscardAction.value = action;
  editDiscardConfirmOpen.value = true;
}

function continueEditing() {
  editDiscardConfirmOpen.value = false;
  editDiscardAction.value = "";
}

function discardEditAndContinue() {
  const action = editDiscardAction.value;
  cancelEdit();
  if (action === "close") {
    selectedRow.value = null;
    selectedRowNumber.value = 0;
  }
}

function setEditDraft({ key, value }) {
  if (Object.hasOwn(fieldErrors, key)) fieldErrors[key] = "";
  if (operationError.value === "请填写全部必填字段") operationError.value = "";
  if (key === "multiChoices") {
    editDraft.multiChoices = normalizedStrings(value);
    return;
  }
  if (!["searchableChoice", "singleChoice", "searchText", "dateField"].includes(key)) return;
  editDraft[key] = String(value || "");
}

function resetFieldErrors() {
  Object.keys(fieldErrors).forEach((key) => {
    fieldErrors[key] = "";
  });
}

function validateEditDraft() {
  const requiredFields = {
    searchableChoice: ["搜索单选框", String(editDraft.searchableChoice || "").trim()],
    singleChoice: ["单选框", String(editDraft.singleChoice || "").trim()],
    searchText: ["搜索框", String(editDraft.searchText || "").trim()],
    multiChoices: ["多选框", normalizedStrings(editDraft.multiChoices)],
    dateField: ["日期字段", String(editDraft.dateField || "").trim()],
  };
  let valid = true;
  Object.entries(requiredFields).forEach(([key, [label, value]]) => {
    const empty = Array.isArray(value) ? value.length === 0 : !value;
    fieldErrors[key] = empty ? `${label}不能为空` : "";
    if (empty) valid = false;
  });
  return valid;
}

function replaceRow(item) {
  const normalized = normalizeRow(item);
  rows.value = rows.value.map((row) => (row.id === normalized.id ? normalized : row));
  if (selectedRow.value?.id === normalized.id) selectedRow.value = normalized;
  return normalized;
}

async function saveEdit(row) {
  if (!isEditingRow(row) || savingRowId.value) return;
  operationError.value = "";
  if (!validateEditDraft()) {
    operationError.value = "请填写全部必填字段";
    return;
  }
  savingRowId.value = row.id;
  try {
    const payload = {
      searchableChoice: editDraft.searchableChoice,
      singleChoice: editDraft.singleChoice,
      searchText: editDraft.searchText,
      dateField: editDraft.dateField,
      multiChoices: editDraft.multiChoices,
    };
    const data = row?.isNew
      ? await apiPost("/api/prototype-management/examples/table", payload)
      : await apiPatch(`/api/prototype-management/examples/table/${row.id}`, payload);
    if (data?.item) {
      const normalized = normalizeRow(data.item);
      if (row?.isNew) selectedRow.value = normalized;
      else selectedRow.value = replaceRow(data.item);
    }
    cancelEdit();
    await loadRows();
  } catch (error) {
    operationError.value = error instanceof Error ? error.message : (row?.isNew ? "示例记录新增失败" : "示例记录保存失败");
  } finally {
    savingRowId.value = null;
  }
}

function requestDelete(row) {
  if (recycleMode.value || isEditing.value || !row?.id || deletingRowId.value) return;
  operationError.value = "";
  deleteTarget.value = row;
}

function closeDeleteConfirm() {
  if (deletingRowId.value) return;
  deleteTarget.value = null;
}

async function confirmDelete() {
  const target = deleteTarget.value;
  if (!target?.id || deletingRowId.value) return;
  deletingRowId.value = target.id;
  operationError.value = "";
  try {
    await apiDelete(`/api/prototype-management/examples/table/${target.id}`);
    if (selectedRow.value?.id === target.id) closeRowDetail();
    deleteTarget.value = null;
    await loadRows();
  } catch (error) {
    operationError.value = error instanceof Error ? error.message : "示例记录删除失败";
  } finally {
    deletingRowId.value = null;
  }
}

async function restoreRow(row) {
  if (!recycleMode.value || !row?.id || restoringRowId.value) return;
  restoringRowId.value = row.id;
  operationError.value = "";
  try {
    await apiPost(`/api/prototype-management/examples/table/${row.id}/restore`);
    if (selectedRow.value?.id === row.id) closeRowDetail();
    await loadRows();
  } catch (error) {
    operationError.value = error instanceof Error ? error.message : "示例记录恢复失败";
  } finally {
    restoringRowId.value = null;
  }
}

function toggleRecycleMode() {
  if (isEditing.value || loading.value) return;
  recycleMode.value = !recycleMode.value;
  operationError.value = "";
  page.value = 1;
  closeRowDetail();
  loadRows();
}

async function openHistory(row = selectedRow.value) {
  if (isEditing.value || !row?.id) return;
  historyTarget.value = row;
  historyOpen.value = true;
  await loadHistory();
}

async function loadHistory() {
  historyLoading.value = true;
  historyError.value = "";
  try {
    const params = {
      pageSize: 80,
    };
    if (historyTarget.value?.id) params.recordId = historyTarget.value.id;
    const data = await apiGet("/api/prototype-management/examples/table/history", params);
    historyItems.value = Array.isArray(data?.items) ? data.items : [];
  } catch (error) {
    historyItems.value = [];
    historyError.value = error instanceof Error ? error.message : "历史记录加载失败";
  } finally {
    historyLoading.value = false;
  }
}

function closeHistory() {
  historyOpen.value = false;
  historyTarget.value = null;
}

function startTableDrag(event) {
  event.currentTarget.dataset.dragged = "false";
  if (event.button !== 0 || event.target?.closest?.('button,input,textarea,select,a,[contenteditable="true"],[role="option"]')) return;
  const el = event.currentTarget;
  el.dataset.isDown = "true";
  el.dataset.dragged = "false";
  el.dataset.startX = String(event.pageX);
  el.dataset.scrollLeft = String(el.scrollLeft);
}

function moveTableDrag(event) {
  const el = event.currentTarget;
  if (el.dataset.isDown !== "true") return;
  const walk = (event.pageX - Number(el.dataset.startX || 0)) * 1.2;
  if (Math.abs(walk) > 5) {
    el.dataset.dragged = "true";
    event.preventDefault();
  }
  el.scrollLeft = Number(el.dataset.scrollLeft || 0) - walk;
}

function endTableDrag(event) {
  event.currentTarget.dataset.isDown = "false";
}

function scrollTableByKeyboard(event) {
  if (event.target !== event.currentTarget || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120;
}

function suppressDraggedClick(event) {
  if (event.currentTarget.dataset.dragged !== "true") return;
  event.currentTarget.dataset.dragged = "false";
  event.preventDefault();
  event.stopPropagation();
}

function handleRowClick(event, row, index) {
  if (isEditing.value) return;
  const container = event.currentTarget.closest(".example-table-scroll");
  if (container?.dataset.dragged === "true") {
    container.dataset.dragged = "false";
    return;
  }
  openRowDetail(row, index);
}

function singleChoiceClass(value) {
  if (value === "启用") return "bg-emerald-50 text-emerald-700";
  if (value === "停用") return "bg-slate-100 text-slate-600";
  return "bg-amber-50 text-amber-700";
}

function multiChoiceClass(value) {
  if (value === "重点") return "bg-rose-50 text-rose-700";
  if (value === "已完成") return "bg-emerald-50 text-emerald-700";
  if (value === "进行中") return "bg-blue-50 text-blue-700";
  return "bg-slate-100 text-slate-600";
}

onMounted(loadRows);

onBeforeUnmount(() => {
  emit("dirty-change", false);
  emit("busy-change", false);
  requestSequence += 1;
  window.clearTimeout(searchTimer);
});
</script>

<template>
  <div class="example-table-panel flex h-full min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
    <div class="example-table-toolbar flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
      <div class="flex min-w-0 items-center gap-2">
        <div class="min-w-0 text-sm font-semibold text-slate-800">示例表格</div>
        <span v-if="recycleMode" class="rounded-md border border-red-100 bg-red-50 px-2 py-0.5 text-xs font-semibold text-red-600">
          回收站
        </span>
      </div>
      <div class="flex shrink-0 items-center gap-2">
        <button
          type="button"
          :class="recycleButtonClass"
          :disabled="isEditing || loading"
          @click="toggleRecycleMode"
        >
          <Trash2 class="h-4 w-4" />
          {{ recycleMode ? "回收站已选中" : "回收站" }}
        </button>
        <button
          v-if="hasFilters"
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600"
          :disabled="isEditing"
          @click="resetFilters"
        >
          <RotateCcw class="h-4 w-4" />
          重置
        </button>
        <button
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
          :disabled="loading || isEditing || recycleMode"
          @click="startCreate"
        >
          <Plus class="h-4 w-4" />
          新增
        </button>
      </div>
    </div>
    <div v-if="operationError" class="shrink-0 border-b border-red-100 bg-red-50 px-3 py-2 text-center text-xs font-medium text-red-600">
      {{ operationError }}
    </div>

    <div
      class="example-table-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing [scrollbar-width:none]"
      tabindex="0"
      role="region"
      aria-label="示例表格，可拖拽或使用左右键横向浏览"
      @keydown="scrollTableByKeyboard"
      @click.capture="suppressDraggedClick"
      @mousedown="startTableDrag"
      @mousemove="moveTableDrag"
      @mouseup="endTableDrag"
      @mouseleave="endTableDrag"
    >
      <table class="example-grid-table example-customer-list-table w-full min-w-[1448px] table-fixed border-separate border-spacing-0 select-none text-sm">
        <caption class="sr-only">示例表格</caption>
        <colgroup>
          <col class="w-[48px]" />
          <col class="w-[220px]" />
          <col class="w-[200px]" />
          <col class="w-[400px]" />
          <col class="w-[360px]" />
          <col class="w-[220px]" />
        </colgroup>
        <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
          <tr class="bg-gray-50 text-center text-xs text-gray-500">
            <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">序号</th>
            <th class="sticky left-[48px] z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">搜索单选框</th>
            <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">单选框</th>
            <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">搜索框</th>
            <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">多选框</th>
            <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">日期字段</th>
          </tr>
          <tr class="bg-white text-center text-xs text-gray-500">
            <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]"></th>
            <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]">
              <TableFilterMenu
                v-model="filters.searchableChoice"
                :options="filterOptions.searchableChoices"
                searchable
                aria-label="搜索单选框筛选"
                placeholder=""
                search-placeholder="搜索区域"
                menu-width-class="w-[150px]"
                commit-on-select
                @change="applyFilter"
              />
            </th>
            <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
              <TableFilterMenu
                v-model="filters.singleChoice"
                :options="filterOptions.singleChoices"
                searchable
                aria-label="单选框筛选"
                placeholder=""
                search-placeholder="搜索状态"
                menu-width-class="w-[150px]"
                commit-on-select
                @change="applyFilter"
              />
            </th>
            <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
              <div class="relative">
                <input
                  v-model="filters.searchText"
                  type="search"
                  class="example-text-filter h-[30px] w-full rounded-lg border bg-white px-2 text-xs font-medium text-slate-700 outline-none transition-all placeholder:text-slate-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100"
                  placeholder=" "
                  aria-label="搜索框筛选"
                  @input="scheduleTextFilter"
                />
              </div>
            </th>
            <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
              <TableFilterMenu
                v-model="filters.multiChoices"
                :options="filterOptions.multiChoices"
                multiple
                align-right
                aria-label="多选框筛选"
                placeholder="全部"
                menu-width-class="w-[150px]"
                @change="applyFilter"
              />
            </th>
            <th class="border-b border-r border-gray-100 bg-white px-2.5 py-1">
              <ExampleDateCascadeFilter
                :model-value="dateFilterValue"
                :years="filterOptions.dateYears"
                :default-year="DEFAULT_DATE_YEAR"
                :disabled="isEditing"
                @change="setDateFilter"
              />
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading">
            <td colspan="6" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400">
              <span class="inline-flex items-center gap-2">
                <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />
                正在加载示例数据...
              </span>
            </td>
          </tr>
          <tr v-else-if="errorMessage">
            <td colspan="6" class="h-72 border-b border-slate-100 px-5 text-center">
              <div class="inline-flex flex-col items-center gap-3 text-sm text-rose-700" role="alert">
                <span>{{ errorMessage }}</span>
                <button
                  type="button"
                  class="inline-flex h-8 items-center gap-1.5 rounded-md border border-rose-200 bg-white px-3 font-medium hover:bg-rose-50"
                  @click="loadRows"
                >
                  <RotateCcw class="h-4 w-4" />
                  重试
                </button>
              </div>
            </td>
          </tr>
          <tr v-else-if="!rows.length">
            <td colspan="6" class="h-72 border-b border-slate-100 text-center text-sm text-slate-400">
              {{ recycleMode ? "回收站暂无记录" : "暂无数据" }}
            </td>
          </tr>
          <tr
            v-for="(row, index) in rows"
            v-else
            :key="row.id"
            class="example-list-row group cursor-pointer border-t border-gray-50 text-slate-600 transition-colors hover:bg-blue-50/40"
            :class="{ 'is-detail-open': selectedRow?.id === row.id }"
            tabindex="0"
            role="button"
            :aria-label="`打开第 ${(page - 1) * PAGE_SIZE + index + 1} 条示例详情`"
            @click="handleRowClick($event, row, index)"
            @keydown.enter.prevent="openRowDetail(row, index)"
            @keydown.space.prevent="openRowDetail(row, index)"
          >
            <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40">
              {{ (page - 1) * PAGE_SIZE + index + 1 }}
            </td>
            <td class="sticky left-[48px] z-20 border-r border-gray-50 bg-white px-3 py-2 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40">
              <div class="break-words text-[13px] font-semibold leading-5 text-blue-700" :title="row.searchableChoice">{{ row.searchableChoice || "-" }}</div>
            </td>
            <td class="px-2.5 py-2 text-center">
              <span class="inline-flex min-h-6 items-center justify-center rounded-full border border-current/10 px-2.5 py-0.5 text-xs font-semibold leading-4" :class="singleChoiceClass(row.singleChoice)">
                {{ row.singleChoice || "-" }}
              </span>
            </td>
            <td class="px-2.5 py-2 text-gray-600">
              <div class="break-words text-[13px] leading-5" :title="row.searchText">{{ row.searchText || "-" }}</div>
            </td>
            <td class="px-2.5 py-2">
              <div class="flex flex-wrap justify-center gap-1.5">
                <span
                  v-for="choice in row.multiChoices"
                  :key="choice"
                  class="inline-flex min-h-6 items-center justify-center rounded-full border border-current/10 px-2.5 py-0.5 text-xs font-semibold leading-4"
                  :class="multiChoiceClass(choice)"
                >
                  {{ choice }}
                </span>
                <span v-if="!row.multiChoices.length" class="text-slate-400">-</span>
              </div>
            </td>
            <td class="px-2.5 py-2 text-center">
              <span class="font-mono text-[12px] text-slate-600">{{ row.dateField || "-" }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="!errorMessage" class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
      <div class="absolute left-4 hidden text-xs text-gray-500 block">
        {{ recycleMode ? "回收站" : "共" }} <span class="font-medium text-gray-700">{{ total }}</span> 条 · 每页 {{ PAGE_SIZE }} 条
      </div>
      <div class="flex items-center gap-1 rounded-md border border-slate-100 bg-slate-50 p-0.5">
        <button
          type="button"
          class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40"
          :disabled="loading || isEditing || page <= 1"
          @click="goToPage(page - 1)"
        >
          上一页
        </button>
        <template v-for="item in visiblePages" :key="item">
          <span v-if="typeof item === 'string'" class="px-1.5 py-1 text-xs text-slate-400">...</span>
          <button
            v-else
            type="button"
            class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all"
            :class="item === page ? 'bg-white text-blue-600 shadow-sm ring-1 ring-slate-200/50' : 'text-slate-600 hover:bg-white hover:text-blue-600'"
            :aria-current="item === page ? 'page' : undefined"
            :disabled="loading || isEditing"
            @click="goToPage(item)"
          >
            {{ item }}
          </button>
        </template>
        <button
          type="button"
          class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40"
          :disabled="loading || isEditing || page >= totalPages"
          @click="goToPage(page + 1)"
        >
          下一页
        </button>
      </div>
    </div>

    <ExampleDetailDrawer
      :suspended="props.suspended || editDiscardConfirmOpen || Boolean(deleteTarget) || historyOpen"
      :row="selectedRow"
      :row-number="selectedRowNumber"
      :recycle-mode="recycleMode"
      :editing="Boolean(selectedRow && editingRowId === selectedRow.id)"
      :saving="Boolean(selectedRow && savingRowId === selectedRow.id)"
      :deleting="Boolean(selectedRow && deletingRowId === selectedRow.id)"
      :restoring="Boolean(selectedRow && restoringRowId === selectedRow.id)"
      :operation-error="operationError"
      :edit-draft="editDraft"
      :field-errors="fieldErrors"
      :creating="isCreating"
      :searchable-choices="editableSearchableChoices"
      :single-choices="editableSingleChoices"
      :multi-choices="editableMultiChoices"
      @cancel-edit="requestDiscardEdit('cancel')"
      @close="closeRowDetail"
      @delete="requestDelete(selectedRow)"
      @edit="startEdit(selectedRow)"
      @history="openHistory(selectedRow)"
      @restore="restoreRow(selectedRow)"
      @save="saveEdit(selectedRow)"
      @set-draft="setEditDraft"
    />
    <ExampleHistoryDrawer
      :open="historyOpen"
      :items="historyItems"
      :loading="historyLoading"
      :error="historyError"
      @close="closeHistory"
      @refresh="loadHistory"
    />
    <UnsavedChangesDialog
      :open="editDiscardConfirmOpen"
      message="当前示例记录的修改尚未保存，退出后本次修改不会保留。"
      @cancel="continueEditing"
      @confirm="discardEditAndContinue"
    />
    <Teleport to="body">
      <div v-if="deleteTarget" class="fixed inset-0 flex items-center justify-center bg-black/30 px-4" :style="{ zIndex: 'var(--mj-layer-dialog)' }" v-backdrop-dismiss="closeDeleteConfirm">
        <div ref="deleteDialog" role="alertdialog" aria-modal="true" aria-label="是否删除该条记录？" class="w-full max-w-[360px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl" @click.stop>
          <div class="text-sm font-semibold text-gray-900">是否删除该条记录？</div>
          <p class="mt-2 text-xs leading-5 text-gray-500">删除后将移入回收站，不会在当前列表中显示。</p>
          <p class="mt-3 rounded-md border border-gray-100 bg-gray-50 px-3 py-2 text-xs text-gray-600">
            {{ deleteTarget.searchText || `记录 #${deleteTarget.id}` }}
          </p>
          <div class="mt-5 flex justify-end gap-2">
            <button
              type="button"
              class="rounded-md border border-gray-200 bg-white px-4 py-1.5 text-sm text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-60"
              :disabled="Boolean(deletingRowId)"
              @click="closeDeleteConfirm"
            >
              取消
            </button>
            <button
              type="button"
              class="rounded-md bg-red-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-60"
              :disabled="Boolean(deletingRowId)"
              @click="confirmDelete"
            >
              {{ deletingRowId ? "删除中..." : "确认删除" }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
