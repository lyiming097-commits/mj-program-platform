<script setup>
import {PlatformDetailDrawer} from '@platform-ui';
import {Layers,X} from '@lucide/vue';
import WorkbenchPagination from '../../procurement/WorkbenchPagination.vue';
import {hours,shops,execution} from './aps-domain.js';
const props=defineProps({open:Boolean,item:Object,loading:Boolean,error:String,busy:Boolean,suspended:Boolean});
const emit=defineEmits(['close','retry','action','page']);
</script>
<template>
 <PlatformDetailDrawer restore-focus-prevent-scroll :open="open" :suspended="suspended" labelled-by="aps-master-title" @close="emit('close')">
  <header class="pm-drawer-header"><span class="pm-drawer-icon"><Layers :size="21"/></span><div><h2 id="aps-master-title">{{item?.productName||'生产总任务'}}</h2><p v-if="item">{{item.orderNumber}} · {{item.productCode}}</p></div><button class="pm-icon-button" type="button" aria-label="关闭生产总任务" @click="emit('close')"><X :size="19"/></button></header>
  <div class="pm-drawer-body aps-sheet-body" :aria-busy="loading">
   <p v-if="loading&&!item" class="aps-loading" role="status">正在加载总任务…</p>
   <p v-if="error" class="pm-inline-warning" role="alert">{{error}} <button class="pm-link" @click="emit('retry')">重试</button></p>
   <template v-if="item">
    <dl class="aps-sheet-meta">
     <div><dt>来源订单</dt><dd>{{item.orderNumber}}</dd></div><div><dt>合同</dt><dd>{{item.contractName||'—'}}</dd></div>
     <div><dt>内部生产需求</dt><dd>{{item.requiredQuantity??'待确认'}} {{item.requiredQuantity!=null?item.unit:''}}</dd></div><div><dt>产品交期</dt><dd>{{item.due||'待确认'}}</dd></div>
     <div><dt>产品生产完成量</dt><dd>{{item.producedQuantity??'待核对'}}<small v-if="item.completionBasis==='pending'"> · 完成依据待配置</small></dd></div><div><dt>正式入库量</dt><dd>{{item.storedQuantity??'待核对'}}</dd></div>
     <div><dt>需求负责人</dt><dd>{{item.owner?.name||'—'}}</dd></div><div><dt>下达情况</dt><dd>{{{none:'待下达',partial:'部分下达',full:'全部下达'}[item.issueState]}}</dd></div>
     <div><dt>计划日期</dt><dd>{{item.start||'—'}} 至 {{item.end||'—'}}</dd></div><div><dt>剩余人时</dt><dd>{{hours(item.remainingHours)}}</dd></div>
    </dl>
    <p v-if="item.pendingDemandCount" role="status">{{item.pendingDemandCount}} 项需求尚未全部下达。</p>
    <ul v-if="item.blockers?.length" class="pm-inline-warning"><li v-for="reason in item.blockers" :key="reason">{{reason}}</li></ul>
    <h3>来源需求</h3>
    <div class="pm-table-region aps-sheet-scroll" tabindex="0" aria-label="总任务来源需求"><table class="pm-table aps-table"><thead><tr><th scope="col">需求类型</th><th scope="col">货品</th><th scope="col">确认需求</th><th scope="col">有效接收</th><th scope="col">完成口径</th></tr></thead><tbody><tr v-for="demand in item.demands" :key="demand.id"><td>{{demand.kind==='assembly'?'装配':'制造'}}</td><td>{{demand.item.name}}<small>{{demand.item.code}}</small></td><td>{{demand.quantity}} {{demand.item.unit}}</td><td>{{demand.receivedQuantity??'待核对'}}</td><td>{{demand.finalOutput?'最终成品输出':'部件／中间产出'}}</td></tr></tbody></table></div>
    <h3>各车间执行进度</h3>
    <p v-for="shop in item.workshops" :key="shop.workshop">{{shops[shop.workshop]||shop.workshop}}：{{shop.sourceDemandCount}} 项来源需求，{{shop.completedTaskCount}}／{{shop.taskCount}} 项执行完成<span v-if="shop.riskDetails?.length">，{{shop.riskDetails.reduce((sum,risk)=>sum+risk.count,0)}} 项风险</span></p><p v-if="!item.workshops?.length" class="aps-muted">尚无执行任务。下达与工艺准备后可分别安排日期。</p>
    <h3>车间／批次任务单</h3>
    <div class="pm-table-region aps-sheet-scroll" tabindex="0" aria-label="总任务关联任务单"><table class="pm-table aps-table"><thead><tr><th scope="col">任务单</th><th scope="col">车间</th><th scope="col">明细</th><th scope="col">生产状态</th></tr></thead><tbody><tr v-for="sheet in item.sheets?.items||[]" :key="sheet.id"><td><button class="pm-link" type="button" @click="emit('action','sheet-detail',sheet)">{{sheet.number}}</button></td><td>{{sheet.workshopName}}</td><td>{{sheet.lineCount}} 条</td><td>{{execution[sheet.executionState]}}</td></tr></tbody></table><p v-if="!item.sheets?.total" class="aps-empty">尚无已接收的任务单。</p></div>
    <WorkbenchPagination v-if="item.sheets" :result="item.sheets" :loading="loading" unit="张任务单" @change="emit('page',$event)"/>
    <h3>需求变更记录</h3><ul class="aps-master-history"><li v-for="row in item.history" :key="row.source_version">来源版本 {{row.source_version}} · {{new Date(row.created_at).toLocaleString('zh-CN')}} · {{row.created_by_user_id}}<small>{{row.changes?.join('、')||'来源信息更新'}}</small></li></ul>
   </template>
  </div>
  <footer v-if="item" class="pm-drawer-footer"><button class="pm-link" type="button" :disabled="busy" @click="emit('action','master-gantt',item)">查看关联甘特</button></footer>
 </PlatformDetailDrawer>
</template>
