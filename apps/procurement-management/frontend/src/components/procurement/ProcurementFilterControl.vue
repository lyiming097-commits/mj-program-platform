<script setup>
import { computed, ref, useAttrs } from "vue";
import { X } from "@lucide/vue";
import { PlatformDatePicker, PlatformPickerFrame, PlatformSearchSelect, PlatformTableFilterMenu } from "@platform-ui";
import ProcurementDisabledHint from "./ProcurementDisabledHint.vue";
import { usePickerRangeSelection } from "../../composables/usePickerRangeSelection.js";

defineOptions({ inheritAttrs: false });

const props = defineProps({
  modelValue: { type: [String, Number, Boolean, Array, Object], default: "" },
  type: { type: String, default: "text" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "全部" },
  searchPlaceholder: { type: String, default: "搜索选项" },
  ariaLabel: { type: String, default: "筛选" },
  ariaDescribedby: { type: String, default: "" },
  inputId: { type: String, default: "" },
  invalid: Boolean,
  disabled: { type: Boolean, default: false },
  disabledReason: { type: String, default: "" },
  multiple: { type: Boolean, default: false },
  freeValue: { type: Boolean, default: false },
  searchable: { type: Boolean, default: undefined },
  clearable: { type: Boolean, default: true },
  inline: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  fetchOptions: { type: Function, default: null },
  fetchKey: { type: String, default: "" },
  optionDisabled: { type: Function, default: () => false },
  optionDisabledReason: { type: Function, default: null },
  selectedLabel: { type: String, default: "" },
  min: { type: String, default: "" },
  max: { type: String, default: "" },
  size: { type: String, default: "filter" },
  menuZIndex: { type: [Number, String], default: 180 },
});

const emit = defineEmits(["update:modelValue", "change", "retry", "blocked"]);
const attrs = useAttrs();
const inlineInput = ref(null);
const tablePicker = ref(null);
// useAttrs always holds current attrs but is not reactive; read it on every render.
const controlAttrs = () => Object.fromEntries(Object.entries(attrs).filter(([key]) => !['class', 'style'].includes(key)));
const normalizedOptions = computed(() => props.options.map((option) => {
  if (option && typeof option === "object") {
      const value = option.value ?? option.id ?? "";
      return { ...option, value, label: option.label ?? option.name ?? value, disabled: Boolean(option.disabled || props.optionDisabled(option)), disabledReason: props.optionDisabledReason?.(option) || option.disabledReason || "" };
  }
  return { value: option, label: option, disabled: false };
}));
const isMultiple = computed(() => props.multiple || props.type === "multi");
const isDate = computed(() => props.type === "date");
const isDateRange = computed(() => props.type === "date-range");
const nativeType = computed(() => ['month', 'year', 'number'].includes(props.type) ? (props.type === 'year' ? 'number' : props.type) : 'search');
const isCheckbox = computed(() => props.type === "checkbox");
const isSearchSelect = computed(() => props.type === "search-select");
const isFreeText = computed(() => props.type === "text" || props.type === "search" || props.freeValue);
// Text without a candidate source is an input, not an empty picker. Explicit
// selection-only controls and disabled fields retain their existing contract.
const plainText = computed(() => ["text", "search"].includes(props.type) && !props.multiple
  && props.searchable !== false && !props.fetchOptions && !props.options.length);
const rangeStart = computed(() => Array.isArray(props.modelValue) ? props.modelValue[0] || "" : props.modelValue?.from || "");
const rangeEnd = computed(() => Array.isArray(props.modelValue) ? props.modelValue[1] || "" : props.modelValue?.to || "");

function emitValue(value) {
  emit("update:modelValue", value);
  emit("change", value);
}
function updateRange(index, value) {
  const next = [rangeStart.value, rangeEnd.value];
  next[index] = value || "";
  emitValue(next);
}
function updateDate(value) { emitValue(value || ""); }
function clearInline() { emitValue(isCheckbox.value ? false : ""); inlineInput.value?.focus(); }
usePickerRangeSelection(tablePicker, () => isMultiple.value && !props.disabled, () => props.modelValue, emitValue);
</script>

<template>
  <ProcurementDisabledHint as="span" :class="['pm-filter-control pm-filter-scope', $attrs.class]" :style="$attrs.style" :disabled="disabled" :reason="disabledReason" :label="ariaLabel" @blocked="emit('blocked', $event)">
    <label v-if="isCheckbox" class="pm-filter-checkbox">
      <input v-bind="controlAttrs()" :id="inputId || undefined" type="checkbox" :checked="Boolean(modelValue)" :disabled="disabled" :aria-label="ariaLabel" :aria-describedby="ariaDescribedby || undefined" @change="emitValue($event.target.checked)" />
      <span><slot>{{ placeholder }}</slot></span>
    </label>
    <PlatformPickerFrame v-else-if="((inline || plainText) && isFreeText) || ['month', 'year', 'number'].includes(type)" class="pm-filter-inline" :size="size" :invalid="invalid" :disabled="disabled" :selected="Boolean(modelValue)">
      <input ref="inlineInput" v-bind="controlAttrs()" :aria-invalid="invalid || undefined" :id="inputId || undefined" :value="modelValue ?? ''" :type="nativeType" class="platform-picker-trigger" :placeholder="placeholder" :aria-label="ariaLabel" :aria-describedby="ariaDescribedby || undefined" :disabled="disabled" :min="min || undefined" :max="max || undefined" @input="emitValue($event.target.value)" />
      <button v-if="clearable && modelValue" type="button" class="pm-filter-clear" :aria-label="`清空${ariaLabel}`" :disabled="disabled" @click.stop="clearInline"><X :size="13" /></button>
    </PlatformPickerFrame>
    <div v-else-if="isDateRange" v-bind="controlAttrs()" class="pm-filter-date-range" role="group" :aria-label="ariaLabel">
      <PlatformDatePicker :model-value="rangeStart" :disabled="disabled" placeholder="开始日期" :aria-label="`${ariaLabel}开始日期`" :aria-describedby="ariaDescribedby || undefined" :min="min" :max="rangeEnd || max" :size="size" :invalid="invalid" menu-width-class="pm-filter-menu" :menu-z-index="menuZIndex" @update:model-value="updateRange(0, $event)" />
      <span aria-hidden="true">至</span>
      <PlatformDatePicker :model-value="rangeEnd" :disabled="disabled" placeholder="结束日期" :aria-label="`${ariaLabel}结束日期`" :aria-describedby="ariaDescribedby || undefined" :min="rangeStart || min" :max="max" :size="size" :invalid="invalid" menu-width-class="pm-filter-menu" :menu-z-index="menuZIndex" @update:model-value="updateRange(1, $event)" />
    </div>
    <PlatformDatePicker v-bind="controlAttrs()" v-else-if="isDate" :model-value="String(modelValue || '')" :disabled="disabled" :placeholder="placeholder" :aria-label="ariaLabel" :aria-describedby="ariaDescribedby || undefined" :min="min" :max="max" :size="size" :invalid="invalid" menu-width-class="pm-filter-menu" :menu-z-index="menuZIndex" @update:model-value="updateDate" />
    <PlatformSearchSelect v-bind="controlAttrs()" v-else-if="isSearchSelect" :model-value="modelValue" :options="normalizedOptions" :selected-label="selectedLabel" :placeholder="placeholder" :search-placeholder="searchPlaceholder" :aria-label="ariaLabel" :aria-describedby="ariaDescribedby || undefined" :input-id="inputId || undefined" :disabled="disabled" :loading="loading" :error="error" :fetch-options="fetchOptions" :fetch-key="fetchKey" :option-disabled="optionDisabled" :free-value="freeValue" :clearable="clearable" :size="size" :invalid="invalid" menu-width-class="pm-filter-menu" :menu-z-index="menuZIndex" @update:model-value="emitValue" @retry="emit('retry')" />
    <PlatformTableFilterMenu v-else ref="tablePicker" toggle-on-click commit-on-select :model-value="modelValue" :options="normalizedOptions" :selected-label="selectedLabel" :placeholder="placeholder" :search-placeholder="searchPlaceholder" :aria-label="ariaLabel" :aria-describedby="ariaDescribedby || undefined" :input-id="inputId || undefined" :disabled="disabled" :multiple="isMultiple" :free-value="isFreeText" :searchable="(searchable ?? isFreeText) || isMultiple" :clearable="clearable" :loading="loading" :error="error" :fetch-options="fetchOptions" :fetch-key="fetchKey" :option-disabled="optionDisabled" :size="size" :invalid="invalid" menu-width-class="pm-filter-menu" :menu-z-index="menuZIndex" v-bind="controlAttrs()" @update:model-value="emit('update:modelValue', $event)" @change="emit('change', $event)" @retry="emit('retry')" />
  </ProcurementDisabledHint>
</template>
