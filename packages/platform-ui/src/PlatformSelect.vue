<script setup>
import PlatformSearchSelect from './PlatformSearchSelect.vue';
defineOptions({ inheritAttrs: false });
defineProps({ modelValue: { type: [String, Number], default: '' }, options: { type: Array, default: () => [] } });
defineEmits(['update:modelValue', 'change']);
</script>
<template>
  <PlatformSearchSelect v-bind="$attrs" :model-value="modelValue" :options="options" :size="$attrs.size || 'filter'" :searchable="false" :clearable="false" toggle-on-click @update:model-value="$emit('update:modelValue', $event)" @change="$emit('change', $event)" />
</template>
