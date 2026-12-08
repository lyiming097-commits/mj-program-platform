<script setup>
import { ChevronDown } from '@lucide/vue';

// Presentation only: callers own values, validation and popup lifecycles.
defineProps({
  as: { type: String, default: 'div' },
  size: { type: String, default: 'control' },
  selected: Boolean,
  invalid: Boolean,
  disabled: Boolean,
  chevron: Boolean,
  expanded: Boolean,
});
</script>

<template>
  <component :is="as" class="platform-picker-control"
    :class="[`platform-picker-size-${size}`, { 'is-selected': selected, 'is-invalid': invalid, 'is-disabled': disabled, 'has-chevron': chevron }]"
    :disabled="as === 'button' ? disabled : undefined" :aria-disabled="disabled || undefined" data-platform-picker-frame>
    <slot /><slot name="suffix" />
    <ChevronDown v-if="chevron" :size="14" class="platform-picker-chevron" :class="{ 'is-expanded': expanded }" aria-hidden="true" focusable="false" />
  </component>
</template>

<style scoped>
.platform-picker-control {
  --picker-height: var(--mj-control-height, 36px);
  --picker-radius: var(--mj-control-radius, 8px);
  position: relative;
  display: flex;
  align-items: center;
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  height: var(--picker-height);
  min-height: var(--picker-height);
  flex-shrink: 0;
  border: 1px solid var(--wm-border, #cbd5e1);
  border-radius: var(--picker-radius);
  background: #fff;
  color: var(--wm-text, #475569);
  font: inherit;
}
.platform-picker-size-compact { --picker-height: var(--mj-filter-compact-height, 30px); --picker-radius: 6px; }
.platform-picker-size-filter { --picker-height: var(--mj-filter-height, 32px); }
.platform-picker-control.is-selected { border-color: #93c5fd; background: #eff6ff; }
@media (min-width: 768px) {
  .platform-picker-control:where(.platform-picker-size-control,.platform-picker-size-form,.platform-picker-size-field).is-selected { border-color: var(--wm-border, #cbd5e1); background: #fff; }
}
@media (hover: hover) { .platform-picker-control:where(:not(.is-disabled)):hover { border-color: #94a3b8; } }
.platform-picker-control:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 2px #dbeafe; outline: none; }
.platform-picker-control.is-invalid,
.platform-picker-control[aria-invalid=true],
.platform-picker-control:has(.platform-picker-trigger[aria-invalid=true]) { border-color: var(--mj-danger, #f87171); }
.platform-picker-control.is-disabled { background: #f8fafc; opacity: .6; }
.platform-picker-control:deep(.platform-picker-trigger) {
  display: block;
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  height: 100%;
  min-height: 0;
  flex: 1 1 auto;
  border: 0;
  border-radius: inherit;
  background: transparent;
  padding: 0 var(--picker-tail-width, 30px) 0 9px;
  color: inherit;
  font: inherit;
  font-size: 13px;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  outline: none;
  box-shadow: none;
}
button.platform-picker-control { gap: 7px; padding: 0 9px; font-size: 13px; text-align: left; cursor: pointer; }
button.platform-picker-control.has-chevron { padding-right: var(--picker-tail-width, 30px); }
button.platform-picker-control > :deep(span:first-child) { min-width: 0; flex: 1; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.platform-picker-control > :deep(svg) { flex-shrink: 0; }
.platform-picker-chevron { position: absolute; top: 50%; right: 8px; width: 14px; height: 14px; transform: translateY(-50%) rotate(0deg); transition: transform 150ms ease; color: var(--mj-text-muted, #64748b); pointer-events: none; }
.platform-picker-chevron.is-expanded { transform: translateY(-50%) rotate(180deg); }
@media (prefers-reduced-motion: reduce) { .platform-picker-chevron { transition: none; } }
.platform-picker-control:deep(button.platform-picker-trigger) { cursor: pointer; }
.platform-picker-control:deep(.platform-picker-trigger:disabled), button.platform-picker-control:disabled { cursor: not-allowed; }
</style>
