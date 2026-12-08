<script setup>
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, reactive, ref, watch } from "vue";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Eye,
  Minus,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  X,
} from "@lucide/vue";
import { getAuditLog, listAuditLogs } from "@/api/dev-management";
import DevManagementDetailDrawer from "@/components/DevManagementDetailDrawer.vue";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import ProductDatePicker from "@/components/product-development/ProductDatePicker.vue";
import FilterCountBadge from "@/components/product-development/FilterCountBadge.vue";
import { optionsWithCounts } from "@/components/product-development/filter-counts.js";
import ProductFilterSelect from "@/components/product-development/ProductFilterSelect.vue";
import {
  auditActionLabel,
  auditChangeSummary,
  auditObjectTypeLabel,
  buildAuditChangeRows,
  buildAuditQuery,
  createAuditTextFilterScheduler,
  formatAuditDateTime,
  formatAuditChangeValue,
  formatAuditJson,
  isLegacyAuditLog,
} from "@/components/audit-log";
import { loginSessionIdentityKey } from "@platform-ui";
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from "@/session";
import { useDevManagementReferenceData } from "@/data/useDevManagementReferenceData";

const PAGE_SIZE = 20;
const { loadMetadata, options } = useDevManagementReferenceData();
const countData = ref(null);
const loadedCountKey = ref("");
const auditActionOptions = computed(() => optionsWithCounts(options.auditActions, countData.value?.action));
const auditObjectTypeOptions = computed(() => optionsWithCounts(options.auditObjectTypes, countData.value?.objectType));

const draft = reactive({
  search: "",
  actor: "",
  objectType: "",
  action: "",
  createdFrom: "",
  createdTo: "",
});
const items = ref([]);
const page = ref(1);
const total = ref(0);
const totalPages = ref(1);
const loading = ref(false);
const initialLoadComplete = ref(false);
const initialLoading = computed(() => !initialLoadComplete.value);
const error = ref("");
const selectedLog = ref(null);
const detailOpen = ref(false);
const detailLoading = ref(false);
const detailError = ref("");
const referenceError = ref("");
let requestSequence = 0;
let auditActive = true;
let countIdentity = loginSessionIdentityKey(loadLoginSession());
let detailRequestSequence = 0;
let suppressTextFilter = false;

const filterCountState = computed(() => ({
  showCounts: true, countUnit: "条日志",
  resultCount: loadedCountKey.value === JSON.stringify(draft) && !error.value ? total.value : null,
  countsLoading: loading.value || !initialLoadComplete.value || !error.value && loadedCountKey.value !== JSON.stringify(draft),
  countsError: Boolean(error.value),
}));
const hasFilters = computed(() => Object.values(draft).some((value) => String(value || "").trim()));
const visiblePages = computed(() => {
  const candidates = [1, totalPages.value, page.value - 1, page.value, page.value + 1];
  return [...new Set(candidates)]
    .filter((value) => value >= 1 && value <= totalPages.value)
    .sort((left, right) => left - right);
});
const changeRows = computed(() => buildAuditChangeRows(selectedLog.value || {}));

function actorDisplay(item) {
  const name = String(item?.actorName || "").trim();
  return name || "系统操作";
}

function actionClass(action) {
  if (["delete", "rollback", "pause", "deactivate", "unlink", "unlink_requirement"].includes(action)) {
    return "border-red-200 bg-red-50 text-red-700";
  }
  if (["create", "convert", "advance", "resume", "unarchive", "link", "link_requirement"].includes(action)) {
    return "border-emerald-200 bg-emerald-50 text-emerald-700";
  }
  return "border-blue-200 bg-blue-50 text-blue-700";
}

function actionLabel(item) {
  return String(item?.actionLabel || "").trim() || auditActionLabel(item?.action, auditActionOptions.value);
}

function objectTypeLabel(item) {
  return String(item?.objectTypeLabel || "").trim() || auditObjectTypeLabel(item?.objectType, auditObjectTypeOptions.value);
}

function businessObjectDisplay(item) {
  const type = objectTypeLabel(item);
  const label = String(item?.objectLabel || "").trim();
  return label ? `${type}「${label}」` : type;
}

function operationDisplay(item) {
  return String(item?.operationText || "").trim() || `记录了一次${businessObjectDisplay(item)}相关操作`;
}

async function loadReferenceData() {
  referenceError.value = "";
  try {
    await loadMetadata();
  } catch (reason) {
    referenceError.value = reason instanceof Error ? reason.message : "日志筛选项加载失败";
  }
}

async function loadLogs(targetPage = page.value) {
  const sequence = ++requestSequence;
  const requestedIdentity = loginSessionIdentityKey(loadLoginSession());
  const requestedCountKey = JSON.stringify(draft);
  const current = () => auditActive && sequence === requestSequence && requestedCountKey === JSON.stringify(draft) && requestedIdentity === loginSessionIdentityKey(loadLoginSession());
  loading.value = true;
  error.value = "";
  try {
    const data = await listAuditLogs({ ...buildAuditQuery(draft, targetPage, PAGE_SIZE), includeFilterCounts: true });
    if (!current()) return;
    items.value = Array.isArray(data?.items) ? data.items : [];
    loadedCountKey.value = requestedCountKey;
    countData.value = data.filterCounts || null;
    page.value = Math.max(1, Number(data?.page || targetPage));
    total.value = Math.max(0, Number(data?.total || 0));
    totalPages.value = Math.max(1, Number(data?.totalPages || 1));
  } catch (reason) {
    if (!current()) return;
    if (!initialLoadComplete.value) {
      items.value = [];
      total.value = 0;
      totalPages.value = 1;
    }
    error.value = reason instanceof Error ? reason.message : "操作日志加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

const textFilterScheduler = createAuditTextFilterScheduler(() => {
  void loadLogs(1);
});

function applyFilters() {
  textFilterScheduler.flush();
}

function applyImmediateFilter(field, value) {
  draft[field] = value;
  applyFilters();
}

function resetFilters() {
  suppressTextFilter = true;
  Object.assign(draft, {
    search: "",
    actor: "",
    objectType: "",
    action: "",
    createdFrom: "",
    createdTo: "",
  });
  suppressTextFilter = false;
  applyFilters();
}

function goToPage(targetPage) {
  const normalized = Math.min(totalPages.value, Math.max(1, Number(targetPage) || 1));
  if (normalized !== page.value && !loading.value) loadLogs(normalized);
}

async function openLog(item) {
  const sequence = ++detailRequestSequence;
  selectedLog.value = item;
  detailOpen.value = true;
  detailLoading.value = true;
  detailError.value = "";
  try {
    const detail = await getAuditLog(item.id);
    if (sequence !== detailRequestSequence || selectedLog.value?.id !== item.id) return;
    selectedLog.value = { ...item, ...detail };
  } catch (reason) {
    if (sequence !== detailRequestSequence || selectedLog.value?.id !== item.id) return;
    detailError.value = reason instanceof Error ? reason.message : "操作日志详情加载失败";
  } finally {
    if (sequence === detailRequestSequence) detailLoading.value = false;
  }
}

function closeDetails() {
  detailRequestSequence += 1;
  detailOpen.value = false;
  detailLoading.value = false;
}

function finishCloseDetails() {
  if (detailOpen.value) return;
  selectedLog.value = null;
  detailError.value = "";
}

watch(
  () => [draft.search, draft.actor],
  () => {
    if (!suppressTextFilter) textFilterScheduler.schedule();
  },
  { flush: "sync" },
);

async function activatePage() {
  closeDetails();
  const execute = async () => {
    try {
      await Promise.allSettled([loadLogs(1), loadReferenceData()]);
    } finally {
      initialLoadComplete.value = true;
    }
  };
  await execute();
}

function resetIdentity() {
  const identity = loginSessionIdentityKey(loadLoginSession());
  if (identity === countIdentity) return;
  countIdentity = identity; requestSequence += 1; closeDetails();
  items.value = []; total.value = 0; countData.value = null; loadedCountKey.value = ""; error.value = "";
  textFilterScheduler.cancel();
  suppressTextFilter = true;
  Object.keys(draft).forEach(key => { draft[key] = ""; });
  suppressTextFilter = false;
  if (auditActive) void loadLogs(1);
}
onMounted(() => window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, resetIdentity));
onActivated(() => {
  auditActive = true;
  void activatePage();
});
onDeactivated(() => {
  auditActive = false; requestSequence += 1; loading.value = false;
  textFilterScheduler.cancel();
  closeDetails();
});
onBeforeUnmount(() => { auditActive = false; requestSequence += 1; textFilterScheduler.cancel(); window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, resetIdentity); });
</script>

<template>
  <div class="flex h-full min-h-0 flex-col overflow-hidden bg-white" :aria-busy="loading">
    <span v-if="loading && initialLoadComplete" class="sr-only" role="status" aria-live="polite">操作日志更新中</span>
    <header class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200  py-3 px-5" :inert="initialLoading">
      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <Activity class="h-4 w-4 text-slate-600" />
          <h1 class="text-base font-semibold text-slate-900">操作日志</h1>
          <span v-if="!initialLoading" class="text-xs text-slate-400">{{ total }} 条</span>
        </div>
      </div>
      <button
        type="button"
        class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
        :disabled="loading"
        @click="loadLogs(page)"
      >
        <RefreshCw class="h-3.5 w-3.5" />
        {{ loading && initialLoadComplete ? "更新中" : "刷新" }}
      </button>
    </header>

    <form class="audit-filterbar" role="search" aria-label="筛选操作日志" :inert="initialLoading" @submit.prevent="applyFilters">
      <div class="audit-filter-grid">
        <label class="audit-filter-input audit-filter-search">
          <span class="sr-only">搜索日志</span>
          <Search class="h-3.5 w-3.5" aria-hidden="true" />
          <input
            v-model="draft.search"
            type="search"
            aria-label="搜索操作内容或业务名称" :aria-description="filterCountState.resultCount == null ? '数量加载中' : `${filterCountState.resultCount} 条日志`"
            placeholder="搜索操作内容或业务名称"
            autocomplete="off"
          />
          <FilterCountBadge :count="filterCountState.resultCount" unit="条日志" :loading="filterCountState.countsLoading" :error="filterCountState.countsError" />
        </label>
        <label class="audit-filter-input">
          <span class="sr-only">操作人</span>
          <input
            v-model="draft.actor"
            type="search"
            aria-label="按操作人筛选" :aria-description="filterCountState.resultCount == null ? '数量加载中' : `${filterCountState.resultCount} 条日志`"
            placeholder="操作人姓名"
            autocomplete="off"
          />
          <FilterCountBadge :count="filterCountState.resultCount" unit="条日志" :loading="filterCountState.countsLoading" :error="filterCountState.countsError" />
        </label>
        <ProductFilterSelect
          v-model="draft.objectType"
          class="audit-filter-select"
          v-bind="filterCountState"
          :options="auditObjectTypeOptions"
          label="业务类型"
          placeholder="全部"
          search-placeholder="搜索业务类型"
          aria-label="业务类型筛选"
          clear-value=""
          control-height="34px"
          :disabled="!auditObjectTypeOptions.length"
          @change="applyImmediateFilter('objectType', $event)"
        />
        <ProductFilterSelect
          v-model="draft.action"
          class="audit-filter-select"
          v-bind="filterCountState"
          :options="auditActionOptions"
          label="业务动作"
          placeholder="全部"
          search-placeholder="搜索业务动作"
          aria-label="业务动作筛选"
          clear-value=""
          control-height="34px"
          :disabled="!auditActionOptions.length"
          @change="applyImmediateFilter('action', $event)"
        />
        <button type="button" class="audit-filter-clear" :disabled="!hasFilters" @click="resetFilters">
          <RotateCcw class="h-3.5 w-3.5" aria-hidden="true" />
          清空筛选
        </button>
      </div>
      <div class="audit-filter-dates" role="group" aria-label="操作日期" :aria-description="filterCountState.resultCount == null ? '数量尚未就绪' : `${filterCountState.resultCount} 条日志`">
        <span class="audit-filter-dates-label">操作日期</span><FilterCountBadge :count="filterCountState.resultCount" unit="条日志" :loading="filterCountState.countsLoading" :error="filterCountState.countsError" />
        <label class="audit-filter-date">
          <span class="sr-only">开始日期</span>
          <ProductDatePicker
            v-model="draft.createdFrom"
            placeholder=""
            aria-label="选择开始日期"
            control-height="34px"
            menu-width="304px"
            @change="applyImmediateFilter('createdFrom', $event)"
          />
        </label>
        <span class="audit-filter-date-separator">至</span>
        <label class="audit-filter-date">
          <span class="sr-only">结束日期</span>
          <ProductDatePicker
            v-model="draft.createdTo"
            placeholder=""
            aria-label="选择结束日期"
            control-height="34px"
            menu-width="304px"
            @change="applyImmediateFilter('createdTo', $event)"
          />
        </label>
      </div>
      <p v-if="referenceError" class="mt-2 text-xs text-rose-600">{{ referenceError }}，对象与操作筛选暂不可用。<button type="button" class="ml-1 font-semibold underline" @click="loadReferenceData">重试</button></p>
    </form>

    <div v-if="error && items.length" class="shrink-0 border-b border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700" role="alert">
      {{ error }}，当前仍显示上次加载的数据。
      <button type="button" class="ml-1 font-semibold underline" @click="loadLogs(page)">重试</button>
    </div>

    <div class="min-h-0 flex-1 overflow-auto">
      <table class="w-full min-w-[860px] table-fixed border-collapse text-left">
        <thead class="sticky top-0 z-10 bg-slate-100 text-xs font-semibold text-slate-500 shadow-[0_1px_0_#e2e8f0]">
          <tr>
            <th class="w-[168px] px-4 py-2.5">操作时间</th>
            <th class="w-[140px] px-3 py-2.5">操作人</th>
            <th class="px-3 py-2.5">发生了什么</th>
            <th class="w-[250px] px-3 py-2.5">变化概览</th>
            <th class="w-[64px] px-3 py-2.5 text-center">详情</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100 text-sm">
          <tr v-if="initialLoading">
            <td colspan="5"><DevManagementLoadingState active compact label="正在加载操作日志..." /></td>
          </tr>
          <tr v-else-if="error && !items.length">
            <td colspan="5" class="h-32 px-4 text-center">
              <p class="text-sm text-red-600">{{ error }}</p>
              <button type="button" class="mt-3 inline-flex h-8 items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 text-xs font-medium text-red-700 hover:bg-red-50" @click="loadLogs(page)">
                <RefreshCw class="h-3.5 w-3.5" />重试
              </button>
            </td>
          </tr>
          <tr v-else-if="initialLoadComplete && !items.length">
            <td colspan="5" class="h-32 px-4 text-center text-sm text-slate-400">暂无符合条件的操作日志</td>
          </tr>
          <template v-else>
            <tr v-for="item in items" :key="item.id" class="cursor-pointer bg-white text-slate-700 hover:bg-slate-50" @click="openLog(item)">
              <td class="px-4 py-3 text-xs tabular-nums text-slate-500">{{ formatAuditDateTime(item.createdAt) }}</td>
              <td class="truncate px-3 py-3 font-medium text-slate-800" :title="actorDisplay(item)">{{ actorDisplay(item) }}</td>
              <td class="px-3 py-3">
                <p class="whitespace-normal break-words font-medium leading-5 text-slate-800">{{ operationDisplay(item) }}</p>
                <span class="mt-1.5 inline-flex min-h-6 items-center rounded-md border px-2 text-xs font-semibold" :class="actionClass(item.action)">{{ actionLabel(item) }}</span>
              </td>
              <td class="px-3 py-3">
                <p class="whitespace-normal break-words text-xs leading-5" :class="isLegacyAuditLog(item) ? 'text-amber-700' : 'text-slate-500'">{{ auditChangeSummary(item) }}</p>
              </td>
              <td class="px-3 py-3 text-center">
                <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-200 hover:text-slate-700" :aria-label="`查看日志 ${item.id} 详情`" title="查看详情" @click.stop="openLog(item)">
                  <Eye class="h-4 w-4" />
                </button>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <footer v-if="!initialLoading" class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-white  py-2.5 text-xs text-slate-500 px-5">
      <span>共 {{ total }} 条 · 每页 {{ PAGE_SIZE }} 条</span>
      <div class="flex items-center gap-1">
        <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40" :disabled="loading || page <= 1" aria-label="上一页" @click="goToPage(page - 1)">
          <ChevronLeft class="h-4 w-4" />
        </button>
        <template v-for="(pageNumber, index) in visiblePages" :key="pageNumber">
          <span v-if="index && pageNumber - visiblePages[index - 1] > 1" class="px-1 text-slate-400">...</span>
          <button type="button" class="h-8 min-w-8 rounded-md border px-2 font-medium" :class="pageNumber === page ? 'border-slate-900 bg-slate-900 text-white' : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'" :disabled="loading" @click="goToPage(pageNumber)">{{ pageNumber }}</button>
        </template>
        <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40" :disabled="loading || page >= totalPages" aria-label="下一页" @click="goToPage(page + 1)">
          <ChevronRight class="h-4 w-4" />
        </button>
      </div>
    </footer>

    <DevManagementDetailDrawer :open="detailOpen" labelled-by="audit-log-detail-title" :close-on-backdrop="true" @close="closeDetails" @after-leave="finishCloseDetails">
      <aside v-if="selectedLog" class="audit-log-detail-drawer" tabindex="-1" data-dev-management-layer-panel>
        <header class="flex shrink-0 items-start justify-between gap-4 border-b border-slate-200 bg-white px-5 py-4">
          <div class="flex min-w-0 items-start gap-3">
            <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-slate-50 text-slate-700"><Activity class="h-4 w-4" /></span>
            <div class="min-w-0">
              <h2 id="audit-log-detail-title" class="whitespace-normal break-words text-base font-semibold leading-6 text-slate-900">{{ operationDisplay(selectedLog) }}</h2>
              <p class="mt-1 text-xs text-slate-500">{{ formatAuditDateTime(selectedLog.createdAt) }}</p>
            </div>
          </div>
          <button type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="关闭日志详情" @click="closeDetails"><X class="h-4 w-4" /></button>
        </header>

        <div class="min-h-0 flex-1 overflow-y-auto bg-slate-50 px-5 py-5">
          <section class="border-b border-slate-200 pb-5">
            <div class="grid  gap-x-6 gap-y-4 grid-cols-2">
              <div><p class="text-xs text-slate-400">操作人</p><p class="mt-1 break-words text-sm font-medium text-slate-800">{{ actorDisplay(selectedLog) }}</p></div>
              <div><p class="text-xs text-slate-400">操作时间</p><p class="mt-1 text-sm font-medium tabular-nums text-slate-800">{{ formatAuditDateTime(selectedLog.createdAt) }}</p></div>
              <div><p class="text-xs text-slate-400">业务对象</p><p class="mt-1 break-words text-sm font-medium text-slate-800">{{ businessObjectDisplay(selectedLog) }}</p></div>
              <div><p class="text-xs text-slate-400">业务动作</p><p class="mt-1 text-sm font-medium text-slate-800">{{ actionLabel(selectedLog) }}</p></div>
            </div>
          </section>

          <section class="py-5">
            <div class="flex items-center justify-between gap-3">
              <h3 class="text-sm font-semibold text-slate-900">具体变化</h3>
              <span v-if="!detailLoading && !detailError && !isLegacyAuditLog(selectedLog)" class="text-xs text-slate-500">{{ changeRows.length }} 项</span>
            </div>

            <DevManagementLoadingState v-if="detailLoading" active compact label="正在加载完整变更..." />

            <div v-else-if="detailError" class="mt-4 border-y border-red-200 bg-red-50 px-4 py-5 text-center">
              <p class="inline-flex items-center gap-2 text-sm text-red-700"><AlertCircle class="h-4 w-4" />{{ detailError }}</p>
              <button type="button" class="mt-3 inline-flex h-8 items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 text-xs font-medium text-red-700 hover:bg-red-100" @click="openLog(selectedLog)"><RefreshCw class="h-3.5 w-3.5" />重试</button>
            </div>

            <div v-else-if="isLegacyAuditLog(selectedLog)" class="mt-4 border-y border-amber-200 bg-amber-50 px-4 py-5">
              <p class="flex items-start gap-2 text-sm leading-6 text-amber-800"><AlertCircle class="mt-1 h-4 w-4 shrink-0" />旧日志未记录具体内容，无法还原本次操作的变化前后值。</p>
            </div>

            <div v-else-if="!changeRows.length" class="mt-4 border-y border-slate-200 bg-white px-4 py-8 text-center text-sm text-slate-400">未记录具体变化</div>

            <div v-else class="mt-3 divide-y divide-slate-200 border-y border-slate-200 bg-white">
              <article v-for="row in changeRows" :key="row.key" class="px-4 py-4">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <div class="min-w-0">
                    <h4 class="text-sm font-semibold text-slate-900">{{ row.label }}</h4>
                  </div>
                  <span class="inline-flex min-h-6 items-center rounded-md border px-2 text-xs font-medium" :class="row.changeType === 'created' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : row.changeType === 'deleted' ? 'border-red-200 bg-red-50 text-red-700' : 'border-blue-200 bg-blue-50 text-blue-700'">
                    {{ row.changeType === "created" ? "新增内容" : row.changeType === "deleted" ? "移除内容" : "内容调整" }}
                  </span>
                </div>

                <div v-if="row.collection" class="mt-3">
                  <div class="mb-3 flex flex-wrap items-center gap-3 text-xs text-slate-500">
                    <span>变更前 {{ Array.isArray(row.beforeValue) ? row.beforeValue.length : 0 }} 项</span>
                    <ArrowRight class="h-3.5 w-3.5 text-slate-300" />
                    <span>变更后 {{ Array.isArray(row.afterValue) ? row.afterValue.length : 0 }} 项</span>
                  </div>
                  <div v-if="row.added.length || row.removed.length" class="grid  gap-4 grid-cols-2">
                    <div>
                      <p class="flex items-center gap-1.5 text-xs font-semibold text-red-700"><Minus class="h-3.5 w-3.5" />移除 {{ row.removed.length }} 项</p>
                      <ul v-if="row.removed.length" class="mt-2 space-y-1.5">
                        <li v-for="(value, index) in row.removed" :key="`removed-${index}`" class="whitespace-pre-wrap break-words border-l-2 border-red-300 bg-red-50 px-3 py-2 text-xs leading-5 text-slate-700">{{ formatAuditChangeValue(row, value) }}</li>
                      </ul>
                      <p v-else class="mt-2 text-xs text-slate-400">无移除项</p>
                    </div>
                    <div>
                      <p class="flex items-center gap-1.5 text-xs font-semibold text-emerald-700"><Plus class="h-3.5 w-3.5" />新增 {{ row.added.length }} 项</p>
                      <ul v-if="row.added.length" class="mt-2 space-y-1.5">
                        <li v-for="(value, index) in row.added" :key="`added-${index}`" class="whitespace-pre-wrap break-words border-l-2 border-emerald-300 bg-emerald-50 px-3 py-2 text-xs leading-5 text-slate-700">{{ formatAuditChangeValue(row, value) }}</li>
                      </ul>
                      <p v-else class="mt-2 text-xs text-slate-400">无新增项</p>
                    </div>
                  </div>
                  <div v-else class="grid  gap-3 grid-cols-2">
                    <div class="min-w-0 border-l-2 border-amber-300 bg-amber-50 px-3 py-2">
                      <p class="text-[11px] font-semibold text-amber-800">变更前</p>
                      <p class="mt-1 whitespace-pre-wrap break-words text-xs leading-5 text-slate-700">{{ formatAuditChangeValue(row, row.beforeValue, row.beforePresent) }}</p>
                    </div>
                    <div class="min-w-0 border-l-2 border-emerald-300 bg-emerald-50 px-3 py-2">
                      <p class="text-[11px] font-semibold text-emerald-800">变更后</p>
                      <p class="mt-1 whitespace-pre-wrap break-words text-xs leading-5 text-slate-700">{{ formatAuditChangeValue(row, row.afterValue, row.afterPresent) }}</p>
                    </div>
                  </div>
                </div>

                <div v-else class="mt-3 grid grid-cols-[minmax(0,1fr)_24px_minmax(0,1fr)] items-stretch gap-2">
                  <div class="min-w-0 border-l-2 border-amber-300 bg-amber-50 px-3 py-2">
                    <p class="text-[11px] font-semibold text-amber-800">变更前</p>
                    <p class="mt-1 whitespace-pre-wrap break-words text-xs leading-5 text-slate-700">{{ formatAuditChangeValue(row, row.beforeValue, row.beforePresent) }}</p>
                  </div>
                  <span class="flex items-center justify-center text-slate-300"><ArrowRight class="h-4 w-4" /></span>
                  <div class="min-w-0 border-l-2 border-emerald-300 bg-emerald-50 px-3 py-2">
                    <p class="text-[11px] font-semibold text-emerald-800">变更后</p>
                    <p class="mt-1 whitespace-pre-wrap break-words text-xs leading-5 text-slate-700">{{ formatAuditChangeValue(row, row.afterValue, row.afterPresent) }}</p>
                  </div>
                </div>
              </article>
            </div>

            <details v-if="!detailLoading && !detailError" class="mt-5 border-t border-slate-200 pt-4">
              <summary class="cursor-pointer text-xs font-medium text-slate-500 hover:text-slate-800">技术信息</summary>
              <dl class="mt-3 grid  gap-x-5 gap-y-3 rounded-md border border-slate-200 bg-white p-3 text-xs grid-cols-2">
                <div><dt class="text-slate-400">日志 ID</dt><dd class="mt-1 break-all font-mono text-slate-700">{{ selectedLog.id }}</dd></div>
                <div><dt class="text-slate-400">对象代码 / 动作代码</dt><dd class="mt-1 break-all font-mono text-slate-700">{{ selectedLog.objectType || "-" }} / {{ selectedLog.action || "-" }}</dd></div>
                <div><dt class="text-slate-400">对象 ID</dt><dd class="mt-1 break-all font-mono text-slate-700">{{ selectedLog.objectId || "-" }}</dd></div>
                <div><dt class="text-slate-400">主体用户 ID</dt><dd class="mt-1 break-all font-mono text-slate-700">{{ selectedLog.subjectUserId || "-" }}</dd></div>
                <div><dt class="text-slate-400">操作人用户 ID</dt><dd class="mt-1 break-all font-mono text-slate-700">{{ selectedLog.actorUserId || "-" }}</dd></div>
                <div><dt class="text-slate-400">请求 ID</dt><dd class="mt-1 break-all font-mono text-slate-700">{{ selectedLog.requestId || "-" }}</dd></div>
                <div class="col-span-2"><dt class="text-slate-400">变化字段代码</dt><dd class="mt-1 break-all font-mono text-slate-700">{{ Array.isArray(selectedLog.changedFields) && selectedLog.changedFields.length ? selectedLog.changedFields.join(", ") : "-" }}</dd></div>
              </dl>
              <div class="mt-3 grid grid-cols-1 gap-3 xl:grid-cols-2">
                <div class="min-w-0 overflow-hidden rounded-md border border-slate-200 bg-white">
                  <div class="border-b border-slate-100 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-600">原始变更前数据</div>
                  <pre class="max-h-72 overflow-auto whitespace-pre-wrap break-all p-3 text-xs leading-5 text-slate-700">{{ formatAuditJson(selectedLog.beforeValues) }}</pre>
                </div>
                <div class="min-w-0 overflow-hidden rounded-md border border-slate-200 bg-white">
                  <div class="border-b border-slate-100 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-600">原始变更后数据</div>
                  <pre class="max-h-72 overflow-auto whitespace-pre-wrap break-all p-3 text-xs leading-5 text-slate-700">{{ formatAuditJson(selectedLog.afterValues) }}</pre>
                </div>
              </div>
            </details>
          </section>
        </div>
      </aside>
    </DevManagementDetailDrawer>
  </div>
</template>

<style scoped>
.audit-log-detail-drawer {
  display: flex;
  width: 100%;
  height: 100%;
  flex-direction: column;
  overflow: hidden;
  background: #f8fafc;
  box-shadow: -18px 0 42px rgb(15 23 42 / 16%);
}

.audit-log-detail-drawer { width: calc(var(--platform-layout-width, 100vw) * 0.5); }

.audit-filterbar {
  flex: 0 0 auto;
  border-bottom: 1px solid #dce3ea;
  background: #f8fafc;
  padding: 12px 20px;
}

.audit-filter-grid {
  display: grid;
  grid-template-columns: minmax(240px, 2fr) minmax(150px, 1fr) minmax(170px, 1fr) minmax(170px, 1fr) auto;
  align-items: center;
  gap: 8px;
}

.audit-filter-input {
  display: flex;
  width: 100%;
  min-width: 0;
  height: 34px;
  align-items: center;
  gap: 7px;
  border: 1px solid #cfd8e3;
  border-radius: 7px;
  background: #fff;
  padding: 0 10px;
  color: #687386;
  transition: border-color 120ms ease, box-shadow 120ms ease;
}

.audit-filter-input:focus-within {
  border-color: #246bfe;
  box-shadow: 0 0 0 3px rgb(36 107 254 / 12%);
}

.audit-filter-input svg {
  flex: 0 0 auto;
}

.audit-filter-input input {
  width: 100%;
  min-width: 0;
  height: 100%;
  border: 0;
  outline: 0;
  background: transparent;
  color: #1f2933;
  font-size: 13px;
}

.audit-filter-input input::placeholder {
  color: #8a98aa;
}

.audit-filter-input input::-webkit-search-cancel-button,
.audit-filter-input input::-webkit-search-decoration {
  appearance: none;
}

.audit-filter-select {
  width: 100%;
  min-width: 0;
}

.audit-filter-clear {
  display: inline-flex;
  height: 34px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid #cfd8e3;
  border-radius: 7px;
  background: #fff;
  padding: 0 12px;
  color: #526174;
  cursor: pointer;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}

.audit-filter-clear:hover:not(:disabled) {
  border-color: #9fb7d2;
  background: #f3f6fa;
  color: #334155;
}

.audit-filter-clear:disabled {
  cursor: not-allowed;
  color: #a0adbc;
  opacity: .7;
}

.audit-filter-dates {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}

.audit-filter-dates-label {
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
}

.audit-filter-date {
  width: 150px;
  min-width: 0;
}

.audit-filter-date-separator {
  color: #94a3b8;
  font-size: 12px;
}
</style>
