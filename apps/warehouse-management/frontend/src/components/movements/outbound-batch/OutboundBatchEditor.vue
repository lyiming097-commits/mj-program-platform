<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import {computed,reactive} from 'vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import WarehouseDatePicker from '@/components/common/WarehouseDatePicker.vue';
import OutboundBatchLines from './OutboundBatchLines.vue';
import {useWarehouseStore} from '@/data/warehouseStore.js';
import {newBatchGroup} from '@/data/batchOutbound/drafts.js';
import {manualBatchCreation} from '@/data/batchOutbound/catalog.js';
import {describeQuantities} from '@/utils/quantities.js';
import FinanceDescriptionFields from '../FinanceDescriptionFields.vue';
import FinanceSnapshotDetails from '../FinanceSnapshotDetails.vue';
import BatchTransferFields from './BatchTransferFields.vue';
const props=defineProps({groups:{type:Array,required:true},type:String,stage:String,errors:{type:Array,default:()=>[]}});
const emit=defineEmits(['guard-change']);
const {state}=useWarehouseStore();
const manual=computed(()=>manualBatchCreation(props.type,props.stage));
const feeding=computed(()=>props.type==='production'&&['create','save'].includes(props.stage));
const bulk=reactive({receiverName:'',ownerName:'',date:''});
const canBulk=computed(()=>manual.value||feeding.value||props.type==='production'&&props.stage==='post');
const summary=computed(()=>{
  try{return describeQuantities(props.groups.flatMap(group=>group.lines),line=>props.type==='production'?(props.stage==='post'?line.actualQuantity:line.preparedQuantity):line.quantity);}
  catch{return '存在待修正数量';}
});
function bulkApply() {for(const group of props.groups){for(const [key,value] of Object.entries(bulk))if(value&&(key!=='receiverName'||props.type!=='transfer'))group[key]=value;group.confirmed=false;}}
function changeWarehouse(group,target=false) {
  for(const line of group.lines) {if(target)line.toLocationId='';else {line.balanceId='';line.locationId='';line.batchNo='';}}
  group.confirmed=false;
}
function addGroup() {props.groups.push(newBatchGroup(props.type,state,Math.max(0,...props.groups.map(group=>group.ordinal||0))+1));}
</script>
<template>
  <div class="wm-outbound-batch-editor">
    <p role="status">{{ groups.length }} 张单据 · {{ groups.reduce((sum,group)=>sum+group.lines.length,0) }} 行明细 · 本次填写数量 {{ summary }}</p>
    <details v-if="canBulk" class="wm-outbound-batch-bulk">
      <summary>批量预填（可选）</summary>
      <div class="wm-outbound-batch-bulk-fields">
        <label v-if="type!=='transfer'"><span>批量领料／领用人</span><input v-model="bulk.receiverName" aria-label="批量领料人" /></label>
        <label v-if="stage!=='post'"><span>批量经办人</span><input v-model="bulk.ownerName" aria-label="批量经办人" /></label>
        <label v-if="stage!=='post'"><span>批量日期</span><WarehouseDatePicker v-model="bulk.date" aria-label="批量办理日期" /></label>
        <button type="button" class="wm-secondary-button" @click="bulkApply">应用已填写项到本批</button>
      </div>
    </details>
    <section v-for="(group,index) in groups" :key="group.clientKey" class="wm-movement-form-card wm-outbound-batch-group">
      <div class="wm-outbound-batch-group-heading"><h3>{{ group.number }}</h3>
        <WarehouseDisabledHint v-if="manual" :disabled="groups.length<=1" reason="至少保留一个单据组"><button type="button" class="wm-link-button" :disabled="groups.length<=1" @click="groups.splice(index,1)">删除单据组</button></WarehouseDisabledHint>
      </div>
      <div v-if="manual||feeding" class="wm-form-grid">
        <label v-if="type!=='transfer'"><WarehouseFieldLabel required>出库仓库</WarehouseFieldLabel><WarehouseEntitySelect required v-model="group.warehouseId" resource="master-data/warehouses" :label="`${group.number} 出库仓库`" :display="row=>row.name" :unavailable="row=>row.status!=='在用'" @change="changeWarehouse(group)" /></label>
        <BatchTransferFields v-else :group="group" @guard-change="emit('guard-change',$event)" />
        <label><span>业务日期</span><WarehouseDatePicker v-model="group.date" :aria-label="`${group.number} 业务日期`" @update:model-value="group.confirmed=false" /></label>
        <label><span>经办人</span><input v-model="group.ownerName" :aria-label="`${group.number} 经办人`" @input="group.confirmed=false" /></label>
        <label v-if="type==='other'"><span>去向</span><input v-model="group.targetName" :aria-label="`${group.number} 去向`" @input="group.confirmed=false" /></label>
      </div>
      <label v-if="feeding||type==='other'&&stage==='create'||type==='production'&&stage==='post'" class="wm-form-field"><WarehouseFieldLabel :required="type==='production'&&stage==='post'">领料／领用人</WarehouseFieldLabel><input :aria-required="type==='production'&&stage==='post'" v-model="group.receiverName" :aria-label="`${group.number} 领料人`" :aria-invalid="errors.some(row=>row.clientKey===group.clientKey&&row.field==='receiverName')" @input="group.confirmed=false" /></label>
      <label v-if="manual" class="wm-form-field"><span>来源单据</span><input v-model="group.sourceDisplay" :aria-label="`${group.number} 来源单据`" @input="group.confirmed=false" /></label>
      <OutboundBatchLines :group="group" :type="type" :stage="stage" :errors="errors" />
      <FinanceDescriptionFields v-if="manual" :draft="group" :profile="type==='transfer'?'transfer':'other-outbound'" :exclude="type==='other'?['receiverName']:[]" label="更多单据业务字段" @input="group.confirmed=false" />
      <FinanceSnapshotDetails v-if="group.snapshot" :record="{...group.snapshot,sourceType:type}" kind="outbound" :actual="!(type==='production'&&stage==='create')" :displayed-header-keys="feeding||type==='other'&&stage==='create'||type==='production'&&stage==='post'?['receiverName']:[]" />
      <label v-if="manual||feeding" class="wm-form-field"><span>说明</span><textarea v-model="group.note" :aria-label="`${group.number} 说明`" @input="group.confirmed=false" /></label>
      <label class="wm-batch-confirm"><input aria-required="true" v-model="group.confirmed" type="checkbox" :aria-label="`第${index+1}单已核对`" /><WarehouseFieldLabel required>已核对本单数量、批次、位置和办理阶段</WarehouseFieldLabel></label>
    </section>
    <WarehouseDisabledHint v-if="manual" :disabled="groups.length>=200" reason="每批最多处理 200 张单据"><button type="button" class="wm-secondary-button" :disabled="groups.length>=200" @click="addGroup">添加单据组</button></WarehouseDisabledHint>
  </div>
</template>
