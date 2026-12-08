<script setup>
defineProps({
  groups: { type: Array, required: true },
  departmentWidth: { type: Number, required: true },
});
</script>

<template>
  <td colspan="2" class="expense-department-allocation-cell"
    :style="{ '--expense-allocation-department-width': departmentWidth + 'px' }" @click.stop @keydown.stop>
    <div v-for="group in groups" :key="group.id" class="expense-allocation-row">
      <div class="expense-allocation-value">{{ group.name }}</div>
      <div class="expense-allocation-value">
        <div v-for="(bearer, index) in group.bearers" :key="index" class="expense-allocation-bearer" :title="bearer">{{ bearer }}</div>
        <span v-if="!group.bearers.length" class="text-slate-500">未选择</span>
      </div>
    </div>
    <div v-if="$slots.departments || $slots.bearers" class="expense-allocation-controls">
      <div class="expense-allocation-control"><slot name="departments" /></div>
      <div class="expense-allocation-control"><slot name="bearers" /></div>
    </div>
  </td>
</template>

<style scoped>
.expense-department-allocation-cell {
  position: relative;
  padding: 0 !important;
}
.expense-department-allocation-cell::before {
  content: "";
  position: absolute;
  inset-block: 0;
  inset-inline-start: calc(var(--expense-allocation-department-width) - 1px);
  border-inline-start: 1px solid #e5edf6;
  pointer-events: none;
}
.expense-allocation-row,
.expense-allocation-controls {
  display: grid;
  grid-template-columns: var(--expense-allocation-department-width) minmax(0, 1fr);
}
.expense-allocation-row + .expense-allocation-row {
  border-block-start: 1px solid #dbe4ef;
}
.expense-allocation-value {
  align-self: start;
  min-width: 0;
  padding: 5px 8px;
  overflow-wrap: anywhere;
}
.expense-allocation-controls {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.expense-allocation-control {
  position: relative;
}
.expense-allocation-control :deep(.expense-editable-value) {
  position: absolute;
  inset: 0;
  height: 100%;
  pointer-events: auto;
}
.expense-allocation-control :deep(.expense-editable-value:hover:enabled) {
  background: rgb(59 130 246 / 6%);
}
.expense-allocation-control :deep(.expense-editable-value:focus-visible) {
  outline-offset: -2px;
}
.expense-allocation-control :deep(small) {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
</style>
