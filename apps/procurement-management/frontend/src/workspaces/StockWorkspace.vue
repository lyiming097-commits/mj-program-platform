<script setup>
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';
import { readOnlyReason } from '../domain/disabled-reasons.js';

import TaskListLayout from "../components/procurement/TaskListLayout.vue";
import { useTableFilterDefinitions, useTableFilters } from "../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../domain/table-filter-definitions.js";
import { computed, ref, watch, inject } from "vue";
import { procurementBusinessKey } from '../composables/procurement-business.js';
import { useStockList } from '../composables/useStockList.js';
import WorkbenchPagination from '../components/procurement/WorkbenchPagination.vue';
import PlatformDetailDrawer from '../components/common/ValidatedDetailDrawer.vue';
import { Boxes, Plus, X } from "@lucide/vue";
import DataTable from "../components/procurement/DataTable.vue";

import MetricStrip from "../components/procurement/MetricStrip.vue";
import StockDemandContent from '../components/procurement/StockDemandContent.vue';
import WarehouseInventorySources from '../components/procurement/WarehouseInventorySources.vue';
import StockCompanyFilter from '../components/procurement/StockCompanyFilter.vue';
import { companyInventoryRows, inventoryExport } from '../domain/stock-company-scope.js';
import { formatStockQuantity } from '../domain/stock-quantity.js';
import { downloadCsv } from '../domain/progress-table.js';
import StatusBadge from "../components/procurement/StatusBadge.vue";
import { inventoryRows, stockDemandRows } from "../domain/selectors.js";
import { canDemand, canUseBusiness, canViewAllReserves } from "../domain/access.js";
import { activeFilterKeys, clearTableFilters, filterRows, uniqueFilterOptions } from "../domain/table-filters.js";
const props = defineProps({
  state: Object,
  urlSearch: String,
  query: String,
  itemId: String,
  writable: Boolean,
  suspended: Boolean,
  detailOpen: Boolean,
  detailWidth: Number,
  standalone: Boolean,
  warehouseCompanyId: String,
});
const emit = defineEmits(["open", "close", "action", "task", "query-change", "detail-width-change", "company-change", "list-change"]);

const searchQuery = computed(() => (''));
const tab = ref("inventory"),
  filters = useTableFilters({ category:"", status:"", source:"" }, () => tab.value),
  metricFilter = ref("");
const business=inject(procurementBusinessKey,null);
const remote=computed(()=>Boolean(props.state.server&&business?.queryStock));
const url=computed(()=>new URLSearchParams(props.urlSearch||''));
function restoreFilters(){try{return JSON.parse(url.value.get('stockFilters')||'{}');}catch{return {};}}
watch(()=>props.urlSearch,()=>{
 if(remote.value){filters.value=restoreFilters();metricFilter.value=url.value.get('stockMetric')||'';}
},{immediate:true});
const stockRequest=computed(()=>({page:Math.max(1,Number(url.value.get('page'))||1),pageSize:[20,50,100].includes(Number(url.value.get('pageSize')))?Number(url.value.get('pageSize')):20,
 ledgerId:props.state.context.account||'all',companyId:props.warehouseCompanyId||'all',search:props.query||'',filters:filters.value,metric:metricFilter.value,
 identity:props.state.server?.access?.userId||''}));
const paged=business?.queryStock?useStockList({business,request:stockRequest,itemId:computed(()=>props.itemId),onPage:(patch,replace)=>emit('list-change',patch,replace)}):null;
const pageResult=computed(()=>paged?.result.value);
const pageLoading=computed(()=>(paged?.loading.value));
const companies = computed(() => remote.value?(pageResult.value?.companies||[]):props.state.server?.warehouseCompanies || []);
const company = computed(() => companies.value.find(row => row.id === props.warehouseCompanyId));
const companyName = computed(() => company.value?.name || '全部公司');
const all = computed(() => remote.value?(pageResult.value?.results||[]):companyInventoryRows(inventoryRows(props.state), company.value?.id));
const filterDefinitions = useTableFilterDefinitions(() => {
  const sourceRows = tab.value === 'inventory' ? all.value : allDemands.value;
  return {
    code: {type:'text', getValue:row=>[row.code,row.name,row.model].filter(Boolean).join(' ')},
    requester: {type:'text', getValue:row=>[row.requester,row.buyer].filter(Boolean).join(' ')},
    parameters: {type:'text',getValue:row=>row.parameters??`${row.safety} / ${row.hasTarget===false?'待设置':row.target}`},
    cycleUse: {type:'text',getValue:row=>row.globalStock&&allAccounts.value?'—':`${row.cycle} 天 ${row.daily>0?'日均 '+row.daily:'日均耗用未设置'}`},
    category: { type: 'select', options: remote.value&&tab.value==='inventory'?(pageResult.value?.filterCandidates?.category||[]):uniqueFilterOptions(sourceRows, 'category') },
    status: { type: 'select', options: remote.value&&tab.value==='inventory'?(pageResult.value?.filterCandidates?.status||[]):uniqueFilterOptions(sourceRows, 'status') },
    source: { type: 'select', getValue: row => row.sourceKind || row.source, options: uniqueFilterOptions(sourceRows, 'source', { getValue: row => row.sourceKind || row.source }) },
  };
}, () => rangeDefinitions(tab.value === "inventory" ? {numbers:["qualified","occupied","available","gap","inTransit","productionIncoming","suggested","planned"]} : {dates:["due"],numbers:["quantity","arranged","stored","remaining"]}));
const rows = computed(() => remote.value ? all.value :
  filterRows(all.value.filter(
    (i) =>
      (!metricFilter.value || (metricFilter.value === 'low' ? i.low : metricFilter.value === 'gap' ? i.risk : metricFilter.value === 'high' ? i.high : metricFilter.value === 'running' ? allDemands.value.some(d=>d.code===i.code&&!d.task.cancelled&&d.arranged>d.stored) : true)) &&
      (!searchQuery.value || `${i.code}${i.name}${i.model}`.includes(searchQuery.value)),
  ), filters.value, filterDefinitions.value),
);
const reserveScopeSupported = computed(() => !props.state.server || canViewAllReserves(props.state) || props.state.server.access?.features?.reserveReadScope === true);
const allDemands = computed(() => reserveScopeSupported.value ? stockDemandRows(props.state) : []);
function changeTab(value){tab.value=value;if(value==='demands'&&remote.value&&reserveScopeSupported.value)void business.ensureFullData().catch(()=>{});filters.value=clearTableFilters(filters.value);metricFilter.value='';}
const demands = computed(() => filterRows(allDemands.value.filter(d =>
  (!metricFilter.value || (metricFilter.value === 'pending' ? ['待审批','退回修改','待接单','待安排'].includes(d.status) : metricFilter.value === 'open' ? d.remaining > 0&&!d.task.cancelled : metricFilter.value === 'risk' ? d.late || d.abnormal : metricFilter.value === 'done' ? d.status === '已入库' : metricFilter.value === 'running' ? isRunningDemand(d) : true)) &&
  (!searchQuery.value || [d.demandId,d.name,d.code,d.taskId,d.requester].join(' ').includes(searchQuery.value))
), filters.value, filterDefinitions.value));
const selectedDemand=computed(()=>allDemands.value.find(d=>`demand:${d.id}`===props.itemId));
const item = computed(() => remote.value ? paged?.detail.value : all.value.find(i => i.id === props.itemId));
const inventoryError = computed(() => (remote.value?(paged?.error.value||pageResult.value?.refresh?.error):props.state.server?.warehouseSummaryError) || '');
const allAccounts = computed(() => props.state.context.account === 'all');
function itemActionReason(row, settings = false) {
  if (!props.writable) return readOnlyReason(props.state);
  if (settings ? !canUseBusiness(props.state) : !canDemand(props.state)) return '当前账号没有此操作的岗位权限。';
  if (inventoryError.value) return inventoryError.value;
  if (row?.globalStock && !row.itemId) return '请先在采购物料档案中匹配相同编码和单位。';
  return row?.planningBlockedReason || '';
}

function isRunningDemand(demand) {
  return !demand.task.cancelled && demand.arranged > demand.stored;
}
const metrics = computed(() => {
  let items;
  if (tab.value === 'inventory') {
    items = [
      ['low', '低于安全线', remote.value?(pageResult.value?.statistics?.low??'—'):all.value.filter(i => i.low).length],
      ['gap', '周期内有缺口', remote.value?(pageResult.value?.statistics?.gap??'—'):all.value.filter(i => i.cycle > 0 && i.gap > 0).length],
      ['high', '库存偏高', remote.value?(pageResult.value?.statistics?.high??'—'):all.value.filter(i => i.high).length],
    ];
    
  } else {
    items = [
      ['pending', '待审批 / 待安排', allDemands.value.filter(d => ['待审批','退回修改','待接单','待安排'].includes(d.status)).length],
      ['open', '尚未入齐', allDemands.value.filter(d => d.remaining > 0 && !d.task.cancelled).length],
      ['risk', '延期 / 异常', allDemands.value.filter(d => d.late || d.abnormal).length],
      ['done', '已合格入库', allDemands.value.filter(d => d.status === '已入库').length],
    ];
    items.splice(1, 0, ['running', '备库执行中', allDemands.value.filter(isRunningDemand).length]);
  }
  return items.map(([id, label, value]) => ({
    id, label, value, clickable: true, active: metricFilter.value === id,
    tone: /安全线|缺口/.test(label) ? 'danger' : id === 'running' ? 'warning' : id === 'high' ? 'info' : '',
  }));
});
watch(() => {
  if (metricFilter.value && !metrics.value.some(item => item.id === metricFilter.value)) metricFilter.value = '';
});
function persistFilters(){if(remote.value&&tab.value==='inventory')emit('list-change',{page:1,stockFilters:JSON.stringify(filters.value),stockMetric:metricFilter.value||null});}
function selectMetric(id){metricFilter.value=metricFilter.value===id?'':id;filters.value={...filters.value,status:''};persistFilters();}
function updateFilter({key,value}){filters.value={...filters.value,[key]:value};persistFilters();}
function clearFilters(){
  filters.value=clearTableFilters(filters.value);
  metricFilter.value='';
  if (searchQuery.value) emit('query-change','');
  persistFilters();
}
function optionLabel(key, value) {
  const option = (filterDefinitions.value[key]?.options || []).find(item =>
    typeof item === 'object' ? item.value === value : item === value,
  );
  return typeof option === 'object' ? option.label : option || value;
}
const visibleRows = computed(() => tab.value === 'inventory' ? rows.value : demands.value);
const totalRows = computed(() => tab.value === 'inventory' ? all.value : allDemands.value);
const actionLabel = computed(() => tab.value === 'inventory' ? '申请备库' : '新增备库申请');
const filterSummary = computed(() => {
  const chips = [];
  if (metricFilter.value) chips.push({ label: '指标', value: metrics.value.find(item => item.id === metricFilter.value)?.label || metricFilter.value });
  if (searchQuery.value) chips.push({ label: '搜索', value: searchQuery.value });
  for (const key of activeFilterKeys(filters.value)) {
    const value = filters.value[key];
    const values = Array.isArray(value) ? value : [value];
    chips.push({ label: { category: '类别', status: '状态', source: '来源' }[key] || key, value: values.map(item => optionLabel(key, item)).join('、') });
  }
  return { chips, count: remote.value&&tab.value==='inventory'?(pageResult.value?.total??0):visibleRows.value.length, total: remote.value&&tab.value==='inventory'?(pageResult.value?.statistics?.total??0):totalRows.value.length };
});
const columns = [
  {key:"code",label:"物品 / 库存状态",width:260},
  {key:"available",label:"可分配库存",width:120},
  {key:"gap",label:"周期缺口（全公司）",width:160},
  {key:"suggested",label:"建议备库（全公司）",width:160},
  {key:"qualified",label:"合格在库",width:110},
  {key:"occupied",label:"仓储锁定",width:110},
  {key:"planned",label:"采购计划占用",width:120},
  {key:"inTransit",label:"采购在途",width:110},
  {key:"productionIncoming",label:"生产待入库",width:120},
  {key:"parameters",label:"安全（仓储）/ 目标",width:170},
  {key:"cycleUse",label:"周期 / 日均耗用",width:150},
  {key:"category",label:"类别",width:90},
];
const stockColumns = new Set(['qualified','occupied','planned','inTransit','productionIncoming']);
function stockParameters(row) {
  if (row.parameters != null) return row.parameters.split('/').map(value => formatStockQuantity(value, value.trim())).join(' / ');
  return `${formatStockQuantity(row.warehouseExact?.safety ?? row.safety)} / ${row.hasTarget === false ? '待设置' : formatStockQuantity(row.target)}`;
}
const demandColumns = [
  {key:'name', label:'物品 / 备库状态', width:250},
  {key:'remaining', label:'剩余未入', width:110},
  {key:'due', label:'要求入库日', width:130},
  {key:'quantity', label:'备库数量', width:110},
  {key:'arranged', label:'已安排', width:110},
  {key:'stored', label:'合格入库', width:110},
  {key:'category', label:'类别 / 供应方式', width:150},
  {key:'source', label:'需求来源', width:260},
  {key:'requester', label:'申请人 / 负责人', width:170},
];
function exportRows(){
  if (tab.value === 'inventory') {
    if(remote.value)return paged.exportRows();
    const exported = inventoryExport(rows.value, columns, companyName.value);
    downloadCsv(exported.columns, exported.rows, '库存概览');
  } else downloadCsv(demandColumns, demands.value, '备库需求');
}
function refreshInventory(){return remote.value?paged.refresh():emit('query-change',props.query);}
defineExpose({exportRows,refreshInventory});
</script>
<template>
  <TaskListLayout
    
    :detail-open="detailOpen"
    :detail-width="detailWidth"
    class="pm-stock-workspace"
    aria-label="库存与备库工作台"
    @detail-width-change="emit('detail-width-change', $event)"
  >
    <template #header>
    
    <div class="pm-toolbar pm-stock-tabs-toolbar">
      <div class="pm-segmented" role="tablist" aria-label="库存与备库视图">
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'inventory'"
          :class="{ active: tab === 'inventory' }"
          @click="changeTab('inventory')"
        >
          库存概览 <small>{{remote?(pageResult?.statistics?.total??'—'):all.length}}</small>
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'demands'"
          :class="{ active: tab === 'demands' }"
          @click="changeTab('demands')"
        >
          备库需求 <small>{{ remote&&business.fullResource.value.status!=='ready'?'—':allDemands.length }}</small>
        </button>
      </div>
      <StockCompanyFilter v-if="tab === 'inventory'" :model-value="company?.id || 'all'" :companies="companies" @update:model-value="emit('company-change', $event)" />
      <slot  name="header-actions" />
    </div>
    <div  class="pm-stock-view-toolbar" role="region" :aria-label="tab === 'inventory' ? '库存概览筛选与操作' : '备库需求筛选与操作'">
      <div class="pm-stock-filter-group">
        <span class="pm-stock-filter-label">{{ tab === 'inventory' ? '库存筛选' : '需求筛选' }}</span>
        <MetricStrip :items="metrics" @select="selectMetric" />
      </div>
      <div class="pm-stock-actions">
        <ProcurementDisabledHint
          :disabled="!writable || !canDemand(state)"
          :reason="!writable ? readOnlyReason(state) : !canDemand(state) ? '当前账号没有新增或修改采购需求的权限。' : ''"
        >
          <button
            type="button"
            class="pm-button pm-primary"
            :disabled="!writable || !canDemand(state)"
            @click="emit('action', 'demand', { demandKind: 'stock' })"
          ><Plus :size="16" aria-hidden="true" />{{ actionLabel }}</button>
        </ProcurementDisabledHint>
      </div>
    </div>
    
    <p v-if="state.server && tab === 'inventory'" class="pm-muted">库存范围：{{ companyName }} · 安全库存由仓储维护；补货参数、在途／在产、缺口与备库状态按当前采购账套、全公司库存测算<span v-if="allAccounts">，请选择具体账套查看补货建议</span>。</p>
    <p v-if="remote && tab==='inventory'" class="pm-muted" role="status">
      <template v-if="pageResult?.asOf">库存更新时间：{{new Date(pageResult.asOf).toLocaleString()}}<span v-if="paged.stale.value"> · 数据较旧</span></template>
      <template v-else>正在准备首份完整库存…</template>
      <span v-if="paged.running.value"> · 正在后台刷新，继续展示最近完整结果</span>
<ProcurementDisabledHint :disabled="paged.running.value" reason="库存正在后台刷新，请稍候。"><button type="button" class="pm-link" :disabled="paged.running.value" @click="refreshInventory">{{paged.running.value?'刷新中':'刷新库存'}}</button></ProcurementDisabledHint>
    </p>
    <p v-if="remote && paged.detailError.value" class="pm-inline-warning" role="alert">{{paged.detailError.value}} <button type="button" class="pm-link" @click="paged.loadDetail">重试详情</button></p>
    <p v-if="inventoryError && tab === 'inventory'" class="pm-inline-warning" role="alert">{{ inventoryError }} 请刷新后重试。</p>
    <p v-if="tab==='demands'&&!reserveScopeSupported" class="pm-inline-warning" role="status">本人备库查看权限需要配套后端更新，当前暂不读取备库记录。</p>
    <p v-else-if="remote&&tab==='demands'&&business.fullResource.value.status!=='ready'" class="pm-muted" role="status">{{business.fullResource.value.error||'正在读取备库需求…'}}<button v-if="business.fullResource.value.error" type="button" class="pm-link" @click="business.ensureFullData().catch(()=>{})">重试</button></p>
    
    <div v-if="filterSummary.chips.length" class="pm-filter-summary pm-stock-filter-summary">
      <span>当前显示 {{ filterSummary.count }} / {{ filterSummary.total }} 条</span>
      <span v-for="chip in filterSummary.chips" :key="`${chip.label}:${chip.value}`" class="pm-filter-chip">{{ chip.label }}：{{ chip.value }}</span>
      <button type="button" class="pm-link" @click="clearFilters">清空筛选</button>
    </div>
    </template>
    <template #default>
      <DataTable
        v-if="tab === 'inventory'"
        :rows="rows"
        :columns="columns"
        label="库存概览表"
        simple-empty
        :aria-busy="pageLoading"
        :empty-text="remote&&(!pageResult?.snapshotId||pageLoading)?(pageLoading?'正在读取库存…':'正在准备完整库存，请稍后刷新'):company && !all.length ? '该公司暂无仓储库存记录' : '暂无符合筛选条件的库存'"
        :freeze="1"
        action-label="操作"
        filterable
        :filters="filters"
        :filter-definitions="filterDefinitions"
        :filtered-fields="activeFilterKeys(filters)"
        @filter="updateFilter"
        @open="emit('open', $event.id)"
        ><template #cell="{ row, column, value }"
          ><div v-if="column.key==='code'" class="pm-cell-stack"><button type="button" class="pm-cell-link" @click="emit('open',row.id)">{{row.name}}</button><small>{{row.code}} · {{row.unit}}</small><StatusBadge :value="row.status"/></div>
          <strong v-else-if="column.key==='available'" class="pm-stock-primary-value">{{formatStockQuantity(row.warehouseExact?.available ?? value)}}</strong>
          <strong v-else-if="column.key==='gap'" :class="['pm-stock-primary-value', value > 0 ? 'pm-text-danger' : '']">{{formatStockQuantity(value)}}</strong>
          <span v-else-if="column.key==='parameters'">{{stockParameters(row)}}</span>
          <div v-else-if="column.key==='cycleUse'" class="pm-cell-stack"><span v-if="row.globalStock && allAccounts">—</span><template v-else><span>{{row.cycle}} 天</span><small>{{row.daily>0?'日均 '+formatStockQuantity(row.daily):'日均耗用未设置'}}</small></template></div>
          <div v-else-if="column.key==='suggested'" class="pm-cell-stack"><strong>{{formatStockQuantity(value)}}</strong><small v-if="!row.globalStock && row.pending">另有申请 {{formatStockQuantity(row.pending)}} 待落实</small><small v-if="row.lateIncoming">有延期或未定期供应</small></div>
          <div v-else-if="column.key === 'name'" class="pm-cell-stack">
            <strong>{{ value }}</strong
            ><small>{{ row.model }}</small>
          </div>
          <StatusBadge
            v-else-if="column.key === 'status'"
            :value="value"
          /><span v-else-if="stockColumns.has(column.key)">{{ formatStockQuantity(row.warehouseExact?.[column.key] ?? value) }}</span><span v-else>{{ value ?? '—' }}</span></template
        ><template #action="{row}"><div class="pm-cell-stack"><ProcurementDisabledHint v-if="writable&&canDemand(state)" :disabled="Boolean(itemActionReason(row))" :reason="itemActionReason(row)"><button type="button" class="pm-link" :disabled="Boolean(itemActionReason(row))" @click="emit('action','demand',{stockId:row.id,suggested:row.suggested,demandKind:'stock'})">申请备库</button></ProcurementDisabledHint><button type="button" class="pm-link" @click="emit('open',row.id)">详情</button></div></template></DataTable
      ><DataTable
        v-else
        :rows="demands"
        :columns="demandColumns"
        label="备库需求表"
        action-label="操作"
        filterable
        :filters="filters"
        :filter-definitions="filterDefinitions"
        :filtered-fields="activeFilterKeys(filters)"
        @filter="updateFilter"
        @open="emit('open', `demand:${$event.id}`)"
        ><template #cell="{ row, column, value }"
          ><div v-if="column.key === 'name'" class="pm-cell-stack">
            <strong>{{row.name}}</strong><small>{{row.code||'未编码'}} · {{row.taskId}}</small>
            <StatusBadge :value="row.status"/>
          </div>
          <div v-else-if="column.key === 'category'" class="pm-cell-stack"><span>{{value}}</span><small>{{row.supply === 'make' ? '自制生产' : '外购'}}</small></div>
          <div v-else-if="column.key==='source'" class="pm-cell-stack"><span>{{({'task-extra':'任务额外备库',business:'商务主动申请',manual:'采购主动备库'})[row.sourceKind]||value}}</span><small v-if="row.relatedOrderId||row.task.relatedOrderId">关联 {{row.relatedOrderId||row.task.relatedOrderId}}</small></div>
          <strong v-else-if="column.key==='quantity'">{{formatStockQuantity(value)}} {{row.unit}}</strong>
          <div v-else-if="column.key==='due'" class="pm-cell-stack"><span>{{value||'未设置'}}</span><small v-if="row.late">已延期</small></div>
          <span v-else-if="column.key==='remaining'">{{row.task.cancelled?0:value}}</span>
          <div v-else-if="column.key === 'requester'" class="pm-cell-stack"><span>{{value}}</span><small>{{row.buyer}}</small></div>
          <span v-else>{{value}}</span></template
        ><template #action="{row}"><button type="button" class="pm-link" @click="emit('open',`demand:${row.id}`)">查看进度</button></template></DataTable
      >
      <footer class="pm-table-footer pm-stock-method-note">
        计算口径：可分配库存 = 启用范围的合格在库 − 仓储锁定 − 全部采购账套有效库存计划；待检不参与抵扣。
      </footer>
    </template>
    <template v-if="remote&&tab==='inventory'" #pagination><WorkbenchPagination :result="pageResult" :loading="pageLoading" unit="条物料" @change="emit('list-change',$event)" /></template>
    <template #detail><slot name="detail" /></template>
  </TaskListLayout>
    <PlatformDetailDrawer :open="Boolean(selectedDemand)" :suspended="suspended" labelled-by="pm-stock-demand-title" @close="emit('close')"><template v-if="selectedDemand"><header class="pm-drawer-header"><div><h2 id="pm-stock-demand-title">{{selectedDemand.name}}</h2><p>{{selectedDemand.source}} · {{selectedDemand.taskId}}</p></div><button type="button" class="pm-icon-button" aria-label="关闭备库详情" @click="emit('close')"><X :size="19"/></button></header><div class="pm-drawer-body pm-task-drawer-body"><StockDemandContent :row="selectedDemand"/></div><footer class="pm-drawer-footer"><button type="button" class="pm-button" @click="emit('close')">关闭</button><ProcurementDisabledHint v-if="!selectedDemand.task.receivedAt&&!selectedDemand.task.cancelled&&selectedDemand.sourceKind!=='task-extra'" :disabled="!writable||!canDemand(state)" :reason="(!writable) ? (readOnlyReason(state)) : (!canDemand(state)) ? ('当前账号没有新增或修改采购需求的权限。') : ''"><button type="button" class="pm-button" :disabled="!writable||!canDemand(state)" @click="emit('action','cancelStock',{demandId:selectedDemand.demandId})">撤销申请</button></ProcurementDisabledHint><button v-if="!selectedDemand.task.cancelled" type="button" class="pm-button pm-primary" @click="emit('task',selectedDemand.taskId)">查看流程 / 办理</button></footer></template></PlatformDetailDrawer>
    <PlatformDetailDrawer
      :open="Boolean(item)"
      :suspended="suspended"
      labelled-by="pm-stock-title"
      @close="emit('close')"
      ><template v-if="item"
        ><header class="pm-drawer-header">
          <span class="pm-drawer-icon"><Boxes :size="21" /></span>
          <div>
            <h2 id="pm-stock-title">{{ item.name }}</h2>
            <p>{{ item.code }} <StatusBadge :value="item.status" /></p>
          </div>
          <button
            type="button"
            class="pm-icon-button"
            aria-label="关闭物品详情"
            @click="emit('close')"
          >
            <X :size="19" />
          </button>
        </header>
        <div class="pm-drawer-body pm-task-drawer-body">
          <section class="pm-info-section pm-stock-detail-summary">
            <h3>库存判断</h3>
            <dl class="pm-fields-grid">
              <div><dt>备库状态（全公司）</dt><dd><StatusBadge :value="item.status" /></dd></div>
              <div><dt>可分配库存</dt><dd>{{ formatStockQuantity(item.warehouseExact?.available ?? item.available) }} {{ item.unit }}</dd></div>
              <div><dt>周期缺口（全公司）</dt><dd>{{ formatStockQuantity(item.gap) }} {{ item.unit }}</dd></div>
              <div><dt>建议备库（全公司）</dt><dd>{{ formatStockQuantity(item.suggested) }} {{ item.unit }}</dd></div>
            </dl>
          </section>
          <WarehouseInventorySources v-if="item.globalStock" :item="item" :title="company ? `${companyName}库存来源` : '全公司库存来源'" />
          <section class="pm-info-section">
            <h3>库存与补货参数</h3>
            <p v-if="item.globalStock" class="pm-muted">库存范围：{{ companyName }}；补货参数、在途／在产与周期建议按当前采购账套、全公司库存测算。</p>
            <dl class="pm-fields-grid">
              <div
                v-for="[label, value] in [
                  ['规格型号', item.model],
                  ['单位', item.unit],
                  ...(item.warehouseAsOf ? [['仓储来源时间', item.warehouseAsOf]] : []),
                  ...(state.server ? [['合格现存', formatStockQuantity(item.warehouseExact?.qualified ?? item.qualified)]] : [['迈杰教育库存', formatStockQuantity(item.stock.mj)], ['宝诺智能库存', formatStockQuantity(item.stock.bn)]]),
                  ['仓储锁定', formatStockQuantity(item.warehouseExact?.occupied ?? item.occupied)],
                  ['全部账套采购计划', formatStockQuantity(item.warehouseExact?.planned ?? item.planned ?? 0)],
                  ['待检', formatStockQuantity(item.warehouseExact?.pending ?? item.pending)],
                  ['可用库存', formatStockQuantity(item.warehouseExact?.available ?? item.available)],
                  ['采购在途', formatStockQuantity(item.inTransit)],
                  ['生产待入库', formatStockQuantity(item.productionIncoming)],
                  ['周期内有效补货', formatStockQuantity(item.incoming)],
                  ['周期预计库存', formatStockQuantity(item.projected)],
                  ['安全库存（仓储）', formatStockQuantity(item.warehouseExact?.safety ?? item.safety)],
                  ['目标库存', formatStockQuantity(item.target)],
                  ['补货周期', item.cycle == null ? '—' : `${item.cycle} 天`],
                  ['日均耗用', formatStockQuantity(item.daily)],
                  ['周期缺口', formatStockQuantity(item.gap)],
                  ['建议补货', formatStockQuantity(item.suggested)],
                ]"
                :key="label"
              >
                <dt>{{ label }}</dt>
                <dd>{{ value ?? '—' }}</dd>
              </div>
            </dl>
          </section>
          <section v-if="!item.globalStock || !allAccounts" class="pm-info-section"><h3>建议新增备库（全公司测算）</h3><strong>{{formatStockQuantity(item.suggested)}} {{item.unit}}</strong><p class="pm-muted">测算目标 {{formatStockQuantity(item.effectiveTarget ?? item.target)}} −（全公司可用 {{formatStockQuantity(item.globalWarehouseExact?.available ?? item.warehouseExact?.available ?? item.available)}} ＋ 周期内预计入库 {{formatStockQuantity(item.incoming)}} − 周期内预计耗用 {{formatStockQuantity(item.cycle*item.daily)}}）。</p><p v-if="item.daysLeft!==null" class="pm-muted">当前可用库存约可支撑 {{item.daysLeft}} 天，补货周期 {{item.cycle}} 天。</p></section>
          <section class="pm-info-section"><h3>关联备库需求</h3><ul class="pm-document-list"><li v-for="d in allDemands.filter(d=>d.code===item.code&&d.unit===item.unit)" :key="d.id"><button type="button" class="pm-link" @click="emit('open',`demand:${d.id}`)">{{d.source}} · {{d.taskId}}</button><StatusBadge :value="d.status"/><small>{{d.quantity}} {{d.unit}} · {{d.due}}</small></li></ul><p v-if="!allDemands.some(d=>d.code===item.code&&d.unit===item.unit)" class="pm-muted">暂无关联备库需求。</p></section>
          <section class="pm-info-section">
            <h3>计算口径</h3>
            <p class="pm-muted">
              周期缺口 = 安全库存 − 周期预计库存（最低为 0）。
            </p>
            <p class="pm-muted">安全库存读取仓储物料档案。周期预计库存 = 全公司可用库存 + 当前账套周期内有效补货 − 周期耗用；测算目标取目标库存与仓储安全库存的较大值，按差额建议备库，公司筛选不改变测算。</p>
          </section>
        </div>
        <footer class="pm-drawer-footer">
          <button type="button" class="pm-button" @click="emit('close')">
            关闭</button
          ><ProcurementDisabledHint :disabled="Boolean(itemActionReason(item, true))" :reason="itemActionReason(item, true)"><button
            type="button"
            class="pm-button"
            :disabled="Boolean(itemActionReason(item, true))"
            @click="emit('action', 'stockSettings', { stockId: item.id })"
          >
            配置库存参数</button
          ></ProcurementDisabledHint><ProcurementDisabledHint :disabled="Boolean(itemActionReason(item))" :reason="itemActionReason(item)"><button
            type="button"
            class="pm-button pm-primary"
            :disabled="Boolean(itemActionReason(item))"
            @click="
              emit('action', 'demand', {
                stockId: item.id,
                suggested: item.suggested,
              })
            "
          >
            申请备库
          </button></ProcurementDisabledHint>
        </footer></template
      ></PlatformDetailDrawer
    >
</template>
