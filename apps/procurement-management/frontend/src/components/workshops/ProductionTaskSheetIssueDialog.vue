<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import {commandId,createWorkshopGateway,workshopLabels} from '../../data/workshop-gateway.js';
const props=defineProps({sheet:Object,lineIds:Array,groupName:String,kind:{type:String,default:'production'},suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['close','issued','dirty-change','busy-change']);
const busy=ref(false),error=ref('');const operationId=commandId(),gateway=createWorkshopGateway();
const lines=computed(()=>props.sheet.lines.filter(line=>!props.lineIds?.length||props.lineIds.includes(line.id)));
const products=computed(()=>[...new Set(lines.value.flatMap(line=>line.sourceProducts?.map(p=>p.name)||[line.specificationSnapshot?.name||line.itemName]))]);
watch(busy,value=>emit('busy-change',value),{flush:'sync'});
onBeforeUnmount(()=>{emit('dirty-change',false);emit('busy-change',false);});
defineExpose({discard(){}});
async function submit(){if(busy.value)return;busy.value=true;error.value='';try{
 const result=await gateway.send(`production-task-sheets/${props.kind}/${props.sheet.id}/dispatch`,{operationId,expectedVersion:props.sheet.version,lineIds:props.lineIds||[]});emit('issued',result);
 }catch(e){error.value=e.message||'下发失败，请刷新核对后重试。';}finally{busy.value=false;}}
</script>
<template>
 <BusinessDialog open title="下发生产任务单" :subtitle="`${sheet.number} · ${groupName||'本单待下发明细'}`" :busy="busy" :suspended="suspended" @close="emit('close')">
  <div class="pm-dialog-body"><dl class="pm-fields-grid"><div><dt>接收车间</dt><dd>{{workshopLabels[sheet.workshopCode||(kind==='assembly'?'assembly':'')]}}</dd></div><div><dt>所选产品</dt><dd>{{products.join('、')}}</dd></div><div><dt>下发明细</dt><dd>{{lines.length}} 项</dd></div></dl>
   <p class="pm-muted">下发后进入生产排程任务列表，由生产端配置工艺、用料并执行。本次只下发所选明细；首次下发将冻结整张任务单，修改前须撤回全部下发。</p>
   <p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p>
  </div><footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" :reason="busy ? '正在提交下发，请稍候。' : '本次没有待下发明细。'"><button class="pm-button" type="button" :disabled="busy" @click="emit('close')">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy||!lines.length" :reason="busy ? '正在提交下发，请稍候。' : '本次没有待下发明细。'"><button class="pm-button pm-primary" type="button" :disabled="busy||!lines.length" @click="submit">{{busy?'正在提交…':'确认下发'}}</button></ProcurementDisabledHint></footer>
 </BusinessDialog>
</template>
