<script setup>
import { computed, inject, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { hasOpenChildPicker, pickerContains } from '@platform-ui/picker-dom.js';

defineProps({ label: { type: String, required: true } });
const activeMenu = inject('movementToolbarMenu', ref(null));
const id = `wm-movement-menu-${useId()}`;
const triggerId = `${id}-trigger`;
const trigger = ref(null), menu = ref(null), root = ref(null);
const open = computed(() => activeMenu.value === id);
const position = ref({ visibility: 'hidden' });
let frame, observer;
const controls = 'button:not(:disabled), input:not(:disabled), [href], [tabindex]:not([tabindex="-1"])';
const visible = element => element.getClientRects().length && !element.closest('[inert]');

function contains(target) {
  return pickerContains(root.value, target) || pickerContains(menu.value, target);
}
function updatePosition() {
  if (!open.value || !trigger.value || !menu.value) return;
  const anchor = trigger.value.getBoundingClientRect();
  const viewport = window.visualViewport;
  const left = (viewport?.offsetLeft || 0) + 8;
  const top = (viewport?.offsetTop || 0) + 8;
  const right = left + (viewport?.width || window.innerWidth) - 16;
  const bottom = top + (viewport?.height || window.innerHeight) - 16;
  const below = Math.max(0, bottom - anchor.bottom - 5);
  const above = Math.max(0, anchor.top - top - 5);
  const upwards = below < Math.min(menu.value.scrollHeight, 280) && above > below;
  const width = Math.min(280, right - left);
  position.value = {
    width: `${width}px`, maxHeight: `${Math.min(360, upwards ? above : below)}px`,
    left: `${Math.max(left, Math.min(anchor.right - width, right - width))}px`,
    top: upwards ? 'auto' : `${Math.max(top, anchor.bottom + 5)}px`,
    bottom: upwards ? `${window.innerHeight - anchor.top + 5}px` : 'auto',
  };
}
function schedulePosition() {
  if (!open.value) return;
  cancelAnimationFrame(frame);
  frame = requestAnimationFrame(updatePosition);
}
async function close(restoreFocus = false) {
  if (!open.value) return;
  activeMenu.value = null;
  if (restoreFocus) { await nextTick(); trigger.value?.focus({ preventScroll: true }); }
}
function toggle() { if (open.value) void close(true); else activeMenu.value = id; }
function outside(event) { if (open.value && !contains(event.target)) void close(); }
function keydown(event) {
  if (!open.value || !contains(event.target) || hasOpenChildPicker(menu.value)) return;
  if (event.key === 'Escape') {
    event.preventDefault(); event.stopPropagation(); void close(true);
  } else if (event.key === 'Tab' && menu.value?.contains(event.target)) {
    const items = [...menu.value.querySelectorAll(controls)].filter(visible);
    if ((event.shiftKey && event.target === items[0]) || (!event.shiftKey && event.target === items.at(-1))) {
      event.preventDefault();
      const outsideControls = [...document.querySelectorAll(controls)].filter(element => visible(element) && !menu.value.contains(element));
      const target = event.shiftKey ? trigger.value : outsideControls[outsideControls.indexOf(trigger.value) + 1];
      void close().then(() => (target || trigger.value)?.focus({ preventScroll: true }));
    }
  }
}
watch(open, async value => {
  observer?.disconnect();
  if (!value) return;
  position.value = { visibility: 'hidden' };
  await nextTick();
  if (!open.value) return;
  updatePosition();
  await nextTick();
  if (!open.value) return;
  menu.value?.querySelector(controls)?.focus({ preventScroll: true });
  observer = new ResizeObserver(schedulePosition);
  observer.observe(trigger.value);
  observer.observe(menu.value);
});
onMounted(() => {
  document.addEventListener('pointerdown', outside, true);
  document.addEventListener('focusin', outside, true);
  document.addEventListener('keydown', keydown, true);
  window.addEventListener('resize', schedulePosition);
  window.addEventListener('scroll', schedulePosition, true);
  window.visualViewport?.addEventListener('resize', schedulePosition);
  window.visualViewport?.addEventListener('scroll', schedulePosition);
});
onBeforeUnmount(() => {
  observer?.disconnect(); cancelAnimationFrame(frame);
  document.removeEventListener('pointerdown', outside, true);
  document.removeEventListener('focusin', outside, true);
  document.removeEventListener('keydown', keydown, true);
  window.removeEventListener('resize', schedulePosition);
  window.removeEventListener('scroll', schedulePosition, true);
  window.visualViewport?.removeEventListener('resize', schedulePosition);
  window.visualViewport?.removeEventListener('scroll', schedulePosition);
  if (open.value) activeMenu.value = null;
});
</script>

<template>
  <span ref="root" class="wm-movement-popover-anchor">
    <button :id="triggerId" ref="trigger" type="button" class="wm-secondary-button"
      :aria-label="label" aria-haspopup="dialog" :aria-expanded="open" :aria-controls="open ? id : undefined"
      @click="toggle" @keydown.down.prevent="activeMenu = id"><slot name="trigger">{{ label }}</slot></button>
    <Teleport to="body">
      <div v-if="open" :id="id" ref="menu" class="wm-movement-popover" :style="position"
        role="dialog" aria-modal="false" :aria-label="label" :data-platform-picker-trigger="triggerId">
        <slot />
      </div>
    </Teleport>
  </span>
</template>
