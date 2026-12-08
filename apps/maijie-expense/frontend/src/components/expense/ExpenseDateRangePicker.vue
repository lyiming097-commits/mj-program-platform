<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, shallowRef, useTemplateRef, watch } from "vue";
import { CalendarDays, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, X } from "lucide-vue-next";

import { addMonths, calendarDays, formatLocalDate, monthLabel, monthStart, orderedRange, parseLocalDate } from "@/utils/dateRange";

const props = defineProps({
  ariaLabel: { type: String, default: "日期范围" },
  disabled: { type: Boolean, default: false },
  min: { type: String, default: "" },
  max: { type: String, default: "" },
});
const emit = defineEmits(["change"]);
const start = defineModel("start", { default: "" });
const end = defineModel("end", { default: "" });
const root = useTemplateRef("root");
const trigger = useTemplateRef("trigger");
const panel = useTemplateRef("panel");
const open = shallowRef(false);
const hoverDate = shallowRef("");
const leftMonth = shallowRef(monthStart(parseLocalDate(start.value) || new Date()));
const panelStyle = shallowRef({});
const weekdays = ["日", "一", "二", "三", "四", "五", "六"];
const today = formatLocalDate(new Date());

const rightMonth = computed(() => addMonths(leftMonth.value, 1));
const hasRange = computed(() => Boolean(start.value || end.value));
const choosingEnd = computed(() => Boolean(start.value && !end.value));

function decoratedDays(month) {
  const provisionalEnd = end.value || (choosingEnd.value ? hoverDate.value : "");
  const [rangeStart, rangeEnd] = orderedRange(start.value, provisionalEnd);
  return calendarDays(month).map((day) => ({
    ...day,
    disabled: Boolean((props.min && day.iso < props.min) || (props.max && day.iso > props.max)),
    rangeStart: day.iso === rangeStart,
    rangeEnd: Boolean(rangeEnd) && day.iso === rangeEnd,
    inRange: Boolean(rangeStart && rangeEnd && day.iso >= rangeStart && day.iso <= rangeEnd),
    today: day.iso === today,
  }));
}

const leftCalendar = computed(() => decoratedDays(leftMonth.value));
const rightCalendar = computed(() => decoratedDays(rightMonth.value));

function updatePosition() {
  if (!open.value || !trigger.value) return;
  const rect = trigger.value.getBoundingClientRect();
  const padding = 8;
  const width = Math.min(580, window.innerWidth - padding * 2);
  const left = Math.min(Math.max(padding, rect.left), window.innerWidth - width - padding);
  const measuredHeight = panel.value?.offsetHeight || (window.innerWidth < 580 ? 590 : 312);
  const roomBelow = window.innerHeight - rect.bottom - padding;
  const roomAbove = rect.top - padding;
  const placeAbove = roomBelow < Math.min(measuredHeight, 260) && roomAbove > roomBelow;
  const maxHeight = Math.max(220, Math.min(measuredHeight, (placeAbove ? roomAbove : roomBelow) - 8));
  const top = placeAbove ? Math.max(padding, rect.top - Math.min(measuredHeight, maxHeight) - 7) : rect.bottom + 7;
  panelStyle.value = { left: `${left}px`, top: `${top}px`, width: `${width}px`, maxHeight: `${maxHeight}px` };
}

async function openPicker() {
  if (props.disabled || open.value) return;
  leftMonth.value = monthStart(parseLocalDate(start.value) || parseLocalDate(end.value) || new Date());
  open.value = true;
  await nextTick();
  updatePosition();
}

function closePicker({ focus = false } = {}) {
  if (!open.value) return;
  open.value = false;
  hoverDate.value = "";
  if (focus) nextTick(() => trigger.value?.focus());
}

function selectDate(day) {
  if (day.disabled) return;
  if (!start.value || end.value) {
    start.value = day.iso;
    end.value = "";
    hoverDate.value = day.iso;
    return;
  }
  [start.value, end.value] = orderedRange(start.value, day.iso);
  emit("change", { start: start.value, end: end.value });
  closePicker({ focus: true });
}

function clearRange() {
  start.value = "";
  end.value = "";
  hoverDate.value = "";
  emit("change", { start: "", end: "" });
}

function moveMonth(amount) {
  leftMonth.value = addMonths(leftMonth.value, amount);
  nextTick(updatePosition);
}

function handleDocumentPointer(event) {
  if (!open.value || root.value?.contains(event.target) || panel.value?.contains(event.target)) return;
  closePicker();
}

function handleKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    closePicker({ focus: true });
  } else if (["Enter", " ", "ArrowDown"].includes(event.key) && !open.value) {
    event.preventDefault();
    openPicker();
  }
}

function handleViewportChange() {
  if (open.value) updatePosition();
}

watch(() => props.disabled, (disabled) => disabled && closePicker());
onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointer, true);
  window.addEventListener("resize", handleViewportChange);
  window.addEventListener("scroll", handleViewportChange, true);
});
onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointer, true);
  window.removeEventListener("resize", handleViewportChange);
  window.removeEventListener("scroll", handleViewportChange, true);
});
</script>

<template>
  <div ref="root" class="expense-range-picker" :class="{ 'expense-range-picker-open': open, 'expense-range-picker-disabled': disabled }">
    <button ref="trigger" type="button" class="expense-range-trigger" :disabled="disabled" :aria-label="ariaLabel" aria-haspopup="dialog" :aria-expanded="open" @click="open ? closePicker() : openPicker()" @keydown="handleKeydown">
      <CalendarDays class="expense-range-calendar-icon" aria-hidden="true" />
      <span class="expense-range-value" :class="{ 'expense-range-placeholder': !start }">{{ start || "年 / 月 / 日" }}</span>
      <span class="expense-range-separator">至</span>
      <span class="expense-range-value" :class="{ 'expense-range-placeholder': !end }">{{ end || "年 / 月 / 日" }}</span>
    </button>
    <button v-if="hasRange" type="button" class="expense-range-clear" aria-label="清除日期范围" title="清除日期范围" @click.stop="clearRange"><X aria-hidden="true" /></button>

    <Teleport to="body">
      <Transition name="expense-range-panel">
        <section v-if="open" ref="panel" class="expense-range-panel" :style="panelStyle" role="dialog" aria-modal="false" aria-label="双月日期范围" @click.stop>
          <div class="expense-range-calendars">
            <section v-for="(calendar, calendarIndex) in [{ month: leftMonth, days: leftCalendar }, { month: rightMonth, days: rightCalendar }]" :key="calendarIndex" class="expense-calendar" :class="calendarIndex ? 'expense-calendar-right' : ''">
              <header class="expense-calendar-header">
                <span class="expense-calendar-nav-group">
                  <button v-if="calendarIndex === 0" type="button" aria-label="上一年" title="上一年" @click="moveMonth(-12)"><ChevronsLeft /></button>
                  <button v-if="calendarIndex === 0" type="button" aria-label="上个月" title="上个月" @click="moveMonth(-1)"><ChevronLeft /></button>
                </span>
                <strong>{{ monthLabel(calendar.month) }}</strong>
                <span class="expense-calendar-nav-group">
                  <button v-if="calendarIndex === 1" type="button" aria-label="下个月" title="下个月" @click="moveMonth(1)"><ChevronRight /></button>
                  <button v-if="calendarIndex === 1" type="button" aria-label="下一年" title="下一年" @click="moveMonth(12)"><ChevronsRight /></button>
                </span>
              </header>
              <div class="expense-calendar-weekdays"><span v-for="weekday in weekdays" :key="weekday">{{ weekday }}</span></div>
              <div class="expense-calendar-days">
                <button
                  v-for="day in calendar.days"
                  :key="day.iso"
                  type="button"
                  :aria-label="day.iso"
                  :disabled="day.disabled"
                  :class="{
                    'expense-calendar-day-outside': !day.currentMonth,
                    'expense-calendar-day-today': day.today,
                    'expense-calendar-day-in-range': day.inRange,
                    'expense-calendar-day-edge': day.rangeStart || day.rangeEnd,
                  }"
                  @mouseenter="hoverDate = choosingEnd ? day.iso : ''"
                  @focus="hoverDate = choosingEnd ? day.iso : ''"
                  @click="selectDate(day)"
                >{{ day.day }}</button>
              </div>
            </section>
          </div>
        </section>
      </Transition>
    </Teleport>
  </div>
</template>

<style scoped>
.expense-range-picker { position: relative; width: min(310px, 100%); min-width: 250px; }
.expense-range-trigger { display: grid; width: 100%; height: 38px; grid-template-columns: 18px minmax(94px, 1fr) 24px minmax(94px, 1fr); align-items: center; gap: 7px; border: 1px solid #cbd5e1; border-radius: 8px; padding: 0 34px 0 11px; color: #334155; background: #fff; outline: none; font-size: 12px; letter-spacing: 0; text-align: left; transition: border-color 140ms ease, box-shadow 140ms ease; }
.expense-range-trigger:hover:not(:disabled) { border-color: #93b4df; }
.expense-range-trigger:focus-visible,
.expense-range-picker-open .expense-range-trigger { border-color: #3b82f6; box-shadow: 0 0 0 3px rgb(59 130 246 / 13%); }
.expense-range-calendar-icon { width: 17px; height: 17px; color: #94a3b8; }
.expense-range-value { overflow: hidden; color: #334155; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.expense-range-placeholder { color: #94a3b8; font-weight: 500; }
.expense-range-separator { color: #64748b; text-align: center; }
.expense-range-clear { position: absolute; top: 50%; right: 9px; display: grid; width: 20px; height: 20px; place-items: center; transform: translateY(-50%); border: 0; border-radius: 50%; color: #94a3b8; background: transparent; }
.expense-range-clear:hover { color: #475569; background: #f1f5f9; }
.expense-range-clear svg { width: 14px; height: 14px; }
.expense-range-picker-disabled { opacity: .62; }
.expense-range-panel { position: fixed; z-index: 280; overflow: auto; border: 1px solid #d8e2ee; border-radius: 8px; background: #fff; box-shadow: 0 18px 42px rgb(15 23 42 / 17%), 0 4px 10px rgb(15 23 42 / 7%); }
.expense-range-calendars { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
.expense-calendar { min-width: 0; padding: 11px 12px 13px; }
.expense-calendar-right { border-left: 1px solid #e2e8f0; }
.expense-calendar-header { display: grid; height: 30px; grid-template-columns: 66px 1fr 66px; align-items: center; }
.expense-calendar-header strong { color: #334155; font-size: 14px; text-align: center; }
.expense-calendar-nav-group { display: flex; gap: 2px; }
.expense-calendar-nav-group:last-child { justify-content: flex-end; }
.expense-calendar-nav-group button { display: grid; width: 27px; height: 27px; place-items: center; border: 0; border-radius: 6px; color: #64748b; background: transparent; }
.expense-calendar-nav-group button:hover { color: #1d4ed8; background: #eff6ff; }
.expense-calendar-nav-group svg { width: 15px; height: 15px; }
.expense-calendar-weekdays,
.expense-calendar-days { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); }
.expense-calendar-weekdays { margin-top: 5px; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; }
.expense-calendar-weekdays span { color: #64748b; font-size: 12px; text-align: center; }
.expense-calendar-days { row-gap: 2px; margin-top: 5px; }
.expense-calendar-days button { height: 30px; border: 0; border-radius: 0; color: #475569; background: transparent; font-size: 12px; font-weight: 500; }
.expense-calendar-days button:hover:not(:disabled) { color: #1d4ed8; background: #eff6ff; }
.expense-calendar-day-outside { color: #b5bfcc !important; }
.expense-calendar-day-in-range { background: #eff6ff !important; }
.expense-calendar-day-edge { border-radius: 50% !important; color: #fff !important; background: #2563eb !important; font-weight: 700 !important; }
.expense-calendar-day-today:not(.expense-calendar-day-edge) { box-shadow: inset 0 0 0 1px #60a5fa; color: #1d4ed8 !important; }
.expense-calendar-days button:focus-visible { position: relative; z-index: 1; outline: 2px solid #60a5fa; outline-offset: -2px; }
.expense-calendar-days button:disabled { cursor: not-allowed; opacity: .35; }
.expense-range-panel-enter-active,
.expense-range-panel-leave-active { transition: opacity 120ms ease, transform 120ms ease; transform-origin: top center; }
.expense-range-panel-enter-from,
.expense-range-panel-leave-to { opacity: 0; transform: translateY(-4px) scale(.99); }
@media (max-width: 579px) {
  .expense-range-picker { width: 100%; min-width: 0; }
  .expense-range-calendars { grid-template-columns: 1fr; }
  .expense-calendar-right { border-top: 1px solid #e2e8f0; border-left: 0; }
}
</style>
