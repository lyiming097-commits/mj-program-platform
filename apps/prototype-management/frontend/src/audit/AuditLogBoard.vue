<script setup>
import { computed, nextTick, onMounted, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { Activity, AlertCircle, ArrowRight, ChevronLeft, ChevronRight, Eye, Minus, Plus, RefreshCw, RotateCcw, Search, X } from '@lucide/vue';
import { tablePan as vTablePan } from './table-pan.js';
import AuditDrawer from './AuditDrawer.vue';
import LoadingState from './LoadingState.vue';
import ProductDatePicker from './ProductDatePicker.vue';
import ProductFilterSelect from './ProductFilterSelect.vue';
import { auditActionLabel, auditChangeSummary, auditObjectTypeLabel, buildAuditChangeRows, buildAuditQuery, createAuditTextFilterScheduler, formatAuditDateTime, formatAuditChangeValue, formatAuditJson, isLegacyAuditLog } from './audit-log.js';
const props = defineProps({ api: { type: Object, required: true }, state: { type: Object, default: () => ({}) }, identityKey: { type: String, default: '' }, suspended: Boolean });
const emit = defineEmits(['navigate']);
const auditRoot = ref(null);
let listController, detailController, optionsController;
const PAGE_SIZE = 20, keys = ['search', 'actor', 'objectType', 'action', 'createdFrom', 'createdTo'];
const draft = reactive(Object.fromEntries(keys.map(k => [k, ''])));
const items = ref([]), page = ref(1), total = ref(0), totalPages = ref(1), loading = ref(false), initialLoadComplete = ref(false), error = ref('');
const auditActionOptions = ref([]), auditObjectTypeOptions = ref([]), referenceError = ref('');
const selectedLog = ref(null), detailOpen = ref(false), detailLoading = ref(false), detailError = ref(''), cutoff = ref('');
const initialLoading = computed(() => !initialLoadComplete.value);
const hasFilters = computed(() => Object.values(draft).some(v => String(v || '').trim()));
const visiblePages = computed(() => [...new Set([1, totalPages.value, page.value - 1, page.value, page.value + 1])].filter(v => v >= 1 && v <= totalPages.value).sort((a, b) => a - b));
const changeRows = computed(() => buildAuditChangeRows(selectedLog.value || {}));
let requestSequence = 0, detailRequestSequence = 0, optionsSequence = 0, suppressTextFilter = false, disposed = false;
const urlKey = k => 'audit' + k[0].toUpperCase() + k.slice(1);
function actorDisplay(item) { return item?.actorName || '系统操作'; }
function actionClass(action) { return ['delete','purge','deactivate','unlink'].includes(action) ? 'border-red-200 bg-red-50 text-red-700' : ['create','restore','activate','link'].includes(action) ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-blue-200 bg-blue-50 text-blue-700'; }
function actionLabel(item) { return item.actionLabel || auditActionLabel(item.action, auditActionOptions.value); }
function objectTypeLabel(item) { return item.objectTypeLabel || auditObjectTypeLabel(item.objectType, auditObjectTypeOptions.value); }
function businessObjectDisplay(item) { return item.objectLabel ? `${objectTypeLabel(item)}「${item.objectLabel}」` : objectTypeLabel(item); }
function operationDisplay(item) { return item?.operationText || item?.summary || '操作日志详情'; }
function sourceDisplay(value) { return ({ 'prototype-management': '内部平台', standalone: '独立后台', school: '校方端', 'linked-account': '关联管理账号', local: '历史记录', legacy: '历史记录' })[value] || value || '历史记录'; }
async function loadReferenceData() {
 optionsController?.abort(); optionsController = new AbortController();
 const sequence = ++optionsSequence; referenceError.value = '';
 try { const data = await props.api.options(optionsController.signal); if (sequence !== optionsSequence || disposed) return; auditActionOptions.value = data.actions; auditObjectTypeOptions.value = data.objectTypes; }
 catch(e) { if (sequence === optionsSequence && !disposed) referenceError.value = e.message || '日志筛选项加载失败'; }
}
async function loadLogs(targetPage = page.value, fresh = false) {
 listController?.abort(); listController = new AbortController();
 const sequence = ++requestSequence; loading.value = true; error.value = '';
 try {
  if (draft.createdFrom && draft.createdTo && draft.createdFrom > draft.createdTo) throw new Error('结束日期不能早于开始日期。');
  const data = await props.api.list({ ...buildAuditQuery(draft, targetPage, PAGE_SIZE), ...(!fresh && cutoff.value ? { asOf: cutoff.value } : {}) }, listController.signal);
  if (sequence !== requestSequence || disposed) return;
  items.value = data.items; page.value = data.page; total.value = data.total; totalPages.value = data.totalPages; cutoff.value = data.asOf;
  if (fresh && props.state.auditAsOf && props.state.auditAsOf !== data.asOf) emit('navigate', { auditAsOf: data.asOf });
 } catch(e) { if (sequence !== requestSequence || disposed) return; error.value = e.message || '操作日志加载失败'; if (e.status === 403 || e.code === 403) { items.value = []; total.value = 0; selectedLog.value = null; detailOpen.value = false; } }
 finally { if (sequence === requestSequence && !disposed) { loading.value = false; initialLoadComplete.value = true; } }
}
function filterPatch() { return Object.fromEntries(keys.map(k => [urlKey(k), String(draft[k] || '').trim() || null])); }
const textFilterScheduler = createAuditTextFilterScheduler(() => emit('navigate', { ...filterPatch(), auditPage: null, auditAsOf: null, auditLog: null }));
function applyFilters() { textFilterScheduler.flush(); }
function applyImmediateFilter(field, value) { draft[field] = value; applyFilters(); }
function resetFilters() { suppressTextFilter = true; keys.forEach(k => draft[k] = ''); suppressTextFilter = false; applyFilters(); }
function goToPage(value) { if (!loading.value && value >= 1 && value <= totalPages.value) emit('navigate', { auditPage: String(value), auditAsOf: cutoff.value, auditLog: null }); }
function openLog(item) { emit('navigate', { auditLog: item.id }); }
function rowOpen(event, item) {
 if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.target.closest('button,a,input,select,textarea,[role="button"]')) return;
 const selection = window.getSelection(); if (selection && !selection.isCollapsed && selection.containsNode(event.currentTarget, true)) return;
 event.currentTarget.querySelector('button')?.focus({ preventScroll: true }); openLog(item);
}
async function loadDetail(id) {
 detailController?.abort(); detailController = new AbortController();
 const sequence = ++detailRequestSequence; detailOpen.value = !!id; detailError.value = '';
 if (!id) {
  detailLoading.value = false;
  const previous = selectedLog.value?.id;
  void nextTick(() => { if (!disposed && sequence === detailRequestSequence && previous) { const trigger = [...(auditRoot.value?.querySelectorAll('[data-audit-log-id]') || [])].find(el => el.dataset.auditLogId === previous); (trigger || auditRoot.value?.querySelector('h1'))?.focus({ preventScroll: true }); } });
  return;
 }
 selectedLog.value = items.value.find(item => item.id === id) || { id }; detailLoading.value = true;
 try { const data = await props.api.detail(id, detailController.signal); if (sequence === detailRequestSequence && !disposed) selectedLog.value = data; }
 catch(e) { if (sequence === detailRequestSequence && !disposed) { detailError.value = e.message || '操作日志详情加载失败'; if (e.status === 403 || e.code === 403) { selectedLog.value = { id }; items.value = []; total.value = 0; } } }
 finally { if (sequence === detailRequestSequence && !disposed) detailLoading.value = false; }
}
function closeDetails() { emit('navigate', { auditLog: null }); }
function finishCloseDetails() { if (!detailOpen.value) selectedLog.value = null; }
watch(() => [draft.search, draft.actor], () => { if (!suppressTextFilter) textFilterScheduler.schedule(); }, { flush: 'sync' });
watch(() => JSON.stringify(keys.map(k => props.state[urlKey(k)] || '').concat([props.state.auditPage || '', props.state.auditAsOf || ''])), () => {
 textFilterScheduler.cancel(); suppressTextFilter = true; keys.forEach(k => draft[k] = String(props.state[urlKey(k)] || '')); suppressTextFilter = false;
 page.value = Math.max(1, Number(props.state.auditPage) || 1); cutoff.value = String(props.state.auditAsOf || ''); void loadLogs(page.value);
}, { immediate: true });
watch(() => props.state.auditLog, value => { void loadDetail(String(value || '')); }, { immediate: true });
watch(() => props.identityKey, () => { requestSequence++; detailRequestSequence++; optionsSequence++; items.value = []; selectedLog.value = null; total.value = 0; detailOpen.value = false; auditActionOptions.value = []; auditObjectTypeOptions.value = []; void loadLogs(1, true); void loadReferenceData(); });
onMounted(loadReferenceData);
onBeforeUnmount(() => { disposed = true; listController?.abort(); detailController?.abort(); optionsController?.abort(); requestSequence++; detailRequestSequence++; optionsSequence++; textFilterScheduler.cancel(); });
</script>
<template>
  <div ref="auditRoot" class="audit-board flex h-full min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-white" :aria-busy="loading">
    <span v-if="loading && initialLoadComplete" class="sr-only" role="status" aria-live="polite">操作日志更新中</span>
    <header class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3 px-5" :inert="initialLoading">
      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <Activity class="h-4 w-4 text-slate-600" />
          <h1 tabindex="-1" class="text-base font-semibold text-slate-900">操作日志</h1>
          <span v-if="!initialLoading" class="text-xs text-slate-400">{{ total }} 条</span>
        </div>
      </div>
      <button
        type="button"
        class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
        :disabled="loading"
        @click="loadLogs(page, true)"
      >
        <RefreshCw class="h-3.5 w-3.5" />
        {{ loading && initialLoadComplete ? "更新中" : "刷新" }}
      </button>
    </header>

    <form class="audit-filterbar" role="search" aria-label="筛选操作日志" :inert="initialLoading" @submit.prevent="applyFilters">
      <div class="audit-filter-grid">
        <label data-mj-field-surface class="audit-filter-input audit-filter-search">
          <span class="sr-only">搜索日志</span>
          <Search class="h-3.5 w-3.5" aria-hidden="true" />
          <input
            v-model="draft.search"
            type="search"
            aria-label="搜索操作内容或业务名称"
            placeholder="搜索操作内容或业务名称"
            autocomplete="off"
          />
        </label>
        <label data-mj-field-surface class="audit-filter-input">
          <span class="sr-only">操作人</span>
          <input
            v-model="draft.actor"
            type="search"
            aria-label="按操作人筛选"
            placeholder="操作人姓名"
            autocomplete="off"
          />
        </label>
        <ProductFilterSelect
          v-model="draft.objectType"
          class="audit-filter-select"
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
      <div class="audit-filter-dates">
        <span class="audit-filter-dates-label">操作日期</span>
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
      <button type="button" class="ml-1 font-semibold underline" @click="loadLogs(page, true)">重试</button>
    </div>

    <div v-table-pan class="audit-table-scroll min-h-0 flex-1 overflow-auto" tabindex="0" role="region" aria-label="操作日志表格，可横向滚动" @keydown.left.self.prevent="$event.currentTarget.scrollLeft -= 100" @keydown.right.self.prevent="$event.currentTarget.scrollLeft += 100">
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
            <td colspan="5"><LoadingState active compact label="正在加载操作日志..." /></td>
          </tr>
          <tr v-else-if="error && !items.length">
            <td colspan="5" class="h-32 px-4 text-center">
              <p class="text-sm text-red-600">{{ error }}</p>
              <button type="button" class="mt-3 inline-flex h-8 items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 text-xs font-medium text-red-700 hover:bg-red-50" @click="loadLogs(page, true)">
                <RefreshCw class="h-3.5 w-3.5" />重试
              </button>
            </td>
          </tr>
          <tr v-else-if="initialLoadComplete && !items.length">
            <td colspan="5" class="h-32 px-4 text-center text-sm text-slate-400">暂无符合条件的操作日志</td>
          </tr>
          <template v-else>
            <tr v-for="item in items" :key="item.id" class="cursor-pointer bg-white text-slate-700 hover:bg-slate-50" @click="rowOpen($event, item)">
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
                <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-200 hover:text-slate-700" :data-audit-log-id="item.id" :aria-label="`查看日志 ${item.id} 详情`" title="查看详情" @click.stop="openLog(item)">
                  <Eye class="h-4 w-4" />
                </button>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <footer v-if="!initialLoading" class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-500 px-5">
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

    <AuditDrawer :open="detailOpen" :suspended="suspended" labelled-by="audit-log-detail-title" :close-on-backdrop="true" @close="closeDetails" @after-leave="finishCloseDetails">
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
            <div class="grid grid-cols-1 gap-x-6 gap-y-4 grid-cols-2">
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

            <LoadingState v-if="detailLoading" active compact label="正在加载完整变更..." />

            <div v-else-if="detailError" class="mt-4 border-y border-red-200 bg-red-50 px-4 py-5 text-center">
              <p class="inline-flex items-center gap-2 text-sm text-red-700"><AlertCircle class="h-4 w-4" />{{ detailError }}</p>
              <button type="button" class="mt-3 inline-flex h-8 items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 text-xs font-medium text-red-700 hover:bg-red-100" @click="loadDetail(selectedLog.id)"><RefreshCw class="h-3.5 w-3.5" />重试</button>
            </div>

            <div v-else-if="isLegacyAuditLog(selectedLog)" class="mt-4 border-y border-amber-200 bg-amber-50 px-4 py-5">
              <p class="flex items-start gap-2 text-sm leading-6 text-amber-800"><AlertCircle class="mt-1 h-4 w-4 shrink-0" />旧日志未记录具体内容，无法还原本次操作的变化前后值。</p><p class="mt-3 whitespace-pre-wrap break-words text-sm leading-6 text-slate-700">{{ selectedLog.summary || "该历史记录没有内容摘要。" }}</p>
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
                  <div v-if="row.added.length || row.removed.length" class="grid grid-cols-1 gap-4 grid-cols-2">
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
                  <div v-else class="grid grid-cols-1 gap-3 grid-cols-2">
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
              <dl class="mt-3 grid grid-cols-1 gap-x-5 gap-y-3 rounded-md border border-slate-200 bg-white p-3 text-xs grid-cols-2">
                <div><dt class="text-slate-400">来源系统</dt><dd class="mt-1 text-slate-700">{{ sourceDisplay(selectedLog.sourceSystem) }}</dd></div>
                <div><dt class="text-slate-400">有效人员</dt><dd class="mt-1 break-all text-slate-700">{{ selectedLog.subjectName || selectedLog.subjectUserId || '历史记录未保存' }}</dd></div>
                <div><dt class="text-slate-400">代理操作者</dt><dd class="mt-1 break-all text-slate-700">{{ selectedLog.actorUserId !== selectedLog.subjectUserId ? actorDisplay(selectedLog) : '本人操作' }}</dd></div>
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
    </AuditDrawer>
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

.audit-log-detail-drawer { width: calc(var(--prototype-desktop-width) * 0.5); }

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
  transition: border-color .14s ease, box-shadow .14s ease;
}

.audit-filter-input:focus-within {
  border-color: var(--mj-field-focus-border, #60a5fa);
  box-shadow: var(--mj-field-focus-shadow, 0 0 0 3px rgb(96 165 250 / 13%));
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
@container(max-width:1000px) {
  .audit-filter-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .audit-filter-search { grid-column:1 / -1; }
  .audit-filter-clear { justify-self:start; }
}
</style>

<style>
.audit-board { min-height:0; min-width:0; flex:1 1 0; container-type:inline-size; }
.audit-board, .audit-log-detail-drawer { --spacing:4px; --text-xs:12px; --text-xs--line-height:16px; --text-sm:14px; --text-sm--line-height:20px; --text-base:16px; --text-base--line-height:24px; --radius-md:6px; --radius-lg:8px; font-size:14px; }
.audit-board .audit-table-scroll { scrollbar-width:thin; scrollbar-color:#cbd5e1 #f8fafc; }
.audit-board .audit-table-scroll::-webkit-scrollbar { width:8px; height:8px; }
.audit-board .audit-table-scroll::-webkit-scrollbar-thumb { background:#cbd5e1; border-radius:5px; }
.platform-detail-drawer-panel:has(.audit-log-detail-drawer) { width:calc(var(--prototype-desktop-width) * 0.5); max-width:calc(var(--prototype-desktop-width) - 32px); padding:0; gap:0; overflow:hidden; }
.audit-log-detail-drawer { width:100% !important; }
.audit-board .audit-filter-input input { box-shadow:none !important; outline:0 !important; border:0 !important; border-radius:0; padding:0; }
</style>
