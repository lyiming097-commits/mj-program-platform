<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
const props = defineProps({ modelValue: { type: String, default: '' }, options: { type: Array, default: () => [] }, label: String, disabled: Boolean, suspended: Boolean });
const emit = defineEmits(['update:modelValue']);
const open = ref(false), trigger = ref(null), panel = ref(null), position = ref({});
const values = computed(() => props.modelValue.split(',').filter(Boolean));
const caption = computed(() => values.value.length === 1 ? props.options.find(option => option.value === values.value[0])?.label : values.value.length ? `已选${values.value.length}项` : props.label);
function place() {
  if (!open.value || !trigger.value) return;
  const box = trigger.value.getBoundingClientRect();
  position.value = { left: `${Math.max(8, Math.min(box.left, innerWidth - 200))}px`, top: `${Math.min(box.bottom + 4, innerHeight - 200)}px`, maxHeight: `${Math.max(180, innerHeight - box.bottom - 16)}px` };
}
function close(focus = false) { open.value = false; if (focus) trigger.value?.focus(); }
function outside(event) { if (!trigger.value?.contains(event.target) && !panel.value?.contains(event.target)) close(); }
async function toggle() { open.value = !open.value; if (open.value) { place(); await nextTick(); panel.value?.querySelector('input')?.focus(); } }
function select(value) { const selected = new Set(values.value); selected.has(value) ? selected.delete(value) : selected.add(value); emit('update:modelValue', props.options.filter(option => selected.has(option.value)).map(option => option.value).join(',')); }
watch(open, value => {
  for (const type of ['pointerdown', 'focusin']) document[value ? 'addEventListener' : 'removeEventListener'](type, outside);
  window[value ? 'addEventListener' : 'removeEventListener']('resize', place);
  window[value ? 'addEventListener' : 'removeEventListener']('scroll', place, true);
}, { flush: 'sync' });
watch(() => props.suspended || props.disabled, value => { if (value) close(); });
onBeforeUnmount(() => close());
</script>
<template>
  <button ref="trigger" type="button" class="opportunity-multi-filter" :class="{ 'is-active': modelValue }" :disabled="disabled" :aria-label="label" aria-haspopup="dialog" :aria-expanded="open" @click="toggle">{{ caption }}</button>
  <Teleport to="body"><div v-if="open" ref="panel" role="dialog" :aria-label="label" class="opportunity-multi-options" :style="position" @keydown.esc.stop.prevent="close(true)">
    <label><input type="checkbox" :checked="values.length === options.length" @change="emit('update:modelValue', values.length === options.length ? '' : options.map(option => option.value).join(','))" />全部</label>
    <label v-for="option in options" :key="option.value"><input type="checkbox" :checked="values.includes(option.value)" @change="select(option.value)" />{{ option.label }}</label>
    <button type="button" @click="emit('update:modelValue', ''); close(true)">清空筛选</button>
  </div></Teleport>
</template>
<style scoped>
.opportunity-multi-filter { width: 100%; height: 30px; overflow: hidden; border: 1px solid #e2e8f0; border-radius: 6px; background: #f8fafc; padding: 0 8px; color: #64748b; font-size: 12px; white-space: nowrap; }
.opportunity-multi-filter.is-active { border-color: #bfdbfe; background: #eff6ff; color: #2563eb; }
.opportunity-multi-filter:disabled { opacity: .5; }
.opportunity-multi-options { position: fixed; z-index: 110; width: 192px; overflow: auto; padding: 6px; border: 1px solid #e2e8f0; border-radius: 8px; background: white; box-shadow: 0 8px 24px #0f172a26; color: #334155; font-size: 12px; }
label { display: flex; gap: 8px; align-items: center; padding: 8px; cursor: pointer; }
label:hover { background: #eff6ff; }
input { accent-color: #2563eb; }
.opportunity-multi-options button { width: 100%; padding: 6px; color: #2563eb; }
</style>
