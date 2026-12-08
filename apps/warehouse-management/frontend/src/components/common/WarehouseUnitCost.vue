<script setup>
import { computed } from 'vue';
import WarehouseDisabledHint from './WarehouseDisabledHint.vue';
import WarehouseFieldLabel from './WarehouseFieldLabel.vue';
import { costError, costText } from '@/data/inventoryCosts.js';
const props = defineProps({modelValue: [String, Number], line: {type:Object, default:()=>({})}, disabled:Boolean, readonly:Boolean, source: {type:String, default:''}});
const emit = defineEmits(['update:modelValue']);
const error = computed(()=>props.readonly ? '' : costError(props.modelValue));
const details = computed(()=>JSON.stringify({...props.line, unitCost:props.modelValue, selected:!props.disabled && props.line.selected !== false}));
</script>
<template>
  <label class="wm-unit-cost" :data-inventory-cost="details">
    <WarehouseFieldLabel :required="!readonly && !disabled">库存单位成本</WarehouseFieldLabel>
    <output v-if="readonly">{{ costText(modelValue) }}</output>
    <WarehouseDisabledHint v-else :disabled="disabled" reason="请先勾选本行明细"><input :value="modelValue" type="text" inputmode="decimal" :disabled="disabled" :required="!disabled" pattern="[0-9]+(\.[0-9]{1,6}0*)?" :aria-invalid="!disabled && Boolean(error)" :aria-label="`${line.code || line.materialCode || ''} 库存单位成本`.trim()" @input="emit('update:modelValue', $event.target.value)" /></WarehouseDisabledHint>
    <small v-if="source || (!error && Number(modelValue) === 0)">{{ source }}<template v-if="!error && Number(modelValue) === 0">{{ source ? ' · ' : '' }}零成本需确认</template></small>
    <small v-if="!disabled && error && String(modelValue ?? '').trim() !== ''" role="status">{{ error }}</small>
  </label>
</template>
<style scoped>
.wm-unit-cost { display:grid; min-width:100px; gap:7px; font-size:12px; }
.wm-unit-cost small { color:var(--mj-muted); font-size:11px; }
.wm-unit-cost input { min-width:0; width:100%; }
</style>
