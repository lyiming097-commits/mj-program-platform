<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { MIND_MAP_VIEWPORT } from "@/mindMapViewport";
import { ChevronDown, ChevronUp } from "@lucide/vue";
import ExampleDetailEditPicker from "@/components/examples/ExampleDetailEditPicker.vue";
import TaskPersonalTaskFilters from "@/components/TaskPersonalTaskFilters.vue";
import { CALENDAR_WEEKDAYS, calendarHeadingMonth, calendarMonthStart, shiftCalendarDate } from "@/taskCalendar";
import { taskTimelineWeekForDate } from "@/taskTimelineProjection";

const props = defineProps({ source: { type: Object, required: true }, viewportKey: { type: String, default: "" },
  showPersonalTaskFilters: { type: Boolean, default: true },
  showPlanHorizon: { type: Boolean, default: true },
  weekSelectable: { type: Boolean, default: true },
  dragActive: { type: Boolean, default: false }, dropTarget: { type: Object, default: null } });
const emit = defineEmits(["browse", "day", "week", "memo", "all", "incoming", "archived", "today", "person", "day-menu", "memo-menu", "all-menu", "incoming-menu", "personal-task-filter-change"]);
const yearPicker = ref(null);
const monthPicker = ref(null);
const personPicker = ref(null);
const dayGrid = ref(null);
const weekTrack = ref(null);
const SCROLL_MOTION = { wheelDuration: 90, minWheelDuration: 40, pageDuration: 320,
  easing: "cubic-bezier(0.22, 1, 0.36, 1)" };
const calendarSnapshot = () => ({ start: props.source.timelineCalendarStart, days: props.source.timelineDayOptions });
const displayedCalendar = shallowRef(calendarSnapshot());
const scrollTransition = shallowRef(null);
let scrollAnimation;
let wheelRequest;
let disposed = false;
let focusAfterScroll = "";
let motionVersion = 0;
const trackDays = computed(() => scrollTransition.value?.days || displayedCalendar.value.days);
const trackStyle = computed(() => ({ transform: `translateY(${scrollTransition.value?.fromOffset || 0}px)` }));
const selectionVisible = computed(() => !props.source.timelineWeekSelected && !props.source.timelineMemoSelected && !props.source.timelineAllSelected && !props.source.timelineMasterSelected
  && !props.source.timelineIncomingSelected && !props.source.timelineArchiveSelected
  && props.source.timelineDayOptions.some((day) => day.date === props.source.timelineDate));
const heading = computed(() => calendarHeadingMonth(props.source.timelineCalendarStart));
const year = computed(() => heading.value.slice(0, 4));
const weeks = computed(() => {
  const visibleDays = trackDays.value;
  const rows = [];
  for (let index = 0; index < visibleDays.length; index += 7) {
    const days = visibleDays.slice(index, index + 7);
    const start = props.source.timelineCalendarStart;
    const inRange = days[0].date >= start && days[0].date <= shiftCalendarDate(start, 35);
    rows.push({ ...taskTimelineWeekForDate(days[0].date), days, current: days.some((day) => day.current), inRange });
  }
  return rows;
});
const selectedWeekVisible = computed(() => weeks.value.some((week) => week.inRange
  && week.key === props.source.timelineSelectedWeekKey));

function weekTabIndex(week) {
  if (!week.inRange) return -1;
  const selected = props.source.timelineWeekSelected
    ? selectedWeekVisible.value ? week.key === props.source.timelineSelectedWeekKey
      : week.startDate === props.source.timelineCalendarStart
    : selectionVisible.value ? week.days.some((day) => day.date === props.source.timelineDate)
      : week.startDate === props.source.timelineCalendarStart;
  return selected ? 0 : -1;
}

function restoreScrollFocus() {
  if (!focusAfterScroll) return;
  dayGrid.value?.querySelector(`[data-timeline-date="${focusAfterScroll}"]`)?.focus({ preventScroll: true });
  focusAfterScroll = "";
}

// Read the on-screen position, including a partially travelled row. Retargeting
// from this position preserves continuity even when input reverses mid-animation.
function currentStrip() {
  const days = trackDays.value;
  const rowHeight = dayGrid.value?.clientHeight / 6 || 1;
  const transform = weekTrack.value ? getComputedStyle(weekTrack.value).transform : "none";
  const offset = transform === "none" ? 0 : new DOMMatrixReadOnly(transform).m42;
  const firstRow = Math.max(0, Math.min(Math.floor(-offset / rowHeight), days.length / 7 - 6));
  return {
    days: days.slice(firstRow * 7, (firstRow + 7) * 7),
    offset: offset + firstRow * rowHeight,
    rowHeight,
  };
}

// There is only one destination and one interruptible animation, never a queue.
// Keep just the visible rows plus the destination, so rapid scrolling cannot
// accumulate either delayed animations or an ever-growing strip of date nodes.
async function scrollToLatestCalendar() {
  if (disposed) return;
  const target = calendarSnapshot();
  const isWheel = wheelRequest?.start === target.start;
  if (!isWheel) wheelRequest = undefined;
  const previous = currentStrip();
  const version = ++motionVersion;
  scrollAnimation?.cancel();
  scrollAnimation = undefined;
  if (props.dragActive || (!scrollTransition.value && target.start === displayedCalendar.value.start) || !dayGrid.value
    || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    displayedCalendar.value = target;
    scrollTransition.value = null;
    await nextTick();
    if (!disposed && version === motionVersion) restoreScrollFocus();
    return;
  }
  const dates = new Map([...previous.days, ...target.days].map((day) => [day.date, day]));
  const days = [...dates.values()].sort((a, b) => a.date.localeCompare(b.date));
  const fromOffset = previous.offset - (days.findIndex((day) => day.date === previous.days[0].date) / 7) * previous.rowHeight;
  const toOffset = -(days.findIndex((day) => day.date === target.start) / 7) * previous.rowHeight;
  const duration = isWheel ? wheelRequest.duration : SCROLL_MOTION.pageDuration;
  scrollTransition.value = { days, fromOffset };
  await nextTick();
  if (disposed || version !== motionVersion) return;
  const animation = weekTrack.value.animate([
    { transform: `translateY(${fromOffset}px)` },
    { transform: `translateY(${toOffset}px)` },
  ], { duration, easing: SCROLL_MOTION.easing, fill: "both" });
  scrollAnimation = animation;
  await animation.finished.catch(() => {});
  if (disposed || version !== motionVersion) return;
  displayedCalendar.value = target;
  scrollTransition.value = null;
  animation.cancel();
  scrollAnimation = undefined;
  await nextTick();
  if (!disposed && version === motionVersion) restoreScrollFocus();
}
watch(() => [props.source.timelineCalendarStart, props.source.timelineDayOptions, props.dragActive], () => {
  void scrollToLatestCalendar();
}, { flush: "post" });
const monthOptions = computed(() => Array.from({ length: 12 }, (_, index) => ({
  value: `${year.value}-${String(index + 1).padStart(2, "0")}`, label: `${index + 1}月`,
})));
const yearOptions = computed(() => {
  const years = new Set([...(props.source.timelineCalendarYears || []),
    ...(props.source.timelineMonthOptions || []).map((option) => Number(option.groupKey))]);
  for (let offset = -10; offset <= 10; offset++) years.add(Number(year.value) + offset);
  return [...years].filter((value) => value >= 1900 && value <= 9998).sort((a, b) => a - b)
    .map((value) => ({ value: String(value), label: `${value}年` }));
});
function closePickers(except = "") {
  if (except !== "year") yearPicker.value?.close?.();
  if (except !== "month") monthPicker.value?.close?.();
  if (except !== "person") personPicker.value?.close?.();
}
const canvasViewportKey = inject(MIND_MAP_VIEWPORT, null);
watch(() => canvasViewportKey?.value || props.viewportKey, () => closePickers());
function browse(start) {
  if (start < "1900-01-01" || start > "9998-11-30") return;
  wheelRequest = undefined;
  closePickers();
  emit("browse", start);
}
function chooseMonth(value) { browse(calendarMonthStart(value)); }
function chooseYear(value) { chooseMonth(`${value}-${heading.value.slice(5, 7)}`); }
function browseMonth(direction) {
  const [year, month] = heading.value.split("-").map(Number);
  chooseMonth(new Date(Date.UTC(year, month - 1 + direction, 1)).toISOString().slice(0, 7));
}
function today() { wheelRequest = undefined; closePickers(); emit("today"); }

function cancelAnimation() {
  motionVersion += 1;
  scrollAnimation?.cancel();
  scrollAnimation = undefined;
  scrollTransition.value = null;
}

// Each wheel input requests one whole week regardless of delta or unit.
// Faster input shortens the transition; stopping never leaves steps to replay.
function onWheel(event) {
  if (!event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
  const direction = event.deltaY > 0 ? 1 : -1;
  const now = performance.now();
  let start = shiftCalendarDate(wheelRequest?.start || props.source.timelineCalendarStart, direction * 7);
  if (wheelRequest && direction !== wheelRequest.direction && scrollTransition.value) {
    // Discard unfinished forward travel when reversing. Aim for the next week
    // boundary in the new direction from where the user actually sees the rows.
    const visible = currentStrip();
    start = shiftCalendarDate(visible.days[0].date, direction > 0 ? 7 : visible.offset < -0.01 ? 0 : -7);
  }
  if (start < "1900-01-01" || start > "9998-11-30") return;
  const duration = Math.max(SCROLL_MOTION.minWheelDuration,
    Math.min(SCROLL_MOTION.wheelDuration, wheelRequest ? now - wheelRequest.at : SCROLL_MOTION.wheelDuration));
  wheelRequest = { start, direction, at: now, duration };
  closePickers();
  emit("browse", start);
}
onBeforeUnmount(() => {
  disposed = true;
  cancelAnimation();
});

function onKeydown(event) {
  const weekStart = event.target.closest?.("[data-timeline-week-start]")?.dataset.timelineWeekStart;
  if (weekStart) {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"].includes(event.key)) return;
    event.preventDefault(); event.stopPropagation();
    if (event.key === "ArrowRight") emit("day", { date: weekStart });
    else if (event.key === "Home" || event.key === "End") {
      emit("week", { date: shiftCalendarDate(props.source.timelineCalendarStart, event.key === "Home" ? 0 : 35) });
    } else if (event.key !== "ArrowLeft") {
      emit("week", { date: shiftCalendarDate(weekStart, ["ArrowUp", "PageUp"].includes(event.key) ? -7 : 7) });
    }
    return;
  }
  const currentDate = event.target.closest?.("[data-timeline-date]")?.dataset.timelineDate;
  const memo = event.target.closest?.(".mind-timeline-memo-option");
  const all = event.target.closest?.(".mind-timeline-all-option");
  const master = event.target.closest?.(".mind-timeline-master-option");
  const incoming = event.target.closest?.(".mind-timeline-incoming-option");
  const archived = event.target.closest?.(".mind-timeline-archive-option");
  if (!currentDate && !memo && !all && !master && !incoming && !archived) return;
  if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) {
    event.preventDefault(); event.stopPropagation();
    const rect = event.target.getBoundingClientRect();
    const context = { clientX: rect.left, clientY: rect.bottom, currentTarget: event.target };
    if (master) emit("all", { master: true });
    else if (memo) emit("memo-menu", context);
    else if (all) emit("all-menu", context);
    else if (incoming) emit("incoming-menu", context);
    else if (archived) return;
    else emit("day-menu", context, trackDays.value.find((day) => day.date === currentDate));
    return;
  }
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const shifts = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
  if (!(event.key in shifts) && !["Home", "End", "PageUp", "PageDown"].includes(event.key)) return;
  event.preventDefault(); event.stopPropagation();
  if (event.key === "PageUp" || event.key === "PageDown") {
    const index = props.source.timelineDayOptions.findIndex((day) => day.date === currentDate);
    const start = shiftCalendarDate(props.source.timelineCalendarStart, event.key === "PageUp" ? -7 : 7);
    focusAfterScroll = shiftCalendarDate(start, Math.max(0, index));
    browse(start);
    return;
  }
  const days = props.source.timelineDayOptions;
  if (master || all || incoming || archived || memo) {
    const entries = [
      [props.source.timelineMasterOption, master, "all", { master: true }],
      [props.source.timelineAllOption, all, "all"],
      [props.source.timelineIncomingOption, incoming, "incoming"],
      [props.source.timelineArchiveOption, archived, "archived"],
      [props.source.timelineMemoOption, memo, "memo"],
    ].filter(([visible]) => visible);
    const index = entries.findIndex(([, selected]) => selected);
    const next = event.key === "Home" ? 0 : event.key === "End" ? entries.length - 1
      : index + (["ArrowUp", "ArrowLeft"].includes(event.key) ? -1 : 1);
    if (next < 0) emit("day", { date: days.at(-1).date });
    else if (entries[next]) emit(entries[next][2], entries[next][3]);
    return;
  }
  const index = days.findIndex((day) => day.date === currentDate);
  const offset = event.key === "Home" ? -(index % 7) : event.key === "End" ? 6 - index % 7 : shifts[event.key];
  const date = shiftCalendarDate(currentDate, offset);
  if (date > days.at(-1).date && (props.source.timelineAllOption || props.source.timelineMasterOption) && event.key === "ArrowDown") emit("all", { master: Boolean(props.source.timelineMasterOption) });
  else emit("day", { date });
}
</script>

<template>
  <div class="task-calendar" @wheel.stop.prevent="onWheel" @contextmenu.stop.prevent>
    <div class="task-calendar-header">
      <div class="mind-timeline-calendar-heading">
        <strong>{{ source.timelineNavigationTitle }}</strong>
        <ExampleDetailEditPicker v-if="source.timelinePersonOptions?.length" ref="personPicker"
          class="task-calendar-person-picker" :model-value="source.timelinePersonId"
          :options="source.timelinePersonOptions.map((person) => ({ value: person.id, label: person.name,
            groupKey: person.departmentPath || 'self', groupLabel: person.departmentPath || '本人',
            suffixLabel: person.departmentName, searchText: person.id,
            pinyin: person.pinyin, pinyinInitials: person.pinyinInitials }))"
          :clearable="false" :show-arrow="false" menu-width-class="w-64"
          aria-label="选择工作计划人员" search-placeholder="搜索姓名、ID或拼音"
          @focusin="closePickers('person')" @update:model-value="emit('person', $event)" />
      </div>
      <div class="task-calendar-period" aria-live="polite">
        <ExampleDetailEditPicker ref="yearPicker" :model-value="year" :options="yearOptions"
          :searchable="false" :clearable="false" :show-arrow="false" :option-columns="3"
          text-trigger borderless aria-label="选择年份" menu-title="选择年份" menu-width-class="w-56"
          @focusin="closePickers('year')" @update:model-value="chooseYear" />
        <div class="task-calendar-month-control" role="group" aria-label="月份与翻页">
          <ExampleDetailEditPicker ref="monthPicker" :model-value="heading" :options="monthOptions"
            :searchable="false" :clearable="false" :show-arrow="false" :option-columns="3"
            text-trigger borderless aria-label="选择月份" :menu-title="`${year}年`" menu-width-class="w-56"
            @focusin="closePickers('month')" @update:model-value="chooseMonth" />
          <div class="task-calendar-month-navigation">
            <button type="button" aria-label="上个月" @click.stop="browseMonth(-1)" @keydown.stop>
              <ChevronUp :size="16" aria-hidden="true" />
            </button>
            <button type="button" aria-label="下个月" @click.stop="browseMonth(1)" @keydown.stop>
              <ChevronDown :size="16" aria-hidden="true" />
            </button>
          </div>
        </div>
        <button type="button" class="mind-timeline-today" @click.stop="today" @keydown.stop>今天</button>
      </div>
    </div>
    <div class="task-calendar-weekdays" aria-hidden="true">
      <span>周次</span>
      <span v-for="day in CALENDAR_WEEKDAYS" :key="day">{{ day }}</span>
    </div>
    <div role="radiogroup" aria-label="选择日期" class="task-calendar-choices" @keydown="onKeydown">
      <div ref="dayGrid" class="task-calendar-grid" :data-calendar-start="source.timelineCalendarStart"
        :data-calendar-scrolling="Boolean(scrollTransition)">
        <div ref="weekTrack" class="task-calendar-week-track" :style="trackStyle">
        <div v-for="week in weeks" :key="week.key" class="task-calendar-week"
          :aria-hidden="week.inRange ? undefined : true" :inert="!week.inRange"
          :class="{ 'is-current-week': week.current }" role="group" :aria-label="`${week.weekYear}年${week.label}${week.current ? '，本周' : ''}`">
          <button v-if="weekSelectable" type="button" role="radio" class="task-calendar-week-label"
            :class="{ 'is-active': source.timelineWeekSelected && week.key === source.timelineSelectedWeekKey }"
            :aria-checked="source.timelineWeekSelected && week.key === source.timelineSelectedWeekKey"
            :aria-label="`${week.weekYear}年${week.weekNumber}周，${week.startDate}至${week.endDate}`"
            :tabindex="weekTabIndex(week)"
            :data-timeline-week-start="week.startDate"
            @click.stop="emit('week', { date: week.startDate })">{{ week.weekNumber }}周</button>
          <span v-else class="task-calendar-week-label is-static"
            :title="`${week.weekYear}年${week.weekNumber}周，${week.startDate}至${week.endDate}`">{{ week.weekNumber }}周</span>
          <button v-for="(day, index) in week.days" :key="day.date" type="button" role="radio"
            class="mind-timeline-day-option task-calendar-day"
            :class="{ 'is-active': selectionVisible && day.date === source.timelineDate,
              'is-outside-month': day.date.slice(0, 7) !== heading, 'is-today': day.current,
              'is-drop-valid': dropTarget?.date === day.date && dropTarget.state === 'valid',
              'is-drop-invalid': dropTarget?.date === day.date && dropTarget.state === 'invalid' }"
            :data-calendar-drop-state="dropTarget?.date === day.date ? dropTarget.state : undefined"
            :aria-checked="selectionVisible && day.date === source.timelineDate"
            :aria-current="day.current ? 'date' : undefined"
            :aria-label="`${day.date} 星期${CALENDAR_WEEKDAYS[index]}${day.current ? ' 今天' : ''}${day.taskCount == null ? '' : `，${day.taskCount}项任务`}`"
            :tabindex="!week.inRange || source.timelineWeekSelected ? -1 : selectionVisible ? (day.date === source.timelineDate ? 0 : -1) : (!source.timelineMasterSelected && !source.timelineMemoSelected && !source.timelineAllSelected && !source.timelineIncomingSelected && !source.timelineArchiveSelected && day.date === source.timelineCalendarStart ? 0 : -1)"
            :data-timeline-date="day.date" @click.stop="emit('day', { date: day.date })"
            @contextmenu.stop.prevent="emit('day-menu', $event, day)">
            <span class="task-calendar-number">{{ Number(day.date.slice(8, 10)) }}</span>
            <span v-if="day.date.endsWith('-01')" class="task-calendar-month-badge" aria-hidden="true">
              {{ Number(day.date.slice(5, 7)) }}月
            </span>
            <span class="task-calendar-count">{{ day.taskCount ? `${day.taskCount}项` : day.current ? '今天' : '' }}</span>
          </button>
        </div>
        </div>
      </div>
      <button v-if="source.timelineMasterOption" type="button" role="radio"
        class="mind-timeline-day-option mind-timeline-master-option task-calendar-memo"
        :class="{ 'is-active': source.timelineMasterSelected }" :aria-checked="Boolean(source.timelineMasterSelected)"
        aria-label="全部任务" :tabindex="source.timelineMasterSelected ? 0 : -1"
        :aria-description="source.timelineCollectionCountsAvailable !== false ? `${source.timelineMasterUnfinishedCount ?? 0}项未完成任务` : undefined"
        @click.stop="emit('all', { master: true })" @contextmenu.stop.prevent="emit('all', { master: true })">
        <span>全部任务</span>
        <span v-if="source.timelineCollectionCountsAvailable !== false" class="task-calendar-unfinished-count" aria-hidden="true">{{ source.timelineMasterUnfinishedCount ?? 0 }}</span>
      </button>
      <div v-if="showPlanHorizon && source.timelineMasterSelected && source.timelinePlanHorizon" class="task-calendar-horizon task-segmented"
        role="group" aria-label="全部任务周期" @pointerdown.stop @keydown.stop>
        <button v-for="option in [{ value: 'all', label: '全部' }, { value: 'short', label: '短期' }, { value: 'long', label: '长期' }]"
          :key="option.value" type="button" :class="{ active: source.timelinePlanHorizon === option.value }"
          :aria-pressed="source.timelinePlanHorizon === option.value"
          @click.stop="emit('personal-task-filter-change', { horizon: option.value })">{{ option.label }}</button>
      </div>
      <button v-if="source.timelineAllOption" type="button" role="radio"
        class="mind-timeline-day-option mind-timeline-all-option task-calendar-memo"
        :class="{ 'is-active': source.timelineAllSelected }" :aria-checked="Boolean(source.timelineAllSelected)"
        aria-label="我的任务" :tabindex="source.timelineAllSelected ? 0 : -1"
        :aria-description="`${source.timelineAllUnfinishedCount ?? 0}项未完成任务`"
        @click.stop="emit('all')" @contextmenu.stop.prevent="emit('all-menu', $event)">
        <span>我的任务</span>
        <span class="task-calendar-unfinished-count" aria-hidden="true">{{ source.timelineAllUnfinishedCount ?? 0 }}</span>
      </button>
      <TaskPersonalTaskFilters v-if="showPersonalTaskFilters && source.timelinePersonalTaskFilters"
        class="task-calendar-personal-filters" :filters="source.timelinePersonalTaskFilters"
        @change="emit('personal-task-filter-change', $event)" />
      <button v-if="source.timelineIncomingOption" type="button" role="radio"
        class="mind-timeline-day-option mind-timeline-incoming-option task-calendar-memo"
        :class="{ 'is-active': source.timelineIncomingSelected }" :aria-checked="Boolean(source.timelineIncomingSelected)"
        aria-label="他人交办我的" :tabindex="source.timelineIncomingSelected ? 0 : -1"
        :aria-description="`${source.timelineIncomingUnfinishedCount ?? 0}项未完成任务`"
        @click.stop="emit('incoming')" @contextmenu.stop.prevent="emit('incoming-menu', $event)">
        <span>他人交办我的</span>
        <span class="task-calendar-unfinished-count" aria-hidden="true">{{ source.timelineIncomingUnfinishedCount ?? 0 }}</span>
      </button>
      <button v-if="source.timelineArchiveOption" type="button" role="radio"
        class="mind-timeline-day-option mind-timeline-archive-option task-calendar-memo"
        :class="{ 'is-active': source.timelineArchiveSelected }" :aria-checked="Boolean(source.timelineArchiveSelected)"
        aria-label="任务归档" :tabindex="source.timelineArchiveSelected ? 0 : -1"
        :aria-description="`${source.timelineArchiveCount ?? 0}项任务`" @click.stop="emit('archived')">
        <span>任务归档</span>
        <span class="task-calendar-unfinished-count" aria-hidden="true">{{ source.timelineArchiveCount ?? 0 }}</span>
      </button>
      <button v-if="source.timelineMemoOption" type="button" role="radio"
        class="mind-timeline-day-option mind-timeline-memo-option task-calendar-memo"
        :class="{ 'is-active': source.timelineMemoSelected }" :aria-checked="Boolean(source.timelineMemoSelected)"
        aria-label="备忘录" :tabindex="source.timelineMemoSelected ? 0 : -1"
        :aria-description="source.timelineCollectionCountsAvailable !== false ? `${source.timelineMemoUnfinishedCount ?? 0}项未完成任务` : undefined"
        @click.stop="emit('memo')" @contextmenu.stop.prevent="emit('memo-menu', $event)">
        <span>备忘录</span>
        <span v-if="source.timelineCollectionCountsAvailable !== false" class="task-calendar-unfinished-count" aria-hidden="true">{{ source.timelineMemoUnfinishedCount ?? 0 }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.task-calendar {
  --calendar-person-picker-width: 92px;
}
.task-calendar-week-label.is-static { cursor: default; }
.task-calendar-week-label.is-static:hover { background: var(--task-surface-soft); color: var(--task-muted); }
.task-calendar-week.is-current-week .task-calendar-week-label.is-static:hover {
  background: transparent;
  color: var(--task-primary);
}
.task-calendar-person-picker {
  flex: 0 1 var(--calendar-person-picker-width);
  width: var(--calendar-person-picker-width);
  margin-left: auto;
}
.task-calendar-period { justify-content: flex-end; }
.task-calendar-month-control {
  display: flex;
  align-items: center;
  overflow: hidden;
  height: var(--calendar-period-height);
  border: 1px solid var(--task-border);
  border-radius: var(--calendar-period-radius);
  background: var(--task-surface-soft);
}
.task-calendar-month-control :deep(.starter-detail-combo) { height: auto; }
.task-calendar-month-control :deep(.starter-detail-combo .starter-detail-text-trigger) {
  height: calc(var(--calendar-period-height) - 2px);
  border: 0;
  border-radius: 0;
}
.task-calendar-month-navigation { margin-left: 0; gap: 0; }
.task-calendar-month-navigation button { height: calc(var(--calendar-period-height) - 2px); }
.task-calendar-period .mind-timeline-today { height: var(--calendar-period-height); }
</style>
