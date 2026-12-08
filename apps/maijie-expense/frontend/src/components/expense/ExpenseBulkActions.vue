<script setup>
import { EXPENSE_BULK_FIELDS } from '@/utils/expenseBulkEdit';
defineProps({ active: Boolean, count: Number, hiddenCount: Number, disabled: Boolean, blockedFields: { type: Array, default: () => [] } });
defineEmits(['toggle', 'edit', 'delete']);
</script>
<template>
  <div class="inline-flex flex-wrap items-center gap-2" role="group" aria-label="费用明细批量操作" @click.stop @keydown.stop>
    <button type="button" class="expense-button-secondary" :aria-pressed="active" :disabled="disabled" @click="$emit('toggle')">{{ active ? '结束批量操作' : '批量操作' }}</button>
    <template v-if="active">
      <span class="text-xs text-slate-600" role="status">已选 {{ count }} 条<span v-if="hiddenCount">（含其他页或筛选外 {{ hiddenCount }} 条）</span></span>
      <button v-for="field in EXPENSE_BULK_FIELDS" :key="field.key" type="button" class="expense-button-secondary" :disabled="disabled || !count || blockedFields.includes(field.key)" @click="$emit('edit', field.key)">设置{{ field.label }}</button>
      <button type="button" class="expense-button-warning" :disabled="disabled || !count" @click="$emit('delete')">删除</button>
    </template>
  </div>
</template>
