<script setup>
import EmployeeField from './EmployeeField.vue';
defineProps({ modelValue: String, inputId: String, disabled: Boolean, invalid: Boolean });
const emit = defineEmits(['update:modelValue', 'selected']);
</script>
<template><EmployeeField :model-value="modelValue" :input-id="inputId" :disabled="disabled" :invalid="invalid" @update:model-value="emit('update:modelValue', $event)"/></template>
