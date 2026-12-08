<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue';
import UnsavedChangesDialog from '../UnsavedChangesDialog.vue';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import {commandId,createWorkshopGateway} from '../../data/workshop-gateway.js';
const props=defineProps({sheet:Object,kind:{type:String,default:'production'},canEdit:Boolean,suspended:Boolean});
const emit=defineEmits(['update','busy-change','dirty-change','covered-change']);const busy=ref(false),error=ref(''),withdrawing=ref(null),reason=ref('');
const confirmLeave=ref(false);
const groups=computed(()=>[{history:false,rows:(props.sheet.dispatches||[]).filter(row=>row.status!=='withdrawn')},{history:true,rows:(props.sheet.dispatches||[]).filter(row=>row.status==='withdrawn')}].filter(group=>group.rows.length));
watch(()=>Boolean(withdrawing.value)||confirmLeave.value,value=>emit('covered-change',value),{flush:'sync'});
const dirty=computed(()=>!!withdrawing.value&&!!reason.value.trim());
watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});
function close(){if(busy.value)return;if(dirty.value)confirmLeave.value=true;else withdrawing.value=null;}
const gateway=createWorkshopGateway();let timer,generation=0;
const labels={pending:'排队投递',received:'已接收',withdrawing:'撤回核验中',withdrawn:'已撤回'};
async function load(){const current=++generation;try{const next=(await gateway.read(`production-task-sheets/${props.kind}/${props.sheet.id}/dispatches`)).item;if(current===generation){error.value='';emit('update',next);}}catch(e){if(current===generation)error.value=e.message;}}
async function command(row,action){if(busy.value)return;busy.value=true;error.value='';emit('busy-change',true);try{
 await gateway.send(`production-task-sheets/${props.kind}/${props.sheet.id}/${action}`,{operationId:commandId(),expectedVersion:row.version,dispatchId:row.id,...(action==='withdraw'?{reason:reason.value}:{})});withdrawing.value=null;reason.value='';await load();
 }catch(e){error.value=e.message;}finally{busy.value=false;emit('busy-change',false);}}
onMounted(()=>{timer=setInterval(()=>{if(!props.suspended&&!busy.value&&props.sheet.dispatches?.some(row=>['pending','withdrawing'].includes(row.status)))void load();},5000);});
onBeforeUnmount(()=>{generation++;clearInterval(timer);emit('busy-change',false);emit('dirty-change',false);emit('covered-change',false);});
</script>
<template>
 <section v-if="sheet.dispatches?.length" class="pm-info-section ws-dispatch-state" aria-label="生产下发状态"><h3>下发记录</h3>
  <div class="ws-dispatch-groups">
   <component :is="group.history?'details':'div'" v-for="group in groups" :key="String(group.history)" :class="{'ws-dispatch-history':group.history}">
    <summary v-if="group.history">已撤回记录（{{group.rows.length}} 次）</summary>
    <ul class="ws-dispatch-list"><li v-for="row in group.rows" :key="row.id" class="ws-dispatch-row">
     <span>{{row.lineIds.length}} 项 · {{labels[row.status]||row.status}}<small v-if="row.receivedAt"> · 接收时间 {{new Date(row.receivedAt).toLocaleString()}}</small></span>
     <a v-if="row.remoteSheetId&&row.status==='received'" class="pm-link" :href="`/production-scheduling/workshop-scheduling/?apsView=tasks&apsSheetKind=${kind}&apsSheet=${row.remoteSheetId}`" target="_blank" rel="noopener">生产端查看</a>
     <ProcurementDisabledHint v-if="canEdit&&row.status==='pending'" :disabled="busy" reason="正在提交或核对下发状态，请稍候。"><button type="button" class="pm-link" :disabled="busy" @click="command(row,'retry')">重试投递</button></ProcurementDisabledHint>
     <ProcurementDisabledHint v-if="canEdit&&['pending','received'].includes(row.status)" :disabled="busy" reason="正在提交或核对下发状态，请稍候。"><button type="button" class="pm-link" :disabled="busy" @click="withdrawing=row;reason=''">撤回</button></ProcurementDisabledHint>
     <p v-if="row.error||row.withdrawal?.error" role="status" class="pm-inline-warning">{{row.withdrawal?.error||row.error}}</p>
    </li></ul>
   </component>
  </div><p v-if="error" role="alert" class="pm-inline-warning">{{error}}</p>
 </section>
 <BusinessDialog v-if="withdrawing" open title="撤回生产下发" :busy="busy" :suspended="suspended||confirmLeave" @close="close"><form @submit.prevent="command(withdrawing,'withdraw')"><div class="pm-dialog-body"><p>生产端冻结执行并核验仓储无实领后释放额度；已有报工、交接或入库时拒绝直接撤回。</p><label class="pm-field">撤回原因<ProcurementDisabledHint :disabled="busy" :reason="'正在提交或核对下发状态，请稍候。'"><textarea v-model="reason" required maxlength="2000" :disabled="busy"/></ProcurementDisabledHint></label><p v-if="error" role="alert">{{error}}</p></div><footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" :reason="'正在提交或核对下发状态，请稍候。'"><button class="pm-button" type="button" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" :reason="'正在提交或核对下发状态，请稍候。'"><button class="pm-button pm-primary" type="submit" :disabled="busy">提交撤回</button></ProcurementDisabledHint></footer></form></BusinessDialog>
 <UnsavedChangesDialog :open="confirmLeave" @cancel="confirmLeave=false" @confirm="confirmLeave=false;withdrawing=null;reason=''"/>
</template>
