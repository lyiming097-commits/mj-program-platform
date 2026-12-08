<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { Sparkles } from '@lucide/vue';
import { apiDelete, apiGet, apiPost } from '@/api';
import { BASE } from './api';

const props = defineProps({ id: String, revision: Number, identity: String, disabled: Boolean });
const emit = defineEmits(['saved', 'refresh']);
const task = ref(null), enabled = ref(false), error = ref(''), busy = ref(false);
const active = computed(() => ['queued', 'running'].includes(task.value?.status));
let controller, timer;
const path = () => BASE + `proposals/${props.id}/ai-rewrites/`;

function stop() {
  clearTimeout(timer);
  controller?.abort();
  controller = undefined;
}

async function request(operation) {
  stop();
  const local = controller = new AbortController();
  busy.value = true;
  error.value = '';
  try {
    await operation(local.signal);
    if (local.signal.aborted) return;
    if (active.value) timer = window.setTimeout(poll, 1500);
  } catch (cause) {
    if (local.signal.aborted) return;
    if ([401, 403, 404].includes(Number(cause.status))) {
      enabled.value = false;
      task.value = null;
    } else {
      error.value = cause.message || '暂时无法读取 AI 修改任务，请重试。';
    }
  } finally {
    if (!local.signal.aborted) busy.value = false;
  }
}

function update(next, signal) {
  if (signal.aborted) return;
  task.value = next;
  if (next?.status === 'succeeded' && next.result?.revision > props.revision) emit('saved');
}

function refresh() {
  return request(async signal => {
    const data = await apiGet(path(), null, { signal });
    if (signal.aborted) return;
    enabled.value = data.enabled;
    update(data.task, signal);
  });
}

function poll() {
  const endpoint = path() + `${task.value.id}/`;
  return request(async signal => update(await apiGet(endpoint, null, { signal }), signal));
}

function start(retry = false) {
  const retryTask = retry && task.value?.id;
  return request(async signal => update(await apiPost(path(), {
    revision: props.revision, ...(retryTask ? { retry_task: retryTask } : {}),
  }, { signal }), signal));
}

function cancel() {
  const endpoint = path() + `${task.value.id}/`;
  return request(async signal => update(await apiDelete(endpoint, { signal }), signal));
}

watch(() => [props.id, props.identity], () => {
  stop();
  enabled.value = false;
  task.value = null;
  if (props.id) void refresh();
}, { immediate: true });
onBeforeUnmount(stop);
</script>

<template>
  <div v-if="enabled" class="proposal-ai-rewrite prototype-desktop-only">
    <div>
      <button v-if="!active" type="button" class="prototype-button" :disabled="busy || disabled" @click="start()">
        <Sparkles :size="16" aria-hidden="true"/>AI 修改提议
      </button>
      <button v-if="active" type="button" class="prototype-button" :disabled="busy || disabled" @click="cancel">取消 AI 修改</button>
      <button v-if="['failed', 'cancelled'].includes(task?.status)" type="button" class="prototype-text-button"
        :disabled="busy || disabled" @click="task.error_code === 'source_changed' ? start() : start(true)">重试 AI 修改</button>
    </div>
    <p class="prototype-help">生成成功后自动保存为新的执行稿修订。</p>
    <p v-if="active" role="status">{{ task.status === 'queued' ? 'AI 修改正在排队' : '正在生成新的执行稿' }}</p>
    <p v-else-if="task?.status === 'succeeded' && task.result?.revision > revision" role="status">AI 修订已保存。保存当前编辑或刷新提议后可查看。</p>
    <p v-else-if="task?.status === 'cancelled'" role="status">已取消 AI 修改。</p>
    <p v-if="error || task?.error" role="alert" class="prototype-error">
      {{ error || task.error }}
      <button v-if="error" type="button" class="prototype-text-button" :disabled="busy" @click="refresh">核对任务</button>
      <button v-if="task?.error_code === 'source_changed'" type="button" class="prototype-text-button"
        :disabled="disabled" @click="emit('refresh')">刷新提议</button>
    </p>
  </div>
</template>

<style scoped>
.proposal-ai-rewrite { margin-block: 8px 12px; }
.proposal-ai-rewrite > div { display: flex; flex-wrap: wrap; gap: 8px; }
.proposal-ai-rewrite p { margin: 6px 0 0; }
</style>
