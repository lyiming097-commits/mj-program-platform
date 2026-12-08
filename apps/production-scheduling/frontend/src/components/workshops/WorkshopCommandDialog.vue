<script setup>
import { createValidationGate } from '../../validation/validation-gate.js';
import { productionRouteRules, assemblySheetRules } from '../../validation/workshop-rules.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

import ProcurementLoadingState from '../common/ProcurementLoadingState.vue';
import { computed, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import WorkshopConfigurationFields from './WorkshopConfigurationFields.vue';
import AssemblySheetFields from './AssemblySheetFields.vue';
import AssemblyPrototypeFields from './AssemblyPrototypeFields.vue';
import AssemblyTaskSheetFields from './AssemblyTaskSheetFields.vue';
import AssemblyDispatchFields from './AssemblyDispatchFields.vue';
import WorkshopExecutionFields from './WorkshopExecutionFields.vue';
import WorkshopFeedingFields from './WorkshopFeedingFields.vue';
import WorkshopIssueRoutes from './WorkshopIssueRoutes.vue';
import { workshopLabels } from '../../data/workshop-gateway.js';
import { useFilterDesktop } from '../../composables/useTableFilterDefinitions.js';
import { operationProgress, reportProblem, quantity } from '../../data/workshop-presentation.js';
const localValidation = createValidationGate();
const props=defineProps({prototypeLayout:Boolean,form:Object,busy:Boolean,suspended:Boolean,people:Array,targets:Array,groups:Array,error:String,fieldErrors:Object,validationGate:Object});
const validation = props.validationGate || localValidation;
const emit=defineEmits(['close','submit','dirty-change']);
const draft=ref(JSON.parse(JSON.stringify(props.form.draft)));
const saved=JSON.stringify(draft.value);
watch(()=>JSON.stringify(draft.value)!==saved,v=>emit('dirty-change',v),{flush:'sync',immediate:true});
const options=computed(()=>props.people.map(x=>({value:x.userId,label:x.name,searchText:[x.userId,x.pinyin,x.pinyinInitials].filter(Boolean).join(' ')})));
const assemblyTargets=computed(()=>props.form.order?props.targets.filter(x=>x.taskId===props.form.order.id):props.targets);
const titles={issue:'下达生产任务',feeding:'确认生产领料明细',report:'生产登记',handoff:'人工交接',configuration:'车间配置',assembly:'编制装配任务单',dispatch:'确认下发装配车间',warehouse:'下推到仓库',receipt:'关联有效仓库回执'};
const routeProblem=computed(()=>['issue','dispatch'].includes(props.form.kind)&&(props.form.source||props.form.sheet)?.routes?.some(route=>route.unitMismatch)?'请先核对工艺与任务基本单位，再重新打开下达窗口。':'');
const desktop=useFilterDesktop();
const reportAvailable=computed(()=>props.form.kind==='report'?operationProgress(props.form.task,draft.value.operationIndex).available:0);
const reportIssue=computed(()=>{
 if(!desktop.value||props.form.kind!=='report')return '';
 return reportProblem(props.form.task,draft.value.operationIndex)||(draft.value.quantity!==''&&Number(draft.value.quantity)>reportAvailable.value?`本次最多可报工 ${quantity(reportAvailable.value)} ${props.form.task.unit}`:'');
});
const compactIssue=computed(()=>desktop.value&&props.form.kind==='issue');
const compactAssembly=computed(()=>desktop.value&&props.form.kind==='assembly');
const compactDispatch=computed(()=>desktop.value&&props.form.kind==='dispatch');
const completeBom=computed(()=>compactDispatch.value&&Array.isArray(props.form.sheet?.feedingMaterials));
const feedingRows=computed(()=>completeBom.value?props.form.sheet.feedingMaterials:props.form.feedingCandidates||[]);
const materialProblem=computed(()=>desktop.value&&['issue','dispatch'].includes(props.form.kind)
  &&(props.form.source||props.form.sheet)?.materialAvailability?.canIssue===false
  ?(props.form.source||props.form.sheet).materialAvailability.reasons.join('；'):'');
const panelClass=computed(()=>compactDispatch.value?'ws-issue-dialog ws-assembly-dispatch-dialog':compactIssue.value?'ws-issue-dialog':compactAssembly.value?'ws-assembly-dialog':undefined);
function submit(){
  if (!validation.validate()) return;if(!routeProblem.value&&!reportIssue.value&&!materialProblem.value)emit('submit',draft.value);}
</script>
<template>
 <BusinessDialog :open="true" :title="prototypeLayout&&form.kind==='handoff'?'生产交接':titles[form.kind]" :panel-class="panelClass" :subtitle="compactDispatch?form.sheet.number:compactIssue?form.source?.number:compactAssembly?draft.orderNumber:undefined" :busy="busy" :suspended="suspended" :wide="['configuration','assembly','issue','dispatch','feeding'].includes(form.kind)" @close="emit('close')">
  <template v-if="compactIssue" #title-extra><span class="ws-issue-count">{{draft.routes.length}} 项生产明细</span><span class="ws-issue-header-help">核对工艺与领料归属后确认下发</span></template>
  <template v-else-if="compactAssembly" #title-extra><span class="ws-assembly-status">草稿</span></template>
  <template v-else-if="compactDispatch" #title-extra><span class="ws-issue-count">{{form.sheet.lines.length}} 项装配明细</span></template>
  <form v-form-validation="{ gate: validation, errors: fieldErrors, rules: () => form.kind==='issue' ? productionRouteRules(draft) : form.kind==='assembly' ? assemblySheetRules(draft) : [] }" class="ws-command-form" @submit.prevent="submit">
   <ProcurementDisabledHint region :disabled="busy" reason="正在办理操作，请稍候再试。"><fieldset class="ws-form-body" :class="{'ws-assembly-document':compactDispatch}" :disabled="busy">
    <p v-if="materialProblem" class="pm-inline-warning" role="alert">{{materialProblem}}</p>
    <p v-if="desktop&&form.kind==='report'&&form.task.materialReadiness?.required" role="status">按本任务实领及工序进度，本次最多可报工 {{quantity(reportAvailable)}} {{form.task.unit}}。{{form.task.materialReadiness.reasons.join('；')}}</p>
    <WorkshopIssueRoutes v-if="form.kind==='issue'" :source="form.source" :draft="draft" :compact="compactIssue"/>
    <WorkshopExecutionFields v-else-if="prototypeLayout&&['report','handoff'].includes(form.kind)" :kind="form.kind" :task="form.task" :draft="draft" :options="options" :enforce-materials="desktop"/>
    <template v-else-if="form.kind==='report'"><p>第 {{form.task.cycle}} 轮 · {{form.task.operations[draft.operationIndex]}}</p><div class="pm-form-grid"><label class="pm-field">本次完成数量<input v-validation-field="{ key: 'quantity', value: draft.quantity }" v-model="draft.quantity" type="number" :max="desktop?reportAvailable:undefined" :min="form.task.schedulingMode==='operation'?'0.000001':'1'" :step="form.task.schedulingMode==='operation'?'0.000001':'1'" placeholder="留空使用当前可交付剩余量"/></label><label class="pm-field">完成人<PlatformSearchSelect v-validation-field="{ key: 'workerUserId', value: draft.workerUserId }" v-model="draft.workerUserId" :options="options" aria-label="报工完成人" :menu-z-index="180" :required="true"/></label><template v-if="form.task.workshopCode==='assembly'"><label class="pm-field">计价方式<select v-validation-field="{ key: 'wageMode', value: draft.wageMode }" v-model="draft.wageMode"><option value="time">计时</option><option value="piece">计件</option></select></label><label v-if="draft.wageMode==='time'" class="pm-field">工时<input v-validation-field="{ key: 'hours', value: draft.hours }" v-model="draft.hours" type="number" min="0.0001" step="0.0001" required/></label><label class="pm-field">{{draft.wageMode==='time'?'小时单价':'计件单价'}}<input v-validation-field="{ key: 'rate', value: draft.rate }" v-model="draft.rate" type="number" min="0" step="0.0001" required/></label></template><label class="pm-field pm-field-wide">备注<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" maxlength="2000"/></label></div></template>
    <template v-else-if="form.kind==='handoff'"><div class="pm-form-grid"><label class="pm-field">交接结论<select v-validation-field="{ key: 'decision', value: draft.decision }" v-model="draft.decision"><option value="accept">交接通过</option><option v-if="form.task.workshopCode==='sheet'" value="rework">不合格返工</option></select></label><label class="pm-field">接收人<PlatformSearchSelect v-validation-field="{ key: 'recipientUserId', value: draft.recipientUserId }" v-model="draft.recipientUserId" :options="options" aria-label="交接接收人" :menu-z-index="180" :required="true"/></label><label v-if="draft.decision==='rework'" class="pm-field">从工序返工<select v-validation-field="{ key: 'reworkFrom', value: draft.reworkFrom }" v-model.number="draft.reworkFrom"><option v-for="(step,index) in form.task.operations" :key="index" :value="index">{{step}}</option></select></label><label class="pm-field pm-field-wide">交接备注 / 返工原因<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" :required="draft.decision==='rework'" maxlength="2000"/></label></div><p>完工、交接与合格入库分别记录。返工保留本轮报工和交接历史。</p></template>
    <WorkshopConfigurationFields v-else-if="form.kind==='configuration'" :draft="draft" :prototype-layout="prototypeLayout" :people="people"/>
    <AssemblyTaskSheetFields v-else-if="compactAssembly" :draft="draft" :targets="prototypeLayout?assemblyTargets:targets" :groups="groups" :people="people" :prototype-layout="prototypeLayout"/>
    <AssemblyPrototypeFields v-else-if="prototypeLayout&&form.kind==='assembly'" :draft="draft" :targets="assemblyTargets" :groups="groups" :people="people"/>
    <AssemblySheetFields v-else-if="form.kind==='assembly'" :draft="draft" :targets="targets" :groups="groups" :people="people"/>
    <AssemblyDispatchFields v-else-if="compactDispatch" :sheet="form.sheet"/>
    <template v-else-if="form.kind==='dispatch'"><p>将任务单 {{form.sheet.number}} 下发给 {{form.sheet.groupName}}，组长 {{form.sheet.leaderName}}。</p><p>下发占用产品额度，实际完成以装配报工为准。</p><section aria-label="确认装配工艺"><div v-for="route in form.sheet.routes" :key="route.lineId"><strong>{{route.itemName}} · {{route.quantity}} {{route.unit}}</strong><p v-if="route.unitMismatch" class="pm-inline-warning" role="alert">工艺单位 {{route.configuredUnit}} 与任务单位 {{route.unit}} 不一致，请核对来源和配置。</p><a class="pm-link" :href="`/production-scheduling/settings/?tab=process${route.itemId?'&item='+route.itemId:''}`" target="_blank" rel="noopener">维护工艺与工时</a><p v-for="step in route.steps" :key="step.processCode">{{step.name}} · {{step.unitHours?step.unitHours+' 小时/'+route.unit:'工时未维护'}}</p></div></section></template>
    <template v-else-if="form.kind==='receipt'"><label class="pm-field">仓库有效回执<select v-validation-field="{ key: 'receiptId', value: draft.receiptId }" v-model="draft.receiptId" required><option value="">请选择</option><option v-for="receipt in form.receipts" :key="receipt.id" :value="receipt.id">{{receipt.externalId}} · 合格 {{receipt.qualifiedQuantity}}</option></select></label></template>
    <p v-else-if="form.kind==='warehouse'">将末车间 {{form.task.quantity}} {{form.task.unit}} 发布为仓储生产来源。下推仅创建待收货来源；仓储按真实合格交接数量分批收货，上架记账后回传实际入库。</p>
    <WorkshopFeedingFields v-if="['issue','dispatch','feeding'].includes(form.kind)" :compact="compactIssue||compactDispatch" :enforce-availability="desktop" :complete-bom="completeBom" :candidates="feedingRows" :draft="draft" :routes="form.kind==='issue'?draft.routes:[]" :processes="form.source?.processes||[]" :workshops="form.kind==='dispatch'?['assembly']:form.task?[form.task.workshopCode]:[]"/>
   </fieldset></ProcurementDisabledHint>
   <p v-if="reportIssue" class="ws-form-error" role="status">{{reportIssue}}</p><p v-if="error" class="ws-form-error" role="alert">{{error}}</p><footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候再试。"><button class="pm-button" type="button" :disabled="busy" @click="emit('close')">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy||Boolean(routeProblem)||Boolean(reportIssue)||Boolean(materialProblem)" :reason="busy?'正在办理操作，请稍候再试。':routeProblem||reportIssue||materialProblem"><button class="pm-button pm-primary" type="submit" :disabled="busy||Boolean(routeProblem)||Boolean(reportIssue)||Boolean(materialProblem)"><ProcurementLoadingState v-if="busy" variant="button" label="正在提交…" :request-key="form?.draft?.operationId || form?.kind || ''" submission /><template v-else>{{form.kind==='assembly'?'保存草稿':'确认'}}</template></button></ProcurementDisabledHint></footer>
  </form>
 </BusinessDialog>
</template>
<style src="../../styles/workshop-issue-dialog.css"></style>
<style src="../../styles/assembly-task-sheet.css"></style>
