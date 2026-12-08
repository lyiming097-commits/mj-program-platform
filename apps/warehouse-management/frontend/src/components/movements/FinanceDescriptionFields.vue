<script setup>
import { editableDescriptionFields } from '@/data/finance/descriptions.js';
import { computed } from 'vue';
const props = defineProps({ draft: {type:Object, required:true}, profile:{type:String,required:true}, line:Boolean, label:{type:String,default:''}, exclude:{type:Array,default:()=>[]} });
const fields = computed(() => editableDescriptionFields(props.profile, props.line, props.exclude));
const hasSnapshotAmounts = computed(() => props.line && fields.value.some(field => ['auxiliaryUnit','conversionRate','auxiliaryQuantity','plannedUnitPrice','plannedAmount'].includes(field.key)));
const precision = key => key === 'plannedAmount' ? '0.01' : key === 'plannedUnitPrice' ? '0.0001' : '0.000001';
</script>
<template>
  <details v-if="fields.length" class="wm-finance-description">
    <summary>{{ label || (line ? '明细业务字段' : '业务描述与经办信息') }}</summary>
    <p v-if="hasSnapshotAmounts">辅助计量和计划价格按填写值保存，不换算基本数量，不参与库存成本计算。</p>
    <div class="wm-form-grid">
      <label v-for="field in fields" :key="field.key"><span>{{ field.label }}</span>
        <textarea v-if="field.key === 'lineNote'" v-model="draft[field.key]" :aria-label="field.label" />
        <input v-else v-model="draft[field.key]" :type="field.type === 'decimal' ? 'number' : 'text'" :step="field.type === 'decimal' ? precision(field.key) : undefined" :min="field.type === 'decimal' ? 0 : undefined" :aria-label="field.label" />
      </label>
    </div>
  </details>
</template>
<style scoped>
.wm-finance-description{border:1px solid var(--mj-border);border-radius:7px;padding:7px;margin-top:7px;min-width:0}.wm-finance-description summary{cursor:pointer;font-size:13px;color:var(--mj-body)}.wm-finance-description p{font-size:12px;color:var(--mj-muted);margin:7px 0}.wm-finance-description .wm-form-grid{margin-top:7px;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:7px}
</style>
