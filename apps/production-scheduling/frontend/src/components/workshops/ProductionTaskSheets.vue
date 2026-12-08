<script setup>
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import {FileText,X} from '@lucide/vue';
import {downloadProductionTaskSheet} from '../../data/production-task-sheet-output.js';
import {exactWorkshopSheets} from '../../domain/task-production-workshop-groups.js';
import {createWorkshopGateway,commandId} from '../../data/workshop-gateway.js';
import {useProcurementToast} from '../../composables/useProcurementToast.js';
import {sheetDraft,sheetInput} from '../../domain/production-task-sheet.js';
import ProductionTaskSheetFields from './ProductionTaskSheetFields.vue';
import ProductionTaskSheetPreview from './ProductionTaskSheetPreview.vue';
import {matchingSheets,productionLineIds} from '../../domain/production-sheet-groups.js';
import {workshopLabels} from '../../data/workshop-gateway.js';
import '../../styles/workshops.css';
import '../../styles/workshop-board.css';
import '../../styles/production-task-sheets.css';
import '../../styles/production-sheet-groups.css';
import ProductionTaskSheetIssueDialog from './ProductionTaskSheetIssueDialog.vue';
import { pendingProductionLines } from '../../domain/production-sheet-issue.js';
import { useFilterDesktop } from '../../composables/useTableFilterDefinitions.js';
const validation = createValidationGate();
const props=defineProps({ledger:String,workshop:String,search:String,people:Array,canEdit:Boolean,canIssue:Boolean,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['select','dirty-change','busy-change','issued']);
const gateway=createWorkshopGateway(),toast=useProcurementToast();
const params=computed(()=>new URLSearchParams(props.search));
const orderId=computed(()=>params.value.get('productionOrder'));
const sheetId=computed(()=>params.value.get('productionSheet'));
const focusLineIds=computed(()=>productionLineIds(params.value.get('productionLineIds')));
const open=computed(()=>Boolean(orderId.value));
const context=ref(null),sheets=ref([]),selected=ref(null),draft=ref(null),editing=ref(false);
const loading=ref(false),busy=ref(false),error=ref(''),fieldErrors=ref({}),saved=ref('');let generation=0,operation=commandId();
const desktop=useFilterDesktop(),issueTarget=ref(null),issueDialog=ref(null),issueDirty=ref(false),issueBusy=ref(false);
const groupExport=computed(()=>desktop.value&&params.value.get('productionScope')==='workshop');
const pending=computed(()=>pendingProductionLines(selected.value?.lines));
const dirty=computed(()=>issueDirty.value||editing.value&&JSON.stringify(draft.value)!==saved.value);
watch(dirty,value=>emit('dirty-change',value),{immediate:true,flush:'sync'});
watch(()=>busy.value||issueBusy.value,value=>emit('busy-change',value),{flush:'sync'});
onBeforeUnmount(()=>{generation++;emit('dirty-change',false);emit('busy-change',false);});
function discard(){issueDialog.value?.discard();issueTarget.value=null;issueDirty.value=false;editing.value=false;draft.value=null;error.value='';fieldErrors.value={};}
defineExpose({discard});
function guarded(action){if(!busy.value&&!issueBusy.value){if(props.requestLeave)props.requestLeave(action);else action();}}
function issueGroup(group){if(props.canIssue&&desktop.value&&!busy.value&&!issueBusy.value&&group.lines.length)issueTarget.value={name:group.name,lineIds:group.lines.map(line=>line.productionLineId)};}
async function issued(result){issueTarget.value=null;issueDirty.value=false;await load();emit('issued',result);}
function close(){guarded(()=>{discard();emit('select',{productionOrder:null,productionSheet:null,productionLineIds:null,productionWorkshop:null});});}
function choose(id){guarded(()=>emit('select',{productionSheet:id}));}
function selectDocument(event){
 const id=event.target.value;event.target.value=selected.value?.id||'new';choose(id);
}
function edit(){
 if(selected.value?.hasIssuedLines)return;
 draft.value=sheetDraft(context.value,selected.value);saved.value=JSON.stringify(draft.value);operation=commandId();editing.value=true;error.value='';fieldErrors.value={};
 if(groupExport.value&&!selected.value)draft.value.lines=context.value.lines.map(line=>({...line}));
}
async function load(){
 const current=++generation;discard();context.value=null;selected.value=null;sheets.value=[];
 if(!open.value||!props.ledger){loading.value=false;return;}
 loading.value=true;
 try{
  const query={taskId:orderId.value,workshop:props.workshop};
  if(params.value.has('productionLineIds')){
   if(!focusLineIds.value.length)throw new Error('生产明细范围为空，请从对应部件重新打开。');
   query.productionLineIds=focusLineIds.value.join(',');
  }
  const [source,documents]=await Promise.all([gateway.read('workshops/production-sheet-candidates',query),gateway.all('workshops/production-sheets',query)]);
  if(current!==generation)return;
  context.value={...source.item,ledgerId:source.item.ledgerId||props.ledger,focusLineIds:focusLineIds.value,
   lines:source.item.lines.filter(line=>!focusLineIds.value.length||focusLineIds.value.includes(line.productionLineId))};
  if(groupExport.value&&focusLineIds.value.some(id=>!context.value.lines.some(line=>line.productionLineId===id)))
   throw new Error('本组生产明细或车间归属已变化，请关闭后刷新任务重新导出。');
  sheets.value=groupExport.value?exactWorkshopSheets(documents,focusLineIds.value):matchingSheets(documents,focusLineIds.value);
  selected.value=sheetId.value?sheets.value.find(sheet=>sheet.id===sheetId.value)||null
   :sheets.value[0]||null;
  if((sheetId.value==='new'||(!sheetId.value&&!selected.value))&&props.canEdit)edit();
  else if(sheetId.value&&!selected.value)error.value='生产任务单不存在或不属于当前订单、车间或部件范围。';
 }catch(e){if(current===generation)error.value=e.message||'读取生产任务单失败';}
 finally{if(current===generation)loading.value=false;}
}
watch([()=>props.ledger,()=>props.workshop,orderId,sheetId,()=>params.value.get('productionLineIds'),groupExport],()=>void load(),{immediate:true});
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
  if(groupExport.value){
   try{await downloadProductionTaskSheet(sheet);}
   catch(cause){error.value='任务单已保存，导出失败，请点击“导出 Excel”重试。';toast.error(error.value);}
  }
  emit('select',{productionSheet:sheet.id,...(groupExport.value?{productionLineIds:sheet.lines.map(line=>line.productionLineId).join(',')}:{})});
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
 <PlatformDetailDrawer :open="open" labelled-by="production-sheet-title" :suspended="suspended||Boolean(issueTarget)" @close="close">
  <header class="pm-drawer-header ws-document-header"><span class="pm-drawer-icon"><FileText :size="21"/></span><div><h2 id="production-sheet-title">{{editing?'编制生产任务单':'生产任务单'}}</h2><p>{{selected?.number||context?.orderNumber||'读取单据'}}</p></div><ProcurementDisabledHint :disabled="busy" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-icon-button" type="button" aria-label="关闭生产任务单" :disabled="busy" @click="close"><X :size="19"/></button></ProcurementDisabledHint></header>
  <div v-if="$slots.navigation||context&&!loading" class="ws-document-navigation">
   <div v-if="context&&!loading" class="ws-document-order-context ws-document-desktop" aria-label="生产任务单订单范围"><strong>{{context.orderNumber}}</strong><span>客户：{{context.customer||'未记录'}}</span><span>交期：{{context.deliveryDate||'未记录'}}</span><span>{{workshopLabels[workshop]}}</span><span v-if="focusLineIds.length">{{groupExport?'本车间分组范围':selected?'完整单据 · 已标记当前部件':'当前部件范围'}}</span></div>
   <slot name="navigation"/>
   <div v-if="context&&!loading&&sheets.length" class="ws-document-selector"><ProcurementDisabledHint region :disabled="busy" reason="正在保存或导出任务单，请稍候再试。"><label class="pm-field">生产任务单<select v-validation-field="{ key: [].join('.'), value: selected?.id||'new' }" :value="selected?.id||'new'" aria-label="切换生产任务单" :disabled="busy" @change="selectDocument"><option v-if="canEdit" value="new">新建生产任务单</option><option v-for="sheet in sheets" :key="sheet.id" :value="sheet.id">{{sheet.number}} · {{sheet.documentDate}} · {{sheet.lines.length}} 项</option></select></label></ProcurementDisabledHint></div>
  </div>
  <form v-form-validation="{ gate: validation, errors: fieldErrors, rules: [{ key:'lines', value:draft.lines, required:true, message:'请至少选择一条生产明细' }, { key:'purposes', value:draft.purposes, required:true, message:'请至少选择一种生产用途' }] }" v-if="editing&&context" id="production-sheet-form" class="pm-drawer-body ws-document-form" @submit.prevent="save"><ProcurementDisabledHint region :disabled="busy" reason="正在保存任务单，请稍候再试。"><fieldset class="ws-document-fields" :disabled="busy"><ProductionTaskSheetFields :draft="draft" :context="context" :people="people"/></fieldset></ProcurementDisabledHint></form>
  <div v-else class="pm-drawer-body ws-document-body">
   <p v-if="loading" role="status">正在读取生产任务单…</p>
   <template v-else-if="selected"><section class="pm-info-section"><h3>任务信息</h3><dl class="pm-fields-grid"><div v-for="[label,value] in [['订单编号',selected.orderNumber],['合同名称',selected.contractName],['制单日期',selected.documentDate],['车间',selected.workshopName],['车间组长',selected.leaderName],['任务单编制',selected.compilerName],['任务类型',({standard:'标准',custom:'定制',sample:'样品'})[selected.taskType]],['生产用途',selected.purposes.join('、')]]" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></div></dl></section>
   <ProductionTaskSheetPreview :lines="selected.lines" :focus-line-ids="focusLineIds" :can-issue="canIssue" :busy="busy||issueBusy" @issue="issueGroup"/>
   <section class="pm-info-section"><h3>其他说明</h3><p class="ws-document-notes">{{selected.notes||'未填写'}}</p></section></template>
   <p v-else-if="context&&!error" class="pm-muted">{{focusLineIds.length?'当前部件在所选车间尚未编制生产任务单。':'该订单在当前车间尚未编制生产任务单。'}}</p>
  </div>
  <p v-if="error" class="ws-document-error" role="alert">{{error}} <button v-if="!context" class="pm-link" type="button" @click="load">重新加载</button></p>
  <footer class="pm-drawer-footer ws-document-footer"><span v-if="editing" class="pm-muted ws-document-save-help">{{groupExport?'补齐制单信息后导出本组明细':'保存后可导出 Excel'}}</span><ProcurementDisabledHint :disabled="busy" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-button" type="button" :disabled="busy" @click="close">关闭</button></ProcurementDisabledHint>
   <template v-if="editing"><ProcurementDisabledHint :disabled="busy" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-button pm-primary" type="submit" form="production-sheet-form" :disabled="busy">{{busy?'正在处理…':groupExport?'保存并导出 Excel':'保存任务单'}}</button></ProcurementDisabledHint></template>
   <template v-else-if="selected&&!loading"><ProcurementDisabledHint :disabled="busy" reason="正在办理操作或读取数据，请稍候再试。"><button v-if="canEdit&&!selected.hasIssuedLines" class="pm-button" type="button" :disabled="busy" @click="edit">编辑</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" reason="正在办理操作或读取数据，请稍候再试。"><button class="pm-button pm-primary" type="button" :disabled="busy" @click="download">{{busy?'正在导出…':'导出 Excel'}}</button></ProcurementDisabledHint></template>
   <ProcurementDisabledHint v-if="desktop&&canIssue&&selected&&!editing&&!loading&&pending.length" :disabled="busy||issueBusy" reason="正在办理生产任务，请稍候。"><button class="pm-button pm-primary" type="button" :disabled="busy||issueBusy" @click="issueGroup({name:'本单全部待下达明细',lines:pending})">一键下达本单</button></ProcurementDisabledHint>
  </footer>
 </PlatformDetailDrawer>
 <ProductionTaskSheetIssueDialog v-if="issueTarget&&selected" ref="issueDialog" :sheet="selected" :line-ids="issueTarget.lineIds" :group-name="issueTarget.name" :suspended="suspended" :request-leave="requestLeave" @close="issueTarget=null;issueDirty=false" @issued="issued" @dirty-change="issueDirty=$event" @busy-change="issueBusy=$event"/>
</template>
