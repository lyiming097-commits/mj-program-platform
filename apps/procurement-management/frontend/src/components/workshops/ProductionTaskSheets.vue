<script setup>
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import ProductionDispatchState from './ProductionDispatchState.vue';
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import {FileText,X} from '@lucide/vue';
import {downloadProductionTaskSheet} from '../../data/production-task-sheet-output.js';
import {exactProductionSheets} from '../../domain/task-production-selection.js';
import {createWorkshopGateway,commandId} from '../../data/workshop-gateway.js';
import {useProcurementToast} from '../../composables/useProcurementToast.js';
import {sheetDraft,sheetInput} from '../../domain/production-task-sheet.js';
import ProductionTaskSheetFields from './ProductionTaskSheetFields.vue';
import ProductionTaskSheetPreview from './ProductionTaskSheetPreview.vue';
import {matchingSheets,productionLineIds} from '../../domain/production-sheet-groups.js';
import '../../styles/workshops.css';
import '../../styles/production-task-sheets.css';
import '../../styles/production-sheet-groups.css';
import ProductionTaskSheetIssueDialog from './ProductionTaskSheetIssueDialog.vue';
import { pendingProductionLines } from '../../domain/production-sheet-issue.js';
import { taskSheetStatus } from '../../domain/task-sheet-presentation.js';

const validation = createValidationGate();
const props=defineProps({embedded:Boolean,ledger:String,workshop:String,search:String,people:Array,canEdit:Boolean,canIssue:Boolean,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['select','dirty-change','busy-change','covered-change','issued','dispatch-change','document-change']);
const gateway=createWorkshopGateway(),toast=useProcurementToast();
const params=computed(()=>new URLSearchParams(props.search));
const orderId=computed(()=>params.value.get('productionOrder'));
const sheetId=computed(()=>params.value.get('productionSheet'));
const focusLineIds=computed(()=>productionLineIds(params.value.get('productionLineIds')));
const open=computed(()=>Boolean(orderId.value));
const context=ref(null),sheets=ref([]),selected=ref(null),draft=ref(null),editing=ref(false);
const loading=ref(false),busy=ref(false),error=ref(''),fieldErrors=ref({}),saved=ref('');let generation=0,operation=commandId();
let lastViewedScope='',lastViewedSheetId=null;
const issueTarget=ref(null), issueDialog=ref(null), issueDirty=ref(false), issueBusy=ref(false);
const dispatchCovered=ref(false);
const covered=computed(()=>Boolean(issueTarget.value)||dispatchCovered.value);
watch(covered,value=>emit('covered-change',value),{flush:'sync'});
watch(()=>({number:selected.value?.number||'',status:taskSheetStatus(selected.value,editing.value)}),value=>emit('document-change',value),{immediate:true});
const exactScope=computed(()=>['selection','workshop'].includes(params.value.get('productionScope')));
const selectionOnly=computed(()=>params.value.get('productionScope')==='selection');
const pending=computed(()=>pendingProductionLines(selected.value?.lines));
const dirty=computed(()=>issueDirty.value||editing.value&&JSON.stringify(draft.value)!==saved.value);
watch(dirty,value=>emit('dirty-change',value),{immediate:true,flush:'sync'});
watch(()=>loading.value||busy.value||issueBusy.value,value=>emit('busy-change',value),{flush:'sync'});
onBeforeUnmount(()=>{generation++;emit('dirty-change',false);emit('busy-change',false);emit('covered-change',false);});
function discard(){issueDialog.value?.discard();issueTarget.value=null;issueDirty.value=false;editing.value=false;draft.value=null;error.value='';fieldErrors.value={};}
defineExpose({discard});
function guarded(action){if(!busy.value&&!issueBusy.value&&!covered.value){if(props.requestLeave)props.requestLeave(action);else action();}}
function cancelEdit(){guarded(()=>{
 if(selected.value){discard();return;}
 const previous=sheets.value.find(sheet=>sheet.id===lastViewedSheetId);
 if(previous){discard();emit('select',{productionSheet:previous.id});}
 else finishClose();
});}
function issueGroup(group){if((props.canIssue)&&!busy.value&&!issueBusy.value&&group.lines.length)issueTarget.value={name:group.name,lineIds:group.lines.map(line=>line.id)};}
function dispatchState(next){if(selected.value){const before=JSON.stringify(selected.value.dispatches||[]);Object.assign(selected.value,next);selected.value.lines=selected.value.lines.map(line=>({...line,dispatchStatus:next.lineDispatches?.[line.id]?.status||''}));if(before!==JSON.stringify(next.dispatches||[]))emit('dispatch-change',next);}}
async function issued(result){issueTarget.value=null;issueDirty.value=false;await load();emit('issued',result);}
function finishClose(){discard();emit('select',{productionOrder:null,productionSheet:null,productionLineIds:null,productionWorkshop:null,productionScope:null,productionPanel:null});}
function close(){guarded(finishClose);}
function choose(id){guarded(()=>emit('select',{productionSheet:id}));}
function selectDocument(event){
 const id=event.target.value;event.target.value=selected.value?.id||'new';choose(id);
}
function edit(){
 draft.value=sheetDraft(context.value,selected.value);saved.value=JSON.stringify(draft.value);operation=commandId();editing.value=true;error.value='';fieldErrors.value={};
 if(exactScope.value&&!selected.value)draft.value.lines=context.value.lines.map(line=>({...line}));
}
async function load(){
 // A cancelled new document may only return to a document viewed in this scope.
 const scope=JSON.stringify([props.ledger,orderId.value,props.workshop,focusLineIds.value,exactScope.value]);
 if(scope!==lastViewedScope){lastViewedScope=scope;lastViewedSheetId=null;}
 const current=++generation;discard();context.value=null;selected.value=null;sheets.value=[];
 if(!open.value||!props.ledger||!props.workshop){loading.value=false;return;}
 loading.value=true;
 try{
  const query={...(props.ledger==='all'?{}:{ledgerId:props.ledger}),taskId:orderId.value,workshop:props.workshop};
  if(params.value.has('productionLineIds')){
   if(!focusLineIds.value.length)throw new Error('生产明细范围为空，请从对应部件重新打开。');
   query.productionLineIds=focusLineIds.value.join(',');
  }
  const documents=await gateway.all('workshops/production-sheets',query);
  if(current!==generation)return;
  sheets.value=exactScope.value?exactProductionSheets(documents,focusLineIds.value):matchingSheets(documents,focusLineIds.value);
  selected.value=sheetId.value?sheets.value.find(sheet=>sheet.id===sheetId.value)||null:sheets.value[0]||null;
  if(sheetId.value&&sheetId.value!=='new'&&!selected.value)throw new Error('生产任务单不存在或不属于当前订单、车间或明细范围。');
  const source=await gateway.read('workshops/production-sheet-candidates',{
   ...query,...(selectionOnly.value&&!selected.value?{selectionOnly:true}:{})});
  if(current!==generation)return;
  context.value={...source.item,ledgerId:source.item.ledgerId||props.ledger,focusLineIds:focusLineIds.value,
   selectionOnly:selectionOnly.value,batchSelection:exactScope.value,
   lines:source.item.lines.filter(line=>!focusLineIds.value.length||focusLineIds.value.includes(line.productionLineId))};
  if(exactScope.value&&!selected.value&&focusLineIds.value.some(id=>!context.value.lines.some(line=>line.productionLineId===id)))
   throw new Error('所选生产明细已变化，请关闭后刷新列表重新选择。');
  if(selected.value)lastViewedSheetId=selected.value.id;
  if(sheetId.value==='new'||(!sheetId.value&&!selected.value)){if(props.canEdit)edit();}
  else if(sheetId.value&&!selected.value)error.value='生产任务单不存在或不属于当前订单、车间或部件范围。';
 }catch(e){if(current===generation)error.value=e.message||'读取生产任务单失败';}
 finally{if(current===generation)loading.value=false;}
}
watch([()=>props.ledger,()=>props.workshop,orderId,sheetId,()=>params.value.get('productionLineIds'),exactScope],()=>void load(),{immediate:true});
// Receiving-workshop permissions can arrive after the document candidates.
watch(()=>props.canEdit,value=>{
 if(value&&context.value&&!selected.value&&!loading.value&&!editing.value&&!error.value
   &&(!sheetId.value||sheetId.value==='new'))edit();
});
async function save(){
  if (!validation.validate()) return;
 if(busy.value)return;
 error.value='';fieldErrors.value={};
 if(!draft.value.lines.length){error.value='请至少选择一条生产明细。';return;}
 if(!draft.value.purposes.length){error.value='请至少选择一种生产用途。';return;}
 busy.value=true;
 try{
  const sheet=await gateway.send(`workshops/production-sheets${selected.value?'/'+selected.value.id:''}`,sheetInput(draft.value,context.value,operation));
  editing.value=false;selected.value=sheet;draft.value=null;
  sheets.value=[sheet,...sheets.value.filter(row=>row.id!==sheet.id)];
  toast.success('生产任务单已保存');
  emit('select',{productionSheet:sheet.id,...(exactScope.value?{productionLineIds:sheet.lines.map(line=>line.productionLineId).join(',')}:{})});
 }catch(e){fieldErrors.value=serverFieldErrors(e);error.value=e.message||'保存失败，请重试';}
 finally{busy.value=false;}
}
async function download(){
 if(busy.value||editing.value)return;
 busy.value=true;error.value='';fieldErrors.value={};
 try{
  await downloadProductionTaskSheet(selected.value);
 }catch(e){error.value=e.message||'导出失败，请重试';toast.error(error.value);}
 finally{busy.value=false;}
}
</script>
<template>
 <component :is="embedded ? 'section' : PlatformDetailDrawer" :class="{'ws-task-sheet-embedded':embedded}" :open="open" labelled-by="production-sheet-title" :suspended="suspended||covered" @close="close">
  <div class="ws-task-sheet-surface">
   <header v-if="!embedded" class="pm-drawer-header ws-document-header"><span class="pm-drawer-icon"><FileText :size="21"/></span><div><div class="ws-task-sheet-title"><h2 id="production-sheet-title">生产任务单</h2><span class="ws-task-sheet-status">{{taskSheetStatus(selected,editing)}}</span></div><p v-if="selected?.number">{{selected.number}}</p></div><ProcurementDisabledHint :disabled="busy||issueBusy" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-icon-button" type="button" aria-label="关闭生产任务单" :disabled="busy||issueBusy" @click="close"><X :size="19"/></button></ProcurementDisabledHint></header>
   <div v-if="$slots.navigation||context&&!loading" class="ws-document-navigation">
    <slot name="navigation"/>
    <div v-if="context&&!loading&&sheets.length" class="ws-document-selector"><ProcurementDisabledHint region :disabled="busy||issueBusy" reason="正在保存、下发或导出任务单，请稍候再试。"><label class="pm-field">任务单<select :value="selected?.id||'new'" aria-label="切换生产任务单" :disabled="busy||issueBusy" @change="selectDocument"><option v-if="canEdit" value="new">新建生产任务单</option><option v-for="sheet in sheets" :key="sheet.id" :value="sheet.id">{{sheet.number}} · {{sheet.documentDate}} · {{sheet.lines.length}} 项</option></select></label></ProcurementDisabledHint></div>
    <div v-if="selected&&!editing&&!loading" class="ws-document-tools" role="group" aria-label="生产任务单操作">
     <ProcurementDisabledHint v-if="canEdit&&!selected.dispatchLocked" :disabled="busy||issueBusy" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy||issueBusy" @click="edit">编辑</button></ProcurementDisabledHint>
     <ProcurementDisabledHint :disabled="busy||issueBusy" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy||issueBusy" @click="download">{{busy?'正在导出…':'导出 Excel'}}</button></ProcurementDisabledHint>
    </div>
    <ProcurementDisabledHint v-if="context&&!selected&&!editing&&canEdit&&!loading" :disabled="busy||issueBusy" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy||issueBusy" @click="edit">编制任务单</button></ProcurementDisabledHint>
   </div>
   <form v-if="editing&&context" id="production-sheet-form" v-form-validation="{ gate: validation, errors: fieldErrors, rules: [{ key:'lines', value:draft.lines, required:true, message:'请至少选择一条生产明细' }, { key:'purposes', value:draft.purposes, required:true, message:'请至少选择一种生产用途' }] }" class="pm-drawer-body ws-document-form" @submit.prevent="save">
    <div class="ws-document-order-context" aria-label="来源订单信息"><span>公司账套：{{context.ledgerName||context.ledgerId}}</span><span>来源订单：{{context.orderNumber}}</span><span>客户：{{context.customer||'未记录'}}</span><span>来源交期：{{context.deliveryDate||'未记录'}}</span></div>
    <ProcurementDisabledHint region :disabled="busy" reason="正在保存任务单，请稍候再试。"><fieldset class="ws-document-fields" :disabled="busy"><ProductionTaskSheetFields :draft="draft" :context="context" :people="people"/></fieldset></ProcurementDisabledHint>
   </form>
   <div v-else class="pm-drawer-body ws-document-body">
    <p v-if="!workshop" class="pm-muted" role="status">请先选择本单的接收车间，再填写生产任务单信息。</p>
    <p v-else-if="loading" role="status">正在读取生产任务单…</p>
    <template v-else-if="selected">
     <p v-if="selected.dispatchLocked" class="pm-muted ws-document-freeze">任务单已冻结，全部有效下发撤回后方可编辑。</p>
     <div class="ws-document-order-context" aria-label="来源订单信息"><span>公司账套：{{context?.ledgerName||context?.ledgerId}}</span><span>来源订单：{{context?.orderNumber}}</span><span>客户：{{context?.customer||'未记录'}}</span><span>来源交期：{{context?.deliveryDate||'未记录'}}</span></div>
     <section class="pm-info-section ws-document-information"><h3>任务信息</h3><dl class="ws-document-information-grid ws-task-sheet-readonly"><div v-for="[key,label,value] in [['order','订单编号',selected.orderNumber],['contract','合同名称',selected.contractName],['date','制单日期',selected.documentDate],['leader','车间组长',selected.leaderName],['compiler','任务单编制',selected.compilerName]]" :key="key" :class="'ws-document-'+key"><dt>{{label}}</dt><dd>{{value||'未填写'}}</dd></div></dl><dl class="ws-task-sheet-choices"><div><dt>任务类型</dt><dd>{{({standard:'标准',custom:'定制',sample:'样品'})[selected.taskType]}}</dd></div><div><dt>生产用途</dt><dd>{{selected.purposes.join('、')}}</dd></div></dl></section>
     <ProductionTaskSheetPreview :lines="selected.lines" :focus-line-ids="focusLineIds" :can-issue="canIssue" :busy="busy||issueBusy" @issue="issueGroup"/>
     <section class="pm-info-section ws-document-note"><h3>其他说明</h3><p class="ws-document-notes">{{selected.notes||'未填写'}}</p></section>
     <ProductionDispatchState :key="selected.id" :sheet="selected" :can-edit="canIssue" :suspended="suspended" @dirty-change="issueDirty=$event" @update="dispatchState" @busy-change="issueBusy=$event" @covered-change="dispatchCovered=$event"/>
    </template>
    <p v-else-if="context&&!error" class="pm-muted">{{focusLineIds.length?'当前部件在所选车间尚未编制生产任务单。':'该订单在当前车间尚未编制生产任务单。'}}</p>
   </div>
   <p v-if="error" class="ws-document-error" role="alert">{{error}} <button v-if="!context" class="pm-link" type="button" @click="load">重新加载</button></p>
   <footer class="pm-drawer-footer ws-document-footer">
    <template v-if="editing"><ProcurementDisabledHint :disabled="busy||issueBusy" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy||issueBusy" @click="cancelEdit">取消编辑</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" reason="正在保存任务单，请稍候。"><button class="pm-button pm-primary" type="submit" form="production-sheet-form" :disabled="busy">{{busy?'正在处理…':'保存任务单'}}</button></ProcurementDisabledHint></template>
    <template v-else><ProcurementDisabledHint :disabled="busy||issueBusy" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy||issueBusy" @click="close">关闭</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="canIssue&&selected&&!loading&&pending.length" :disabled="busy||issueBusy" reason="正在办理生产任务，请稍候。"><button class="pm-button pm-primary" type="button" :disabled="busy||issueBusy" @click="issueGroup({name:'本单全部待下达明细',lines:pending})">下发本单</button></ProcurementDisabledHint></template>
   </footer>
  </div>
 </component>
 <ProductionTaskSheetIssueDialog v-if="issueTarget&&selected" ref="issueDialog" :sheet="selected" :line-ids="issueTarget.lineIds" :group-name="issueTarget.name" :suspended="suspended" :request-leave="requestLeave" @close="issueTarget=null;issueDirty=false" @issued="issued" @dirty-change="issueDirty=$event" @busy-change="issueBusy=$event"/>
</template>
