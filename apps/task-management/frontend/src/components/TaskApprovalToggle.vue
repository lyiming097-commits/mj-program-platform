<script setup>
import { computed } from "vue";
import { UserRoundPen } from "@lucide/vue";
import { taskHoverHint as vTaskHoverHint } from "@/taskHoverHint";

const props = defineProps({
  required: { type: Boolean, default: false },
  editable: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  readOnlyReason: { type: String, default: "" },
});
const emit = defineEmits(["toggle"]);
const label = computed(() => props.required ? "审批任务" : "非审批任务");
const description = computed(() => props.editable
  ? `${label.value}，点击切换为${props.required ? "非审批任务" : "审批任务"}`
  : `${label.value}${props.readOnlyReason ? `；${props.readOnlyReason}` : ""}`);
function stopEditableEvent(event, preventDefault = false) {
  if (!props.editable) return;
  event.stopPropagation();
  if (preventDefault) event.preventDefault();
}
function toggle(event) {
  if (!props.editable) return;
  stopEditableEvent(event, true);
  if (!props.disabled) emit("toggle", event);
}
</script>

<template>
  <component :is="editable ? 'button' : 'span'" :type="editable ? 'button' : undefined"
    class="task-approval-toggle" :class="{ 'is-required': required, 'is-interactive': editable }"
    :role="editable ? undefined : 'img'" :aria-label="description" v-task-hover-hint="description"
    :aria-pressed="editable ? required : undefined" :disabled="editable ? disabled : undefined"
    @pointerdown="stopEditableEvent($event, true)" @keydown="stopEditableEvent"
    @dblclick="stopEditableEvent($event, true)" @click="toggle">
    <UserRoundPen aria-hidden="true" />
  </component>
</template>

<style scoped>
.task-approval-toggle { --task-approval-idle-border: color-mix(in srgb, var(--task-muted) 20%, transparent); --task-approval-idle-text: color-mix(in srgb, var(--task-muted) 30%, transparent); display: inline-flex; flex: 0 0 var(--task-approval-size, 17px); align-items: center; justify-content: center; box-sizing: border-box; width: var(--task-approval-size, 17px); height: var(--task-approval-size, 17px); padding: 0; border: 1px solid var(--task-approval-idle-border); border-radius: 50%; background: transparent; color: var(--task-approval-idle-text); }
.task-approval-toggle svg { flex: none; width: var(--task-approval-icon-size, 11px); height: var(--task-approval-icon-size, 11px); }
.task-approval-toggle.is-required { border-color: var(--task-primary); background: var(--task-primary-soft); color: var(--task-primary); }
.task-approval-toggle.is-interactive { appearance: none; cursor: pointer; }
.task-approval-toggle.is-interactive:hover:not(:disabled) { border-color: currentColor; }
.task-approval-toggle:focus-visible { outline: 2px solid var(--task-primary); outline-offset: 2px; }
.task-approval-toggle:disabled { cursor: default; }
</style>
