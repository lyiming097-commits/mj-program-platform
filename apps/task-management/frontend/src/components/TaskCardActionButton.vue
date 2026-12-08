<script setup>
import { computed } from "vue";
import { ShieldCheck } from "@lucide/vue";
import { TASK_WORKFLOW_ACTIONS, taskWorkflowActionColor, taskWorkflowActionRequiresDialog } from "@/taskWorkflow";
import { isUnassignedTask } from "@/taskNodePresentation";

const props = defineProps({
  item: { type: Object, required: true },
  node: { type: Object, required: true },
  primary: Boolean,
  disabled: Boolean,
  suppressed: Boolean,
});
const emit = defineEmits(["action"]);
const actionName = computed(() => props.item.action === "accepted" ? "accept"
  : props.item.action === "completed" ? "complete" : props.item.action);
const title = computed(() => props.primary ? props.item.label : props.item.action === "transfer" ? "转交任务"
  : TASK_WORKFLOW_ACTIONS[props.item.action]?.label || props.item.label);
const inlineAssignment = computed(() => props.item.action === "transfer" && isUnassignedTask(props.node));
const opensDialog = computed(() => !inlineAssignment.value && (props.item.action === "transfer"
  || taskWorkflowActionRequiresDialog(props.item.action, props.node)));
const actionTone = computed(() => !inlineAssignment.value && (props.primary
  || ["completed", "completed_directly", "archived", "abort_requested", "abort_approved", "aborted_by_creator"].includes(props.item.action))
  ? taskWorkflowActionColor(props.item.action) : "default");
</script>

<template>
  <button type="button" class="mind-task-accept-button"
    :class="[`is-action-${actionTone}`, { 'is-primary-action': primary, 'is-hover-action': primary && ['restarted', 'task_archived', 'task_unarchived'].includes(item.action), 'is-suppressed': suppressed }]"
    :disabled="disabled || suppressed" :title="title"
    :aria-label="`${primary || item.action !== 'accepted' ? item.label : '接收任务'}：${node.title || node.content}`"
    :aria-hidden="suppressed ? 'true' : undefined"
    :data-task-primary-action="primary ? item.action : undefined"
    :data-task-administrator-action="node.taskAdministratorMode === true ? item.action : undefined"
    :data-ai-action="`task.card.${actionName}`" :aria-haspopup="inlineAssignment ? 'listbox' : opensDialog ? 'dialog' : undefined" data-no-drag
    @pointerdown.stop @click.stop="emit('action', { action: item.action, trigger: $event.currentTarget })"
    @dblclick.stop.prevent @contextmenu.stop.prevent @keydown.stop @keyup.stop>
    <ShieldCheck v-if="node.taskAdministratorMode === true" class="task-administrator-shield" :size="12" aria-label="管理员操作" />
    {{ item.label }}
  </button>
</template>

<style scoped>
.mind-task-accept-button {
  --task-card-action-color: var(--task-action-default);
  --task-card-action-fill: color-mix(in srgb, var(--task-card-action-color), #fff var(--task-card-action-tint));
  --task-card-action-height: 22px;
  --task-card-action-padding: 8px;
  --task-card-action-font-size: 12px;
  --task-card-action-line-height: 18px;
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  min-height: var(--task-card-action-height);
  padding: 0 var(--task-card-action-padding);
  border: 1px solid var(--task-card-action-fill);
  border-radius: 4px;
  background: var(--task-card-action-fill);
  color: #fff;
  font: inherit;
  font-size: var(--task-card-action-font-size);
  line-height: var(--task-card-action-line-height);
  white-space: nowrap;
  cursor: pointer;
}
.mind-task-accept-button.is-action-positive { --task-card-action-color: var(--task-action-positive); }
.mind-task-accept-button.is-action-completion { --task-card-action-color: var(--task-action-completion); }
.mind-task-accept-button.is-action-transfer { --task-card-action-color: var(--task-action-transfer); }
.mind-task-accept-button.is-action-extension { --task-card-action-color: var(--task-action-extension); }
.mind-task-accept-button.is-action-danger { --task-card-action-color: var(--task-action-danger); }
.mind-task-accept-button.is-action-intervention { --task-card-action-color: var(--task-action-intervention); }
.mind-task-accept-button:hover:not(:disabled) { --task-card-action-fill: color-mix(in srgb, var(--task-card-action-color), #fff var(--task-card-action-hover-tint)); }
.mind-task-accept-button:focus-visible { outline: 2px solid var(--task-card-action-color); outline-offset: 2px; }
.mind-task-accept-button:disabled { --task-card-hover-action-opacity: .45; cursor: default; opacity: .45; }
.mind-task-accept-button.is-suppressed { visibility: hidden; pointer-events: none; }
.task-administrator-shield { flex: none; }
@media (hover: hover) and (pointer: fine) {
  .mind-task-accept-button {
    --task-card-action-height: 20px;
    --task-card-action-padding: 6px;
    --task-card-action-font-size: 11px;
    --task-card-action-line-height: 16px;
  }
  .mind-task-accept-button.is-hover-action {
    opacity: 0;
    pointer-events: none;
  }
  :global(.mind-node-task-composite:is(:hover, :focus-within) .mind-task-accept-button.is-hover-action),
  :global(.task-board-card:is(:hover, :focus-within) .mind-task-accept-button.is-hover-action) {
    opacity: var(--task-card-hover-action-opacity, 1);
    pointer-events: auto;
  }
}
</style>
