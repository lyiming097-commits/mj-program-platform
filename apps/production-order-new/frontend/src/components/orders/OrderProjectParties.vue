<script setup>
import { computed } from 'vue';
import { Pencil } from '@lucide/vue';
import OrderBusinessInfoCard from './OrderBusinessInfoCard.vue';
import OrderCustomerSelect from './OrderCustomerSelect.vue';
import { loadCustomers, loadCrmDealers } from '@/api/crmParityApi';
import { normalizeProjectInfo } from './order-project-info.js';

const props = defineProps({
  modelValue: { type: Object, default: () => ({}) }, editing: Boolean, disabled: Boolean,
  optionalFields: { type: Boolean, default: false },
  fieldErrors: { type: [Object, Array], default: () => new Set() },
  customerUpdates: { type: Object, default: () => ({}) },
});
const emit = defineEmits(['update:modelValue', 'create-customer', 'edit-business-info']);
const info = computed(() => normalizeProjectInfo(props.modelValue));
const partyCache = new Map();
const parties = [
  { key: 'terminal', label: '终端用户', id: 'customerId', name: 'customerName', required: true },
  { key: 'dealer', label: '经销商用户', id: 'dealerCustomerId', name: 'dealerCustomerName' },
];
const error = key => props.fieldErrors instanceof Set ? props.fieldErrors.has(`projectInfo.${key}`) : Array.isArray(props.fieldErrors) ? props.fieldErrors.includes(`projectInfo.${key}`) : Boolean(props.fieldErrors[`projectInfo.${key}`]);
async function customers({ q = '' } = {}, dealer = false) {
  const rows = dealer ? await loadCrmDealers({ q, limit: 40, lite: 1 })
    : (await loadCustomers({ reference: 1, q, limit: 40, includeMeta: 0 })).customers;
  return rows.filter(row => !row.deleted && (dealer || row.categoryLevel1 !== '经销商')).map(row => {
    partyCache.set(String(row.id), row);
    return { value: String(row.id), label: row.fullName || row.name, description: row.owner || '' };
  });
}
const terminalOptions = params => customers(params);
const dealerOptions = params => customers(params, true);
function chooseCustomer(value, dealer = false) {
  if (!props.editing || props.disabled) return;
  const row = partyCache.get(String(value));
  emit('update:modelValue', { ...info.value,
    [dealer ? 'dealerCustomerId' : 'customerId']: String(value || ''),
    [dealer ? 'dealerCustomerName' : 'customerName']: row?.fullName || row?.name || '',
  });
}
</script>

<template>
  <div v-for="party in parties" :key="party.key" :data-field="`projectInfo.${party.id}`" class="flex min-w-0 flex-col py-2">
    <div class="mb-2 flex min-h-7 items-center justify-between gap-2">
      <p class="text-xs" :class="error(party.id) ? 'text-red-500' : 'text-slate-500'">{{ party.label }} <span v-if="editing && party.required && !optionalFields" class="text-red-500">*</span></p>
    </div>
    <OrderCustomerSelect v-if="editing" :model-value="info[party.id]" :selected-label="info[party.name]" :fetch-options="party.key === 'dealer' ? dealerOptions : terminalOptions" :disabled="disabled" :invalid="error(party.id)" :aria-label="party.label" :placeholder="`选择 CRM ${party.label}`" @update:model-value="chooseCustomer($event, party.key === 'dealer')" @create="emit('create-customer', { ...$event, target: party.key })" />
    <p v-else class="break-words text-[15px] font-semibold text-gray-800">{{ info[party.name] || '-' }}</p>
    <OrderBusinessInfoCard :title="`${party.label}工商信息`" :customer-id="info[party.id]" :customer-updates="customerUpdates">
      <template v-if="editing" #actions="{ customer, loading, error }">
        <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md border border-blue-200 bg-white px-2 text-xs font-semibold text-blue-700 hover:bg-blue-50 disabled:opacity-50"
          :disabled="disabled || loading || Boolean(error) || !info[party.id] || customer.canEdit === false"
          :title="customer.canEdit === false ? '当前账号无权编辑该客户' : !info[party.id] ? `请先选择${party.label}` : ''"
          :aria-label="`编辑${party.label}工商信息`" aria-haspopup="dialog"
          @click="emit('edit-business-info', { target: party.key, customer })"><Pencil class="h-3 w-3" aria-hidden="true" />编辑</button>
      </template>
    </OrderBusinessInfoCard>
  </div>
</template>
