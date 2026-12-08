<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { Boxes, GitBranch, RefreshCw, Settings, ShieldAlert } from '@lucide/vue';
import { PlatformTopBar, PlatformSidebar, PlatformActionToast, loginSessionIdentityKey, startSessionKeepAlive } from '@platform-ui';
import { apiGet, apiPost } from '@/api';
import { LOGIN_SESSION_CHANGE_EVENT, clearLoginSession, loadLoginSession, saveLoginSession, validateLoginSession, logoutLoginSession } from '@/session';
import BomWorkspace from '@/components/bom/BomWorkspace.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';

const embedded = window.parent !== window;
const paths = { materials: '/material-management/', bom: '/material-management/bom/', settings: '/material-management/settings/' };
const resolvePage = path => path.includes('/settings') ? 'settings' : 'bom';
const currentPage = ref(resolvePage(location.pathname)), session = ref(loadLoginSession()), permissions = ref({});
const loading = ref(true), error = ref(''), dirty = ref(false), busy = ref(false), workspace = ref(null);
const discardOpen = ref(false), notification = ref(''), notificationSequence = ref(0), actionError = ref('');
const navigation = [{id:'bom',label:'BOM管理',icon:GitBranch}, {id:'settings',label:'设置',icon:Settings}];
const canView = computed(() => permissions.value.canView === true);
let identity = '', stopKeepAlive, disposed = false, pendingAction, restoreIndex = null, queuedDelta = null;
const historyKey = '__materialManagementHistoryIndex';
const historyIndex = state => Number.isInteger(state?.[historyKey]) ? state[historyKey] : null;
let currentIndex = historyIndex(history.state) ?? 0;
history.replaceState({ ...history.state, [historyKey]: currentIndex }, '');
function notify(message) { notification.value = message; notificationSequence.value++; }
async function refresh() {
  loading.value = true; error.value = '';
  try {
    const validated = await validateLoginSession(loadLoginSession());
    session.value = validated; saveLoginSession(validated, { broadcast:false }); identity = loginSessionIdentityKey(validated);
    permissions.value = await apiGet('/api/material-management/bom-module/capabilities/');
  } catch (reason) { error.value = Number(reason?.status) === 401 ? '登录已失效，请重新登录平台。' : reason.message || '暂时无法读取账号权限'; }
  finally { loading.value = false; }
}
function guard(action) { if (busy.value || discardOpen.value) return; if (dirty.value) { pendingAction = action; discardOpen.value = true; } else action(); }
function navigate(item) {
  const path = item.path || paths[item.id]; if (!path) return;
  guard(() => {
    if (!path.startsWith('/material-management/')) { location.assign(path); return; }
    if (location.pathname !== path) { currentIndex++; history.pushState({[historyKey]:currentIndex}, '', path); }
    currentPage.value = resolvePage(path);
  });
}
function confirmDiscard() { const action = pendingAction; pendingAction = null; discardOpen.value = false; workspace.value?.discard(); dirty.value = false; action?.(); }
function cancelDiscard() { pendingAction = null; discardOpen.value = false; }
function onPopState(event) {
  const nextIndex = historyIndex(event.state);
  if (restoreIndex !== null) {
    if (nextIndex === restoreIndex) { currentIndex = nextIndex; restoreIndex = null; if (queuedDelta !== null) { const delta = queuedDelta; queuedDelta = null; history.go(delta); } }
    else if (nextIndex !== null) history.go(restoreIndex - nextIndex);
    return;
  }
  if ((dirty.value || busy.value) && resolvePage(location.pathname) !== currentPage.value) {
    if (nextIndex !== null) {
      const delta = nextIndex - currentIndex;
      if (delta) { restoreIndex = currentIndex; history.go(-delta); guard(() => { if (restoreIndex !== null) queuedDelta = delta; else history.go(delta); }); }
    } else { history.pushState({[historyKey]:++currentIndex}, '', paths[currentPage.value]); guard(() => history.back()); }
    return;
  }
  currentIndex = nextIndex ?? currentIndex; currentPage.value = resolvePage(location.pathname);
}
function beforeUnload(event) { if (dirty.value || busy.value) { event.preventDefault(); event.returnValue = ''; } }
async function logout() {
  guard(async () => { busy.value = true; try { await logoutLoginSession(); clearLoginSession(); location.assign('/auth/'); } catch (reason) { actionError.value = reason.message || '退出失败，请重试'; } finally { busy.value = false; } });
}
function stopProxy() {
  guard(async () => { busy.value = true; try { const data = await apiPost('/api/auth/proxy/stop'); saveLoginSession(data); location.reload(); } catch (reason) { actionError.value = reason.message || '退出代理失败，请重试'; } finally { busy.value = false; } });
}
function sessionChanged(event) {
  const next = event?.detail?.session ?? loadLoginSession();
  if (identity && loginSessionIdentityKey(next) !== identity) location.reload();
}
onMounted(async () => {
  window.addEventListener('popstate', onPopState); window.addEventListener('beforeunload', beforeUnload); window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
  await refresh(); if (disposed) return;
  stopKeepAlive = startSessionKeepAlive({ shouldRun: () => Boolean(loadLoginSession()), validate: () => validateLoginSession(loadLoginSession()), onValidated: value => { if (identity && loginSessionIdentityKey(value) !== identity) { location.reload(); return; } session.value = value; saveLoginSession(value, {broadcast:false}); }, onError: reason => { if ([401,403].includes(Number(reason?.status))) { permissions.value = {}; error.value = '登录已失效，请重新登录平台。'; } } });
});
onBeforeUnmount(() => { disposed = true; stopKeepAlive?.(); window.removeEventListener('popstate', onPopState); window.removeEventListener('beforeunload', beforeUnload); window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged); });
</script>

<template>
  <div class="mm-app" :class="{'is-embedded':embedded}" :inert="discardOpen || undefined">
    <PlatformTopBar v-if="!embedded" fixed :session="session" :show-feedback-action="false" :proxy-stopping="busy" :setting-items="[{label:'组织架构',path:'/auth/settings/organization'}]" @center-click="navigate({path:'/'})" @navigate="navigate" @logout="logout" @stop-proxy="stopProxy" />
    <div class="mm-desktop"><PlatformSidebar fixed module-title="物料管理" module-subtitle="物料与 BOM" :module-icon="Boxes" :items="navigation" :active-item-id="currentPage" @item-click="navigate" />
      <main class="mm-main">
        <div v-if="actionError" class="mm-note mm-error" role="alert">{{ actionError }}</div>
        <div v-if="loading" class="mm-state" role="status"><RefreshCw class="mm-spin" :size="24" />正在校验登录和物料管理权限…</div>
        <div v-else-if="error" class="mm-state mm-error" role="alert"><ShieldAlert :size="32" /><strong>暂时无法进入物料管理</strong><p>{{ error }}</p><div class="mm-actions"><button class="mm-button" @click="refresh">重试</button><button class="mm-button" @click="navigate({path:'/auth/'})">登录平台</button></div></div>
        <div v-else-if="!canView" class="mm-state"><ShieldAlert :size="32" /><h1>暂无物料管理权限</h1><p>请联系本系统管理员为当前账号分配权限。</p></div>
        <BomWorkspace v-else ref="workspace" :page="currentPage" :permissions="permissions" :suspended="discardOpen" @dirty-change="dirty=$event" @busy-change="busy=$event" />
      </main>
    </div>
    <div class="mm-mobile-notice"><Boxes :size="34" /><h1>物料管理</h1><p>请在电脑端打开物料管理。</p><button class="mm-button" @click="navigate({path:'/'})">返回平台</button></div>
  </div>
  <UnsavedChangesDialog :open="discardOpen" fallback-focus-selector=".platform-sidebar-item.active" @cancel="cancelDiscard" @confirm="confirmDiscard" />
  <PlatformActionToast :message="notification" :sequence="notificationSequence" tone="info" @close="notification = ''" />
</template>
