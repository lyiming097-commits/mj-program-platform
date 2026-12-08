<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { money } from '../../domain/constants.js';
const props=defineProps({modelValue:String,candidates:Array,disabled:Boolean,label:{type:String,default:'选择采购单位'},invalid:Boolean,suggested:String});
const emit=defineEmits(['update:modelValue','price']);
const options=computed(()=>(props.candidates||[]).map(row=>({value:row.supplier,label:row.supplier,description:row.price!==''&&row.price!=null?`该物料历史单价 ${money(row.price)}`:'该物料历史单价 暂无'})));
function change(value){emit('update:modelValue',value);const selected=props.candidates?.find(row=>row.supplier===value);if(selected&&selected.price!==''&&selected.price!=null)emit('price',selected.price);}
</script>
<template><ProcurementDisabledHint :disabled="disabled" reason="该明细已生成执行单据，供应商已锁定。"><PlatformSearchSelect v-validation-field="{ key: 'modelValue', value: modelValue }" :model-value="modelValue" :options="options" free-value :disabled="disabled" :invalid="invalid" :aria-label="label" :menu-z-index="180" :placeholder="suggested?`上次购买单位 ${suggested}，回车确认`:'选择历史采购单位或新增'" @update:model-value="change"/></ProcurementDisabledHint><small>可选择历史采购单位，也可直接输入新增单位。</small></template>
