<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { CalendarDays, ChevronLeft, ChevronRight } from "@lucide/vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";

const props = defineProps({
  modelValue: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  placeholder: { type: String, default: "请选择日期" },
  ariaLabel: { type: String, default: "选择日期" },
  triggerLabel: { type: String, default: "" },
  ariaDescribedby: { type: String, default: "" },
  controlHeight: { type: String, default: "36px" },
  menuWidth: { type: String, default: "304px" },
  alignRight: { type: Boolean, default: false },
  min: { type: String, default: "" },
  max: { type: String, default: "" },
});

const emit = defineEmits(["change", "update:modelValue"]);

const rootRef = ref(null);
const panelRef = ref(null);
const open = ref(false);
const menuPosition = ref(null);
const today = new Date();
const todayValue = formatDateValue(today);
const viewYear = ref(today.getFullYear());
const viewMonth = ref(today.getMonth());
const pickerId = useId();
const weekdayLabels = ["一", "二", "三", "四", "五", "六", "日"];
const monthOptions = Array.from({ length: 12 }, (_, index) => index);

function parseDateValue(value) {
  const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]) - 1;
  const day = Number(match[3]);
  const date = new Date(year, month, day);
  if (date.getFullYear() !== year || date.getMonth() !== month || date.getDate() !== day) return null;
  return date;
}

function formatDateValue(date) {
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function formatChineseDate(value) {
  const date = parseDateValue(value);
  return date ? `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日` : "";
}

function dateIsDisabled(value) {
  return Boolean((props.min && value < props.min) || (props.max && value > props.max));
}

const selectedDate = computed(() => parseDateValue(props.modelValue));
const displayValue = computed(() => formatChineseDate(props.modelValue));
const yearOptions = computed(() => {
  const selectedYear = selectedDate.value?.getFullYear() || today.getFullYear();
  const start = Math.min(1970, selectedYear - 50, viewYear.value - 50);
  const end = Math.max(2100, selectedYear + 50, viewYear.value + 50);
  return Array.from({ length: end - start + 1 }, (_, index) => start + index);
});
const calendarDays = computed(() => {
  const firstOfMonth = new Date(viewYear.value, viewMonth.value, 1);
  const leadingDays = (firstOfMonth.getDay() + 6) % 7;
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(viewYear.value, viewMonth.value, index - leadingDays + 1);
    const value = formatDateValue(date);
    return {
      value,
      label: date.getDate(),
      currentMonth: date.getMonth() === viewMonth.value,
      selected: value === props.modelValue,
      today: value === todayValue,
      disabled: dateIsDisabled(value),
    };
  });
});
const menuStyle = computed(() => ({
  "--pd-date-menu-width": props.menuWidth,
  ...(menuPosition.value || {}),
}));

function syncViewToValue() {
  const date = selectedDate.value || today;
  viewYear.value = date.getFullYear();
  viewMonth.value = date.getMonth();
}

function updateMenuPosition() {
  if (!open.value || !rootRef.value || !panelRef.value) return;
  const rect = rootRef.value.getBoundingClientRect();
  const configuredWidth = String(props.menuWidth).match(/^(\d+(?:\.\d+)?)px$/);
  const width = Math.min(
    window.innerWidth - 16,
    Math.max(rect.width, configuredWidth ? Number(configuredWidth[1]) : rect.width),
  );
  const preferredLeft = props.alignRight ? rect.right - width : rect.left;
  const left = Math.min(Math.max(preferredLeft, 8), Math.max(8, window.innerWidth - width - 8));
  const panelHeight = panelRef.value.getBoundingClientRect().height;
  const spaceBelow = window.innerHeight - rect.bottom - 8;
  const spaceAbove = rect.top - 8;
  const openAbove = spaceBelow < panelHeight && spaceAbove > spaceBelow;
  const top = openAbove
    ? Math.max(8, rect.top - panelHeight - 6)
    : Math.min(rect.bottom + 6, Math.max(8, window.innerHeight - panelHeight - 8));
  menuPosition.value = {
    top: `${Math.round(top)}px`,
    left: `${Math.round(left)}px`,
    width: `${Math.round(width)}px`,
  };
}

function handleDocumentPointerDown(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !panelRef.value?.contains(event.target)
  ) closePicker();
}

function handleDocumentFocusIn(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !panelRef.value?.contains(event.target)
  ) closePicker();
}

function handleDocumentKeydown(event) {
  if (open.value && event.key === "Escape") {
    event.preventDefault();
    closePicker({ restoreFocus: true });
  }
}

function addOpenListeners() {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("focusin", handleDocumentFocusIn, true);
  document.addEventListener("keydown", handleDocumentKeydown, true);
  window.addEventListener("resize", updateMenuPosition);
  window.addEventListener("scroll", updateMenuPosition, true);
}

function removeOpenListeners() {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("focusin", handleDocumentFocusIn, true);
  document.removeEventListener("keydown", handleDocumentKeydown, true);
  window.removeEventListener("resize", updateMenuPosition);
  window.removeEventListener("scroll", updateMenuPosition, true);
}

async function openPicker() {
  if (props.disabled || open.value) return;
  syncViewToValue();
  open.value = true;
  addOpenListeners();
  await nextTick();
  updateMenuPosition();
  panelRef.value?.querySelector(".is-selected, .is-today, .pd-date-picker-day:not(:disabled)")?.focus();
}

function closePicker({ restoreFocus = false } = {}) {
  if (!open.value) return;
  open.value = false;
  menuPosition.value = null;
  removeOpenListeners();
  if (restoreFocus) nextTick(() => rootRef.value?.querySelector("button")?.focus());
}

function togglePicker() {
  if (open.value) closePicker();
  else openPicker();
}

function changeMonth(offset) {
  const date = new Date(viewYear.value, viewMonth.value + offset, 1);
  viewYear.value = date.getFullYear();
  viewMonth.value = date.getMonth();
  nextTick(updateMenuPosition);
}

function selectDate(value) {
  if (dateIsDisabled(value)) return;
  emit("update:modelValue", value);
  emit("change", value);
  closePicker({ restoreFocus: true });
}

function clearDate() {
  emit("update:modelValue", "");
  emit("change", "");
  closePicker({ restoreFocus: true });
}

watch(() => props.disabled, (disabled) => {
  if (disabled) closePicker();
});

watch(() => props.modelValue, () => {
  if (!open.value) syncViewToValue();
});

onBeforeUnmount(removeOpenListeners);
</script>

<template>
  <div
    ref="rootRef"
    class="pd-date-picker"
    :class="{ 'is-open': open, 'is-disabled': disabled }"
    :style="{ '--pd-date-control-height': controlHeight }"
  >
    <button
      type="button"
      class="pd-date-picker-control"
      :disabled="disabled"
      :aria-label="ariaLabel"
      :aria-describedby="ariaDescribedby || undefined"
      aria-haspopup="dialog"
      :aria-expanded="open"
      :aria-controls="pickerId"
      :title="displayValue || triggerLabel || placeholder"
      @click="togglePicker"
    >
      <span :class="{ 'is-placeholder': !displayValue }">{{ triggerLabel || displayValue || placeholder }}</span>
      <CalendarDays :size="15" aria-hidden="true" />
    </button>

    <Teleport to="body">
      <DevManagementLayerTransition kind="popover">
        <div
        v-if="open"
        :id="pickerId"
        ref="panelRef"
        class="pd-date-picker-panel"
        :style="menuStyle"
        role="dialog"
        :aria-label="`${ariaLabel}，${viewYear}年${viewMonth + 1}月`"
      >
        <header class="pd-date-picker-head">
          <button type="button" title="上个月" aria-label="上个月" @click="changeMonth(-1)"><ChevronLeft :size="16" /></button>
          <div class="pd-date-picker-period">
            <select v-model.number="viewYear" aria-label="选择年份">
              <option v-for="year in yearOptions" :key="year" :value="year">{{ year }}年</option>
            </select>
            <select v-model.number="viewMonth" aria-label="选择月份">
              <option v-for="month in monthOptions" :key="month" :value="month">{{ month + 1 }}月</option>
            </select>
          </div>
          <button type="button" title="下个月" aria-label="下个月" @click="changeMonth(1)"><ChevronRight :size="16" /></button>
        </header>

        <div class="pd-date-picker-week" aria-hidden="true">
          <span v-for="weekday in weekdayLabels" :key="weekday">{{ weekday }}</span>
        </div>
        <div class="pd-date-picker-grid" role="grid">
          <button
            v-for="day in calendarDays"
            :key="day.value"
            type="button"
            class="pd-date-picker-day"
            :class="{ 'is-outside': !day.currentMonth, 'is-selected': day.selected, 'is-today': day.today }"
            :disabled="day.disabled"
            :aria-label="formatChineseDate(day.value)"
            :aria-selected="day.selected"
            @click="selectDate(day.value)"
          >{{ day.label }}</button>
        </div>

        <footer class="pd-date-picker-foot">
          <button type="button" :disabled="!modelValue" @click="clearDate">清空</button>
          <button type="button" :disabled="dateIsDisabled(todayValue)" @click="selectDate(todayValue)">今天</button>
        </footer>
        </div>
      </DevManagementLayerTransition>
    </Teleport>
  </div>
</template>

<style scoped>
.pd-date-picker {
  width: 100%;
  min-width: 0;
}

.pd-date-picker-control {
  display: flex;
  width: 100%;
  height: var(--pd-date-control-height);
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  border: 1px solid #c7d2dc;
  border-radius: 6px;
  outline: 0;
  background: #fff;
  padding: 0 10px;
  color: #334155;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  text-align: left;
}

.pd-date-picker-control:hover:not(:disabled) { border-color: #9fb7d2; }
.pd-date-picker.is-open .pd-date-picker-control { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-date-picker-control:focus-visible { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.pd-date-picker-control:disabled { background: #f1f5f9; color: #94a3b8; cursor: not-allowed; }
.pd-date-picker-control span { min-width: 0; flex: 1; overflow: hidden; font-variant-numeric: tabular-nums; text-overflow: ellipsis; white-space: nowrap; }
.pd-date-picker-control span.is-placeholder { color: #a0adbc; font-weight: 500; }
.pd-date-picker-control svg { flex: 0 0 auto; color: #687386; }

.pd-date-picker-panel {
  position: fixed;
  z-index: 1800;
  width: min(var(--pd-date-menu-width), calc(100vw - 16px));
  border: 1px solid #d5dee8;
  border-radius: 8px;
  background: #fff;
  padding: 10px;
  box-shadow: 0 14px 34px rgb(15 23 42 / 18%);
}

.pd-date-picker-head {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr) 32px;
  align-items: center;
  gap: 8px;
  padding-bottom: 9px;
  border-bottom: 1px solid #edf1f5;
}

.pd-date-picker-head > button {
  display: inline-flex;
  width: 32px;
  height: 32px;
  align-items: center;
  justify-content: center;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: #526173;
  cursor: pointer;
}

.pd-date-picker-head > button:hover { border-color: #dbe5ef; background: #f5f8fc; color: #246bfe; }
.pd-date-picker-period { display: flex; min-width: 0; align-items: center; justify-content: center; gap: 5px; }
.pd-date-picker-period select { height: 30px; min-width: 0; border: 1px solid #dbe5ef; border-radius: 6px; outline: 0; background: #fff; padding: 0 7px; color: #334155; font-size: 12px; font-weight: 750; cursor: pointer; }
.pd-date-picker-period select:first-child { width: 92px; }
.pd-date-picker-period select:last-child { width: 70px; }
.pd-date-picker-period select:focus { border-color: #246bfe; box-shadow: 0 0 0 2px rgb(36 107 254 / 12%); }

.pd-date-picker-week,
.pd-date-picker-grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); }
.pd-date-picker-week { margin-top: 8px; }
.pd-date-picker-week span { display: flex; height: 27px; align-items: center; justify-content: center; color: #8491a2; font-size: 11px; font-weight: 700; }
.pd-date-picker-grid { gap: 2px; }
.pd-date-picker-day { aspect-ratio: 1; min-width: 0; border: 1px solid transparent; border-radius: 6px; background: transparent; color: #334155; cursor: pointer; font-size: 12px; font-weight: 650; }
.pd-date-picker-day:hover:not(:disabled):not(.is-selected) { border-color: #bfd1ff; background: #f2f6ff; color: #1f57c9; }
.pd-date-picker-day.is-outside { color: #b5bfcb; font-weight: 500; }
.pd-date-picker-day.is-today:not(.is-selected) { border-color: #9fbbff; color: #246bfe; }
.pd-date-picker-day.is-selected { border-color: #246bfe; background: #246bfe; color: #fff; }
.pd-date-picker-day:disabled { color: #d8dee6; cursor: not-allowed; text-decoration: line-through; }
.pd-date-picker-day:focus-visible { outline: 2px solid rgb(36 107 254 / 42%); outline-offset: 1px; }

.pd-date-picker-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 9px; border-top: 1px solid #edf1f5; padding-top: 9px; }
.pd-date-picker-foot button { border: 0; background: transparent; padding: 4px 5px; color: #246bfe; cursor: pointer; font-size: 11px; font-weight: 700; }
.pd-date-picker-foot button:hover:not(:disabled) { color: #174ed9; text-decoration: underline; }
.pd-date-picker-foot button:disabled { color: #b8c2cf; cursor: not-allowed; }
</style>
