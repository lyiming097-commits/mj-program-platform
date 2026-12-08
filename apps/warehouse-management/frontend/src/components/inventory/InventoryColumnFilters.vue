<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import InventoryFilterPopover from './InventoryFilterPopover.vue';
import WarehouseTableFilter from '@/components/common/WarehouseTableFilter.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import { inventoryColumnFields, inventoryColumnReset } from '@/data/inventoryColumnFilters.js';

const props = defineProps({
  kind: { type: String, required: true },
  filters: { type: Object, required: true },
  fields: { type: Array, required: true },
  fetchCandidates: { type: Function, required: true },
  fetchTextCandidates: { type: Function, required: true },
});
const emit = defineEmits(['update-filter', 'update-custom-filter']);
const { state, queries } = useWarehouseStore();
const fields = computed(() => inventoryColumnFields(props.fields, props.kind));
const label = computed(() => props.kind === 'material' ? '物料' : '库位');
const labels = ref({});
const fetchers = new Map();
let generation = 0;
watch(() => state.meta.companyId, () => { generation++; labels.value = {}; });
onBeforeUnmount(() => generation++);

function value(field) { return field.kind === 'custom' ? props.filters.custom?.[field.key] || '' : props.filters[field.key]; }
function update(field, nextValue) {
  emit(field.kind === 'custom' ? 'update-custom-filter' : 'update-filter', { key: field.key, value: nextValue });
}
function selectedLabel(field) {
  const id = String(value(field) || '').trim();
  if (!id || id === 'all') return '';
  const cached = labels.value[`${field.kind}:${id}`];
  if (cached) return cached;
  if (field.kind === 'product') return state.productTree.find(row => String(row.id) === id)?.name || '已选产品型号';
  if (field.kind === 'location') {
    const location = state.locations.find(row => String(row.id) === id);
    return location ? locationLabel(location) : '已选库位';
  }
  return id;
}
const summary = computed(() => {
  const parts = fields.value.map(field => selectedLabel(field)).filter(Boolean);
  if (props.kind === 'material' && props.filters.materialId && !props.filters.keyword) {
    parts.unshift(state.materials.find(row => String(row.id) === String(props.filters.materialId))?.name || '已定位物料');
  }
  return parts.join(' / ');
});
function locationLabel(location) {
  const warehouse = state.warehouses.find(row => String(row.id) === String(location.warehouseId));
  return [location.code, warehouse?.name || location.warehouse, state.meta.companyId === 'all' ? warehouse?.companyName || location.companyName : ''].filter(Boolean).join(' · ');
}
async function loadOptions(field, params) {
  const ticket = generation;
  const response = await props.fetchCandidates(field.kind === 'product' ? 'products' : 'locations', params);
  if (ticket !== generation) throw new Error('公司已变化，请重新查询');
  if (field.kind === 'location') {
    const missing = response.items.filter(option => !state.locations.some(row => String(row.id) === String(option.value))).map(option => option.value);
    if (missing.length) await queries.candidates('master-data/locations', { ids: missing.join(','), pageSize: 200 });
  }
  if (ticket !== generation) throw new Error('公司已变化，请重新查询');
  const items = response.items.map(option => {
    const location = field.kind === 'location' && state.locations.find(row => String(row.id) === String(option.value));
    const text = location ? locationLabel(location) : option.label;
    labels.value[`${field.kind}:${option.value}`] = text;
    return { ...option, label: text };
  });
  return { ...response, items };
}
function fetchOptions(field) {
  const key = `${field.kind}:${field.key}:${field.source || ''}`;
  if (!fetchers.has(key)) fetchers.set(key, params => field.kind === 'product' || field.kind === 'location'
    ? loadOptions(field, params)
    : props.fetchTextCandidates(field.kind === 'keyword' ? 'keyword' : field.source, params, field.kind === 'custom' ? field.key : undefined));
  return fetchers.get(key);
}
function clear() {
  const reset = inventoryColumnReset(props.fields, props.kind);
  for (const [key, value] of Object.entries(reset.filters)) emit('update-filter', { key, value });
  for (const key of reset.custom) emit('update-custom-filter', { key, value: '' });
}
</script>

<template>
  <InventoryFilterPopover v-if="fields.length" :label="label" :summary="summary" :scope-key="state.meta.companyId" @clear="clear">
    <div v-for="field in fields" :key="`${field.kind}:${field.key}`" class="wm-inventory-column-field">
      <span>{{ field.label }}</span>
      <WarehouseSearchSelect v-if="field.kind === 'product' || field.kind === 'location'"
        :model-value="value(field) === 'all' ? '' : value(field)" :selected-label="selectedLabel(field)"
        :aria-label="field.kind === 'product' ? '筛选产品型号' : '筛选库位'" compact
        :placeholder="field.kind === 'product' ? '全部产品型号' : '全部库位'"
        :fetch-options="fetchOptions(field)" @update:model-value="update(field, $event)" />
      <WarehouseTableFilter v-else :model-value="value(field)" free-value
        :aria-label="field.kind === 'keyword' ? '筛选物料' : `筛选${field.label}`"
        :placeholder="field.kind === 'keyword' ? '物料编码 / 名称 / 规格' : field.label"
        :fetch-options="fetchOptions(field)"
        @update:model-value="update(field, $event)" />
    </div>
  </InventoryFilterPopover>
</template>

<style scoped>
.wm-inventory-column-field { display: grid; gap: 5px; min-width: 0; }
.wm-inventory-column-field > span { color: var(--mj-muted); font-size: 12px; }
</style>
