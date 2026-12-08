<script setup>
import { computed, onBeforeUnmount, ref, useId, watch } from 'vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import { useRequiredValue } from '@/composables/useRequiredFields.js';
import WarehouseSearchSelect from './WarehouseSearchSelect.vue';
import WarehouseDisabledHint from './WarehouseDisabledHint.vue';

const props = defineProps({
  modelValue: { type: String, default: '' },
  name: { type: String, default: '' },
  required: Boolean,
  disabled: Boolean,
});
const emit = defineEmits(['update:modelValue', 'selected']);
const { queries } = useWarehouseStore();
const selected = ref(null), rows = ref([]), lookupError = ref(''), resolving = ref(false);
const revision = ref(null), refresh = ref(0), notice = ref('');
const hintId = `warehouse-manager-hint-${useId()}`;
let lookupTicket = 0, pageTicket = 0;
const label = row => [row.name, [...new Set((row.departments || []).map(dept => dept.name).filter(Boolean))].join(' / '), row.userId].filter(Boolean).join(' · ');
const selectedLabel = computed(() => selected.value?.userId === props.modelValue ? label(selected.value) : props.name);
const validId = computed(() => !lookupError.value && !resolving.value && selected.value?.userId === props.modelValue ? props.modelValue : '');
useRequiredValue(() => props.required, validId, 'Auth 负责人', () => props.disabled);

async function resolveSelected() {
  const ticket = ++lookupTicket, userId = props.modelValue;
  lookupError.value = ''; selected.value = null;
  resolving.value = Boolean(userId);
  if (!userId) return;
  try {
    const response = await queries.employees({ userId, page: 1, pageSize: 1 });
    if (ticket !== lookupTicket) return;
    selected.value = response.items.find(row => row.userId === userId) || null;
    if (!selected.value) lookupError.value = '原负责人已不在可选名单中，请重新选择';
  } catch (error) {
    if (ticket === lookupTicket) lookupError.value = error.message || '负责人读取失败，请重试';
  } finally { if (ticket === lookupTicket) resolving.value = false; }
}
watch(() => props.modelValue, resolveSelected, { immediate: true });

async function fetchOptions(params) {
  const ticket = ++pageTicket;
  const page = params.page || 1;
  if (page === 1) { revision.value = null; rows.value = []; }
  try {
    const response = await queries.employees({ q: params.q || '', page, pageSize: params.pageSize || 50,
      ...(page > 1 && revision.value !== null ? { orgRevision: revision.value } : {}) });
    if (ticket !== pageTicket) return { items: [], total: 0 };
    revision.value = response.orgRevision;
    rows.value = [...(page > 1 ? rows.value : []), ...response.items];
    return { ...response, items: response.items.map(row => ({ value: row.userId, label: label(row), source: row })) };
  } catch (error) {
    if (ticket === pageTicket && error.code === 'ORG_REVISION_CONFLICT') {
      revision.value = null; rows.value = [];
      notice.value = '人员名单已更新，已重新加载候选';
      refresh.value++;
    }
    throw error;
  }
}

function changed(value) {
  const employee = rows.value.find(row => row.userId === value) || null;
  // An input query is never a value; only a returned candidate can be committed.
  if (value && !employee) return;
  lookupTicket++; resolving.value = false; lookupError.value = '';
  selected.value = employee;
  emit('update:modelValue', employee?.userId || '');
  emit('selected', employee);
}
onBeforeUnmount(() => { lookupTicket++; pageTicket++; });
</script>

<template>
  <div class="wm-employee-picker">
    <WarehouseSearchSelect :model-value="modelValue || ''" :fetch-options="fetchOptions" :fetch-key="String(refresh)"
      :selected-label="selectedLabel" aria-label="负责人" placeholder="从 Auth 选择负责人"
      search-placeholder="搜索姓名、人员 ID、全拼或首字母" empty-text="暂无匹配的在职启用人员"
      loading-text="正在读取 Auth 人员…" :required="required" :disabled="disabled"
      disabled-reason="正在保存仓库设置，请稍候"
      :invalid="Boolean(lookupError)" :aria-describedby="hintId" @change="changed" />
    <small :id="hintId">
      <span v-if="!modelValue && name">原负责人：{{ name }}。请从 Auth 重新选择。</span>
      <span v-else-if="!modelValue">只能从 Auth 在职且启用的人员名单选择。</span>
      <span v-else-if="resolving" role="status">正在核对负责人…</span>
      <span v-else-if="lookupError" role="alert">{{ lookupError }} <WarehouseDisabledHint :disabled="disabled" reason="正在保存仓库设置，请稍候" label="重试负责人查询"><button type="button" :disabled="disabled" @click="resolveSelected">重试</button></WarehouseDisabledHint></span>
      <span v-else>人员名单来自 Auth。</span>
    </small>
    <small v-if="notice" role="status">{{ notice }}</small>
  </div>
</template>

<style scoped>
.wm-employee-picker{display:flex;flex-direction:column;gap:var(--mj-choice-gap);min-width:0;width:100%}
.wm-employee-picker small{color:var(--mj-muted)}
.wm-employee-picker button{font:inherit;color:var(--mj-primary);border:0;background:transparent;cursor:pointer}
</style>
