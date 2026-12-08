<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { X } from '@lucide/vue';
import CrmInlineFilterMenu from './CrmInlineFilterMenu_web.vue';

const props = defineProps({
  modelValue: { type: String, default: '' },
  options: { type: Array, default: () => [] },
  label: { type: String, required: true },
  placeholder: { type: String, required: true },
  disabled: Boolean,
});
const emit = defineEmits(['update:modelValue']);
const root = ref(null), trigger = ref(null), menu = ref(null);
const open = ref(false), query = ref(''), active = ref(0), position = ref({});
const uid = useId(), triggerId = `${uid}-visit-date`, menuId = `${uid}-visit-date-options`;
const options = computed(() => props.options.filter(option => option.label.includes(query.value.trim())));
const valueLabel = computed(() => props.options.find(option => option.value === props.modelValue)?.label || props.placeholder);

function updatePosition() {
  if (!open.value || !trigger.value) return;
  const rect = root.value.getBoundingClientRect();
  position.value = { left: `${rect.left}px`, top: `${rect.top}px`, width: `${rect.width}px`, maxHeight: `${Math.max(80, Math.min(252, innerHeight - rect.top - 12))}px` };
}
async function showMenu() {
  if (props.disabled || open.value) return;
  query.value = '';
  active.value = Math.max(0, props.options.findIndex(option => option.value === props.modelValue));
  open.value = true;
  await nextTick();
  updatePosition();
  menu.value?.querySelector('input')?.focus();
}
async function closeMenu(restoreFocus = false) {
  open.value = false;
  if (restoreFocus) { await nextTick(); trigger.value?.focus({ preventScroll: true }); }
}
function select(option) { emit('update:modelValue', option.value); closeMenu(true); }
function keydown(event) {
  if (event.key === 'Escape' && open.value) {
    event.preventDefault(); event.stopPropagation(); closeMenu(true); return;
  }
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End', 'Enter'].includes(event.key)) return;
  event.preventDefault(); event.stopPropagation();
  if (event.key === 'Enter') { if (options.value[active.value]) select(options.value[active.value]); return; }
  const last = Math.max(0, options.value.length - 1);
  if (event.key === 'ArrowDown') active.value = Math.min(last, active.value + 1);
  if (event.key === 'ArrowUp') active.value = Math.max(0, active.value - 1);
  if (event.key === 'Home') active.value = 0;
  if (event.key === 'End') active.value = last;
  nextTick(() => document.getElementById(`${menuId}-option-${active.value}`)?.scrollIntoView({ block: 'nearest' }));
}
function outside(event) {
  if (open.value && !root.value?.contains(event.target) && !menu.value?.contains(event.target)) closeMenu();
}
function onScroll(event) { if (!menu.value?.contains(event.target)) updatePosition(); }
watch(query, () => { active.value = 0; });
watch(() => props.disabled, disabled => { if (disabled) closeMenu(); });
onMounted(() => {
  document.addEventListener('pointerdown', outside, true);
  document.addEventListener('focusin', outside, true);
  window.addEventListener('scroll', onScroll, true);
  window.addEventListener('resize', updatePosition);
});
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', outside, true);
  document.removeEventListener('focusin', outside, true);
  window.removeEventListener('scroll', onScroll, true);
  window.removeEventListener('resize', updatePosition);
});
</script>

<template>
  <div ref="root" class="visit-date-filter" data-crm-filter-surface>
    <button :id="triggerId" ref="trigger" type="button" class="crm-filter-trigger visit-date-trigger" :class="{ 'is-active': modelValue, 'is-open': open }" :disabled="disabled" :aria-label="`筛选${label}`" aria-haspopup="listbox" :aria-expanded="open" :aria-controls="open ? menuId : undefined" @click="showMenu" @keydown.down.prevent="showMenu">
      <span class="crm-filter-value">{{ valueLabel }}</span>
    </button>
    <button v-if="modelValue && !disabled" type="button" class="visit-date-clear" :aria-label="`清除${label}`" @click="emit('update:modelValue', '')"><X :size="12" aria-hidden="true" /></button>
    <Teleport to="body">
      <div v-if="open" ref="menu" class="visit-date-menu" :style="position" :data-platform-picker-trigger="triggerId" data-crm-filter-surface>
        <CrmInlineFilterMenu :menu-id="menuId" :label="`${label}选项`" :search-label="`搜索${label}`" :placeholder="placeholder" v-model:query="query" :options="options" :active-index="active" :selected-value="modelValue" highlight-on-hover @highlight="active = $event" @keydown="keydown" @select="select" />
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.visit-date-filter { position:relative; min-width:0; }
.visit-date-trigger { width:100%; height:30px; padding:0 5px; font-size:12px; }
.visit-date-trigger.is-active { padding-right:20px; }
.visit-date-clear { position:absolute; top:5px; right:2px; display:grid; place-items:center; width:20px; height:20px; border:0; border-radius:4px; color:var(--mj-primary,#2563eb); background:transparent; }
.visit-date-clear:hover { background:var(--mj-primary-soft,#eff6ff); }
.visit-date-menu { position:fixed; z-index:var(--mj-layer-dialog-menu,180); }
.visit-date-menu :deep(.crm-inline-filter-menu) { position:relative; max-height:inherit; }
.visit-date-menu :deep(.crm-filter-option) { padding-left:4px; padding-right:4px; }
.visit-date-menu :deep(.crm-filter-search) { padding-left:4px; padding-right:4px; }
button:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
</style>
