<script setup>
import { computed, provide, useId } from "vue";
import MindMapNode from "./MindMapNode.vue";
import { normalizeTask } from "@/taskApi";
import { taskCardAssignmentKey } from "@/taskNodePresentation";
import { taskSourceNavigationKey } from "@/taskSource";

const props = defineProps({ task: { type: Object, default: null }, stacked: Boolean });
const instanceId = useId();
// A task shown while processing is context only. Keep the shared card's
// presentation, without inheriting the workspace's assignment/navigation UI.
provide(taskCardAssignmentKey, null);
provide(taskSourceNavigationKey, null);
const layoutNode = computed(() => {
  if (!props.task) return null;
  const input = props.task.task || props.task;
  const task = { ...input, ...normalizeTask(input) };
  const taskId = String(task.taskId || task.id || "");
  const nodeId = `task-process:${instanceId}:${taskId}`;
  const owner = task.assigneeDepartmentName || task.assigneeUserNames?.join("、") || task.assigneeUserName || "待分配";
  const readonlyTask = { ...task, canEdit: false, canEditTask: false, canTransferTask: false,
    canEditCompletionConfirmation: false, personalWorkReadOnly: true,
    cardActionsSuppressed: true, availableProcessActions: [] };
  return { id: nodeId, x: 0, y: 0, width: 0, height: 0, childCount: 0, expanded: false,
    source: { ...readonlyTask, task: readonlyTask, kind: "task", displayType: "task", isTask: true,
      id: nodeId, sourceId: nodeId, taskId, entityId: taskId, title: task.content || "",
      person: owner, owner, virtual: false, dailyWorkActions: [] } };
});
</script>

<template>
  <div class="task-process-layout" :class="{ 'has-task': layoutNode, 'is-stacked': stacked }">
    <div v-if="layoutNode" class="task-process-task" role="group" aria-label="任务信息（只读）" data-ai-surface="task.process.task">
      <MindMapNode :layout-node="layoutNode" flow-layout variant="detail"
        :context-menu-enabled="false" :branch-context-menu-enabled="false" suppress-select suppress-rename />
    </div>
    <div class="task-process-fields"><slot /></div>
  </div>
</template>

<style scoped>
.task-process-layout { min-width: 0; }
.task-process-layout.has-task {
  --task-process-column-gap: 20px;
  display: grid;
  grid-template-columns: minmax(0, .95fr) minmax(0, 1.05fr);
  align-items: start;
  gap: var(--task-process-column-gap);
}
.task-process-task, .task-process-fields { min-width: 0; }
.task-process-layout.has-task.is-stacked { display: flex; flex-direction: column; align-items: stretch; gap: 12px; }
.task-process-task :deep(.mind-node.kind-task) { cursor: default; }
.task-process-task :deep(.mind-node-title-slot) { min-height: 0; }
.task-process-task :deep(.mind-node.kind-task .mind-node-title) { display: block; max-height: none; -webkit-line-clamp: unset; }
.task-process-task :deep(.mind-node-owner-slot) { min-width: 0; }
.task-process-task :deep(.mind-node-plan-period) { flex-basis: 100%; }
</style>
