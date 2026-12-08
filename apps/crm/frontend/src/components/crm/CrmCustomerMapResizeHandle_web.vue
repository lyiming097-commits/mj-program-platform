<script setup>
import { GripVertical } from '@lucide/vue';

defineProps({
  label: { type: String, required: true },
  controls: { type: String, required: true },
  width: { type: Number, required: true },
  bounds: { type: Object, required: true },
  disabled: Boolean,
  active: Boolean,
});
defineEmits(['start', 'move', 'end', 'keydown', 'reset']);
</script>

<template>
  <div role="separator" aria-orientation="vertical" :aria-label="label" :aria-controls="controls"
    :aria-valuemin="bounds.min" :aria-valuemax="bounds.max" :aria-valuenow="width" :aria-valuetext="`${width}像素`"
    :aria-disabled="disabled" :tabindex="disabled ? -1 : 0" :title="label"
    class="crm-map-panel-resizer" :class="{ 'is-active': active }"
    @pointerdown.stop.prevent="$emit('start', $event)" @pointermove.stop="$emit('move', $event)"
    @pointerup.stop="$emit('end', $event)" @pointercancel.stop="$emit('end', $event)"
    @lostpointercapture="$emit('end', $event)" @keydown="$emit('keydown', $event)"
    @mousedown.stop @click.stop @dblclick.stop="$emit('reset')">
    <span class="crm-map-resize-grip" aria-hidden="true"><GripVertical :size="14" /></span>
  </div>
</template>

<style scoped>
.crm-map-panel-resizer { position:absolute; inset:0 auto 0 -9px; z-index:49; width:18px; cursor:col-resize; touch-action:none; outline:none; }
.crm-map-panel-resizer::after { content:''; position:absolute; inset:0 8px; background:transparent; transition:background 120ms; }
.crm-map-panel-resizer:is(:hover,:focus-visible,.is-active)::after { background:var(--mj-primary,#2563eb); }
.crm-map-resize-grip { position:absolute; z-index:1; top:min(68%,calc(100% - 48px)); left:1px; display:grid; place-items:center;
  width:16px; height:44px; border:1px solid #94a3b8; border-radius:4px; background:#f8fafc; color:#526b79; box-shadow:0 1px 3px #0f172a1a; }
.crm-map-panel-resizer:is(:hover,:focus-visible,.is-active) .crm-map-resize-grip { color:#1d4ed8; border-color:#2563eb; background:#eff6ff; }
.crm-map-panel-resizer:focus-visible .crm-map-resize-grip { outline:2px solid #2563eb; outline-offset:2px; }
.crm-map-panel-resizer[aria-disabled="true"] { cursor:default; pointer-events:none; opacity:.45; }
</style>
