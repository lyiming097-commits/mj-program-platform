<script setup>
import FormField from "./FormField.vue";
import { formatStockQuantity } from '../../domain/stock-quantity.js';
defineProps({
  form: Object,
  task: Object,
  purchase: Object,
  draft: Object,
  errors: Object,
});
</script>
<template>
  <template v-if="form.kind === 'stockSettings'"
    ><p>{{ draft.code }} · {{ draft.name }}</p>
    <div class="pm-form-grid">
      <FormField label="安全库存（仓储）"><span>{{ formatStockQuantity(draft.warehouseExact?.safety ?? draft.safety, '未读取') }} {{ draft.unit }}</span><small class="pm-muted">由仓储物料档案维护，采购只读。</small></FormField>
      <FormField
        v-for="[key, label] in [
          ['target', '目标库存'],
          ['cycle', '补货周期（天）'],
          ['daily', '日均耗用'],
        ]"
        :key="key"
        :label="label"
        :error="errors[key]"
        required
        v-slot="a"
        ><input v-validation-field="{ key: key, value: draft[key] }"
          v-model="draft[key]"
          type="number"
          min="0"
          :step="key === 'cycle' ? '1' : '0.000001'"
          :aria-invalid="a.invalid"
          :aria-describedby="a.describedby"
      /></FormField>
      <FormField label="默认供应方式" :error="errors.supply"><select v-validation-field="{ key: 'supply', value: draft.supply }" v-model="draft.supply"><option value="buy">外购</option><option value="make">自制生产</option></select></FormField></div
  ></template>
  <FormField
    v-else-if="form.kind === 'cancelStock'"
    label="撤销原因"
    :error="errors.note"
    required
    v-slot="a"
  >
    <textarea v-validation-field="{ key: 'note', value: draft.note }"
      v-model="draft.note"
      rows="4"
      :aria-invalid="a.invalid"
      :aria-describedby="a.describedby"
    ></textarea>
  </FormField>
</template>
