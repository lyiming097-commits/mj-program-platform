<script setup>
import { computed } from "vue";
import TaskCalendarNavigator from "@/components/TaskCalendarNavigator.vue";
import { calendarDays } from "@/taskCalendar";

const props = defineProps({
  startDate: { type: String, required: true },
  selectedDate: { type: String, default: "" },
  today: { type: String, required: true },
  taskCounts: { type: [Map, Object], default: () => new Map() },
  countsLoaded: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["browse", "select"]);
const source = computed(() => ({
  timelineNavigationTitle: "",
  timelineCalendarStart: props.startDate,
  timelineDate: props.selectedDate,
  timelineDayOptions: calendarDays(props.startDate).map((date) => {
    const count = props.taskCounts instanceof Map ? props.taskCounts.get(date) : props.taskCounts[date];
    return {
      date,
      current: date === props.today,
      // Until the real schedule is loaded, absence of data is not a zero count.
      taskCount: props.countsLoaded ? Math.max(0, Number(count) || 0) : null,
    };
  }),
}));
function browse(date) { if (!props.disabled) emit("browse", date); }
function select(date) { if (!props.disabled) emit("select", date); }
</script>

<template>
  <fieldset class="task-dashboard-calendar" :disabled="disabled" aria-label="工作计划日历">
    <TaskCalendarNavigator :source="source" :viewport-key="`dashboard-calendar:${disabled}`"
      :show-personal-task-filters="false" :show-plan-horizon="false" :week-selectable="false"
      @browse="browse" @day="select($event.date)" @today="select(today)" />
  </fieldset>
</template>

<style scoped>
.task-dashboard-calendar {
  --calendar-header-height: 34px;
  --calendar-weekdays-height: 28px;
  --calendar-row-height: 46px;
  min-width: 0;
  margin: 0;
  padding: 8px var(--dashboard-panel-inset, 14px) 12px;
  border: 0;
}
.task-dashboard-calendar :deep(.mind-timeline-calendar-heading) { display: none; }
.task-dashboard-calendar :deep(.task-calendar-header) { padding-inline: 0; }
.task-dashboard-calendar:disabled :deep(button) { cursor: default; }
</style>
