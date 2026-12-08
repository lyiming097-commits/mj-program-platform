<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { ChevronDown, X } from '@lucide/vue';
import { hasOpenChildPicker, pickerContains } from '@platform-ui/picker-dom.js';

const props = defineProps({
  label: { type: String, required: true },
  summary: { type: String, default: '' },
  scopeKey: { type: String, default: '' },
});
const emit = defineEmits(['clear']);
const root = ref(null), trigger = ref(null), panel = ref(null), open = ref(false);
const position = ref({});
const id = `inventory-filter-${useId()}`;
const title = computed(() => props.summary || `全部${props.label}`);
let frame = 0, observer, outsidePointer = null;

function updatePosition() {
  if (!open.value || !trigger.value || !panel.value) return;
  const anchor = trigger.value.getBoundingClientRect();
  const viewport = window.visualViewport;
  const left = (viewport?.offsetLeft || 0) + 8, top = (viewport?.offsetTop || 0) + 8;
  const right = left + (viewport?.width || innerWidth) - 16;
  const bottom = top + (viewport?.height || innerHeight) - 16;
  const width = Math.min(320, right - left);
  const below = bottom - anchor.bottom - 5, above = anchor.top - top - 5;
  const upwards = below < Math.min(panel.value.scrollHeight, 280) && above > below;
  position.value = {
    width: `${width}px`, left: `${Math.max(left, Math.min(anchor.left, right - width))}px`,
    top: upwards ? 'auto' : `${Math.max(top, anchor.bottom + 5)}px`,
    bottom: upwards ? `${innerHeight - anchor.top + 5}px` : 'auto',
    maxHeight: `${Math.max(0, upwards ? above : below)}px`,
  };
}
function schedulePosition() { cancelAnimationFrame(frame); frame = requestAnimationFrame(updatePosition); }
function contains(target) { return pickerContains(root.value, target); }
async function close(restoreFocus = false) {
  open.value = false;
  if (restoreFocus) { await nextTick(); trigger.value?.focus(); }
}
async function toggle() {
  if (open.value) return close(true);
  open.value = true;
  await nextTick();
  updatePosition();
  panel.value?.focus();
}
function keydown(event) {
  if (event.defaultPrevented || event.key !== 'Escape' || !contains(event.target)) return;
  // Candidate menus own the first Escape, including menus teleported to body.
  if (hasOpenChildPicker(panel.value)) return;
  event.preventDefault(); event.stopPropagation();
  void close(true);
}
function pointerdown(event) { outsidePointer = contains(event.target) ? null : event.pointerId; }
function pointerup(event) {
  if (outsidePointer === event.pointerId && !contains(event.target)) void close();
  outsidePointer = null;
}
function focusin(event) { if (!contains(event.target)) void close(); }
function clear() { emit('clear'); void close(true); }

watch(open, value => {
  if (value) {
    document.addEventListener('pointerdown', pointerdown, true);
    document.addEventListener('pointerup', pointerup, true);
    document.addEventListener('focusin', focusin);
    document.addEventListener('keydown', keydown);
    window.addEventListener('scroll', schedulePosition, true);
    window.addEventListener('resize', schedulePosition);
    window.visualViewport?.addEventListener('resize', schedulePosition);
    nextTick(() => {
      if (!panel.value) return;
      observer = new ResizeObserver(schedulePosition); observer.observe(panel.value);
    });
  } else cleanup();
});
function cleanup() {
  document.removeEventListener('pointerdown', pointerdown, true);
  document.removeEventListener('pointerup', pointerup, true);
  document.removeEventListener('focusin', focusin);
  document.removeEventListener('keydown', keydown);
  window.removeEventListener('scroll', schedulePosition, true);
  window.removeEventListener('resize', schedulePosition);
  window.visualViewport?.removeEventListener('resize', schedulePosition);
  observer?.disconnect(); cancelAnimationFrame(frame); outsidePointer = null;
}
watch(() => props.scopeKey, () => close());
onBeforeUnmount(cleanup);
</script>

<template>
  <div ref="root" class="wm-inventory-column-filter">
    <button :id="id" ref="trigger" type="button" class="wm-inventory-column-trigger"
      :class="{ 'is-active': summary, 'is-open': open, 'has-clear': summary }"
      :aria-label="`${label}筛选`" :title="title" :aria-expanded="open" :aria-controls="`${id}-panel`"
      aria-haspopup="dialog" @click="toggle">
      <span>{{ title }}</span><ChevronDown class="wm-inventory-column-chevron" :size="12" aria-hidden="true" />
    </button>
    <button v-if="summary" type="button" class="wm-inventory-column-clear" :aria-label="`清空${label}列筛选`"
      @mousedown.prevent @click="clear"><X :size="12" aria-hidden="true" /></button>
    <Teleport to="body">
      <section v-if="open" :id="`${id}-panel`" ref="panel" role="dialog" :aria-label="`${label}列筛选条件`"
        :data-platform-picker-trigger="id" tabindex="-1" class="wm-inventory-column-menu" :style="position">
        <header><strong>{{ label }}筛选</strong><button type="button" :aria-label="`关闭${label}筛选`" @click="close(true)"><X :size="14" /></button></header>
        <div class="wm-inventory-column-fields"><slot /></div>
        <footer><button type="button" @click="clear">清空本列</button><button type="button" @click="close(true)">关闭</button></footer>
      </section>
    </Teleport>
  </div>
</template>

<style scoped>
.wm-inventory-column-filter { position: relative; width: 100%; min-width: 0; height: 28px; }
.wm-inventory-column-trigger { display: flex; align-items: center; justify-content: space-between; gap: 5px; width: 100%; height: 28px; min-height: 28px; border: 1px solid var(--mj-filter-border); border-radius: var(--mj-filter-radius); background: var(--mj-filter-surface); color: var(--mj-body); padding: 0 7px; font: inherit; font-size: 12px; cursor: pointer; }
.wm-inventory-column-trigger span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.wm-inventory-column-trigger svg { flex-shrink: 0; }
.wm-inventory-column-trigger.has-clear { padding-right: 25px; }
.wm-inventory-column-trigger.is-active, .wm-inventory-column-trigger.is-open { border-color: var(--mj-filter-hover-border); background: var(--mj-filter-selected-surface); color: var(--mj-primary); }
.wm-inventory-column-trigger:hover { border-color: var(--mj-filter-hover-border); }
.wm-inventory-column-trigger:focus-visible { outline: 2px solid var(--mj-focus-outline); outline-offset: -2px; }
.wm-inventory-column-clear { position: absolute; right: 4px; top: 4px; display: grid; place-items: center; width: 20px; height: 20px; min-height: 20px; padding: 0; border: 0; border-radius: 4px; color: var(--mj-muted); background: transparent; cursor: pointer; }
.wm-inventory-column-menu { position: fixed; z-index: 90; box-sizing: border-box; overflow: auto; border: 1px solid var(--mj-filter-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); padding: 10px; color: var(--mj-body); box-shadow: 0 8px 24px rgb(15 23 42 / 12%); font-size: 12px; }
.wm-inventory-column-menu header, .wm-inventory-column-menu footer { display: flex; align-items: center; justify-content: space-between; gap: 7px; }
.wm-inventory-column-menu header { margin-bottom: 10px; }
.wm-inventory-column-menu header button { display: grid; place-items: center; min-height: 24px; width: 24px; padding: 0; border: 0; border-radius: 4px; background: transparent; color: var(--mj-muted); cursor: pointer; }
.wm-inventory-column-fields { display: grid; gap: 10px; }
.wm-inventory-column-menu footer { justify-content: flex-end; margin-top: 10px; padding-top: 7px; border-top: 1px solid var(--mj-border); }
.wm-inventory-column-menu footer button { min-height: 28px; border: 1px solid var(--mj-filter-border); border-radius: var(--mj-filter-radius); background: var(--mj-surface); color: var(--mj-body); padding: 0 9px; cursor: pointer; }
.wm-inventory-column-menu button:focus-visible, .wm-inventory-column-clear:focus-visible { outline: 2px solid var(--mj-focus-outline); outline-offset: 2px; }
@media (min-width: 1024px) {
  .wm-inventory-column-chevron { transition: transform 160ms ease; }
  .wm-inventory-column-trigger[aria-expanded="true"] .wm-inventory-column-chevron { transform: rotate(180deg); }
}
@media (prefers-reduced-motion: reduce) {
  .wm-inventory-column-chevron { transition: none; }
}
</style>
