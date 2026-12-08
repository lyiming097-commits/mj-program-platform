<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { PlatformDetailDrawer } from '@platform-ui';
import { X } from '@lucide/vue';
import { loadCustomer } from '@/api/crmParityApi';
import { trackPageWrite, useUnsavedChangesGuard } from '@/composables/useUnsavedChangesGuard';

const props = defineProps({ suspended: Boolean, partyLabel: { type: String, default: '签订单位' }, restoreFocus: Function });
const emit = defineEmits(['close', 'created']);
const frame = ref(null);
const ready = ref(false);
const error = ref('');
const dirty = ref(false);
const busy = ref(false);
const resolving = ref(false);
const savedId = ref('');
const generation = ref(0);
const requestId = crypto.randomUUID();
const source = `/crm/?presentation=customer-create&requestId=${encodeURIComponent(requestId)}`;
const trigger = document.activeElement;
let timeout;
let releaseWrite = null;
let alive = true;
useUnsavedChangesGuard(() => dirty.value || busy.value);

function setBusy(value) {
  busy.value = value;
  if (value && !releaseWrite) trackPageWrite(() => new Promise(resolve => { releaseWrite = resolve; }));
  if (!value && releaseWrite) { releaseWrite(); releaseWrite = null; }
}

function close() {
  if (busy.value || resolving.value) return;
  if (ready.value && !savedId.value) {
    frame.value?.contentWindow?.postMessage({ type: 'crm-customer-create:close', requestId }, location.origin);
  } else emit('close');
}

async function resolveCustomer() {
  if (resolving.value || !savedId.value) return;
  resolving.value = true;
  error.value = '';
  try {
    const customer = await loadCustomer(savedId.value);
    if (!alive) return;
    if (!customer?.id || customer.deleted) throw new Error('新增客户暂时无法读取');
    emit('created', customer);
  } catch (reason) {
    if (alive) error.value = `客户已保存到 CRM，带入${props.partyLabel}失败：${reason?.message || '请重试'}`;
  } finally {
    if (alive) resolving.value = false;
  }
}

function receive(event) {
  if (event.origin !== location.origin || event.source !== frame.value?.contentWindow || event.data?.requestId !== requestId) return;
  const data = event.data;
  if (data.type === 'crm-customer-create:state' && !savedId.value) {
    const wasReady = ready.value;
    ready.value = data.ready === true;
    dirty.value = data.dirty === true;
    setBusy(data.busy === true);
    error.value = typeof data.error === 'string' ? data.error : '';
    if (ready.value || error.value) window.clearTimeout(timeout);
    if (ready.value && !wasReady) window.setTimeout(() => frame.value?.focus(), 0);
  } else if (data.type === 'crm-customer-create:created' && !savedId.value && typeof data.customerId === 'string' && data.customerId) {
    savedId.value = data.customerId;
    dirty.value = false;
    setBusy(false);
    resolveCustomer();
  } else if (data.type === 'crm-customer-create:closed' && !savedId.value && !busy.value) emit('close');
}

function startTimeout() {
  window.clearTimeout(timeout);
  timeout = window.setTimeout(() => {
    if (!ready.value) error.value = 'CRM 客户详情加载超时，请重试';
  }, 20000);
}

function retry() {
  if (savedId.value) { resolveCustomer(); return; }
  if (dirty.value || busy.value) return;
  ready.value = false;
  error.value = '';
  generation.value += 1;
  startTimeout();
}

onMounted(() => { window.addEventListener('message', receive); startTimeout(); });
onBeforeUnmount(() => {
  alive = false;
  setBusy(false);
  window.removeEventListener('message', receive);
  window.clearTimeout(timeout);
  nextTick(() => {
    if (props.restoreFocus) props.restoreFocus();
    else if (trigger?.isConnected) trigger.focus({ preventScroll: true });
  });
});
</script>

<template>
  <Teleport to="body">
    <iframe :key="generation" ref="frame" :src="source" :title="`新增${partyLabel}：CRM 客户详情`"
      data-crm-overlay class="fixed crm-buyer-create-frame" :class="{ 'is-ready': ready && !savedId }"
      :inert="suspended || !ready || Boolean(savedId) || undefined" />
  </Teleport>
  <PlatformDetailDrawer :open="!ready || Boolean(savedId)" class="buyer-create-loading" labelled-by="buyer-create-loading-title" @close="close">
    <header class="buyer-create-header"><h2 id="buyer-create-loading-title">新增{{ partyLabel }}</h2><button type="button" :aria-label="`关闭新增${partyLabel}`" :disabled="resolving" @click="close"><X :size="18" /></button></header>
    <div class="buyer-create-status">
      <template v-if="error"><p role="alert">{{ error }}</p><button type="button" class="primary-button" @click="retry">{{ savedId ? `重新带入${partyLabel}` : '重试' }}</button></template>
      <p v-else role="status">{{ savedId ? '正在带入新增客户…' : '正在打开 CRM 客户详情…' }}</p>
    </div>
  </PlatformDetailDrawer>
</template>

<style scoped>
.crm-buyer-create-frame { position: fixed; inset: 0; z-index: 450; width: 100%; height: 100%; border: 0; visibility: hidden; background: transparent; }
.crm-buyer-create-frame.is-ready { visibility: visible; }
.buyer-create-loading { z-index: 451; }
.buyer-create-header { display: flex; align-items: center; justify-content: space-between; padding: 20px 24px; border-bottom: 1px solid #e2e8f0; }
.buyer-create-header h2 { margin: 0; font-size: 16px; font-weight: 600; }
.buyer-create-header button { padding: 6px; }
.buyer-create-status { padding: 24px; font-size: 14px; color: #64748b; }
.buyer-create-status [role='alert'] { color: #dc2626; margin-bottom: 12px; }
</style>
