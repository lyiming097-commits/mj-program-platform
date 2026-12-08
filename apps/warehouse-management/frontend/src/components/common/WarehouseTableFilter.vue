<script setup>
import { useDisabledOptions } from '@/composables/useDisabledOptions.js';
import WarehouseDisabledHint from "./WarehouseDisabledHint.vue";
import { PlatformTableFilterMenu } from "@platform-ui";
import { computed, inject, ref, watch } from 'vue';
import WarehouseLoadingState from './WarehouseLoadingState.vue';
import { useCandidateFeedback } from '@/composables/useCandidateFeedback.js';
import { SEARCH_SELECT_SCOPE } from '@/composables/useSearchSelectScope.js';

defineOptions({ inheritAttrs: false });
const props = defineProps({
  modelValue: { type: [String, Array], default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "全部" },
  ariaLabel: { type: String, default: "表格筛选" },
  fetchOptions: { type: Function, default: null },
  fetchKey: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  disabledReason: { type: String, default: "" },
  freeValue: { type: Boolean, default: false },
  multiple: { type: Boolean, default: false },
  searchable: { type: Boolean, default: false },
  clearable: { type: Boolean, default: true },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  optionDisabled: { type: Function, default: () => false },
  optionDisabledReason: { type: Function, default: null },
});

const emit = defineEmits(["update:modelValue", "change", "retry"]);
const selector = ref(null), scope = inject(SEARCH_SELECT_SCOPE, null);
const scopeKey = computed(() => JSON.stringify([props.fetchKey, scope?.value || '']));
const { active, menu, requestKey, fetchOptions: loadOptions, syncMenu } = useCandidateFeedback({
  selector, fetcher: () => props.fetchOptions, scope: scopeKey, loading: () => props.loading,
});
const candidateRows = ref([]);
let candidateScope = 0;
watch(scopeKey, () => { candidateScope++; candidateRows.value = []; }, { flush: 'sync' });
const loadCandidates = computed(() => loadOptions.value ? async params => {
  const ticket = ++candidateScope;
  const result = await loadOptions.value(params);
  if (ticket !== candidateScope) return result;
  if (params.page > 1) candidateRows.value.push(...(result.items || []));
  else candidateRows.value = [...(result.items || [])];
  return result;
} : null);
useDisabledOptions(menu, value => {
  const row = [...props.options, ...candidateRows.value].find(row => String(row.value ?? row.id) === String(value));
  return active.value ? '正在加载候选，请稍候' : props.optionDisabledReason?.(row) || row?.disabledReason || row?.source?.disabledReason || '该候选不满足当前业务条件';
});
</script>

<template>
  <WarehouseDisabledHint :disabled="disabled" :reason="disabledReason" :label="ariaLabel"><PlatformTableFilterMenu
    toggle-on-click
    :menu-z-index="180"
    v-bind="$attrs"
    ref="selector"
    :aria-busy="active"
    @focusin="syncMenu"
    :model-value="modelValue"
    :options="options"
    :fetch-options="loadCandidates"
    :fetch-key="scopeKey"
    :placeholder="placeholder"
    :aria-label="ariaLabel"
    :disabled="disabled"
    :multiple="multiple"
    :free-value="freeValue"
    :searchable="searchable"
    commit-on-select
    :clearable="clearable"
    :loading="loading"
    :error="error"
    :option-disabled="row => active || optionDisabled(row)"
    size="compact"
    @update:model-value="emit('update:modelValue', $event)"
    @change="emit('change', $event)"
    @retry="emit('retry')"
  /></WarehouseDisabledHint>
  <Teleport v-if="active && menu" :to="menu">
    <WarehouseLoadingState class="wm-candidate-loading" variant="inline" label="正在加载选项…" :request-key="requestKey" />
  </Teleport>
</template>

<style>
.warehouse-table-filter-menu:has(> .wm-candidate-loading) > .platform-picker-status:has(.platform-picker-spinner) { display: none; }
</style>
