<script setup>
import ProcurementFilterControl from "./ProcurementFilterControl.vue";
import ProcurementRangeFilter from "./ProcurementRangeFilter.vue";
import ProcurementDeliveryFilter from "./ProcurementDeliveryFilter.vue";

defineOptions({ inheritAttrs: false });

const props = defineProps({
  modelValue: { type: [String, Number, Boolean, Array, Object], default: "" },
  type: { type: String, default: "text" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "全部" },
  ariaLabel: { type: String, default: "表格筛选" },
  ariaDescribedby: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  disabledReason: { type: String, default: "" },
  multiple: { type: Boolean, default: false },
  freeValue: { type: Boolean, default: false },
  searchable: { type: Boolean, default: undefined },
  clearable: { type: Boolean, default: true },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  fetchOptions: { type: Function, default: null },
  fetchKey: { type: String, default: "" },
  optionDisabled: { type: Function, default: () => false },
  optionDisabledReason: { type: Function, default: null },
});

const emit = defineEmits(["update:modelValue", "change", "retry", "blocked"]);
</script>

<template>
  <div class="pm-table-filter" :class="{ 'is-disabled': disabled }">
    <ProcurementDeliveryFilter
      v-if="type === 'delivery'"
      v-bind="$attrs"
      :model-value="modelValue"
      :options="options"
      :fetch-options="fetchOptions"
      :fetch-key="fetchKey"
      :placeholder="placeholder"
      :aria-label="ariaLabel"
      :aria-describedby="ariaDescribedby"
      :disabled="disabled"
      :disabled-reason="disabledReason"
      :clearable="clearable"
      @update:model-value="emit('update:modelValue', $event)"
      @change="emit('change', $event)"
    />
    <ProcurementRangeFilter
      v-else-if="type === 'date-range' || type === 'number-range'"
      v-bind="$attrs"
      :model-value="modelValue"
      :type="type"
      :placeholder="placeholder"
      :aria-label="ariaLabel"
      :aria-describedby="ariaDescribedby"
      :disabled="disabled"
      :disabled-reason="disabledReason"
      :clearable="clearable"
      @update:model-value="emit('update:modelValue', $event)"
      @change="emit('change', $event)"
    />
    <ProcurementFilterControl
      v-else
      v-bind="{ ...$attrs, ...props }"
      size="compact"
      @update:model-value="emit('update:modelValue', $event)"
      @change="emit('change', $event)"
      @retry="emit('retry')"
      @blocked="emit('blocked', $event)"
    />
  </div>
</template>
