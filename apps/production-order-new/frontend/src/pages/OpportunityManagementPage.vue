<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { Download, Plus, RefreshCw, Search, Star, X } from "@lucide/vue";
import { apiGet } from "@/api";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import CrmSearchableSelect from "@/components/crm-parity/CrmSearchableSelect.vue";
import CrmOpportunityCard from "@/components/opportunities/CrmOpportunityCard.vue";
import CrmOpportunityDetailDrawer from "@/components/opportunities/CrmOpportunityDetailDrawer.vue";
import OrderFromOpportunityDrawer from "@/components/orders/OrderFromOpportunityDrawer.vue";
import { orderDetailUrl } from "@/utils/orderNavigation";
import OpportunityMultiFilter from "@/components/opportunities/OpportunityMultiFilter.vue";
import OpportunityAmountStats from "@/components/opportunities/OpportunityAmountStats.vue";
import { boardStages, boardDisplayStage, displayStage, localWorkflowStages, stages, currentYear, departmentNames, endpoint, money, numericAmount, probabilityText, weightedAmount, opportunityMonth, integrationKey, integrationOptions, opportunityYear, sortOpportunities, splitAmountStages } from "@/components/opportunities/opportunityDisplay";
import { exportOpportunities } from "@/components/opportunities/opportunityExport";
import { readWorkspaceUrlParam, replaceWorkspaceUrlParams } from "@/utils/workspaceUrlState";
const props = defineProps({ suspended: Boolean });
const tabs = [{ id: "board", label: "商机看板" }, { id: "list", label: "商机列表" }];
const view = ref("board");
// The production-order view is a CRM opportunity directory.  Keep the CRM
// amount fields on each opportunity and do not make the mall amount service a
// prerequisite for rendering the board or list.
const filters = reactive({ year: "", province: "", dept: "", owner: "", orderType: "", q: "", stage: "", month: "", name: "", customer: "", projectSituation: "", integrationWorkPreset: "", starred: false });
const items = ref([]), integrators = ref([]), limits = ref({}), page = ref(1);
const loading = ref(true), error = ref(""), exportError = ref(""), exporting = ref(false);
const selected = ref(null), boardRef = ref(null);
const orderOpportunity = ref(null);
const DRAG_THRESHOLD = 5, DRAG_CLICK_SUPPRESS_MS = 150;
let sequence = 0, restoring = false, dataMode = "", drag = null, dragged = false, dragResetTimer = 0;
const stageOptions = computed(() => [...boardStages, ...[...new Set(items.value.map(boardDisplayStage))].filter(name => !boardStages.some(item => item.name === name)).map(name => ({ name, tone: "border-slate-200 bg-slate-50 text-slate-600" }))]);
const listStageOptions = computed(() => [...stages.slice(0, -1), ...localWorkflowStages, stages.at(-1)]);
const unique = values => [...new Set(values.flat().filter(Boolean))].sort((a, b) => String(a).localeCompare(String(b), "zh-CN")).map(value => ({ value, label: value }));
const filterControls = computed(() => [
  { key: "year", label: "年份", width: 78, options: unique([currentYear, ...items.value.map(opportunityYear)]).reverse() },
  { key: "province", label: "省份", width: 92, options: unique(items.value.map(item => item.customerProvince)) },
  { key: "dept", label: "部门", width: 96, options: unique(items.value.map(departmentNames)) },
  { key: "owner", label: "业务员", width: 98, options: unique(items.value.map(item => item.owner)) },
  { key: "orderType", label: "订单类型", width: 106, options: [{ value: "产品销售", label: "产品销售" }, { value: "项目销售", label: "项目销售" }] },
]);
const partnerMap = computed(() => { const map = {}; for (const row of integrators.value) (map[row.opportunityId] ||= []).push(row); return map; });
const months = Array.from({ length: 12 }, (_, index) => ({ value: String(index + 1).padStart(2, "0"), label: `${index + 1}月` }));
const listOnlyKeys = ["stage", "month", "name", "customer", "projectSituation", "integrationWorkPreset"];
const filtered = computed(() => {
  const term = filters.q.trim().toLocaleLowerCase();
  return items.value.filter(item => {
    if (filters.year && opportunityYear(item) !== filters.year) return false;
    if (filters.province && item.customerProvince !== filters.province) return false;
    if (filters.dept && !departmentNames(item).includes(filters.dept)) return false;
    if (filters.owner && item.owner !== filters.owner) return false;
    if (filters.orderType && item.orderType !== filters.orderType) return false;
    if (filters.starred && !item.starred) return false;
    if (view.value === 'list') {
      if (filters.stage && !filters.stage.split(',').includes(displayStage(item))) return false;
      if (filters.year && filters.month && !filters.month.split(',').includes(opportunityMonth(item))) return false;
      if (filters.projectSituation && item.projectSituation !== filters.projectSituation) return false;
      if (filters.integrationWorkPreset && integrationKey(item) !== filters.integrationWorkPreset) return false;
      if (filters.name && !String(item.name || '').toLocaleLowerCase().includes(filters.name.trim().toLocaleLowerCase())) return false;
      if (filters.customer && !String(item.customerName || '').toLocaleLowerCase().includes(filters.customer.trim().toLocaleLowerCase())) return false;
    }
    const searchValues = view.value === 'list' ? [item.name, item.customerName] : [item.name, item.customerName, item.signingCustomerName, item.dealerCustomerName, item.owner, item.contractNo, ...(partnerMap.value[item.id] || []).map(row => row.name)];
    return !term || searchValues.some(value => String(value || "").toLocaleLowerCase().includes(term));
  });
});
const groups = computed(() => {
  const map = new Map(stageOptions.value.map(item => [item.name, { ...item, items: [] }]));
  for (const item of filtered.value) map.get(boardDisplayStage(item)).items.push(item);
  return [...map.values()].map(group => ({ ...group, items: sortOpportunities(group.items, group.name) }));
});
const activeFilterCount = computed(() => Object.entries(filters).filter(([key, value]) => value && (view.value === "list" || !listOnlyKeys.includes(key))).length);
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / 20)));
const pageNumbers = computed(() => Array.from({ length: pageCount.value }, (_, index) => index + 1).filter(number => number === 1 || number === pageCount.value || Math.abs(number - page.value) <= 2).flatMap((number, index, all) => index && number - all[index - 1] > 1 ? ["…", number] : [number]));
const listRows = computed(() => filtered.value.slice((page.value - 1) * 20, page.value * 20));
function syncUrl() {
  replaceWorkspaceUrlParams({ "opp-view": view.value === "board" ? "" : view.value, ...Object.fromEntries(Object.entries(filters).map(([key, value]) => [`opp-${key}`, key === "starred" ? value ? "1" : "" : value])), "opp-page": page.value === 1 ? "" : page.value, "opp-scope": "", "opp-detail-tab": "" });
}
watch(filters, () => { limits.value = {}; if (!restoring) { page.value = 1; syncUrl(); } }, { deep: true, flush: "sync" });
watch(page, () => { if (!restoring) syncUrl(); });
watch(view, () => { cancelDrag(); if (!restoring) { syncUrl(); if (dataMode !== view.value) load(); } }, { flush: "sync" });
watch(() => props.suspended, suspended => { if (suspended) cancelDrag(); });
watch(() => filters.year, () => { if (!restoring) filters.month = ""; }, { flush: "sync" });
function restoreUrl() {
  restoring = true;
  const value = readWorkspaceUrlParam("opp-view", "board"); view.value = tabs.some(tab => tab.id === value) ? value : "board";
  for (const key of Object.keys(filters)) { const raw = readWorkspaceUrlParam(`opp-${key}`, ""); filters[key] = key === "starred" ? raw === "1" : raw; }
  page.value = Math.max(1, Math.floor(Number(readWorkspaceUrlParam("opp-page", "1"))) || 1);
  restoring = false;
  syncUrl();
}
function popstate() { restoreUrl(); if (dataMode !== view.value) load(); else if (!loading.value) page.value = Math.min(page.value, pageCount.value); }
async function load(preserve = false) {
  cancelDrag();
  const current = ++sequence, mode = view.value === "list" ? "list" : "board";
  loading.value = preserve === true ? false : true; error.value = ""; exportError.value = ""; if (preserve !== true) { items.value = []; integrators.value = []; limits.value = {}; }
  try {
    const result = await apiGet(`${endpoint}?view=${mode}`);
    if (current !== sequence) return;
    items.value = result.items || []; integrators.value = result.opportunityIntegrators || []; dataMode = mode;
    page.value = Math.min(page.value, pageCount.value);
  } catch (reason) { if (current === sequence) error.value = reason.message || "商机读取失败"; }
  finally { if (current === sequence) loading.value = false; }
}
function reset() { Object.assign(filters, { year: "", province: "", dept: "", owner: "", orderType: "", q: "", stage: "", month: "", name: "", customer: "", projectSituation: "", integrationWorkPreset: "", starred: false }); }
function open(item) { selected.value = item; }
function openOrder(order) { window.location.assign(orderDetailUrl(order)); }
function workflowChanged(update) {
  items.value = items.value.map(item => item.id === update.id ? { ...item, ...update } : item);
}
function stageAmount(group) {
  const total = group.items.reduce((sum, item) => sum + (numericAmount(item.ourAmount) ?? 0), 0);
  return `¥${(total / 10000).toFixed(1)}万`;
}
function amountBreakdown(group) {
  return [100, 80, 60, 40, 20, 0].map(probability => {
    const matched = group.items.filter(item => numericAmount(item.probability) === probability);
    const sum = rows => rows.reduce((total, item) => total + (numericAmount(item.ourAmount) ?? 0), 0);
    return { probability, total: sum(matched), active: sum(matched.filter(item => item.projectSituation === '主动项目')), passive: sum(matched.filter(item => item.projectSituation === '被动项目')) };
  });
}
function stageWeighted(group, situation = '') {
  return group.items.filter(item => !situation || item.projectSituation === situation).reduce((sum, item) => sum + (weightedAmount(item) ?? 0), 0);
}
function startDrag(event) {
  if (event.button !== 0 || event.isPrimary === false || event.pointerType === "touch") return;
  cancelDrag();
  const target = event.target;
  if (!(target instanceof Element)) return;
  const control = target.closest('button,input,select,textarea,a,[role="button"],[contenteditable]:not([contenteditable="false"])');
  // The card's accessible title button stretches over its entire body.
  // It supports both click-to-open and drag-to-scroll; other controls keep
  // their native actions.
  if (control && !control.hasAttribute("data-opportunity-drag-surface")) return;
  const element = event.currentTarget;
  const column = element === boardRef.value ? target.closest(".opportunity-stage__cards") : null;
  drag = { element, column, pointerId: event.pointerId, x: event.clientX, y: event.clientY, left: element.scrollLeft, top: column?.scrollTop || 0, axis: "" };
  window.addEventListener("pointermove", moveDrag, { passive: false });
  window.addEventListener("pointerup", endDrag, true);
  window.addEventListener("pointercancel", endDrag, true);
  window.addEventListener("blur", endDrag);
}
function moveDrag(event) {
  if (!drag || event.pointerId !== drag.pointerId) return;
  if (!(event.buttons & 1)) { endDrag(event); return; }
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
  if (!dragged) {
    if (Math.abs(dx) <= DRAG_THRESHOLD && (!drag.column || Math.abs(dy) <= DRAG_THRESHOLD)) return;
    dragged = true;
    drag.axis = drag.column && Math.abs(dy) > Math.abs(dx) ? "y" : "x";
    drag.element.classList.add("is-dragging");
    window.getSelection()?.removeAllRanges();
  }
  event.preventDefault();
  if (drag.axis === "y") drag.column.scrollTop = drag.top - dy;
  else drag.element.scrollLeft = drag.left - dx;
}
function endDrag(event) {
  if (!drag || (event?.pointerId != null && event.pointerId !== drag.pointerId)) return;
  drag.element.classList.remove("is-dragging");
  drag = null;
  window.removeEventListener("pointermove", moveDrag);
  window.removeEventListener("pointerup", endDrag, true);
  window.removeEventListener("pointercancel", endDrag, true);
  window.removeEventListener("blur", endDrag);
  if (dragged) dragResetTimer = window.setTimeout(() => { dragged = false; }, DRAG_CLICK_SUPPRESS_MS);
}
function cancelDrag() {
  endDrag();
  window.clearTimeout(dragResetTimer);
  dragged = false;
}
function captureClick(event) {
  // Keyboard activation has detail=0 and remains available immediately.
  if (dragged && event.detail > 0) { event.preventDefault(); event.stopPropagation(); }
}
async function exportList() {
  if (exporting.value) return; exporting.value = true; exportError.value = "";
  try { await exportOpportunities({ year: filters.year, province: filters.province, department: filters.dept, owner: filters.owner, orderType: filters.orderType, q: filters.q, stages: filters.stage, months: filters.year ? filters.month : "", name: filters.name, customerName: filters.customer, projectSituations: filters.projectSituation, integrationWorkPreset: filters.integrationWorkPreset, starred: filters.starred ? "1" : "" }); }
  catch (reason) { exportError.value = reason.message || "商机导出失败"; }
  finally { exporting.value = false; }
}
onMounted(() => { restoreUrl(); load(); window.addEventListener("popstate", popstate); });
onBeforeUnmount(() => { ++sequence; cancelDrag(); window.removeEventListener("popstate", popstate); });
</script>

<template>
  <section class="opportunity-page" aria-label="商机管理">
    <WorkspaceTabs v-model="view" :tabs="tabs" aria-label="商机管理视图" url-key="opp-view" :sync-url="false" />
    <div class="opportunity-toolbar" aria-label="商机筛选">
      <div class="opportunity-toolbar__filters"><CrmSearchableSelect v-for="control in filterControls" :key="control.key" v-model="filters[control.key]" :options="control.options" :placeholder="control.label" :aria-label="control.label" :search-placeholder="`搜索${control.label}`" :show-arrow="false" :style="{ width: `${control.width}px` }" menu-width="180px" /><button v-if="activeFilterCount" type="button" class="opp-clear" @click="reset"><X />清除 {{ activeFilterCount }}</button></div>
      <label class="opportunity-search"><Search /><span class="sr-only">搜索商机</span><input v-model="filters.q" type="search" placeholder="搜索商机名称或客户..." /><button v-if="filters.q" type="button" aria-label="清空搜索" @click="filters.q = ''"><X /></button></label>
      <div class="opportunity-toolbar__actions"><button type="button" class="opp-toolbar-button" :class="{ 'is-starred': filters.starred }" :aria-pressed="filters.starred" @click="filters.starred = !filters.starred"><Star :class="{ 'fill-yellow-500': filters.starred }" />仅看收藏</button><OpportunityAmountStats :groups="groups" :suspended="suspended" /><button type="button" class="opp-toolbar-button is-create" disabled title="只读视图，请在 CRM 中新增商机"><Plus />新增商机</button><button type="button" class="opp-refresh" aria-label="刷新商机" title="刷新商机" :disabled="loading" @click="load"><RefreshCw :class="{ 'animate-spin': loading }" /></button></div>
    </div>
    <div v-if="error" role="alert" class="opp-error">{{ error }}<button type="button" @click="load">重试商机</button></div>
    <div v-if="exportError" role="alert" class="opp-error">{{ exportError }}<button type="button" :disabled="exporting" @click="exportList">重试导出</button></div>
    <span class="sr-only" role="status">{{ loading ? '正在读取 CRM 商机…' : `共 ${filtered.length} 个商机` }}</span>
    <div v-if="loading" class="opp-empty" role="status">正在加载商机…</div>
    <div v-else-if="!items.length && !error" class="opp-empty">当前账号暂无可查看的 CRM 商机</div>
    <template v-else-if="view === 'board' && !error">
      <div v-if="!filtered.length" class="opp-no-results">没有符合筛选条件的商机<button type="button" @click="reset">清空筛选</button></div>
      <div ref="boardRef" class="opportunity-board" role="region" aria-label="商机阶段看板" tabindex="0" @pointerdown="startDrag" @click.capture="captureClick">
        <section v-for="group in groups" :key="group.name" class="opportunity-stage" :aria-label="`${group.name}商机`">
          <header class="opportunity-stage__header" :class="group.tone"><div><h2>{{ group.name }}</h2><span class="opportunity-stage__count">{{ group.items.length }}</span></div><div class="opportunity-stage__amount-wrap"><button type="button" class="opportunity-stage__amount" :aria-label="`${group.name}金额合计`">{{ stageAmount(group) }}</button><div v-if="splitAmountStages.has(group.name) || group.name === '失败/放弃'" class="opportunity-stage__breakdown" role="tooltip" :aria-label="`${group.name}金额分布`"><strong>金额分布 (按成功率)</strong><div class="opp-probability-head"><span>成功率</span><template v-if="splitAmountStages.has(group.name)"><span>主动</span><span>被动</span></template><span v-else>金额</span></div><div v-for="row in amountBreakdown(group)" :key="row.probability" class="opp-probability-row"><span>{{ row.probability }}%</span><template v-if="splitAmountStages.has(group.name)"><span>¥{{ (row.active / 10000).toFixed(1) }}万</span><span>¥{{ (row.passive / 10000).toFixed(1) }}万</span></template><span v-else>¥{{ (row.total / 10000).toFixed(1) }}万</span></div><div class="opp-weighted-summary"><template v-if="splitAmountStages.has(group.name)"><span>主动加权 ¥{{ (stageWeighted(group, '主动项目') / 10000).toFixed(1) }}万</span><span>被动加权 ¥{{ (stageWeighted(group, '被动项目') / 10000).toFixed(1) }}万</span></template><span v-else>加权总额 ¥{{ (stageWeighted(group) / 10000).toFixed(1) }}万</span></div></div></div></header>
          <div class="opportunity-stage__cards" :aria-label="`${group.name}卡片列表`" tabindex="0" @scroll="event => { const el = event.target; if (el.scrollHeight - el.scrollTop - el.clientHeight < 160) limits[group.name] = Math.min(group.items.length, (limits[group.name] || 30) + 30); }">
            <CrmOpportunityCard v-for="(item, index) in group.items.slice(0, limits[group.name] || 30)" :key="item.id" :item="item" :index="index + 1" :integrators="partnerMap[item.id] || []" @open="open" @order="orderOpportunity = $event" />
            <p v-if="!group.items.length" class="opportunity-stage__empty">暂无商机</p>
            <button v-if="group.items.length > (limits[group.name] || 30)" type="button" class="opportunity-stage__more" @click="limits[group.name] = (limits[group.name] || 30) + 30">加载更多{{ group.name }}商机（剩余 {{ group.items.length - (limits[group.name] || 30) }}）</button>
          </div>
        </section>
      </div>
    </template>
    <section v-else-if="view === 'list' && !error" class="opportunity-list" aria-label="商机列表">
      <header><strong>商机列表</strong><div><button type="button" class="opp-toolbar-button" :disabled="exporting || !filtered.length" @click="exportList"><Download />{{ exporting ? '导出中' : '导出' }}</button></div></header>
      <div class="opportunity-list__scroll" tabindex="0" aria-label="商机明细表" @pointerdown="startDrag" @click.capture="captureClick"><table><thead><tr><th v-for="heading in ['序号','商机名称','合同编号','终端用户','阶段','部门','业务员','主被动','订单类型','项目销售内容','省份','项目时间','项目总金额','我方金额','成功率','权重金额','采购需求']" :key="heading" scope="col">{{ heading }}</th></tr><tr class="opp-column-filters">
        <th></th><th><input v-model="filters.name" type="search" aria-label="搜索商机名称" placeholder="搜索商机名称" /></th><th></th><th><input v-model="filters.customer" type="search" aria-label="搜索客户名称" placeholder="搜索客户名称" /></th>
        <th><OpportunityMultiFilter v-model="filters.stage" :options="listStageOptions.map(stage => ({ value: stage.name, label: stage.name }))" label="列表阶段" :suspended="suspended" /></th><th></th><th></th>
        <th><CrmSearchableSelect v-model="filters.projectSituation" :options="['主动项目', '被动项目']" placeholder="主被动" aria-label="列表主被动" size="compact" /></th><th></th>
        <th><CrmSearchableSelect v-model="filters.integrationWorkPreset" :options="integrationOptions" placeholder="集成工作" aria-label="集成工作" size="compact" /></th><th></th>
        <th><OpportunityMultiFilter v-model="filters.month" :options="months" label="项目月份" :disabled="!filters.year" :suspended="suspended" /></th><th v-for="index in 5" :key="index"></th>
      </tr></thead><tbody><tr v-for="(item,index) in listRows" :key="item.id" @click="open(item)"><td>{{ (page - 1) * 20 + index + 1 }}</td><td><button type="button" class="opp-record-link" data-opportunity-drag-surface @click.stop="open(item)">{{ item.name }}</button><button type="button" class="opp-record-link mt-2 block" :aria-label="`${item.localOrderLinked ? '查看订单' : '创建订单'}：${item.name}`" @click.stop="orderOpportunity = item">{{ item.localOrderLinked ? '查看订单' : '创建订单' }}</button></td><td>{{ item.contractNo || '-' }}</td><td>{{ item.customerName || '-' }}</td><td>{{ displayStage(item) }}</td><td>{{ departmentNames(item).join('、') || '-' }}</td><td>{{ item.owner || '-' }}</td><td>{{ item.projectSituation || '-' }}</td><td>{{ item.orderType || '-' }}</td><td>{{ integrationKey(item).replaceAll(',', '+') || '-' }}</td><td>{{ item.customerProvince || '-' }}</td><td>{{ item.projectTime || '-' }}</td><td class="opp-numeric">{{ money(item.totalAmount, 0) }}</td><td class="opp-numeric text-blue-600">{{ money(item.ourAmount, 0) }}</td><td>{{ probabilityText(item.probability) }}</td><td class="opp-numeric text-emerald-600">{{ money(weightedAmount(item), 0) }}</td><td>{{ item.purchaseNeed || '-' }}</td></tr><tr v-if="!listRows.length"><td colspan="17" class="opp-empty">没有符合筛选条件的商机</td></tr></tbody></table></div>
      <footer><span>共 {{ filtered.length }} 条 · 每页 20 条</span><div><button type="button" :disabled="page <= 1" @click="page--">上一页</button><template v-for="(number,index) in pageNumbers" :key="index"><span v-if="number === '…'">…</span><button v-else type="button" :aria-label="`第${number}页`" :aria-current="page === number ? 'page' : undefined" @click="page = number">{{ number }}</button></template><button type="button" :disabled="page >= pageCount" @click="page++">下一页</button></div></footer>
    </section>
    <CrmOpportunityDetailDrawer :item="selected" :suspended="suspended" @close="selected = null" @changed="workflowChanged" />
    <OrderFromOpportunityDrawer :open="Boolean(orderOpportunity)" :opportunity="orderOpportunity" :suspended="suspended" @close="orderOpportunity = null" @changed="workflowChanged" @open-order="openOrder" />
  </section>
</template>

<style scoped>
.opportunity-page { display: flex; flex-direction: column; height: 100%; min-height: 0; gap: 12px; padding: 16px; background: #f1f5f9; overflow: hidden; }
.opportunity-toolbar { display: flex; flex-shrink: 0; align-items: center; gap: 8px; min-width: 0; padding: 8px 12px; border: 1px solid #f3f4f6; border-radius: 12px; background: #fff; box-shadow: 0 4px 20px -8px rgb(0 0 0 / 5%); }
.opportunity-toolbar__filters,.opportunity-toolbar__actions { display: flex; flex-shrink: 0; align-items: center; gap: 8px; }
.opportunity-toolbar :deep(.crm-searchable-select__control) { height: 34px; border-radius: 6px; border-color: #e5e7eb; background: #f8fafc; }
.opportunity-toolbar :deep(.crm-searchable-select__input) { text-align: center; padding: 0 8px; height: 32px; min-height: 0; font-size: 13px; font-weight: 600; color: #64748b; }
.opportunity-toolbar :deep(.crm-searchable-select__input.has-clear) { padding-right: 0; }
.opportunity-toolbar :deep(.is-active .crm-searchable-select__control) { background: #eff6ff; border-color: #bfdbfe; }
.opportunity-toolbar :deep(.is-active .crm-searchable-select__input) { color: #2563eb; }
.opportunity-toolbar :deep(.crm-searchable-select__clear) { color: #60a5fa; }
.opportunity-search { display: flex; flex: 1; min-width: 180px; height: 34px; align-items: center; gap: 8px; padding: 0 12px; border: 1px solid #e5e7eb; border-radius: 6px; background: white; }
.opportunity-search > svg { width: 16px; height: 16px; flex-shrink: 0; color: #9ca3af; }
.opportunity-search input { width: 100%; flex: 1; min-width: 0; min-height: 0; height: 30px; padding: 0; border: 0; border-radius: 0; background: transparent; outline: none; box-shadow: none; font-size: 13px; }
.opportunity-search:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 3px #dbeafe80; }
.opportunity-search button,.opp-clear,.opp-refresh { display: inline-flex; align-items: center; justify-content: center; gap: 4px; padding: 0; border: 0; background: transparent; color: #6b7280; font-size: 13px; white-space: nowrap; }
.opp-clear svg,.opp-refresh svg,.opportunity-search button svg { height: 14px; width: 14px; }
.opp-refresh { width: 22px; height: 34px; }
.opportunity-page :deep(.opp-toolbar-button),.opportunity-page :deep(.crm-filter-trigger) { display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; gap: 6px; height: 34px; border: 1px solid #e5e7eb; border-radius: 6px; padding: 0 12px; background: #fff; color: #374151; font-size: 13px; font-weight: 500; line-height: 1; white-space: nowrap; }
.opportunity-page :deep(.opp-toolbar-button svg),.opportunity-page :deep(.crm-filter-trigger svg) { width: 16px; height: 16px; }
.opportunity-page :deep(.opp-toolbar-button.is-active),.opportunity-page :deep(.crm-filter-trigger.is-active) { border-color: #bfdbfe; background: #eff6ff; color: #1d4ed8; }
.opportunity-page :deep(.opp-toolbar-button.is-starred) { border-color: #fde68a; background: #fffbeb; color: #a16207; }
.opportunity-page :deep(.opp-toolbar-button.is-create) { border-color: #2563eb; background: #2563eb; color: #fff; font-weight: 700; cursor: not-allowed; opacity: 1; }
.opportunity-board { display: flex; min-height: 0; flex: 1; gap: 16px; overflow-x: auto; overflow-y: hidden; padding: 4px 0; scrollbar-width: none; cursor: grab; user-select: none; }
.is-dragging,.is-dragging :deep(*) { cursor: grabbing; user-select: none; }
.opportunity-board::-webkit-scrollbar,.opportunity-stage__cards::-webkit-scrollbar { display: none; }
.opportunity-stage { display: flex; position: relative; min-width: 320px; flex: 1; min-height: 0; flex-direction: column; gap: 12px; }
.opportunity-stage:hover,.opportunity-stage:focus-within { z-index: 10; }
.opportunity-stage__header { display: flex; height: 92px; flex-shrink: 0; flex-direction: column; justify-content: space-between; border-width: 1px; border-style: solid; border-radius: 12px; padding: 12px 16px; box-shadow: 0 1px 3px rgb(0 0 0 / 8%); }
.opportunity-stage__header > div:first-child { display: flex; align-items: center; gap: 8px; }
.opportunity-stage__header h2 { margin: 0; font-size: 15px; line-height: 20px; font-weight: 700; white-space: nowrap; }
.opportunity-stage__count { border: 1px solid currentColor; border-color: color-mix(in srgb, currentColor 15%, transparent); background: #ffffffb3; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 700; line-height: 16px; box-shadow: 0 1px 2px #0000000d; }
.opportunity-stage__amount-wrap { position: relative; align-self: flex-end; }
.opportunity-stage__amount { border: 0; padding: 0; background: transparent; color: #374151; font-family: ui-monospace, monospace; font-size: 14px; font-weight: 700; }
.opportunity-stage__breakdown { position: absolute; visibility: hidden; right: -8px; top: 100%; z-index: 50; width: 310px; padding: 16px; border: 1px solid #dbeafe; border-radius: 16px; background: white; color: #374151; box-shadow: 0 8px 30px rgb(0 0 0 / 12%); font-size: 12px; }
.opportunity-stage__amount-wrap:hover .opportunity-stage__breakdown,.opportunity-stage__amount-wrap:focus-within .opportunity-stage__breakdown { visibility: visible; }
.opp-probability-head,.opp-probability-row { display: grid; grid-template-columns: 60px 1fr 1fr; gap: 10px; text-align: right; margin-top: 8px; }
.opp-probability-head { color: #2563eb; }
.opportunity-stage__cards { display: flex; flex-direction: column; gap: 12px; overflow-y: auto; min-height: 0; flex: 1; scrollbar-width: none; overscroll-behavior-y: contain; padding-bottom: 4px; }
.opportunity-stage__empty { margin: 0; padding: 24px; text-align: center; font-size: 12px; color: #94a3b8; }
.opportunity-stage__more { padding: 10px; border: 1px solid #e2e8f0; border-radius: 8px; background: white; color: #2563eb; font-size: 12px; }
.opp-empty { display: flex; flex: 1; align-items: center; justify-content: center; padding: 60px 16px; color: #64748b; font-size: 13px; }
.opp-error,.opp-warning,.opp-no-results { padding: 10px 12px; border: 1px solid #fecaca; border-radius: 6px; background: #fef2f2; color: #b91c1c; font-size: 12px; }
.opp-warning { border-color: #fde68a; background: #fffbeb; color: #92400e; }
.opp-no-results { border-color: #dbeafe; background: #eff6ff; color: #475569; }
.opp-error button,.opp-warning button,.opp-no-results button { margin-left: 12px; background: transparent; border: 0; color: inherit; text-decoration: underline; font-size: inherit; }
.opportunity-list { display: flex; flex: 1; min-height: 0; flex-direction: column; overflow: hidden; border: 1px solid #e2e8f0; border-radius: 8px; background: white; }
.opportunity-list > header { display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; border-bottom: 1px solid #e2e8f0; font-size: 14px; }
.opportunity-list > header > div { display: flex; align-items: center; gap: 8px; }
.opportunity-list__scroll { flex: 1; min-height: 0; overflow: auto; }
.opportunity-list table { min-width: 2170px; width: 100%; border-collapse: separate; border-spacing: 0; table-layout: fixed; font-size: 13px; }
.opportunity-list thead { position: sticky; top: 0; z-index: 3; }
.opportunity-list th { z-index: 1; padding: 12px 10px; background: #f1f5f9; border-bottom: 1px solid #e2e8f0; color: #475569; font-weight: 600; }
.opportunity-list td { padding: 10px; border-bottom: 1px solid #f1f5f9; color: #4b5563; overflow-wrap: anywhere; }
.opportunity-list th:first-child { width: 55px; }
.opportunity-list th:nth-child(2) { width: 220px; }.opportunity-list th:nth-child(4) { width: 190px; }.opportunity-list th:last-child { width: 220px; }
.opportunity-list th:nth-child(-n+2),.opportunity-list td:nth-child(-n+2) { position: sticky; left: 0; z-index: 2; background: white; }
.opportunity-list th:nth-child(2),.opportunity-list td:nth-child(2) { left: 55px; border-right: 1px solid #e2e8f0; }
.opportunity-list th:nth-child(-n+2) { background: #f1f5f9; z-index: 4; }
.opportunity-list tr:hover td { background: #eff6ff; }
.opp-record-link { padding: 0; border: 0; background: none; text-align: left; font-size: 13px; color: #2563eb; font-weight: 600; }
.opp-numeric { text-align: right; font-variant-numeric: tabular-nums; }
.opportunity-list footer { display: flex; align-items: center; padding: 8px 16px; border-top: 1px solid #f3f4f6; font-size: 12px; color: #6b7280; }
.opportunity-list footer > div { display: flex; align-items: center; gap: 12px; margin: auto; }.opportunity-list footer button { border: 0; padding: 5px 10px; border-radius: 4px; background: #f8fafc; font-size: 12px; }
@media (max-width: 1500px) { .opportunity-toolbar { flex-wrap: wrap; } .opportunity-search { min-width: 220px; } }
.opp-column-filters input { width: 100%; min-width: 100px; height: 30px; border: 1px solid #e2e8f0; border-radius: 6px; padding: 0 8px; font-size: 12px; font-weight: 400; }
.opp-column-filters th { padding: 4px; min-width: 100px; }
.opp-column-filters th:first-child { min-width: 48px; }
.opp-weighted-summary { display: flex; justify-content: space-between; gap: 12px; padding-top: 12px; border-top: 1px solid #e2e8f0; color: #2563eb; font-weight: 600; }
.opportunity-list footer button[aria-current="page"] { background: #eff6ff; color: #2563eb; border-color: #bfdbfe; }
.opportunity-list tbody tr { cursor: pointer; }
</style>

<style>
/* The shared tab rail is teleported into the workspace header. */
.production-order-workspace-tabs[data-tab-scope="opp-view"] button.active:hover { background: #0f172a; color: #fff; }
.opp-column-filters input { width: 100%; min-width: 100px; height: 30px; border: 1px solid #e2e8f0; border-radius: 6px; padding: 0 8px; font-size: 12px; font-weight: 400; }
.opp-column-filters th { padding: 4px; min-width: 100px; }
.opp-column-filters th:first-child { min-width: 48px; }
.opp-weighted-summary { display: flex; justify-content: space-between; gap: 12px; padding-top: 12px; border-top: 1px solid #e2e8f0; color: #2563eb; font-weight: 600; }
.opportunity-list footer button[aria-current="page"] { background: #eff6ff; color: #2563eb; border-color: #bfdbfe; }
.opportunity-list tbody tr { cursor: pointer; }
</style>
