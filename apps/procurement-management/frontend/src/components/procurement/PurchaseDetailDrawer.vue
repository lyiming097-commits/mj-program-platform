<script setup>
import { computed, nextTick, ref, watch, onBeforeUnmount } from 'vue';
import BusinessDialog from './BusinessDialog.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import PurchaseSourceAllocations from './PurchaseSourceAllocations.vue';
import PurchaseOrderCancellation from './PurchaseOrderCancellation.vue';
import PurchaseContractSummary from './PurchaseContractSummary.vue';
import StatusBadge from './StatusBadge.vue';
import { canPurchase, canUseBusiness } from '../../domain/access.js';
import { orderDocument, renderOrderDocument } from '../../domain/order-document.js';
import { contractPdf, downloadContract, printDocumentPages } from '../../domain/contract-document.js';
import '../../styles/purchase-detail.css';
const props=defineProps({purchase:Object,sourceTaskId:String,state:Object,suspended:Boolean,writable:Boolean,editing:Boolean,formBusy:Boolean});
const emit=defineEmits(['close','action','command','busy-change','dirty-change','cancelled','view-change']);
const outsourcing=computed(()=>props.purchase?.contractKind==='outsourcing');
const orderName=computed(()=>outsourcing.value?'委外单':'采购单');
const capabilityMissing=computed(()=>outsourcing.value&&props.state.server?.access?.features?.separateOutsourceDocumentEditing!==true);
const editable=computed(()=>!capabilityMissing.value&&props.writable&&(canPurchase(props.state)||!props.state.server&&canUseBusiness(props.state)));
const busy=ref(false),error=ref(''),wholeOrder=ref(true);
const cancellation=ref(null),cancellationOpen=ref(false),editButton=ref(null);
let opener,restoreEditFocus=false;
watch(()=>Boolean(props.purchase),open=>{if(open)opener=document.activeElement;},{immediate:true});
watch(()=>[props.purchase?.id,props.sourceTaskId],()=>{wholeOrder.value=!props.sourceTaskId;error.value='';},{immediate:true});
watch([()=>props.editing,()=>props.suspended],async([editing,suspended],[wasEditing])=>{
 if(wasEditing&&!editing)restoreEditFocus=true;
 if(restoreEditFocus&&!editing&&!suspended){await nextTick();editButton.value?.focus({preventScroll:true});restoreEditFocus=false;}
},{flush:'post'});
const editReason=computed(()=>busy.value?'正在处理单据，请稍候。':capabilityMissing.value?'委外单独立办理需配套后端更新。':!editable.value?'当前身份无权编辑单据。':props.purchase?.server?.contractSource==='supplier_upload'?'已绑定供应商合同原件，不能直接修改单据。':'单据已提交审批或执行，不能直接编辑。');
const editDisabled=computed(()=>busy.value||!editable.value||!['draft','returned'].includes(props.purchase?.status)||props.purchase?.server?.contractSource==='supplier_upload');
function cancellationBusy(value){busy.value=value;emit('busy-change',value);}
async function outsourceDocumentAction(pdf=false){
 if(!outsourcing.value||busy.value)return;
 const target=pdf?null:window.open('','_blank');
 busy.value=true;emit('busy-change',true);error.value='';
 try{
  if(!pdf&&!target)throw new Error('打印窗口未打开，请允许浏览器打开打印窗口后重试。');
  const data=orderDocument(props.purchase,wholeOrder.value?'':props.sourceTaskId),pages=await renderOrderDocument(data);
  if(pdf)downloadContract(await contractPdf(pages),data.number);else await printDocumentPages(pages,target,`${data.title} ${data.number}`);
 }catch(cause){target?.close();error.value=cause.message;}
 finally{busy.value=false;emit('busy-change',false);}
}
defineExpose({discard:()=>cancellation.value?.discard()});
onBeforeUnmount(()=>{emit('busy-change',false);nextTick(()=>{if(opener?.isConnected&&document.activeElement===document.body)opener.focus({preventScroll:true});});});
</script>
<template>
 <BusinessDialog :open="Boolean(purchase)" :title="`${orderName}办理`" :subtitle="`${orderName} ${purchase?.purchaseOrderNumber||purchase?.number||''}`" :panel-class="`pm-purchase-detail-dialog${editing?' pm-purchase-order-editing':''}`" :busy="busy||formBusy" :suspended="suspended||cancellationOpen" @close="!busy&&!formBusy&&emit('close')">
  <template v-if="purchase" #title-extra><StatusBadge :value="purchase.status==='cancelled'?'已撤销':'已制单'"/><span v-if="editing" class="pm-muted" role="status">编辑中</span></template>
  <template v-if="purchase&&editing"><slot name="order-editor"/></template>
  <template v-else-if="purchase">
   <div class="pm-purchase-body pm-dialog-body pm-purchase-detail-body">
    <p v-if="capabilityMissing" class="pm-inline-info" role="status">委外单独立办理需配套后端更新；当前可查看单据。</p>
    <PurchaseSourceAllocations v-if="purchase.server?.documentOrigin==='pre_purchase'" :purchase="purchase" :task-id="sourceTaskId" v-model:whole="wholeOrder"/>
    <PurchaseContractSummary :purchase="purchase" view="order" :task-id="!wholeOrder?sourceTaskId:''"/>
    <p v-if="purchase.server?.supplierCodeCorrection" class="pm-muted">
      供应商现编码 {{purchase.server.supplierCodeCorrection.currentCode}} · 原编码 {{purchase.server.supplierCodeCorrection.originalCode}}
    </p>
    <section v-if="purchase.note" class="pm-info-section"><h3>{{orderName}}备注</h3><p class="pm-preserve-lines">{{purchase.note}}</p></section>
    <PurchaseOrderCancellation v-if="purchase.server?.documentOrigin==='pre_purchase'" ref="cancellation" :purchase="purchase" :writable="editable" :suspended="suspended" @cancelled="emit('cancelled')" @busy-change="cancellationBusy" @dirty-change="emit('dirty-change',$event)" @open-change="cancellationOpen=$event"/>
   </div>
   <p v-if="error" class="pm-form-error" role="alert">{{error}}</p>
   <footer class="pm-dialog-footer pm-purchase-detail-footer">
    <ProcurementDisabledHint :disabled="busy" reason="正在处理单据，请稍候。"><button type="button" class="pm-button" :disabled="busy" @click="emit('close')">关闭</button></ProcurementDisabledHint>
    <ProcurementDisabledHint v-if="outsourcing" :disabled="busy" reason="正在生成单据，请稍候。"><button type="button" class="pm-button" :disabled="busy" @click="outsourceDocumentAction()">打印委外单</button></ProcurementDisabledHint>
    <ProcurementDisabledHint v-if="outsourcing" :disabled="busy" reason="正在生成单据，请稍候。"><button type="button" class="pm-button" :disabled="busy" @click="outsourceDocumentAction(true)">导出委外单 PDF</button></ProcurementDisabledHint>
    <ProcurementDisabledHint :disabled="editDisabled" :reason="editReason"><button ref="editButton" type="button" class="pm-button" :disabled="editDisabled" @click="emit('action','purchaseOrder',{purchaseId:purchase.id})">编辑{{orderName}}</button></ProcurementDisabledHint>
    <ProcurementDisabledHint :disabled="busy" reason="正在处理单据，请稍候。"><button type="button" class="pm-button pm-primary" :disabled="busy" @click="emit('view-change','contract')">{{outsourcing?'委外合同办理':'采购合同办理'}}</button></ProcurementDisabledHint>
   </footer>
  </template>
 </BusinessDialog>
</template>
