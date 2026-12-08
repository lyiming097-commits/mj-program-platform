<script setup>
import { computed, inject, ref } from 'vue';
import ExpenseSelect from './ExpenseSelect.vue';
import ExpenseCategoryLabel from './ExpenseCategoryLabel.vue';
import { expenseClassificationTree } from '@/utils/expenseClassification';
import { expenseCategoryNeedsSelection } from '@/utils/expenseCategories';
import { subjectOptionsFor, subjectDefaultsFor } from '@/utils/informationCatalogs';
defineOptions({ inheritAttrs: false });
const props = defineProps({ mode: { type: String, default: 'category' }, category: { type: String, default: '' }, options: { type: Array, default: () => [] } });
const model = defineModel({ default: '' });
const emit = defineEmits(['change', 'select-category', 'update:modelValue']);
const definitions = inject('expense-category-definitions', ref([]));
const directorySubjects = inject('expense-classification-subjects', computed(() => subjectOptionsFor()));
const defaults = inject('expense-classification-defaults', computed(() => subjectDefaultsFor(null, null, directorySubjects.value)));
const subjects = computed(() => props.mode === 'subject' ? props.options : directorySubjects.value);
const categories = computed(() => props.mode === 'category' ? props.options : definitions.value
  .filter(row => row.enabled !== false && !row.legacyOnly && !expenseCategoryNeedsSelection(row.name)).map(row => row.name));
const tree = computed(() => expenseClassificationTree(categories.value, subjects.value, defaults.value));
// Several expense types can share a subject. Highlight the actual expense type.
const selected = computed(() => JSON.stringify(['category', props.mode === 'subject' ? props.category : model.value]));
function choose(key) {
  if (!key) { emit('update:modelValue', ''); emit('change', ''); return; }
  const option = tree.value.options.find(row => row.value === key);
  if (!option) return;
  if (props.mode === 'subject') emit('select-category', option.category);
  else {
    const value = option.category;
    emit('update:modelValue', value); emit('change', value);
  }
}
</script>
<template>
  <ExpenseSelect v-bind="$attrs" :model-value="selected" :options="tree.options" :groups="tree.groups"
    active-group-only :min-menu-width="720" :max-menu-height="440" search-placeholder="搜索核算分类、科目或费用类型" @change="choose">
    <template #selected><slot name="selected">{{ model || '请选择' }}</slot></template>
    <template #option="{ option }"><ExpenseCategoryLabel :category="option.label" compact wrap-label /></template>
  </ExpenseSelect>
</template>
