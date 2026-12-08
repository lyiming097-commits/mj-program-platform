<script setup>
import { onBeforeUnmount, ref } from 'vue';
import { PlatformEmployeePicker } from '@platform-ui';
import { schoolApi } from './api';
defineProps({ modelValue: String, selectedEmployee: Object, inputId: String, disabled: Boolean, invalid: Boolean });
const emit = defineEmits(['update:modelValue']);
const employees = ref([]), loading = ref(false), error = ref('');
let timer, sequence = 0;
function search(q, options = {}) {
  clearTimeout(timer); const current = ++sequence; loading.value = true;
  timer = setTimeout(async () => {
    try { const data = await schoolApi.list('directory/employees/', { q }); if (sequence === current) { employees.value = data.items; error.value = ''; } }
    catch (reason) { if (sequence === current) { error.value = reason.message; employees.value = []; } }
    finally { if (sequence === current) loading.value = false; }
  }, options.immediate ? 0 : 250);
}
onBeforeUnmount(() => { clearTimeout(timer); sequence++; });
</script>
<template>
  <PlatformEmployeePicker :model-value="modelValue" :selected-employee="selectedEmployee" :employees="employees" :loading="loading" :disabled="disabled" :invalid="invalid" :input-id="inputId" @search="search" @update:model-value="emit('update:modelValue', $event)" />
  <p v-if="error" class="prototype-field-error" role="alert">{{ error }}<button type="button" class="prototype-text-button" @click="search('', { immediate: true })">重试</button></p>
</template>
