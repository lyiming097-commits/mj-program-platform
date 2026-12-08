<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { computed, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import BusinessDialog from './BusinessDialog.vue';
import FormField from './FormField.vue';
import UnsavedChangesDialog from '../UnsavedChangesDialog.vue';
import { prePurchaseGateway as gateway } from '../../data/prepurchase-gateway.js';
const props = defineProps({row:Object,state:Object,suspended:Boolean});
const emit = defineEmits(['close','saved','busy-change','dirty-change']);
const data=ref({operationId:crypto.randomUUID(),expectedVersion:Number(props.row.version),purchaserUserId:'',reason:''});
const busy=ref(false),error=ref(''),discard=ref(false),uncertain=ref(false);
const allowed=computed(()=>props.row.allowedPurchaserUserIds || []);
const people=computed(()=>(props.state.server.people?.employees||[]).filter(person=>person.roles?.some(role=>['admin','supervisor','purchaser'].includes(role))&&(!allowed.value.length||allowed.value.includes(person.userId))&&person.userId!==props.row.purchaserUserId).map(person=>({value:person.userId,label:person.name,description:person.userId,searchText:`${person.pinyin||''} ${person.pinyinInitials||''}`})));
watch(busy,value=>emit('busy-change',value),{flush:'sync'});
watch(data,()=>emit('dirty-change',true),{deep:true,immediate:true});
function close(){if(!busy.value)discard.value=true;}
async function save(){
 if(busy.value||!data.value.reason.trim()||!data.value.purchaserUserId)return;
 busy.value=true;error.value='';
 try{await gateway.transfer(props.row.id,data.value);emit('dirty-change',false);emit('saved');}
 catch(cause){uncertain.value=!cause.status||cause.status>=500;error.value=(uncertain.value?'结果尚未确认，请重试同一移交操作。 ':'')+cause.message;}
 finally{busy.value=false;}
}
</script>
<template>
 <BusinessDialog :open="true" title="移交未制单余额" :busy="busy" :suspended="suspended||discard" @close="close">
  <div class="pm-dialog-body"><p>{{row.itemSnapshot.itemName}} · {{row.orderNumber}}</p><p>仅移交剩余 {{ formatDecimal(row.remainingQuantity) }} {{row.itemSnapshot.unit}}，已制采购单保留。</p>
   <FormField label="新采购负责人" required><ProcurementDisabledHint :disabled="busy||uncertain" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><PlatformSearchSelect v-model="data.purchaserUserId" :options="people" :disabled="busy||uncertain" aria-label="移交接收人" placeholder="选择有效接收人"/></ProcurementDisabledHint></FormField>
   <p v-if="!people.length" class="pm-muted" role="status">暂无其他有效候选，请管理员先维护允许采购名单。</p>
   <FormField label="移交原因" required><ProcurementDisabledHint :disabled="busy||uncertain" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><textarea v-model="data.reason" :disabled="busy||uncertain" aria-label="移交原因" required/></ProcurementDisabledHint></FormField><p v-if="error" role="alert" class="pm-form-error">{{error}}</p>
  </div>
  <footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><button type="button" class="pm-button" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy||!data.purchaserUserId||!data.reason.trim()" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><button type="button" class="pm-button pm-primary" :disabled="busy||!data.purchaserUserId||!data.reason.trim()" @click="save">{{busy?'正在移交…':uncertain?'重试移交':'确认移交'}}</button></ProcurementDisabledHint></footer>
 </BusinessDialog>
 <UnsavedChangesDialog :open="discard" message="尚未完成余额移交，是否放弃填写内容？" @cancel="discard=false" @confirm="emit('dirty-change',false);emit('close')"/>
</template>
