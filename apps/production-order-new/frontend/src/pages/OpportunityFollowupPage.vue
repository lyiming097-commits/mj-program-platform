<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Download, FilePlus2, RefreshCw, Search } from "@lucide/vue";
import { apiGet } from "@/api";
import ContractRegisterEditor from "@/components/contracts/ContractRegisterEditor.vue";
import CrmOpportunityDetailDrawer from "@/components/opportunities/CrmOpportunityDetailDrawer.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import { localWorkflowStages, boardStage, displayStage, money } from "@/components/opportunities/opportunityDisplay";
import { readWorkspaceUrlPage, readWorkspaceUrlParam, replaceWorkspaceUrlParams } from "@/utils/workspaceUrlState";
import { exportCsv } from "@/utils/csvExport";

defineProps({ suspended: Boolean });
const opportunitiesEndpoint = "/api/production-order-new/crm-parity/opportunities";
const contractEndpoint = "/api/production-order-new/contract-register";
const defaultStage = "unconfirmed";
const validStages = new Set(["unconfirmed", ...localWorkflowStages.map(stage => stage.value)]);
const readStage = () => {
  const value = readWorkspaceUrlParam("followup-stage");
  return validStages.has(value) ? value : defaultStage;
};
const query = ref(readWorkspaceUrlParam("followup-q"));
const filterStage = ref(readStage());
const page = ref(readWorkspaceUrlPage("followup-page"));
const opportunities = ref([]), total = ref(0), canCreate = ref(false);
const loading = ref(false), error = ref(""), notice = ref("");
const selected = ref(null), editor = ref(null);
const localCounts = computed(() => ({
  unconfirmed: opportunities.value.filter(item => !item.localOrderLinked).length,
  ...Object.fromEntries(localWorkflowStages.map(stage => [stage.value, opportunities.value.filter(item => item.localOrderLinked && item.localWorkflowStage === stage.value).length])),
}));
const stageTabs = computed(() => [
  { id: "unconfirmed", label: "待转订单", count: localCounts.value.unconfirmed },
  ...localWorkflowStages.map(stage => ({ id: stage.value, label: stage.name, count: localCounts.value[stage.value] || 0 })),
].map(tab => ({ ...tab, controls: "opportunity-order-list" })));
const filtered = computed(() => {
  const term = query.value.trim().toLocaleLowerCase();
  return opportunities.value.filter(item => {
    const matchesText = !term || [item.name, item.id, item.customerName, item.owner].some(value => String(value || "").toLocaleLowerCase().includes(term));
    if (!matchesText) return false;
    if (filterStage.value === "unconfirmed") return !item.localOrderLinked;
    return item.localOrderLinked && item.localWorkflowStage === filterStage.value;
  });
});
const rows = computed(() => filtered.value.slice((page.value - 1) * 20, page.value * 20));
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / 20)));
let sequence = 0, restoring = false;

function syncUrl() {
  replaceWorkspaceUrlParams({ "followup-q": query.value, "followup-stage": filterStage.value, "followup-page": page.value === 1 ? "" : page.value });
}
async function load() {
  const current = ++sequence;
  loading.value = true; error.value = ""; syncUrl();
  try {
    const [opportunityResult, contractResult] = await Promise.all([
      apiGet(`${opportunitiesEndpoint}?view=list`),
      apiGet(`${contractEndpoint}?page=1`),
    ]);
    if (current !== sequence) return;
    opportunities.value = Array.isArray(opportunityResult.items) ? opportunityResult.items : [];
    total.value = Number(opportunityResult.total ?? opportunities.value.length);
    canCreate.value = Boolean(contractResult.canCreate);
    page.value = Math.min(page.value, pages.value);
    syncUrl();
  } catch (reason) {
    if (current === sequence) { error.value = reason.message || "商机下单列表读取失败"; opportunities.value = []; total.value = 0; canCreate.value = false; }
  } finally { if (current === sequence) loading.value = false; }
}
watch([query, filterStage], () => {
  if (restoring) return;
  page.value = 1;
  syncUrl();
}, { flush: "sync" });
watch(page, () => syncUrl());
function restoreUrl() {
  if (window.location.hash.replace(/^#\/?/, "") !== "opportunity-followup") return;
  restoring = true;
  query.value = readWorkspaceUrlParam("followup-q");
  filterStage.value = readStage();
  page.value = readWorkspaceUrlPage("followup-page");
  restoring = false; load();
}
function register(item = null) { editor.value?.create(item); }
function updateOpportunity(update) {
  opportunities.value = opportunities.value.map(item => item.id === update.id ? { ...item, ...update } : item);
}
function exportRows() {
  exportCsv("商机下单列表.csv", [
    { label: "商机编号", value: item => item.id },
    { label: "商机名称", value: item => item.name },
    { label: "终端用户", value: item => item.customerName },
    { label: "CRM 阶段", value: item => boardStage(item) },
    { label: "订单状态", value: item => item.localOrderLinked ? displayStage(item) : "待转订单" },
    { label: "关联合同数", value: item => item.localContractCount || 0 },
    { label: "负责人", value: item => item.owner },
    { label: "我方金额", value: item => item.ourAmount },
  ], rows.value);
  notice.value = `已导出当前页 ${rows.value.length} 条商机`;
}
function contractChanged() { load(); }
function contractNotice(value) { notice.value = value; }
onMounted(() => { load(); window.addEventListener("popstate", restoreUrl); });
onBeforeUnmount(() => { ++sequence; window.removeEventListener("popstate", restoreUrl); });
</script>

<template>
  <section class="followup-page flex h-full min-h-0 flex-col bg-slate-100 p-4" aria-label="商机下单">
    <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
      <header class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
        <div class="flex min-w-0 items-center gap-3"><h1 class="text-sm font-semibold text-slate-800">商机下单</h1><span class="whitespace-nowrap text-xs text-slate-500">共 {{ total }} 条</span></div>
        <div class="flex min-w-0 flex-wrap items-center justify-end gap-2">
          <label class="flex h-8 w-[min(280px,32vw)] min-w-[220px] items-center gap-2 rounded-md border border-slate-200 bg-white px-2.5"><Search class="h-4 w-4 shrink-0 text-slate-400" /><input v-model="query" type="search" aria-label="搜索商机" placeholder="商机名称、客户、编号或负责人" class="followup-search" /></label>
          <button type="button" class="followup-action" aria-label="刷新商机下单" :disabled="loading" @click="load"><RefreshCw :size="14" />刷新</button>
          <button type="button" class="followup-action" :disabled="loading || !rows.length" @click="exportRows"><Download :size="14" />导出当前页</button>
          <button v-if="canCreate" type="button" class="followup-action followup-primary" @click="register()"><FilePlus2 :size="14" />登记合同</button>
        </div>
      </header>
      <WorkspaceTabs v-model="filterStage" :tabs="stageTabs" aria-label="订单状态" url-key="followup-stage" :sync-url="false" inline variant="secondary" class="shrink-0" />
      <p v-if="notice" role="status" class="shrink-0 border-b border-blue-100 bg-blue-50 px-3 py-2 text-sm text-blue-700">{{ notice }}</p>
      <div v-if="error" role="alert" class="shrink-0 border-b border-red-100 bg-red-50 px-3 py-2 text-sm text-red-700">{{ error }}<button type="button" class="ml-2 underline" @click="load">重试</button></div>
      <div id="opportunity-order-list" class="followup-table-wrap min-h-0 flex-1 overflow-auto" role="region" aria-label="商机下单列表" :aria-busy="loading" tabindex="0">
        <table class="followup-table w-full border-collapse text-left text-sm">
        <caption class="sr-only">商机下单列表</caption>
        <thead><tr><th scope="col">序号</th><th scope="col">商机名称</th><th scope="col">终端用户</th><th scope="col">CRM 阶段</th><th scope="col">订单状态</th><th scope="col">合同</th><th scope="col">负责人</th><th scope="col" class="text-right">我方金额</th></tr></thead>
        <tbody v-if="!loading && !error"><tr v-for="(item, index) in rows" :key="item.id">
          <td class="text-slate-400">{{ (page - 1) * 20 + index + 1 }}</td>
          <td><button type="button" class="followup-record" :aria-label="`查看商机进度：${item.name}`" @click="selected = item">{{ item.name || '未命名商机' }}</button></td>
          <td>{{ item.customerName || '—' }}</td><td>{{ boardStage(item) }}</td>
          <td><span class="followup-stage" :class="item.localWorkflowStage ? 'is-local' : 'is-crm'">{{ item.localOrderLinked ? displayStage(item) : '待转订单' }}</span></td>
          <td>{{ item.localContractCount || 0 }} 份</td><td>{{ item.owner || '—' }}</td>
          <td class="text-right tabular-nums">{{ money(item.ourAmount, 0) }}</td>
        </tr><tr v-if="!rows.length"><td colspan="8" class="py-14 text-center text-sm text-slate-500">{{ query || filterStage ? '没有符合筛选条件的商机' : '暂无可见商机' }}</td></tr></tbody>
        </table>
        <div v-if="loading" role="status" class="p-12 text-center text-sm text-slate-500">正在读取商机与合同权限…</div>
      </div>
      <footer class="relative flex shrink-0 items-center justify-between border-t border-slate-100 bg-white px-4 py-2 text-xs text-slate-500"><span>筛选后 {{ filtered.length }} 条 · 每页 20 条</span><nav class="flex items-center gap-1 rounded-md border border-slate-100 bg-slate-50 p-0.5" aria-label="商机下单分页"><button type="button" class="followup-page-button" :disabled="loading || page <= 1" @click="page--">上一页</button><span class="px-2 tabular-nums">{{ page }} / {{ pages }}</span><button type="button" class="followup-page-button" :disabled="loading || page >= pages" @click="page++">下一页</button></nav></footer>
    </div>
    <ContractRegisterEditor ref="editor" :suspended="suspended || Boolean(selected)" @changed="contractChanged" @notice="contractNotice" />
    <CrmOpportunityDetailDrawer :item="selected" :suspended="suspended" @close="selected = null" @changed="updateOpportunity" />
  </section>
</template>

<style scoped>
@reference "../styles.css";
.followup-action { @apply inline-flex h-8 items-center justify-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-600 disabled:cursor-not-allowed disabled:opacity-50; }
.followup-primary { @apply border-blue-600 bg-blue-600 text-white hover:bg-blue-700; }
.followup-search { @apply h-auto w-full min-w-0 border-0 bg-transparent p-0 text-sm; box-shadow: none; }
.followup-table { min-width: 1000px; table-layout: fixed; }
.followup-table th { @apply sticky top-0 z-10 border-b border-slate-200 bg-slate-50 px-2.5 py-2 text-xs font-semibold text-slate-500; }
.followup-table td { @apply h-11 border-b border-slate-100 px-2.5 py-2 text-[13px] text-slate-600; overflow-wrap: anywhere; }
.followup-table th:nth-child(1) { width: 52px; }
.followup-table th:nth-child(2) { width: 220px; }
.followup-table th:nth-child(3) { width: 155px; }
.followup-table th:nth-child(4), .followup-table th:nth-child(5) { width: 115px; }
.followup-table th:nth-child(6) { width: 80px; }
.followup-table th:nth-child(7) { width: 110px; }
.followup-table th:nth-child(8) { width: 120px; }
.followup-table tbody tr:nth-child(even) { @apply bg-slate-50; }
.followup-table tbody tr:hover { @apply bg-blue-50; }
.followup-record { @apply max-w-[190px] truncate text-left font-medium text-blue-600 hover:underline; }
.followup-stage { @apply inline-flex min-w-16 items-center justify-center rounded-md border px-2 py-1 text-xs font-medium; }
.followup-stage.is-local { @apply border-blue-100 bg-blue-50 text-blue-700; }
.followup-stage.is-crm { @apply border-slate-200 bg-slate-50 text-slate-600; }
.followup-page-button { @apply rounded px-2.5 py-1 text-xs text-slate-600 transition-colors hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40; }
</style>
