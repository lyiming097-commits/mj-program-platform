<script setup>
import {PlatformSearchSelect} from '@platform-ui';
import FormField from './FormField.vue';
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import {prePurchaseGateway as gateway} from '../../data/prepurchase-gateway.js';
import UnsavedChangesDialog from '../UnsavedChangesDialog.vue';
import BusinessDialog from './BusinessDialog.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
const props=defineProps({purchase:Object,writable:Boolean,suspended:Boolean});
const emit=defineEmits(['cancelled','busy-change','dirty-change','open-change']);
const open=ref(false),busy=ref(false),note=ref(''),error=ref(''),discard=ref(false),uncertain=ref(false);
let operationId='',frozen=null;
const release=ref(null),receivers=ref({});
const receiverOptions=row=>(release.value?.employees||[]).filter(person=>!row.allowedUserIds.length||row.allowedUserIds.includes(person.value));
const receiversReady=computed(()=>props.purchase.server.materialPurchasingSnapshot?Boolean(release.value&&release.value.items.every(row=>!row.requiresReceiver||receivers.value[row.itemId])):true);
async function loadRelease(){busy.value=true;error.value='';try{release.value=(await gateway.cancelOptions(props.purchase.documentId)).item;}catch(cause){error.value=cause.message;}finally{busy.value=false;}}
const dirty=computed(()=>open.value&&Boolean(note.value.trim()||Object.keys(receivers.value).length));
watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});
watch(open,value=>emit('open-change',value),{flush:'sync'});
function start(){if(busy.value||!props.writable)return;open.value=true;note.value='';error.value='';operationId=crypto.randomUUID();frozen=null;uncertain.value=false;release.value=null;receivers.value={};if(props.purchase.server.materialPurchasingSnapshot)loadRelease();}
function clear(){if(busy.value)return;discard.value=false;open.value=false;note.value='';uncertain.value=false;frozen=null;}
function close(){if(busy.value)return;if(dirty.value)discard.value=true;else clear();}
async function cancel(){
 if(busy.value||!note.value.trim()||!receiversReady.value)return;
 frozen ||= {operationId,expectedVersion:Number(props.purchase.server.version),note:note.value,...(release.value?{receivers:receivers.value,materialRuleVersion:release.value.materialRuleVersion}:{})};
 busy.value=true;emit('busy-change',true);let completed=false;
 try{await gateway.cancel(props.purchase.documentId,frozen);completed=true;}
 catch(cause){uncertain.value=!cause.status||cause.status>=500;if(!uncertain.value)frozen=null;error.value=(uncertain.value?'结果尚未确认，请重试同一操作。 ':'')+cause.message;}
 finally{busy.value=false;emit('busy-change',false);}
 if(completed){clear();emit('cancelled');}
}
onBeforeUnmount(()=>{emit('dirty-change',false);emit('busy-change',false);emit('open-change',false);});
defineExpose({discard:clear});
</script>
<template>
 <section v-if="['draft','returned'].includes(purchase.status)" class="pm-info-section">
  <h3>撤销未执行采购单</h3><p>未提交审批、无仓储及结算引用时，可撤销整张采购单，并按原来源释放待制单余额。</p>
  <ProcurementDisabledHint :disabled="!writable||busy" reason="当前账号无办理权限或正在处理，请稍候。"><button type="button" class="pm-button" :disabled="!writable||busy" @click="start">撤销采购单并释放余额</button></ProcurementDisabledHint>
 </section>
 <BusinessDialog :open="open" title="撤销采购单" :busy="busy" :suspended="suspended||discard" @close="close">
  <div class="pm-dialog-body"><p>{{purchase.number}} 的全部未执行分配将回到原预采购余额，采购单保留撤销记录。</p><label class="pm-field">撤销原因<ProcurementDisabledHint :disabled="busy||uncertain" reason="提交结果待确认，请先重试同一操作。"><textarea v-model="note" required :disabled="busy||uncertain"/></ProcurementDisabledHint></label><template v-for="row in release?.items || []" :key="row.itemId"><FormField v-if="row.requiresReceiver" :label="`${row.name}余额接收人`" required><ProcurementDisabledHint :disabled="busy||uncertain" reason="正在处理或结果尚未确认，请先重试同一操作。"><PlatformSearchSelect v-model="receivers[row.itemId]" :options="receiverOptions(row)" :disabled="busy||uncertain" :aria-label="`${row.name}释放余额接收人`" placeholder="按现行规则明确选择"/></ProcurementDisabledHint></FormField></template><ProcurementDisabledHint v-if="purchase.server.materialPurchasingSnapshot" :disabled="busy||uncertain" reason="正在处理或结果尚未确认，请先重试同一操作。"><button type="button" class="pm-link" :disabled="busy||uncertain" @click="loadRelease">重新读取接收人选项</button></ProcurementDisabledHint><p v-if="error" role="alert" class="pm-error">{{error}}</p></div>
  <footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" reason="正在撤销，请稍候。"><button class="pm-button" type="button" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy||!note.trim()||!receiversReady" reason="请填写撤销原因，提交期间请稍候。"><button class="pm-button pm-primary" type="button" :disabled="busy||!note.trim()||!receiversReady" @click="cancel">{{uncertain?'重试确认撤销':'确认撤销'}}</button></ProcurementDisabledHint></footer>
 </BusinessDialog>
 <UnsavedChangesDialog :open="discard" @cancel="discard=false" @confirm="clear"/>
</template>
