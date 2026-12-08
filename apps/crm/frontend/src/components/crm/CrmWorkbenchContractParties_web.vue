<script setup>
import { onBeforeUnmount, reactive } from 'vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import { loadCrmDealers, loadCustomers } from './crm-api_web.js';

const props = defineProps({ record: { type: Object, required: true }, editing: Boolean });
const emit = defineEmits(['update-field']);
const fields = [
  ['signingCustomerId', 'signingCustomerName', '签约客户'],
  ['dealerCustomerId', 'dealerCustomerName', '经销商'],
  ['customerId', 'customerName', '终端用户'],
];
const options = reactive(Object.fromEntries(fields.map(([key]) => [key, { rows: [], busy: false, error: '' }])));
const requests = new Map();
const timers = new Map();
const inputClass = 'h-9 w-full min-w-0 rounded-md border border-slate-200 bg-white px-2 text-sm text-slate-800';

function available(key, name) {
  const selected = props.record[key];
  const rows = options[key].rows;
  const displayRows = selected && !rows.some(row => row.id === selected)
    ? [{ id: selected, name: props.record[name] }, ...rows]
    : rows;
  return displayRows.map(row => ({ value: row.id, label: row.name }));
}

function search(key, term) {
  const request = Symbol();
  const state = options[key];
  requests.set(key, request);
  clearTimeout(timers.get(key));
  state.busy = true;
  state.error = '';
  timers.set(key, window.setTimeout(async () => {
    const q = term.trim();
    try {
      const rows = key === 'dealerCustomerId'
        ? await loadCrmDealers({ q, limit: 40, lite: 1 })
        : (await loadCustomers({ q, limit: 40, reference: 1, referenceScope: 'opportunity', includeMeta: 0 })).customers;
      if (requests.get(key) === request) state.rows = rows.filter(row => row.id && row.name && !row.deleted)
        .map(row => ({ id: String(row.id), name: row.name }));
    } catch (cause) {
      if (requests.get(key) === request) state.error = cause?.message || '客户搜索失败';
    } finally {
      if (requests.get(key) === request) state.busy = false;
    }
  }, 180));
}

function select(key, name, id) {
  const selected = options[key].rows.find(row => row.id === id);
  if (id && !selected) return;
  emit('update-field', key, selected?.id || '');
  emit('update-field', name, selected?.name || '');
  if (key === 'signingCustomerId' && selected && !props.record.customerId) {
    emit('update-field', 'customerId', selected.id);
    emit('update-field', 'customerName', selected.name);
  }
}

onBeforeUnmount(() => {
  requests.clear();
  for (const timer of timers.values()) clearTimeout(timer);
});
</script>

<template>
  <label class="block border-b border-slate-100 py-2" data-field="name">
    <span class="mb-1.5 block text-xs text-slate-500">项目名称</span>
    <input v-if="editing" :value="record.name" :class="inputClass" maxlength="255" @input="emit('update-field', 'name', $event.target.value)" />
    <span v-else class="text-sm text-slate-800">{{ record.name }}</span>
  </label>
  <div v-for="[key, name, label] in fields" :key="key" class="min-w-0 border-b border-slate-100 py-2" :data-field="key">
    <span class="mb-1.5 block text-xs text-slate-500">{{ label }}</span>
    <CrmSearchableSelect v-if="editing" :model-value="record[key]" :options="available(key, name)" :aria-label="label"
      :placeholder="`请选择${label}`" remote :loading="options[key].busy" @search="search(key, $event)" @update:model-value="select(key, name, $event)" />
    <span v-else class="text-sm text-slate-800">{{ record[name] }}</span>
    <p v-if="editing && options[key].error" class="mt-1 text-xs text-red-700" role="alert">{{ options[key].error }}</p>
  </div>
  <label class="block border-b border-slate-100 py-2" data-field="orderType">
    <span class="mb-1.5 block text-xs text-slate-500">业务属性</span>
    <select v-if="editing" aria-label="业务属性" :value="record.orderType" :class="inputClass" @change="emit('update-field', 'orderType', $event.target.value)">
      <option value="">请选择</option><option>产品销售</option><option>项目销售</option>
    </select>
    <span v-else class="text-sm text-slate-800">{{ record.orderType }}</span>
  </label>
</template>
