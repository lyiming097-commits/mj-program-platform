<script setup>
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import {computed,reactive,ref,watch} from 'vue';
import WarehouseDialog from '@/components/common/WarehouseDialog.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import BatchResult from './BatchResult.vue';
import {useDraftTransition} from '@/composables/useDraftTransition.js';
import {useBatchSubmission} from '@/composables/useBatchSubmission.js';
import {useWarehouseStore} from '@/data/warehouseStore.js';
import {currentOperatorName} from '@/data/currentOperator.js';
import {BATCH_STAGES,batchType} from '@/data/batchInbound.js';
import {recordBatchDraft,recordBatchErrors} from '@/data/batchInboundRecords.js';
const props=defineProps({records:{type:Array,required:true},stage:{type:String,required:true},type:{type:String,required:true},suspended:Boolean});
const emit=defineEmits(['close','saved','dirty-change','busy-change','open-record']);
const {state,actions}=useWarehouseStore();
const records=JSON.parse(JSON.stringify(props.records));
const groups=reactive(recordBatchDraft(records,props.stage));
const snapshot=ref(JSON.stringify(groups)),confirmOpen=ref(false),attempted=ref(false),created=ref([]);
const {busy,uncertain,committed,leaveBlocked,error,submit:run}=useBatchSubmission();
const dirty=computed(()=>uncertain.value||(!committed.value&&JSON.stringify(groups)!==snapshot.value));
const transition=useDraftTransition({dirty,busy:leaveBlocked,confirmOpen});
const label=BATCH_STAGES.find(row=>row.value===props.stage)?.label;
const errors=computed(()=>attempted.value?recordBatchErrors(state,props.type,props.stage,records,groups):[]);
const invalid=(group,line,field)=>errors.value.some(row=>row.id===group.id&&row.lineId===line?.id&&row.field===field);
const record=group=>records.find(row=>row.id===group.id);
watch(dirty,value=>emit('dirty-change',value));
watch(leaveBlocked,value=>emit('busy-change',value),{flush:'sync'});
function closeNow(){emit('dirty-change',false);emit('close');}
function close(){if(uncertain.value)error.value='请求结果尚未确认，请原样重试核对后再关闭';transition.request(closeNow);}
async function submit(confirmation={}){
  attempted.value=true;
  const result=await run(()=>{
    if(recordBatchErrors(state,props.type,props.stage,records,groups).length)throw new Error('请修正以下单据或明细');
    return {...confirmation,key:crypto.randomUUID(),inboundType:batchType(props.type).type,receipts:groups.map(group=>({
      id:group.id,version:group.version,key:crypto.randomUUID(),
      ...(props.stage==='verify-arrival'?{note:group.note,lines:group.lines.map(line=>({id:line.id,actualQuantity:line.actualQuantity,batchNo:line.batchNo}))}:{}),
      ...(props.stage==='putaway'?{assigneeName:group.assigneeName,lines:group.lines.map(line=>({id:line.id,locationId:line.locationId}))}:{}),
    }))};
  },payload=>actions.processInboundBatch({stage:props.stage,...payload}));
  if(!result?.ok)return;
  created.value=result.records||[];emit('dirty-change',false);emit('saved',result);
}
defineExpose({discardPendingChanges:()=>{if(leaveBlocked.value)return;transition.cancel();closeNow();}});
</script>
<template>
  <WarehouseDialog :requirements-readonly="committed" :validation-message="uncertain || committed ? '' : recordBatchErrors(state,type,stage,records,groups)[0]?.message || ''" :open="true" :title="`批量${label}`" :subtitle="`${batchType(type).label} · ${records.length} 张单据 · 整批提交`" :busy="busy" :suspended="suspended||confirmOpen" :confirm-disabled="committed||state.meta.companyId==='all'" :confirm-disabled-reason="state.meta.companyId === 'all' ? '全部公司仅供查看，请先选择具体公司' : (committed ? '本次操作已成功，请勿重复提交；数据未刷新时请重新加载' : ('请完成必填信息并选择可办理明细'))" :confirm-text="`提交本批${label}`" :confirmation="{ title: '确认提交本批处理吗？', message: '确认后将整批处理当前选择的单据，任一明细失败时整批回滚。', confirmText: '确认提交本批' }" wide movement @close="close" @confirm="submit">
    <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    <ul v-if="errors.length&&!committed" class="wm-form-error" role="alert"><li v-for="(row,index) in errors" :key="index">{{ row.message }}</li></ul>
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定；再次提交将使用同一令牌核对结果。</p>
    <BatchResult v-if="committed" :records="created" :posted="stage==='post'" :next="stage==='verify-arrival'?'上架分配':stage==='putaway'?'确认入库':''" @open-record="$emit('open-record',{kind:'inbound',record:$event})" />
    <WarehouseDisabledHint v-else :disabled="busy||uncertain" :reason="(busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))" region><fieldset  class="wm-batch-fields" :disabled="busy||uncertain">
      <p>{{ stage==='post'?'确认后增加库存并生成流水，请逐单核对实际入库数量和位置。':'本步骤不增加库存。' }}</p>
      <section v-for="group in groups" :key="group.id" class="wm-movement-form-card">
        <header><h3>{{ group.number }} · {{ record(group).warehouse }}</h3></header>
        <div v-if="stage==='putaway'" class="wm-form-grid">
          <label><WarehouseFieldLabel required>上架人员</WarehouseFieldLabel><input aria-required="true" v-model="group.assigneeName" :placeholder="currentOperatorName()" :aria-label="`${group.number} 上架人员`" :aria-invalid="invalid(group,null,'assigneeName')" @input="group.confirmed=false" /></label>
          <label><span>本单批量库位</span><WarehouseEntitySelect v-model="group.bulkLocation" resource="master-data/locations" :filters="{warehouseId:record(group).warehouseId}" :label="`${group.number} 批量库位`" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" /></label>
          <WarehouseDisabledHint  :disabled="!group.bulkLocation" :reason="'请先选择要批量应用的库位'"><button type="button" class="wm-secondary-button" :disabled="!group.bulkLocation" @click="group.lines.forEach(row=>row.locationId=group.bulkLocation);group.confirmed=false">应用到本单全部入库明细</button></WarehouseDisabledHint>
        </div>
        <div class="wm-movement-flow-table"><table><thead><tr><th>物料 / 单位</th><th v-if="stage==='post'">库存单位成本</th><th>登记数量</th><th><WarehouseFieldLabel :required="stage==='verify-arrival'">{{ stage==='verify-arrival'?'实收数量':'本次可入库' }}</WarehouseFieldLabel></th><th><WarehouseFieldLabel :required="stage==='verify-arrival'&&group.lines.every(line=>!line.originalIssueLineId)">批次</WarehouseFieldLabel></th><th v-if="stage!=='verify-arrival'"><WarehouseFieldLabel :required="stage==='putaway'">库位</WarehouseFieldLabel></th></tr></thead><tbody>
          <tr v-for="line in group.lines" :key="line.id"><td>{{ line.code }} · {{ line.name }} / {{ line.unit||'未标注单位' }}</td><td v-if="stage==='post'"><WarehouseUnitCost :model-value="record(group).items.find(row=>row.id===line.id)?.unitCost" :line="{...line,documentNo:group.number}" readonly source="登记时确定的批次成本" /></td><td>{{ line.registeredQuantity }}</td>
            <td><input v-if="stage==='verify-arrival'" aria-required="true" v-model="line.actualQuantity" type="text" inputmode="decimal" :aria-label="`${group.number} ${line.code} 实收数量`" :aria-invalid="invalid(group,line,'actualQuantity')" @input="group.confirmed=false" /><span v-else>{{ line.quantity }}</span></td>
            <td><WarehouseFieldLabel v-if="stage==='verify-arrival'&&!line.originalIssueLineId&&group.lines.some(row=>row.originalIssueLineId)" required>批次</WarehouseFieldLabel><input v-if="stage==='verify-arrival'" :aria-required="!line.originalIssueLineId" v-model="line.batchNo" :readonly="Boolean(line.originalIssueLineId)" :aria-label="`${group.number} ${line.code} 批次`" :aria-invalid="invalid(group,line,'batchNo')" @input="group.confirmed=false" /><span v-else>{{ line.batchNo }}</span></td>
            <td v-if="stage==='putaway'"><WarehouseEntitySelect required v-model="line.locationId" resource="master-data/locations" :filters="{warehouseId:record(group).warehouseId}" :label="`${group.number} ${line.code} 库位`" :aria-invalid="invalid(group,line,'locationId')" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" @change="group.confirmed=false" /></td>
            <td v-else-if="stage==='post'">{{ record(group).items.find(row=>row.id===line.id)?.location||'—' }}</td>
          </tr></tbody></table></div>
        <label v-if="stage==='verify-arrival'" class="wm-form-field"><span>到货说明</span><textarea v-model="group.note" /></label>
        <label class="wm-batch-confirm"><input aria-required="true" v-model="group.confirmed" type="checkbox" :aria-label="`${group.number} 已逐单核对`" /><WarehouseFieldLabel required>已核对本单数量、批次和位置</WarehouseFieldLabel></label>
      </section>
    </fieldset></WarehouseDisabledHint>
    <template v-if="committed" #footer><button type="button" class="wm-primary-button" @click="close">返回入库列表</button></template>
  </WarehouseDialog>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
