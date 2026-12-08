<script setup>
import { computed, onBeforeUnmount, ref } from 'vue';
import ExpenseSelect from './ExpenseSelect.vue';
import ExpenseClassificationPicker from './ExpenseClassificationPicker.vue';
import ExpenseCategoryLabel from './ExpenseCategoryLabel.vue';
import { expenseCategoryNeedsSelection } from '@/utils/expenseCategories';
defineOptions({ inheritAttrs: false });
const props = defineProps({ options: { type: Array, default: () => [] } });
const model = defineModel({ default: '' });
const emit = defineEmits(['change', 'update:modelValue']);
const media = window.matchMedia('(min-width: 768px)');
const desktop = ref(media.matches);
const resize = () => { desktop.value = media.matches; };
media.addEventListener('change', resize);
onBeforeUnmount(() => media.removeEventListener('change', resize));
const options = computed(() => desktop.value ? props.options.filter(option => !expenseCategoryNeedsSelection(typeof option === 'string' ? option : option.value)) : props.options);
const selection = computed({
  get: () => desktop.value && expenseCategoryNeedsSelection(model.value) ? '' : model.value,
  set: value => { model.value = value; },
});
</script>
<template>
  <ExpenseClassificationPicker v-if="desktop" v-bind="$attrs" :model-value="selection" @update:model-value="emit('update:modelValue', $event)" :options="options" @change="emit('change', $event)">
    <template #selected><ExpenseCategoryLabel v-if="selection" :category="selection" compact /><span v-else>请选择费用类型</span></template>
  </ExpenseClassificationPicker>
  <ExpenseSelect v-else v-bind="$attrs" v-model="selection" :options="options" :min-menu-width="190" :max-menu-height="240" @change="emit('change', $event)">
    <template #selected><ExpenseCategoryLabel v-if="selection" :category="selection" compact /><span v-else>{{ desktop ? '请选择费用类型' : '请选择' }}</span></template>
    <template #option="{ option }"><ExpenseCategoryLabel :category="option.label" compact wrap-label /></template>
  </ExpenseSelect>
</template>
