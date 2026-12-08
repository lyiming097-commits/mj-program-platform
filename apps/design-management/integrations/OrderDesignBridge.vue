<script setup>
import { ref, watch, onBeforeUnmount } from 'vue';
import { ExternalLink, Send, RefreshCw } from '@lucide/vue';
import { apiGet, apiPost } from '@/api';
const props = defineProps({ order: Object, suspended: Boolean });
const emit = defineEmits(['blocked']);
const info = ref(null), loading = ref(false), error = ref('');
let generation = 0;
let alive = true;
const labels = { pending: '待接单', in_progress: '设计中', completed: '已完成' };
async function load() {
  const current = ++generation; loading.value = true; error.value = ''; info.value = null;
  try {
    const data = await apiGet(`/api/production-order-new/sales-orders/${props.order.id}/design-tasks`);
    if (!alive || current !== generation) return;
    if (!Array.isArray(data?.sourceLines) || !(data.items === null || Array.isArray(data.items)) || typeof data.revision !== 'string') throw new Error('设计任务返回数据异常，请刷新核对。');
    info.value = data;
  }
  catch (reason) { if (alive && current === generation) error.value = reason.message; }
  finally { if (alive && current === generation) loading.value = false; }
}
async function publish() {
  if (loading.value || props.suspended || !info.value?.canPublish || !info.value?.sourceLines?.length) return;
  loading.value = true; error.value = ''; emit('blocked', true);
  try { await apiPost(`/api/production-order-new/sales-orders/${props.order.id}/design-tasks`, { revision: info.value.revision }); if (alive) await load(); }
  catch (reason) { if (alive) error.value = reason.message; }
  finally { if (alive) { loading.value = false; emit('blocked', false); } }
}
watch(() => props.order.id, load, { immediate: true });
onBeforeUnmount(() => { alive = false; generation++; emit('blocked', false); });
</script>
<template>
  <section class="mt-4 border-t border-slate-200 pt-4" aria-label="定制设计任务">
    <div class="flex flex-wrap items-center gap-2"><h4 class="mr-auto text-sm font-semibold text-slate-700">定制产品设计</h4><button class="secondary-button inline-flex items-center gap-1" :disabled="loading" @click="load"><RefreshCw :size="14" />刷新</button><a class="secondary-button inline-flex items-center gap-1" :href="`/design-management/tasks/?orderId=${encodeURIComponent(order.id)}`" target="_blank" rel="noopener noreferrer"><ExternalLink :size="14" />打开设计系统</a><button v-if="info?.canPublish" class="primary-button inline-flex items-center gap-1" :disabled="loading || suspended || !info?.sourceLines?.length" @click="publish"><Send :size="14" />下发设计</button></div>
    <p v-if="error || info?.syncError" class="mt-3 text-sm text-orange-700" role="alert">{{ error || info.syncError }}</p><p v-if="loading" class="mt-3 text-sm text-slate-500" role="status">正在读取设计任务…</p>
    <p v-if="info" class="mt-2 text-xs text-slate-400">当前已保存 {{ info.sourceLines.length }} 个定制产品；设计状态独立展示，本阶段仍由商务完成确认。</p>
    <table v-if="info?.items?.length" class="mt-3 w-full text-left text-sm"><thead class="bg-slate-50 text-xs text-slate-500"><tr><th class="p-2">定制产品</th><th class="p-2">设计人员</th><th class="p-2">状态</th><th class="p-2">交付版本</th></tr></thead><tbody><tr v-for="task in info.items" :key="task.id" class="border-b border-slate-100"><td class="p-2">{{ task.source.productName }}<span v-if="task.hasSourceChange" class="ml-2 text-xs text-orange-600">要求待确认</span></td><td class="p-2">{{ task.assigneeName || '待分配' }}</td><td class="p-2">{{ labels[task.status] }}</td><td class="p-2">{{ task.deliveryCount ? `V${task.deliveryCount}` : '未交付' }}</td></tr></tbody></table>
    <p v-else-if="info?.items && !loading" class="py-5 text-center text-sm text-slate-400">暂无已下发的设计任务</p>
  </section>
</template>
