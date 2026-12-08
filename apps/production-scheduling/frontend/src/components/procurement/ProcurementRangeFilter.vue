<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed, ref, useId, watch } from "vue";
import { ChevronDown } from "@lucide/vue";
import { PlatformDatePicker, PlatformPickerFrame } from "@platform-ui";
import { hasOpenChildPicker } from "@platform-ui/picker-dom.js";
import { rangeError, rangeValue } from "../../domain/filter-ranges.js";
import { useRangeFilterPopover } from "../../composables/useRangeFilterPopover.js";

const props = defineProps({
  modelValue: { type: [Array, Object, String], default: "" },
  type: { type: String, required: true },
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
const id = useId(), triggerId = `${id}-range-trigger`, panelId = `${id}-range-panel`;
const draft = ref({});
const numeric = computed(() => props.type === "number-range");
const keys = computed(() => numeric.value ? ["min", "max"] : ["from", "to"]);
const labels = computed(() => numeric.value ? ["最小值", "最大值"] : ["开始日期", "结束日期"]);
const applied = computed(() => rangeValue(props.modelValue, props.type));
const active = computed(() => Object.values(applied.value).some(value => value !== ""));
const summary = computed(() => {
  if (!active.value) return props.placeholder;
  const [from, to] = keys.value.map(key => applied.value[key]);
  if (from !== "" && to !== "") return `${from} 至 ${to}`;
  return from !== "" ? `${numeric.value ? "≥ " : "自 "}${from}` : `${numeric.value ? "≤ " : "截至 "}${to}`;
});
const error = computed(() => rangeError(draft.value, props.type));
const { open, position, toggle, close } = useRangeFilterPopover({
  root, panel, trigger, disabled: () => props.disabled,
  reset: () => { draft.value = { ...applied.value }; },
});
function commit(value) {
  if (props.disabled) return;
  emit("update:modelValue", value);
  emit("change", value);
  close(true);
}
function apply() { if (!error.value) commit({ ...draft.value }); }
function clear() { if (props.clearable) commit(rangeValue("", props.type)); }
function enter(event) {
  if (hasOpenChildPicker(panel.value)) return;
  if (event.target.tagName === "INPUT") { event.preventDefault(); apply(); }
}
watch(() => props.disabled, value => { if (value) close(); });
</script>

<template>
  <div ref="root" class="pm-range-filter pm-filter-scope">
    <ProcurementDisabledHint :disabled="disabled" :reason="disabledReason || '当前筛选条件不可用，请先等待数据加载完成。'"><PlatformPickerFrame :id="triggerId" :ref="setTrigger" as="button" size="compact" :selected="active" class="pm-range-filter-trigger" :class="{ 'is-active': active, 'is-open': open }" type="button" :aria-label="ariaLabel" :aria-describedby="ariaDescribedby || undefined" :aria-controls="panelId" :aria-expanded="open" aria-haspopup="dialog" :disabled="disabled" :title="summary" @click="toggle" @keydown.down.prevent="!open && toggle()"><span>{{ summary }}</span><ChevronDown :size="14" aria-hidden="true"/></PlatformPickerFrame></ProcurementDisabledHint>
    <Teleport to="body">
      <section v-if="open" :id="panelId" ref="panel" class="pm-range-filter-panel pm-filter-scope" :style="position" role="dialog" :aria-label="placeholder" :data-platform-picker-trigger="triggerId" @keydown.enter="enter">
        <strong>{{ placeholder }}</strong>
        <div class="pm-range-filter-fields">
          <label v-for="(key, index) in keys" :key="key"><span>{{ labels[index] }}</span>
            <PlatformPickerFrame v-if="numeric" size="compact" :invalid="Boolean(error)"><input class="platform-picker-trigger" v-validation-field="{ key: key, value: draft[key] }" v-model="draft[key]" type="text" inputmode="decimal" :aria-label="labels[index]" :aria-invalid="Boolean(error)" :aria-describedby="error ? `${id}-error` : undefined" placeholder="不限" /></PlatformPickerFrame>
            <PlatformDatePicker v-validation-field="{ key: key, value: draft[key] }" v-else v-model="draft[key]" :placeholder="labels[index]" :aria-label="labels[index]" :menu-z-index="Number(position.zIndex || 90) + 1" size="compact" menu-width-class="pm-filter-menu" />
          </label>
        </div>
        <p v-if="error" :id="`${id}-error`" class="pm-range-filter-error" role="alert">{{ error }}</p>
        <footer><button v-if="clearable" type="button" class="pm-link" @click="clear">清空</button><span></span><button type="button" class="pm-button pm-small" @click="close(true)">取消</button><ProcurementDisabledHint :disabled="Boolean(error)" :reason="error"><button type="button" class="pm-button pm-primary pm-small" :disabled="Boolean(error)" @click="apply">应用</button></ProcurementDisabledHint></footer>
      </section>
    </Teleport>
  </div>
</template>

<style scoped src="./filter-popover.css"></style>
