<script setup>
import { computed, nextTick, onMounted, onUpdated, ref, useId, watch } from 'vue';
import { useDisabledToast } from '@/composables/useDisabledToast.js';
import { ownsInteraction } from '@/utils/interactionLayer.js';

const props = defineProps({
  disabled: Boolean,
  reason: { type: String, default: '' },
  label: { type: String, default: '' },
  region: Boolean,
});
const emit = defineEmits(['blocked']);
const root = ref(null);
const inferredLabel = ref('');
function readLabel() {
  if (props.label) return;
  const control = root.value?.querySelector('button, input, textarea, [role="combobox"]');
  inferredLabel.value = control?.getAttribute('aria-label') || control?.getAttribute('title') || control?.textContent?.trim() || (props.region ? '锁定区域' : '当前控件');
}
onMounted(readLabel);
onUpdated(readLabel);
const id = `disabled-reason-${useId()}`;
const description = computed(() => props.disabled ? props.reason.trim() : '');
const notify = useDisabledToast();
function activate(event) {
  if (!props.disabled) return;
  if (event.type === 'keydown' && (event.target !== root.value || event.repeat || !['Enter', ' '].includes(event.key))) return;
  event.preventDefault();
  event.stopPropagation();
  if (!ownsInteraction(root.value)) return;
  notify(description.value);
  emit('blocked', { reason: description.value });
}
watch(() => props.disabled, async disabled => {
  const element = root.value;
  const active = element?.ownerDocument.activeElement;
  const owned = element && (active === element || element.contains(active));
  await nextTick();
  if (!owned || !element?.isConnected || !ownsInteraction(element)) return;
  if (disabled) element.focus({ preventScroll: true });
  else if (active === element) element.querySelector('button:not(:disabled), input:not(:disabled), [tabindex="0"]')?.focus({ preventScroll: true });
}, { flush: 'pre' });
</script>

<template>
  <component :is="region ? 'div' : 'span'" ref="root" class="wm-disabled-hint"
    :class="{ 'is-disabled': disabled, 'is-region': region }"
    :role="disabled ? 'button' : undefined" :tabindex="disabled ? 0 : undefined"
    :aria-label="disabled ? `${label || inferredLabel}：不可操作说明` : undefined"
    :aria-describedby="disabled ? id : undefined" :title="description || undefined"
    @click.capture="activate" @keydown.capture="activate">
    <span class="wm-disabled-hint-content" :inert="disabled && region ? true : undefined"><slot /></span>
    <span v-if="disabled" :id="id" class="sr-only">{{ description }}</span>
  </component>
</template>

<style>
.wm-disabled-hint, .wm-disabled-hint-content { display: contents; }
.wm-disabled-hint.is-disabled { display: inline-flex; position: relative; align-items: center; vertical-align: middle; min-width: 0; border-radius: var(--mj-radius-control, 8px); cursor: not-allowed; }
.wm-disabled-hint.is-disabled > .wm-disabled-hint-content { pointer-events: none; }
.wm-disabled-hint.is-disabled > .wm-disabled-hint-content > * { pointer-events: none; }
.wm-disabled-hint.is-disabled:focus-visible, .wm-disabled-region:focus-visible { outline: 2px solid var(--mj-focus-outline, #2563eb); outline-offset: -2px; }
.wm-disabled-hint.is-region.is-disabled { display: block; position: relative; min-height: 0; }
.wm-dialog-form > .wm-disabled-hint.is-region { flex: 1; min-height: 0; overflow: auto; }
.wm-disabled-hint.is-region > .wm-disabled-hint-content { display: contents; }
</style>
