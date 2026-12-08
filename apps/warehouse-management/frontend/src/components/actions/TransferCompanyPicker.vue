<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import {ref, watch} from 'vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
const props=defineProps({modelValue:String,companies:Array,hasMappings:Boolean,disabled:Boolean,label:{type:String,default:'调入公司'}});
const emit=defineEmits(['change','guard-change']);
const pending=ref(''),confirmOpen=ref(false);
watch(confirmOpen,value=>emit('guard-change',value),{flush:'sync'});
function choose(value){
  if(props.disabled||!value||value===props.modelValue)return;
  if(props.hasMappings){pending.value=value;confirmOpen.value=true;}
  else emit('change',value);
}
function confirm(){const value=pending.value;pending.value='';confirmOpen.value=false;emit('change',value);}
</script>
<template>
  <label><WarehouseFieldLabel required>{{ label }}</WarehouseFieldLabel><WarehouseSearchSelect required :model-value="modelValue" :options="(companies||[]).map(row=>({value:row.id,label:row.name,disabled:row.status!=='启用',disabledReason:'公司已停用，不能办理调拨'}))" :aria-label="label" :clearable="false" :disabled="disabled" disabled-reason="正在提交，请稍候再切换调入公司" @change="choose" /></label>
  <UnsavedChangesDialog :open="confirmOpen" message="切换调入公司将清除目标仓库和库位选择，保留已选物料、来源库存与数量。是否继续？" @cancel="confirmOpen=false;pending=''" @confirm="confirm" />
</template>
