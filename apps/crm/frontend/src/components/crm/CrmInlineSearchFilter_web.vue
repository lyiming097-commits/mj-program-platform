<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { ChevronDown } from '@lucide/vue';
import CrmInlineFilterMenu from './CrmInlineFilterMenu_web.vue';

const props = defineProps({
  modelValue: { type: String, default: '' },
  options: { type: Array, default: () => [] },
  label: { type: String, required: true },
  placeholder: { type: String, default: '请选择' },
  searchPlaceholder: { type: String, default: '搜索' },
  emptyText: { type: String, default: '无匹配选项' },
  matchOption: { type: Function, default: null },
  disabled: Boolean,
});
const emit = defineEmits(['update:modelValue']);
const root = ref(null), trigger = ref(null), menu = ref(null);
const open = ref(false), query = ref(''), active = ref(0), position = ref({});
const uid = useId(), triggerId = `${uid}-inline-filter`, menuId = `${uid}-inline-options`;
const options = computed(() => props.options.filter(option => !query.value.trim() || (props.matchOption
  ? props.matchOption(query.value.trim(), option)
  : `${option.label} ${option.value} ${option.searchText || ''}`.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase()))));
const selectedLabel = computed(() => props.options.find(option => option.value === props.modelValue)?.displayLabel
  || props.options.find(option => option.value === props.modelValue)?.label || props.placeholder);

function updatePosition() {
  if (!open.value || !root.value) return;
  const rect = root.value.getBoundingClientRect();
  position.value = { left: `${rect.left}px`, top: `${rect.top}px`, width: `${rect.width}px`, maxHeight: `${Math.max(80, Math.min(280, innerHeight - rect.top - 12))}px` };
}
async function showMenu() {
  if (props.disabled || open.value) return;
  query.value = '';
  active.value = Math.max(0, props.options.findIndex(option => option.value === props.modelValue));
  open.value = true;
  await nextTick();
  updatePosition();
  menu.value?.querySelector('input')?.focus();
  scrollActive();
}
async function closeMenu(restoreFocus = false) {
  open.value = false;
  if (restoreFocus) { await nextTick(); trigger.value?.focus({ preventScroll: true }); }
}
function select(option) { emit('update:modelValue', option.value); closeMenu(true); }
function scrollActive() { nextTick(() => document.getElementById(`${menuId}-option-${active.value}`)?.scrollIntoView({ block: 'nearest' })); }
function keydown(event) {
  if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); closeMenu(true); return; }
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End', 'Enter'].includes(event.key)) return;
  event.preventDefault();
  event.stopPropagation();
  if (event.key === 'Enter') { if (options.value[active.value]) select(options.value[active.value]); return; }
  const last = Math.max(0, options.value.length - 1);
  if (event.key === 'ArrowDown') active.value = Math.min(last, active.value + 1);
  if (event.key === 'ArrowUp') active.value = Math.max(0, active.value - 1);
  if (event.key === 'Home') active.value = 0;
  if (event.key === 'End') active.value = last;
  scrollActive();
}
function outside(event) { if (open.value && !root.value?.contains(event.target) && !menu.value?.contains(event.target)) closeMenu(); }
function onScroll(event) { if (!menu.value?.contains(event.target)) updatePosition(); }
watch(query, () => { active.value = 0; });
watch(options, value => { active.value = Math.min(active.value, Math.max(0, value.length - 1)); });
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
  <div ref="root" class="inline-search-filter" data-crm-filter-surface>
    <button :id="triggerId" ref="trigger" type="button" class="crm-filter-trigger inline-search-trigger" :class="{ 'is-active': modelValue, 'is-open': open }" :disabled="disabled" :aria-label="label" aria-haspopup="listbox" :aria-expanded="open" :aria-controls="open ? menuId : undefined" @click="showMenu" @keydown.down.prevent="showMenu">
      <span class="crm-filter-value">{{ selectedLabel }}</span><ChevronDown :size="14" aria-hidden="true" />
    </button>
    <Teleport to="body">
      <div v-if="open" ref="menu" class="inline-search-menu" :style="position" :data-platform-picker-trigger="triggerId" data-crm-filter-surface>
        <CrmInlineFilterMenu :menu-id="menuId" :label="`${label}选项`" :search-label="`搜索${label}`" :placeholder="searchPlaceholder" v-model:query="query" :options="options" :active-index="active" :selected-value="modelValue" :empty-text="emptyText" align-left highlight-on-hover @highlight="active = $event" @keydown="keydown" @select="select" />
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.inline-search-filter { position:relative; min-width:0; }
.inline-search-trigger { display:flex; align-items:center; justify-content:space-between; gap:8px; width:100%; height:30px; padding:0 8px; font-size:12px; }
.inline-search-trigger svg { flex-shrink:0; }
.inline-search-menu { position:fixed; z-index:var(--mj-layer-menu,90); }
.inline-search-menu :deep(.crm-inline-filter-menu) { position:relative; max-height:inherit; }
.inline-search-menu :deep(.crm-inline-filter-options) { max-height:230px; overflow-y:auto; }
.inline-search-trigger:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
</style>
