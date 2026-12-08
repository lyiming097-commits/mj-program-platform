<script setup lang="ts">
import { ref, nextTick } from 'vue';
import ProjectFilterPopover from './ProjectFilterPopover.vue';
const props = withDefaults(defineProps<{ label: string; lower?: string; upper?: string; kind?: 'number' | 'date' }>(), { lower: '', upper: '', kind: 'number' });
const emit = defineEmits<{ apply: [lower: string, upper: string] }>();
const panel = ref<InstanceType<typeof ProjectFilterPopover> | null>(null), first = ref<HTMLInputElement>(), last = ref<HTMLInputElement>();
const min = ref(''), max = ref(''), error = ref('');
function open() { min.value = props.lower; max.value = props.upper; error.value = ''; }
async function apply() {
  min.value = String(min.value).trim(); max.value = String(max.value).trim(); error.value = '';
  if (props.kind === 'number' && [min.value, max.value].some(v => v && (!/^\d+$/.test(v) || !Number.isSafeInteger(Number(v))))) error.value = '请输入非负整数';
  else if (min.value && max.value && (props.kind === 'date' ? min.value > max.value : Number(min.value) > Number(max.value))) error.value = props.kind === 'date' ? '结束日期不能早于开始日期' : '上限不能小于下限';
  if (error.value) { await nextTick(); last.value?.focus(); return; }
  emit('apply', min.value, max.value); panel.value?.close();
}
function clear() { emit('apply', '', ''); panel.value?.close(); }
</script>
<template><ProjectFilterPopover ref="panel" :label="label" :summary="lower || upper ? `${lower || '不限'} 至 ${upper || '不限'}` : '不限'" :active="!!lower || !!upper" @open="open" @apply="apply" @clear="clear"><label class="recycle-range-label">{{ kind === 'date' ? '开始日期' : '最小值' }}<input ref="first" v-model="min" :type="kind" min="0" step="1" :aria-label="`${label}${kind === 'date' ? '开始日期' : '最小值'}`" :aria-invalid="!!error"/></label><label class="recycle-range-label">{{ kind === 'date' ? '结束日期' : '最大值' }}<input ref="last" v-model="max" :type="kind" min="0" step="1" :aria-label="`${label}${kind === 'date' ? '结束日期' : '最大值'}`" :aria-invalid="!!error"/></label><p v-if="error" class="recycle-range-error" role="alert">{{ error }}</p></ProjectFilterPopover></template>
<style scoped>.recycle-range-label{display:flex;flex-direction:column;gap:6px;margin:10px 0;color:var(--mj-muted,#64748b);font-size:12px}.recycle-range-label input{width:100%;height:34px;border:1px solid var(--mj-border,#e2e8f0);border-radius:7px;padding:0 10px;background:#fff;color:var(--mj-text,#0f172a)}.recycle-range-error{color:var(--mj-danger,#dc2626);font-size:12px}</style>
