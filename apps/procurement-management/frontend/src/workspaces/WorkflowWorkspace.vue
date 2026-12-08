<script setup>
import { formatDecimal } from '../domain/stock-quantity.js';
import { useWorkbenchList, urlObject } from '../composables/useWorkbenchList.js';
import WorkbenchPagination from '../components/procurement/WorkbenchPagination.vue';
import WorkbenchReadState from '../components/procurement/WorkbenchReadState.vue';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';

import TaskListLayout from "../components/procurement/TaskListLayout.vue";
import { useTableFilterDefinitions } from "../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../domain/table-filter-definitions.js";
import { computed, nextTick, ref, watch } from "vue";
import { ChevronDown, ChevronRight } from "@lucide/vue";
import { useWorkflowGroups } from '../composables/useWorkflowGroups.js';
import DataTable from "../components/procurement/DataTable.vue";

import StatusBadge from "../components/procurement/StatusBadge.vue";

import { timeProgressTooltip } from "../domain/workflow.js";
import { workflowDeliveryFilterDefinition } from "../domain/workflow-delivery-filter.js";
import { canReview } from "../domain/access.js";
import { WORKFLOW_TABS } from "../domain/constants.js";

import { activeFilterKeys } from "../domain/table-filters.js";
const props=defineProps({state:Object,query:String,detailOpen:Boolean,detailWidth:Number,workflowTab:String,focusTaskId:String,urlSearch:String});
const emit=defineEmits(['open','action','bom','query-change','detail-width-change','tab-change','list-change']);

const tab=computed(()=>props.workflowTab||'all');
const filters=computed(()=>urlObject(props.urlSearch,'workflowFilters'));
const list=useWorkbenchList({state:computed(()=>props.state), mode:'workflow', search:()=>props.urlSearch, query:()=>props.query, onPage:(patch,replace)=>emit('list-change',patch,replace)});
const {rows,result,loading,error}=list;
const grouping=computed(()=>(['pending','purchase'].includes(tab.value)));
const groupState=useWorkflowGroups({state:computed(()=>props.state),tab,enabled:grouping,rows,result});
const {groups,collapsed:collapsedGroups,updateCollapsed}=groupState;
const ownerHeadingTones=['blue','green','purple','orange','cyan','pink'];
// Use the complete group list so folding never changes another owner's tone.
const ownerHeadingToneByKey=computed(()=>Object.fromEntries((groups.value||[])
 .filter(group=>group.depth===0&&group.buyerUserId)
 .map((group,index)=>[group.key,ownerHeadingTones[index%ownerHeadingTones.length]])));
function groupLabelDescription(group){
 return `${group.label}${group.depth===0&&group.buyerUserId===groupState.userId.value?'（本人）':''}`;
}
function groupProductDescription(group){
 return [`编码：${group.code||'无编码'}`,`型号：${group.model||'未填写'}`,group.brand?`品牌：${group.brand}`:null,`单位：${group.unit||'未填写'}`].filter(Boolean).join(' · ');
}
function groupCountDescription(group){
 const total=`共 ${group.orderTotal} 个订单 · ${group.count} 条明细`;
 return group.depth===0?`${total} · ${group.groupTotal} 个产品组；本页 ${group.pageOrderTotal} 个订单 · ${group.pageCount} 条明细 · ${group.pageGroupTotal} 个产品组`:total;
}
function groupHeadingDescription(group){
 return [groupLabelDescription(group),group.depth===1?groupProductDescription(group):null,groupCountDescription(group)].filter(Boolean).join(' · ');
}
const table=ref(null);
const desktopTabs=[WORKFLOW_TABS[0],['review','接单审批'],...WORKFLOW_TABS.slice(1)];
const tabs=computed(()=>{
 const received=result.value?.tabs||[];
 
 const counts=new Map(received.map(item=>[item.id,item.count]));
 return desktopTabs.map(([id,label])=>({id,label,count:!props.state.context.account?0:loading.value||error.value?'—':counts.get(id)??'—'}));
});
let revealedFocus='';
watch([() => props.focusTaskId, rows, tab], async () => {
 if (!props.focusTaskId) { revealedFocus=''; return; }
 await nextTick();
 if(grouping.value){
  const key=JSON.stringify([props.state.server?.access?.userId,props.state.context.account,tab.value,props.focusTaskId]);
  if(key===revealedFocus)return;
  const targets=rows.value.filter(row=>row.taskId===props.focusTaskId);
  if(targets.length)revealedFocus=key;
  for(const row of targets)table.value?.revealRow(row.id);
  await nextTick();
 }
 const target = [...document.querySelectorAll('.pm-workflow-workspace [data-task-link]')].find(el => el.dataset.taskLink === props.focusTaskId);
 target?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
});
const candidates=key=>({options:[],fetchOptions:list.options(key),fetchKey:list.fetchKey.value});
const filterDefinitions=useTableFilterDefinitions(()=>({
 ledgerId:{type:'select',...candidates('ledgerId')},buyer:{type:'select',...candidates('buyer')},sales:{type:'select',...candidates('sales')},customer:{type:'text',placeholder:'客户'},
 ...Object.fromEntries(['demandType','executionLabel','stageLabel','delivery','arrival','materialQuality','finishedInbound','finishedQuality','shipping'].map(key=>[key,{type:'select',...candidates(key)}])),
}),()=>rangeDefinitions({dates:['due'],numbers:['quantity'],none:['operation','view']},{
 quantity:{getValue:row=>row.product.quantity},delivery:{...workflowDeliveryFilterDefinition(),fetchOptions:list.options('delivery'),fetchKey:list.fetchKey.value},category:{type:'select',...candidates('category')},
}));
const currentTaskId=computed(()=>(props.detailOpen)?props.focusTaskId:null);
const selectedRows=computed(()=>rows.value.filter(row=>row.task.id===currentTaskId.value).map(row=>row.id));
const orderGroups=computed(()=>{
 const grouped=new Map();for(const row of rows.value){const key=grouping.value?JSON.stringify([row.productGroupKey,row.taskId]):row.taskId;if(!grouped.has(key))grouped.set(key,[]);grouped.get(key).push(row);}
 return [...grouped.values()];
});
const rowSpans=computed(()=>Object.fromEntries(orderGroups.value.flatMap(group=>group.map((row,index)=>[row.id,Object.fromEntries(['ledgerId','taskId','customer','buyer','stageLabel','executionPercent','operation','view'].map(key=>[key,index===0?group.length:0]))]))));
const rowClasses=computed(()=>{
 const productOrderCounts=new Map();
 return Object.fromEntries(orderGroups.value.flatMap((group,index)=>{
  let stripeIndex=index;
  if(grouping.value){
   const key=group[0].productGroupKey;
   stripeIndex=productOrderCounts.get(key)||0;
   productOrderCounts.set(key,stripeIndex+1);
  }
  return group.map(row=>[row.id,stripeIndex%2?'pm-order-group-even':'pm-order-group-odd']);
 }));
});
function exportRows(){return list.exportRows(columns.value.map(column=>column.exportKey?{...column,key:column.exportKey}:column),'采购流程任务');}
function updateFilter({key,value}){emit('list-change',{page:1,workflowFilters:JSON.stringify({...filters.value,[key]:value})});}
function clearFilters(){emit('list-change',{page:1,workflowFilters:null});}
function orderQuantity(row){
 const quantity=formatDecimal(row.quantityValue??row.product?.quantity,'');
 return quantity?`${quantity} ${row.product?.unit||'件'}`:'—';
}
defineExpose({exportRows, refreshList: () => list.refresh({keepExisting: true})});
const baseColumns=[['taskId','订单编号',175],['customer','客户',175],['code','产品编码',145],['name','产品名称',220],['quantity','订单数量',105],['category','产品类型',95],['due','要求交期',120],['buyer','采购负责人',125],['delivery','交期状态',105],['arrival','物料到货',125],['materialQuality','物料质量',125],['finishedInbound','成品入库',115],['finishedQuality','成品质量',125],['shipping','客户发货',115],['stageLabel','当前节点',135],['executionPercent','执行进度',250],['operation','当前操作',145],['view','查看',80]].map(([key,label,width])=>({key,label,width}));
const columns=computed(()=>{
 
 const items=[{key:'ledgerId',label:'公司账套',width:160,exportKey:'ledgerName'},...baseColumns.slice(0,2),{key:'demandType',label:'需求类型',width:130},{key:'executionLabel',label:'办理类型',width:115},...baseColumns.slice(2).filter(column=>column.key!=='executionPercent')];
 if(grouping.value){
  const orderIndex=items.findIndex(column=>column.key==='taskId');
  const productIndex=items.findIndex(column=>column.key==='name');
  [items[orderIndex],items[productIndex]]=[items[productIndex],items[orderIndex]];
 }
 return items;
});
function currentAction(row){
 const t=row.task,status=t.review;
 if(!t.receivedAt&&status==='pending'&&canReview(props.state))emit('action','review',{taskId:t.id});
 else if(t.canReceive)emit('action','receive',{taskId:t.id});
 else if(t.executionMode==='direct_purchase')emit('open',t.id);
 else if(t.receivedAt&&t.stage==='purchase')emit('bom',t.id);
 else emit('open',t.id);
}
function operationAction(row, value) {
 if (['接单审批','接收任务','接收产品','查看修改要求'].includes(value)) return currentAction(row);
 const node = { '查看接收明细':'pending','查看装配':'assembly','查看检验':'quality','查看入库':'warehouse','查看出库':'shipping','查看辅费':'expense','查看发票':'invoice','查看付款':'payment', '执行详情': null }[value];
 if (value === '采购办理') return emit('open',row.task.id,'direct_purchase');
 if (value === '去备料') return emit('open', row.task.id, 'purchase');
 if (value === '去装配') return emit('open', row.task.id, 'assembly');
 if (value === '辅费登记') return emit('open',row.task.id,'expense');
 if (node) return emit('open', row.task.id, node);
 return emit('open', row.task.id);
}
</script>
<template>
 <TaskListLayout
    
    :detail-open="detailOpen"
    :detail-width="detailWidth"
    class="pm-workflow-workspace"
    :class="{ 'pm-workflow-owner-product': grouping }"
    aria-label="流程节点工作台"
    @detail-width-change="emit('detail-width-change', $event)"
  >
    <template #header>
  <div v-if="(activeFilterKeys(filters).length)" class="pm-toolbar"><button v-if="activeFilterKeys(filters).length" type="button" class="pm-button" @click="clearFilters">清空表头筛选</button></div>
  <div class="pm-node-tabs" aria-label="流程节点分类"><button v-for="item in tabs" :key="item.id" type="button" :class="{active:tab===item.id}" :aria-pressed="tab===item.id" @click="emit('tab-change', item.id)">{{item.label}}<small>{{item.count}}</small></button></div>
    </template>
    <template #default><WorkbenchReadState :error="error" @retry="list.refresh"/><DataTable ref="table" v-if="!error" :groups="groups" :collapsed-groups="grouping ? collapsedGroups : null" @update:collapsed-groups="updateCollapsed" :loading="loading" :columns="columns" :rows="rows" :row-spans="rowSpans" :row-classes="(rowClasses)" :selected="selectedRows" :row-clickable="true" label="采购流程任务" :freeze-right="2" empty-text="当前分类暂无流程任务" filterable :filters="filters" :filter-definitions="filterDefinitions" :filtered-fields="activeFilterKeys(filters)" @filter="updateFilter" @open="emit('open',$event.taskId)"><template #group="{group,expanded,toggle}">
    <button type="button" class="pm-workflow-group-toggle" :class="{'pm-workflow-product-group':group.depth===1}" :aria-expanded="expanded" :data-workflow-group="group.key" :data-group-level="group.depth" :data-owner-tone="group.depth===0 ? ownerHeadingToneByKey[group.key] : undefined" @click="toggle">
      <ChevronDown v-if="expanded" :size="14"/><ChevronRight v-else :size="14"/>
      <span class="pm-workflow-group-content" :title="groupHeadingDescription(group)"><strong>{{groupLabelDescription(group)}}</strong><span v-if="group.depth===1" class="pm-workflow-group-metadata"> · {{groupProductDescription(group)}}</span><span class="pm-workflow-group-count"> · {{groupCountDescription(group)}}</span></span>
    </button>
   </template><template #header="{column}"><div v-if="column.key==='executionPercent'" class="pm-cell-stack"><span>执行进度</span><small>蓝色约定　绿色已过　橙色节点</small></div><span v-else>{{column.label}}</span></template><template #cell="{row,column,value}">
   <span v-if="column.key==='ledgerId'" class="pm-ledger-cell" tabindex="0" :title="row.ledgerName">{{row.ledgerName||'归属未确认'}}</span>
   <div v-else-if="column.key==='taskId'" class="pm-cell-stack"><button type="button" class="pm-cell-link" :data-task-link="row.taskId" :aria-current="row.task.id===currentTaskId?'true':undefined" @click="emit('open',row.taskId)">{{value}}</button></div>
   <div v-else-if="column.key==='name'" class="pm-cell-stack"><strong>{{value}}</strong><small v-if="row.product.custom">{{row.product.requirement||'定制要求待确认'}}</small></div>
   <template v-else-if="column.key==='executionPercent'"><StatusBadge v-if="row.task.stage==='completed'" value="已完成"/><div v-else-if="!row.timeProgress.started" class="pm-muted">未开始</div><div v-else class="pm-execution-time-track" aria-label="总体进度"><span class="agreed" :title="timeProgressTooltip(row.timeProgress,'agreed')"/><span class="elapsed" :class="{urgent:row.timeProgress.elapsedUrgent}" :style="{width:row.timeProgress.elapsedPercent.toFixed(2)+'%'}" :title="timeProgressTooltip(row.timeProgress,'elapsed')"/><span class="node" :style="{left:Math.min(99,row.timeProgress.nodeLeftPercent).toFixed(2)+'%',width:Math.max(1,Math.min(100-Math.min(99,row.timeProgress.nodeLeftPercent),row.timeProgress.nodePercent)).toFixed(2)+'%'}" :title="timeProgressTooltip(row.timeProgress,'node')"/></div></template>
   <div v-else-if="column.key==='stageLabel'&&row.task.receivedAt&&row.task.stage!=='completed'" class="pm-cell-stack"><StatusBadge v-for="node in row.activeNodes" :key="node.id" :value="`${node.label} ${node.timeLabel}`" :title="node.deadline?`计划完成：${node.deadline}`:''"/><span v-if="!row.activeNodes.length">{{row.stageLabel}}</span></div>
   <div v-else-if="column.key==='operation'" class="pm-operation-list">
    <ProcurementDisabledHint v-for="item in row.operations" :key="item" :disabled="item==='归档完成'" reason="归档状态只读，请通过执行详情查看。"><button type="button" class="pm-cell-link" :disabled="item==='归档完成'" :title="item==='归档完成'?'归档状态只读，请通过执行详情查看。':''" @click="operationAction(row,item)">{{item}}</button></ProcurementDisabledHint>
    <span v-if="!row.operations.length" class="pm-muted">{{row.task.stage==='completed'?'已完成':['quality','warehouse','shipping'].includes(tab)?'查看看板状态':'暂无当前操作'}}</span>
   </div>
   <button v-else-if="column.key==='view'" type="button" class="pm-cell-link" @click="emit('open',row.taskId)">执行详情</button>
   <StatusBadge v-else-if="['delivery','arrival','materialQuality','finishedInbound','finishedQuality','shipping','stageLabel'].includes(column.key)" :value="value" :title="column.key==='arrival'?row.arrivalDetail:column.key==='materialQuality'?row.qualityDetail:value"/>
   <span v-else>{{column.key==='quantity'?orderQuantity(row):value||'—'}}</span>
  </template><template #empty><strong>当前分类暂无流程任务</strong><span>请调整节点分类、客户或负责人筛选条件。</span></template></DataTable><WorkbenchPagination  :result="result" :loading="loading" :unit="grouping ? '个产品组' : '个订单'" :details="`${grouping ? `${result?.orderTotal ?? '—'} 个订单 · ` : ''}${result?.productTotal ?? '—'} 条产品记录`" @change="emit('list-change',$event)"/>
    </template>
    <template #detail><slot name="detail" /></template>
  </TaskListLayout>
</template>

<style scoped>
  /* Group headings keep their own surface when row positions or hover change. */
.pm-workflow-workspace.pm-workflow-owner-product :deep(.pm-table tbody > tr.pm-group-row > td) {
    background: var(--pm-owner-heading-background, var(--mj-workspace));
    /* Let the sticky heading follow the table viewport, rather than this cell's clip. */
    overflow: visible;
  }
.pm-workflow-owner-product :deep(.pm-group-row > td:has([data-owner-tone="blue"])) { --pm-owner-heading-background: var(--mj-primary-soft); }
.pm-workflow-owner-product :deep(.pm-group-row > td:has([data-owner-tone="green"])) { --pm-owner-heading-background: #f0fdf4; }
.pm-workflow-owner-product :deep(.pm-group-row > td:has([data-owner-tone="purple"])) { --pm-owner-heading-background: #faf5ff; }
.pm-workflow-owner-product :deep(.pm-group-row > td:has([data-owner-tone="orange"])) { --pm-owner-heading-background: #fff7ed; }
.pm-workflow-owner-product :deep(.pm-group-row > td:has([data-owner-tone="cyan"])) { --pm-owner-heading-background: #ecfeff; }
.pm-workflow-owner-product :deep(.pm-group-row > td:has([data-owner-tone="pink"])) { --pm-owner-heading-background: #fdf2f8; }
.pm-ledger-cell {display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%;}
.pm-workflow-group-toggle {
    --pm-workflow-group-indent: 12px;
    width: 100cqw;
    max-width: 100cqw;
    min-height: 40px;
    padding-inline: var(--pm-workflow-group-indent);
    flex-wrap: nowrap;
    white-space: nowrap;
    overflow-wrap: normal;
  }
.pm-workflow-group-toggle.pm-workflow-product-group { --pm-workflow-group-indent: 32px; }
.pm-workflow-group-toggle svg { flex-shrink: 0; }
/* Truncate the entire heading together so flex items never move to a new line. */
.pm-workflow-group-toggle > .pm-workflow-group-content {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font: inherit;
    color: inherit;
  }
.pm-workflow-group-metadata, .pm-workflow-group-count { font-size: 12px; color: var(--mj-muted); }
/* Keep keyboard focus visible within this mode despite the app-wide reset. */
.pm-workflow-workspace.pm-workflow-owner-product .pm-workflow-group-toggle:focus-visible, .pm-workflow-workspace.pm-workflow-owner-product :deep(.pm-row-clickable:focus-visible) {
    outline: 2px solid var(--mj-primary) !important;
    outline-offset: -2px !important;
  }
.pm-workflow-workspace :deep(.pm-table-region) {
    container-type: inline-size;
  }
.pm-workflow-workspace :deep(.pm-row-clickable) {
    cursor: pointer;
  }
.pm-workflow-workspace :deep(.pm-row-clickable:focus-visible) {
    outline: 2px solid var(--mj-primary);
    outline-offset: -2px;
  }
.pm-workflow-workspace :deep(.pm-table tbody tr.pm-row-selected > td) {
    background: var(--mj-primary-soft);
  }
.pm-workflow-workspace :deep(.pm-table tbody tr.pm-row-selected > td:has(> .pm-ledger-cell)) {
    box-shadow: inset 8px 0 0 var(--mj-primary);
  }
.pm-cell-link[aria-current="true"] {
    color: var(--mj-body);
    font-weight: 600;
  }
</style>
