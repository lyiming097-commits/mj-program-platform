<script setup>
defineProps({
  title: { type: String, default: "" },
  disabled: Boolean,
  suppressed: Boolean,
});
const emit = defineEmits(["click"]);
</script>

<template>
  <button type="button" class="task-card-progress-button" :class="{ 'is-suppressed': suppressed }"
    :disabled="disabled || suppressed" :aria-label="`登记：${title}`" title="登记处理"
    :aria-hidden="suppressed ? 'true' : undefined" aria-haspopup="dialog"
    data-node-meta="progress" data-no-drag data-ai-action="task.card.progress"
    @pointerdown.stop @click.stop="emit('click', $event)" @dblclick.stop.prevent
    @contextmenu.stop.prevent @keydown.stop @keyup.stop>登记</button>
</template>

<style scoped>
.task-card-progress-button {
  --progress-button-fill: color-mix(in srgb, var(--task-action-default), #fff var(--task-card-action-tint));
  --progress-button-width: 36px;
  --progress-button-height: 20px;
  flex: 0 0 var(--progress-button-width);
  align-self: flex-start;
  width: var(--progress-button-width);
  height: var(--progress-button-height);
  margin-left: auto;
  padding: 0;
  border: 1px solid var(--progress-button-fill);
  border-radius: 4px;
  background: var(--progress-button-fill);
  color: #fff;
  font: inherit;
  font-size: 11px;
  line-height: 18px;
  white-space: nowrap;
  cursor: pointer;
  visibility: hidden;
  opacity: 0;
  transition: opacity 140ms ease;
}
:global(.mind-node-task-composite:is(:hover, :focus-within) .task-card-progress-button),
:global(.task-board-card:is(:hover, :focus-within) .task-card-progress-button) {
  visibility: visible;
  opacity: 1;
}
.task-card-progress-button:hover:not(:disabled) { --progress-button-fill: color-mix(in srgb, var(--task-action-default), #fff var(--task-card-action-hover-tint)); }
.task-card-progress-button:focus-visible { outline: 2px solid var(--task-primary); outline-offset: -2px; }
.task-card-progress-button:disabled { cursor: default; opacity: .45; }
.task-card-progress-button.is-suppressed { visibility: hidden !important; opacity: 0 !important; }
@media (prefers-reduced-motion: reduce) { .task-card-progress-button { transition: none; } }
</style>
