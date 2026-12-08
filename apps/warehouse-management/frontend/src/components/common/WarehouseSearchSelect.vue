<script setup>
import { useDisabledOptions } from '@/composables/useDisabledOptions.js';
import WarehouseDisabledHint from "./WarehouseDisabledHint.vue";
import { computed, inject, ref, watch } from "vue";
import { PlatformSearchSelect } from "@platform-ui";
import WarehouseLoadingState from './WarehouseLoadingState.vue';
import { mergeSearchOptions } from "@/data/searchSelectOptions.js";
import { SEARCH_SELECT_SCOPE } from "@/composables/useSearchSelectScope.js";
import { useCandidateFeedback } from '@/composables/useCandidateFeedback.js';
import { useRequiredValue } from '@/composables/useRequiredFields.js';

defineOptions({ inheritAttrs: false });

const props = defineProps({
  modelValue: { type: String, default: "" },
  id: { type: String, default: "" },
  options: { type: Array, default: () => [] },
  fetchOptions: { type: Function, default: null },
  fetchKey: { type: String, default: "" },
  placeholder: { type: String, default: "请选择" },
  searchPlaceholder: { type: String, default: "输入关键词搜索" },
  emptyText: { type: String, default: "暂无可选项" },
  loadingText: { type: String, default: "加载候选中…" },
  ariaLabel: { type: String, default: "搜索选择" },
  selectedLabel: { type: String, default: "" },
  freeValue: { type: Boolean, default: false },
  compact: { type: Boolean, default: false },
  size: { type: String, default: "filter" },
  disabled: { type: Boolean, default: false },
  disabledReason: { type: String, default: "" },
  invalid: { type: Boolean, default: false },
  required: { type: Boolean, default: false },
  ariaDescribedby: { type: String, default: "" },
  clearable: { type: Boolean, default: true },
  optionDisabled: { type: Function, default: () => false },
  optionDisabledReason: { type: Function, default: null },
});

const emit = defineEmits(["update:modelValue", "change"]);
useRequiredValue(() => props.required, () => props.modelValue, () => props.ariaLabel, () => props.disabled);
const scope = inject(SEARCH_SELECT_SCOPE, null);

const localOptions = computed(() => mergeSearchOptions(props.options, [], ""));
const scopeKey = computed(() => JSON.stringify([props.fetchKey, scope?.value || ""]));
const selector = ref(null);
const { active: fetching, menu, requestKey, fetchOptions, syncMenu } = useCandidateFeedback({ selector, fetcher: () => props.fetchOptions, scope: scopeKey });
const candidateRows = ref([]);
let candidateScope = 0;
watch(scopeKey, () => { candidateScope++; candidateRows.value = []; }, { flush: 'sync' });
const loadCandidates = computed(() => fetchOptions.value ? async params => {
  const ticket = ++candidateScope;
  const result = await fetchOptions.value(params);
  if (ticket !== candidateScope) return result;
  if (params.page > 1) candidateRows.value.push(...(result.items || []));
  else candidateRows.value = [...(result.items || [])];
  return result;
} : null);
useDisabledOptions(menu, value => {
  const row = [...props.options, ...candidateRows.value].find(row => String(row.value ?? row.id) === String(value));
  return fetching.value ? '正在加载候选，请稍候' : props.optionDisabledReason?.(row) || row?.disabledReason || row?.source?.disabledReason || '该候选不满足当前业务条件';
});
</script>

<template>
  <WarehouseDisabledHint :disabled="disabled" :reason="disabledReason" :label="ariaLabel"><PlatformSearchSelect
    class="warehouse-search-select"
    data-warehouse-required-value
    v-bind="$attrs"
    ref="selector"
    @focusin="syncMenu"
    :aria-busy="fetching"
    :model-value="modelValue"
    :input-id="id || undefined"
    :options="localOptions"
    :fetch-options="loadCandidates"
    :fetch-key="scopeKey"
    :placeholder="placeholder"
    :search-placeholder="searchPlaceholder"
    :empty-text="emptyText"
    :loading-text="loadingText"
    :aria-label="ariaLabel"
    :selected-label="selectedLabel"
    :free-value="freeValue"
    :compact="compact"
    :size="compact ? 'compact' : size"
    :disabled="disabled"
    :invalid="invalid"
    :required="required"
    :aria-describedby="ariaDescribedby"
    :clearable="clearable"
    :clear-button-label="`清除${ariaLabel}`"
    :option-disabled="row => fetching || optionDisabled(row)"
    toggle-on-click
    :menu-z-index="180"
    @update:model-value="emit('update:modelValue', $event)"
    @change="emit('change', $event)"
  /></WarehouseDisabledHint>
  <Teleport v-if="fetching && menu" :to="menu">
    <WarehouseLoadingState class="wm-candidate-loading" variant="inline" :label="loadingText" :request-key="requestKey" />
  </Teleport>
</template>

<style>
.platform-search-select-options:has(> .wm-candidate-loading) > .platform-picker-status:has(.platform-picker-spinner) { display: none; }
.wm-candidate-loading { padding: 7px; }
</style>
