<script setup>
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue';
import PlatformSelect from '@platform-ui/PlatformSelect.vue';
import WarehouseDialog from '@/components/common/WarehouseDialog.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import OutboundBatchCandidates from './OutboundBatchCandidates.vue';
import OutboundBatchEditor from './OutboundBatchEditor.vue';
import {useWarehouseStore} from '@/data/warehouseStore.js';
import {useWarehouseToast} from '@/composables/useWarehouseToast.js';
import {useBatchSubmission} from '@/composables/useBatchSubmission.js';
import {useDraftTransition} from '@/composables/useDraftTransition.js';
import {useOutboundBatchCandidates} from '@/composables/useOutboundBatchCandidates.js';
import {OUTBOUND_BATCH_TYPES,batchStageOptions,batchStockEffect,manualBatchCreation} from '@/data/batchOutbound/catalog.js';
import {candidateBatchDraft,newBatchGroup,buildOutboundBatch} from '@/data/batchOutbound/drafts.js';
import {outboundBatchErrors} from '@/data/batchOutbound/validation.js';
import {outboundBatchFailure} from '@/data/batchOutbound/failures.js';

const dialog=ref(null);
const props=defineProps({initialType:{type:String,default:''},initialStage:{type:String,default:''},initialCandidates:{type:Array,default:()=>[]},startEditing:Boolean,fixedType:Boolean,suspended:Boolean});
const emit=defineEmits(['close','saved','dirty-change','busy-change','open-record','open-source']);
const {state,actions,queries}=useWarehouseStore();
const feedback=useWarehouseToast();
const type=ref(OUTBOUND_BATCH_TYPES.some(row=>row.value===props.initialType)?props.initialType:'');
const stage=ref(batchStageOptions(type.value).some(row=>row.value===props.initialStage)?props.initialStage:batchStageOptions(type.value)[0]?.value||'');
const step=ref('select'),groups=ref([]),snapshot=ref('[]'),confirmOpen=ref(false),attempted=ref(false),preparing=ref(false),results=ref([]);
const submission=useBatchSubmission();
const serverErrors=ref([]);
const destinationGuard=ref(false);
const {busy,uncertain,committed,error}=submission;
const scopeError=computed(()=>state.meta.companyId==='all'||!state.meta.companyId?'全部公司仅供查看，请先选择具体公司再办理':
  state.companies.some(row=>row.id===state.meta.companyId&&row.status!=='启用')?'所属公司已停用，不能办理业务':'');
const manual=computed(()=>manualBatchCreation(type.value,stage.value));
const stages=computed(()=>batchStageOptions(type.value));
const stageLabel=computed(()=>stages.value.find(row=>row.value===stage.value)?.label||'办理');
const dirty=computed(()=>uncertain.value||!committed.value&&JSON.stringify(groups.value)!==snapshot.value);
const leaveBlocked=computed(()=>submission.leaveBlocked.value||preparing.value);
const transition=useDraftTransition({dirty,busy:leaveBlocked,confirmOpen});
const enabled=computed(()=>step.value==='select'&&!scopeError.value);
const candidates=useOutboundBatchCandidates({state,queries,type,stage,enabled});
const errors=computed(()=>[...(attempted.value?outboundBatchErrors(state,type.value,stage.value,groups.value):[]),...serverErrors.value]);
const inputError=computed(()=>step.value==='edit'&&!uncertain.value&&!committed.value?outboundBatchErrors(state,type.value,stage.value,groups.value)[0]?.message||'':'');
const blocked=computed(()=>scopeError.value||(!type.value||!stage.value?'请先选择本批类型与阶段':'')||
  (committed.value?'本批已提交，请勿重复提交':'')||(step.value==='select'&&!manual.value&&!candidates.selectedRows.value.length?'请先选择本阶段可办理的单据':'')||
  (step.value==='select'&&candidates.loading.value?'正在加载候选单据，请稍候':''));
watch(dirty,value=>emit('dirty-change',value));
watch(leaveBlocked,value=>emit('busy-change',value),{flush:'sync'});
watch(groups,()=>{serverErrors.value=[];},{deep:true});

function clearDraft() {submission.reset();groups.value=[];snapshot.value='[]';step.value='select';attempted.value=false;results.value=[];serverErrors.value=[];}
function chooseType(value) {if(props.fixedType||props.startEditing)return;transition.request(()=>{clearDraft();type.value=value;stage.value=batchStageOptions(value)[0]?.value||'';});}
function chooseStage(value) {if(props.startEditing)return;transition.request(()=>{clearDraft();stage.value=value;});}
function closeNow() {emit('dirty-change',false);emit('close');}
function close() {if(uncertain.value){feedback.warning('请求结果尚未确认，请原样重试核对后再关闭');return;}transition.request(closeNow);}
async function edit(chosen) {
  const fromList=props.startEditing&&Array.isArray(chosen);
  const reason=fromList?scopeError.value||(!type.value||!stage.value?'请先选择本批类型与阶段':''):blocked.value;
  if(reason){feedback.warning(reason);return;}
  preparing.value=true;error.value='';
  try {
    groups.value=manual.value?[newBatchGroup(type.value,state)]:(await candidates.latestSelection(fromList?chosen:undefined)).map(row=>candidateBatchDraft(row,type.value,stage.value,state));
    if(groups.value.reduce((sum,group)=>sum+group.lines.length,0)>2000)throw new Error('所选单据实际明细超过 2000 行，请缩小本批范围');
    snapshot.value=JSON.stringify(groups.value);step.value='edit';
  } catch(reason) {groups.value=[];snapshot.value='[]';error.value=reason.message;feedback.error(reason.message);}
  finally {
    preparing.value=false;
    if(step.value==='edit'){await nextTick();document.querySelector('.wm-outbound-batch-editor input')?.focus({preventScroll:true});}
  }
}
async function submit(confirmation={}) {
  if(step.value==='select')return edit();
  attempted.value=true;
  const result=await submission.submit(()=>{
    if(outboundBatchErrors(state,type.value,stage.value,groups.value).length)throw new Error('请修正明细并逐单勾选核对');
    return {...buildOutboundBatch(type.value,stage.value,groups.value),...confirmation};
  },payload=>actions.processOutboundBatch(payload));
  if(!result?.ok){if(result){serverErrors.value=outboundBatchFailure(result,groups.value,type.value,stage.value);feedback.fromResult(result);}return;}
  results.value=result.records||[];emit('dirty-change',false);emit('saved',result);
}
function back() {transition.request(()=>{if(props.startEditing){closeNow();return;}groups.value=[];snapshot.value='[]';attempted.value=false;step.value='select';});}
function openResult(record) {
  if(record.recordType==='requisition')emit('open-source',record.productionTaskId);
  else emit('open-record',{kind:record.recordType,record});
}
watch(()=>state.meta.companyId,()=>{clearDraft();});
onMounted(()=>{if(props.startEditing)void edit(props.initialCandidates);});
onBeforeUnmount(()=>{emit('dirty-change',false);emit('busy-change',false);});
defineExpose({discardPendingChanges:()=>{if(leaveBlocked.value)return;transition.cancel();closeNow();}});
</script>
<template>
  <WarehouseDialog ref="dialog" :requirements-readonly="committed" :validation-message="inputError" open title="批量出库办理" :subtitle="`${OUTBOUND_BATCH_TYPES.find(row=>row.value===type)?.label||'请选择类型'} · ${stageLabel} · 整批成功或回滚`" :busy="busy||preparing" :suspended="suspended||confirmOpen||destinationGuard" :confirm-disabled="Boolean(blocked)" :confirm-disabled-reason="blocked" :confirm-text="step==='select'?'下一步：编辑与确认':uncertain?'原样重试核对结果':`提交本批${stageLabel}`" :confirmation="step === 'select' ? false : { title: '确认提交本批出库吗？', message: '确认后将整批处理当前出库单据，任一明细失败时整批回滚。', tone: 'danger', confirmText: '确认提交出库' }" wide movement @close="close" @confirm="submit">
    <p v-if="error&&!serverErrors.length" class="wm-form-error" role="alert">{{ error }}</p>
    <p v-if="scopeError" role="status">{{ scopeError }}</p>
    <p v-if="uncertain" role="status">请求结果尚未确认，当前草稿已锁定。重试使用原始内容和同一幂等键，不会重复记账。</p>
    <ul v-if="errors.length&&!committed" id="wm-outbound-batch-errors" class="wm-form-error" role="alert"><li v-for="(row,index) in errors" :key="index">{{ row.message }}</li></ul>
    <section v-if="committed" class="wm-drawer-section" role="status">
      <h3>本批已提交 · {{ results.length }} 张单据</h3><p>{{ batchStockEffect(type,stage) }}</p>
      <p v-for="record in results" :key="record.recordKey"><button type="button" class="wm-link-button" @click="openResult(record)">{{ record.documentNo||record.requisitionNo }} · {{ record.status }} · {{ record.recordType==='requisition'?'查看领料来源':'查看单据' }}</button>
        <button v-for="id in record.actualOutboundIds" :key="id" type="button" class="wm-link-button" @click="$emit('open-record',{kind:'outbound',record:{id}})">查看本次实际出库单</button>
      </p>
    </section>
    <WarehouseDisabledHint v-else :disabled="uncertain||preparing" reason="请求结果尚未确认，请保留草稿并原样重试" region>
      <fieldset class="wm-batch-fields" :disabled="uncertain||preparing">
        <section v-if="!startEditing" class="wm-movement-form-card">
          <header><h3>本批办理范围</h3></header>
        <div v-if="!startEditing" class="wm-outbound-batch-scope">
          <label><WarehouseFieldLabel :required="step==='select'">本批类型</WarehouseFieldLabel><WarehouseDisabledHint :disabled="fixedType" reason="库存作业入口仅办理调拨；其他类型请从出库页进入"><PlatformSelect :model-value="type" aria-label="批量出库类型" :required="step==='select'" :options="[{value:'',label:'请选择类型'},...OUTBOUND_BATCH_TYPES]" :disabled="fixedType" @update:model-value="chooseType" /></WarehouseDisabledHint></label>
          <label><WarehouseFieldLabel :required="step==='select'">本批阶段</WarehouseFieldLabel><WarehouseDisabledHint :disabled="!type" reason="请先选择一种出库类型"><PlatformSelect :model-value="stage" aria-label="批量出库阶段" :required="step==='select'" :options="stages" :disabled="!type" @update:model-value="chooseStage" /></WarehouseDisabledHint></label>
        </div>
        <p>{{ batchStockEffect(type,stage) }} 同批只处理一种类型、一个阶段；任一单失败，整批不提交。</p>
        <p v-if="manual&&step==='select'">下一步按单据组添加仓库、去向和物料明细，各组分别生成真实单据。</p>
        </section>
        <OutboundBatchCandidates v-if="!startEditing&&step==='select'&&type&&stage" :list="candidates" />
        <section v-if="step==='edit' && type==='transfer' && stage==='receive'"><template v-for="group in groups" :key="group.id"><WarehouseUnitCost v-for="line in group.lines" :key="line.id" :model-value="line.unitCost ?? line.sourceUnitCost" :line="{...line,documentNo:group.number}" readonly source="继承调出批次成本，接收不重估" /></template></section>
        <OutboundBatchEditor v-if="step==='edit'" :groups="groups" :type="type" :stage="stage" :errors="errors" @guard-change="destinationGuard=$event" />
      </fieldset>
    </WarehouseDisabledHint>
    <template v-if="committed" #footer><button type="button" class="wm-primary-button" @click="close">{{ startEditing?'返回出库列表':'返回列表' }}</button></template>
    <template v-else-if="step==='edit'" #footer>
      <WarehouseDisabledHint :disabled="leaveBlocked" reason="正在提交或核对结果，暂不能返回"><button type="button" class="wm-secondary-button" :disabled="leaveBlocked" @click="back">{{ startEditing?'取消':'返回选择' }}</button></WarehouseDisabledHint>
      <WarehouseDisabledHint :disabled="busy||preparing||Boolean(blocked)||Boolean(dialog?.validationMessage)||state.refreshRequired" :reason="blocked||dialog?.validationMessage||'正在提交或刷新数据，请稍候'"><button type="submit" class="wm-primary-button" :disabled="busy||preparing||Boolean(blocked)||Boolean(dialog?.validationMessage)||state.refreshRequired">{{ uncertain?'原样重试核对结果':`提交本批${stageLabel}` }}</button></WarehouseDisabledHint>
    </template>
    <template v-else-if="startEditing" #footer><WarehouseDisabledHint :disabled="preparing" reason="正在复核所选单据，请稍候"><button type="button" class="wm-secondary-button" :disabled="preparing" @click="close">返回列表重新选择</button></WarehouseDisabledHint></template>
  </WarehouseDialog>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
<style src="@/styles/outbound-batch.css"></style>
