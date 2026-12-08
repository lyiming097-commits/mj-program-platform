<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { nextTick, onMounted, ref, watch } from 'vue';
import { ShieldCheck } from '@lucide/vue';
import { PROCUREMENT_PERMISSION_OPTIONS } from '../../domain/permission-options.js';

const props = defineProps({
  selected: String,
  summaries: { type: Object, default: () => ({}) },
  disabled: Boolean,
  focusSelected: Boolean,
});
const emit = defineEmits(['select']);
const choices = ref(null);

async function revealSelected() {
  if (!props.focusSelected) return;
  await nextTick();
  const selected = choices.value?.querySelector('[aria-pressed="true"]');
  const scroll = choices.value?.closest('.permission-choice-list');
  if (!selected || !scroll) return;
  selected.focus({ preventScroll: true });
  const item = selected.getBoundingClientRect();
  const viewport = scroll.getBoundingClientRect();
  if (item.bottom > viewport.bottom) scroll.scrollTop += item.bottom - viewport.bottom + 4;
  else if (item.top < viewport.top) scroll.scrollTop -= viewport.top - item.top + 4;
}

onMounted(revealSelected);
watch(() => props.selected, revealSelected, { flush: 'post' });
</script>

<template>
  <div ref="choices" class="permission-choices" role="group" aria-label="权限类型">
    <ProcurementDisabledHint v-for="permission in PROCUREMENT_PERMISSION_OPTIONS" :key="permission.id" :disabled="disabled" reason="正在办理或读取数据，请稍候再操作。"><button

      type="button" class="permission-choice" :aria-label="permission.label"
      :aria-pressed="selected === permission.id" :disabled="disabled"
      @click="emit('select', permission.id)"
    >
      <span class="permission-choice-heading">
        <ShieldCheck class="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>{{ permission.label }}</span>
      </span>
      <span class="permission-choice-description">{{ permission.note }}</span>
      <span class="permission-choice-counts">{{ summaries[permission.id]?.memberCount ?? '—' }} 人 · 配置来源 {{ summaries[permission.id]?.sourceCount ?? '—' }}</span>
    </button></ProcurementDisabledHint>
  </div>
</template>

<style scoped>
.permission-choices { display: flex; flex-direction: column; gap: 7px; }
.permission-choice { display: flex; width: 100%; flex-direction: column; gap: 5px; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); padding: 10px; color: var(--mj-body); text-align: left; }
.permission-choice:hover { border-color: var(--mj-primary); background: var(--mj-primary-soft, #eff6ff); }
.permission-choice[aria-pressed="true"] { border-color: var(--mj-primary); background: var(--mj-primary-soft, #eff6ff); color: var(--mj-primary); }
.permission-choice:focus-visible { outline: 2px solid var(--mj-primary); outline-offset: 2px; }
.permission-choice:disabled { cursor: not-allowed; opacity: .6; }
.permission-choice-heading { display: flex; min-width: 0; align-items: center; gap: 7px; font-size: 14px; font-weight: 700; line-height: 20px; }
.permission-choice-description, .permission-choice-counts { color: var(--mj-muted); font-size: 12px; line-height: 18px; }
</style>
