<script setup>
// App-local adaptation of the platform template's draft table-filter interaction.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId } from "vue";
import { ChevronDown, X } from "@lucide/vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import FilterCountBadge from "./product-development/FilterCountBadge.vue";
import { statisticsFilterError } from "./mall-statistics.js";

const props = defineProps({
  label: { type: String, required: true }, field: { type: String, required: true },
  modelValue: { type: [Array, Object], required: true }, options: { type: Array, default: () => [] },
  resultCount: { type: Number, default: null },
  facet: { type: Object, default: null },
  countsLoading: Boolean, countsError: Boolean,
  date: { type: Boolean, default: false }, searchable: { type: Boolean, default: false },
});
const emit = defineEmits(["change", "open"]);
const root = ref(null), trigger = ref(null), menu = ref(null), search = ref(null);
const open = ref(false), query = ref(""), draft = ref([]), range = ref({ from: "", to: "" }), error = ref("");
const style = ref({}), id = `statistics-filter-${useId()}`;
let frame = 0;
const selected = computed(() => props.date ? Boolean(props.modelValue.from || props.modelValue.to) : props.modelValue.length > 0);
const selectedText = computed(() => props.date ? [props.modelValue.from || "不限", props.modelValue.to || "不限"].join(" 至 ")
  : props.modelValue.map(value => props.options.find(option => option.value === value)?.label || value).join("、"));
const options = computed(() => {
  // Keep selected historical/invalid URL values removable even before data loads.
  const items = [...props.options];
  if (!props.date) for (const value of props.modelValue) {
    if (!items.some(item => item.value === value)) items.push({ value, label: value });
  }
  return items;
});
const filtered = computed(() => options.value.filter(item => !query.value || matchesDirectorySearchKeyword(query.value, {
  names: [item.name, item.label], ids: [item.value], pinyin: [item.pinyin], pinyinInitials: [item.pinyinInitials],
})));

function position() {
  if (!open.value || !trigger.value || !menu.value) return;
  const anchor = trigger.value.getBoundingClientRect();
  const viewport = window.visualViewport;
  const left = (viewport?.offsetLeft || 0) + 8, top = (viewport?.offsetTop || 0) + 8;
  const right = left + (viewport?.width || innerWidth) - 16, bottom = top + (viewport?.height || innerHeight) - 16;
  const width = Math.min(300, right - left);
  const below = Math.max(0, bottom - anchor.bottom - 5), above = Math.max(0, anchor.top - top - 5);
  const upwards = below < 310 && above > below;
  const height = Math.min(390, upwards ? above : below);
  style.value = { width: `${width}px`, maxHeight: `${height}px`,
    left: `${Math.max(left, Math.min(anchor.left, right - width))}px`,
    top: upwards ? `${Math.max(top, anchor.top - Math.min(menu.value.scrollHeight, height) - 5)}px` : `${Math.max(top, anchor.bottom + 5)}px` };
}
function schedulePosition(event) {
  if (!open.value || menu.value?.contains(event?.target)) return;
  cancelAnimationFrame(frame); frame = requestAnimationFrame(position);
}
async function show() {
  if (open.value) { close({ apply: true, focus: true }); return; }
  emit("open");
  draft.value = props.date ? [] : [...props.modelValue];
  range.value = props.date ? { ...props.modelValue } : { from: "", to: "" };
  query.value = ""; error.value = ""; open.value = true;
  await nextTick(); position();
  (search.value || menu.value?.querySelector("input, button"))?.focus({ preventScroll: true });
}
function commit() {
  if (props.date) {
    const prefix = props.field === "submitted" ? "submitted" : "handled";
    error.value = statisticsFilterError({ [`${prefix}From`]: range.value.from, [`${prefix}To`]: range.value.to });
    if (error.value) { nextTick(position); return false; }
    if (range.value.from !== props.modelValue.from || range.value.to !== props.modelValue.to) emit("change", { ...range.value });
  } else {
    if (draft.value.length !== props.modelValue.length || draft.value.some(value => !props.modelValue.includes(value))) emit("change", [...draft.value]);
  }
  return true;
}
function close({ apply = false, focus = false } = {}) {
  if (!open.value || (apply && !commit())) return;
  open.value = false;
  if (focus) trigger.value?.focus({ preventScroll: true });
}
function clear() {
  close(); emit("change", props.date ? { from: "", to: "" } : []);
  trigger.value?.focus({ preventScroll: true });
}
function toggle(value) {
  draft.value = draft.value.includes(value) ? draft.value.filter(item => item !== value) : [...draft.value, value];
}
function outside(event) {
  if (open.value && !root.value?.contains(event.target) && !menu.value?.contains(event.target)) close({ apply: !props.date, focus: true });
}
function keyboard(event) {
  if (!open.value) return;
  if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); close({ focus: true }); }
}
function move(event) {
  const elements = [...menu.value.querySelectorAll("input[type=checkbox]")];
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key) || !elements.length) return;
  event.preventDefault();
  const current = elements.indexOf(document.activeElement);
  const index = event.key === "Home" ? 0 : event.key === "End" ? elements.length - 1
    : current < 0 ? (event.key === "ArrowDown" ? 0 : elements.length - 1)
      : (current + (event.key === "ArrowDown" ? 1 : -1) + elements.length) % elements.length;
  elements[index]?.focus(); elements[index]?.scrollIntoView({ block: "nearest" });
}
onMounted(() => {
  document.addEventListener("pointerdown", outside, true); window.addEventListener("keydown", keyboard, true);
  window.addEventListener("scroll", schedulePosition, true); window.addEventListener("resize", schedulePosition);
  window.visualViewport?.addEventListener("resize", schedulePosition);
});
onBeforeUnmount(() => {
  cancelAnimationFrame(frame); document.removeEventListener("pointerdown", outside, true);
  window.removeEventListener("keydown", keyboard, true); window.removeEventListener("scroll", schedulePosition, true);
  window.removeEventListener("resize", schedulePosition); window.visualViewport?.removeEventListener("resize", schedulePosition);
});
defineExpose({ close });
</script>

<template>
  <div ref="root" class="table-filter" :class="{ selected }">
    <button ref="trigger" type="button" class="table-filter-trigger" :aria-label="`${label}筛选`" aria-haspopup="dialog"
      :aria-describedby="`${id}-result`" :aria-expanded="open" :aria-controls="id" :title="selected ? `${label}：${selectedText}` : `${label}：不限`"
      :data-ai-action="`statistics.filter.${field}.open`" @click="show">
      <span>{{ label }}<small v-if="selected">{{ date ? '已筛选' : modelValue.length }}</small></span><FilterCountBadge :count="resultCount" unit="条提议" :loading="countsLoading" :error="countsError" :description-id="`${id}-result`" /><ChevronDown aria-hidden="true" />
    </button>
    <button v-if="selected" type="button" class="table-filter-clear" :aria-label="`清除${label}筛选`"
      :data-ai-action="`statistics.filter.${field}.clear`" @click="clear"><X aria-hidden="true" /></button>
    <Teleport to="body">
      <div v-if="open" :id="id" ref="menu" class="table-filter-menu" role="dialog" :aria-label="`${label}筛选菜单`" :style="style" @keydown="!date && move($event)">
        <template v-if="date">
          <div class="table-filter-dates">
            <label>{{ label }}开始日期<input v-model="range.from" type="date" :aria-label="`${label}开始日期`" :aria-invalid="!!error" :aria-describedby="error ? `${id}-error` : `${id}-note`" /></label>
            <label>{{ label }}结束日期<input v-model="range.to" type="date" :aria-label="`${label}结束日期`" :aria-invalid="!!error" :aria-describedby="error ? `${id}-error` : `${id}-note`" /></label>
            <p :id="`${id}-note`">北京时间，包含首尾日期；可只填写一端。</p>
            <p v-if="error" :id="`${id}-error`" class="table-filter-error" role="alert">{{ error }}</p>
          </div>
        </template>
        <template v-else>
          <input v-if="searchable" ref="search" v-model="query" type="search" class="table-filter-search" :aria-label="`搜索${label}`" placeholder="搜索姓名、ID或拼音" />
          <div class="table-filter-tools"><button type="button" @click="draft = options.map(item => item.value)">全选</button><button type="button" @click="draft = []">清空</button></div>
          <div class="table-filter-options" role="group" :aria-label="`${label}候选`">
            <label v-for="item in filtered" :key="item.value" :class="{ checked: draft.includes(item.value) }">
              <input type="checkbox" :aria-describedby="`${id}-count-${encodeURIComponent(item.value)}`" :checked="draft.includes(item.value)" :value="item.value" @change="toggle(item.value)" @keydown.enter.prevent="toggle(item.value)" /><span>{{ item.label }}</span><FilterCountBadge :count="facet ? facet.values[item.value] || 0 : null" unit="条提议" :loading="countsLoading" :error="countsError" :description-id="`${id}-count-${encodeURIComponent(item.value)}`" />
            </label>
            <p v-if="!filtered.length">{{ query ? '无匹配选项' : '暂无候选，可清空已选条件或重试加载' }}</p>
          </div>
        </template>
        <footer class="table-filter-footer">
          <button type="button" @click="close({ focus: true })">取消</button>
          <button type="button" class="primary" :data-ai-action="`statistics.filter.${field}.apply`" @click="close({ apply: true, focus: true })">完成</button>
        </footer>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.table-filter { display: flex; align-items: center; border: 1px solid #dbe3ee; border-radius: 8px; background: linear-gradient(#fff, #f8fafc); min-width: 104px; }
.table-filter.selected { border-color: #bfdbfe; background: #eff6ff; color: #2563eb; }
.table-filter-trigger { display: flex; flex: 1; align-items: center; justify-content: space-between; gap: 8px; min-height: 30px; padding: 4px 8px; font: inherit; color: inherit; background: none; border: 0; cursor: pointer; white-space: nowrap; }
.table-filter-trigger span { display: flex; gap: 5px; align-items: center; }
.table-filter-trigger small { font-size: 10px; font-weight: 400; }
.table-filter svg { height: 12px; width: 12px; }
.table-filter-clear { display: flex; align-items: center; justify-content: center; min-height: 30px; width: 24px; background: none; border: 0; cursor: pointer; color: #64748b; }
.table-filter-menu { position: fixed; display: flex; flex-direction: column; z-index: var(--mj-layer-menu, 1000); padding: 8px; overflow: auto; box-sizing: border-box; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; box-shadow: 0 10px 30px rgb(15 23 42 / 14%); color: #475569; font-family: inherit; font-size: 12px; font-weight: 400; }
.table-filter-menu input[type=search], .table-filter-menu input[type=date] { width: 100%; min-height: 32px; box-sizing: border-box; border: 1px solid #cbd5e1; border-radius: 6px; padding: 4px 8px; background: #fff; color: #202938; font: inherit; }
.table-filter-tools { display: flex; justify-content: space-between; padding: 8px 4px; flex-shrink: 0; }
.table-filter-tools button { color: #2563eb; border: 0; background: none; cursor: pointer; }
.table-filter-options { min-height: 0; overflow: auto; }
.table-filter-options label { display: flex; align-items: center; gap: 8px; padding: 7px 8px; cursor: pointer; border-radius: 4px; overflow-wrap: anywhere; }
.table-filter-options label:hover, .table-filter-options label.checked { background: #eff6ff; }
.table-filter-options input { accent-color: #2563eb; flex-shrink: 0; }
.table-filter-options p, .table-filter-dates p { padding: 8px 4px; color: #64748b; }
.table-filter-dates label { display: flex; flex-direction: column; gap: 6px; margin: 6px 0 12px; }
.table-filter-dates .table-filter-error { color: #b91c1c; }
.table-filter-footer { display: flex; justify-content: flex-end; gap: 8px; flex-shrink: 0; padding-top: 8px; margin-top: 6px; border-top: 1px solid #e2e8f0; }
.table-filter-footer button { min-height: 30px; padding: 4px 12px; border: 1px solid #e2e8f0; border-radius: 6px; background: #fff; font: inherit; cursor: pointer; }
.table-filter-footer .primary { border-color: #2563eb; background: #2563eb; color: #fff; }
button:focus-visible, input:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
</style>
