<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watchEffect } from 'vue';
import CrmCustomerManagement from '@/components/crm/CrmCustomerManagement_web.vue';
import SessionGuard from '@/components/layout/SessionGuard.vue';
import { loadCurrentCrmPermission } from '@/components/crm/crm-api_web.js';
import { loadLoginSession, saveLoginSession, validateLoginSession } from '@/session';

// This entry hosts the CRM's single customer editor. Writes still use CRM APIs
// and their current effective-user permissions; the host receives only an ID.
const requestId = new URLSearchParams(location.search).get('requestId') || '';
const editor = ref(null);
const permission = ref(null);
const error = ref('');
const createRequest = { at: Date.now() };
const busy = computed(() => Boolean(editor.value?.isBusy?.()));
const dirty = computed(() => Boolean(editor.value?.hasPendingChanges?.()));
let alive = true;
let completed = false;
let leaveAction = null;

function send(type, data = {}) {
  if (window.parent === window || !requestId) return;
  window.parent.postMessage({ type: `crm-customer-create:${type}`, requestId, ...data }, location.origin);
}

watchEffect(() => send('state', {
  ready: Boolean(editor.value), dirty: dirty.value, busy: busy.value, error: error.value,
}));

function created(customer) {
  if (!customer?.id || completed) return;
  completed = true;
  send('created', { customerId: String(customer.id) });
}

function closed() {
  if (leaveAction) { const action = leaveAction; leaveAction = null; action(); }
  if (!completed) send('closed');
}

function receive(event) {
  if (event.origin !== location.origin || event.source !== window.parent || event.data?.requestId !== requestId) return;
  if (event.data.type === 'crm-customer-create:close' && !busy.value) {
    if (editor.value) editor.value.requestClose?.();
    else closed();
  }
}

function beforeUnload(event) {
  if (!dirty.value && !busy.value) return;
  event.preventDefault();
  event.returnValue = '';
}

function requestLeave(event) {
  if (typeof event.detail?.action !== 'function') return;
  event.detail.handled = true;
  if (busy.value) return;
  if (!dirty.value) { event.detail.action(); return; }
  leaveAction = event.detail.action;
  editor.value?.requestClose?.();
}

onMounted(async () => {
  document.documentElement.classList.add('crm-customer-create-embed');
  window.addEventListener('message', receive);
  window.addEventListener('beforeunload', beforeUnload);
  window.addEventListener('mj-crm-request-leave', requestLeave);
  try {
    if (window.parent === window || !/^[a-zA-Z0-9-]{16,80}$/.test(requestId)) throw new Error('请从订单的新增甲方入口打开客户详情');
    const session = await validateLoginSession(loadLoginSession());
    if (!alive) return;
    saveLoginSession({ ...(loadLoginSession() || {}), ...session }, { broadcast: false });
    const data = await loadCurrentCrmPermission();
    if (!alive) return;
    if (!data.canAccessCrm || !(data.canManageCrm || ['admin', 'user'].includes(data.permission))) {
      throw new Error('当前账号无权新增 CRM 客户');
    }
    permission.value = data;
    await nextTick();
  } catch (reason) {
    if (alive) error.value = reason?.message || 'CRM 客户详情加载失败';
  }
});

onBeforeUnmount(() => {
  alive = false;
  document.documentElement.classList.remove('crm-customer-create-embed');
  window.removeEventListener('message', receive);
  window.removeEventListener('beforeunload', beforeUnload);
  window.removeEventListener('mj-crm-request-leave', requestLeave);
});
</script>

<template>
  <template v-if="permission">
    <SessionGuard />
    <CrmCustomerManagement ref="editor" drawer-only sub-page="crm-customer-list"
      :create-request="createRequest" :crm-departments="permission.crmDepartments || []"
      :enabled-crm-departments="permission.enabledCrmDepartments || []"
      @customer-created="created" @close="closed" />
  </template>
</template>

<style>
html.crm-customer-create-embed, html.crm-customer-create-embed body,
html.crm-customer-create-embed #app { background: transparent; }
</style>
