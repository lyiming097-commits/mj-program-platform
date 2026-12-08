<script setup>
import { moneyInputText } from '../../domain/money.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue';
import {PlatformSearchSelect} from '@platform-ui';
import BusinessDialog from './BusinessDialog.vue';
import UnsavedChangesDialog from '../UnsavedChangesDialog.vue';
import FormField from './FormField.vue';
import DataTable from './DataTable.vue';
import PrePurchaseSourceCheck from './PrePurchaseSourceCheck.vue';
import {prePurchaseGateway as gateway} from '../../data/prepurchase-gateway.js';
import {makingRequest, normalizeMakingPrice} from '../../domain/prepurchase.js';
import {commonPrePurchaseSuppliers} from '../../domain/prepurchase-suppliers.js';
import {createValidationGate} from '../../validation/validation-gate.js';

import '../../styles/intake-dialog.css';
import '../../styles/intake-compact.css';
import '../../styles/prepurchase-making-dialog.css';
const props=defineProps({rows:Array,state:Object,suspended:Boolean,supplierCoverage:{type:Object,default:()=>new Map()},supplierProfileId:{type:String,default:''}});
const emit=defineEmits(['close','created','dirty-change','busy-change','source-checks']);
const validation=createValidationGate(),items=ref([]),form=ref({}),busy=ref(false),error=ref(''),discard=ref(false);

const sourceChecks=ref([]);
const sourceChecksSupported=computed(()=>props.state.server?.access?.features?.prePurchaseBomReconciliation===true);
const sourceReviews=computed(()=>sourceChecks.value.filter(check=>check.status==='review').length);
const sourcePending=computed(()=>sourceChecks.value.filter(check=>check.status!=='verified'&&check.status!=='review').length);
const sourceSummary=computed(()=>sourceReviews.value?`${sourceReviews.value} 条来源待核对`:sourcePending.value?`${sourcePending.value} 条待核验`:`${sourceChecks.value.length} 条通过`);
function setSourceChecks(checks){sourceChecks.value=checks||[];emit('source-checks',sourceChecks.value);}
function readSourceFailure(cause){if(cause.code==='BOM_SOURCE_CHANGED')setSourceChecks(cause.data?.detail?.items||[]);}
const outsourcing=computed(()=>props.rows[0]?.kind==='outsource');
const orderName=computed(()=>outsourcing.value?'委外单':'采购单');
const title=computed(()=>`制作${orderName.value}`);
const subtitle=computed(()=>`${props.rows[0]?.ledgerName||''} · ${items.value.length} 条来源 · 一次选择一个${outsourcing.value?'加工商':'供应商'}`);
const surfaceProps=computed(()=>({title:title.value,subtitle:subtitle.value,busy:busy.value,
 panelClass:'pm-intake-dialog pm-intake-compact-dialog pm-prepurchase-making-dialog'}));
const capabilityMissing=computed(()=>outsourcing.value&&props.state.server?.access?.features?.separateOutsourceDocumentEditing!==true);
const trigger=typeof document==='undefined'?null:document.activeElement;
onBeforeUnmount(()=>{
 nextTick(()=>{
  if(trigger?.isConnected&&document.activeElement===document.body)trigger.focus({preventScroll:true});
 });
});
const assignedBuyer=computed(()=>props.rows.some(row=>row.allowedPurchaserUserIds?.length||row.purchaserUserId&&row.purchaserUserId!==row.handlerUserId)?props.rows[0].purchaserUserId:'');
let operationId='',frozen=null;
const uncertain=ref(false);
const inputLocked=computed(()=>busy.value||uncertain.value);
const inputLockReason=computed(()=>uncertain.value?'提交结果尚未确认，请先重试同一操作，确认结果后再修改。':'正在处理操作，请稍候再试。');
const manualPrices = new Map();
const commonSuppliers = computed(() => commonPrePurchaseSuppliers(items.value, props.supplierCoverage));
const suppliers = computed(() => commonSuppliers.value.map(candidate => ({ value: candidate.supplierProfileId, label: candidate.name })));

function selectSupplier(supplierId) {
  form.value.supplierProfileId = supplierId;
  const prices = manualPrices.get(supplierId);
  for (const row of items.value) {
    const candidate = props.supplierCoverage.get(row.id)?.candidates?.find(option => option.supplierProfileId === supplierId);
    row.unitPrice = prices?.get(row.id) ?? moneyInputText(candidate?.unitPrice);
  }
}

function editPrice(row, value) {
  row.unitPrice = value;
  const supplierId = form.value.supplierProfileId;
  if (!manualPrices.has(supplierId)) manualPrices.set(supplierId, new Map());
  manualPrices.get(supplierId).set(row.id, value);
}

watch(() => props.rows, rows => {
  items.value = rows.map(row => ({ ...row, makingQuantity: formatDecimal(row.remainingQuantity, ''), unitPrice: '', deliveryDate: row.requiredDate }));
  manualPrices.clear();
  form.value = { buyerUserId: assignedBuyer.value || props.state.context.userId || '', note: '' };
  const soleSupplier = suppliers.value.length === 1 ? suppliers.value[0].value : '';
  selectSupplier(props.supplierProfileId || soleSupplier);
  sourceChecks.value = [];
  error.value = '';
  operationId = crypto.randomUUID();
  uncertain.value = false;
  frozen = null;
}, { immediate: true });
const dirty=computed(()=>items.value.length>0);
watch(dirty,value=>emit('dirty-change',value),{immediate:true,flush:'sync'});
watch(busy,value=>emit('busy-change',value),{flush:'sync'});
const supplyReady = computed(() => suppliers.value.length > 0);
const people=computed(()=>(props.state.server.people?.employees||[]).map(row=>({value:row.userId,label:row.name})));
const columns=computed(()=>[['material','物料 / 来源订单',260],['quantity',outsourcing.value?'本次加工数量':'本次采购数量',145],['price',outsourcing.value?'加工单价':'单价',135],['date','交期',155]].map(([key,label,width])=>({key,label,width})));
function close(){if(!busy.value)discard.value=true;}
async function prepare(){if(busy.value||capabilityMissing.value||!validation.validate())return;if(!supplyReady.value){error.value='供货关系读取不完整或所选供应商无法覆盖全部物料，请返回列表刷新后重试。';return;}busy.value=true;error.value='';let result;try{
 const participants = { ...form.value, approverUserId: '' };
 const request=makingRequest(items.value,participants,operationId,'',suppliers.value.map(row=>row.value));
 // The signed validation protocol remains internal to direct document creation.
 const checked=(await gateway.preview(request)).item;
 setSourceChecks(checked.sourceChecks);
 if(sourceReviews.value)throw new Error(`来源待核对，请处理差异后重新制作${orderName.value}。`);
 frozen={...request,previewSignature:checked.signature};
 result=await createOrder();
 }catch(cause){error.value=cause.message;readSourceFailure(cause);}finally{busy.value=false;}
 if(result){emit('dirty-change',false);emit('created',result);}}
async function createOrder(){try{
 return (await gateway.make(frozen)).item;
 }catch(cause){
  uncertain.value=!cause.status||cause.status>=500;
  const message=cause.code==='MAKING_PREVIEW_CHANGED'?`制单依据已变化，请核对后重新制作${orderName.value}。`:cause.message;
  error.value=uncertain.value?`结果尚未确认，请使用相同操作重试；系统会返回同一张${orderName.value}，避免重复制单。 `+message:message;
  readSourceFailure(cause);
  if(!uncertain.value){frozen=null;operationId=crypto.randomUUID();}
 }}
async function confirm(){if(busy.value||!frozen)return;busy.value=true;error.value='';let result;try{
 result=await createOrder();
 }finally{busy.value=false;}
 if(result){emit('dirty-change',false);emit('created',result);}}
</script>
<template>
 <BusinessDialog :open="true" v-bind="surfaceProps" :suspended="suspended||discard" :validation="{gate:validation,identity:'prepurchase-making'}" @close="close">
  <template #title-extra><strong class="pm-intake-status-badge">填写制单信息</strong></template>
  <div class="pm-dialog-body pm-intake-body pm-prepurchase-making-body">
   <p v-if="capabilityMissing" class="pm-inline-warning" role="status">委外单独立办理需配套后端更新，当前不能制单。</p>
   <p v-if="(!sourceChecksSupported)" class="pm-inline-warning" role="status">BOM 自动核验需要配套更新后端，当前沿用原制单校验。</p>
   <p v-else-if="(!sourceChecks.length)" class="pm-muted" role="status">{{`制作${orderName}时实时核对 BOM 来源。`}}</p>
   <details v-if="sourceChecksSupported&&sourceChecks.length" class="pm-prepurchase-making-checks" :open="sourceReviews>0"><summary>来源核验：{{sourceSummary}}</summary><p class="pm-muted">核验通过的明细可继续制单，提交前仍会实时核验。</p><PrePurchaseSourceCheck v-for="check in sourceChecks" :key="check.prePurchaseId" :row="items.find(row=>row.id===check.prePurchaseId)||{}" :check="check"><ProcurementDisabledHint v-if="check.status==='review'" :disabled="busy" reason="正在处理操作，请稍候再查看余额。"><button type="button" class="pm-link" :disabled="busy" @click="close">返回列表查看余额</button></ProcurementDisabledHint></PrePurchaseSourceCheck></details>

    <section class="pm-intake-card">
     <header class="pm-intake-card-heading"><h3>制单信息</h3><span>确认{{outsourcing?'加工商':'供应商'}}与采购负责人</span></header>
     <div class="pm-form-grid">
      <FormField :label="outsourcing?'加工商':'供应商'" required><ProcurementDisabledHint :disabled="inputLocked||!suppliers.length" :reason="!suppliers.length?'所选物料没有共同供应商，请返回列表重新选择。':inputLockReason"><PlatformSearchSelect :model-value="form.supplierProfileId" :options="suppliers" aria-label="制单供应商" required :disabled="inputLocked||!suppliers.length" @update:model-value="selectSupplier"/></ProcurementDisabledHint></FormField>
      <FormField label="采购负责人" required><ProcurementDisabledHint :disabled="inputLocked||Boolean(assignedBuyer)" :reason="assignedBuyer?'采购负责人已按余额接收人固定，换人请先移交余额。':inputLockReason"><PlatformSearchSelect v-model="form.buyerUserId" :options="people" aria-label="采购负责人" required :disabled="inputLocked||Boolean(assignedBuyer)"/></ProcurementDisabledHint></FormField>
     </div>
    </section>
    <section class="pm-intake-card pm-prepurchase-making-lines"><header class="pm-intake-card-heading"><h3>{{outsourcing?'加工明细':'采购明细'}}</h3><span>{{items.length}} 条来源 · 核对数量、单价与交期</span></header>
    <DataTable  :columns="columns" :rows="items" label="本次制单来源" simple-empty><template #header="{column}"><span>{{column.label}}</span><template v-if="['quantity','price','date'].includes(column.key)"><span class="pm-required" aria-hidden="true"> *</span><span class="pm-sr-only">（必填）</span></template></template><template #cell="{row,column}"><div v-if="column.key==='material'"><strong>{{row.itemSnapshot.itemName}}</strong><small>{{row.itemSnapshot.itemCode}} · {{row.itemSnapshot.model}} · {{row.orderNumber}} · {{row.sourcePath}}</small><small>余额 {{ formatDecimal(row.remainingQuantity) }} {{row.itemSnapshot.unit}}</small></div><ProcurementDisabledHint v-else-if="column.key==='quantity'" :disabled="inputLocked" :reason="inputLockReason"><input v-model="row.makingQuantity" type="number" min="0.000001" step="0.000001" :max="row.remainingQuantity" required :disabled="inputLocked" :aria-label="`${row.orderNumber} ${row.sourcePath}本次${outsourcing?'加工':'采购'}数量`"/></ProcurementDisabledHint>
     <template v-else-if="column.key==='price'">
      <ProcurementDisabledHint :disabled="inputLocked || !form.supplierProfileId" :reason="inputLocked ? inputLockReason : '请先选择供应商。'">
       <input :value="row.unitPrice" type="text" inputmode="decimal" min="0" step="0.000001" required :disabled="inputLocked || !form.supplierProfileId" :aria-label="`${row.orderNumber} ${row.sourcePath}单价`" @input="editPrice(row, $event.target.value)"/>
      </ProcurementDisabledHint>
      <small v-if="form.supplierProfileId && row.unitPrice === ''">请填写单价</small>
      <small v-else-if="/\.\d{7,}$/.test(normalizeMakingPrice(row.unitPrice))">单价最多六位小数，请核对</small>
     </template>
     <ProcurementDisabledHint v-else :disabled="inputLocked" :reason="inputLockReason"><input v-model="row.deliveryDate" type="date" required :disabled="inputLocked" :aria-label="`${row.orderNumber} ${row.sourcePath}交期`"/></ProcurementDisabledHint></template></DataTable>
    
    </section>
    <section class="pm-intake-card"><FormField :label="outsourcing?'委外备注':'采购备注'"><ProcurementDisabledHint :disabled="inputLocked" :reason="inputLockReason"><textarea v-model="form.note" rows="2" :disabled="inputLocked"/></ProcurementDisabledHint></FormField></section>
  </div>
  <div v-if="error" class="pm-form-error" role="alert">{{error}}</div>
  <footer class="pm-dialog-footer">
   <ProcurementDisabledHint :disabled="busy" reason="正在处理操作，请稍候。"><button type="button" class="pm-button" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint>
   <ProcurementDisabledHint :disabled="busy||capabilityMissing" :reason="capabilityMissing?'委外单独立办理需配套后端更新。':'正在处理操作，请稍候。'"><button type="button" class="pm-button pm-primary" :disabled="busy||capabilityMissing" @click="uncertain?confirm():prepare()">{{busy?'正在处理…':uncertain?'重试确认制单':`制作${orderName}`}}</button></ProcurementDisabledHint>
  </footer>
 </BusinessDialog>
 <UnsavedChangesDialog :open="discard" :message="uncertain?`提交结果尚未确认，关闭后请先在已制${orderName}核对，勿直接另建单据。是否关闭？`:`尚未完成本次${orderName}制作，是否放弃填写内容？`" @cancel="discard=false" @confirm="discard=false;emit('dirty-change',false);emit('close')"/>
</template>
