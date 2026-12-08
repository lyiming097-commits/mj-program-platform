<script setup lang="ts">
import { computed, nextTick, ref, useId } from 'vue';
import ProjectFilterPopover from './ProjectFilterPopover.vue';
import SchoolFilterSelect from './SchoolFilterSelect.vue';
const props = defineProps<{ from: string; to: string; by: string; people: { id: string; name: string; active?: boolean }[] }>();
const emit = defineEmits<{ apply: [values: { updated_from: string | null; updated_to: string | null; updated_by: string | null }] }>();
const panel = ref<InstanceType<typeof ProjectFilterPopover>>(), last = ref<HTMLInputElement>();
const start = ref(''), end = ref(''), person = ref(''), error = ref(''), id = useId();
const summary = computed(() => [props.from || props.to ? `${props.from || '不限'} 至 ${props.to || '不限'}` : '', props.people.find(p => p.id === props.by)?.name || (props.by ? '已选更新人' : '')].filter(Boolean).join(' · ') || '全部时间 / 人员');
function open() { start.value = props.from; end.value = props.to; person.value = props.by; error.value = ''; }
async function apply() {
  error.value = start.value && end.value && start.value > end.value ? '结束日期不能早于开始日期' : '';
  if (error.value) { await nextTick(); last.value?.focus(); return; }
  emit('apply', { updated_from: start.value || null, updated_to: end.value || null, updated_by: person.value || null }); panel.value?.close();
}
function clear() { start.value = end.value = person.value = ''; apply(); }
</script>
<template><ProjectFilterPopover ref="panel" label="更新时间与更新人筛选" :summary="summary" :active="!!from || !!to || !!by" @open="open" @apply="apply" @clear="clear">
  <label class="updated-filter-field">开始日期<input v-model="start" type="date"/></label>
  <label class="updated-filter-field">结束日期<input ref="last" v-model="end" type="date" :aria-invalid="!!error" :aria-describedby="error ? `${id}-error` : undefined"/></label>
  <p v-if="error" :id="`${id}-error`" class="prototype-error" role="alert">{{ error }}</p>
  <div class="updated-filter-field"><label :for="`${id}-person`">更新人</label><SchoolFilterSelect v-model="person" :input-id="`${id}-person`" :options="people.map(p => ({ value: p.id, label: p.name + (p.active === false ? '（已停用）' : '') }))" placeholder="全部更新人" aria-label="更新人筛选"/></div>
</ProjectFilterPopover></template>
<style scoped>
.updated-filter-field{display:flex;flex-direction:column;gap:6px;margin:10px 0;color:var(--mj-muted);font-size:12px}.updated-filter-field input{width:100%;height:34px;border:1px solid var(--mj-border);border-radius:var(--mj-control-radius,7px);padding:0 10px;background:var(--mj-surface);color:var(--mj-text)}
</style>
