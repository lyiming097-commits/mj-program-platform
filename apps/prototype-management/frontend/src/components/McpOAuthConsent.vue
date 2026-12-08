<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
const props = defineProps({ client: { type: Object, required: true }, suspended: Boolean, proxy: Boolean, consentRequest: String, platformLogin: String });
const emit = defineEmits(['dirty-change', 'busy-change']);
const loading = ref(true), busy = ref(false), error = ref(''), options = ref(null);
const draft = reactive({ name: '', hours: 24 });
const selectedGrant = ref(''), loginRequired = ref(false);
const consentPath = computed(() => /^[0-9a-f-]{36}$/.test(props.consentRequest || '') ? `mcp-grants/oauth-requests/${props.consentRequest}/` : '');
const grant = computed(() => options.value?.grants?.find(row => row.id === selectedGrant.value));
const framedConsent = window.top !== window.self;
const blocked = computed(() => busy.value || props.suspended || props.proxy || framedConsent);
const dirty = computed(() => !!draft.name || draft.hours !== 24 || !!selectedGrant.value);
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
let generation = 0, disposed = false;
const time = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—';
function discard() { draft.name = ''; draft.hours = 24; selectedGrant.value = ''; }
defineExpose({ discard });
async function load() {
  if (busy.value || props.suspended) return;
  const current = ++generation; loading.value = true; error.value = ''; loginRequired.value = false;
  try {
    if (framedConsent) throw new Error('请在浏览器的新标签页打开授权页面。');
    if (!consentPath.value) throw new Error('授权请求无效，请从客户端重新发起。');
    const config = await props.client.get(consentPath.value);
    if (generation !== current || disposed) return;
    if (config?.permission_mode !== 'follow_system') {
      options.value = null;
      throw new Error('权限跟随功能尚未部署，请等待后端更新后重试。');
    }
    options.value = config;
  } catch (reason) {
    if (generation !== current || disposed) return;
    const status = Number(reason.status || reason.code);
    loginRequired.value = !!props.platformLogin && status === 401;
    if ([401, 403, 404].includes(status)) options.value = null;
    error.value = status === 404 ? '授权请求已失效或 OAuth 尚未启用，请从客户端重新发起。'
      : [405, 502, 503].includes(status) ? 'OAuth 授权服务暂不可用，请稍后重试；当前输入已保留。' : reason.message;
  } finally { if (generation === current && !disposed) loading.value = false; }
}
async function decide(decision) {
  if (blocked.value || loading.value || !options.value || !consentPath.value) return;
  busy.value = true; error.value = ''; const current = generation;
  try {
    const body = decision === 'deny' ? { decision } : grant.value
      ? { decision, grant_id: grant.value.id, permission_mode: 'follow_system' }
      : { ...draft, hours: Number(draft.hours), decision, permission_mode: 'follow_system' };
    const result = await props.client.post(consentPath.value, body);
    if (generation !== current || disposed) return;
    const target = new URL(result.redirect_uri), callback = new URL(options.value.redirect_uri);
    if (target.protocol !== 'http:' || !['localhost', '127.0.0.1', '[::1]'].includes(target.hostname)
        || target.origin !== callback.origin || target.pathname !== callback.pathname
        || target.username || target.password || target.hash) throw new Error('客户端回调地址无效，请重新发起授权。');
    discard(); window.removeEventListener('beforeunload', beforeUnload); window.location.replace(target.href);
  } catch (reason) {
    if (generation === current && !disposed) {
      // Refresh permission failures after leaving the busy state; keep all draft values.
      if ([401, 403, 404].includes(Number(reason.status))) { busy.value = false; await load(); }
      if (!error.value) error.value = reason.message;
    }
  } finally { if (!disposed) busy.value = false; }
}
function beforeUnload(event) { if (dirty.value || busy.value) { event.preventDefault(); event.returnValue = ''; } }
onMounted(() => { window.addEventListener('beforeunload', beforeUnload); load(); });
onBeforeUnmount(() => { disposed = true; generation++; window.removeEventListener('beforeunload', beforeUnload); emit('dirty-change', false); emit('busy-change', false); });
</script>

<template>
  <section class="mcp-settings" aria-labelledby="mcp-consent-heading" :inert="suspended || undefined">
    <header class="mcp-toolbar"><h2 id="mcp-consent-heading">确认 MCP 授权</h2><button type="button" class="button prototype-button" :disabled="blocked || loading" @click="load">刷新</button></header>
    <p v-if="error" role="alert" class="field-error">{{ error }}</p><p v-if="loading" role="status">正在读取授权…</p>
    <p v-if="proxy" role="alert">代理状态不能创建 MCP 授权，请返回本人身份。</p>
    <div v-if="loginRequired" class="mcp-toolbar"><a class="button prototype-button primary" :href="platformLogin" target="_blank" rel="noopener noreferrer">打开平台登录</a><button type="button" class="button prototype-button" @click="load">已登录，继续</button></div>
    <dl v-if="options" class="mcp-account"><div><dt>当前账号</dt><dd>{{ options.account_name }}</dd></div><div><dt>客户端</dt><dd>{{ options.client_name }}</dd></div><div><dt>回调地址</dt><dd>{{ options.redirect_uri }}</dd></div></dl>
    <form v-if="options" class="mcp-form" @submit.prevent="decide('approve')"><fieldset :disabled="blocked || loading"><legend>授权设置</legend>
      <div v-if="options.grants?.length" class="field"><label for="mcp-existing">授权记录</label><select id="mcp-existing" v-model="selectedGrant"><option value="">新建 OAuth 授权</option><option v-for="item in options.grants" :key="item.id" :value="item.id">{{ item.name }} · {{ time(item.expires_at) }}</option></select></div>
      <div v-if="grant"><p>到期时间 {{ time(grant.expires_at) }}</p></div>
      <div v-else class="mcp-grid"><div class="field"><label for="mcp-name">授权名称</label><input id="mcp-name" v-model="draft.name" maxlength="100" required autocomplete="off" placeholder="例如：本机 Codex"/></div><div class="field"><label for="mcp-hours">有效期</label><select id="mcp-hours" v-model="draft.hours"><option :value="24">24 小时</option><option :value="72">3 天</option><option :value="168">7 天</option></select></div></div>
      <div class="field" aria-labelledby="mcp-permission-mode"><strong id="mcp-permission-mode">跟随系统权限</strong><p>该客户端可对您当前及今后有权访问的项目执行相应 MCP 操作。项目范围和读写能力随系统授权变化，无需重新登录；审核、采纳合并、正式发布和学校开放继续在网页操作。</p></div>
      <div class="mcp-toolbar"><button type="button" class="button prototype-button" @click="decide('deny')">拒绝授权</button><button type="submit" class="button prototype-button primary" :disabled="(!grant && !draft.name.trim()) || blocked || loading">{{ busy ? '正在处理…' : '确认授权' }}</button></div>
    </fieldset></form>
  </section>
</template>

<style scoped src="./mcp-authorization.css"></style>
