<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Download, FileText, Plus, RefreshCw, Search } from "@lucide/vue";
import { apiGet } from "@/api";
import ContractRegisterEditor from "@/components/contracts/ContractRegisterEditor.vue";
import { contractStatuses, contractTypes, money, statusClass, statusLabel, typeLabel } from "@/components/contracts/contractRegisterFields";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import { exportCsv } from "@/utils/csvExport";
import { readWorkspaceUrlPage, readWorkspaceUrlParam, replaceWorkspaceUrlParams } from "@/utils/workspaceUrlState";

const props = defineProps({ suspended: Boolean });
const endpoint = "/api/production-order-new/contract-register";
const query = ref(readWorkspaceUrlParam("contract-q"));
const type = ref(readWorkspaceUrlParam("contract-type"));
const status = ref(readWorkspaceUrlParam("contract-status", "all"));
const page = ref(readWorkspaceUrlPage("contract-page"));
const rows = ref([]), total = ref(0), totalAmount = ref("0"), canCreate = ref(false);
const loading = ref(false), error = ref(""), notice = ref("");
const tabs = [{ id: "all", label: "全部合同" }, ...contractStatuses.map(item => ({ id: item.value, label: item.label }))];
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / 20)));
const editor = ref(null);
let listSequence = 0, queryTimer;
let restoringUrl = false;

function syncUrl() {
  replaceWorkspaceUrlParams({ "contract-q": query.value, "contract-type": type.value, "contract-status": status.value === "all" ? "" : status.value, "contract-page": page.value === 1 ? "" : page.value });
}
async function load() {
  const sequence = ++listSequence;
  loading.value = true;
  error.value = "";
  syncUrl();
  try {
    const params = new URLSearchParams({ q: query.value.trim(), type: type.value, status: status.value === "all" ? "" : status.value, page: String(page.value) });
    const result = await apiGet(`${endpoint}?${params}`);
    if (sequence !== listSequence) return;
    rows.value = result.items || [];
    total.value = result.total;
    totalAmount.value = result.totalAmount;
    page.value = result.page;
    canCreate.value = Boolean(result.canCreate);
    syncUrl();
  } catch (reason) {
    if (sequence === listSequence) { error.value = reason.message; rows.value = []; }
  } finally {
    if (sequence === listSequence) loading.value = false;
  }
}
function scheduleLoad() {
  clearTimeout(queryTimer);
  ++listSequence; // Invalidate the previous response before the debounce elapses.
  loading.value = true;
  page.value = 1;
  queryTimer = setTimeout(load, 250);
}
watch([query, type, status], () => { if (!restoringUrl) scheduleLoad(); }, { flush: "sync" });
function restoreUrl() {
  if (window.location.hash.replace(/^#\/?/, "") !== "contracts") return;
  clearTimeout(queryTimer);
  restoringUrl = true;
  query.value = readWorkspaceUrlParam("contract-q");
  type.value = readWorkspaceUrlParam("contract-type");
  status.value = readWorkspaceUrlParam("contract-status", "all");
  page.value = readWorkspaceUrlPage("contract-page");
  restoringUrl = false;
  load();
}
function changePage(value) { page.value = value; load(); }
function resetFilters() { query.value = ""; type.value = ""; status.value = "all"; }

function exportPage() {
  // Export precisely the rows named by the action; neutralize spreadsheet formulas.
  const columns = [
    ["合同编号", "contractNo"], ["合同名称", "name"], ["合同类型", "contractType", typeLabel],
    ["合同状态", "status", statusLabel], ["甲方", "partyA"], ["乙方", "partyB"], ["合同金额（元）", "amount"],
    ["签订日期", "signingDate"], ["生效日期", "startDate"], ["到期日期", "endDate"], ["约定交付日期", "deliveryDate"],
    ["经办人", "ownerName"], ["对方联系人", "contactName"], ["联系电话", "contactPhone"], ["付款约定", "paymentTerms"],
    ["关联 CRM 商机", "opportunityName"], ["备注", "notes"],
  ].map(([label, key, format]) => ({ label, value: item => {
    const value = String(format ? format(item[key]) : item[key] ?? "");
    return /^[\s]*[=+@-]/.test(value) ? `'${value}` : value;
  } }));
  exportCsv("合同台账-当前页.csv", columns, rows.value);
  notice.value = `已导出当前页 ${rows.value.length} 份合同`;
}
// Template wide-table behavior: pointer, trackpad and keyboard browsing.
let drag = null, dragged = false;
function startDrag(event) {
  dragged = false;
  if (event.button !== 0 || event.pointerType === "touch" || event.target.closest("button,input,select,a,textarea")) return;
  drag = { x: event.clientX, left: event.currentTarget.scrollLeft };
}
function moveDrag(event) {
  if (!drag) return;
  const distance = event.clientX - drag.x;
  if (Math.abs(distance) > 5) { dragged = true; event.preventDefault(); event.currentTarget.scrollLeft = drag.left - distance; }
}
function suppressClick(event) { if (dragged) { event.preventDefault(); event.stopPropagation(); dragged = false; } }
function scrollKeys(event) { if (event.target === event.currentTarget && ["ArrowLeft", "ArrowRight"].includes(event.key)) { event.preventDefault(); event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120; } }
onMounted(() => { load(); window.addEventListener("popstate", restoreUrl); });
onBeforeUnmount(() => { ++listSequence; clearTimeout(queryTimer); window.removeEventListener("popstate", restoreUrl); });
</script>

<template>
  <section class="contract-page flex h-full min-h-0 flex-col bg-slate-100 p-4">
    <WorkspaceTabs v-model="status" :tabs="tabs" aria-label="合同状态筛选" url-key="contract-status" url-default="all" />
    <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
      <header class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
        <div><h1 class="text-lg font-semibold text-slate-900">合同管理</h1><p class="mt-1 text-xs text-slate-500">共 {{ total }} 份合同 · 筛选金额合计 <span class="tabular-nums">{{ money(totalAmount) }}</span></p></div>
        <div class="flex flex-wrap items-center gap-2">
          <label class="flex h-9 items-center gap-2 rounded-lg border border-slate-200 px-3"><Search class="h-4 w-4 text-slate-400" /><input v-model="query" type="search" aria-label="搜索合同" placeholder="编号、名称、签约方、商机" class="contract-search-input" /></label>
          <select v-model="type" aria-label="筛选合同类型" class="h-9 rounded-lg border border-slate-200 bg-white px-2 text-sm"><option value="">全部类型</option><option v-for="option in contractTypes" :key="option.value" :value="option.value">{{ option.label }}</option></select>
          <button type="button" class="contract-action" aria-label="刷新合同" :disabled="loading" @click="load"><RefreshCw class="h-4 w-4" /></button>
          <button type="button" class="contract-action" :disabled="loading || !rows.length" @click="exportPage"><Download class="h-4 w-4" />导出当前页</button>
          <button v-if="canCreate" type="button" class="contract-action contract-primary" @click="editor.create()"><Plus class="h-4 w-4" />新增合同</button>
        </div>
      </header>
      <p v-if="notice" role="status" class="border-b border-blue-100 bg-blue-50 px-4 py-2 text-sm text-blue-700">{{ notice }}</p>
      <div v-if="error" role="alert" class="border-b border-red-100 bg-red-50 px-4 py-3 text-sm text-red-600">{{ error }}<button type="button" class="ml-3 underline" @click="load">重试</button></div>
      <div class="contract-table-scroll min-h-0 flex-1 overflow-auto" tabindex="0" role="region" aria-label="合同列表，可用左右方向键滚动" :aria-busy="loading" @pointerdown="startDrag" @pointermove="moveDrag" @pointerup="drag = null" @pointercancel="drag = null" @pointerleave="drag = null" @click.capture="suppressClick" @keydown="scrollKeys">
        <table class="contract-table w-full border-collapse text-left text-sm" aria-label="合同台账">
          <thead><tr><th scope="col">序号</th><th scope="col">合同编号</th><th scope="col">合同名称</th><th scope="col">类型</th><th scope="col">甲方</th><th scope="col">乙方</th><th scope="col" class="text-right">合同金额</th><th scope="col">签订日期</th><th scope="col">到期日期</th><th scope="col">经办人</th><th scope="col">状态</th><th scope="col">关联商机</th></tr></thead>
          <tbody v-if="!loading && !error"><tr v-for="(item, index) in rows" :key="item.id"><td class="text-slate-400">{{ (page - 1) * 20 + index + 1 }}</td><td class="font-mono text-xs">{{ item.contractNo }}</td><td><button type="button" class="text-left font-medium text-blue-600 hover:underline" @click="editor.open(item)">{{ item.name }}</button></td><td>{{ typeLabel(item.contractType) }}</td><td>{{ item.partyA }}</td><td>{{ item.partyB }}</td><td class="whitespace-nowrap text-right font-medium tabular-nums">{{ money(item.amount) }}</td><td class="whitespace-nowrap tabular-nums">{{ item.signingDate || '—' }}</td><td class="whitespace-nowrap tabular-nums">{{ item.endDate || '—' }}</td><td>{{ item.ownerName }}</td><td><span class="whitespace-nowrap rounded px-2 py-1 text-xs" :class="statusClass(item.status)">{{ statusLabel(item.status) }}</span></td><td>{{ item.opportunityName || '—' }}</td></tr></tbody>
        </table>
        <div v-if="loading" role="status" class="p-12 text-center text-sm text-slate-500">正在加载合同…</div>
        <div v-else-if="!error && !rows.length" class="flex flex-col items-center gap-3 p-12 text-sm text-slate-500"><FileText class="h-9 w-9 text-slate-300" /><p>{{ query || type || status !== 'all' ? '没有符合筛选条件的合同' : '暂无合同，录入第一份合同后即可在这里管理。' }}</p><button v-if="query || type || status !== 'all'" type="button" class="text-blue-600" @click="resetFilters">清空筛选</button><button v-else-if="canCreate" type="button" class="contract-action contract-primary" @click="editor.create()">新增合同</button></div>
      </div>
      <footer class="flex shrink-0 items-center justify-between border-t border-slate-200 px-4 py-3 text-xs text-slate-500"><span>共 {{ total }} 份 · 每页 20 份</span><nav class="flex items-center gap-3" aria-label="合同分页"><button class="contract-action" type="button" :disabled="loading || page <= 1" @click="changePage(page - 1)">上一页</button><span aria-live="polite">{{ page }} / {{ totalPages }}</span><button class="contract-action" type="button" :disabled="loading || page >= totalPages" @click="changePage(page + 1)">下一页</button></nav></footer>
    </div>
    <ContractRegisterEditor ref="editor" :suspended="suspended" @changed="load" @notice="notice = $event" />
  </section>
</template>

<style scoped>
@reference "../styles.css";
.contract-action { @apply inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600; }
.contract-primary { @apply border-blue-600 bg-blue-600 text-white hover:bg-blue-700; }
.contract-search-input { @apply h-auto w-56 min-w-0 border-0 bg-transparent p-0 text-sm; box-shadow: none; }
.contract-table { min-width: 1630px; table-layout: fixed; }
.contract-table th { @apply sticky top-0 z-10 border-b border-slate-200 bg-slate-50 px-3 py-3 text-xs font-semibold text-slate-600; }
.contract-table td { @apply h-12 border-b border-r border-slate-100 px-3 py-2 text-sm text-slate-600; overflow-wrap: anywhere; }
.contract-table th:nth-child(1) { width: 56px; }
.contract-table th:nth-child(2) { width: 160px; }
.contract-table th:nth-child(3) { width: 220px; }
.contract-table th:nth-child(4) { width: 100px; }
.contract-table th:nth-child(5), .contract-table th:nth-child(6), .contract-table th:nth-child(12) { width: 180px; }
.contract-table th:nth-child(7) { width: 150px; }
.contract-table th:nth-child(8), .contract-table th:nth-child(9) { width: 115px; }
.contract-table th:nth-child(10), .contract-table th:nth-child(11) { width: 100px; }
.contract-table tbody tr:nth-child(even) { @apply bg-slate-50; }
.contract-table tbody tr:hover { @apply bg-blue-50; }
.contract-table-scroll { scrollbar-width: none; }
.contract-table-scroll::-webkit-scrollbar { display: none; }
</style>
