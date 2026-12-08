<script setup>
import { onBeforeUnmount, ref, watch } from 'vue';
import { LoaderCircle } from '@lucide/vue';
import { resolveLegacyProposal, legacyProposalError } from '../ui/legacy-proposal-navigation.js';

const props = defineProps({ state: { type: Object, required: true }, api: { type: Object, required: true }, profile: String, identityKey: String, allowed: Boolean, canCreate: Boolean, suspended: Boolean });
const emit = defineEmits(['navigate']);
const pending = ref(true), error = ref('');
let generation = 0, controller;
async function load() {
  const current = ++generation;
  controller?.abort(); controller = new AbortController();
  const signal = controller.signal;
  error.value = ''; pending.value = true;
  if (props.suspended) return;
  if (!props.allowed) { pending.value = false; error.value = '暂无校方项目访问权限。'; return; }
  try {
    const query = await resolveLegacyProposal({ state: props.state, api: props.api, profile: props.profile, canCreate: props.canCreate, signal });
    if (current === generation && !signal.aborted) emit('navigate', query);
  } catch (reason) {
    if (current === generation && !signal.aborted) { error.value = legacyProposalError(reason); pending.value = false; }
  }
}
watch(() => [JSON.stringify(props.state), props.identityKey, props.allowed, props.canCreate, props.suspended], load, { immediate: true, flush: 'sync' });
onBeforeUnmount(() => { generation++; controller?.abort(); });
</script>

<template>
  <section class="legacy-proposal-redirect" aria-label="项目提议定位" :aria-busy="pending">
    <template v-if="pending"><LoaderCircle :size="20" class="legacy-proposal-spinner" aria-hidden="true"/><h1>正在打开项目提议</h1><p role="status">{{ suspended ? '请先完成当前确认。' : '正在确认提议与所属项目，请稍候…' }}</p></template>
    <template v-else><h1>无法打开提议</h1><p role="alert">{{ error }}</p><div class="legacy-proposal-actions"><button v-if="allowed" type="button" class="button prototype-button" @click="load">重试</button><button type="button" class="button prototype-button" @click="emit('navigate', {})">返回项目列表</button></div></template>
  </section>
</template>

<style scoped>
.legacy-proposal-redirect { flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--mj-space, 12px); margin: var(--mj-space, 10px); padding: var(--mj-space, 12px); background: var(--mj-surface, white); color: var(--mj-muted); border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); text-align: center; }
h1 { margin: 0; font-size: var(--mj-title-size, 16px); font-weight: 600; color: var(--mj-text); }
p { margin: 0; overflow-wrap: anywhere; }
.legacy-proposal-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: var(--mj-space, 10px); }
.legacy-proposal-spinner { color: var(--mj-primary); animation: legacy-proposal-spin 1s linear infinite; }
@keyframes legacy-proposal-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .legacy-proposal-spinner { animation: none; } }
</style>
