<script setup>
defineProps({ ui: Object, compact: Boolean });
const description = '普通采购与委外分别成单，同物料保留独立行。';
</script>
<template>
  <label class="pm-order-mode" :class="{ 'is-compact': compact }">
    采购制单方式
    <select v-validation-field="{ key: 'purchaseOrderMode', value: ui.draft.purchaseOrderMode }" v-model="ui.draft.purchaseOrderMode" aria-label="采购制单方式" :aria-description="description" :title="compact ? description : undefined">
      <option value="separate">逐项建单</option>
      <option value="by_supplier">按供应商合单</option>
    </select>
    <span v-if="!compact">{{ description }}</span>
  </label>
</template>
<style scoped>.pm-order-mode{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;padding:8px 0}.pm-order-mode select{padding:5px;border:1px solid #cbd5e1;border-radius:4px}.pm-order-mode span{color:#64748b}</style>
