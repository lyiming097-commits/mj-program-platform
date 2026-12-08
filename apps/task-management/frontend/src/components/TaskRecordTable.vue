<script setup>
defineProps({
  groups: { type: Array, required: true },
  caption: { type: String, required: true },
});
</script>

<template>
  <table class="task-record-table">
    <caption class="sr-only">{{ caption }}</caption>
    <colgroup><col class="task-record-table__stage-column" /><col /></colgroup>
    <tbody v-for="group in groups" :key="group.key">
      <tr v-for="(record, index) in group.records" :key="record.id">
        <th v-if="index === 0" :rowspan="group.records.length" scope="rowgroup" role="rowheader">
          <span class="task-record-table__stage" :class="`is-${group.stage.cardTone || 'unknown'}`">{{ group.stage.label }}</span>
        </th>
        <td><slot :record="record" /></td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
/* Shared with the original processing-record layout. */
.task-record-table { --stage-column-width: 116px; --record-cell-padding: 13px 16px; width: 100%; min-width: 500px; border-collapse: collapse; table-layout: fixed; color: #475569; background: #fff; }
.task-record-table__stage-column { width: var(--stage-column-width); }
.task-record-table th { border-right: 1px solid #edf1f5; border-bottom: 1px solid #edf1f5; background: #f8fafc; padding: 14px 10px; vertical-align: middle; }
.task-record-table td { border-bottom: 1px solid #edf1f5; padding: var(--record-cell-padding); vertical-align: top; }
.task-record-table tbody:last-child th,
.task-record-table tbody:last-child tr:last-child td { border-bottom: 0; }
.task-record-table__stage { display: inline-flex; min-height: 25px; max-width: 100%; align-items: center; justify-content: center; border: 1px solid #d7dee8; border-radius: 6px; background: #fff; padding: 2px 8px; color: #475569; font-size: 11px; font-weight: 650; line-height: 19px; }
.task-record-table__stage.is-unassigned { border-color: var(--task-tree-task-unassigned-border); background: var(--task-tree-task-unassigned-chip-surface); color: var(--task-tree-task-unassigned-text); }
.task-record-table__stage.is-acceptance { border-color: var(--task-tree-task-acceptance-border); background: var(--task-tree-task-acceptance-chip-surface); color: var(--task-tree-task-acceptance-text); }
.task-record-table__stage.is-pending { border-color: var(--task-tree-task-pending-border); background: var(--task-tree-task-pending-chip-surface); color: var(--task-tree-task-pending-text); }
.task-record-table__stage.is-processing { border-color: var(--task-tree-task-border); background: var(--task-tree-task-chip-surface); color: var(--task-tree-task-state-text); }
.task-record-table__stage.is-completion { border-color: var(--task-tree-task-completion-border); background: var(--task-tree-task-completion-chip-surface); color: var(--task-tree-task-completion-text); }
.task-record-table__stage.is-abandon { border-color: var(--task-tree-task-abandon-border); background: var(--task-tree-task-abandon-chip-surface); color: var(--task-tree-task-abandon-text); }
.task-record-table__stage.is-intervention { border-color: var(--task-tree-task-intervention-border); background: var(--task-tree-task-intervention-chip-surface); color: var(--task-tree-task-intervention-text); }
.task-record-table__stage.is-completed { border-color: var(--task-tree-task-completed-border); background: var(--task-tree-task-completed-chip-surface); color: var(--task-tree-task-completed-text); }
.task-record-table__stage.is-terminated { border-color: var(--task-tree-task-terminated-border); background: var(--task-tree-task-terminated-chip-surface); color: var(--task-tree-task-terminated-text); }
.task-record-table :deep(.task-record-heading) { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 14px; }
.task-record-table :deep(.task-record-heading strong) { min-width: 0; overflow-wrap: anywhere; color: #1d4ed8; font-size: 12px; font-weight: 650; line-height: 20px; }
.task-record-table :deep(.task-record-heading strong.is-neutral) { color: #64748b; }
.task-record-table :deep(.task-record-heading strong.is-warning) { color: #a16207; }
.task-record-table :deep(.task-record-heading strong.is-success) { color: #15803d; }
.task-record-table :deep(.task-record-heading strong.is-danger) { color: #dc2626; }
.task-record-table :deep(.task-record-heading__meta) { display: flex; flex-wrap: wrap; gap: 4px; color: #94a3b8; font-size: 11px; font-variant-numeric: tabular-nums; line-height: 20px; }
</style>
