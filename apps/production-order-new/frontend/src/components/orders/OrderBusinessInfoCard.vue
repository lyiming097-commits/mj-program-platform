<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { loadCustomer } from '@/api/crmParityApi';
import { businessInfoFields, customerBusinessInfoFields } from './order-business-info.js';

const props = defineProps({
  title: { type: String, required: true }, customerId: { type: String, default: '' },
  info: { type: Object, default: () => ({}) }, fieldPrefix: { type: String, default: '' },
  fieldErrors: { type: [Object, Array], default: () => new Set() }, required: Boolean,
  customerUpdates: { type: Object, default: () => ({}) },
  showBankInfo: Boolean,
});
const customerInfo = ref({});
const loading = ref(false);
const error = ref('');
let request = 0;
const visibleFields = computed(() => props.showBankInfo ? businessInfoFields : customerBusinessInfoFields);
const displayed = computed(() => props.customerId ? customerInfo.value : props.info);
const fieldError = key => {
  const path = `${props.fieldPrefix}.${key}`;
  return props.fieldErrors instanceof Set ? props.fieldErrors.has(path)
    : Array.isArray(props.fieldErrors) ? props.fieldErrors.includes(path) : Boolean(props.fieldErrors[path]);
};
const invalid = computed(() => visibleFields.value.some(field => fieldError(field.key)));
async function loadInfo() {
  const ticket = ++request;
  const id = props.customerId;
  customerInfo.value = {};
  error.value = '';
  loading.value = Boolean(id);
  if (!id) return;
  try {
    const row = await loadCustomer(id);
    if (ticket !== request) return;
    if (String(row?.id || '') !== id || row.deleted) throw new Error('客户不存在或当前无权查看');
    customerInfo.value = { ...row, fullName: row.fullName || row.name || '' };
  } catch (reason) {
    if (ticket === request) error.value = reason?.message || '工商信息加载失败，请重试';
  } finally {
    if (ticket === request) loading.value = false;
  }
}
watch(() => props.customerId, loadInfo, { immediate: true });
watch(() => props.customerUpdates, (updates, previous) => {
  const row = updates[props.customerId];
  if (!row || row === previous?.[props.customerId] || String(row.id) !== props.customerId) return;
  request += 1;
  customerInfo.value = { ...row, fullName: row.fullName || row.name || '' };
  loading.value = false;
  error.value = '';
});
onBeforeUnmount(() => { request += 1; });
</script>

<template>
  <section :aria-label="title" class="mt-3 flex-1 rounded-md border bg-slate-50 p-3" :class="invalid ? 'border-red-300 ring-2 ring-red-100' : 'border-slate-200'">
    <div class="mb-2 flex min-h-7 items-center justify-between gap-2">
      <h6 class="text-xs font-semibold text-slate-500">{{ title }}</h6>
      <slot name="actions" :customer="customerInfo" :loading="loading" :error="error" />
    </div>
    <p v-if="loading" role="status" class="py-3 text-sm text-slate-500">正在加载工商信息…</p>
    <div v-else-if="error" class="space-y-2"><p role="alert" class="text-sm text-red-600">{{ error }}</p><button type="button" class="secondary-button" @click="loadInfo">重试</button></div>
    <dl v-else class="grid grid-cols-2 gap-x-4 gap-y-3">
      <div v-for="field in visibleFields" :key="field.key" :data-field="fieldPrefix ? `${fieldPrefix}.${field.key}` : undefined" tabindex="-1">
        <dt class="mb-1 text-xs" :class="fieldError(field.key) ? 'text-red-600' : 'text-slate-500'">{{ field.label }} <span v-if="required && field.key === 'fullName'" class="text-red-500">*</span></dt>
        <dd class="break-words text-sm leading-5" :class="fieldError(field.key) ? 'text-red-600' : 'text-slate-700'">
          <slot :name="field.key">{{ displayed[field.key] || '-' }}</slot>
        </dd>
      </div>
    </dl>
  </section>
</template>
