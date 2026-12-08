<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import OperationLedgerField from "./OperationLedgerField.vue";
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import FinishedInboundDispatchDialog from './FinishedInboundDispatchDialog.vue';
import { taskResponsibilityReason } from '../../domain/task-responsibility.js';
import { taskEditReason } from '../../domain/disabled-reasons.js';

import { computed, inject, onMounted, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { productionDispatchRows } from '../../domain/production-dispatch.js';
import { productionSheetNavigationKey, closeProductionSheetRoute } from '../../composables/production-sheet-navigation.js';
import { productionLineIds } from '../../domain/production-sheet-groups.js';
import { taskProductionOrders } from '../../domain/task-production-orders.js';
import { productionSelectionRow } from '../../domain/task-production-selection.js';
import DataTable from './DataTable.vue';
import StatusBadge from './StatusBadge.vue';
import BusinessDialog from './BusinessDialog.vue';
import TaskFlowPreparationForms from './TaskFlowPreparationForms.vue';
import TaskFlowProductionDrawings from './TaskFlowProductionDrawings.vue';
import TaskPurchaseContracts from './TaskPurchaseContracts.vue';
import TaskProductionOrders from './TaskProductionOrders.vue';
import ProductionReleaseHistory from './ProductionReleaseHistory.vue';
import ProductionHandlingDialog from './ProductionHandlingDialog.vue';
import { canUseBusiness } from '../../domain/access.js';
import TaskFinishedInboundRecords from './TaskFinishedInboundRecords.vue';
import PreparationSection from './PreparationSection.vue';
import WarehouseReservationFacts from './WarehouseReservationFacts.vue';
import ReservationCancellationDialog from './ReservationCancellationDialog.vue';
import {useReservationCancellation} from '../../composables/useReservationCancellation.js';
import { taskPreparationRows } from '../../domain/task-execution-flow.js';
import { useTaskFlowPreparation } from '../../composables/useTaskFlowPreparation.js';

const preparationFields = ref(null), releaseHistory = ref(null), historyDirty = ref(false), historyCovered = ref(false);
const props = defineProps({ task:Object,state:Object,detail:Object,productId:String,writable:Boolean,command:Function,requestLeave:Function,suspended:Boolean });
const emit = defineEmits(['bom','purchase','action','dirty-change','covered-change','reload','reload-execution']);

const sheetNavigation = inject(productionSheetNavigationKey, null);
const handlingRef = ref(null);
const productionRows = computed(() => taskProductionOrders(props.task, props.detail));
const routedProduction = computed(() => {
 const params = new URLSearchParams(sheetNavigation?.search.value);
 if (params.get('productionOrder') !== props.task.id || !params.has('productionLineIds')) return null;
 const ids = productionLineIds(params.get('productionLineIds'));
 const workshop = params.get('productionWorkshop');
 const scope = params.get('productionScope');
 if (['selection', 'workshop'].includes(scope)) {
  if (scope === 'workshop' && !['sheet','wood'].includes(workshop)) return {invalid:true};
  const row = productionSelectionRow(productionRows.value, ids);
  return row ? {row: {...row, legacyScope: scope === 'workshop'}, panel: 'sheet'} : {invalid:true};
 }
 const row = productionRows.value.find(row => ids.length && ids.every(id => row.part.execution.productionLineIds?.includes(id)));
 return row ? {row: {...row, part: {...row.part, execution: {...row.part.execution, productionLineIds: ids,
  workshops: (row.part.execution.workshops||[]).filter(fact=>!fact.productionLineId||ids.includes(fact.productionLineId))}}}, panel:'sheet'} : {invalid:true};
});
const handlingTarget = computed(() => {
 if(routedProduction.value?.row)return routedProduction.value;
 if(!nested.value?.handling)return null;
 if(nested.value.row.batch)return nested.value;
 const ids=nested.value.row.part.execution.productionLineIds||[];
 const latest=productionRows.value.find(row=>ids.length&&ids.every(id=>row.part.execution.productionLineIds?.includes(id)));
 return latest?{...nested.value,row:{...latest,part:{...latest.part,execution:{...latest.part.execution,productionLineIds:ids}}}}:nested.value;
});
const preparationNode = computed(() => props.detail.taskFlow.nodes.find(node => node.id === 'purchase'));
const nested = ref(null), nestedDirty = ref(false), localDirty = ref(false), technicalBusy = ref(false), error = ref('');
const inboundTarget = ref(null);
const cancel=useReservationCancellation(props,emit),cancellation=reactive(cancel);
watch(cancel.dirty,value=>emit('dirty-change',value||localDirty.value||nestedDirty.value||historyDirty.value),{flush:'sync'});
function changeDirty(value) { localDirty.value=value;emit('dirty-change',value||nestedDirty.value||cancel.dirty.value||historyDirty.value); }
const ws=useTaskFlowPreparation(props,(event,value,...rest)=>{if(event==='dirty-change')changeDirty(value);else if(event==='covered-change')emit(event,value||Boolean(nested.value)||Boolean(handlingTarget.value)||historyCovered.value);else emit(event,value,...rest);},{}),ui=reactive(ws);
function discard(){releaseHistory.value?.discard();handlingRef.value?.discard();ws.discard();cancel.discard();nested.value=null;inboundTarget.value=null;}
defineExpose({discard});
const editable=computed(()=>props.writable&&!taskResponsibilityReason(props.state)&&props.task.receivedAt&&props.detail.taskFlow.nodes.find(node=>node.id==='purchase')?.capabilities.canEdit&&!props.detail.taskFlow.archive?.archivedAt);
const contractDispatchReason=computed(()=>editable.value?'':taskEditReason(props.state,props.task,props.detail,'purchase',props.writable)||'请先接收采购任务并获得采购办理权限。');
const handlingSheetReason=computed(()=>nested.value?.sourcePart && !ui.productionPlanSaved(nested.value.sourcePart)
 ? '生产数量已修改，请先保存执行登记再编制任务单。' : '');
const reservationPending=computed(()=>Boolean(ui.uncertain));
const pendingReason=computed(()=>ui.inbound.uncertain?'成品入库结果尚未确认，请核对原入库请求，不能修改或放弃。':'预留结果尚未确认，请核对原请求，不能修改或放弃。');
const inboundMissing=computed(()=>ui.finishedInbound&&!ui.form?.registrationId&&!ui.committed&&!reservationPending.value?ui.inbound.disabledReason:'');
const inventoryMissing=computed(()=>!ui.form?.registrationId&&!ui.committed&&!reservationPending.value&&(
  ui.form?.type==='parts'&&!ui.inventory || ui.form?.type==='stock'&&!ui.finishedInbound&&(!ui.reservation.preview||ui.reservation.selectionChanged)));
const submitLabel=computed(()=>ui.busy?'正在提交…':ui.inbound.uncertain?'核对原入库请求':reservationPending.value?'核对原预留请求':ui.committed?(ui.form?.type==='production'?'重试完成保存':'重试上传剩余附件'):ui.finishedInbound&&!ui.form.registrationId?'保存并下推仓库':ui.form?.type==='stock'&&!ui.form.registrationId&&!ui.finishedInbound?'确认备料并预留':ui.form?.type==='parts'?'登记预采购':'保存执行登记');
const batchDisabledReason=computed(()=>{
 if(ui.busy)return '正在办理操作，请稍候再试。';
 if(!editable.value)return contractDispatchReason.value;
 if(reservationPending.value)return pendingReason.value;
 if(ui.committed)return ui.form?.type==='production'?'执行登记已保存，请通过底部按钮重试完成保存。':'执行登记已保存，请通过底部按钮重试上传剩余附件。';
 const registrationReason=ui.form?.type==='production'?ui.registrationReason([]):ui.registrationBlockedReason;
 if(registrationReason)return registrationReason;
 if(inventoryMissing.value)return '请先成功读取并核对所选仓库的实时库存。';
 return ui.selectionMissing?'':ui.materialSubmitReason||'';
});
const rows=computed(()=>taskPreparationRows(props.state,props.task,props.detail,props.productId));
const columns=computed(()=>[['name','产品名称（带编码）',225],['brand','品牌',105],['unit','单位',75],['quantity','数量',85],['custom','定制标识',100],['drawing','图纸情况',105],['bom','BOM情况',105],['status',('备料进度'),155],['actions','本阶段操作内容',368]].map(([key,label,width])=>({key,label,width})));
const actions=[['stock','成品入库'],['finished','成品采购'],['parts','零部件采购'],['production','车间生产']];
const contracts=computed(()=>props.detail.nodes.find(node=>node.id==='contract')?.tables.find(table=>table.id==='purchase-lines')?.rows||[]);
async function technical(row,field){
 if(!editable.value||!row.received||technicalBusy.value)return;
 const action=async()=>{technicalBusy.value=true;error.value='';try{await props.command('toggleTechnical',{taskId:props.task.id,productId:row.product.id,splitKey:row.splitKey||'',field,value:row[field]!==({drawing:'已出图',bom:'已完成'})[field],expectedVersion:props.detail.taskFlow.taskVersion},{refresh:'execution'});emit('reload-execution');}catch(cause){error.value=cause.message;}finally{technicalBusy.value=false;}};
 if(props.requestLeave)props.requestLeave(action);else action();
}
watch(()=>Boolean(nested.value)||Boolean(routedProduction.value)||Boolean(handlingTarget.value)||Boolean(cancel.target.value)||Boolean(inboundTarget.value),value=>emit('covered-change',value||Boolean(ui.form)||historyCovered.value),{flush:'sync'});
function progress(part,drawing=false){
 if(drawing){nested.value={part,drawing:true};return;}
 const execution=ui.executionFor(part)||part.execution;
 const row=productionRows.value.find(row=>execution?.productionLineIds?.some(id=>row.part.execution.productionLineIds?.includes(id))
   || part.productionId && row.pendingIssues.some(issue=>issue.productionId===part.productionId));
 if(!row){error.value='尚无可办理的关联生产任务，请先保存生产登记并刷新任务详情。';return;}
 openHandling(row, undefined, part);
}
function openHandling(row,panel,sourcePart){
 if(!row.canView)return;
 const selectedPanel='sheet';
 const open=()=>{
  if(sheetNavigation&&!sourcePart&&row.part.execution.productionLineIds?.length)sheetNavigation.select({productionOrder:props.task.id,
   productionLineIds:row.part.execution.productionLineIds.join(','),productionSheet:null,
   productionWorkshop:row.sheetWorkshops[0]||null,productionScope:null,productionPanel:selectedPanel});
  else nested.value={handling:true,row,panel:selectedPanel,sourcePart};
 };
 // Opening a child preserves the preparation form's unsaved draft.
 if(props.requestLeave)props.requestLeave(open,{dirty:false});else open();
}
function navigateHandling(patch){
 if(routedProduction.value?.row)sheetNavigation.select(patch);
 else if(nested.value?.handling)nested.value={...nested.value,...('productionPanel' in patch?{panel:patch.productionPanel}:{}),routeSearch:mergeHandlingSearch(patch)};
}
function mergeHandlingSearch(patch){
 const params=new URLSearchParams(nested.value?.routeSearch||'');
 params.set('productionOrder',props.task.id);
 params.set('productionLineIds',nested.value.row.part.execution.productionLineIds.join(','));
 for(const [key,value] of Object.entries(patch))value==null?params.delete(key):params.set(key,value);
 return params.toString();
}
function openBatchHandling(ids){
 const row=productionSelectionRow(productionRows.value,ids);
 if(!row)return;
 const open=()=>{
  if(sheetNavigation)sheetNavigation.select({productionOrder:props.task.id,productionLineIds:ids.join(','),
   productionSheet:null,productionWorkshop:null,productionScope:'selection',productionPanel:'sheet'});
  else nested.value={handling:true,row,panel:'sheet'};
 };
 if(props.requestLeave)props.requestLeave(open);else open();
}
function closeProductionSheet(){
 if(routedProduction.value)sheetNavigation.select(closeProductionSheetRoute());
 nested.value=null;nestedDirty.value=false;changeDirty(ui.dirty);
}
function productionIssued(){
 if(nested.value?.sourcePart)ui.productionIssued(nested.value.sourcePart);
 nestedDirty.value=false;changeDirty(ui.dirty);
 emit('reload',{production:true});
}
// Once the document is closed, keep pending receipts/withdrawals moving in the list.
// An open document owns its own polling and notifies this list on changes.
let dispatchTimer;
onMounted(()=>{dispatchTimer=setInterval(()=>{
 if(props.suspended||document.hidden||nested.value||handlingTarget.value||ui.busy||ui.dirty)return;
 if(productionRows.value.some(row=>productionDispatchRows(row.part.execution)
   .some(dispatch=>['pending','withdrawing'].includes(dispatch.status))))emit('reload-execution');
},5000);});
onBeforeUnmount(()=>clearInterval(dispatchTimer));
function preparationAction(kind, payload) {
  if (kind !== 'finishedInboundDispatch') { emit('action', kind, payload); return; }
  const target = { registration: payload, product: { ...ui.form.row } };
  openFinishedInbound(target);
}
function openFinishedInbound(target) {
  const open = () => { inboundTarget.value = target; emit('covered-change', true); };
  if (props.requestLeave) props.requestLeave(open); else open();
}
</script>
<template>
 <PreparationSection label="备料操作"><template #heading><h3>备料操作<span v-if="(preparationNode?.materialProgressPercent != null)" class="pm-preparation-progress" aria-label="整单备料进度">备料进度 {{ formatDecimal(preparationNode.materialProgressPercent) }}% · 计划齐套 {{ formatDecimal(preparationNode.plannedKitPercent ?? preparationNode.percent) }}%</span></h3></template><p class="pm-muted">按订单产品明细逐行处理成品入库、成品采购、零部件采购和车间生产。</p><p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p>
  <DataTable class="pm-preparation-table" :rows="rows" :columns="columns" label="备料操作产品表" simple-empty><template #cell="{row,column,value}">
   <div v-if="column.key==='name'" class="pm-cell-stack"><strong>{{value}}</strong><small>{{row.code}}</small></div>
   <template v-else-if="column.key==='custom'"><button v-if="row.custom==='定制'" class="pm-link" type="button" @click="ui.open('custom',row)">定制</button><span v-else>标准</span></template>
   <ProcurementDisabledHint v-else-if="['drawing','bom'].includes(column.key)" :disabled="!editable||!row.received||technicalBusy" :reason="(!editable) ? (taskEditReason(state, task, detail, 'purchase', writable)) : (!row.received) ? ('该产品尚未接收，请先接收待办理的产品。') : (technicalBusy) ? ('正在保存技术标识，请稍候。') : ''"><button class="pm-link" type="button" :disabled="!editable||!row.received||technicalBusy" @click="technical(row,column.key)">{{value}}</button></ProcurementDisabledHint>
   <div v-else-if="(column.key==='status') && row.materialProgressPercent != null" class="pm-cell-stack"><strong>备料进度 {{ formatDecimal(row.materialProgressPercent) }}%</strong><small>计划齐套 {{ formatDecimal(row.plannedKitPercent) }}%</small></div>
   <StatusBadge v-else-if="column.key==='status'" :value="value"/>
   <div v-else-if="column.key==='actions'" class="pm-toolbar"><ProcurementDisabledHint v-for="[type,label] in actions" :key="type" :disabled="!editable||!row.received||ui.busy||row.actions?.[type]?.enabled===false" :reason="(!editable) ? (taskEditReason(state, task, detail, 'purchase', writable)) : (!row.received) ? ('该产品尚未接收，请先接收待办理的产品。') : (ui.busy) ? ('正在办理操作，请稍候再试。') : (row.actions?.[type]?.enabled===false) ? (row.actions[type].reason || '当前产品不满足该备料方式的办理条件。') : ''"><button class="pm-button pm-small" type="button" :disabled="!editable||!row.received||ui.busy||row.actions?.[type]?.enabled===false" :title="row.actions?.[type]?.reason" @click="ui.open(type,row)">{{label}}</button></ProcurementDisabledHint></div><span v-else>{{column.key==='quantity'?formatDecimal(value):value??'—'}}</span>
  </template></DataTable>
 </PreparationSection>
 <TaskFinishedInboundRecords  :task="task" :detail="detail" :product-id="productId" :writable="editable" :blocked-reason="contractDispatchReason" :busy="ui.busy||reservationPending||cancellation.busy||cancellation.uncertain" @dispatch="openFinishedInbound"/>
 <WarehouseReservationFacts :facts="detail.taskFlow.warehouseReservations||[]" :commands="detail.taskFlow.reservationCommands||[]" :writable="editable" :busy="ui.busy||reservationPending||cancellation.busy||cancellation.uncertain" @cancel="cancel.open"/>
 <ReservationCancellationDialog :ui="cancellation" :suspended="suspended"/>
 <TaskPurchaseContracts :lines="contracts" :state="state" :writable="editable" :blocked-reason="contractDispatchReason" @purchase="emit('purchase',$event)" @dispatch="ids=>emit('action','warehouseDispatch',ids.length===1?{purchaseId:ids[0]}:{purchaseIds:ids})"/>
 <TaskProductionOrders :task="task" :detail="detail" :product-id="productId" :state="state" :writable="editable" :busy="ui.busy||reservationPending||suspended" @manage="openHandling" @manage-selection="openBatchHandling"/>
 <ProductionReleaseHistory ref="releaseHistory" :task="task" :state="state" :product-id="productId" :writable="editable" :busy="ui.busy" :request-leave="requestLeave" :suspended="suspended" @dirty-change="historyDirty=$event;changeDirty(ui.dirty)" @covered-change="historyCovered=$event;emit('covered-change',$event||Boolean(ui.form)||Boolean(nested))" @busy-change="ui.busy=$event" @reload="emit('reload',{production:true})"/>
 <BusinessDialog v-if="ui.form" open :title="ui.form.title" :subtitle="`${ui.form.row.name} · ${task.number}`" :panel-class="(ui.form.type==='finished')?'pm-finished-purchase-dialog':ui.form.type==='stock'?'pm-stock-call-dialog':ui.form.type==='parts'?'pm-parts-purchase-dialog':ui.form.type==='production'?'pm-production-dialog':undefined" wide :busy="ui.busy||reservationPending" :suspended="suspended||Boolean(nested)||Boolean(routedProduction)||Boolean(inboundTarget)" @close="ui.close">
  <form v-form-validation="{ gate: ui.validation, errors: ui.fieldErrors, only: ui.validationApplies, rules: ui.validationRules, reveal: key => preparationFields?.reveal(key) }" class="pm-dialog-form" @submit.prevent="ui.submit()">
   <div class="pm-dialog-body"><OperationLedgerField v-if="(ui.form.type!=='parts')" :model-value="task.accountId" :state="state" readonly/><ProcurementDisabledHint region :disabled="ui.busy||reservationPending||Boolean(ui.committed)" :reason="reservationPending?pendingReason:ui.busy?'正在办理操作，请稍候再试。':ui.committed?'执行登记已保存，当前仅可重试完成保存。':''"><fieldset class="pm-flow-preparation-fields" :disabled="ui.busy||reservationPending||Boolean(ui.committed)"><TaskFlowPreparationForms ref="preparationFields" :ui="ui" :task="task" :state="state" :writable="writable" :batch-disabled-reason="batchDisabledReason" @action="preparationAction" @progress="progress"/></fieldset></ProcurementDisabledHint></div>
   <p v-if="ui.error" class="pm-inline-warning" role="alert">{{ui.error}}</p>
   <footer class="pm-dialog-footer">
    <ProcurementDisabledHint :disabled="ui.busy||reservationPending" :reason="reservationPending?pendingReason:'正在办理操作，请稍候再试。'"><button class="pm-button" type="button" :disabled="ui.busy||reservationPending" @click="ui.close">{{ui.form.type==='custom'?'关闭':'取消'}}</button></ProcurementDisabledHint>
    <ProcurementDisabledHint v-if="ui.form.type!=='custom' && (ui.form.type!=='production' || ui.form.registrationId || ui.committed || reservationPending)" :disabled="ui.busy||!editable||inventoryMissing||Boolean(inboundMissing)||Boolean(ui.registrationBlockedReason)||(Boolean(ui.materialSubmitReason)&&!ui.selectionMissing)" :reason="ui.busy?'正在办理操作，请稍候再试。':!editable?taskEditReason(state,task,detail,'purchase',writable):ui.registrationBlockedReason||inboundMissing|| (inventoryMissing?'请先成功读取并核对所选仓库的实时库存。':ui.materialSubmitReason)"><button class="pm-button pm-primary" type="submit" :disabled="ui.busy||!editable||inventoryMissing||Boolean(inboundMissing)||Boolean(ui.registrationBlockedReason)||(Boolean(ui.materialSubmitReason)&&!ui.selectionMissing)">{{submitLabel}}</button></ProcurementDisabledHint>
   </footer>
  </form>
 </BusinessDialog>
 <FinishedInboundDispatchDialog v-if="inboundTarget" :registration="inboundTarget.registration" :task="task" :product="inboundTarget.product" :request-leave="requestLeave" :suspended="suspended" @close="inboundTarget=null;nestedDirty=false" @reload="emit('reload-execution')" @dirty-change="nestedDirty=$event;emit('dirty-change',localDirty||nestedDirty)"/>
 <TaskFlowProductionDrawings v-if="nested?.drawing" :task="task" :part="nested.part" :suspended="suspended" @close="nested=null"/>
 <ProductionHandlingDialog v-if="handlingTarget" :key="`${task.id}:${handlingTarget.row.part.execution.productionLineIds?.join(',')}`" ref="handlingRef" :task="task" :state="state" :detail="detail" :row="handlingTarget.row" :route-search="routedProduction?.row ? sheetNavigation.search.value : handlingTarget.routeSearch" :writable="writable" :sheet-disabled-reason="handlingSheetReason" :request-leave="requestLeave" :suspended="suspended" @navigate="navigateHandling" @close="closeProductionSheet" @dirty-change="nestedDirty=$event;changeDirty(ui.dirty)" @issued="productionIssued" @dispatch-change="emit('reload',{production:true})"/>
 <BusinessDialog v-if="routedProduction?.invalid" open title="生产办理" :suspended="suspended" @close="closeProductionSheet"><div class="pm-dialog-body"><p role="alert">生产明细范围已变化或不属于当前任务，请关闭后重新选择生产任务。</p></div><footer class="pm-dialog-footer"><button class="pm-button" type="button" @click="closeProductionSheet">关闭</button></footer></BusinessDialog>
</template>

<style scoped>
  .pm-preparation-progress { margin-left: 12px; color: var(--mj-muted); font-size: 12px; font-weight: 500; }
.pm-preparation-table :deep(.pm-table > thead > tr > th:last-child), .pm-preparation-table :deep(.pm-table > tbody > tr > td:last-child:not([colspan])) {
    position: sticky;
    right: 0;
    box-shadow: -2px 0 0 var(--mj-border), -5px 0 8px -6px var(--mj-muted);
  }
.pm-preparation-table :deep(.pm-table > thead > tr > th:last-child) { z-index: 12; }
.pm-preparation-table :deep(.pm-table > tbody > tr > td:last-child:not([colspan])) { z-index: 2; }
</style>
