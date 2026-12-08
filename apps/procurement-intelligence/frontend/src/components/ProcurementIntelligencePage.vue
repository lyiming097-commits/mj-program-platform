<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  ExternalLink,
  FileText,
  LoaderCircle,
  RefreshCw,
  RotateCcw,
  Search,
  Target,
  X,
} from "@lucide/vue";

import { apiGet } from "@/api";

const PAGE_SIZE = 20;
const LECAI_DETAIL_BASE_URL = "https://bx.lecaiyun.com/bx-index/pure/announcement-detail/";
const rows = ref([]);
const loading = ref(true);
const errorMessage = ref("");
const page = ref(1);
const total = ref(0);
const totalPages = ref(1);
const selectedItem = ref(null);
const detailLoading = ref(false);
const detailError = ref("");
const copiedUrlKey = ref("");
const summary = reactive({ total: 0, forecast: 0, notice: 0, result: 0, latestImportAt: "" });
const filterOptions = reactive({ secondAnnTypes: [], provinces: [], subscriptionNames: [], releasedYears: [] });
const filters = reactive({
  search: "",
  title: "",
  firstAnnType: "",
  secondAnnType: "",
  province: "",
  subscriptionName: "",
  releasedYear: "",
  releasedMonth: "",
  releasedDay: "",
});

let requestSequence = 0;
let searchTimer = null;
let copyTimer = null;

const monthOptions = Array.from({ length: 12 }, (_, index) => String(index + 1));
const dayOptions = computed(() => {
  if (!filters.releasedMonth) return [];
  const year = Number(filters.releasedYear || 2024);
  const month = Number(filters.releasedMonth);
  const days = new Date(year, month, 0).getDate();
  return Array.from({ length: days }, (_, index) => String(index + 1));
});
const visiblePages = computed(() => {
  const candidates = new Set([1, totalPages.value, page.value - 1, page.value, page.value + 1]);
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
const hasFilters = computed(() => Boolean(
  filters.search.trim() || filters.title.trim() || filters.firstAnnType || filters.secondAnnType
    || filters.province || filters.subscriptionName || filters.releasedYear
    || filters.releasedMonth || filters.releasedDay
));
const detailRows = computed(() => {
  const item = selectedItem.value;
  if (!item) return [];
  return [
    { key: "title", label: "标题", value: displayTitle(item), wide: true },
    { key: "type", label: "公告类型", value: typeText(item) },
    { key: "province", label: "省份", value: item.provinceName || "-" },
    { key: "released", label: "发布时间", value: formatDateTime(item.releasedTime) },
    { key: "group", label: "来源分组", value: item.subscriptionName || "-" },
    { key: "content", label: "正文", value: item.content || "-", wide: true, multiline: true },
  ];
});

function normalizeStrings(value) {
  return [...new Set((Array.isArray(value) ? value : []).map((item) => String(item || "").trim()).filter(Boolean))];
}

function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date).replaceAll("/", "-");
}

function formatDate(value) {
  const formatted = formatDateTime(value);
  return formatted === "-" ? formatted : formatted.slice(0, 10);
}

function formatAmount(value) {
  const amount = Number(value);
  if (!Number.isFinite(amount) || amount <= 0) return "-";
  if (amount >= 10000) {
    return `${new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(amount / 10000)} 万元`;
  }
  return `${new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(amount)} 元`;
}

function displayTitle(item) {
  return item?.title || item?.projectName || item?.projectCode || "未命名公告";
}

function typeText(item) {
  return [item?.firstAnnTypeName, item?.secondAnnTypeName].filter(Boolean).join(" / ") || "-";
}

function typeClass(value) {
  if (value === "采购预告") return "type-forecast";
  if (value === "采购结果") return "type-result";
  return "type-notice";
}

function safeUrl(value) {
  try {
    const target = new URL(String(value || ""));
    return ["http:", "https:"].includes(target.protocol) ? target.href : "";
  } catch {
    return "";
  }
}

function sourceUrl(item) {
  return safeUrl(item?.announcementUrl);
}

function lecaiUrl(item) {
  const announcementId = String(item?.announcementId || "").trim();
  return announcementId ? `${LECAI_DETAIL_BASE_URL}${encodeURIComponent(announcementId)}` : "";
}

async function copyUrl(value, key) {
  const url = safeUrl(value);
  if (!url) return;
  window.clearTimeout(copyTimer);
  try {
    await navigator.clipboard.writeText(url);
    copiedUrlKey.value = key;
    copyTimer = window.setTimeout(() => { copiedUrlKey.value = ""; }, 1600);
  } catch {
    copiedUrlKey.value = "";
  }
}

async function loadRows() {
  const sequence = ++requestSequence;
  loading.value = true;
  errorMessage.value = "";
  try {
    const data = await apiGet("/api/procurement-intelligence/announcements", {
      page: page.value,
      pageSize: PAGE_SIZE,
      search: filters.search.trim(),
      title: filters.title.trim(),
      firstAnnType: filters.firstAnnType,
      secondAnnType: filters.secondAnnType,
      province: filters.province,
      subscriptionName: filters.subscriptionName,
      releasedYear: filters.releasedYear,
      releasedMonth: filters.releasedMonth,
      releasedDay: filters.releasedDay,
    });
    if (sequence !== requestSequence) return;
    rows.value = Array.isArray(data?.items) ? data.items : [];
    page.value = Number(data?.page || 1);
    total.value = Number(data?.total || 0);
    totalPages.value = Math.max(1, Number(data?.totalPages || 1));
    Object.assign(summary, data?.summary || {});
    filterOptions.secondAnnTypes = normalizeStrings(data?.filterOptions?.secondAnnTypes);
    filterOptions.provinces = normalizeStrings(data?.filterOptions?.provinces);
    filterOptions.subscriptionNames = normalizeStrings(data?.filterOptions?.subscriptionNames);
    filterOptions.releasedYears = normalizeStrings(data?.filterOptions?.releasedYears);
  } catch (error) {
    if (sequence !== requestSequence) return;
    rows.value = [];
    errorMessage.value = error instanceof Error ? error.message : "情报列表加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

function applyFilters() {
  page.value = 1;
  loadRows();
}

function scheduleSearch() {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(applyFilters, 260);
}

function onFirstTypeChange() {
  filters.secondAnnType = "";
  applyFilters();
}

function onYearChange() {
  filters.releasedMonth = "";
  filters.releasedDay = "";
  applyFilters();
}

function onMonthChange() {
  filters.releasedDay = "";
  applyFilters();
}

function resetFilters() {
  Object.assign(filters, {
    search: "",
    title: "",
    firstAnnType: "",
    secondAnnType: "",
    province: "",
    subscriptionName: "",
    releasedYear: "",
    releasedMonth: "",
    releasedDay: "",
  });
  applyFilters();
}

function goToPage(value) {
  const nextPage = Math.min(totalPages.value, Math.max(1, Number(value || 1)));
  if (nextPage === page.value) return;
  page.value = nextPage;
  loadRows();
}

async function openDetail(row) {
  selectedItem.value = row;
  detailLoading.value = true;
  detailError.value = "";
  try {
    const data = await apiGet(`/api/procurement-intelligence/announcements/${encodeURIComponent(row.announcementId)}`);
    selectedItem.value = data?.item || row;
  } catch (error) {
    detailError.value = error instanceof Error ? error.message : "公告详情加载失败";
  } finally {
    detailLoading.value = false;
  }
}

function closeDetail() {
  selectedItem.value = null;
  detailError.value = "";
  copiedUrlKey.value = "";
}

function handleKeydown(event) {
  if (event.key === "Escape" && selectedItem.value) closeDetail();
}

onMounted(() => {
  window.addEventListener("keydown", handleKeydown);
  loadRows();
});

onBeforeUnmount(() => {
  window.clearTimeout(searchTimer);
  window.clearTimeout(copyTimer);
  window.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <main class="intel-page">
    <section class="intel-panel">
      <header class="panel-toolbar">
        <div class="toolbar-heading">
          <div class="heading-line">
            <h1>招采情报</h1>
            <span>{{ summary.total.toLocaleString("zh-CN") }}</span>
          </div>
          <p>采购预公告、采购公告、采购结果 · 最新同步 {{ formatDateTime(summary.latestImportAt) }}</p>
        </div>
        <div class="toolbar-actions">
          <label class="toolbar-search">
            <Search class="h-3.5 w-3.5" />
            <input v-model="filters.search" type="search" placeholder="搜索标题、采购人、项目编号..." @input="scheduleSearch" />
            <button v-if="filters.search" type="button" aria-label="清除搜索" @click="filters.search = ''; applyFilters()"><X class="h-3.5 w-3.5" /></button>
          </label>
          <button v-if="hasFilters" type="button" class="reset-button" @click="resetFilters"><X class="h-4 w-4" />重置</button>
          <button type="button" class="refresh-button" :disabled="loading" @click="loadRows">
            <RefreshCw :class="['h-4 w-4', loading ? 'animate-spin' : '']" />{{ loading ? "加载中" : "刷新" }}
          </button>
        </div>
      </header>

      <div v-if="errorMessage" class="error-banner" role="alert">
        <span>{{ errorMessage }}</span>
        <button type="button" @click="loadRows"><RotateCcw class="h-3.5 w-3.5" />重试</button>
      </div>

      <div class="table-region">
        <div v-if="loading && !rows.length" class="empty-state" role="status">
          <LoaderCircle class="h-5 w-5 animate-spin" />招采情报加载中...
        </div>
        <div v-else-if="!rows.length" class="empty-state">
          <FileText class="h-6 w-6" />暂无招采情报
        </div>
        <div v-else class="table-scroll">
          <table class="intel-table">
            <colgroup>
              <col class="seq-col" />
              <col class="date-col" />
              <col class="title-col" />
              <col class="type-col" />
              <col class="province-col" />
              <col class="group-col" />
              <col class="purchaser-col" />
              <col class="action-col" />
            </colgroup>
            <thead>
              <tr class="column-row">
                <th class="sticky-left">序号</th>
                <th>发布时间</th>
                <th>标题</th>
                <th>公告类型</th>
                <th>省份</th>
                <th>来源分组</th>
                <th>采购单位</th>
                <th class="sticky-right">操作</th>
              </tr>
              <tr class="filter-row">
                <th class="sticky-left"></th>
                <th>
                  <div class="date-filters">
                    <select v-model="filters.releasedYear" aria-label="发布年份" @change="onYearChange">
                      <option value="">年</option>
                      <option v-for="item in filterOptions.releasedYears" :key="item" :value="item">{{ item }}</option>
                    </select>
                    <select v-model="filters.releasedMonth" aria-label="发布月份" :disabled="!filters.releasedYear" @change="onMonthChange">
                      <option value="">月</option>
                      <option v-for="item in monthOptions" :key="item" :value="item">{{ item }}</option>
                    </select>
                    <select v-model="filters.releasedDay" aria-label="发布日期" :disabled="!filters.releasedMonth" @change="applyFilters">
                      <option value="">日</option>
                      <option v-for="item in dayOptions" :key="item" :value="item">{{ item }}</option>
                    </select>
                  </div>
                </th>
                <th>
                  <label class="column-search">
                    <Search class="h-3 w-3" />
                    <input v-model="filters.title" type="search" placeholder="搜索标题" @input="scheduleSearch" />
                    <button v-if="filters.title" type="button" aria-label="清除标题搜索" @click="filters.title = ''; applyFilters()"><X class="h-3 w-3" /></button>
                  </label>
                </th>
                <th>
                  <div class="type-filters">
                    <select v-model="filters.firstAnnType" aria-label="一级公告类型" @change="onFirstTypeChange">
                      <option value="">一级</option>
                      <option value="采购预告">采购预告</option>
                      <option value="采购公告">采购公告</option>
                      <option value="采购结果">采购结果</option>
                    </select>
                    <select v-model="filters.secondAnnType" aria-label="二级公告类型" :disabled="!filters.firstAnnType" @change="applyFilters">
                      <option value="">二级</option>
                      <option v-for="item in filterOptions.secondAnnTypes" :key="item" :value="item">{{ item }}</option>
                    </select>
                  </div>
                </th>
                <th>
                  <select v-model="filters.province" class="full-filter" aria-label="省份" @change="applyFilters">
                    <option value="">省份</option>
                    <option v-for="item in filterOptions.provinces" :key="item" :value="item">{{ item }}</option>
                  </select>
                </th>
                <th>
                  <select v-model="filters.subscriptionName" class="full-filter" aria-label="来源分组" @change="applyFilters">
                    <option value="">来源分组</option>
                    <option v-for="item in filterOptions.subscriptionNames" :key="item" :value="item">{{ item }}</option>
                  </select>
                </th>
                <th><span class="filter-placeholder">-</span></th>
                <th class="sticky-right"><span class="website-label">网站</span></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(item, index) in rows" :key="item.announcementId" tabindex="0" @click="openDetail(item)" @keydown.enter="openDetail(item)">
                <td class="seq-cell sticky-left">{{ (page - 1) * PAGE_SIZE + index + 1 }}</td>
                <td class="date-cell">{{ formatDate(item.releasedTime) }}</td>
                <td><button type="button" class="title-button" @click.stop="openDetail(item)">{{ displayTitle(item) }}</button></td>
                <td>
                  <div class="type-cell" :title="typeText(item)">
                    <span :class="['type-badge', typeClass(item.firstAnnTypeName)]">{{ item.firstAnnTypeName || "-" }}</span>
                    <span class="second-type-badge">{{ item.secondAnnTypeName || "-" }}</span>
                  </div>
                </td>
                <td class="center-cell">{{ item.provinceName || "-" }}</td>
                <td class="center-cell"><span class="group-badge">{{ item.subscriptionName || "-" }}</span></td>
                <td><div class="line-clamp" :title="item.purchaserOrgName || '-'">{{ item.purchaserOrgName || "-" }}</div></td>
                <td class="sticky-right action-cell">
                  <div class="website-actions">
                    <a v-if="sourceUrl(item)" :href="sourceUrl(item)" target="_blank" rel="noopener noreferrer" class="source-link" @click.stop><ExternalLink class="h-3 w-3" />源网址</a>
                    <span v-else class="disabled-link">源网址</span>
                    <a v-if="lecaiUrl(item)" :href="lecaiUrl(item)" target="_blank" rel="noopener noreferrer" class="lecai-link" @click.stop><ExternalLink class="h-3 w-3" />乐采</a>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>

          <div class="mobile-list">
            <article v-for="item in rows" :key="`mobile-${item.announcementId}`" class="mobile-item" @click="openDetail(item)">
              <div class="mobile-meta"><strong>{{ formatDate(item.releasedTime) }}</strong><span>{{ item.provinceName || "-" }}</span></div>
              <h2>{{ displayTitle(item) }}</h2>
              <div class="mobile-badges"><span :class="['type-badge', typeClass(item.firstAnnTypeName)]">{{ item.firstAnnTypeName || "-" }}</span><span class="second-type-badge">{{ item.secondAnnTypeName || "-" }}</span><span class="group-badge">{{ item.subscriptionName || "-" }}</span></div>
              <p>{{ item.purchaserOrgName || "-" }}</p>
            </article>
          </div>
        </div>
      </div>

      <footer class="pagination-bar">
        <div>共 <strong>{{ total.toLocaleString("zh-CN") }}</strong> 条 · 每页 {{ PAGE_SIZE }} 条</div>
        <nav class="page-controls" aria-label="分页">
          <button type="button" aria-label="上一页" :disabled="page <= 1 || loading" @click="goToPage(page - 1)"><ChevronLeft class="h-4 w-4" /><span>上一页</span></button>
          <template v-for="item in visiblePages" :key="item">
            <span v-if="String(item).startsWith('ellipsis')" class="page-ellipsis">...</span>
            <button v-else type="button" :class="{ active: page === item }" :disabled="loading" @click="goToPage(item)">{{ item }}</button>
          </template>
          <button type="button" aria-label="下一页" :disabled="page >= totalPages || loading" @click="goToPage(page + 1)"><span>下一页</span><ChevronRight class="h-4 w-4" /></button>
        </nav>
      </footer>
    </section>

    <div v-if="selectedItem" class="detail-layer" role="presentation" v-backdrop-dismiss="closeDetail">
      <aside class="detail-drawer" role="dialog" aria-modal="true" aria-label="招采情报详情">
        <header class="detail-header">
          <div class="detail-title">
            <span class="target-icon"><Target class="h-5 w-5" /></span>
            <div>
              <h2 :title="displayTitle(selectedItem)">{{ displayTitle(selectedItem) }}</h2>
              <p>{{ typeText(selectedItem) }}</p>
            </div>
          </div>
          <button type="button" class="close-button" aria-label="关闭详情" @click="closeDetail"><X class="h-5 w-5" /></button>
        </header>

        <div class="detail-body">
          <div v-if="detailLoading" class="detail-state"><LoaderCircle class="h-5 w-5 animate-spin" />正在加载详情...</div>
          <div v-else-if="detailError" class="detail-error">{{ detailError }}</div>
          <div v-else class="detail-card">
            <div class="detail-grid">
              <section v-for="row in detailRows" :key="row.key" :class="['detail-field', { wide: row.wide }]">
                <h3>{{ row.label }}</h3>
                <p :class="{ multiline: row.multiline }" :title="row.multiline ? '' : row.value">{{ row.value || "-" }}</p>
              </section>
            </div>
            <div class="url-grid">
              <section class="url-field">
                <div class="url-copy"><div><h3>源网址</h3><p :title="sourceUrl(selectedItem)">{{ sourceUrl(selectedItem) || "-" }}</p></div><div class="url-buttons"><button type="button" :disabled="!sourceUrl(selectedItem)" @click="copyUrl(sourceUrl(selectedItem), 'source')"><Check v-if="copiedUrlKey === 'source'" class="h-3.5 w-3.5" /><Copy v-else class="h-3.5 w-3.5" />{{ copiedUrlKey === "source" ? "复制成功" : "复制网址" }}</button><a v-if="sourceUrl(selectedItem)" :href="sourceUrl(selectedItem)" target="_blank" rel="noopener noreferrer"><ExternalLink class="h-3.5 w-3.5" />打开网站</a></div></div>
              </section>
              <section class="url-field lecai-url-field">
                <div class="url-copy"><div><h3>乐采</h3><p :title="lecaiUrl(selectedItem)">{{ lecaiUrl(selectedItem) || "-" }}</p></div><div class="url-buttons"><button type="button" :disabled="!lecaiUrl(selectedItem)" @click="copyUrl(lecaiUrl(selectedItem), 'lecai')"><Check v-if="copiedUrlKey === 'lecai'" class="h-3.5 w-3.5" /><Copy v-else class="h-3.5 w-3.5" />{{ copiedUrlKey === "lecai" ? "复制成功" : "复制网址" }}</button><a v-if="lecaiUrl(selectedItem)" :href="lecaiUrl(selectedItem)" target="_blank" rel="noopener noreferrer"><ExternalLink class="h-3.5 w-3.5" />打开网站</a></div></div>
              </section>
            </div>
          </div>
        </div>

        <footer class="detail-footer">
          <span>来源：{{ selectedItem.source || "乐采" }} / {{ selectedItem.subscriptionName || "-" }}</span>
          <div>
            <a v-if="sourceUrl(selectedItem)" :href="sourceUrl(selectedItem)" target="_blank" rel="noopener noreferrer" class="footer-source"><ExternalLink class="h-4 w-4" />查看源网址</a>
            <a :href="lecaiUrl(selectedItem)" target="_blank" rel="noopener noreferrer" class="footer-lecai"><ExternalLink class="h-4 w-4" />查看乐采</a>
          </div>
        </footer>
      </aside>
    </div>
  </main>
</template>

<style scoped>
.intel-page { min-width: 0; min-height: 0; flex: 1; overflow: hidden; background: #f5f7fa; padding: 12px; color: #334155; }
.intel-panel { display: flex; width: 100%; height: 100%; min-height: 0; flex-direction: column; overflow: hidden; border: 1px solid #d9e1ea; border-radius: 8px; background: #fff; box-shadow: 0 1px 3px rgb(15 23 42 / 5%); }
.panel-toolbar { display: flex; min-height: 54px; flex-shrink: 0; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid #dbe3ec; padding: 8px 12px; }
.toolbar-heading { min-width: 0; }.heading-line { display: flex; align-items: center; gap: 8px; }.heading-line h1 { margin: 0; color: #1e293b; font-size: 14px; font-weight: 700; line-height: 20px; }.heading-line span { border-radius: 9px; background: #e8edf3; padding: 1px 7px; color: #475569; font-size: 11px; font-weight: 800; }.toolbar-heading p { margin: 2px 0 0; color: #64748b; font-size: 11px; line-height: 16px; }
.toolbar-actions { display: flex; min-width: 0; flex-shrink: 0; align-items: center; gap: 8px; }.toolbar-search { display: flex; width: 260px; height: 32px; align-items: center; gap: 7px; border: 1px solid #dbe3ec; border-radius: 6px; background: #fff; padding: 0 9px; color: #94a3b8; }.toolbar-search:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 2px #dbeafe; }.toolbar-search input { min-width: 0; flex: 1; border: 0; outline: 0; color: #1e293b; font-size: 12px; font-weight: 600; }.toolbar-search button { display: inline-flex; border: 0; background: transparent; padding: 0; color: #94a3b8; cursor: pointer; }
.reset-button, .refresh-button, .error-banner button { display: inline-flex; height: 32px; align-items: center; justify-content: center; gap: 6px; border: 1px solid; border-radius: 6px; padding: 0 11px; font-size: 12px; font-weight: 700; cursor: pointer; }.reset-button { border-color: #f59e0b; background: #f59e0b; color: #fff; }.refresh-button { border-color: #2563eb; background: #2563eb; color: #fff; }.refresh-button:hover { background: #1d4ed8; }.refresh-button:disabled { cursor: wait; opacity: .6; }
.error-banner { display: flex; flex-shrink: 0; align-items: center; justify-content: space-between; border: 1px solid #fecaca; background: #fef2f2; padding: 7px 12px; color: #dc2626; font-size: 12px; }.error-banner button { height: 26px; border-color: #fecaca; background: #fff; color: #dc2626; }
.table-region { min-height: 0; flex: 1; overflow: hidden; }.table-scroll { height: 100%; overflow: auto; scrollbar-width: thin; }.empty-state { display: flex; height: 100%; min-height: 200px; align-items: center; justify-content: center; gap: 8px; color: #64748b; font-size: 13px; }
.intel-table { width: 100%; min-width: 1378px; table-layout: fixed; border-collapse: separate; border-spacing: 0; user-select: none; }.seq-col { width: 48px; }.date-col { width: 190px; }.title-col { width: 360px; }.type-col { width: 200px; }.province-col { width: 100px; }.group-col { width: 120px; }.purchaser-col { width: 220px; }.action-col { width: 140px; }
.intel-table thead { position: sticky; z-index: 30; top: 0; }.intel-table th { border-right: 1px solid #edf1f5; border-bottom: 1px solid #e5eaf0; text-align: center; }.column-row th { height: 37px; background: #f8fafc; padding: 6px 10px; color: #475569; font-size: 12px; font-weight: 700; }.filter-row th { height: 38px; background: #fff; padding: 5px 9px; }.intel-table td { height: 62px; border-right: 1px solid #f0f3f7; border-bottom: 1px solid #edf1f5; background: #fff; padding: 8px 10px; color: #475569; font-size: 12px; line-height: 19px; vertical-align: middle; }.intel-table tbody tr { cursor: pointer; }.intel-table tbody tr:hover td, .intel-table tbody tr:focus td { background: #eff6ff; outline: 0; }
.sticky-left { position: sticky; z-index: 20; left: 0; background: #fff !important; box-shadow: 4px 0 12px -7px rgb(15 23 42 / 22%); }.column-row .sticky-left { z-index: 42; background: #f8fafc !important; }.filter-row .sticky-left { z-index: 41; }.sticky-right { position: sticky; z-index: 20; right: 0; background: #fff !important; box-shadow: -4px 0 12px -7px rgb(15 23 42 / 24%); }.column-row .sticky-right { z-index: 42; background: #f8fafc !important; }.filter-row .sticky-right { z-index: 41; }
.date-filters, .type-filters { display: grid; gap: 5px; }.date-filters { grid-template-columns: 1.5fr 1fr 1fr; }.type-filters { grid-template-columns: 1fr 1fr; }.filter-row select { width: 100%; height: 26px; min-width: 0; overflow: hidden; border: 1px solid #dbe3ec; border-radius: 6px; background: #fff; padding: 0 19px 0 6px; color: #475569; font-size: 11px; font-weight: 700; outline: 0; text-overflow: ellipsis; }.filter-row select:focus { border-color: #60a5fa; box-shadow: 0 0 0 2px #dbeafe; }.filter-row select:disabled { background: #f8fafc; color: #cbd5e1; }.column-search { display: flex; height: 26px; align-items: center; gap: 5px; border: 1px solid #dbe3ec; border-radius: 6px; padding: 0 7px; color: #94a3b8; }.column-search:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 2px #dbeafe; }.column-search input { min-width: 0; flex: 1; border: 0; outline: 0; color: #334155; font-size: 11px; font-weight: 600; }.column-search button { display: inline-flex; border: 0; background: transparent; padding: 0; color: #94a3b8; cursor: pointer; }.filter-placeholder { display: block; color: #cbd5e1; font-size: 11px; text-align: center; }.website-label { color: #64748b; font-size: 11px; font-weight: 700; }
.seq-cell { color: #94a3b8 !important; font-size: 11px !important; font-weight: 700; text-align: center; }.date-cell { color: #334155 !important; font-size: 13px !important; font-weight: 700; text-align: center; white-space: nowrap; }.title-button { display: -webkit-box; overflow: hidden; border: 0; background: transparent; padding: 0; color: #1d4ed8; font-size: 13px; font-weight: 700; line-height: 20px; text-align: left; -webkit-box-orient: vertical; -webkit-line-clamp: 2; cursor: pointer; }.title-button:hover { text-decoration: underline; }.center-cell { text-align: center; }.line-clamp { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.type-cell { display: grid; grid-template-columns: 1fr 1fr; align-items: center; gap: 8px; }.type-badge, .second-type-badge, .group-badge { display: inline-flex; min-width: 0; min-height: 22px; align-items: center; justify-content: center; overflow: hidden; border: 1px solid; border-radius: 10px; padding: 1px 7px; font-size: 11px; font-weight: 700; line-height: 18px; text-overflow: ellipsis; white-space: nowrap; }.type-forecast { border-color: #ddd6fe; background: #ede9fe; color: #6d28d9; }.type-notice { border-color: #bfdbfe; background: #dbeafe; color: #1d4ed8; }.type-result { border-color: #a7f3d0; background: #d1fae5; color: #047857; }.second-type-badge { border-color: #e2e8f0; background: #f1f5f9; color: #475569; }.group-badge { max-width: 105px; border-color: #fed7aa; background: #fff7ed; color: #c2410c; }
.action-cell { padding-inline: 7px !important; }.website-actions { display: flex; align-items: center; justify-content: center; gap: 5px; }.website-actions a, .disabled-link { display: inline-flex; height: 28px; align-items: center; gap: 3px; border: 1px solid; border-radius: 6px; padding: 0 7px; font-size: 11px; font-weight: 700; text-decoration: none; white-space: nowrap; }.source-link { border-color: #bfdbfe !important; background: #eff6ff; color: #2563eb; }.lecai-link { border-color: #a7f3d0 !important; background: #ecfdf5; color: #059669; }.disabled-link { border-color: #f1f5f9; background: #f8fafc; color: #cbd5e1; }
.pagination-bar { position: relative; display: flex; min-height: 46px; flex-shrink: 0; align-items: center; justify-content: center; border-top: 1px solid #e5eaf0; padding: 7px 12px; color: #64748b; font-size: 12px; }.pagination-bar > div { position: absolute; left: 14px; }.pagination-bar strong { color: #334155; }.page-controls { display: flex; align-items: center; gap: 2px; border: 1px solid #edf1f5; border-radius: 6px; background: #f8fafc; padding: 2px; }.page-controls button { display: inline-flex; min-width: 28px; height: 27px; align-items: center; justify-content: center; gap: 2px; border: 0; border-radius: 4px; background: transparent; padding: 0 7px; color: #475569; font-size: 11px; font-weight: 600; cursor: pointer; }.page-controls button:hover:not(:disabled), .page-controls button.active { background: #fff; color: #2563eb; box-shadow: 0 1px 3px rgb(15 23 42 / 10%); }.page-controls button:disabled { cursor: default; opacity: .38; }.page-ellipsis { padding: 0 5px; color: #94a3b8; font-size: 11px; }
.mobile-list { display: none; }
.detail-layer { position: fixed; z-index: 120; inset: 0; display: flex; justify-content: flex-end; background: rgb(15 23 42 / 36%); }.detail-drawer { display: flex; width: min(960px, 58vw); min-width: 680px; height: 100%; flex-direction: column; background: #f8fafc; box-shadow: -16px 0 40px rgb(15 23 42 / 22%); animation: drawer-in .2s ease-out; }@keyframes drawer-in { from { transform: translateX(100%); } to { transform: translateX(0); } }
.detail-header { display: flex; min-height: 80px; flex-shrink: 0; align-items: flex-start; justify-content: space-between; gap: 18px; border-bottom: 1px solid #edf1f5; background: #fff; padding: 18px 22px; }.detail-title { display: flex; min-width: 0; align-items: center; gap: 12px; }.target-icon { display: inline-flex; width: 42px; height: 42px; flex-shrink: 0; align-items: center; justify-content: center; border: 1px solid #a7f3d0; border-radius: 50%; background: #ecfdf5; color: #059669; }.detail-title > div { min-width: 0; }.detail-title h2 { overflow: hidden; margin: 0; color: #111827; font-size: 16px; font-weight: 800; line-height: 22px; text-overflow: ellipsis; white-space: nowrap; }.detail-title p { margin: 3px 0 0; color: #94a3b8; font-size: 12px; font-weight: 600; }.close-button { display: inline-flex; width: 36px; height: 36px; flex-shrink: 0; align-items: center; justify-content: center; border: 0; border-radius: 50%; background: transparent; color: #94a3b8; cursor: pointer; }.close-button:hover { background: #f1f5f9; color: #475569; }
.detail-body { min-height: 0; flex: 1; overflow-y: auto; padding: 24px; }.detail-state { display: flex; min-height: 220px; align-items: center; justify-content: center; gap: 8px; color: #64748b; font-size: 13px; }.detail-error { border: 1px solid #fecaca; border-radius: 6px; background: #fef2f2; padding: 12px; color: #dc2626; font-size: 12px; }.detail-card { border: 1px solid #dbe3ec; border-radius: 8px; background: #fff; padding: 20px; box-shadow: 0 1px 3px rgb(15 23 42 / 6%); }.detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 11px; }.detail-field { min-width: 0; border: 1px solid #edf1f5; border-radius: 6px; background: #f8fafc; padding: 10px 12px; }.detail-field.wide { grid-column: 1 / -1; }.detail-field h3, .url-field h3 { margin: 0 0 5px; color: #94a3b8; font-size: 11px; font-weight: 600; }.detail-field p { display: -webkit-box; overflow: hidden; margin: 0; color: #1f2937; font-size: 13px; font-weight: 700; line-height: 21px; overflow-wrap: anywhere; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }.detail-field p.multiline { display: block; max-height: 340px; overflow-y: auto; color: #334155; font-weight: 600; line-height: 1.75; white-space: pre-wrap; scrollbar-width: thin; }.url-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 11px; margin-top: 11px; }.url-field { min-width: 0; border: 1px solid #edf1f5; border-radius: 6px; background: #f8fafc; padding: 10px 12px; }.url-copy { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 10px; }.url-copy > div:first-child { min-width: 0; flex: 1; }.url-copy p { overflow: hidden; margin: 0; color: #64748b; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }.url-buttons { display: flex; flex-shrink: 0; gap: 6px; }.url-buttons button, .url-buttons a { display: inline-flex; height: 28px; align-items: center; justify-content: center; gap: 4px; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; padding: 0 8px; color: #2563eb; font-size: 11px; font-weight: 700; text-decoration: none; cursor: pointer; }.lecai-url-field .url-buttons button, .lecai-url-field .url-buttons a { border-color: #a7f3d0; background: #ecfdf5; color: #059669; }.url-buttons button:disabled { cursor: default; border-color: #e2e8f0; background: #f1f5f9; color: #cbd5e1; }
.detail-footer { display: flex; min-height: 58px; flex-shrink: 0; align-items: center; justify-content: space-between; gap: 12px; border-top: 1px solid #e5eaf0; background: #fff; padding: 9px 22px; color: #64748b; font-size: 12px; }.detail-footer > div { display: flex; gap: 8px; }.detail-footer a { display: inline-flex; height: 34px; align-items: center; gap: 6px; border-radius: 7px; padding: 0 14px; font-size: 12px; font-weight: 700; text-decoration: none; }.footer-source { border: 1px solid #bfdbfe; background: #eff6ff; color: #2563eb; }.footer-lecai { border: 1px solid #059669; background: #059669; color: #fff; }
@media (max-width: 1000px) { .intel-page { padding: 0; }.intel-panel { border: 0; border-radius: 0; }.panel-toolbar { align-items: stretch; flex-direction: column; gap: 8px; }.toolbar-actions { width: 100%; }.toolbar-search { min-width: 0; flex: 1; width: auto; }.intel-table { display: none; }.mobile-list { display: block; }.mobile-item { border-bottom: 1px solid #e5eaf0; background: #fff; padding: 13px 14px; cursor: pointer; }.mobile-item:hover { background: #eff6ff; }.mobile-meta { display: flex; align-items: center; justify-content: space-between; color: #64748b; font-size: 11px; }.mobile-meta strong { color: #334155; font-size: 12px; }.mobile-item h2 { margin: 7px 0; color: #1d4ed8; font-size: 13px; line-height: 20px; }.mobile-badges { display: flex; flex-wrap: wrap; gap: 5px; }.mobile-item p { margin: 7px 0 0; color: #475569; font-size: 12px; }.pagination-bar { align-items: flex-start; flex-direction: column; }.pagination-bar > div { position: static; }.page-controls { align-self: center; }.detail-drawer { width: 94vw; min-width: 0; }.url-grid { grid-template-columns: 1fr; } }
@media (max-width: 620px) { .toolbar-heading p { white-space: normal; }.toolbar-actions { flex-wrap: wrap; }.toolbar-search { width: 100%; flex-basis: 100%; }.pagination-bar { min-height: 76px; }.page-controls button span { display: none; }.detail-drawer { width: 100%; }.detail-header { padding: 14px; }.detail-body { padding: 12px; }.detail-card { padding: 11px; }.detail-grid { grid-template-columns: 1fr; }.detail-field.wide { grid-column: auto; }.url-copy { align-items: stretch; flex-direction: column; }.url-buttons { width: 100%; }.url-buttons button, .url-buttons a { flex: 1; }.detail-footer { align-items: stretch; flex-direction: column; padding: 9px 12px; }.detail-footer > div { width: 100%; }.detail-footer a { flex: 1; justify-content: center; } }
</style>
