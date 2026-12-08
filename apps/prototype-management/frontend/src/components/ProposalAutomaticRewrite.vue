<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { changeRoundApi as api } from '../services/change-round';

const props = defineProps({ id: String, identity: String, task: Object, disabled: Boolean });
const emit = defineEmits(['update', 'invalidated', 'busy-change']);
const current = ref(null), error = ref(''), saving = ref(false);
let timer, request, generation = 0;
const running = computed(() => ['queued', 'running'].includes(current.value?.status));
const label = computed(() => ({
  queued: 'AI 正在排队整理', running: 'AI 正在整理执行稿', succeeded: 'AI 已整理执行稿',
  paused: 'AI 自动整理已暂停',
  failed: current.value?.error_code === 'source_changed' ? '已保留最新人工稿'
    : current.value?.error_code === 'evidence_only' ? '附件提议待人工核对' : 'AI 自动整理未完成',
})[current.value?.status] || '');
function stop() { window.clearTimeout(timer); request?.abort(); generation++; }
function schedule() {
  window.clearTimeout(timer);
  if (running.value && !props.disabled && !saving.value)
    timer = window.setTimeout(() => read(), 2200);
}
async function read(retry = false) {
  if (props.disabled || saving.value || !props.id) return;
  stop();
  const token = generation, controller = request = new AbortController();
  error.value = '';
  if (retry) saving.value = true;
  try {
    if (retry) await api.retryRewrite(props.id, current.value.id, controller.signal);
    const data = await api.proposal(props.id, controller.signal);
    if (token !== generation) return;
    const raw = data.automatic_rewrite || data.automaticRewrite || null;
    const next = raw && { ...raw, error_code: raw.error_code || raw.errorCode };
    current.value = next;
    if (!['queued', 'running'].includes(next?.status)) emit('update', data);
  } catch (reason) {
    if (token !== generation) return;
    const status = Number(reason.status || reason.code);
    if ([401, 403, 404].includes(status)) {
      current.value = null;
      emit('invalidated', reason.message);
    } else error.value = reason.message || '读取自动整理状态失败。';
  } finally {
    if (token === generation) { saving.value = false; schedule(); }
  }
}
watch(() => [props.id, props.identity], () => { stop(); current.value = props.task; saving.value = false; error.value = ''; schedule(); }, { immediate: true });
watch(() => props.task, value => { current.value = value; schedule(); });
watch(() => props.disabled, value => { if (value && !saving.value) stop(); else schedule(); });
watch(saving, value => emit('busy-change', value), { flush: 'sync' });
onBeforeUnmount(() => { stop(); emit('busy-change', false); });
</script>

<template>
  <div v-if="label || error" class="automatic-rewrite">
    <span v-if="label" role="status">{{ label }}</span>
    <span v-if="current?.error && !['source_changed','evidence_only'].includes(current.error_code)" :role="current.status === 'failed' ? 'alert' : 'status'">{{ current.error }}</span>
    <span v-if="error" role="alert">{{ error }}</span>
    <button v-if="current?.retryable" type="button" class="automatic-rewrite-button" :disabled="saving || disabled" @click="read(true)">重试整理</button>
  </div>
</template>

<style scoped>
.automatic-rewrite { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; color: var(--mj-muted, #64748b); font-size: 13px; }
.automatic-rewrite [role="alert"] { color: var(--mj-danger, #dc2626); }
.automatic-rewrite-button { padding: 0; border: 0; background: transparent; color: var(--mj-primary, #2563eb); font: inherit; cursor: pointer; }
.automatic-rewrite-button:disabled { opacity: .6; cursor: default; }
</style>
