<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { requisitionInputError, requisitionReasonRequired, requisitionStockRequired } from "@/data/requisitionRequirements.js";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import {computed,reactive,ref,watch,toRaw} from "vue";
import MovementDialog from "./MovementDialog.vue";
import FinanceSnapshotDetails from './FinanceSnapshotDetails.vue';
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {useCompanyWorkspace} from "@/composables/useCompanyWorkspace.js";
import {useDraftTransition} from "@/composables/useDraftTransition.js";
import {useBatchSubmission} from "@/composables/useBatchSubmission.js";
import {useWarehouseConfirm} from "@/composables/useWarehouseConfirm.js";
import {activeProductionRequisition,feedingDemandProgress as feedingLineProgress,productionFeedingEligibility} from "@/data/productionFeedingEligibility.js";
import {availableQuantity} from "@/data/warehouseSelectors.js";
import {previewWarehouseDocument} from "@/utils/warehouseDocuments.js";
import {describeQuantities,quantityUnits,quantityText} from "@/utils/quantities.js";
import {usePagedWarehouseList} from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import WarehouseSelectionHint from "@/components/common/WarehouseSelectionHint.vue";
const props=defineProps({open:Boolean,embedded:Boolean,footerTarget:Object,suspended:Boolean,record:Object,managedNavigation:Boolean});
const emit=defineEmits(["close","saved","open-record","dirty-change","busy-change","modal-change"]);
const workspace=useCompanyWorkspace({...props,action:"production-outbound"},emit),{state,actions}=workspace;
const taskId=ref(props.record?.id||""),query=ref(""),applied=ref(""),error=ref(""),busy=ref(false),confirmOpen=ref(false),snapshot=ref("");
const draft=reactive({id:"",lines:[]}),chosen=reactive({});
const issueSubmission=useBatchSubmission();
const confirmation=useWarehouseConfirm();
const uncertain=issueSubmission.uncertain,committed=issueSubmission.committed;
const task=computed(()=>state.productionTasks.find(row=>row.id===taskId.value));
const sourceList=usePagedWarehouseList('form:feeding','operations/movement-sources',()=>({direction:'outbound',sourceType:'production',filters:{search:applied.value}}),{workspace,enabled:()=>state.meta.loaded && props.open && !props.record,direction:()=> 'outbound'});
const tasks=computed(()=>props.record?state.productionTasks.filter(row=>row.id===props.record.id):sourceList.rows.value);
const relatedList=usePagedWarehouseList('form:requisitions','operations/requisitions',()=>({productionTaskId:taskId.value}),{workspace,enabled:()=>Boolean(taskId.value)&&state.meta.loaded});
const related=relatedList.rows;
const recordsList=usePagedWarehouseList('form:issue-records','operations/movement-records',()=>({direction:'outbound',sourceType:'production',sourceId:taskId.value,filters:{requisitionId:draft.id}}),{workspace,direction:()=> 'outbound',enabled:()=>Boolean(draft.id)&&state.meta.loaded});
const records=recordsList.rows;
const savedRequisition=computed(()=>state.productionRequisitions.find(row=>row.id===draft.id));
const selectedLineIds=computed(()=>(task.value?.feedingLines||[]).filter(line=>chosen[line.id]).map(line=>line.id));
function eligibility(row=task.value,options={}){return productionFeedingEligibility(state,row,{requisition:activeProductionRequisition(state,row?.id),...options});}
const generationEligibility=computed(()=>eligibility(task.value,{lineIds:selectedLineIds.value}));
const draftEligibility=computed(()=>eligibility(task.value,{requisition:savedRequisition.value||draft}));
function can(action){return !committed.value&&(uncertain.value?action==='post':eligibility(task.value,{requisition:savedRequisition.value||draft,action}).canWork);}
const editable=computed(()=>["草稿","待补领"].includes(draft.status));
const formEditable=computed(()=>editable.value&&can('save')&&!busy.value);
const formDisabledReason=computed(()=>committed.value ? '本次实领已成功，请勿重复办理；刷新失败时请重新加载'
  : uncertain.value ? '提交结果尚未确认，请使用原请求重试核对'
  : busy.value ? '正在处理生产领料，请稍候'
  : !editable.value ? `领料单当前为“${draft.status}”，请先返回备货阶段再调整备货明细`
  : qualification('save').disabledReason);
const dirty=computed(()=>uncertain.value||(!committed.value&&Boolean(draft.id)&&JSON.stringify(draft)!==snapshot.value));
const transition=useDraftTransition({dirty,busy,confirmOpen});
watch(dirty,v=>emit("dirty-change",v));watch(busy,v=>emit("busy-change",v),{flush:"sync"});
watch(confirmOpen,value=>emit('modal-change',value),{flush:'sync'});
workspace.bindGuard({dirty,busy,reset:()=>{issueSubmission.reset();snapshot.value=JSON.stringify(draft);emit("dirty-change",false);}});
function pending(line){const value=quantityUnits(line.preparedQuantity)-quantityUnits(line.actualIssuedQuantity);return quantityText(value>0n?value:0n);}
function feedingSelectionReason(line){
  if(busy.value) return "正在处理当前领料";
  const current=eligibility();
  if(!current.canWork) return current.disabledReason || "当前生产任务不可办理";
  if(quantityUnits(feedingLineProgress(state,task.value,line).remaining)<=0n) return "剩余需求为 0";
  return "";
}
function feedingReasonId(line){return `wm-feeding-selection-${line.id}`.replace(/[^a-zA-Z0-9_-]/g,"-");}
function load(record){
  issueSubmission.reset();
  // Paged rows contain nested reactive arrays. Detach the JSON API snapshot
  // before replacing the current draft so a clone error cannot erase it.
  const next=JSON.parse(JSON.stringify(record));
  next.warehouse=record.warehouseId;
  next.lines.forEach(line=>line.actualQuantity=pending(line));
  Object.keys(draft).forEach(key=>delete draft[key]);
  Object.assign(draft,next);
  snapshot.value=JSON.stringify(draft);error.value="";
}
function selectTask(row){transition.request(async()=>{busy.value=true;try{row=await workspace.queries.prepareSource('production',row.id,{outgoing:true});issueSubmission.reset();taskId.value=row.id;Object.keys(draft).forEach(key=>delete draft[key]);draft.id="";draft.lines=[];snapshot.value=JSON.stringify(draft);row.feedingLines.forEach(line=>chosen[line.id]=quantityUnits(feedingLineProgress(state,row,line).remaining)>0n);}catch(reason){error.value=reason.message;}finally{busy.value=false;}});}
async function run(command,qualification,descriptor={},skipConfirmation=false){if(busy.value||uncertain.value||committed.value)return;if(!qualification.canWork){error.value=qualification.disabledReason;return;}let confirmed=false;if(!skipConfirmation){if(!(await confirmation.request(descriptor)))return;confirmed=true;}busy.value=true;error.value="";try{const result=await command();if(!result.ok){error.value=result.message;return;}if(result.refreshRequired){committed.value=true;snapshot.value=JSON.stringify(draft);error.value=result.message;emit("saved",result);return;}if(result.record)load(result.record);emit("saved",result);return result;}finally{busy.value=false;if(confirmed)confirmation.release();}}
function generate(){return run(()=>actions.createProductionRequisition({taskId:taskId.value,lineIds:selectedLineIds.value}),generationEligibility.value,{title:'确认生成或继续领料单吗？',message:'确认后将依据当前选中的生产需求生成或继续领料单。',confirmText:'确认生成领料单'});}
function inputError(action){return uncertain.value ? '' : requisitionInputError(state,task.value,draft,action);}
function canSubmit(action){return can(action)&&!inputError(action);}
function reasonRequired(line){return draft.status==='待实领'&&requisitionReasonRequired(draft.lines,line,feedingLineProgress(state,task.value,material(line)).remaining);}
function qualification(action){return eligibility(task.value,{requisition:savedRequisition.value||draft,action});}
function actionDisabledReason(action){
  if(committed.value)return '本次操作已成功，请勿重复提交；刷新失败时请重新加载';
  if(busy.value)return '正在处理生产领料，请稍候';
  if(uncertain.value&&action!=='post')return '提交结果尚未确认，仅能使用原请求重试核对实领出库';
  return qualification(action).disabledReason || inputError(action) || '当前领料阶段不允许执行此操作';
}
function save(options={}){if(inputError('save')){error.value=inputError('save');return;}return run(()=>actions.saveProductionRequisition(structuredClone(toRaw(draft))),qualification('save'),{title:'确认保存备货草稿吗？',message:'确认后将保存当前生产领料的备货批次、库位和数量草稿，不扣减库存。',confirmText:'确认保存草稿'},Boolean(options.skipConfirmation));}
async function prepare(){if(inputError('prepare')){error.value=inputError('prepare');return;}const qualificationResult=qualification('prepare');if(!qualificationResult.canWork){error.value=qualificationResult.disabledReason;return;}if(!(await confirmation.request({title:'确认完成生产领料备货吗？',message:'确认后将推进到待实领阶段，备货本身不扣减库存。',confirmText:'确认备货完成'})))return;try{if(dirty.value){const result=await save({skipConfirmation:true});if(!result||result.refreshRequired)return;}return run(()=>actions.prepareProductionRequisition(draft),qualificationResult,{},true);}finally{confirmation.release();}}
async function confirm(){
  if(busy.value||committed.value)return;
  if(inputError('post')){error.value=inputError('post');return;}
  if(!uncertain.value&&!qualification('post').canWork){error.value=qualification('post').disabledReason;return;}
  if(!(await confirmation.request({title:'确认实领出库吗？',message:'确认后将按本次实领数量生成生产领料出库流水并扣减库存。',tone:'danger',confirmText:'确认实领出库',summary:[{label:'领料单',value:draft.number||draft.id}]})))return;
  busy.value=true;
  try{
    const result=await issueSubmission.submit(()=>({...structuredClone(toRaw(draft)),submissionToken:crypto.randomUUID()}),payload=>actions.postProductionRequisition(payload));
    if(!result?.ok){error.value=issueSubmission.error.value;return;}
    emit('saved',result);
    if(result.refreshRequired){snapshot.value=JSON.stringify(draft);error.value=result.message;return;}
    if(result.record)load(result.record);
    issueSubmission.reset();
  }finally{busy.value=false;confirmation.release();}
}
function defer(){return transition.request(()=>run(()=>actions.deferProductionRequisition(draft),qualification('defer'),{title:'确认保存为待补领吗？',message:'确认后将本次生产领料标记为待补领，并保留当前备货记录。',confirmText:'确认待补领'}));}
function reopen(){return run(()=>actions.reopenProductionRequisition(draft),qualification('reopen'),{title:'确认返回备货调整吗？',message:'确认后将重新打开当前生产领料单的备货阶段。',tone:'danger',confirmText:'确认返回备货'});}
function split(line){draft.lines.push({...structuredClone(toRaw(line)),id:undefined,localKey:crypto.randomUUID(),stockId:"",preparedQuantity:"0",actualQuantity:"0",actualIssuedQuantity:"0",unissuedReason:""});}
function material(line){return task.value?.feedingLines.find(row=>row.id===line.feedingLineId)||{};}
function closeNow(){snapshot.value=JSON.stringify(draft);emit("dirty-change",false);emit("close");}
function requestClose(){if(props.embedded)emit('close');else transition.request(closeNow);}
function openRecord(row){if(props.managedNavigation)emit('open-record',row);else transition.request(()=>emit('open-record',row));}
function print(){if(state.meta.companyId==='all'||busy.value)return;const saved=savedRequisition.value;if(!saved)return;const printed={...saved,lines:saved.lines.map(line=>({...material(line),...line}))};const ok=previewWarehouseDocument(printed,'requisition',key=>actions.recordDocumentPrint('requisition',saved.id,key,saved.revision),{beforeRegister:()=>confirmation.request({title:'确认发起单据打印吗？',message:'确认后将登记一次单据打印发起，并打开系统打印。',confirmText:'确认打印',summary:[{label:'单据',value:saved.number||saved.id}]}),onConfirmationDone:()=>confirmation.release(),onBusy:value=>{busy.value=value;},onResult:result=>{emit('saved',result);if(!result.ok)error.value=result.message;}});if(!ok)error.value="浏览器阻止了打印窗口，请允许弹出窗口";}
watch(()=>state.meta.loaded,loaded=>{if(loaded&&props.record&&!draft.id&&!uncertain.value&&!committed.value){const row=tasks.value.find(item=>item.id===props.record.id);if(row)selectTask(row);}});
defineExpose({discardPendingChanges:()=>{
  transition.cancel();
  issueSubmission.reset();
  const restored=snapshot.value?JSON.parse(snapshot.value):{id:'',lines:[]};
  Object.keys(draft).forEach(key=>delete draft[key]);
  Object.assign(draft,restored);
  emit('dirty-change',false);
}});
</script>
<template>
  <MovementDialog :requirements-readonly="committed || !draftEligibility.canWork || draft.status==='已出库'" :open="open" :embedded="embedded" :footer-target="footerTarget" :suspended="suspended||confirmOpen" title="生产领料" subtitle="生产需求只读；备货与草稿不扣库，实领确认才记账" :busy="busy" @close="requestClose">
    <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    <p v-if="uncertain" role="status">请求结果尚未确认，实领数据已锁定；再次确认将使用同一令牌核对结果。</p>
    <WarehouseDisabledHint  :disabled="busy||uncertain||committed" :reason="(busy||uncertain ? ((busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))) : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" region><fieldset class="wm-batch-fields" :disabled="busy||uncertain||committed">
    <section v-if="!embedded && !record" class="wm-movement-form-card">
    <header><h3>选择生产任务单</h3></header>
    <form class="wm-movement-flow-search" @submit.prevent="applied=query"><label><span>生产任务单 / 车间</span><WarehouseSearchSelect v-model="query" free-value aria-label="生产任务单 / 车间" :fetch-key="state.meta.companyId" :fetch-options="params=>workspace.queries.suggestions('operations/movement-sources',{...params,direction:'outbound',sourceType:'production',candidateField:'search'})" /></label><div class="wm-movement-flow-search-actions"><button type="button" class="wm-secondary-button" @click="query='';applied=''">重置</button><button type="submit" class="wm-primary-button">查询</button></div></form>
    </section>
    <section v-if="!embedded && !record" class="wm-movement-form-card"><header><h3>生产任务单</h3></header>
    <div class="wm-movement-flow-table"><table v-disabled-region="{ disabled: sourceList.result.value.loading, reason: '正在加载来源单据，请稍候' }"><thead><tr><th>生产任务单</th><th>车间</th><th>任务日期 / 计划完成</th><th>负责人</th><th>操作</th></tr></thead><tbody :inert="sourceList.result.value.loading ? true : undefined" :aria-busy="sourceList.result.value.loading"><tr v-for="row in tasks" :key="row.id" v-record-row="{ open: () => selectTask(row), disabled: busy , reason: '正在处理当前操作，请稍候' }"><td>{{ row.number }}</td><td>{{ row.workshop }}</td><td><WarehouseTime :value="row.date" precision="date" /> / <WarehouseTime :value="row.dueDate" precision="date" /></td><td>{{ row.owner }}</td><td><WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button type="button" class="wm-link-button" :disabled="busy" @click="selectTask(row)">{{ eligibility(row).canWork?'生产投料':'查看投料' }}</button></WarehouseDisabledHint><p v-if="!eligibility(row).canWork" class="wm-muted">{{ eligibility(row).disabledReason }}</p></td></tr><tr v-if="!sourceList.result.value.loading && !sourceList.result.value.error && !tasks.length"><td colspan="5" class="wm-table-empty">暂无匹配任务</td></tr></tbody></table></div>
    <WarehousePagination :request-key="sourceList.result.value.ticket" :loaded="sourceList.result.value.hasResult" v-if="!embedded && !record" v-model:page="sourceList.page.value" v-model:page-size="sourceList.pageSize.value" :total="sourceList.result.value.pagination.total" :loading="sourceList.result.value.loading" :error="sourceList.result.value.error" :disabled="dirty||busy" :disabled-reason="(dirty ? ('当前有未保存草稿，请先保存或放弃修改再翻页') : ('正在处理当前操作，请稍候'))" @retry="sourceList.reload()" />
    </section>
    <section v-if="task" class="wm-movement-form-card">
      <header><h3>{{ task.number }} · 生产投料清单</h3></header>
      <details><summary>查看投料来源字段</summary><FinanceSnapshotDetails :record="{...task,sourceType:'production'}" kind="outbound" :actual="false" :displayed-line-keys="['receivedQuantity','remainingQuantity']" /></details>
      <p v-if="!generationEligibility.canWork" class="wm-scope-readonly" role="status">{{ generationEligibility.disabledReason }}</p>
      <div class="wm-movement-flow-table"><table><thead><tr><th>选择</th><th>投料物料</th><th>需求数量</th><th>累计实领</th><th>剩余需求</th></tr></thead><tbody><tr v-for="line in task.feedingLines" :key="line.id"><td><WarehouseSelectionHint :id="feedingReasonId(line)" :reason="feedingSelectionReason(line)" :label="`${line.code} 选择提示`"><input v-model="chosen[line.id]" type="checkbox" :aria-label="`选择 ${line.code}`" :disabled="Boolean(feedingSelectionReason(line))" :aria-describedby="feedingSelectionReason(line) ? feedingReasonId(line) : undefined" /></WarehouseSelectionHint></td><td>{{ line.code }} · {{ line.name }}</td><td>{{ line.quantity }} {{ line.unit }}</td><td>{{ feedingLineProgress(state,task,line).issued }}</td><td>{{ feedingLineProgress(state,task,line).remaining }}</td></tr></tbody></table></div>
      <WarehouseDisabledHint  :disabled="busy||!generationEligibility.canWork" :reason="(busy ? ('正在处理当前操作，请稍候') : (generationEligibility.disabledReason))"><button type="button" class="wm-primary-button" :disabled="busy||!generationEligibility.canWork" @click="generate">生成 / 继续领料单</button></WarehouseDisabledHint>
      <div v-if="related.length" class="wm-inline-filters"><span>领料单</span><WarehouseDisabledHint v-for="row in related" :key="row.id" :disabled="relatedList.result.value.loading" :reason="'正在加载关联单据，请稍候'"><button   :disabled="relatedList.result.value.loading" type="button" class="wm-link-button" @click="transition.request(()=>load(row))">{{ row.number }} · {{ row.status }}</button></WarehouseDisabledHint></div>
    </section>
    <WarehousePagination :request-key="relatedList.result.value.ticket" :loaded="relatedList.result.value.hasResult" v-if="task" v-model:page="relatedList.page.value" v-model:page-size="relatedList.pageSize.value" :total="relatedList.result.value.pagination.total" :loading="relatedList.result.value.loading" :error="relatedList.result.value.error" :disabled="dirty||busy" :disabled-reason="(dirty ? ('当前有未保存草稿，请先保存或放弃修改再翻页') : ('正在处理当前操作，请稍候'))" @retry="relatedList.reload()" />
    <section v-if="draft.id" class="wm-movement-form-card">
      <header><h3>{{ draft.number }} · {{ draft.status }}</h3></header>
      <p v-if="!draftEligibility.canWork" class="wm-scope-readonly" role="status">{{ draftEligibility.disabledReason }}</p>
      <div class="wm-movement-flow-search"><label><WarehouseFieldLabel :required="editable">领料仓库</WarehouseFieldLabel><WarehouseEntitySelect :required="editable" v-model="draft.warehouse" label="领料仓库" resource="master-data/warehouses" :filters="{status:'在用'}" :disabled="!formEditable||draft.procurementGenerated" :disabled-reason="draft.procurementGenerated?'领料仓库由材料预留确定':formDisabledReason" :unavailable="row=>row.status!=='在用'" /></label><label><WarehouseFieldLabel :required="draft.status==='待实领'">领料人</WarehouseFieldLabel><WarehouseDisabledHint  :disabled="busy||!draftEligibility.canWork" :reason="(busy ? ('正在处理当前操作，请稍候') : (draftEligibility.disabledReason))"><input :aria-required="draft.status==='待实领'" v-model="draft.receiver" aria-label="领料人" :disabled="busy||!draftEligibility.canWork" /></WarehouseDisabledHint></label><label><span>经办人</span><WarehouseDisabledHint  :disabled="!formEditable" :reason="formDisabledReason"><input v-model="draft.owner" aria-label="经办人" :disabled="!formEditable" /></WarehouseDisabledHint></label><label><span>说明</span><WarehouseDisabledHint  :disabled="!formEditable" :reason="formDisabledReason"><input v-model="draft.note" aria-label="说明" :disabled="!formEditable" /></WarehouseDisabledHint></label></div>
      <div class="wm-movement-flow-table"><table><thead><tr><th>物料</th><th>需求</th><th>备货批次 / 库位</th><th><WarehouseFieldLabel :required="editable">累计备货</WarehouseFieldLabel></th><th>累计实领</th><th v-if="draft.status==='待实领'"><WarehouseFieldLabel required>本次实领</WarehouseFieldLabel></th><th>未领原因</th><th v-if="editable&&!draft.procurementGenerated">操作</th></tr></thead><tbody><tr v-for="line in draft.lines" :key="line.id||line.localKey"><td>{{ material(line).code }} · {{ material(line).name }}</td><td>{{ line.quantity }}</td><td><WarehouseFieldLabel v-if="editable && requisitionStockRequired(line)" required>备货批次</WarehouseFieldLabel><span v-if="draft.procurementGenerated">{{line.reservationBatchNo}} / {{line.reservationLocationCode}} · 本单预留 {{line.reservationQuantity}}</span><WarehouseEntitySelect v-else :required="editable && requisitionStockRequired(line)" v-model="line.stockId" resource="inventory/balances" :filters="{warehouseId:draft.warehouse,materialId:material(line).materialId,minAvailable:'0.000001'}" :disabled="!formEditable" :disabled-reason="formDisabledReason" :label="`${material(line).code} 备货批次`" :unavailable="row=>!['正常'].includes(row.status)" :display="stock=>`${stock.batch} / ${stock.location} · 可用 ${availableQuantity(stock)}`" /></td><td><WarehouseDisabledHint  :disabled="!formEditable" :reason="formDisabledReason" :label="`${material(line).code} 累计备货`"><input :aria-required="editable" v-model="line.preparedQuantity" type="number" :min="line.actualIssuedQuantity" :max="line.quantity" step="any" :disabled="!formEditable" :aria-label="`${material(line).code} 累计备货`" /></WarehouseDisabledHint></td><td>{{ line.actualIssuedQuantity }}</td><td v-if="draft.status==='待实领'"><WarehouseDisabledHint  :disabled="busy||!can('post')" :reason="actionDisabledReason('post')" :label="`${material(line).code} 本次实领`"><input aria-required="true" v-model="line.actualQuantity" type="number" min="0" :max="pending(line)" step="any" :disabled="busy||!can('post')" :aria-label="`${material(line).code} 本次实领`" /></WarehouseDisabledHint></td><td><WarehouseFieldLabel v-if="reasonRequired(line)" required>未领原因</WarehouseFieldLabel><WarehouseDisabledHint  :disabled="!formEditable&&(busy||!can('post'))" :reason="'当前阶段不允许编辑，请先完成当前办理'" :label="`${material(line).code} 未领原因`"><input :aria-required="reasonRequired(line)" v-model="line.unissuedReason" :disabled="!formEditable&&(busy||!can('post'))" :aria-label="`${material(line).code} 未领原因`" /></WarehouseDisabledHint></td><td v-if="editable&&!draft.procurementGenerated"><WarehouseDisabledHint  :disabled="!formEditable" :reason="formDisabledReason"><button type="button" class="wm-link-button" :disabled="!formEditable" @click="split(line)">拆分批次</button></WarehouseDisabledHint><WarehouseDisabledHint v-if="!quantityUnits(line.actualIssuedQuantity)" :disabled="!formEditable" :reason="formDisabledReason"><button  type="button" class="wm-link-button" :disabled="!formEditable" @click="draft.lines.splice(draft.lines.indexOf(line),1)">移除</button></WarehouseDisabledHint></td></tr></tbody></table></div>
      <h4>领料记录</h4><div class="wm-inline-filters"><WarehouseDisabledHint v-for="row in records" :key="row.id" :disabled="recordsList.result.value.loading" :reason="'正在加载领料记录，请稍候'"><button   :disabled="recordsList.result.value.loading" type="button" class="wm-link-button" @click="openRecord(row)">{{ row.number }} · {{ describeQuantities(row.items) }} · {{ row.status }}</button></WarehouseDisabledHint></div>
      <WarehousePagination :request-key="recordsList.result.value.ticket" :loaded="recordsList.result.value.hasResult" v-model:page="recordsList.page.value" v-model:page-size="recordsList.pageSize.value" :total="recordsList.result.value.pagination.total" :loading="recordsList.result.value.loading" :error="recordsList.result.value.error" @retry="recordsList.reload()" />
      <p>打印发起 {{ savedRequisition?.printCount||0 }} 次 · <WarehouseTime :value="savedRequisition?.lastPrintedAt" precision="second" empty="暂无记录" /></p>
      <ol class="wm-history-list"><li v-for="entry in savedRequisition?.records||draft.records" :key="entry.id"><strong>{{ entry.text }}</strong><span><WarehouseTime :value="entry.time" precision="second" /> · {{ entry.by }}</span></li></ol>
    </section>
    </fieldset></WarehouseDisabledHint>
    <template #footer>
      <WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button type="button" class="wm-secondary-button" :disabled="busy" @click="requestClose">{{ embedded ? '返回详情' : '关闭' }}</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="records.length" :disabled="busy||state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button  type="button" class="wm-secondary-button" :disabled="busy||state.meta.companyId==='all'" @click="print">打印领料记录</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="editable" :disabled="busy||!canSubmit('save')" :reason="actionDisabledReason('save')"><button  type="button" class="wm-secondary-button" :disabled="busy||!canSubmit('save')" @click="save">保存备货草稿</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="editable" :disabled="busy||!canSubmit('prepare')" :reason="actionDisabledReason('prepare')"><button  type="button" class="wm-primary-button" :disabled="busy||!canSubmit('prepare')" @click="prepare">备货完成</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="draft.status==='待实领'" :disabled="busy||!can('reopen')" :reason="actionDisabledReason('reopen')"><button  type="button" class="wm-secondary-button" :disabled="busy||!can('reopen')" @click="reopen">返回备货调整</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="editable" :disabled="busy||!can('defer')" :reason="actionDisabledReason('defer')"><button  type="button" class="wm-secondary-button" :disabled="busy||!can('defer')" @click="defer">本次无货，保存待补领</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="draft.status==='待实领'" :disabled="busy||!canSubmit('post')" :reason="actionDisabledReason('post')"><button  type="button" class="wm-primary-button" :disabled="busy||!canSubmit('post')" @click="confirm">确认实领出库</button></WarehouseDisabledHint>
    </template>
  </MovementDialog>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
