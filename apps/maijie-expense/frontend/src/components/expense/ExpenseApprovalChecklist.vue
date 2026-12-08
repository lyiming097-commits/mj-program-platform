<script setup>
import { CheckCheck } from "@lucide/vue";

defineProps({
  items: { type: Array, required: true },
  checkedCount: { type: Number, required: true },
  embedded: { type: Boolean, default: false },
});
const emit = defineEmits(["check", "toggle-all"]);
</script>

<template>
  <div class="expense-approval-check-content p-4">
    <div class="expense-approval-check-tools flex items-center justify-end gap-3">
      <p v-if="embedded" class="text-xs text-slate-500">已核对 {{ checkedCount }} / {{ items.length }}</p>
      <button type="button" class="expense-button-secondary h-8 min-h-8 px-3 text-xs" @click="emit('toggle-all')"><CheckCheck class="h-4 w-4" aria-hidden="true" />全部核对</button>
    </div>
    <p class="expense-approval-check-hint mt-3 rounded-md border border-blue-100 bg-blue-50 px-3 py-2 text-xs text-blue-700">请根据原始凭证逐项确认，系统校验不能代替审批判断。</p>
    <div class="expense-approval-check-list mt-2 divide-y divide-slate-100">
      <label v-for="item in items" :key="item.id" class="expense-approval-check-item flex cursor-pointer items-start gap-3 py-3">
        <input :checked="item.checked" class="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600" type="checkbox" @change="emit('check', item.id, $event.target.checked)" />
        <span class="min-w-0 flex-1"><strong class="block text-sm text-slate-800">{{ item.label }}</strong><small class="mt-0.5 block text-xs text-slate-400">{{ item.note }}</small></span>
        <em class="text-xs not-italic" :class="item.checked ? 'text-emerald-600' : 'text-amber-600'">{{ item.checked ? "已核对" : "待核对" }}</em>
      </label>
    </div>
  </div>
</template>

<style scoped>
@media (min-width: 768px) {
  .expense-approval-check-content {
    --check-item-min-width: 220px;
    --check-column-gap: 16px;
    --check-row-gap: 10px;
    --check-control-size: 16px;
    --check-item-gap: 8px;
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: var(--check-row-gap) var(--check-column-gap);
    padding-block: 12px;
  }
  .expense-approval-check-tools { grid-column: 2; grid-row: 1; align-self: center; }
  .expense-approval-check-hint { grid-column: 1; grid-row: 1; align-self: center; margin: 0; padding-block: 6px; }
  .expense-approval-check-list {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, var(--check-item-min-width)), 1fr));
    gap: var(--check-row-gap) var(--check-column-gap);
    margin: 0;
  }
  .expense-approval-check-item {
    display: grid;
    grid-template-columns: var(--check-control-size) minmax(0, 1fr) auto;
    gap: var(--check-item-gap);
    min-width: 0;
    padding-block: 6px;
    border: 0;
  }
  .expense-approval-check-item input { margin-top: 2px; }
  .expense-approval-check-item strong { font-size: 13px; }
  .expense-approval-check-item small { overflow-wrap: anywhere; }
  .expense-approval-check-item em { white-space: nowrap; line-height: 20px; }
}
</style>
