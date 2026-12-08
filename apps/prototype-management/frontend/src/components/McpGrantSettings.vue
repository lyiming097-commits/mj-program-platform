<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
const props = defineProps({ client: { type: Object, required: true }, suspended: Boolean, proxy: Boolean });
const emit = defineEmits(['dirty-change', 'busy-change']);
const loading = ref(true), busy = ref(false), error = ref(''), options = ref(null), rows = ref([]);
const listPage = ref(1), listCount = ref(0), revokeId = ref(''), copied = ref(false);
const revokeConfirm = ref(null), heading = ref(null);
const blocked = computed(() => busy.value || props.suspended || props.proxy);
const connectionUrl = computed(() => options.value?.oauth_enabled ? options.value.connection_url || '' : '');
let generation = 0, disposed = false, copyTimer, revokeReturnFocus;
const time = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—';
function discard() { revokeId.value = ''; }
defineExpose({ discard });
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
function askRevoke(id) {
  if (blocked.value || loading.value) return;
  revokeReturnFocus = document.activeElement; revokeId.value = id;
  nextTick(() => revokeConfirm.value?.focus());
}
function closeRevoke() {
  revokeId.value = '';
  nextTick(() => { if (!disposed && revokeReturnFocus?.isConnected) revokeReturnFocus.focus(); });
}
async function load() {
  if (busy.value || props.suspended) return;
  const current = ++generation;
  loading.value = true; options.value = null; copied.value = false; error.value = '';
  try {
    const [config, list] = await Promise.all([
      props.client.get('mcp-grants/options/'), props.client.get(`mcp-grants/?page=${listPage.value}`),
    ]);
    if (disposed || current !== generation) return;
    if (config.permission_mode !== 'follow_system') throw Object.assign(new Error('权限跟随功能尚未部署，请等待后端更新后重试。'), { status: 409 });
    options.value = config; rows.value = list.results; listCount.value = list.count;
  } catch (reason) {
    if (disposed || current !== generation) return;
    rows.value = []; listCount.value = 0;
    error.value = [404, 405, 502, 503].includes(Number(reason.status || reason.code))
      ? '暂时无法读取已授权客户端，请稍后重试。' : reason.message || '读取失败，请重试。';
  } finally { if (!disposed && current === generation) loading.value = false; }
}
async function copyAddress() {
  if (blocked.value || loading.value || !connectionUrl.value) return;
  try {
    await navigator.clipboard.writeText(connectionUrl.value);
    if (disposed) return;
    copied.value = true; clearTimeout(copyTimer);
    copyTimer = setTimeout(() => { copied.value = false; }, 2000);
  } catch { if (!disposed) error.value = '无法自动复制，请选中连接地址手动复制。'; }
}
async function revoke() {
  if (blocked.value || !revokeId.value) return;
  busy.value = true; error.value = '';
  let removed = false;
  try { await props.client.remove(`mcp-grants/${revokeId.value}/`); removed = true; }
  catch (reason) { if (!disposed) error.value = reason.message || '撤销失败，请重试。'; }
  finally { if (!disposed) busy.value = false; }
  if (disposed || !removed) return;
  revokeId.value = ''; await load();
  await nextTick(); if (!disposed) heading.value?.focus();
}
function beforeUnload(event) { if (busy.value) { event.preventDefault(); event.returnValue = ''; } }
onMounted(() => { emit('dirty-change', false); window.addEventListener('beforeunload', beforeUnload); load(); });
onBeforeUnmount(() => { disposed = true; generation++; clearTimeout(copyTimer); window.removeEventListener('beforeunload', beforeUnload); emit('dirty-change', false); emit('busy-change', false); });
</script>

<template>
  <section class="mcp-settings mcp-clients-card" aria-labelledby="mcp-settings-heading" :inert="suspended || undefined">
    <header class="mcp-toolbar"><h2 id="mcp-settings-heading" ref="heading" tabindex="-1">已授权客户端</h2><button type="button" class="button prototype-button" :disabled="blocked || loading" @click="load">刷新</button></header>
    <div class="mcp-connection"><span>连接地址</span><code v-if="options?.connection_url">{{ options.connection_url }}</code><span v-else class="muted">{{ loading ? '正在读取…' : '暂不可用' }}</span><button type="button" class="button prototype-button mcp-copy" aria-label="复制连接地址" :disabled="blocked || loading || !connectionUrl" @click="copyAddress">{{ copied ? '已复制' : '复制' }}</button></div>
    <p v-if="error" role="alert" class="field-error">{{ error }}</p>
    <p v-if="proxy" role="status" class="muted">代理状态不能操作，请返回本人身份。</p>
    <p v-else-if="options && !options.oauth_enabled" role="status" class="muted">OAuth 尚未启用，暂时无法连接。</p>
    <div class="mcp-table-scroll" tabindex="0" aria-label="已授权客户端列表" :aria-busy="loading">
      <table class="prototype-table"><caption class="sr-only">已授权客户端</caption><thead><tr><th scope="col">授权名称</th><th scope="col">授权方式</th><th scope="col">到期时间</th><th scope="col">最近使用</th><th scope="col">操作</th></tr></thead>
        <tbody><tr v-for="row in rows" :key="row.id"><td class="mcp-name" :title="row.name">{{ row.name }}</td><td>跟随系统权限</td><td>{{ time(row.expires_at) }}</td><td>{{ time(row.last_used_at) }}</td><td><button type="button" class="text-button" :disabled="blocked || loading || !!row.revoked_at" :aria-label="row.revoked_at ? `${row.name} 已撤销` : `撤销 ${row.name}`" @click="askRevoke(row.id)">{{ row.revoked_at ? '已撤销' : '撤销' }}</button></td></tr>
          <tr v-if="!rows.length"><td colspan="5">{{ loading ? '正在读取已授权客户端…' : error ? '读取失败，请点击刷新重试。' : '暂无已授权客户端' }}</td></tr>
        </tbody>
      </table>
    </div>
    <nav v-if="listCount > 20" class="mcp-toolbar" aria-label="已授权客户端分页"><button type="button" class="button prototype-button" :disabled="blocked || loading || listPage === 1" @click="listPage--; load()">上一页</button><span>第 {{ listPage }} 页 · 共 {{ listCount }} 条</span><button type="button" class="button prototype-button" :disabled="blocked || loading || listPage * 20 >= listCount" @click="listPage++; load()">下一页</button></nav>
    <section v-if="revokeId" ref="revokeConfirm" tabindex="-1" @keydown.esc.stop.prevent="!blocked && closeRevoke()" role="group" aria-label="确认撤销授权" class="mcp-revoke"><p>撤销后，关联客户端将无法继续访问。已经下载的内容不会被删除。确认撤销？</p><div class="mcp-toolbar"><button type="button" class="button prototype-button" :disabled="blocked" @click="closeRevoke">取消</button><button type="button" class="button prototype-button danger-outline" :disabled="blocked" @click="revoke">确认撤销</button></div></section>
  </section>
</template>

<style scoped src="./mcp-authorization.css"></style>
