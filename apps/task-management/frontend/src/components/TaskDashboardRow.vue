<script setup>
import { useId } from "vue";
import { UserRound } from "@lucide/vue";

defineProps({
  title: String, kind: String, icon: [Object, Function], assignee: String, stateLabel: String,
  dates: String, dateDescription: String, summary: String, summaryClass: String,
  tone: { type: String, default: "primary" }, disabled: Boolean, openClass: String,
});
const emit = defineEmits(["open"]);
const uid = useId();
</script>

<template>
  <li :class="['dashboard-entry', `tone-${tone}`]">
    <button type="button" :class="['dashboard-event-open', openClass]" :disabled="disabled"
      :aria-label="`查看任务：${title}`" :aria-describedby="`${uid}-details`" aria-haspopup="dialog"
      :title="[title, stateLabel, assignee, dates, summary].filter(Boolean).join('\n')" data-ai-action="task.dashboard.open-detail"
      @click="emit('open')" />
    <span class="dashboard-event-icon" aria-hidden="true"><component :is="icon" :size="18" /></span>
    <div class="dashboard-reminder-main">
      <span class="dashboard-reminder-kind">{{ kind }}</span>
      <span class="dashboard-reminder-title">{{ title }}</span>
      <slot name="badges" />
    </div>
    <div :id="`${uid}-details`" class="dashboard-reminder-details">
      <span class="dashboard-reminder-assignee"><UserRound :size="12" aria-hidden="true" /><span>{{ assignee }}</span></span>
      <span class="dashboard-reminder-dates" :aria-label="dateDescription">{{ dates }}</span>
      <span v-if="summary" :class="['dashboard-reminder-reason', summaryClass]">{{ summary }}</span>
    </div>
    <div class="dashboard-reminder-actions"><slot name="actions" /></div>
  </li>
</template>

<style scoped>
.dashboard-entry {
  --entry-icon-size: 34px;
  --entry-action-width: 80px;
  --entry-column-gap: 12px;
  --entry-row-gap: 4px;
  --entry-block-inset: 10px;
  --entry-title-size: 14px;
  --entry-detail-size: 12px;
  --entry-action-height: 30px;
  --entry-color: var(--task-primary);
  --entry-surface: var(--task-primary-soft);
  position: relative;
  isolation: isolate;
  display: grid;
  grid-template-columns: var(--entry-icon-size) minmax(0, 1fr) var(--entry-action-width);
  grid-template-rows: auto auto;
  gap: var(--entry-row-gap) var(--entry-column-gap);
  min-width: 0;
  padding: var(--entry-block-inset) var(--dashboard-panel-inset);
  border-bottom: 1px solid var(--task-border);
}
.dashboard-entry:last-child { border-bottom: 0; }
.tone-warning { --entry-color: var(--task-warning-text); --entry-surface: var(--task-warning-soft); }
.tone-muted { --entry-color: var(--task-muted); --entry-surface: var(--task-surface-soft); }
.dashboard-event-open { position: absolute; inset: 0; z-index: 1; width: 100%; height: 100%; padding: 0; border: 0; background: transparent; cursor: pointer; }
.dashboard-event-open:hover:not(:disabled) { background: color-mix(in srgb, var(--task-primary-soft) 35%, transparent); }
.dashboard-event-open:focus-visible { outline: 2px solid var(--task-primary); outline-offset: -2px; }
.dashboard-event-open:disabled { cursor: default; }
.dashboard-event-open:disabled ~ .dashboard-reminder-main .dashboard-reminder-title { color: var(--task-muted); }
.dashboard-event-icon { display: inline-flex; grid-column: 1; grid-row: 1 / 3; align-self: center; align-items: center; justify-content: center; width: var(--entry-icon-size); height: var(--entry-icon-size); border-radius: var(--task-radius); color: var(--entry-color); background: var(--entry-surface); }
.dashboard-reminder-main { display: flex; grid-column: 2; grid-row: 1; align-items: center; gap: 10px; min-width: 0; }
.dashboard-reminder-kind { flex: none; color: var(--entry-color); font-size: var(--entry-detail-size); line-height: 18px; white-space: nowrap; }
.dashboard-reminder-title { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--task-text); font-size: var(--entry-title-size); font-weight: 500; line-height: 22px; }
.dashboard-reminder-main :deep(.dashboard-state) { max-width: 40%; }
.dashboard-reminder-details { display: flex; grid-column: 2; grid-row: 2; align-items: center; gap: 12px; min-width: 0; color: var(--task-muted); font-size: var(--entry-detail-size); line-height: 18px; }
.dashboard-reminder-assignee { display: inline-flex; flex: none; align-items: center; gap: 5px; max-width: 8em; min-width: 0; white-space: nowrap; }
.dashboard-reminder-assignee > svg { flex: none; }
.dashboard-reminder-assignee > span { overflow: hidden; text-overflow: ellipsis; }
.dashboard-reminder-dates { flex: none; font-variant-numeric: tabular-nums; white-space: nowrap; }
.dashboard-reminder-reason { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.dashboard-reminder-actions { position: relative; z-index: 2; pointer-events: none; display: flex; grid-column: 3; grid-row: 1 / 3; flex-direction: column; align-items: stretch; justify-content: center; gap: 4px; min-width: 0; }
.dashboard-reminder-actions :deep(button) { pointer-events: auto; width: 100%; min-height: var(--entry-action-height); padding: 4px 8px; border-radius: 6px; font-size: var(--entry-detail-size); white-space: nowrap; }
.dashboard-reminder-actions :deep(.dashboard-confirmed) { justify-content: flex-end; }
@media (min-width: 761px) and (max-width: 1200px) {
  .dashboard-entry { --entry-icon-size: 30px; --entry-column-gap: 8px; }
  .dashboard-reminder-main { gap: 6px; }
  .dashboard-reminder-details { gap: 8px; }
  .dashboard-reminder-assignee { max-width: 6em; }
}
@media (max-width: 760px) {
  .dashboard-entry { grid-template-columns: var(--entry-icon-size) minmax(0, 1fr); }
  .dashboard-reminder-main, .dashboard-reminder-details { flex-wrap: wrap; }
  .dashboard-reminder-title, .dashboard-reminder-reason { flex-basis: auto; overflow-wrap: anywhere; white-space: normal; }
  .dashboard-reminder-actions { grid-column: 2; grid-row: 3; flex-direction: row; justify-content: flex-end; }
  .dashboard-reminder-actions :deep(button) { width: auto; }
}
</style>
