<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import BusinessDialog from './BusinessDialog.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import TaskFlowProductionSheets from './TaskFlowProductionSheets.vue';
import '../../styles/production-handling.css';

const props = defineProps({ task:Object,state:Object,detail:Object,row:Object,
  routeSearch:String,writable:Boolean,sheetDisabledReason:String,requestLeave:Function,suspended:Boolean });
const emit = defineEmits(['close','navigate','issued','dispatch-change','dirty-change']);
const previousFocus=document.activeElement;
const content=ref(null),dirty=ref(false),busy=ref(false),covered=ref(false),documentInfo=ref(null);
const sheetReason=computed(()=>props.sheetDisabledReason||(props.row.batch&&!props.row.legacyScope&&!props.state.server?.access?.features?.productionSheetBatchHandling
  ?'批量生产办理需要配套后端，请等待版本发布。':'')||(!props.row.part.execution.productionLineIds?.length
  ?'生产明细关联缺失，无法确定任务单范围。':!props.row.sheetWorkshops.length?'当前物料没有可编制的有效车间明细。':''));
watch(()=>dirty.value||busy.value,value=>emit('dirty-change',value),{flush:'sync'});
onBeforeUnmount(()=>{emit('dirty-change',false);nextTick(()=>{if(previousFocus?.isConnected)previousFocus.focus();});});
function discard(){content.value?.discard();dirty.value=false;}
defineExpose({discard});
function guard(action,options={}){
  if(busy.value)return;
  if(props.requestLeave)props.requestLeave(action,{dirty:options.dirty??dirty.value,discard:options.discard||discard});
  else if(!(options.dirty??dirty.value))action();
}
function close(){if(!covered.value)guard(()=>emit('close'));}
function sheetNavigate(patch){emit('navigate',{...patch,productionPanel:'sheet'});}
function issued(result){emit('issued',result);}
</script>
<template>
  <BusinessDialog open title="生产办理" :subtitle="documentInfo?.number" wide panel-class="pm-production-handling" :busy="busy||covered" :suspended="suspended||covered" @close="close">
    <template #title-extra><span class="ws-task-sheet-status">{{documentInfo?.status||'生产任务单'}}</span></template>
    <div v-if="sheetReason" class="pm-dialog-body"><p class="pm-inline-warning" role="status">{{sheetReason}}</p></div>
    <TaskFlowProductionSheets v-else ref="content" embedded :task="task" :state="state" :detail="detail" :part="row.part"
      :initial-workshop="row.batch ? undefined : row.sheetWorkshops[0]" :batch="row.batch" :legacy-scope="row.legacyScope" :route-search="routeSearch" :writable="writable&&!row.externalDemand"
      :suspended="suspended" :request-leave="guard" @navigate="sheetNavigate" @close="close"
      @document-change="documentInfo=$event" @dirty-change="dirty=$event" @busy-change="busy=$event"
      @covered-change="covered=$event" @issued="issued" @dispatch-change="emit('dispatch-change',$event)"/>
    <footer v-if="sheetReason" class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy||covered" reason="正在办理生产操作，请稍候。"><button class="pm-button" type="button" :disabled="busy||covered" @click="close">关闭</button></ProcurementDisabledHint></footer>
  </BusinessDialog>
</template>
