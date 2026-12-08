<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { EMBED_TYPE, EMBED_VERSION, PROCUREMENT_SCHEDULING_PATH, PRODUCTION_SCHEDULING_PATH, schedulingSearch, embeddedProductionPath, procurementSchedulingTarget, validEmbedMessage } from '../domain/scheduling-embed.js';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';

const props = defineProps({ identity: String, search: String, suspended: Boolean, requestLeave: Function });
const emit = defineEmits(['navigate', 'dirty-change', 'busy-change', 'auth-required']);
const frame = ref(null), instanceId = ref(''), src = ref(''), connected = ref(false), issue = ref('');
const remote = ref({ status: 'initializing', busy: true, dirty: false });
const tabs = [{ id: 'tasks', label: '任务列表' }, { id: 'gantt', label: '甘特排程' }];
const search = computed(() => schedulingSearch(props.search));
const view = computed(() => new URLSearchParams(search.value).get('apsView'));
const loading = computed(() => !issue.value && (!connected.value || remote.value.status === 'initializing'));
const locked = computed(() => loading.value || remote.value.busy || Boolean(issue.value));
const independentPath = computed(() => PRODUCTION_SCHEDULING_PATH + search.value);
const awaiting = new Map();
let handshakeTimer, helloTimer, requestId = 0, lastSequence = 0, generation = 0, appliedSearch = '', syncing = false, everReady = false, disposed = false, loadSeen = false, unexpectedLoad = false;

function post(kind, extra = {}) {
  frame.value?.contentWindow?.postMessage({ type: EMBED_TYPE, version: EMBED_VERSION, instanceId: instanceId.value, kind, ...extra }, location.origin);
}
function cancelRequests() {
  for (const pending of awaiting.values()) { clearTimeout(pending.timer); pending.reject(new Error('排程连接已更新，请重试。')); }
  awaiting.clear();
}
function connect() { post('connect'); }
function frameLoaded() {
  if (loadSeen) {
    unexpectedLoad = true; connected.value = false; cancelRequests();
    issue.value = '生产排程页面已重新加载，请重新连接以检查当前状态。';
    return;
  }
  loadSeen = true; connect();
}
function start() {
  generation++; cancelRequests(); clearTimeout(handshakeTimer); clearInterval(helloTimer);
  connected.value = false; issue.value = ''; remote.value = { status: 'initializing', busy: true, dirty: false };
  loadSeen = false; unexpectedLoad = false; instanceId.value = crypto.randomUUID(); requestId = 0; lastSequence = 0; everReady = false; syncing = false;
  appliedSearch = search.value; src.value = embeddedProductionPath(search.value, instanceId.value);
  handshakeTimer = setTimeout(() => { if (!connected.value) { issue.value = '生产排程嵌入功能尚未就绪'; remote.value = { status: 'error', busy: false, dirty: false }; clearInterval(helloTimer); } }, 15000);
  helloTimer = setInterval(connect, 750);
}
function rpc(kind, extra = {}) {
  if (!connected.value || !frame.value?.contentWindow) return Promise.reject(new Error('生产排程嵌入功能尚未就绪'));
  const id = ++requestId;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { awaiting.delete(id); reject(new Error('生产排程连接未响应，当前内容仍保留，请重新连接。')); }, 8000);
    awaiting.set(id, { resolve, reject, timer }); post(kind, { requestId: id, ...extra });
  });
}
async function syncRoute() {
  if (!connected.value || remote.value.status !== 'ready' || syncing || appliedSearch === search.value || remote.value.busy || remote.value.dirty || issue.value) return;
  const current = generation, target = search.value; syncing = true;
  try { const result = await rpc('navigate', { path: PRODUCTION_SCHEDULING_PATH + target });
    if (current !== generation) return;
    if (!result.ok) throw new Error(result.message);
    appliedSearch = target;
  } catch (cause) { if (current === generation) issue.value = cause.message; }
  finally { if (current === generation) { syncing = false; if (!issue.value) void syncRoute(); } }
}
function receive(event) {
  if (disposed || !validEmbedMessage(event, frame.value?.contentWindow, location.origin, instanceId.value) || event.data.sequence <= lastSequence) return;
  const data = event.data; lastSequence = data.sequence;
  if (data.kind === 'connected') { connected.value = true; clearTimeout(handshakeTimer); clearInterval(helloTimer); if(props.suspended)void rpc('suspend',{suspended:true}).catch(cause=>{issue.value=cause.message;}); return; }
  if (!connected.value) return;
  if (data.kind === 'result') {
    const pending = awaiting.get(data.requestId);
    if (pending && typeof data.ok === 'boolean') { clearTimeout(pending.timer); awaiting.delete(data.requestId); pending.resolve(data); }
  } else if (data.kind === 'state') {
    const state = data.state;
    if (!state || typeof state.busy !== 'boolean' || typeof state.dirty !== 'boolean' || !['initializing','ready','denied','error','auth'].includes(state.status)) return;
    remote.value = { status: state.status, dirty: state.dirty, busy: state.busy };
    if (state.status === 'ready') everReady = true;
    if (state.status === 'auth') emit('auth-required');
    void syncRoute();
  } else if (data.kind === 'navigate') {
    const target = typeof data.path === 'string' && procurementSchedulingTarget(data.path, location.origin);
    if (target && remote.value.status === 'ready') { const action=()=>emit('navigate',target); props.requestLeave?props.requestLeave(action):action(); }
  } else if (data.kind === 'auth-required') emit('auth-required');
}
async function prepareLeave({ discard = false } = {}) {
  if (!everReady && issue.value && !connected.value) return true;
  if (loading.value) throw new Error('生产排程正在初始化，请稍后再离开。');
  let result; try { result = await rpc('prepare-leave', { discard }); } catch(cause) { issue.value=cause.message; throw cause; }
  if (!result.ok) throw new Error(result.message || '当前排程不能离开，请先完成操作。');
  return true;
}
async function resume() { if (connected.value) { await syncRoute(); await rpc('resume').catch(cause => { issue.value = cause.message; }); } }
async function retry() {
  if (!everReady || unexpectedLoad) { start(); return; }
  try { connect(); const result = await rpc('state'); if (!result.ok) throw new Error(result.message); await rpc('resume'); issue.value = ''; await syncRoute(); }
  catch (cause) { issue.value = cause.message; }
}
function choose(id) {
  if (id === view.value || locked.value) return;
  const params = new URLSearchParams(search.value); params.set('apsView', id);
  for (const key of ['apsPage','apsRiskPage','apsFocus','apsSheet','apsSheetKind','apsMaster','apsMasterPage','apsMasterSize','apsMasterScope']) params.delete(key);
  const action = () => emit('navigate', PROCUREMENT_SCHEDULING_PATH + schedulingSearch(params.toString()));
  props.requestLeave ? props.requestLeave(action) : action();
}
function tabKey(event, index) {
  const next = ['ArrowRight','ArrowLeft'].includes(event.key) ? (index + 1) % 2 : event.key === 'Home' ? 0 : event.key === 'End' ? 1 : null;
  if (next === null) return; event.preventDefault(); document.getElementById('scheduling-tab-' + tabs[next].id)?.focus(); choose(tabs[next].id);
}
watch(() => props.identity, start, { immediate: true });
watch(search, () => { void syncRoute(); });
watch(() => props.suspended, value => { if (connected.value) void rpc('suspend', { suspended: Boolean(value) }).catch(cause => { issue.value = cause.message; }); });
watch(() => remote.value.dirty, value => emit('dirty-change', value), { immediate: true, flush: 'sync' });
watch(() => loading.value || remote.value.busy, value => emit('busy-change', value), { immediate: true, flush: 'sync' });
onMounted(() => {
  window.addEventListener('message', receive);
  if ((props.search || '') !== search.value) emit('navigate', PROCUREMENT_SCHEDULING_PATH + search.value, true);
});
onBeforeUnmount(() => { disposed = true; generation++; clearTimeout(handshakeTimer); clearInterval(helloTimer); cancelRequests(); window.removeEventListener('message', receive); emit('dirty-change', false); emit('busy-change', false); });
defineExpose({ prepareLeave, resume, discard: () => {} });
</script>

<template>
  <section class="pm-scheduling-embed" aria-labelledby="scheduling-title">
    <h1 id="scheduling-title" class="pm-sr-only">车间排单</h1>
    <div class="pm-scheduling-tabs" role="tablist" aria-label="车间排单视图">
      <ProcurementDisabledHint v-for="(tab,index) in tabs" :key="tab.id" :disabled="locked" :reason="loading ? '正在连接生产排程，请稍候。' : issue || '生产排程正在提交，请稍候。'">
        <button :id="'scheduling-tab-'+tab.id" type="button" role="tab" class="pm-button" :class="{'pm-primary':view===tab.id}" :aria-selected="view===tab.id" aria-controls="scheduling-panel" :tabindex="view===tab.id?0:-1" :disabled="locked" @click="choose(tab.id)" @keydown="tabKey($event,index)">{{ tab.label }}</button>
      </ProcurementDisabledHint>
    </div>
    <div id="scheduling-panel" class="pm-scheduling-panel" role="tabpanel" :aria-labelledby="'scheduling-tab-'+view" :aria-busy="loading">
      <div v-if="loading" class="pm-scheduling-status" role="status">正在连接生产排程…</div>
      <div v-if="issue" class="pm-scheduling-status" role="alert"><p>{{issue}}</p><div class="pm-scheduling-actions"><button class="pm-button" type="button" @click="retry">重新连接</button><a class="pm-button" :href="independentPath" target="_blank" rel="noopener">独立打开生产排程</a></div></div>
      <iframe ref="frame" :key="instanceId" :src="src" :title="'生产排程'+tabs.find(tab=>tab.id===view).label" class="pm-scheduling-frame" :class="{'is-hidden':!connected||loading||Boolean(issue)}" :inert="suspended||Boolean(issue)||undefined" @load="frameLoaded" />
    </div>
  </section>
</template>

<style scoped>
.pm-scheduling-embed{display:flex;flex:1;flex-direction:column;min-height:0;min-width:0;gap:var(--mj-space-3,12px);overflow:hidden}
.pm-scheduling-tabs{display:flex;flex:none;gap:var(--mj-space-2,8px);padding:var(--mj-space-2,8px);background:var(--mj-surface,#fff);border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-panel-radius,8px)}
.pm-scheduling-panel{position:relative;display:flex;flex:1;min-height:0;min-width:0;overflow:hidden}
.pm-scheduling-frame{display:block;flex:1;width:100%;height:100%;min-height:0;border:0;background:var(--mj-workspace,#f1f5f9)}
.pm-scheduling-frame.is-hidden{visibility:hidden;pointer-events:none}
.pm-scheduling-status{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:var(--mj-space-3,12px);padding:var(--mj-space-4,16px);background:var(--mj-surface,#fff);text-align:center;z-index:1}
.pm-scheduling-actions{display:flex;gap:var(--mj-space-2,8px);flex-wrap:wrap;justify-content:center}
</style>
