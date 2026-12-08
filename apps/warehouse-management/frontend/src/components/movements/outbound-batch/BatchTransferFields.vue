<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import TransferCompanyPicker from '@/components/actions/TransferCompanyPicker.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import {useWarehouseStore} from '@/data/warehouseStore.js';
const props=defineProps({group:{type:Object,required:true}});
const emit=defineEmits(['guard-change']);
const {state}=useWarehouseStore();
function companyChanged(id) {
  Object.assign(props.group,{toCompanyId:id,toWarehouseId:'',toWarehouseRecord:null,confirmed:false});
  for(const line of props.group.lines)Object.assign(line,{toMaterialId:'',toMaterialRecord:null,toLocationId:'',toLocationRecord:null});
}
function sourceChanged() {
  for(const line of props.group.lines)Object.assign(line,{balanceId:'',locationId:'',batchNo:'',toMaterialId:'',toMaterialRecord:null});
  props.group.confirmed=false;
}
function targetSelected(row) {
  props.group.toWarehouseRecord=row;props.group.confirmed=false;
  for(const line of props.group.lines)Object.assign(line,{toLocationId:'',toLocationRecord:null});
}
</script>
<template>
  <label><span>调出公司</span><input :value="state.companies.find(row=>row.id===state.meta.companyId)?.name" readonly /></label>
  <TransferCompanyPicker :model-value="group.toCompanyId" :companies="state.companies" :has-mappings="Boolean(group.toWarehouseId||group.lines.some(row=>row.toMaterialId||row.toLocationId))" :label="`${group.number} 调入公司`" @change="companyChanged" @guard-change="emit('guard-change',$event)" />
  <label><WarehouseFieldLabel required>调出仓库</WarehouseFieldLabel><WarehouseEntitySelect required v-model="group.fromWarehouseId" resource="master-data/warehouses" :label="`${group.number} 调出仓库`" :display="row=>row.name" :unavailable="row=>row.status!=='在用'" @change="sourceChanged" /></label>
  <label><WarehouseFieldLabel required>调入仓库</WarehouseFieldLabel><WarehouseEntitySelect required v-model="group.toWarehouseId" :company-id="group.toCompanyId" resource="master-data/warehouses" :label="`${group.number} 调入仓库`" :display="row=>row.name" :unavailable="row=>row.status!=='在用'||row.id===group.fromWarehouseId" @selected="targetSelected" /></label>
</template>
