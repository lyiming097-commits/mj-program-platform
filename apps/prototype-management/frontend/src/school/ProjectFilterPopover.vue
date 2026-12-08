<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, useId } from 'vue';
import { ChevronDown, X } from '@lucide/vue';
defineProps<{ label: string; summary: string; active: boolean }>();
const emit = defineEmits<{ open: []; apply: []; clear: [] }>();
const open = ref(false), trigger = ref<HTMLButtonElement | null>(null), panel = ref<HTMLElement | null>(null);
const position = ref<Record<string, string>>({}), id = useId();
let frame = 0;
function place() {
  if (!open.value || !trigger.value || !panel.value) return;
  const anchor = trigger.value.getBoundingClientRect(), padding = 12;
  const width = Math.min(320, window.innerWidth - padding * 2);
  const below = window.innerHeight - anchor.bottom - padding - 6, above = anchor.top - padding - 6;
  const upwards = below < panel.value.scrollHeight && above > below;
  position.value = {
    width: `${width}px`, left: `${Math.max(padding, Math.min(anchor.left, window.innerWidth - padding - width))}px`,
    top: upwards ? 'auto' : `${anchor.bottom + 6}px`, bottom: upwards ? `${window.innerHeight - anchor.top + 6}px` : 'auto',
    maxHeight: `${Math.max(80, upwards ? above : below)}px`,
  };
}
function schedulePlace() { cancelAnimationFrame(frame); frame = requestAnimationFrame(place); }
async function close(restoreFocus = true) {
  if (!open.value) return;
  open.value = false;
  if (restoreFocus) { await nextTick(); trigger.value?.focus({ preventScroll: true }); }
}
async function toggle() {
  if (open.value) { await close(); return; }
  emit('open'); open.value = true;
  await nextTick(); place(); panel.value?.querySelector<HTMLInputElement>('input')?.focus();
}
function inside(target: Node) {
  if (trigger.value?.contains(target) || panel.value?.contains(target)) return true;
  // SearchSelect teleports its listbox; treat that owned menu as part of the panel.
  return [...(panel.value?.querySelectorAll('[aria-controls]') || [])].some(control =>
    document.getElementById(control.getAttribute('aria-controls') || '')?.contains(target));
}
function outside(event: Event) { if (open.value && event.target instanceof Node && !inside(event.target)) close(false); }
function keyboard(event: KeyboardEvent) {
  if (open.value && event.key === 'Escape' && !event.defaultPrevented) {
    event.preventDefault(); event.stopPropagation(); close();
  }
}
onMounted(() => {
  document.addEventListener('pointerdown', outside, true);
  document.addEventListener('focusin', outside);
  window.addEventListener('keydown', keyboard);
  window.addEventListener('resize', schedulePlace);
  window.addEventListener('scroll', schedulePlace, true);
});
onBeforeUnmount(() => {
  cancelAnimationFrame(frame);
  document.removeEventListener('pointerdown', outside, true);
  document.removeEventListener('focusin', outside);
  window.removeEventListener('keydown', keyboard);
  window.removeEventListener('resize', schedulePlace);
  window.removeEventListener('scroll', schedulePlace, true);
});
defineExpose({ close });
</script>
<template>
  <button ref="trigger" type="button" class="column-filter-trigger" :class="{ active }" :title="summary"
    :aria-label="`${label}：${summary}`" aria-haspopup="dialog" :aria-expanded="open" :aria-controls="`${id}-panel`" @click="toggle">
    <span>{{ summary }}</span><ChevronDown :size="13"/>
  </button>
  <Teleport to="body">
    <section v-if="open" :id="`${id}-panel`" ref="panel" class="project-filter-popover" :style="position" role="dialog" :aria-labelledby="`${id}-title`">
      <header><h2 :id="`${id}-title`">{{ label }}</h2><button type="button" class="prototype-icon-button" :aria-label="`关闭${label}`" @click="close()"><X :size="16"/></button></header>
      <form novalidate @submit.prevent="emit('apply')">
        <slot/>
        <footer><button type="button" class="prototype-button" @click="emit('clear')">清除</button><button type="submit" class="prototype-button primary">应用</button></footer>
      </form>
    </section>
  </Teleport>
</template>
<style scoped>
.column-filter-trigger{display:flex;align-items:center;justify-content:space-between;gap:3px;width:100%;height:var(--mj-field-height,32px);padding:0 6px;border:1px solid var(--mj-field-border,var(--mj-border));border-radius:var(--mj-field-radius,var(--mj-control-radius));background:var(--mj-field-background,var(--mj-surface));color:var(--mj-field-text,var(--mj-muted));font-size:var(--mj-field-font-size,12px);text-align:left}
.column-filter-trigger span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.column-filter-trigger svg{flex-shrink:0}
.column-filter-trigger.active{color:var(--mj-primary);border-color:#93c5fd;background:var(--mj-primary-soft)}
.project-filter-popover{position:fixed;z-index:var(--mj-layer-menu,1300);overflow:auto;padding:12px;border:1px solid var(--mj-border);border-radius:var(--panel-radius);background:var(--mj-surface);box-shadow:0 8px 24px #0f172a1a;font-size:13px}
.project-filter-popover header{display:flex;align-items:center;justify-content:space-between;margin-bottom:12px}
.project-filter-popover h2{font-size:13px;font-weight:600}
.project-filter-popover footer{display:flex;justify-content:flex-end;gap:8px;margin-top:16px}
.column-filter-trigger:is(:focus-visible,[aria-expanded='true']){outline:none;border-color:var(--mj-field-focus-border);box-shadow:var(--mj-field-focus-shadow)}
</style>
