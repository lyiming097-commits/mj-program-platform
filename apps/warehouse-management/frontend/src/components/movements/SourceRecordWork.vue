<script setup>
import {zeroCostDescriptor,zeroCostLines,recordCostLines,confirmationSnapshot} from '@/data/inventoryCosts.js';
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import {computed,ref} from 'vue';
import {useWarehouseStore} from '@/data/warehouseStore.js';
import {movementNextAction} from '@/data/movementSelectors.js';
import {transferNextAction} from '@/data/operationFlow.js';
import {useWarehouseConfirm} from '@/composables/useWarehouseConfirm.js';
import MovementRecordTable from './MovementRecordTable.vue';
const props=defineProps({source:Object,kind:String,fields:Array,readOnly:Boolean});
const emit=defineEmits(['saved','open-record','advance','busy-change']);
const {state,actions,queries}=useWarehouseStore();
const confirmation=useWarehouseConfirm();
const busy=ref(false),error=ref('');
const record=computed(()=>props.source.sourceType==='transfer'?state.transfers.find(row=>row.id===props.source.id):state[props.kind].find(row=>row.id===props.source.id));
const next=computed(()=>props.source.sourceType==='transfer'?transferNextAction(record.value):movementNextAction(props.kind,record.value));
async function advance(){
  if(busy.value||props.readOnly)return;
  if(props.source.sourceType!=='transfer'){emit('advance',record.value);return;}
  busy.value=true;emit('busy-change',true);
  try{await queries.ensureRecord('transfer',props.source.id);}
  catch(cause){error.value=cause.message;return;}
  finally{busy.value=false;emit('busy-change',false);}
  const costs=next.value?.action==='receive'?recordCostLines(record.value,'transfer'):[];
  const confirmedSnapshot=confirmationSnapshot(state.meta.companyId,costs);
  if(!(await confirmation.request(zeroCostDescriptor({title:'确认推进调拨状态吗？',message:'确认后将推进当前调拨单；发出和接收阶段会分别影响库存。',tone:'danger',confirmText:'确认推进',summary:[{label:'单据',value:record.value.number||record.value.id},{label:'当前状态',value:record.value.status||'未提供'}]},costs))))return;
  if(confirmedSnapshot!==confirmationSnapshot(state.meta.companyId,costs.length?recordCostLines(record.value,'transfer'):costs)){
    error.value='公司、调拨或成本明细已变化，请重新核对确认';confirmation.release();return;
  }
  busy.value=true;emit('busy-change',true);
  try{const result=await actions.advanceTransfer(record.value.id,{zeroCostConfirmed:zeroCostLines(costs).length>0});error.value=result.ok&&!result.refreshRequired?'':result.message;emit('saved',result);}
  finally{busy.value=false;emit('busy-change',false);confirmation.release();}
}
</script>
<template>
  <section v-if="record" class="wm-movement-flow-panel"><header><h3>{{ record.number }} · {{ record.status }}</h3></header><p v-if="error" role="alert" class="wm-form-error">{{ error }}</p><p v-if="source.sourceType==='transfer'" class="wm-detail-note">{{ record.fromCompanyName||record.companyName }} / {{ record.from }} → {{ record.toCompanyName||record.companyName }} / {{ record.to }}。调出方办理审核、备货和发出，调入方办理到达和接收。确认发出扣减调出库存，确认接收增加调入库存。</p><MovementRecordTable :records="[record]" :fields="fields" :kind="source.sourceType==='transfer'?'transfer':kind" :read-only="readOnly" @open="emit('open-record',{kind:source.sourceType==='transfer'?'transfer':kind,record})" @advance="advance" /><WarehouseDisabledHint v-if="next" :disabled="readOnly||busy" :reason="(readOnly ? ('全部公司仅供查看，请先选择具体公司') : ('正在处理当前操作，请稍候'))"><button type="button" class="wm-primary-button" :disabled="readOnly||busy" @click="advance">{{ next.label }}</button></WarehouseDisabledHint><p v-else class="wm-detail-note">{{ record.disabledReason||'当前单据已完成办理。' }}</p></section>
</template>
