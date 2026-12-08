<script setup>
import {computed,ref,watch,nextTick} from 'vue';
import {LockKeyhole} from '@lucide/vue';
import ProcurementFilterControl from '../../procurement/ProcurementFilterControl.vue';
import ProcurementRangeFilter from '../../procurement/ProcurementRangeFilter.vue';
import WorkbenchPagination from '../../procurement/WorkbenchPagination.vue';
import {hours,execution,schedule,shops} from './aps-domain.js';
const props=defineProps({result:Object,loading:Boolean,stale:Boolean,busy:Boolean,plan:Object,filters:Object,searchText:String,columns:String,queryKey:String});
const emit=defineEmits(['page','action']);
const riskLabels={overdue:'计划逾期',delivery:'超交期',hours:'缺少工时',material:'材料待核对',shortage:'实领未齐',execution:'缺少有效执行任务'};
const scroller=ref(null);
const optional=[{key:'quantity',label:'明细进度'},{key:'due',label:'交期'},{key:'hours',label:'剩余人时'},{key:'risk',label:'风险'}];
const visible=computed(()=>new Set((props.columns||'quantity,due,hours,risk').split(',')));
const unavailable=computed(()=>props.loading||props.stale);
const items=computed(()=>props.result.items||[]);
const groups=computed(()=>{if(props.filters.group!=='order')return [{id:'all',items:items.value}];const list=[];for(const task of items.value){let group=list[list.length-1];if(group?.id!==task.orderId){group={id:task.orderId,number:task.orderNumber,items:[]};list.push(group);}group.items.push(task);}return list;});
const colCount=computed(()=>11+optional.filter(x=>visible.value.has(x.key)).length);
const filtered=computed(()=>['workshop','q','scheduleState','executionState','priority','locked','risk','dueStart','dueEnd','state','metric'].some(key=>props.filters[key]!==''&&props.filters[key]!=null));
const sortOptions=[{value:'sequence',label:'最近下达'},{value:'due',label:'交期由近到远'},{value:'-due',label:'交期由远到近'},{value:'priority',label:'优先级从高到低'},{value:'hours',label:'剩余人时从少到多'},{value:'-hours',label:'剩余人时从多到少'}];
function set(key,value){emit('action','task-filter',{[key]:value});}
function clearFilters(){emit('action','task-filter',{apsWorkshop:null,apsSchedule:null,apsExecution:null,apsQ:null,apsPriority:null,apsLocked:null,apsRisk:null,apsDueStart:null,apsDueEnd:null,apsState:null,apsMetric:null});}
function dueRange(value){emit('action','task-filter',{apsDueStart:value.from,apsDueEnd:value.to});}
function column(key,on){const values=new Set(visible.value);on?values.add(key):values.delete(key);set('apsColumns',[...values].join(',')||'none');}
function closeDetails(event){const node=event.currentTarget;node.open=false;node.querySelector('summary')?.focus();}
watch(()=>props.queryKey,async()=>{await nextTick();if(scroller.value)scroller.value.scrollTop=0;});
</script>
<template>
 <section class="aps-view-body aps-task-view" aria-label="已下达生产任务单" :aria-busy="loading">
  <section class="aps-panel aps-table-area pm-table-panel">
   <header class="aps-task-table-tools">
    <slot name="task-mode"/>
    <div class="aps-task-display-tools">
     <label><span class="pm-sr-only">排序</span><ProcurementFilterControl size="compact" :model-value="filters.sort" :options="sortOptions" :clearable="false" aria-label="任务排序" @update:model-value="set('apsSort',$event)"/></label>
     <label><span class="pm-sr-only">分组</span><ProcurementFilterControl size="compact" :model-value="filters.group" :options="[{value:'order',label:'按订单分组'}]" aria-label="任务分组" placeholder="不分组" @update:model-value="set('apsGroup',$event)"/></label>
     <details class="aps-task-columns" @keydown.esc.stop.prevent="closeDetails"><summary>显示列</summary><div><label v-for="c in optional" :key="c.key"><input type="checkbox" :checked="visible.has(c.key)" @change="column(c.key,$event.target.checked)"/>{{c.label}}</label></div></details>
     <button v-if="filtered" class="pm-link" type="button" @click="clearFilters">清空筛选</button>
    </div>
    <span v-if="loading" role="status" class="aps-caption">正在更新列表…</span><span v-else-if="stale" role="status" class="aps-caption">列表更新失败，当前显示上次结果。</span>
   </header>
   <p v-if="filters.state" class="aps-task-legacy-filter">旧链接筛选：{{{unscheduled:'未完整排程且未开工',scheduled:'已排程',running:'生产中',done:'已完成'}[filters.state]}} <button type="button" class="pm-link" @click="set('apsState',null)">清除此条件</button></p>
   <div ref="scroller" class="pm-table-region aps-task-scroll" tabindex="0" aria-label="生产任务单表">
    <table class="pm-table aps-task-table" aria-label="生产任务单列表"><colgroup>
     <col class="aps-task-col-identity"/><col class="aps-task-col-contract"/><col class="aps-task-col-workshop"/><col class="aps-task-col-meta"/><col class="aps-task-col-meta"/><col class="aps-task-col-meta"/>
     <col v-if="visible.has('quantity')" class="aps-task-col-quantity"/><col v-if="visible.has('due')" class="aps-task-col-due"/>
     <col class="aps-task-col-plan"/><col v-if="visible.has('hours')" class="aps-task-col-hours"/><col class="aps-task-col-priority"/><col class="aps-task-col-locked"/><col class="aps-task-col-state"/><col class="aps-task-col-state"/><col v-if="visible.has('risk')" class="aps-task-col-risk"/>
    </colgroup><thead class="pm-table-head"><tr>
     <th scope="col" class="aps-task-identity">任务单编号</th><th scope="col">合同与订单</th><th scope="col">车间</th><th scope="col">制单日期</th><th scope="col">车间组长</th><th scope="col">编制人</th>
     <th v-if="visible.has('quantity')" scope="col">明细进度</th><th v-if="visible.has('due')" scope="col">最早纳期</th>
     <th scope="col">计划日期</th><th v-if="visible.has('hours')" scope="col">剩余人时</th><th scope="col">优先级</th><th scope="col">锁定状态</th><th scope="col">排程状态</th><th scope="col">生产状态</th><th v-if="visible.has('risk')" scope="col">风险</th>
    </tr><tr class="pm-table-filter-row" aria-label="任务列表表头筛选">
     <th class="aps-task-identity"><ProcurementFilterControl size="compact" inline type="search" :model-value="searchText" aria-label="APS任务搜索" placeholder="单号、合同、订单、货品" :disabled="busy" @update:model-value="emit('action','task-search',$event)"/></th>
     <th aria-hidden="true"></th>
     <th><ProcurementFilterControl size="compact" :model-value="filters.workshop" :options="Object.entries(shops).map(([value,label])=>({value,label}))" aria-label="APS车间" placeholder="全部车间" :disabled="busy" @update:model-value="set('apsWorkshop',$event)"/></th>
     <th aria-hidden="true"></th><th aria-hidden="true"></th><th aria-hidden="true"></th>
     <th v-if="visible.has('quantity')" aria-hidden="true"></th>
     <th v-if="visible.has('due')"><ProcurementRangeFilter type="date-range" :model-value="{from:filters.dueStart||'',to:filters.dueEnd||''}" placeholder="交期范围" aria-label="任务交期范围" :disabled="busy" @update:model-value="dueRange"/></th>
     <th aria-hidden="true"></th><th v-if="visible.has('hours')" aria-hidden="true"></th>
     <th>
      <ProcurementFilterControl size="compact" :model-value="filters.priority" :options="[{value:'0',label:'普通'},{value:'1',label:'优先'},{value:'2',label:'紧急'}]" aria-label="任务优先级" placeholder="全部优先级" :disabled="busy" @update:model-value="set('apsPriority',$event)"/>
     </th><th>
      <ProcurementFilterControl size="compact" :model-value="filters.locked" :options="[{value:'true',label:'已锁定'},{value:'partial',label:'部分锁定'},{value:'false',label:'未锁定'}]" aria-label="任务锁定" placeholder="全部锁定状态" :disabled="busy" @update:model-value="set('apsLocked',$event)"/>
     </th><th>
      <ProcurementFilterControl size="compact" :model-value="filters.scheduleState" :options="[{value:'none',label:'未排程'},{value:'partial',label:'部分排程'},{value:'full',label:'已排程'}]" aria-label="APS排程状态" placeholder="全部排程状态" :disabled="busy" @update:model-value="set('apsSchedule',$event)"/>
     </th><th>
      <ProcurementFilterControl size="compact" :model-value="filters.executionState" :options="[{value:'pending',label:'未开工'},{value:'running',label:'生产中'},{value:'done',label:'已完成'}]" aria-label="APS生产状态" placeholder="全部生产状态" :disabled="busy" @update:model-value="set('apsExecution',$event)"/>
     </th>
     <th v-if="visible.has('risk')"><ProcurementFilterControl size="compact" :model-value="filters.risk" :options="[{value:'any',label:'全部风险'},{value:'overdue',label:'计划逾期'},{value:'delivery',label:'超交期'},{value:'hours',label:'缺少工时'},{value:'material',label:'材料待核对'},{value:'shortage',label:'实领未齐'},{value:'execution',label:'缺少有效执行任务'}]" aria-label="任务风险类型" placeholder="不限风险" :disabled="busy" @update:model-value="set('apsRisk',$event)"/></th>
    </tr></thead>
     <tbody v-for="(group,index) in groups" :key="group.id+':'+index">
      <tr v-if="filters.group==='order'" class="aps-task-order"><th :colspan="colCount" scope="rowgroup">订单 {{group.number}}<span>共 {{result.groupMeta?.find(x=>x.id===group.id)?.total||group.items.length}} 张 · 本页 {{group.items.length}} 张{{(result.groupMeta?.find(x=>x.id===group.id)?.total||0)>group.items.length?'（跨页）':''}}</span></th></tr>
      <tr v-for="sheet in group.items" :key="sheet.id" :data-sheet-id="sheet.id">
       <td class="aps-task-identity"><button type="button" class="pm-link aps-task-name" @click="emit('action','sheet-detail',sheet)">{{sheet.number}}</button><small v-if="sheet.preparationState==='pending'">待配置工艺／待安排</small><small v-else-if="sheet.preparationState==='mapping'">用料映射待确认</small></td>
       <td class="aps-task-contract"><span :title="sheet.contractName">{{sheet.contractName||'—'}}</span><small>{{sheet.orderNumber||'—'}}</small></td>
       <td>{{sheet.workshopName}}</td>
       <td>{{sheet.documentDate||'—'}}</td><td>{{sheet.leaderName||'—'}}</td><td>{{sheet.compilerName||'—'}}</td>
       <td v-if="visible.has('quantity')" class="aps-number">{{sheet.lineCount}} 条<small>已完成 {{sheet.completedLineCount}} 条</small></td>
       <td v-if="visible.has('due')">{{sheet.due||'未设置'}}</td>
       <td>{{sheet.start||'—'}}<small>至 {{sheet.end||'—'}}</small></td>
       <td v-if="visible.has('hours')" class="aps-number">{{hours(sheet.remainingHours)}}</td>
       <td>{{['普通','优先','紧急'][sheet.priority]}}</td>
       <td><span v-if="sheet.locked==='true'" class="aps-lock"><LockKeyhole :size="12"/>已锁定</span><span v-else>{{sheet.locked==='partial'?'部分锁定':'未锁定'}}</span></td>
       <td><span class="aps-tag" :class="sheet.scheduleState==='full'?'aps-tag-blue':'aps-tag-amber'">{{sheet.scheduleState==='partial'?'部分排程':schedule[sheet.scheduleState]}}</span></td>
       <td><span class="aps-status-dot" :class="'is-'+sheet.executionState"></span>{{execution[sheet.executionState]}}</td>
       <td v-if="visible.has('risk')">
        <span v-for="risk in sheet.riskDetails" :key="risk.code" class="aps-task-risk">{{riskLabels[risk.code]||risk.code}} · {{risk.count}}</span>
        <span v-if="!sheet.riskDetails.length" class="aps-muted">—</span>
       </td>
      </tr>
     </tbody>
    </table><p v-if="!items.length" class="aps-empty">{{filtered?'当前筛选条件下没有任务单。':'暂无已下达的生产任务单。'}}</p>
   </div>
   <WorkbenchPagination :result="result" :loading="unavailable" unit="张任务单" @change="emit('page',$event)"/>
  </section>
 </section>
</template>
