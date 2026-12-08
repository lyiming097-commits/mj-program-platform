<script setup>
import PrePurchaseDocuments from '../components/procurement/PrePurchaseDocuments.vue';

import WorkbenchPagination from '../components/procurement/WorkbenchPagination.vue';
import WorkbenchReadState from '../components/procurement/WorkbenchReadState.vue';
import { usePurchaseFollowupList } from '../composables/usePurchaseFollowupList.js';
import TaskListLayout from "../components/procurement/TaskListLayout.vue";
import { useTableFilterDefinitions, useTableFilters } from "../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../domain/table-filter-definitions.js";
import { computed, ref } from 'vue';
import { CalendarClock, PackageCheck, PackageOpen, ClockAlert, TriangleAlert, RotateCcw, ListTodo, List, ClipboardCheck, CircleCheck } from '@lucide/vue';
import DataTable from '../components/procurement/DataTable.vue';

import PlanTableCell from '../components/procurement/PlanTableCell.vue';
import MetricStrip from '../components/procurement/MetricStrip.vue';
import { PLAN_TABS, PLAN_CARDS, OUTSOURCING_CARDS, matchesPlanTab, visiblePlanRows } from "../domain/purchase-plan.js";
import { purchaseRows } from '../domain/selectors.js';
import { roleName } from "../domain/constants.js";

import { downloadCsv, groupedRows } from '../domain/progress-table.js';
import { activeFilterKeys, clearTableFilters, filterRows, uniqueFilterOptions } from '../domain/table-filters.js';
const props=defineProps({state:Object,writable:{type:Boolean,default:true},query:String,detailOpen:Boolean,detailWidth:Number,standalone:Boolean,urlSearch:String,suspended:Boolean,requestLeave:Function,toolbarTarget:Object,kind:{type:String,default:'all'}});const emit=defineEmits(['open','query-change','action','detail-width-change','list-change','dirty-change','busy-change']);

const outsourcing=computed(()=>(props.kind==='outsource'));
const listName=computed(()=>outsourcing.value?'委外跟进':'采购计划');
const cards=computed(()=>outsourcing.value?OUTSOURCING_CARDS:PLAN_CARDS);
const documentMode=computed(()=>(new URLSearchParams(props.urlSearch).get('planSection')==='documents'));
const documentRef=ref(null);
const remote=usePurchaseFollowupList(props,emit,{enabled:()=>!documentMode.value});
const tab=props.state.server?remote.tab:ref('follow'),scope=props.state.server?remote.scope:ref('all'),group=props.state.server?remote.group:ref(''),sort=props.state.server?remote.sort:ref('risk'),filters=props.state.server?remote.filters:useTableFilters({supplier:'',purpose:''});
const category=computed({get:()=>filters.value.category||'',set:value=>updateFilter({key:'category',value})});
const all=computed(()=>purchaseRows(props.state).filter(row=>props.kind==='all'||(row.contractKind==='outsourcing'?'outsource':'purchase')===props.kind));
const actor=computed(()=>props.state.server?props.state.context.userName:roleName(props.state.context.role));
const buyerOptions=computed(()=>[
 ...(actor.value?[{value:actor.value,label:`我负责的（${actor.value}）`}]:[]),
 ...uniqueFilterOptions(all.value,'buyer').filter(option=>option.value!==actor.value),
]);
const filterDefinitions=useTableFilterDefinitions(()=>({supplier:{type:'select',...optionConfig('supplier')},purpose:{type:'select',...optionConfig('purpose')}}), () => rangeDefinitions({dates:["due"],none:["action"]}, {
 due:{placeholder:outsourcing.value?"选择计划回库日期范围":"选择计划到货日期范围"},
 buyer:{type:'select',...(props.state.server?optionConfig('buyer'):{options:buyerOptions.value}),searchable:true},
 category:{type:'select',...optionConfig('category'),searchable:true},
}));
const scoped=computed(()=>(all.value));
const filtered=computed(()=>filterRows(scoped.value,filters.value,filterDefinitions.value));
const tabs=computed(()=>props.state.server?(remote.result.value?.tabs||PLAN_TABS.map(([id,label])=>({id,label,count:0}))):PLAN_TABS.map(([id,label])=>({id,label,count:filtered.value.filter(p=>matchesPlanTab(p,id)).length})));
const cardIcons={follow:ListTodo,all:List,todayExpected:CalendarClock,todayActual:PackageCheck,remaining:PackageOpen,delayed:ClockAlert,pendingInspection:ClipboardCheck,inspection:TriangleAlert,returns:RotateCcw,completed:CircleCheck};
const metrics=computed(()=>cards.value.map(([id,label,note])=>({
 id,label,note,icon:cardIcons[id],unit:'项',
 value:props.state.server&&props.state.context.account&&(!remote.supported.value||!remote.result.value?.tabs)?'—':tabs.value.find(item=>item.id===id)?.count??0,
 clickable:true,active:tab.value===id,
 tone:['delayed','inspection','returns'].includes(id)?'danger':id==='todayActual'?'success':'',
})));
const optionConfig=key=>props.state.server?{options:[],fetchOptions:remote.supported.value&&props.state.context.account?remote.options(key):null,fetchKey:remote.fetchKey.value,searchable:true}:{options:uniqueFilterOptions(all.value,key)};

const rows=computed(()=>props.state.server?remote.rows.value:visiblePlanRows(filtered.value,tab.value,sort.value));
const groups=computed(()=>group.value?groupedRows(rows.value,[group.value],(columns.value)).map(g=>({...g,count:remote.result.value?.groupMeta?.[g.key]?.count??g.count})):null);
const desktopColumns=[{key:'id',label:'采购单 / 货品',width:280},{key:'supplier',label:'供应商',width:160},{key:'buyer',label:'采购负责人',width:125},{key:'category',label:'货品分类',width:110},{key:'received',label:'到货进度',width:150},{key:'due',label:'计划与预计到货',width:165},{key:'inspection',label:'仓库验货',width:145},{key:'purpose',label:'采购用途',width:210},{key:'note',label:'延期原因 / 跟进备注',width:240},{key:'action',label:'操作',width:110}];
const columns=computed(()=>(outsourcing.value?desktopColumns.filter(column=>column.key!=='inspection').map(column=>({...column,label:({id:'委外合同 / 加工件',received:'回库进度',due:'计划与预计回库',purpose:'关联任务'})[column.key]||column.label})):desktopColumns));
const hasFilters=computed(()=>activeFilterKeys(filters.value).length>0);
const filterLabels={supplier:'供应商',purpose:'采购用途',due:'计划到货日期',buyer:'采购负责人',category:'货品分类'};
function filterSummaryValue(value,definition){
 if(Array.isArray(value)) return value.map(item=>definition.options?.find(option=>String(option.value)===String(item))?.label||item).join('、');
 if(value&&typeof value==='object'){
  const from=value.from??value.min??'',to=value.to??value.max??'';
  if(from&&to)return `${from} 至 ${to}`;
  if(from)return `${from} 起`;
  if(to)return `截至 ${to}`;
 }
 return definition.options?.find(option=>String(option.value)===String(value))?.label||String(value);
}
const filterSummaryItems=computed(()=>activeFilterKeys(filters.value).map(key=>{
 const definition=filterDefinitions.value[key]||{};
 return definition.type==='none'?null:{key,label:outsourcing.value&&key==='due'?'计划回库日期':filterLabels[key]||key,value:filterSummaryValue(filters.value[key],definition)};
}).filter(item=>item&&item.value));
function updateFilter({key,value}){filters.value={...filters.value,[key]:value};}
function clearFilters(){
 if(props.state.server){remote.set({planFilters:null,planScope:null,planGroup:null,planSort:null,planStatus:'all',q:null,page:1});return;}
 filters.value=clearTableFilters(filters.value);
 return;
 scope.value='all'; category.value=''; group.value=''; sort.value='risk'; tab.value='all'; if(props.query)emit('query-change','');
}
function exportRows(){
 if(documentMode.value)return documentRef.value?.exportRows();
 if(props.state.server)return remote.exportRows(columns.value);
 const exported=(groups.value)?groups.value.flatMap(group=>group.rows):rows.value;
 downloadCsv(columns.value,exported,listName.value);
}
defineExpose({exportRows,refreshList:()=>documentMode.value?documentRef.value?.refreshList():remote.refresh(),discard:()=>documentRef.value?.discard(),group,sort});
</script>
<template>
 <TaskListLayout
    
    :detail-open="detailOpen"
    :detail-width="detailWidth"
    class="pm-plan-workspace"
    :aria-label="`${listName}工作台`"
    @detail-width-change="emit('detail-width-change', $event)"
  >
    <template #header>
  
  <template v-if="!documentMode">
  
  <MetricStrip  class="pm-plan-status-cards" role="group" :aria-label="`${listName}状态卡片`" :items="metrics" @select="tab=$event"/>
  <p v-if="state.server && remote.compatibilityMessage.value" class="pm-inline-warning" role="status">{{ remote.compatibilityMessage.value }}</p>
  <div v-if="(hasFilters)" class="pm-plan-status-row">
   <div class="pm-plan-status-actions">
    <button type="button" class="pm-button pm-small" @click="clearFilters"><RotateCcw :size="14"/>清空筛选</button>
   </div>
  </div>
  <div v-if="(filterSummaryItems.length)" class="pm-filter-summary pm-plan-filter-summary" aria-live="polite"><span>共 {{ remote.result.value?.total ?? rows.length }} 条</span><span v-for="item in filterSummaryItems" :key="item.key" class="pm-filter-chip">{{ item.label }}：{{ item.value }}</span></div>
  
  
  </template>
    </template>
    <template #default><PrePurchaseDocuments v-if="documentMode" ref="documentRef" :key="kind" :kind="kind==='outsource'?'outsource':'purchase'" :toolbar-target="toolbarTarget" :state="state" :writable="writable" :url-search="urlSearch" :suspended="suspended" :request-leave="requestLeave" @open="(id,mode)=>emit('open',id,mode)" @list-change="(patch)=>emit('list-change',patch)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)"/><template v-else><WorkbenchReadState v-if="state.server" :loading="false" :error="remote.error.value" @retry="remote.refresh"/><DataTable :loading="remote.loading.value" :columns="columns" :rows="rows" :groups="groups" :label="`${listName}表`" :freeze="(2)" :empty-text="`暂无符合条件的${listName}`" filterable :filters="filters" :filter-definitions="filterDefinitions" :filtered-fields="activeFilterKeys(filters)" @filter="updateFilter" @open="emit('open',$event.id)"><template #empty><strong>{{ remote.compatibilityMessage.value || `暂无符合条件的${listName}` }}</strong><span v-if="remote.supported.value">{{ outsourcing?'调整状态、负责人或筛选条件，查看其他委外明细。':'调整状态、负责人或筛选条件，查看其他采购。' }}</span><button v-if="(hasFilters)" type="button" class="pm-button pm-small" @click="clearFilters">清空筛选</button></template><template #cell="{row,column}">
   <PlanTableCell :row="row" :column="column" :state="state"  :outsourcing="outsourcing" @open="emit('open',$event)" @action="(kind,payload)=>emit('action',kind,payload)"/>
  </template></DataTable><WorkbenchPagination v-if="state.server" :result="remote.result.value" :loading="remote.loading.value"  @change="remote.set($event)"/><footer v-else class="pm-table-footer"><span>共 {{rows.length}} 条记录<span > · 前 2 列已冻结</span></span></footer>
    </template></template>
    <template #detail><slot name="detail" /></template>
  </TaskListLayout>
</template>

<style scoped>
 .pm-plan-workspace.pm-task-list-layout :deep(.pm-task-list-pane) {
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  padding: 0;
 }
.pm-plan-workspace :deep(.pm-metrics.pm-plan-status-cards) { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.pm-plan-workspace :deep(.pm-metrics.pm-plan-status-cards .pm-metric) { min-height: 68px; padding: 8px 10px; gap: 4px 8px; }
.pm-plan-workspace :deep(.pm-metrics.pm-plan-status-cards .pm-metric small) { line-height: 16px; }
.pm-plan-status-row { display: flex; align-items: center; justify-content: flex-end; min-width: 0; gap: 8px; }
.pm-plan-status-actions { display: flex; align-items: center; flex: 0 0 auto; gap: 8px; }
@container task-list (min-width: 720px) {
  .pm-plan-workspace :deep(.pm-metrics.pm-plan-status-cards) { grid-template-columns: repeat(4, minmax(0, 1fr)); }
 }
@container task-list (min-width: 960px) {
  .pm-plan-workspace :deep(.pm-metrics.pm-plan-status-cards) { grid-template-columns: repeat(5, minmax(0, 1fr)); }
 }
</style>
