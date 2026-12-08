<script setup>
import { computed } from "vue";
import { GripVertical } from "@lucide/vue";
import ExpenseSelect from "./ExpenseSelect.vue";

const props = defineProps({ index: Number, disabled: Boolean, canMoveUp: Boolean, canMoveDown: Boolean });
const emit = defineEmits(["move", "dragstart", "dragend"]);
const options = computed(() => [
  { value: -1, label: "上移一行", disabled: !props.canMoveUp },
  { value: 1, label: "下移一行", disabled: !props.canMoveDown },
]);
</script>

<template>
  <div class="expense-row-order" :draggable="!disabled" title="拖拽调整同一事项内的顺序，或点击选择上移、下移"
    @dragstart="emit('dragstart', $event)" @dragend="emit('dragend')" @click.stop @keydown.stop>
    <ExpenseSelect :model-value="null" :options="options" :disabled="disabled" variant="table" :min-menu-width="120" placeholder="拖拽排序或点击上移、下移"
      :aria-label="`调整第${index + 1}条费用的顺序`" @update:model-value="emit('move', $event)">
      <template #selected><GripVertical class="h-4 w-4" aria-hidden="true" /></template>
    </ExpenseSelect>
  </div>
</template>

<style scoped>
.expense-row-order { width: 20px; flex: 0 0 20px; }
.expense-row-order :deep(button) { padding: 0; justify-content: center; cursor: grab; color: #64748b; }
.expense-row-order :deep(button:disabled) { cursor: default; }
.expense-row-order :deep(button > svg) { display: none; }
</style>
