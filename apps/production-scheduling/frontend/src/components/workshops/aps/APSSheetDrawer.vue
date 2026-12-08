<script setup>
import {computed,ref,watch} from 'vue';
import {PlatformDetailDrawer} from '@platform-ui';
import {ClipboardList,X} from '@lucide/vue';
import {hours,execution} from './aps-domain.js';
import MaterialAvailability from '../MaterialAvailability.vue';
import ProcurementFilterControl from '../../procurement/ProcurementFilterControl.vue';
import './sheet-detail.css';

const props=defineProps({open:Boolean,sheet:Object,loading:Boolean,error:String,actionError:String,busy:Boolean,exporting:Boolean,suspended:Boolean});
const emit=defineEmits(['close','retry','action']);
const materialLineId=ref('');
const materialLine=computed(()=>props.sheet?.lines?.find(row=>row.id===materialLineId.value)||props.sheet?.lines?.[0]);
watch(()=>props.sheet?.id,()=>{materialLineId.value=props.sheet?.lines?.[0]?.id||'';});
const materialEndpoint=computed(()=>props.sheet&&materialLine.value?`/api/production-scheduling/workshops/aps/production-sheets/${props.sheet.kind}/${props.sheet.id}/material-availability?lineId=${encodeURIComponent(materialLine.value.id)}`:'');
const fields=[
 ['lineNo','序号'],['levelPath','层次'],['itemCode','货品编码'],['itemName','品名'],['model','型号'],['unit','单位'],
 ['quantity','订单数量'],['arrivalDate','预计齐料日'],['productionNumber','生产任务单号'],['dueDate','产品交期'],['remark','备注'],
];
const tasks=computed(()=>[...new Map((props.sheet?.lines||[]).flatMap(line=>line.executions).map(task=>[task.id,task])).values()]);
</script>

<template>
 <PlatformDetailDrawer restore-focus-prevent-scroll :open="open" :suspended="suspended" labelled-by="aps-sheet-title" @close="emit('close')">
  <header class="pm-drawer-header aps-sheet-header">
   <span class="pm-drawer-icon" aria-hidden="true"><ClipboardList :size="21"/></span>
   <div><h2 id="aps-sheet-title">{{sheet?.number||'生产任务单'}}</h2><p v-if="sheet">生产任务单 · {{sheet.workshopName}} · {{sheet.lineCount}} 条明细</p></div>
   <button class="pm-icon-button" type="button" aria-label="关闭生产任务单" @click="emit('close')"><X :size="19"/></button>
  </header>
  <div class="pm-drawer-body aps-sheet-body aps-sheet-detail-body" :aria-busy="loading">
   <p v-if="loading&&!sheet" class="aps-loading" role="status">正在加载生产任务单…</p>
   <p v-if="error" class="pm-inline-warning" role="alert">{{error}} <button class="pm-link" type="button" @click="emit('retry')">重试</button></p>
   <template v-if="sheet">
    <section class="pm-info-section" aria-labelledby="aps-sheet-info-title">
    <h3 id="aps-sheet-info-title">单据信息</h3>
    <dl class="aps-sheet-meta">
     <div class="aps-sheet-reference"><dt>合同</dt><dd>{{sheet.contractName||'—'}}</dd></div>
     <div class="aps-sheet-reference"><dt>订单</dt><dd>{{sheet.orderNumber||'—'}}</dd></div>
     <div><dt>制单日期</dt><dd>{{sheet.documentDate||'—'}}</dd></div>
     <div><dt>车间组长</dt><dd>{{sheet.leaderName||'—'}}</dd></div>
     <div><dt>编制人</dt><dd>{{sheet.compilerName||'—'}}</dd></div>
     <div><dt>任务类型</dt><dd>{{{standard:'标准',custom:'定制',sample:'样品'}[sheet.taskType]||sheet.taskType||'—'}}</dd></div>
     <div class="aps-sheet-purpose"><dt>生产用途</dt><dd>{{sheet.purposes?.join('、')||'—'}}</dd></div>
     <div class="aps-sheet-notes"><dt>其他说明</dt><dd>{{sheet.notes||'—'}}</dd></div>
    </dl>
    </section>
    <section class="pm-info-section" aria-labelledby="aps-sheet-lines-title">
    <div class="aps-sheet-section-heading"><h3 id="aps-sheet-lines-title">生产明细</h3><span class="aps-sheet-caption">共 {{sheet.lineCount}} 条</span></div>
    <div class="pm-table-region aps-sheet-scroll" tabindex="0" aria-label="生产明细表">
     <table class="pm-table aps-table aps-sheet-lines">
      <thead><tr><th v-for="[key,label] in fields" :key="key" scope="col">{{label}}</th></tr></thead>
      <tbody><tr v-for="line in sheet.lines" :key="line.id">
       <td v-for="[key] in fields" :key="key" :data-field="key">{{line[key]||'—'}}</td>
      </tr></tbody>
     </table>
    </div>
    </section>
    <MaterialAvailability v-if="materialLine" :endpoint="materialEndpoint" :requirements="materialLine.materialRequirements||[]" :revision="sheet.version">
     <template #selection><label class="aps-material-line"><span>生产明细</span><ProcurementFilterControl :model-value="materialLine.id" :options="sheet.lines.map(row=>({value:row.id,label:`第 ${row.lineNo} 行 · ${row.productionNumber} · ${row.itemName}`}))" :clearable="false" aria-label="查看材料的生产明细" @update:model-value="materialLineId=$event"/></label></template>
    </MaterialAvailability>
    <section class="pm-info-section" aria-labelledby="aps-sheet-executions-title">
    <div class="aps-sheet-section-heading"><h3 id="aps-sheet-executions-title">车间执行任务</h3><span class="aps-sheet-caption">共 {{tasks.length}} 个任务</span></div>
    <p v-if="sheet.pendingPreparationCount" class="pm-muted" role="status">{{sheet.pendingPreparationCount}} 条来单待补工艺；暂缺配置时可先生成任务进入待排池。</p>
    <ul v-if="sheet.receivedDocument" class="aps-sheet-executions"><li v-for="line in sheet.lines.filter(row=>!row.executions.length||row.preparationPending||row.preparationState==='mapping')" :key="line.id"><strong>第 {{line.lineNo}} 行 · {{line.itemName}} · {{line.quantity}} {{line.unit}}</strong><span v-if="line.preparationPending" class="aps-caption">执行任务已进入待排池，工艺与耗料归属待补齐。</span><button v-if="line.canPrepare" class="pm-button pm-small pm-primary" type="button" :disabled="busy||loading" @click="emit('action','prepare-received',line)">{{line.preparationPending?'补齐工艺与用料':'配置工艺与用料'}}</button><p v-else role="status">正在确认采购用料映射{{line.registrationError?'：'+line.registrationError:''}}</p></li></ul>
    <ul class="aps-sheet-executions">
     <li v-for="line in sheet.lines.filter(line=>line.executions.length)" :key="line.id">
      <strong>第 {{line.lineNo}} 行 · {{line.productionNumber}} · {{line.itemName||line.itemCode}}</strong>
      <div v-for="task in line.executions" :key="task.id" class="aps-sheet-task">
       <div>{{task.workshopName}} · {{execution[task.executionState]}} · {{hours(task.remainingHours)}}<template v-if="task.remainingHours!=null"> 人时</template></div>
       <span class="aps-caption">{{task.start||'未排'}} 至 {{task.end||'未排'}}<template v-if="task.scheduleBlockedReason"> · {{task.scheduleBlockedReason}}</template></span>
       <div class="aps-actions">
        <button class="pm-link" type="button" :disabled="busy" @click="emit('action','detail',task)">办理详情</button>
        <button class="pm-link" type="button" :disabled="busy" @click="emit('action','locate',task)">甘特定位</button>
       </div>
      </div>
     </li>
    </ul>
    <p v-if="!tasks.length&&!sheet.pendingPreparationCount" class="pm-muted" role="status">暂无可查看的有效执行任务。</p>
    </section>
   </template>
  </div>
  <p v-if="actionError" class="aps-sheet-action-error" role="alert">{{actionError}}</p>
  <footer v-if="sheet" class="pm-drawer-footer aps-sheet-footer">
   <button type="button" class="pm-button" :disabled="busy||loading||!!error" :aria-busy="exporting" @click="emit('action','sheet-export')">{{exporting?'正在导出…':'导出 Excel'}}</button>
  </footer>
 </PlatformDetailDrawer>
</template>
