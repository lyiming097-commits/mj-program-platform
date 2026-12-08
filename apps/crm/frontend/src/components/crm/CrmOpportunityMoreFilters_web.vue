<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId } from 'vue';
import { SlidersHorizontal, X } from '@lucide/vue';
import { GLOBAL_FILTER_DISMISS_EVENT } from '@/router-lite';
import { anomalyNoteFilterCount, anomalyNoteFilterOptions, anomalyNoteRoles, mallSolutionStatusOptions } from './mall-opportunity-amounts_web.js';

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  noteFilters: { type: Object, default: () => ({}) },
  loading: Boolean,
  error: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue', 'update:noteFilters', 'open', 'retry']);
const triggerRef = ref(null);
const panelRef = ref(null);
const open = ref(false);
const draft = ref([]);
const draftNoteFilters = ref({});
const activeCount = computed(() => props.modelValue.length + anomalyNoteFilterCount(props.noteFilters));
const panelStyle = ref({});
const panelId = `${useId()}-opportunity-more-filters`;
let positionFrame = 0;

function containsTarget(target) {
  return triggerRef.value?.contains(target) || panelRef.value?.contains(target);
}

function updatePosition() {
  if (!open.value || !triggerRef.value || !panelRef.value) return;
  const anchor = triggerRef.value.getBoundingClientRect();
  const viewport = window.visualViewport;
  const left = (viewport?.offsetLeft || 0) + 8;
  const top = (viewport?.offsetTop || 0) + 8;
  const right = left + (viewport?.width || window.innerWidth) - 16;
  const bottom = top + (viewport?.height || window.innerHeight) - 16;
  const width = Math.min(panelRef.value.offsetWidth, right - left);
  const below = bottom - anchor.bottom - 5;
  const above = anchor.top - top - 5;
  const upwards = below < panelRef.value.offsetHeight && above > below;
  panelStyle.value = {
    left: `${Math.max(left, Math.min(anchor.left, right - width))}px`,
    top: upwards ? 'auto' : `${Math.max(top, anchor.bottom + 5)}px`,
    bottom: upwards ? `${window.innerHeight - anchor.top + 5}px` : 'auto',
    maxWidth: `${right - left}px`,
    maxHeight: `${Math.max(0, upwards ? above : below)}px`,
  };
}

function schedulePosition(event) {
  if (!open.value || panelRef.value?.contains(event?.target)) return;
  cancelAnimationFrame(positionFrame);
  positionFrame = requestAnimationFrame(updatePosition);
}

async function close({ apply = true, restoreFocus = false } = {}) {
  if (!open.value) return;
  if (apply) {
    emit('update:modelValue', [...draft.value]);
    emit('update:noteFilters', { ...draftNoteFilters.value });
  }
  open.value = false;
  if (restoreFocus) {
    await nextTick();
    triggerRef.value?.focus();
  }
}

async function toggle() {
  if (open.value) return close();
  emit('open');
  draft.value = [...props.modelValue];
  draftNoteFilters.value = Object.fromEntries(anomalyNoteRoles.map(role => [role.key, props.noteFilters[role.key] || '']));
  open.value = true;
  await nextTick();
  updatePosition();
  (panelRef.value?.querySelector('input:not(:disabled)') || panelRef.value)?.focus();
}

function dismissOutside(event) {
  if (open.value && !containsTarget(event.target)) close();
}

function dismissGlobally() {
  close();
}

function resetDraft() {
  draft.value = [];
  draftNoteFilters.value = Object.fromEntries(anomalyNoteRoles.map(role => [role.key, '']));
}

function onKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    close({ apply: false, restoreFocus: true });
  }
  if (!event.target.matches('input[type="checkbox"]')) return;
  const controls = [...panelRef.value.querySelectorAll('input[type="checkbox"]')];
  const index = controls.indexOf(event.target);
  if (['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
    event.preventDefault();
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? controls.length - 1
      : (index + (['ArrowRight', 'ArrowDown'].includes(event.key) ? 1 : -1) + controls.length) % controls.length;
    controls[next]?.focus();
  }
}

onMounted(() => {
  document.addEventListener('pointerdown', dismissOutside, true);
  document.addEventListener('focusin', dismissOutside, true);
  window.addEventListener('resize', schedulePosition);
  window.addEventListener('scroll', schedulePosition, true);
  window.visualViewport?.addEventListener('resize', schedulePosition);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, dismissGlobally);
});
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', dismissOutside, true);
  document.removeEventListener('focusin', dismissOutside, true);
  window.removeEventListener('resize', schedulePosition);
  window.removeEventListener('scroll', schedulePosition, true);
  window.visualViewport?.removeEventListener('resize', schedulePosition);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, dismissGlobally);
  cancelAnimationFrame(positionFrame);
});
</script>

<template>
  <button
    ref="triggerRef" type="button" data-crm-filter-surface
    class="crm-filter-trigger h-[34px] shrink-0 gap-1.5 px-3 text-[13px]"
    :class="{ 'is-active': activeCount, 'is-open': open }"
    aria-label="更多筛选" aria-haspopup="dialog" :aria-expanded="open" :aria-controls="panelId"
    @click="toggle" @keydown.esc.stop.prevent="close({ apply: false, restoreFocus: true })"
  >
    <SlidersHorizontal class="h-3.5 w-3.5" aria-hidden="true" />
    更多筛选<span v-if="activeCount" class="font-bold">（{{ activeCount }}）</span>
  </button>
  <Teleport to="body">
    <div
      v-if="open" :id="panelId" ref="panelRef" role="dialog" aria-label="更多筛选" tabindex="-1"
      data-crm-filter-surface class="fixed z-[90] w-[440px] overflow-auto rounded-lg border border-slate-200 bg-white text-[13px] text-slate-700 shadow-lg"
      :style="panelStyle" @keydown="onKeydown"
    >
      <div class="space-y-3 p-4">
        <div class="flex items-start gap-4">
          <span :id="`${panelId}-label`" class="w-20 shrink-0 pt-1 font-semibold text-slate-500">方案情况</span>
          <div role="group" :aria-labelledby="`${panelId}-label`" class="flex flex-wrap items-center gap-x-4 gap-y-2">
            <label v-for="option in mallSolutionStatusOptions" :key="option.value" class="inline-flex min-h-7 cursor-pointer items-center gap-1.5 whitespace-nowrap" :class="{ 'text-blue-600': draft.includes(option.value), 'opacity-50': loading || error }">
              <input v-model="draft" type="checkbox" :value="option.value" :disabled="loading || Boolean(error)" class="h-3.5 w-3.5 accent-blue-600" />
              {{ option.label }}
            </label>
          </div>
        </div>
        <div v-for="role in anomalyNoteRoles" :key="role.key" class="flex items-start gap-4">
          <span :id="`${panelId}-${role.key}-label`" class="w-20 shrink-0 pt-1 font-semibold text-slate-500">{{ role.label }}说明</span>
          <div role="radiogroup" :aria-labelledby="`${panelId}-${role.key}-label`" class="flex flex-wrap items-center gap-x-4 gap-y-2">
            <label v-for="option in anomalyNoteFilterOptions" :key="option.value" class="inline-flex min-h-7 cursor-pointer items-center gap-1.5 whitespace-nowrap" :class="{ 'text-blue-600': draftNoteFilters[role.key] === option.value, 'opacity-50': loading || error }">
              <input v-model="draftNoteFilters[role.key]" type="radio" :name="`${panelId}-${role.key}`" :value="option.value" :disabled="loading || Boolean(error)" class="h-3.5 w-3.5 accent-blue-600" />
              {{ option.label }}
            </label>
          </div>
        </div>
        <p class="text-xs leading-5 text-slate-400">按当前有效说明筛选，多项条件需同时满足。</p>
      </div>
      <p v-if="loading" role="status" class="px-4 pb-3 text-xs text-slate-500">方案情况加载中…</p>
      <div v-else-if="error" role="alert" class="flex items-center gap-2 px-4 pb-3 text-xs text-red-600">
        方案情况加载失败
        <button type="button" class="font-semibold text-blue-600" @click="emit('retry')">重试</button>
      </div>
      <div class="flex items-center justify-between border-t border-slate-100 bg-slate-50 px-4 py-2">
        <button type="button" class="inline-flex h-8 items-center gap-1 text-xs text-slate-500 hover:text-blue-600" @click="resetDraft"><X class="h-3.5 w-3.5" aria-hidden="true" />重置</button>
        <button type="button" class="h-8 rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700" @click="close({ restoreFocus: true })">完成</button>
      </div>
    </div>
  </Teleport>
</template>
