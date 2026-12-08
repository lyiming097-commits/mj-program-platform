<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

import { computed,ref } from 'vue';
import TaskAttachments from './TaskAttachments.vue';
import MaterialAvailability from './MaterialAvailability.vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { Factory, X } from '@lucide/vue';
import {quantity,dateTime,reportProblem} from '../../data/workshop-presentation.js';
import {useFilterDesktop} from '../../composables/useTableFilterDefinitions.js';
import { statusLabels } from '../../data/workshop-gateway.js';
const props=defineProps({task:Object,open:Boolean,canExecute:Boolean,busy:Boolean,suspended:Boolean,drawingsOnly:Boolean});
const desktop=useFilterDesktop();
const uploading=ref(false),isBusy=computed(()=>props.busy||uploading.value);
const integrated=computed(()=>Boolean(props.task?.planDetails?.integrationBatchId));
function attachmentBusy(value){uploading.value=value;emit('busy-change',value);}
const noFeedingRequired=computed(()=>desktop.value&&props.task?.materialReadiness?.state==='not_required'
 &&props.task.materialReadiness.required===false&&!props.task.feedingLines?.length);
const reportReason=index=>props.task?.receiptBasis==='assembly_issued'?'该装配明细已下推仓库，请在仓储办理生产入库。':props.busy?'正在办理操作，请稍候再试。':desktop.value?reportProblem(props.task,index):'';
const emit=defineEmits(['close','action','busy-change']);
</script>
<template>
 <PlatformDetailDrawer :open="open||Boolean(task)" labelled-by="workshop-detail-title" :suspended="suspended||isBusy" @close="emit('close')">
  <template v-if="task">
   <header class="pm-drawer-header ws-detail-header">
    <span class="pm-drawer-icon"><Factory :size="21"/></span>
    <div><h2 id="workshop-detail-title">{{drawingsOnly?'图纸与附件':task.itemName}}</h2><p><span>{{task.orderNumber}}</span><span class="ws-detail-separator"> · </span><span class="ws-detail-state">{{statusLabels[task.status]}}</span></p></div>
    <ProcurementDisabledHint :disabled="isBusy" reason="正在办理操作，请稍候再试。"><button class="pm-icon-button" type="button" aria-label="关闭车间任务" :disabled="isBusy" @click="emit('close')"><X :size="19"/></button></ProcurementDisabledHint>
   </header>
   <div class="pm-drawer-body ws-detail-body">
    <slot name="navigation" />
    <p v-if="desktop&&task.planDetails?.preparationPending" class="pm-inline-warning" role="status">工艺与耗料工序待补齐，当前任务可人工排程；请在来源任务单补齐配置后再领料、报工或交接。</p>
    <section v-if="!drawingsOnly" class="pm-info-section" aria-labelledby="ws-execution-title">
     <div class="ws-detail-heading"><h3 id="ws-execution-title">执行任务</h3><span class="ws-detail-desktop">第 {{task.cycle}} 轮</span></div>
     <dl class="pm-fields-grid ws-detail-fields">
      <div class="ws-detail-order"><dt>来源订单</dt><dd>{{task.orderNumber}} · {{task.orderName}}</dd></div>
      <div><dt>产品</dt><dd>{{task.products.map(x=>x.name).join('、')}}</dd></div>
      <div><dt>部件编码</dt><dd>{{task.itemCode||'未注明'}}</dd></div>
      <div><dt>需求数量</dt><dd>{{task.quantity}} {{task.unit}}</dd></div>
      <div><dt>加工完成 / 已交接</dt><dd>{{task.completedQuantity??'未知'}} / {{task.handedQuantity??'未知'}}</dd></div>
      <div><dt>排单</dt><dd>{{({none:'尚未填写计划',partial:'计划日期待补全',full:'已填写计划',unknown:'未知'})[task.scheduleState]}}</dd></div>
      <div><dt>整单排产</dt><dd>{{({none:'尚未排单',partial:'部分排单',full:'整单排完'})[task.orderScheduleState]||'未知'}}</dd></div>
      <div><dt>预计完成</dt><dd>{{task.orderEstimatedFinish?new Date(task.orderEstimatedFinish).toLocaleString():task.readOnly?'未知':'整单排完后计算'}}</dd></div>
      <div class="ws-detail-cycle-field"><dt>返工轮次</dt><dd>第 {{task.cycle}} 轮</dd></div>
     </dl>
    </section>
    <section v-if="!drawingsOnly&&task.readOnly" class="pm-info-section">
     <h3>原型历史事实</h3>
     <p>{{task.sourceStatus.label}} · {{task.sourceStatus.reason}}</p>
     <p class="pm-muted">此记录保留原型事实，缺少的工序与交接过程显示未知。新任务请从真实生产草稿或装配任务单下达。</p>
    </section>
    <section v-if="!drawingsOnly" class="pm-info-section ws-detail-operations" :class="{'ws-detail-reportable':canExecute&&!task.readOnly&&!['done','handed_off'].includes(task.status)}" aria-labelledby="ws-operations-title">
     <div class="ws-detail-heading"><h3 id="ws-operations-title">工序轴</h3><span class="ws-detail-desktop">{{task.operations.length}} 道工序 · 单位：{{task.unit}}</span></div>
     <p v-if="desktop&&task.materialReadiness?.required" class="pm-muted">按本任务仓储实领量，累计可生产 {{quantity(task.materialReadiness.readyQuantity)}} {{task.unit}}。</p>
     <p v-if="desktop&&task.materialReadiness?.reasons?.length" class="pm-inline-warning" role="status">{{task.materialReadiness.reasons.join('；')}}</p>
     <div v-if="task.operations.length" class="ws-detail-operation-heading ws-detail-desktop" aria-hidden="true"><span>工序</span><span>已完成 / 需求</span><span v-if="canExecute&&!task.readOnly&&!['done','handed_off'].includes(task.status)">操作</span></div>
     <ol class="ws-operation-axis">
      <li v-for="(name,index) in task.operations" :key="index">
       <span class="ws-detail-operation-number ws-detail-desktop" aria-hidden="true">{{index+1}}</span>
       <strong>{{name}}</strong><span class="ws-detail-operation-quantity">{{task.operationTotals[index]??'未知'}} / {{task.quantity}}</span>
       <ProcurementDisabledHint v-if="canExecute&&!task.readOnly&&index>=task.reworkStart&&!['done','handed_off'].includes(task.status)" :disabled="Boolean(reportReason(index))" :reason="reportReason(index)"><button class="pm-button pm-small" type="button" :disabled="Boolean(reportReason(index))" @click="emit('action','report',{task,index})">分批报工</button></ProcurementDisabledHint>
      </li>
     </ol>
    </section>
    <section v-if="!drawingsOnly&&task.kit" class="pm-info-section">
     <h3>齐料检查</h3><p>当前最多齐料 {{task.kit.readyQuantity}} {{task.unit}}</p>
     <ul v-if="task.kit.reasons.length"><li v-for="reason in task.kit.reasons" :key="reason">{{reason}}</li></ul>
    </section>
    <section class="pm-info-section ws-detail-attachments">
     <div class="ws-detail-heading"><h3>图纸与附件</h3></div>
     <TaskAttachments :task="task" :can-upload="canExecute" :disabled="isBusy" @busy-change="attachmentBusy"/>
    </section>
    <div v-if="!drawingsOnly" class="ws-detail-history">
     <section class="pm-info-section">
      <h3>生产过程记录</h3>
      <ul class="ws-records">
       <li v-for="row in task.reports" :key="row.id">
        <strong>第 {{row.cycle}} 轮 · {{row.operationName}} · {{row.quantity}} {{task.unit}}</strong>
        <span>{{row.workerName}} · {{dateTime(row.occurredAt||row.createdAt)}}</span>
        <span v-if="row.wageMode">{{row.wageMode==='time'?'计时':'计件'}} · {{row.hours??'—'}} 小时 · 单价 {{row.rate??'—'}} · 金额 {{row.wageAmount??'—'}}</span>
        <span v-if="row.note">{{row.note}}</span>
       </li>
      </ul>
      <p v-if="!task.reports.length" class="pm-muted">暂无过程记录。</p>
     </section>
     <section class="pm-info-section">
      <h3>交接与返工历史</h3>
      <ul class="ws-records">
       <li v-for="row in task.handoffs" :key="row.id">
        <strong>第 {{row.cycle}} 轮 · {{row.decision==='accept'?'交接通过':'不合格返工'}} · {{row.quantity}} {{task.unit}}</strong>
        <span>{{row.recipientName}} · {{dateTime(row.occurredAt||row.createdAt)}} · {{row.note||'无备注'}}</span>
       </li>
      </ul>
      <p v-if="!task.handoffs.length" class="pm-muted">尚未交接。</p>
     </section>
    </div>
    <section v-if="!drawingsOnly&&!task.readOnly" class="pm-info-section ws-detail-feeding">
     <h3 v-if="!desktop">生产领料</h3>
     <MaterialAvailability v-if="desktop" embedded :endpoint="`/api/production-scheduling/workshops/tasks/${task.id}/material-availability`" :requirements="task.materialRequirements||[]" :revision="task.version"/>
     <p class="ws-detail-feeding-status">{{integrated?({ready:'本任务材料已齐备',waiting:'待齐料或实领',blocked:'材料核对阻断',unassigned:'领料归属待补齐',not_required:'不需要领料'})[task.materialReadiness?.state]||'办理时在线核对材料':noFeedingRequired?'不需要领料':({unlinked:'待关联生产任务',pending:'待同步仓储',ready:'已同步仓储',blocked:'同步阻断'})[task.feedingSyncStatus]||'待确认领料归属'}}</p>
     <p v-if="integrated" class="pm-muted">领料归属由采购备料确认；办理前在线核对实领、齐料和前道交接。</p>
     <p v-if="task.feedingSyncError" role="alert">{{task.feedingSyncError}}</p>
     <ul v-if="!desktop" class="ws-records"><li v-for="line in task.feedingLines||[]" :key="line.id">{{line.itemName}} · 本任务需求 {{quantity(line.quantity)}} {{line.unit}}</li></ul>
     <ProcurementDisabledHint v-if="canExecute&&!noFeedingRequired&&!integrated" :disabled="isBusy" reason="正在办理或读取数据，请稍候再操作。"><button  type="button" class="pm-button" :disabled="isBusy" @click="emit('action','feeding',{task})">确认领料明细</button></ProcurementDisabledHint>
    </section>
    <section v-if="!drawingsOnly" class="pm-info-section">
     <h3>仓库协同</h3>
     <p class="pm-muted">{{integrated?'入库申请由采购发布仓储来源；仅仓储实际回执表示收货或入库完成。':'仓储发布与回执同步尚未接通，当前不能在此申请入库或确认仓储办理成功。'}}</p>
     <ul class="ws-records">
      <li v-for="row in task.warehouseRequests" :key="row.id">
       <strong>{{statusLabels[row.status]||({ready:'已同步',blocked:'同步阻断'})[row.status]||row.status}} · {{quantity(row.quantity)}} {{task.unit}}</strong>
       <span v-if="row.syncError" role="alert">{{row.syncError}}</span>
       <span v-if="row.warehouseSnapshot?.facts">已收货 {{quantity(row.warehouseSnapshot.facts.receivedQuantity)}} · 实际入库 {{quantity(row.warehouseSnapshot.facts.postedQuantity)}}</span>
       <span v-if="row.receiptInvalidated">原回执已更新，请关联当前有效版本</span>
       <span v-else-if="row.receiptId">已关联仓库回执</span>
       <ProcurementDisabledHint v-if="canExecute&&task.validWarehouseReceipts?.length" :disabled="isBusy" reason="正在办理操作，请稍候再试。"><button class="pm-button pm-small" type="button" :disabled="isBusy" @click="emit('action','receipt',{request:row,receipts:task.validWarehouseReceipts})">关联有效回执</button></ProcurementDisabledHint>
      </li>
     </ul>
    </section>
   </div>
   <slot name="feedback" />
   <footer v-if="!drawingsOnly" class="pm-drawer-footer ws-actions">
    <template v-if="canExecute&&!task.readOnly">
     <ProcurementDisabledHint v-if="!['done','handed_off'].includes(task.status)" :disabled="isBusy" reason="正在办理操作，请稍候再试。"><button class="pm-button" type="button" :disabled="isBusy" @click="emit('action','schedule',{task})">排单计划</button></ProcurementDisabledHint>
     <ProcurementDisabledHint v-if="task.status==='done'" :disabled="isBusy" reason="正在办理操作，请稍候再试。"><button class="pm-button pm-primary" type="button" :disabled="isBusy" @click="emit('action','handoff',{task})">人工交接</button></ProcurementDisabledHint>
     <ProcurementDisabledHint v-if="task.status==='handed_off'&&task.isFinalWorkshop&&!task.warehouseRequests.length" :disabled="isBusy" reason="正在办理操作，请稍候再试。"><button class="pm-button pm-primary" type="button" :disabled="isBusy" @click="emit('action','warehouse',{task})">申请仓库入库</button></ProcurementDisabledHint>
    </template>
   </footer>
  </template>
  <slot v-else name="placeholder" />
 </PlatformDetailDrawer>
</template>
<style src="../../styles/workshop-task-drawer.css"></style>
