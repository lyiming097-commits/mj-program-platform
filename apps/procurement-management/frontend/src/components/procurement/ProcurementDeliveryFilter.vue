<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed, ref, useId, watch } from "vue";
import { PlatformPickerFrame } from "@platform-ui";
import ProcurementFilterControl from "./ProcurementFilterControl.vue";
import { hasOpenChildPicker } from "@platform-ui/picker-dom.js";
import { rangeError, rangeValue } from "../../domain/filter-ranges.js";
import { useRangeFilterPopover } from "../../composables/useRangeFilterPopover.js";

const props = defineProps({
  modelValue: { type: [Array, Object, String], default: "" },
  options: { type: Array, default: () => [] },
  fetchOptions: Function,
  fetchKey: String,
  placeholder: String,
  ariaLabel: String,
  ariaDescribedby: String,
  disabled: Boolean,
  disabledReason: { type: String, default: "" },
  clearable: { type: Boolean, default: true },
});
const emit = defineEmits(["update:modelValue", "change"]);
const root = ref(null), panel = ref(null), trigger = ref(null);
const setTrigger = frame => { trigger.value = frame?.$el || null; };
const id = useId(), triggerId = `${id}-delivery-trigger`, panelId = `${id}-delivery-panel`;
const draft = ref({ mode: "status", status: "", min: "", max: "" });
const appliedRange = computed(() => rangeValue(props.modelValue, "number-range"));
const hasRange = computed(() => Object.values(appliedRange.value).some(value => value !== ""));
const active = computed(() => typeof props.modelValue === "string" ? Boolean(props.modelValue) : hasRange.value);
const summary = computed(() => {
  if (!active.value) return props.placeholder;
  if (typeof props.modelValue === "string") return props.options.find(option => option.value === props.modelValue)?.label || props.modelValue;
  const { min, max } = appliedRange.value;
  if (min !== "" && max !== "") return `${min} 至 ${max}`;
  return min !== "" ? `≥ ${min}` : `≤ ${max}`;
});
const error = computed(() => draft.value.mode === "range" ? rangeError(draft.value, "number-range") : "");
const { open, position, toggle, close } = useRangeFilterPopover({
  root, panel, trigger, disabled: () => props.disabled,
  reset: () => { draft.value = { mode: hasRange.value ? "range" : "status", status: typeof props.modelValue === "string" ? props.modelValue : "", ...appliedRange.value }; },
});
function commit(value) {
  if (props.disabled) return;
  emit("update:modelValue", value);
  emit("change", value);
  close(true);
}
function apply() {
  if (!error.value) commit(draft.value.mode === "status" ? draft.value.status : rangeValue(draft.value, "number-range"));
}
function enter(event) {
  if (hasOpenChildPicker(panel.value)) return;
  if (draft.value.mode === "range" && event.target.tagName === "INPUT") { event.preventDefault(); apply(); }
}
watch(() => props.disabled, value => { if (value) close(); });
</script>

<template>
  <div ref="root" class="pm-range-filter pm-filter-scope">
    <ProcurementDisabledHint :disabled="disabled" :reason="disabledReason || '当前筛选条件不可用，请先等待数据加载完成。'"><PlatformPickerFrame :id="triggerId" :ref="setTrigger" as="button" size="compact" chevron :expanded="open" :selected="active" class="pm-range-filter-trigger" :class="{ 'is-active': active, 'is-open': open }" type="button" :aria-label="ariaLabel" :aria-describedby="ariaDescribedby || undefined" :aria-controls="panelId" :aria-expanded="open" aria-haspopup="dialog" :disabled="disabled" :title="summary" @click="toggle" @keydown.down.prevent="!open && toggle()"><span>{{ summary }}</span></PlatformPickerFrame></ProcurementDisabledHint>
    <Teleport to="body">
      <section v-if="open" :id="panelId" ref="panel" class="pm-range-filter-panel pm-filter-scope" :style="position" role="dialog" :aria-label="placeholder" :data-platform-picker-trigger="triggerId" @keydown.enter="enter">
        <strong>{{ placeholder }}</strong>
        <div class="pm-delivery-filter-modes" role="group" aria-label="交期筛选方式">
          <button type="button" :aria-pressed="draft.mode === 'status'" @click="draft.mode = 'status'">按状态</button>
          <button type="button" :aria-pressed="draft.mode === 'range'" @click="draft.mode = 'range'">按天数</button>
        </div>
        <ProcurementFilterControl type="search-select" v-validation-field="{ key: 'status', value: draft.status }" v-if="draft.mode === 'status'" v-model="draft.status" :options="options" :fetch-options="fetchOptions" :fetch-key="fetchKey" :selected-label="draft.status" placeholder="全部交期状态" search-placeholder="搜索交期状态" aria-label="交期状态" :menu-z-index="Number(position.zIndex || 90) + 1" size="compact" />
        <template v-else>
          <p class="pm-delivery-filter-hint">单位：天；正数为剩余，负数为逾期。</p>
          <div class="pm-range-filter-fields">
            <label v-for="(label, key) in { min: '最小值', max: '最大值' }" :key="key"><span>{{ label }}</span><PlatformPickerFrame size="compact" :invalid="Boolean(error)"><input class="platform-picker-trigger" v-validation-field="{ key: key, value: draft[key] }" v-model="draft[key]" type="text" inputmode="decimal" :aria-label="label" :aria-invalid="Boolean(error)" :aria-describedby="error ? `${id}-error` : undefined" placeholder="不限" /></PlatformPickerFrame></label>
          </div>
        </template>
        <p v-if="error" :id="`${id}-error`" class="pm-range-filter-error" role="alert">{{ error }}</p>
        <footer><button v-if="clearable" type="button" class="pm-link-button" @click="commit('')">清空</button><span></span><button type="button" class="pm-button pm-small" @click="close(true)">取消</button><ProcurementDisabledHint :disabled="Boolean(error)" :reason="error"><button type="button" class="pm-button pm-primary pm-small" :disabled="Boolean(error)" @click="apply">应用</button></ProcurementDisabledHint></footer>
      </section>
    </Teleport>
  </div>
</template>

<style scoped src="./filter-popover.css"></style>
<style scoped>
.pm-delivery-filter-modes { display: flex; gap: 6px; margin-bottom: 10px; }
.pm-delivery-filter-modes button { flex: 1; height: 28px; border: 1px solid var(--mj-border); border-radius: 6px; background: #fff; color: var(--mj-body); cursor: pointer; }
.pm-delivery-filter-modes button[aria-pressed="true"] { border-color: var(--mj-filter-hover-border); color: var(--mj-filter-selected-text); background: var(--mj-filter-selected-surface); }
.pm-delivery-filter-modes button:focus-visible { outline: 0; box-shadow: var(--mj-filter-focus-ring); }
.pm-delivery-filter-hint { margin: 0 0 8px; color: var(--mj-muted); }
</style>
