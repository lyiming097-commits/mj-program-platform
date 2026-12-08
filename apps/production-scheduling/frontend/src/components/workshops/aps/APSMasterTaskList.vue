<script setup>
import {computed,ref,watch,nextTick} from 'vue';
import ProcurementFilterControl from '../../procurement/ProcurementFilterControl.vue';
import ProcurementRangeFilter from '../../procurement/ProcurementRangeFilter.vue';
import WorkbenchPagination from '../../procurement/WorkbenchPagination.vue';
import {hours,execution,shops} from './aps-domain.js';
const props=defineProps({result:Object,plan:Object,loading:Boolean,stale:Boolean,busy:Boolean,filters:Object,searchText:String,queryKey:String});
const emit=defineEmits(['action','page']);
const scroller=ref(null),items=computed(()=>props.result?.items||[]);
const groups=computed(()=>{if(props.filters.group!=='order')return [{id:'all',items:items.value}];const result=[];for(const row of items.value){let group=result.find(x=>x.id===row.orderId);if(!group){group={id:row.orderId,number:row.orderNumber,items:[]};result.push(group);}group.items.push(row);}return result;});
const riskNames={source:'来源需求待补齐',execution:'待下达／待配置',hours:'缺少工时',overdue:'计划逾期',delivery:'超交期',material:'材料待核对',shortage:'实领未齐'};
const issueNames={none:'待下达',partial:'部分下达',full:'全部下达'};
const scheduleNames={none:'未排程',partial:'部分排程',full:'已排程'};
const filtered=computed(()=>['workshop','q','dueStart','dueEnd','scheduleState','executionState','risk','state','priority','locked','metric'].some(key=>props.filters[key]!==''&&props.filters[key]!=null));
function set(key,value){emit('action','task-filter',{[key]:value});}
function clear(){emit('action','task-filter',{apsWorkshop:null,apsQ:null,apsDueStart:null,apsDueEnd:null,apsSchedule:null,apsExecution:null,apsRisk:null,apsState:null,apsPriority:null,apsLocked:null,apsMetric:null});}
watch(()=>props.queryKey,async()=>{await nextTick();if(scroller.value)scroller.value.scrollTop=0;});
</script>
<template>
 <section class="aps-view-body aps-task-view" aria-label="订单产品总任务" :aria-busy="loading">
  <section class="aps-panel aps-table-area pm-table-panel">
   <header class="aps-task-table-tools">
    <slot name="task-mode"/>
    <div class="aps-task-display-tools">
     <label><span class="pm-sr-only">排序</span><ProcurementFilterControl size="compact" :model-value="filters.sort" :clearable="false" :options="[{value:'sequence',label:'需求确认时间倒序'},{value:'due',label:'交期由近到远'},{value:'-due',label:'交期由远到近'},{value:'priority',label:'优先级从高到低'},{value:'hours',label:'剩余人时从少到多'},{value:'-hours',label:'剩余人时从多到少'}]" aria-label="总任务排序" @update:model-value="set('apsSort',$event)"/></label>
     <label><span class="pm-sr-only">分组</span><ProcurementFilterControl size="compact" :model-value="filters.group" :options="[{value:'order',label:'按订单分组'}]" placeholder="不分组" aria-label="总任务分组" @update:model-value="set('apsGroup',$event)"/></label>
     <button v-if="filtered" class="pm-link" @click="clear">清空筛选</button>
    </div>
    <span v-if="loading" class="aps-caption" role="status">正在更新总任务…</span><span v-else-if="stale" class="aps-caption" role="status">更新失败，请重试。</span>
   </header>
   <div ref="scroller" class="pm-table-region aps-task-scroll" tabindex="0" aria-label="总任务表">
    <table class="pm-table aps-task-table aps-master-table" aria-label="生产总任务列表">
     <colgroup><col style="width:190px"/><col style="width:220px"/><col style="width:125px"/><col style="width:120px"/><col style="width:120px"/><col style="width:125px"/><col style="width:110px"/><col style="width:175px"/><col style="width:120px"/><col style="width:110px"/><col style="width:180px"/></colgroup>
     <thead class="pm-table-head"><tr>
      <th scope="col">订单与合同</th><th scope="col">产品</th><th scope="col">内部生产需求</th><th scope="col">生产完成量</th><th scope="col">入库量</th><th scope="col">产品交期</th><th scope="col">下达情况</th><th scope="col">车间进度</th><th scope="col">计划日期</th><th scope="col">剩余人时</th><th scope="col">风险</th>
     </tr><tr class="pm-table-filter-row" aria-label="总任务表头筛选">
      <th><ProcurementFilterControl size="compact" inline type="search" :model-value="searchText" placeholder="订单、产品、X／SCRW" aria-label="总任务搜索" @update:model-value="emit('action','task-search',$event)"/></th><th></th><th></th>
      <th><ProcurementFilterControl size="compact" :model-value="filters.executionState" :options="[{value:'pending',label:'未开工'},{value:'running',label:'生产中'},{value:'done',label:'已完成'}]" placeholder="全部生产状态" aria-label="总任务生产状态" @update:model-value="set('apsExecution',$event)"/></th><th></th>
      <th><ProcurementRangeFilter type="date-range" :model-value="{from:filters.dueStart||'',to:filters.dueEnd||''}" aria-label="总任务交期范围" placeholder="交期范围" @update:model-value="emit('action','task-filter',{apsDueStart:$event.from,apsDueEnd:$event.to})"/></th><th></th>
      <th><ProcurementFilterControl size="compact" :model-value="filters.workshop" :options="Object.entries(shops).map(([value,label])=>({value,label}))" placeholder="全部车间" aria-label="总任务车间" @update:model-value="set('apsWorkshop',$event)"/></th>
      <th><ProcurementFilterControl size="compact" :model-value="filters.scheduleState" :options="[{value:'none',label:'未排程'},{value:'partial',label:'部分排程'},{value:'full',label:'已排程'}]" placeholder="全部排程状态" aria-label="总任务排程状态" @update:model-value="set('apsSchedule',$event)"/></th><th></th>
      <th><ProcurementFilterControl size="compact" :model-value="filters.risk" :options="[{value:'any',label:'全部风险'},...Object.entries(riskNames).map(([value,label])=>({value,label}))]" placeholder="不限风险" aria-label="总任务风险" @update:model-value="set('apsRisk',$event)"/></th>
     </tr></thead>
     <tbody v-for="group in groups" :key="group.id">
      <tr v-if="filters.group==='order'" class="aps-task-order"><th colspan="11" scope="rowgroup">订单 {{group.number}}<span>共 {{result.groupMeta?.find(x=>x.id===group.id)?.total||group.items.length}} 个 · 本页 {{group.items.length}} 个</span></th></tr>
      <tr v-for="row in group.items" :key="row.id" :data-master-id="row.id">
       <td class="aps-task-contract"><span :title="row.orderNumber">{{row.orderNumber}}</span><small :title="row.contractName">{{row.contractName||'—'}}</small></td>
       <td><button class="pm-link aps-task-name" type="button" @click="emit('action','master-detail',row)">{{row.productName}}</button><small>{{row.productCode}}<template v-if="row.productModel"> · {{row.productModel}}</template></small></td>
       <td>{{row.requiredQuantity??'待核对'}}<small v-if="row.requiredQuantity!=null">{{row.unit}}</small><small v-else>需求待确认</small></td>
       <td>{{row.producedQuantity??'待核对'}}<small>{{row.completionBasis==='pending'?'完成依据待配置':execution[row.executionState]}}<template v-if="row.productionPercent!=null"> · {{row.productionPercent}}%</template></small></td>
       <td>{{row.storedQuantity??'待核对'}}<small v-if="row.storedQuantity!=null">{{row.unit}}</small></td>
       <td>{{row.due||'待确认'}}</td><td>{{issueNames[row.issueState]}}<small v-if="row.pendingPreparationCount">{{row.pendingPreparationCount}} 条待配置</small><small v-if="row.deliveryState&&row.deliveryState!=='received'">{{row.deliveryState==='pending'?'投递中':'待核对投递'}}</small></td>
       <td><small v-for="shop in row.workshops" :key="shop.workshop">{{shops[shop.workshop]||shop.workshop}} · {{shop.sourceDemandCount}} 项来源<br/>{{shop.completedTaskCount}}／{{shop.taskCount}} 项执行完成<span v-if="shop.riskDetails?.length"> · {{shop.riskDetails.reduce((sum,risk)=>sum+risk.count,0)}} 项风险</span></small><span v-if="!row.workshops?.length" class="aps-muted">尚无执行任务</span></td>
       <td>{{row.start||'—'}}<small>至 {{row.end||'—'}}</small><small>{{scheduleNames[row.scheduleState]}}</small></td>
       <td>{{hours(row.remainingHours)}}</td>
       <td><span v-for="risk in row.riskDetails" :key="risk.code" class="aps-task-risk">{{riskNames[risk.code]||risk.code}} · {{risk.count}}</span><small v-if="row.completionBasis==='pending'">完成依据待配置</small><span v-if="!row.riskDetails.length&&row.completionBasis!=='pending'">—</span></td>
      </tr>
     </tbody>
    </table><p v-if="!items.length&&!loading&&!stale" class="aps-empty">{{filtered?'当前筛选下没有总任务。':'暂无已确认的内部生产需求，采购确认备料后同步显示。'}}</p>
   </div>
   <WorkbenchPagination :result="result" :loading="loading||stale" unit="个总任务" @change="emit('page',$event)"/>
  </section>
 </section>
</template>
