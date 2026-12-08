<script setup>
import { computed, ref, onBeforeUnmount } from "vue";
import ExpenseSelect from "./ExpenseSelect.vue";
import ExpenseClassificationPicker from "./ExpenseClassificationPicker.vue";

const emit = defineEmits(['select-category', 'update:modelValue']);
const media = window.matchMedia('(min-width: 768px)');
const desktop = ref(media.matches);
const resize = () => { desktop.value = media.matches; };
media.addEventListener('change', resize);
onBeforeUnmount(() => media.removeEventListener('change', resize));
const subject = defineModel({ type: String, default: "" });
const props = defineProps({
  options: { type: Array, required: true },
  label: { type: String, required: true },
  category: { type: String, default: '' },
  disabled: Boolean,
  compact: Boolean,
  wrapLabel: Boolean,
  clearable: { type: Boolean, default: true },
});

const groups = computed(() => {
  const categories = new Map();
  for (const { category, value } of props.options) {
    if (!categories.has(category)) categories.set(category, []);
    categories.get(category).push(value);
  }
  return Array.from(categories, ([label, values]) => ({ label, values }));
});
</script>

<template>
  <ExpenseClassificationPicker v-if="desktop" :model-value="subject" :category="category" @update:model-value="emit('update:modelValue', $event)" mode="subject" :options="options" :aria-label="label"
    grouped-label="财务核算科目" placeholder="选择核算科目" :disabled="disabled" :variant="compact ? 'table' : 'field'"
    :wrap-label="wrapLabel || compact" :clear-label="clearable && subject ? '清除所选科目' : ''" @select-category="emit('select-category', $event)">
    <template #selected>{{ subject || '选择核算科目' }}</template>
  </ExpenseClassificationPicker>
  <ExpenseSelect v-else v-model="subject" :options="options" :groups="groups" :aria-label="label"
    grouped-label="财务核算科目" placeholder="选择核算科目" :disabled="disabled"
    :variant="compact ? 'table' : 'field'" :wrap-label="wrapLabel || compact"
    :min-menu-width="720" :max-menu-height="440" :clear-label="clearable && subject ? '清除所选科目' : ''">
    <template #selected>{{ subject || '选择核算科目' }}</template>
  </ExpenseSelect>
</template>
