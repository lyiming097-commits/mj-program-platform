<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import {computed,inject,onBeforeUnmount,ref,watch} from 'vue';
import {apiGet,apiPost} from '../../api.js';
import BusinessDialog from './BusinessDialog.vue';
import FormField from './FormField.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import {productionIssueBusyKey} from '../../composables/production-issue-busy.js';
const props=defineProps({task:Object,state:Object,productId:String,writable:Boolean,busy:Boolean,requestLeave:Function,suspended:Boolean});
const emit=defineEmits(['dirty-change','covered-change','busy-change','reload']);
const rows=ref([]),loading=ref(false),error=ref(''),target=ref(null),reason=ref(''),saving=ref(false),pending=ref(null);
const enabled=computed(()=>props.state?.server?.access?.features?.manualProductionIssueOnly===true);
const batches=computed(()=>rows.value.filter(row=>!props.productId||row.productId===props.productId));
const labels={pending:'待接收',accepted:'生产排程已接收',cancelling:'正在撤销，额度仍保留',cancelled:'已确认撤销'};
const dirty=computed(()=>Boolean(reason.value.trim()||pending.value));
const pageBusy=inject(productionIssueBusyKey,null);
const blocked=computed(()=>saving.value||Boolean(pending.value));
let generation=0,controller;
watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});
watch(target,value=>emit('covered-change',Boolean(value)),{flush:'sync'});
watch(blocked,value=>{emit('busy-change',value);if(pageBusy)pageBusy.value=value;},{flush:'sync'});
async function load(){
 controller?.abort();controller=new AbortController();const serial=++generation;
 rows.value=[];error.value='';if(!enabled.value)return;
 loading.value=true;
 try{const result=await apiGet(`/api/procurement-management/tasks/${props.task.id}/production-release-batches`,null,{signal:controller.signal});if(serial===generation)rows.value=result.item.batches;}
 catch(e){if(serial===generation&&!controller.signal.aborted)error.value=e.message;}
 finally{if(serial===generation)loading.value=false;}
}
function discard(){if(saving.value||pending.value)return;target.value=null;reason.value='';error.value='';}
defineExpose({discard});
function open(batch,resume=false){
 if(!props.writable||props.busy||saving.value)return;
 const action=()=>{target.value={batch,resume};reason.value='';error.value='';};
 if(props.requestLeave)props.requestLeave(action);else action();
}
function close(){
 if(saving.value||pending.value)return;
 if(dirty.value&&props.requestLeave)props.requestLeave(discard,{dirty:true,discard});else discard();
}
async function submit(){
 if(saving.value||!props.writable||!target.value||!reason.value.trim())return;
 if(!pending.value)pending.value={url:`/api/procurement-management/tasks/${props.task.id}/production-release-batches/${target.value.batch.id}/${target.value.resume?'resume':'cancel'}`,
  body:{operationId:crypto.randomUUID(),expectedVersion:Number(target.value.batch.version),reason:reason.value.trim()}};
 saving.value=true;error.value='';
 try{await apiPost(pending.value.url,pending.value.body);pending.value=null;target.value=null;reason.value='';await load();emit('reload');}
 catch(e){if(e.status&&e.status<500)pending.value=null;error.value=pending.value?'操作结果尚未确认，请重试核对原请求。':e.message;}
 finally{saving.value=false;}
}
watch([()=>props.task.id,enabled,()=>props.state?.context?.userId],load,{immediate:true});
onBeforeUnmount(()=>{generation++;controller?.abort();if(pageBusy&&blocked.value)pageBusy.value=false;});
</script>
<template>
 <section v-if="enabled&&(batches.length||error||loading)" class="pm-info-section" aria-label="历史生产下达批次">
  <h4>历史生产下达批次</h4>
  <p v-if="loading" class="pm-muted" role="status">正在读取历史批次…</p>
  <p v-if="error&&!target" role="alert">{{error}} <button type="button" class="pm-link" @click="load">重试读取历史批次</button></p>
  <div v-for="batch in batches" :key="batch.id" class="pm-info-section">
   <p>批次数量 {{ formatDecimal(batch.quantity) }} · {{labels[batch.status]||batch.status}}</p>
   <p v-if="batch.deliveryStopped" class="pm-muted">自动下发已移除，此批次不再自动投递。</p>
   <p v-if="batch.error||batch.cancellation?.error" role="alert">{{batch.cancellation?.error||batch.error}}</p>
   <ProcurementDisabledHint v-if="batch.status==='accepted'&&writable" :disabled="busy||saving" reason="正在办理操作，请稍候。"><button type="button" class="pm-link" :disabled="busy||saving" @click="open(batch)">申请撤销未开工批次</button></ProcurementDisabledHint>
   <ProcurementDisabledHint v-if="batch.status==='cancelling'&&['freeze','warehouse'].includes(batch.cancellation?.phase)&&writable" :disabled="busy||saving" reason="正在办理操作，请稍候。"><button type="button" class="pm-link" :disabled="busy||saving" @click="open(batch,true)">撤回撤销并恢复执行</button></ProcurementDisabledHint>
  </div>
 </section>
 <BusinessDialog v-if="target" open :title="target.resume?'恢复历史批次执行':'撤销历史批次'" :busy="saving||Boolean(pending)" :suspended="suspended" @close="close">
  <form class="pm-dialog-form" @submit.prevent="submit">
   <div class="pm-dialog-body"><FormField :label="target.resume?'恢复执行原因':'撤销原因'" required><ProcurementDisabledHint :disabled="blocked" reason="操作结果尚未确认，请先核对原请求。"><textarea v-model="reason" :aria-label="target.resume?'恢复执行原因':'撤销原因'" :disabled="blocked" maxlength="2000"/></ProcurementDisabledHint></FormField></div>
   <p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p>
   <footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="blocked" reason="操作结果尚未确认，请先核对原请求。"><button type="button" class="pm-button" :disabled="blocked" @click="close">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="saving||!writable||!reason.trim()" :reason="saving?'正在提交，请稍候。':!writable?'当前身份无权办理。':'请先填写原因。'"><button type="submit" class="pm-button pm-primary" :disabled="saving||!writable||!reason.trim()">{{saving?'正在提交…':pending?'核对原请求':'确认'}}</button></ProcurementDisabledHint></footer>
  </form>
 </BusinessDialog>
</template>
