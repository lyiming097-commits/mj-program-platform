<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import { useTaskOptions } from '../../composables/useTaskOptions.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed, onBeforeUnmount, provide, ref, watch } from "vue";
import { supplierRecommendationKey, usePurchaseSupplierRecommendation } from '../../composables/usePurchaseSupplierRecommendation.js';
import { PlatformSearchSelect } from "@platform-ui";
import PurchaseContractField from './PurchaseContractField.vue';
import PurchaseContractLineEditor from './PurchaseContractLineEditor.vue';
import PurchaseContractRecords from './PurchaseContractRecords.vue';

import { executionTargets } from '../../domain/execution.js';
import { preparationPartRows } from '../../domain/preparation.js';
import FormField from "./FormField.vue";

import { contractGroups } from "../../domain/contracts.js";
import { peopleOptions, approverOptions } from "../../data/server/options.js";
const props=defineProps({draft:Object,errors:Object,state:Object,previewImage:[String,Array],readonly:Boolean,purchase:Object});
defineEmits(['action','original']);
const taskChoices=useTaskOptions(()=>props.state);
const taskLoading=ref(false),taskError=ref('');let taskSequence=0;
async function loadSource(){
 const id=props.draft.taskId,current=++taskSequence;taskError.value='';
 if(!props.state.server||!id){taskLoading.value=false;return;}
 taskLoading.value=true;
 try{await taskChoices.business.ensureTask(id);}catch(error){if(current===taskSequence)taskError.value=error.message;}
 finally{if(current===taskSequence)taskLoading.value=false;}
}
watch(()=>props.draft.taskId,loadSource,{immediate:true});
const localFiles=ref([]);

const approvers=computed(()=>approverOptions(props.state,props.purchase?.server?.approverUserId,props.purchase?.approver));
const approverDisabled=option=>approvers.value.find(row=>row.value===option.value)?.disabled===true;
const supplyRecommendation = usePurchaseSupplierRecommendation(props);
provide(supplierRecommendationKey, supplyRecommendation);
const outsourcing=computed(()=>props.draft.contractKind==='outsourcing');
const separateContract=computed(()=>Boolean(props.draft.server));
const approverLabel = computed(() => props.draft.server?.documentOrigin === 'pre_purchase' ? '合同审批人' : '审批人');
const groups=computed(()=>props.draft.server
 ? contractGroups(props.draft).map(([title,fields],index)=>[title,index===0
   ? fields.map(field=>field[0]==='number'?['contractNumber','合同编号',false]:field) : fields])
 : contractGroups(props.draft));
const tasks=computed(()=>props.state.tasks.filter(t=>t.receivedAt&&!t.cancelled&&t.accountId===props.state.context.account).map(t=>({value:t.id,label:([t.number,t.name].filter(Boolean).join(' · ')),searchText:[t.number,t.name,t.id].filter(Boolean).join(' ')})));
const sourceDoc=computed(()=>props.state.tasks.find(t=>t.id===props.draft.taskId)?.documents.find(d=>d.id===props.draft.documentId));
function syncSource(id=props.draft.documentLineId){
  if(taskLoading.value||taskError.value)return;
  if(outsourcing.value){
    const task=props.state.tasks.find(t=>t.id===props.draft.taskId),product=task?.products.find(p=>p.id===props.draft.productId),target=product&&executionTargets(props.state,task,product).find(t=>t.id===(props.draft.splitId||''));
    const part=target&&preparationPartRows(props.state,task,product,target,'车间生产').find(p=>p.code===props.draft.code);
    if(part)Object.assign(props.draft,{code:part.code,unit:part.unit,quantity:part.executionQty});
    return;
  }
  const line=sourceDoc.value?.lines.find(l=>l.id===id)||props.state.tasks.find(t=>t.id===props.draft.taskId)?.products[0];
  if(line)Object.assign(props.draft,{documentLineId:line.id,name:line.name,code:line.code,model:line.model,quantity:line.quantity,unit:line.unit});
}
function files(event){for(const file of event.target.files){localFiles.value.push({name:file.name,url:URL.createObjectURL(file)});props.draft.attachments.push({name:file.name,size:file.size,type:file.type});}event.target.value='';}
function removeFile(index){const [file]=props.draft.attachments.splice(index,1);const local=localFiles.value.find(f=>f.name===file.name);if(local){URL.revokeObjectURL(local.url);localFiles.value=localFiles.value.filter(f=>f!==local);}}
onBeforeUnmount(()=>localFiles.value.forEach(f=>URL.revokeObjectURL(f.url)));
</script>
<template>
  <div class="pm-dialog-body" :class="{ 'pm-contract-editor-body': true, 'pm-contract-editor-split': (previewImage) }">
    <div class="pm-contract-form-pane" :role="('region')" :aria-label="('合同表单')" :tabindex="(0)">
    <section v-if="draft.server?.contractSource==='supplier_upload'" class="pm-info-section"><h3>供应商合同 · {{draft.server.supplierContractNumber}}</h3><p>合同正文使用上传原件；校对内容与原件一起保存在合同版本中。</p><p class="pm-muted">{{draft.server.supplierContractSnapshot?.file?.filename}}</p></section>
    <p v-if="outsourcing && draft.server && state.server?.access?.features?.separateOutsourceDocumentEditing!==true" class="pm-inline-warning" role="status">委外合同独立办理需配套后端更新；当前不能编辑合同。</p>
    <p v-if="draft.server" class="pm-inline-info">{{outsourcing?'委外单':'采购单'}} {{draft.purchaseOrderNumber||draft.number}} · 合同 {{draft.contractNumber||'首次制作时自动编号'}}</p>
    <section v-if="draft.server?.lines.length>1" class="pm-form-section"><h3>采购来源 · {{ draft.server.lines.length }} 条明细</h3><p>{{ [...new Set((draft.server.allocations||[]).map(a=>state.tasks.find(t=>t.id===a.taskId)?.number||state.tasks.find(t=>t.id===a.taskId)?.name).filter(Boolean))].join('、') || '独立采购' }}</p><p v-if="draft.server.mergeSources?.length" class="pm-muted">合并自 <button v-for="source in draft.server.mergeSources" :key="source.id" type="button" class="pm-link pm-merge-source-link" @click="$emit('action','purchase-history',{orderId:source.id})">{{source.number}}</button></p></section>
    <ProcurementDisabledHint v-if="(!separateContract) && !readonly && !(draft.server?.lines.length>1) && draft.server?.documentOrigin!=='pre_purchase'" as="section" region :disabled="readonly" reason="当前合同只读，不能修改采购来源。" label="采购来源" class="pm-form-section pm-contract-source-section">
      <div class="pm-contract-source-heading"><h3>{{ outsourcing ? '委外来源' : '采购来源' }}</h3><ProcurementDisabledHint :disabled="!draft.taskId" reason="请先选择来源采购任务。"><button type="button" class="pm-button pm-small" :disabled="readonly || !draft.taskId" @click="syncSource()">{{ outsourcing ? '同步委外数量' : '同步物料信息' }}</button></ProcurementDisabledHint></div>
      <div v-if="!outsourcing" class="pm-contract-source-grid">
        <FormField label="采购用途"><select v-validation-field="{ key: 'purpose', value: draft.purpose }" v-model="draft.purpose"><option>任务采购</option><option>滚动备库</option><option>独立采购</option></select></FormField>
        <FormField label="货品类别"><select v-validation-field="{ key: 'category', value: draft.category }" v-model="draft.category"><option>物料</option><option>半成品</option><option>成品</option></select></FormField>
        <FormField label="关联任务" :error="errors.taskId" :required="draft.purpose === '任务采购'" data-field="taskId" v-slot="a"><PlatformSearchSelect v-validation-field="{ key: 'taskId', value: draft.taskId }" v-model="draft.taskId" :options="tasks" :fetch-options="state.server?taskChoices.fetchOptions:null" :fetch-key="taskChoices.fetchKey.value" aria-label="关联采购任务" placeholder="请选择已接收任务" :menu-z-index="180" :invalid="Boolean(a.invalid)" :aria-describedby="a.describedby" /></FormField>
        <FormField v-if="sourceDoc" label="拆料明细" class="pm-contract-source-line" :error="errors.documentLineId" v-slot="a"><select v-validation-field="{ key: 'documentLineId', value: draft.documentLineId }" :value="draft.documentLineId" :aria-invalid="a.invalid" :aria-describedby="a.describedby" @change="syncSource($event.target.value)"><option v-for="line in sourceDoc.lines" :key="line.id" :value="line.id">{{ line.code }} · {{ line.name }} · {{ formatDecimal(line.quantity) }} {{ line.unit }}</option></select></FormField>
      </div>
      <p v-else class="pm-muted">{{ tasks.find(task => task.value === draft.taskId)?.label || '来自关联生产任务' }}</p>
    </ProcurementDisabledHint>
    
    <p v-if="taskLoading" role="status" class="pm-inline-info">正在读取来源任务…</p><p v-else-if="taskError" role="alert" class="pm-error">{{taskError}} <button type="button" class="pm-button" @click="loadSource">重试来源任务</button></p>
    <p v-if="(supplyRecommendation.loading.value)" class="pm-inline-info" role="status">正在查询供货关系…</p>
    <p v-else-if="(supplyRecommendation.error.value)" class="pm-error" role="alert">{{supplyRecommendation.error.value}} <button class="pm-link-button" type="button" @click="supplyRecommendation.reload">重试</button></p>
    <p v-else-if="(supplyRecommendation.message.value)" class="pm-inline-info">{{supplyRecommendation.message.value}}</p>
    <details v-for="([title,fields],index) in groups" :key="title" class="pm-contract-stage" :class="{ 'pm-contract-stage-invalid': (fields.some(([key]) => errors[key]) || index===1 && Object.keys(errors.lineErrors||{}).length>0) }" :data-section="index" open>
      <summary>{{index+1}}. {{title}}</summary>
      <p v-if="separateContract && index===1" class="pm-muted">{{outsourcing?'加工':'采购'}}明细沿用关联{{outsourcing?'委外单':'采购单'}}；调整{{outsourcing?'加工商':'供应商'}}、单价或交期，请在{{outsourcing?'委外单':'采购单'}}办理中编辑。</p>
      <p v-if="separateContract && index===1" class="pm-muted">{{state.server?.access?.features?.contractLineRemarksEditing===true?'物料备注可在此单独填写，仅用于本合同。':'物料备注编辑需配套后端更新。'}}</p>
      <PurchaseContractLineEditor v-if="(index === 1)" :draft="draft" :state="state" :errors="errors" :fields="fields" :readonly="readonly" :document-readonly="separateContract" />
      <div v-else class="pm-form-grid">
        <PurchaseContractField v-for="field in fields" :key="field[0]" :field="field" :draft="draft" :state="state" :errors="errors" :readonly="readonly || separateContract && ['supplier','buyerCompany'].includes(field[0])" />
      </div>
      
    </details>
    <ProcurementDisabledHint as="section" region :disabled="readonly" reason="当前合同只读，不能修改采购负责人或审批人。" label="合同人员" class="pm-form-section"><h3>采购审批</h3><div class="pm-form-grid">
      <FormField label="采购负责人" :error="errors.buyer" :required="!separateContract" data-field="buyer" v-slot="a"><span v-if="separateContract">{{peopleOptions(state,true).find(row=>row.value===draft.buyer)?.label || purchase?.buyer || '未注明'}}</span><PlatformSearchSelect v-else v-validation-field="{ key: 'buyer', value: draft.buyer }" v-model="draft.buyer" :disabled="separateContract" :options="peopleOptions(state,true)" aria-label="选择采购负责人" :menu-z-index="180" :invalid="(Boolean(a.invalid))" :aria-describedby="(a.describedby)"/></FormField>
      <FormField :label="approverLabel" :error="errors.approver" :required="true" data-field="approver" v-slot="a"><PlatformSearchSelect v-validation-field="{ key: 'approver', value: draft.approver }" v-model="draft.approver" :options="approvers" :option-disabled="approverDisabled" :aria-label="`选择${approverLabel}`" :menu-z-index="180" :invalid="(Boolean(a.invalid))" :aria-describedby="(a.describedby)"/></FormField>
    </div></ProcurementDisabledHint>
    <PurchaseContractRecords v-if="purchase" :purchase="purchase" :state="state" default-open @original="(version,download)=>$emit('original',version,download)" />
    <section v-if="!state.server" class="pm-form-section"><h3>附件</h3><AttachmentUploadButton><input type="file" multiple aria-label="选择本地附件" @change="files"/></AttachmentUploadButton>
      <ul class="pm-attachment-list"><li v-for="(file,i) in draft.attachments" :key="i"><a v-if="localFiles.some(f=>f.name===file.name)" :href="localFiles.find(f=>f.name===file.name)?.url" target="_blank" rel="noopener">{{file.name}}</a><span v-else>{{file.name}} · 需重新选择查看</span><button type="button" class="pm-icon-button" :aria-label="`移除附件${file.name}`" @click="removeFile(i)">×</button></li></ul>
    </section>
    </div>
    <section v-if="previewImage" class="pm-contract-preview" aria-label="合同预览">
      <h3>合同预览 · A4</h3>
      <div class="pm-contract-preview-scroll" :role="('region')" :aria-label="('合同预览内容')" :tabindex="(0)">
        <img v-for="(image,index) in (Array.isArray(previewImage)?previewImage:[previewImage])" :key="index" :src="image" :alt="outsourcing?'委外加工合同完整预览':'订货合同完整预览'"/>
      </div>
    </section>
  </div>
</template>

<style scoped>
.pm-merge-source-link{margin-right:10px;overflow-wrap:anywhere;text-align:left}
</style>
