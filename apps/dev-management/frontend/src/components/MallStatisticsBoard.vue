<script setup>
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, reactive, ref, watch } from "vue";
import { ChevronLeft, ChevronRight, ClipboardList, Download, Trash2, X } from "@lucide/vue";
import { loginSessionIdentityKey } from "@platform-ui";
import { loadLoginSession } from "@/session";
import { deleteMallStatistics, exportMallStatistics, listMallStatistics } from "@/api/dev-management";
import { downloadAttachmentFile } from "./product-development/attachment-preview.js";
import DevManagementDetailDrawer from "@/components/DevManagementDetailDrawer.vue";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import StatisticsTableFilter from "./StatisticsTableFilter.vue";
import { useDevManagementDirectories } from "@/data/useDevManagementDirectories";
import { contentSummary, emptyStatisticsFilters, formatStatisticsTime, parseStatisticsLocation, STATISTICS_PAGE_SIZE, STATISTICS_REVIEW_RESULTS, STATISTICS_STAGES,
  statisticsExportFilename, statisticsFilterError, statisticsLocation, statisticsQuery, statisticsSubmitterOptions } from "./mall-statistics.js";

const props = defineProps({ session: { type: Object, default: null } });
const emit = defineEmits(["navigate"]);
const filters = reactive(parseStatisticsLocation(window.location.href));
const data = ref(null);
const loadedCountKey = ref("");
const countKey = () => JSON.stringify(statisticsQuery({ ...filters, page: 1 }));
const filterCountState = computed(() => ({
  resultCount: loadedCountKey.value === countKey() && !validationError.value && !error.value ? data.value?.total ?? null : null,
  countsLoading: loading.value || !data.value && !error.value && !validationError.value,
  countsError: Boolean(error.value || validationError.value),
}));
const loading = ref(false);
const error = ref("");
const exporting = ref(false);
const exportError = ref("");
const exportStatus = ref("");
const detail = ref(null);
const detailOpen = ref(false);
const deleteTarget = ref(null);
const deleting = ref(false);
const deleteError = ref("");
const deleteRefreshRequired = ref(false);
const deleteStatus = ref("");
const statisticsRegion = ref(null);
const { employees, loadEmployees, employeeError } = useDevManagementDirectories();
let active = false;
let sequence = 0;
let inflight = null;
let inflightKey = "";
let detailTrigger = null;
let exportSequence = 0;
let deleteSequence = 0;

const validationError = computed(() => statisticsFilterError(filters));
const canDelete = computed(() => props.session?.canUseSystemAdmin === true);
const columnCount = computed(() => canDelete.value ? 10 : 9);
const canExport = computed(() => !loading.value && !validationError.value && !exporting.value && !deleting.value && !deleteRefreshRequired.value && (data.value?.total || 0) > 0);
const deleteMessage = computed(() => deleteTarget.value
  ? `需求编号：${deleteTarget.value.requirementNo}\n提交内容：${contentSummary(deleteTarget.value.submittedContent)}\n确认后，该条将从商城提议明细、数量及 Excel 导出中移除。需求本身和审核历史保留。`
  : "");
const submitterOptions = computed(() => statisticsSubmitterOptions(data.value?.submitters || [], employees.value));
const handlerOptions = computed(() => statisticsSubmitterOptions(data.value?.filterOptions?.handlers || [], employees.value, "handler"));
const reviewOptions = computed(() => (data.value?.filterOptions?.reviewResults || STATISTICS_REVIEW_RESULTS)
  .filter(value => STATISTICS_REVIEW_RESULTS.includes(value)).map(value => ({ value, label: value })));
const stageOptions = computed(() => (data.value?.filterOptions?.currentStages || STATISTICS_STAGES).map(value => ({ value, label: value })));
const filterMenus = new Map();
const chartSkeletonHeights = [[72, 44], [92, 58], [58, 32], [80, 52], [46, 26], [64, 38]];
const summary = computed(() => data.value?.summary || []);
const chartTotal = computed(() => summary.value.reduce((total, item) => total + item.count, 0));
const chartMax = computed(() => summary.value.reduce((max, item) => Math.max(max, item.count), 1));
const chartTicks = computed(() => [...new Set([chartMax.value, Math.floor(chartMax.value / 2), 0])]);
const visiblePages = computed(() => [...new Set([1, data.value?.totalPages || 1,
  (data.value?.page || 1) - 1, data.value?.page || 1, (data.value?.page || 1) + 1])]
  .filter(page => page > 0 && page <= (data.value?.totalPages || 1)).sort((a, b) => a - b));

function closeMenus(except) {
  for (const [field, component] of filterMenus) if (field !== except) component?.close();
}

async function exportExcel() {
  if (!active || !canExport.value) return;
  closeMenus();
  const request = ++exportSequence;
  const identity = loginSessionIdentityKey(loadLoginSession());
  const current = () => active && request === exportSequence && identity === loginSessionIdentityKey(loadLoginSession());
  const query = statisticsQuery(filters);
  exporting.value = true;
  exportError.value = "";
  exportStatus.value = "正在导出当前筛选的全部明细...";
  try {
    const response = await exportMallStatistics(query);
    if (!current()) return;
    if (!response.headers.get("Content-Type")?.startsWith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")) {
      throw new Error("导出文件格式异常，请重试");
    }
    const file = await response.blob();
    if (!current()) return;
    downloadAttachmentFile({ file, name: statisticsExportFilename(response.headers.get("Content-Disposition") || "") });
    exportStatus.value = "Excel 已生成，已开始下载";
  } catch (reason) {
    if (!current()) return;
    exportError.value = reason instanceof Error ? reason.message : "Excel 导出失败，请重试";
    exportStatus.value = "";
  } finally {
    if (request === exportSequence) {
      exporting.value = false;
      if (!current()) exportStatus.value = "";
    }
  }
}

async function load() {
  if (!active) return;
  if (validationError.value) { sequence += 1; loading.value = false; return; }
  const query = statisticsQuery(filters);
  const key = JSON.stringify(query);
  if (loading.value && inflightKey === key) return inflight;
  const request = ++sequence;
  const identity = loginSessionIdentityKey(loadLoginSession());
  const current = () => active && sequence === request && identity === loginSessionIdentityKey(loadLoginSession());
  loading.value = true;
  error.value = "";
  inflightKey = key;
  inflight = listMallStatistics({ ...query, includeFilterCounts: true });
  const requestedCountKey = countKey();
  try {
    const result = await inflight;
    if (!current()) return;
    data.value = result;
    loadedCountKey.value = requestedCountKey;
    deleteRefreshRequired.value = false;
    // An open detail is an immutable snapshot of the row the user opened.
  } catch (reason) {
    if (!current()) return;
    if (deleteRefreshRequired.value && reason?.status === 404 && filters.page > 1) {
      filters.page = 1; syncLocation();
      return load();
    }
    const message = reason instanceof Error ? reason.message : "商城提议统计加载失败";
    error.value = deleteRefreshRequired.value ? `删除已成功，统计更新失败：${message}` : message;
  } finally {
    if (sequence === request) { loading.value = false; inflight = null; }
  }
}

function syncLocation() {
  emit("navigate", statisticsLocation(window.location.href, filters));
}
function restoreFiltersFromLocation() {
  const url = new URL(window.location.href);
  Object.assign(filters, parseStatisticsLocation(url.href));
  if (url.searchParams.getAll("reviewResult").includes("历史未记录")) {
    window.history.replaceState(window.history.state, "", statisticsLocation(url.href, filters));
  }
}
function updateFilter(field, value) {
  if (deleting.value) return;
  if (field === "submitted" || field === "handled") Object.assign(filters, { [`${field}From`]: value.from, [`${field}To`]: value.to });
  else filters[field] = value;
  filters.page = 1;
  closeDetail();
  syncLocation();
  void load();
}
function resetFilters() {
  if (deleting.value) return;
  closeMenus(); Object.assign(filters, emptyStatisticsFilters());
  closeDetail(); syncLocation(); void load();
}
function goToPage(page) {
  if (deleting.value || loading.value || page < 1 || page > data.value.totalPages || page === data.value.page) return;
  filters.page = page; closeDetail(); syncLocation(); void load();
}
function restoreLocation() {
  if (!active || deleting.value || window.location.pathname.replace(/\/$/, "") !== "/dev-management/statistics") return;
  closeMenus(); restoreFiltersFromLocation();
  closeDetail(); void load();
}
function openDetail(item, event) {
  closeMenus();
  detailTrigger = event.currentTarget;
  detail.value = item; detailOpen.value = true;
}
function closeDetail() { detailOpen.value = false; }
function finishCloseDetail() {
  if (detailOpen.value) return;
  detail.value = null;
  if (active && !detailTrigger?.isConnected) nextTick(() => statisticsRegion.value?.focus({ preventScroll: true }));
  detailTrigger = null;
}
function processedSummary(item) { return item.reviewResult === "待审核" ? "—" : contentSummary(item.processedContent); }
function historicalValue(item, value) { return value || (item.reviewResult === "待审核" ? "—" : "历史未记录"); }
function requestDelete(item) {
  if (!active || !canDelete.value || deleting.value || loading.value || exporting.value) return;
  closeMenus(); deleteError.value = ""; deleteTarget.value = item;
}
function cancelDelete() {
  if (!deleting.value) { deleteTarget.value = null; deleteError.value = ""; }
}
async function confirmDelete() {
  if (!active || !canDelete.value || !deleteTarget.value || deleting.value) return;
  const target = deleteTarget.value;
  const request = ++deleteSequence;
  const identity = loginSessionIdentityKey(loadLoginSession());
  const current = () => active && request === deleteSequence && canDelete.value && identity === loginSessionIdentityKey(loadLoginSession());
  deleting.value = true; deleteError.value = ""; deleteStatus.value = "";
  try {
    await deleteMallStatistics(target.id);
    if (!current()) return;
    sequence += 1; exportSequence += 1;
    loading.value = false; inflight = null;
    deleteRefreshRequired.value = true;
    // Remove the confirmed row immediately, so a failed refresh cannot restore it.
    if (data.value) {
      const total = Math.max(0, data.value.total - 1);
      const summaries = (data.value.summary || []).map(item => item.submitterId === target.submitterId
        ? { ...item, count: Math.max(0, item.count - 1), approvedCount: Math.max(0, item.approvedCount - (target.reviewResult === "通过" ? 1 : 0)) } : item).filter(item => item.count > 0);
      const totalPages = Math.max(1, Math.ceil(total / (data.value.pageSize || STATISTICS_PAGE_SIZE)));
      data.value = { ...data.value, items: data.value.items.filter(item => item.id !== target.id), total, totalPages, summary: summaries, submitters: summaries };
      if (filters.page > totalPages) { filters.page = totalPages; syncLocation(); }
    }
    if (detail.value?.id === target.id) closeDetail();
    deleteTarget.value = null;
    deleteStatus.value = "统计记录已删除，需求和审核历史保留。";
    await load();
  } catch (reason) {
    if (!current()) return;
    deleteError.value = reason instanceof Error ? reason.message : "统计记录删除失败，请重试";
  } finally {
    if (request === deleteSequence) deleting.value = false;
  }
}
watch([() => loginSessionIdentityKey(props.session), () => props.session?.canUseSystemAdmin], () => {
  sequence += 1; exportSequence += 1; deleteSequence += 1;
  loading.value = false; inflight = null; exporting.value = false; deleting.value = false;
  deleteTarget.value = null; deleteError.value = ""; deleteStatus.value = "";
  deleteRefreshRequired.value = false; error.value = ""; exportError.value = ""; exportStatus.value = "";
  closeDetail();
  if (active) { data.value = null; void load(); }
});
defineExpose({
  hasPendingChanges: () => deleting.value,
  requestLeave: action => { if (deleting.value) return false; action?.(); return true; },
});
function activate() {
  if (active) return;
  active = true;
  restoreFiltersFromLocation();
  window.addEventListener("popstate", restoreLocation);
  void load();
  void loadEmployees().catch(() => {});
}
function deactivate() {
  closeMenus();
  active = false; sequence += 1; loading.value = false; inflight = null;
  exportSequence += 1; exporting.value = false; exportError.value = ""; exportStatus.value = "";
  deleteSequence += 1; deleting.value = false; deleteTarget.value = null; deleteError.value = "";
  closeDetail(); window.removeEventListener("popstate", restoreLocation);
}
onMounted(activate);
onActivated(activate);
onDeactivated(deactivate);
onBeforeUnmount(deactivate);
</script>

<template>
  <section ref="statisticsRegion" class="mall-statistics" aria-label="数据统计" tabindex="-1" data-ai-surface="mall-statistics">
    <div v-if="employeeError" class="statistics-directory-note" role="status">
      人员目录加载失败，仍可按姓名或 ID 搜索历史提交人及处理人。
      <button type="button" class="statistics-link" data-ai-action="statistics.people.retry" @click="loadEmployees({ force: true }).catch(() => {})">重试人员目录</button>
    </div>
    <div v-if="validationError" class="statistics-error" role="alert">{{ validationError }}</div>
    <div v-if="error" class="statistics-error" role="alert">
      <span>{{ error }}{{ data ? '；以下保留上次加载结果' : '' }}</span>
      <button type="button" class="statistics-button" data-ai-action="statistics.retry" :disabled="loading || deleting || !!validationError" @click="load">重试</button>
    </div>
      <p v-if="data && loading" class="statistics-refreshing" role="status">正在更新统计，以下为上次加载结果...</p>
      <p v-if="deleteStatus" class="statistics-directory-note" role="status">{{ deleteStatus }}</p>
      <section class="statistics-chart-card" aria-labelledby="statistics-chart-title" :aria-busy="loading">
        <div class="statistics-section-heading"><h2 id="statistics-chart-title">提议人 · 提议数量</h2><span v-if="data">共 {{ chartTotal }} 条提议</span></div>
        <ul id="statistics-chart-legend" class="statistics-chart-legend" aria-label="柱状图图例">
          <li><span class="statistics-legend-color" aria-hidden="true"></span>需求总数</li>
          <li><span class="statistics-legend-color statistics-legend-color--approved" aria-hidden="true"></span>通过数量</li>
        </ul>
        <div v-if="!data" class="statistics-chart-placeholder">
          <template v-if="loading">
            <div class="statistics-chart-layout statistics-chart-skeleton" aria-hidden="true">
              <div class="statistics-axis"><span>提议数量</span><div></div></div>
              <div class="statistics-skeleton-viewport">
                <div class="statistics-bars" :style="{ '--statistics-group-count': chartSkeletonHeights.length }">
                  <div v-for="(heights, index) in chartSkeletonHeights" :key="index" class="statistics-skeleton-column">
                    <div class="statistics-bar-area">
                      <span v-for="(height, barIndex) in heights" :key="barIndex" class="statistics-skeleton-bar" :style="{ height: `${height}%` }"></span>
                    </div>
                    <span class="statistics-bar-name"><span class="statistics-skeleton-name"></span></span>
                  </div>
                </div>
              </div>
            </div>
            <div class="statistics-chart-loading">
              <DevManagementLoadingState active compact class="statistics-chart-loading-label" label="正在加载提议数量..." />
            </div>
          </template>
          <p v-else class="statistics-chart-message" role="status">{{ validationError ? '请纠正表头筛选条件后加载图表' : '提议数量暂时无法加载，请重试' }}</p>
        </div>
        <div v-else-if="!summary.length" class="statistics-empty" role="status">暂无符合统计范围的商城提议</div>
        <div v-else class="statistics-chart-layout">
          <div class="statistics-axis" aria-hidden="true"><span>提议数量</span><div><span v-for="tick in chartTicks" :key="tick" :style="{ bottom: `${tick / chartMax * 100}%` }">{{ tick }}</span></div></div>
          <div class="statistics-chart-scroll" tabindex="0" aria-label="提议数量柱状图，可横向滚动" aria-describedby="statistics-chart-legend" data-ai-surface="statistics.chart">
            <ul class="statistics-bars" :style="{ '--statistics-group-count': summary.length }" aria-label="各提议人数量">
              <li v-for="item in summary" :key="item.submitterId" class="statistics-bar-column" :aria-label="`${item.submitterName}（${item.submitterId}）：需求总数 ${item.count}，通过数量 ${item.approvedCount}`" :data-submitter-id="item.submitterId">
                <div class="statistics-bar-area">
                  <div class="statistics-bar" role="img" title="需求总数" :aria-label="`需求总数：${item.count}`" :style="{ height: `${item.count / chartMax * 100}%` }"><span title="需求总数">{{ item.count }}</span></div>
                  <div class="statistics-bar statistics-bar--approved" role="img" title="通过数量" :aria-label="`通过数量：${item.approvedCount}`" :style="{ height: `${item.approvedCount / chartMax * 100}%` }"><span title="通过数量">{{ item.approvedCount }}</span></div>
                </div>
                <span class="statistics-bar-name" :title="`${item.submitterName}（${item.submitterId}）`">{{ item.submitterName }}</span>
              </li>
            </ul>
          </div>
        </div>
        <p v-if="summary.length || (!data && loading)" class="statistics-chart-caption">统计包含已删除需求 · 按总数从多到少排列 · 通过数量按当前轮审核结果统计</p>
      </section>
      <section class="statistics-list-card" aria-labelledby="statistics-list-title" :aria-busy="loading">
        <div class="statistics-section-heading">
          <h2 id="statistics-list-title">商城提议明细</h2>
          <div class="statistics-list-actions">
            <span id="statistics-date-note">北京时间，包含首尾日期</span>
            <button type="button" class="statistics-button" data-ai-action="statistics.export" title="导出当前筛选的全部明细，不受分页限制" :disabled="!canExport" :aria-busy="exporting" @click="exportExcel"><Download aria-hidden="true" />{{ exporting ? '正在导出...' : '导出 Excel' }}</button>
            <button type="button" class="statistics-button" data-ai-action="statistics.reset" :disabled="deleting" @click="resetFilters">重置筛选</button>
          </div>
        </div>
        <div v-if="exportError" class="statistics-error" role="alert">{{ exportError }}，可点击“导出 Excel”重试。</div>
        <p v-if="exportStatus" class="statistics-directory-note statistics-export-status" role="status">{{ exportStatus }}</p>
        <div class="statistics-table-scroll" tabindex="0" aria-label="商城提议明细表，可滚动">
          <table class="statistics-table">
            <caption class="sr-only">{{ data ? `${data.total} 条商城提议，第 ${data.page} 页` : '商城提议明细' }}</caption>
            <thead :inert="deleting || undefined"><tr>
              <th scope="col">序号</th>
              <th scope="col"><StatisticsTableFilter :ref="value => filterMenus.set('submitterId', value)" field="submitterId" v-bind="filterCountState" :facet="loadedCountKey === countKey() ? data?.filterCounts?.submitterId : null" label="提交人" searchable :model-value="filters.submitterId" :options="submitterOptions" @open="closeMenus('submitterId')" @change="updateFilter('submitterId', $event)" /></th>
              <th scope="col"><StatisticsTableFilter :ref="value => filterMenus.set('submitted', value)" field="submitted" v-bind="filterCountState" :facet="loadedCountKey === countKey() ? data?.filterCounts?.submitted : null" label="提交时间" date :model-value="{ from: filters.submittedFrom, to: filters.submittedTo }" @open="closeMenus('submitted')" @change="updateFilter('submitted', $event)" /></th>
              <th scope="col">提交内容</th>
              <th scope="col"><StatisticsTableFilter :ref="value => filterMenus.set('reviewResult', value)" field="reviewResult" v-bind="filterCountState" :facet="loadedCountKey === countKey() ? data?.filterCounts?.reviewResult : null" label="审核结果" :model-value="filters.reviewResult" :options="reviewOptions" @open="closeMenus('reviewResult')" @change="updateFilter('reviewResult', $event)" /></th>
              <th scope="col"><StatisticsTableFilter :ref="value => filterMenus.set('currentStage', value)" field="currentStage" v-bind="filterCountState" :facet="loadedCountKey === countKey() ? data?.filterCounts?.currentStage : null" label="当前需求阶段" :model-value="filters.currentStage" :options="stageOptions" @open="closeMenus('currentStage')" @change="updateFilter('currentStage', $event)" /></th>
              <th scope="col"><StatisticsTableFilter :ref="value => filterMenus.set('handlerId', value)" field="handlerId" v-bind="filterCountState" :facet="loadedCountKey === countKey() ? data?.filterCounts?.handlerId : null" label="处理人" searchable :model-value="filters.handlerId" :options="handlerOptions" @open="closeMenus('handlerId')" @change="updateFilter('handlerId', $event)" /></th>
              <th scope="col"><StatisticsTableFilter :ref="value => filterMenus.set('handled', value)" field="handled" v-bind="filterCountState" :facet="loadedCountKey === countKey() ? data?.filterCounts?.handled : null" label="处理时间" date :model-value="{ from: filters.handledFrom, to: filters.handledTo }" @open="closeMenus('handled')" @change="updateFilter('handled', $event)" /></th>
              <th scope="col">处理后的需求内容</th>
              <th v-if="canDelete" scope="col">操作</th>
            </tr></thead>
            <tbody>
              <tr v-for="(item, index) in data?.items || []" :key="item.id" :data-ai-entity-id="String(item.id)">
                <td>{{ (data.page - 1) * STATISTICS_PAGE_SIZE + index + 1 }}</td>
                <td :title="item.submitterId">{{ item.submitterName }}</td>
                <td class="statistics-time">{{ formatStatisticsTime(item.submittedAt) }}</td>
                <td><button type="button" class="statistics-content-button" :disabled="deleting" :title="contentSummary(item.submittedContent)" :aria-label="`查看提议明细：${item.requirementNo}`" data-ai-action="statistics.detail.open" @click="openDetail(item, $event)">{{ contentSummary(item.submittedContent) }}</button></td>
                <td><span class="statistics-result" :class="{ approved: item.reviewResult === '通过', rejected: item.reviewResult === '驳回' }" :title="item.rejectionReason || item.reviewResult">{{ item.reviewResult }}</span></td>
                <td>{{ item.currentStage }}<span v-if="item.isDeleted" class="statistics-deleted">已删除</span></td>
                <td :title="item.handlerId || ''">{{ historicalValue(item, item.handlerName) }}</td>
                <td class="statistics-time">{{ formatStatisticsTime(item.handledAt, historicalValue(item, null)) }}</td>
                <td><span class="statistics-content-preview" :title="processedSummary(item)">{{ processedSummary(item) }}</span></td>
                <td v-if="canDelete"><button type="button" class="statistics-button statistics-delete-button" :aria-label="`删除统计记录：${item.requirementNo}`" data-ai-action="statistics.delete.open" :disabled="loading || deleting || exporting" @click="requestDelete(item)"><Trash2 aria-hidden="true" />删除</button></td>
              </tr>
              <tr v-if="!data"><td :colspan="columnCount" class="statistics-empty">{{ validationError ? '请纠正表头筛选条件' : loading ? '正在加载商城提议明细...' : '统计加载失败，请重试或调整筛选条件' }}</td></tr>
              <tr v-else-if="!data.items.length"><td :colspan="columnCount" class="statistics-empty">当前筛选下暂无商城提议</td></tr>
            </tbody>
          </table>
        </div>
        <nav v-if="data" class="statistics-pagination" aria-label="提议明细分页">
          <span>共 {{ data.total }} 条，每页 {{ STATISTICS_PAGE_SIZE }} 条</span>
          <div>
            <button type="button" class="statistics-button" aria-label="上一页" data-ai-action="statistics.page.previous" :disabled="loading || deleting || data.page <= 1" @click="goToPage(data.page - 1)"><ChevronLeft aria-hidden="true" /></button>
            <button v-for="page in visiblePages" :key="page" type="button" class="statistics-button" :class="{ selected: page === data.page }" :aria-label="`第 ${page} 页`" :aria-current="page === data.page ? 'page' : undefined" :disabled="loading || deleting" @click="goToPage(page)">{{ page }}</button>
            <button type="button" class="statistics-button" aria-label="下一页" data-ai-action="statistics.page.next" :disabled="loading || deleting || data.page >= data.totalPages" @click="goToPage(data.page + 1)"><ChevronRight aria-hidden="true" /></button>
          </div>
        </nav>
      </section>
    <DevManagementDetailDrawer :open="detailOpen" aria-label="提议明细" @close="closeDetail" @after-leave="finishCloseDetail">
      <aside v-if="detail" class="statistics-detail" data-dev-management-layer-panel tabindex="-1">
        <header class="statistics-section-heading"><h2 class="statistics-detail-title"><span><ClipboardList aria-hidden="true" /></span>提议明细</h2><button type="button" class="statistics-button" aria-label="关闭提议明细" data-ai-action="statistics.detail.close" @click="closeDetail"><X aria-hidden="true" /></button></header>
        <div class="statistics-detail-body">
          <dl class="statistics-detail-meta">
            <dt>需求编号</dt><dd>{{ detail.requirementNo }}</dd><dt>提交人</dt><dd>{{ detail.submitterName }}（{{ detail.submitterId }}）</dd>
            <dt>提交时间</dt><dd>{{ formatStatisticsTime(detail.submittedAt) }}（北京时间）</dd>
            <dt>审核结果</dt><dd>{{ detail.reviewResult }}</dd><dt>当前需求阶段</dt><dd>{{ detail.currentStage }}<span v-if="detail.isDeleted" class="statistics-deleted">已删除</span></dd>
            <template v-if="detail.rejectionReason"><dt>驳回原因</dt><dd>{{ detail.rejectionReason }}</dd></template>
            <dt>处理人</dt><dd>{{ historicalValue(detail, detail.handlerName) }}</dd>
            <dt>处理时间</dt><dd>{{ formatStatisticsTime(detail.handledAt, historicalValue(detail, null)) }}</dd>
          </dl>
          <section v-for="section in [{ title: '首次提交内容', content: detail.submittedContent }, { title: '处理后的需求内容', content: detail.processedContent }]" :key="section.title" class="statistics-detail-content">
            <h3>{{ section.title }}</h3>
            <dl v-if="section.content"><dt>名称</dt><dd>{{ section.content.title || '未填写' }}</dd><dt>说明</dt><dd>{{ section.content.description || '未填写' }}</dd><dt>预期结果</dt><dd>{{ section.content.expectedOutcome || '未填写' }}</dd></dl>
            <p v-else>{{ section.title === '处理后的需求内容' && detail.reviewResult === '待审核' ? '尚未审核' : '历史未记录' }}</p>
          </section>
        </div>
      </aside>
    </DevManagementDetailDrawer>
    <UnsavedChangesDialog :open="!!deleteTarget" title="删除统计记录" :message="deleteMessage" cancel-text="取消" :confirm-text="deleting ? '正在删除...' : '确认删除'" confirm-action="statistics.delete.confirm" :busy="deleting" :error-message="deleteError" appearance="dev-management" fallback-focus-selector="[data-ai-surface='mall-statistics']" @cancel="cancelDelete" @confirm="confirmDelete" />
  </section>
</template>

<style scoped>
.mall-statistics { display: flex; flex: 1; flex-direction: column; gap: 12px; min-height: 0; min-width: 0; padding: 16px; overflow: auto; color: #202938; font-size: 13px; }
.statistics-section-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.statistics-button { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 32px; padding: 0 10px; border: 1px solid #e2e8f0; border-radius: 6px; background: white; color: #475569; font-size: 12px; cursor: pointer; white-space: nowrap; }
.statistics-button:hover:not(:disabled) { background: #f8fafc; color: #2563eb; }
.statistics-button:disabled { opacity: .5; cursor: default; }
.statistics-button svg { width: 14px; height: 14px; }
.statistics-delete-button { color: #dc2626; }
.statistics-delete-button:hover:not(:disabled) { color: #dc2626; background: #fef2f2; }
.statistics-deleted { display: inline-block; margin-left: 6px; padding: 0 6px; border-radius: 4px; background: #f1f5f9; color: #64748b; font-size: 12px; white-space: nowrap; }
.statistics-button.selected { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; }
.statistics-button:focus-visible, .statistics-content-button:focus-visible, .statistics-chart-scroll:focus-visible, .statistics-table-scroll:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.statistics-list-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 12px; align-items: center; color: #64748b; font-size: 12px; }
.statistics-export-status { padding: 8px 16px; }
.statistics-error { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 12px; border: 1px solid #fecaca; border-radius: 6px; background: #fef2f2; color: #b91c1c; }
.statistics-directory-note, .statistics-refreshing { color: #64748b; font-size: 12px; }
.statistics-link { color: #2563eb; text-decoration: underline; margin-left: 8px; }
.statistics-chart-card, .statistics-list-card { min-width: 0; flex-shrink: 0; border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden; background: #fff; }
.statistics-chart-card { --statistics-total-color: #2563eb; --statistics-approved-color: #15803d; --statistics-group-min-width: 100px; --statistics-bar-width: 32px; --statistics-bar-gap: 10px; --statistics-plot-height: 170px; --statistics-plot-top-space: 30px; --statistics-name-space: 34px; --statistics-skeleton-color: #e2e8f0; }
.statistics-section-heading { padding: 12px 16px; border-bottom: 1px solid #e2e8f0; }
.statistics-section-heading h2 { font-size: 14px; font-weight: 600; color: #0f172a; }
.statistics-section-heading > span { color: #64748b; font-size: 12px; }
.statistics-chart-legend { display: flex; flex-wrap: wrap; gap: 8px 20px; list-style: none; margin: 0; padding: 10px 16px 0; color: #475569; font-size: 12px; }
.statistics-chart-legend li { display: inline-flex; align-items: center; gap: 6px; }
.statistics-legend-color { width: 12px; height: 12px; border-radius: 2px; background: var(--statistics-total-color); }
.statistics-legend-color--approved { background: var(--statistics-approved-color); }
.statistics-chart-layout { display: flex; min-width: 0; padding: var(--statistics-plot-top-space) 16px 0; }
.statistics-axis { width: 58px; flex-shrink: 0; font-size: 12px; color: #64748b; }
.statistics-axis > span { position: relative; top: -24px; }
.statistics-axis > div { position: relative; height: var(--statistics-plot-height); }
.statistics-axis > div > span { position: absolute; right: 12px; transform: translateY(50%); font-variant-numeric: tabular-nums; }
.statistics-chart-scroll { min-width: 0; flex: 1; overflow-x: auto; padding-top: 24px; margin-top: -24px; }
.statistics-bars { display: flex; min-width: calc(var(--statistics-group-count) * var(--statistics-group-min-width)); list-style: none; margin: 0; padding: 0; background: repeating-linear-gradient(to top, transparent 0, transparent 84px, #f1f5f9 84px, #f1f5f9 85px) 0 0 / 100% var(--statistics-plot-height) no-repeat; }
.statistics-bar-column, .statistics-skeleton-column { min-width: var(--statistics-group-min-width); flex: 1; text-align: center; }
.statistics-bar-area { display: flex; align-items: flex-end; justify-content: center; gap: var(--statistics-bar-gap); height: var(--statistics-plot-height); border-bottom: 1px solid #cbd5e1; }
.statistics-bar { position: relative; width: var(--statistics-bar-width); background: var(--statistics-total-color); border-radius: 3px 3px 0 0; }
.statistics-bar--approved { background: var(--statistics-approved-color); }
.statistics-bar > span { position: absolute; width: 100%; top: -22px; left: 0; font-variant-numeric: tabular-nums; font-weight: 600; color: #334155; }
.statistics-bar-name { display: block; max-width: 95px; padding: 8px 5px; margin: 0 auto; overflow-wrap: anywhere; font-size: 12px; }
.statistics-chart-caption { padding: 2px 16px 10px 74px; color: #64748b; font-size: 12px; }
.statistics-chart-placeholder { position: relative; min-height: calc(var(--statistics-plot-top-space) + var(--statistics-plot-height) + var(--statistics-name-space)); }
.statistics-chart-skeleton { animation: statistics-chart-loading-pulse 1.6s ease-in-out infinite; }
.statistics-skeleton-viewport { min-width: 0; flex: 1; overflow: hidden; }
.statistics-skeleton-bar { width: var(--statistics-bar-width); border-radius: 3px 3px 0 0; background: var(--statistics-skeleton-color); }
.statistics-skeleton-name { display: inline-block; width: 48px; height: 8px; border-radius: 4px; background: var(--statistics-skeleton-color); }
.statistics-chart-loading, .statistics-chart-message { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; }
.statistics-chart-loading { pointer-events: none; }
.statistics-chart-loading-label { min-height: 0; flex: 0 1 auto; padding: 6px 12px; border-radius: 6px; background: rgb(255 255 255 / 92%); }
.statistics-chart-message { padding: 16px; color: #64748b; text-align: center; }
@keyframes statistics-chart-loading-pulse { 0%, 100% { opacity: .45; } 50% { opacity: .85; } }
@media (prefers-reduced-motion: reduce) { .statistics-chart-skeleton { animation: none; } }
.statistics-table-scroll { max-height: 460px; overflow: auto; }
.statistics-table { border-collapse: separate; border-spacing: 0; width: 100%; min-width: 1440px; font-size: 12px; }
.statistics-table th { position: sticky; top: 0; z-index: 1; background: #f1f5f9; color: #475569; font-weight: 600; text-align: left; white-space: nowrap; }
.statistics-table th, .statistics-table td { padding: 10px 12px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }
.statistics-table th { padding: 6px 8px; vertical-align: middle; }
.statistics-table tbody tr:nth-child(even) { background: #f8fafc; }
.statistics-table tbody tr:hover { background: #eff6ff; }
.statistics-table td:nth-child(4), .statistics-table td:nth-child(9) { width: 280px; min-width: 230px; max-width: 300px; }
.statistics-time { white-space: nowrap; font-variant-numeric: tabular-nums; }
.statistics-content-button, .statistics-content-preview { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; text-align: left; }
.statistics-content-button { color: #2563eb; cursor: pointer; }
.statistics-content-button:hover { text-decoration: underline; }
.statistics-result { display: inline-block; padding: 2px 6px; border-radius: 4px; background: #f1f5f9; color: #475569; white-space: nowrap; }
.statistics-result.approved { background: #ecfdf5; color: #15803d; }
.statistics-result.rejected { background: #fef2f2; color: #b91c1c; }
.statistics-empty { padding: 32px 16px !important; text-align: center; color: #64748b; }
.statistics-pagination { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 16px; color: #64748b; font-size: 12px; }
.statistics-pagination > div { display: flex; gap: 6px; }
.statistics-detail { display: flex; flex-direction: column; position: absolute; right: 0; top: 0; width: calc(var(--platform-layout-width, 100vw) * 0.5); height: 100%; background: #fff; box-shadow: -8px 0 32px rgb(15 23 42 / 8%); }
.statistics-detail-body { flex: 1; min-height: 0; overflow: auto; padding: 20px; background: #f1f5f9; }
.statistics-detail-title { display: flex; align-items: center; gap: 10px; }
.statistics-detail-title > span { display: flex; align-items: center; justify-content: center; width: 40px; height: 40px; border-radius: 50%; background: #eff6ff; color: #2563eb; }
.statistics-detail-title svg { width: 20px; height: 20px; }
.statistics-detail-meta { display: grid; grid-template-columns: 110px minmax(0, 1fr); gap: 10px; font-size: 14px; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; padding: 16px; }
.statistics-detail dt { color: #64748b; font-size: 12px; }
.statistics-detail dd { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.statistics-detail-content { margin-top: 20px; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; background: #fff; }
.statistics-detail-content h3 { font-size: 14px; font-weight: 600; margin-bottom: 14px; padding-left: 8px; border-left: 3px solid #2563eb; }
.statistics-detail-content dt { margin: 12px 0 4px; font-size: 12px; }
.statistics-detail-content dd { font-size: 14px; }
</style>
