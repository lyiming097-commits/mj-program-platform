<script setup>
defineProps({
  width: { type: Number, required: true },
  minimum: { type: Number, required: true },
  maximum: { type: Number, required: true },
  label: { type: String, required: true },
  controls: String,
  disabled: Boolean,
  dragging: Boolean,
});
const emit = defineEmits(['start', 'move', 'end', 'resize-key']);
</script>

<template>
  <div class="preview-sidebar-divider" :class="{ 'is-dragging': dragging }" role="separator"
    :tabindex="disabled ? -1 : 0" :aria-label="label" :aria-controls="controls" aria-orientation="vertical"
    :aria-valuenow="Math.round(width)" :aria-valuemin="minimum" :aria-valuemax="Math.round(maximum)"
    :aria-valuetext="`${Math.round(width)} 像素`" :aria-disabled="disabled"
    title="左右拖动调整宽度，也可使用左右方向键；Home 最窄，End 最宽"
    @pointerdown="emit('start', $event)" @pointermove="emit('move', $event)"
    @pointerup="emit('end', $event)" @pointercancel="emit('end', $event)" @lostpointercapture="emit('end', $event)"
    @keydown="emit('resize-key', $event)" />
</template>

<style scoped>
.preview-sidebar-divider{--divider-hit-width:9px;--divider-grip-width:3px;--divider-grip-height:32px;position:relative;grid-column:2;grid-row:1 / -1;z-index:1;justify-self:start;align-self:stretch;width:var(--divider-hit-width);border-left:1px solid var(--mj-border,#e2e8f0);background:transparent;cursor:col-resize;touch-action:none;user-select:none}
.preview-sidebar-divider::after{position:absolute;left:2px;top:50%;width:var(--divider-grip-width);height:var(--divider-grip-height);border-radius:var(--divider-grip-width);background:var(--mj-muted,#64748b);opacity:.45;transform:translateY(-50%);content:'';pointer-events:none}
.preview-sidebar-divider:is(:hover,:focus-visible,.is-dragging):not([aria-disabled=true]){border-color:var(--mj-primary,#2563eb)}
.preview-sidebar-divider:is(:hover,:focus-visible,.is-dragging):not([aria-disabled=true])::after{background:var(--mj-primary,#2563eb);opacity:1}
.preview-sidebar-divider:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:-2px}
.preview-sidebar-divider[aria-disabled=true]{cursor:default}
</style>
