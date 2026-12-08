<script setup>
import { computed, ref, watch } from "vue";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { LIST_COLLECTIONS, STATE_COLLECTIONS } from "@/data/listAdapters.js";
import WarehouseSearchSelect from "./WarehouseSearchSelect.vue";
import WarehouseCategorySelect from './WarehouseCategorySelect.vue';
import {categoryParameters} from '@/data/materialCategories.js';

const props = defineProps({
  modelValue: { type: String, default: "" },
  resource: { type: String, required: true },
  companyId: { type: String, default: '' },
  filters: { type: Object, default: () => ({}) },
  label: { type: String, required: true },
  required: Boolean,
  disabled: Boolean,
  disabledReason: { type: String, default: '' },
  unavailableReason: { type: Function, default: null },
  display: { type: Function, default: row => `${row.code || row.number || ""} · ${row.name || row.batch || ""}` },
  unavailable: { type: Function, default: () => false },
});

const emit = defineEmits(["update:modelValue", "change", "selected"]);
const { state, queries } = useWarehouseStore();
const candidates = ref([]);
const categoryFilter = ref('');
const freeMaterial = computed(() => ['master-data/materials','inventory/balances'].includes(props.resource) && !props.filters.materialId && !props.filters.ids);
const scopeKey = computed(() => JSON.stringify([props.companyId || state.meta.companyId, props.resource, props.filters, freeMaterial.value ? categoryFilter.value : '']));
watch(() => props.companyId || state.meta.companyId, () => {categoryFilter.value='';});
watch(scopeKey, () => { candidates.value = []; }, {flush:'sync'});

const localSelected = computed(() => {
  const collection = LIST_COLLECTIONS[props.resource];
  const rows = state[STATE_COLLECTIONS[collection] || collection] || [];
  return [...candidates.value, ...rows].find(row => String(row.id) === String(props.modelValue)) || null;
});

function toOption(row) {
  const unavailable = row.businessUsable === false || props.unavailable(row);
  const reason = row.blockedReason || props.unavailableReason?.(row) || row.disabledReason || (typeof unavailable === 'string' ? unavailable
    : row.status === '停用' ? '该记录已停用，不能用于新业务'
    : ['已锁定','锁定','封存','已封存'].includes(row.status) ? `该记录处于${row.status}状态，不能用于本次业务`
    : row.availableQuantity != null && Number(row.availableQuantity) <= 0 ? '该库存没有可用数量，请选择其他批次或库位'
    : row.status ? `该记录当前为“${row.status}”，不满足本次业务的状态要求` : '该候选不满足当前业务条件');
  return { value: String(row.value ?? row.id), label: row.label || props.display(row), disabled: Boolean(unavailable), disabledReason: unavailable ? reason : '', source: row };
}

async function fetchOptions(params) {
  const ticket = scopeKey.value;
  const filters = {
    ...props.filters,
    ...(['master-data/materials','inventory/balances'].includes(props.resource) ? {usableOnly:true} : {}),
    ...(freeMaterial.value ? categoryParameters(categoryFilter.value) : {}),
    ...params,
    keyword: params.q || "",
    page: params.page || 1,
  };
  const response = props.companyId && props.companyId !== state.meta.companyId
    ? await queries.transferCandidates(props.resource, props.companyId, filters)
    : await queries.candidates(props.resource, filters);
  if(ticket !== scopeKey.value)throw new Error('候选范围已变化，请重新选择');
  const merged = new Map(candidates.value.map(row=>[row.id,row]));
  for(const row of response.items||[])merged.set(row.id,row);
  candidates.value=[...merged.values()];
  return { ...response, items: (response.items || []).map(toOption) };
}

function changed(value) {
  emit('change', value);
  emit('selected', value ? candidates.value.find(row=>String(row.id)===String(value)) || localSelected.value : null);
}

const selectedLabel = computed(() => localSelected.value ? props.display(localSelected.value) : "");
</script>

<template>
  <div class="wm-entity-picker">
  <WarehouseCategorySelect v-if="freeMaterial" v-model="categoryFilter" pending :label="`${label}分类筛选`" :disabled="disabled" :disabled-reason="disabledReason" />
  <WarehouseSearchSelect
    class="wm-entity-select"
    :model-value="modelValue"
    :fetch-options="fetchOptions"
    :fetch-key="scopeKey"
    :selected-label="selectedLabel"
    :placeholder="`选择${label}`"
    :aria-label="label"
    :required="required"
    :disabled="disabled"
    :disabled-reason="disabledReason"
    @update:model-value="emit('update:modelValue', $event)"
    @change="changed"
  />
  </div>
</template>
<style scoped>.wm-entity-picker{display:flex;flex-direction:column;gap:7px;min-width:0;width:100%}</style>
