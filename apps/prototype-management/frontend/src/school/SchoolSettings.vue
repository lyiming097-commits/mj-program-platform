<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { PlatformDetailDrawer } from '@platform-ui';
import { Plus, X, Copy, UserPlus, Eye, EyeOff, Shuffle } from '@lucide/vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import { useTablePan } from './useTablePan';
import { openRecordFromRow } from './record-navigation';
import { schoolApi, time } from './api';
import FieldError from './FieldError.vue';
import PasswordErrors from './PasswordErrors.vue';
import { PASSWORD_PLACEHOLDER, PASSWORD_HINT, passwordLengthError, formFailureMessage } from './password-policy';
import { generateAccountCredentials, CREDENTIALS_GENERATION_ERROR, CREDENTIALS_GENERATED_NOTICE, REPLACE_CREDENTIALS_TITLE, REPLACE_CREDENTIALS_MESSAGE } from './random-credentials';
import SchoolAccountsDialog from './SchoolAccountsDialog.vue';
import AccountEditableCell from './AccountEditableCell.vue';
import { useAccountFieldEditor } from './account-field-editor.js';
import './filters.css';
const tablePan = useTablePan();
const props = defineProps({ state: Object, suspended: Boolean });
const emit = defineEmits(['navigate', 'dirty-change', 'busy-change', 'confirm-open-change']);
const schools = ref([]), accounts = ref([]), loading = ref(false), loaded = ref(false), saving = ref(false);
const error = ref(''), formError = ref(''), notice = ref(''), confirm = ref(null), fieldErrors = ref({});
const openingInfo = ref(null), schoolSearch = ref(''), accountSearch = ref('');
const table = ref(null), schoolHeading = ref(null), returnFocus = ref(null);
let schoolScroll = { top: 0, left: 0 }, sequence = 0;
const draft = reactive({ name: '', username: '', password: '', school_identity: '' });
const initial = ref('');
const passwordVisible = ref(false);
const generationNotice = ref('');
const form = computed(() => props.state.form || '');
const schoolId = computed(() => props.state.school || '');
const selectedSchool = computed(() => schools.value.find(item => item.id === schoolId.value));
const schoolAccounts = computed(() => accounts.value.filter(item => item.role === 'school' && item.school_id === schoolId.value));
const target = computed(() => schoolAccounts.value.find(item => item.id === props.state.target));
const includes = (value, search) => value.toLocaleLowerCase().includes((search || '').trim().toLocaleLowerCase());
const filteredSchools = computed(() => schools.value.filter(item => includes(item.name, props.state.q)));
const filteredAccounts = computed(() => schoolAccounts.value.filter(item => includes(`${item.name} ${item.username}`, props.state.account_q)));
const accountCounts = computed(() => {
  const counts = new Map();
  for (const item of accounts.value) if (item.role === 'school') counts.set(item.school_id, (counts.get(item.school_id) || 0) + 1);
  return counts;
});
const contextError = computed(() => {
  if (!form.value || !loaded.value) return '';
  if (!['school', 'account', 'reset', 'info'].includes(form.value)) return '无效的账号操作，请关闭后重新打开。';
  if (form.value === 'school') return schoolId.value || props.state.target ? '请先关闭账号管理，再新增学校。' : '';
  if (!selectedSchool.value) return '学校不存在或已不可访问，无法执行账号操作。';
  if (form.value === 'account') return props.state.target ? '新增账号不能指定已有账号。' : !selectedSchool.value.active ? '学校已停用，启用学校后才能新增校方账号。' : '';
  if (!target.value) return accounts.value.some(item => item.id === props.state.target) ? '该账号不属于当前学校。' : '账号不存在，请关闭后重新打开。';
  return '';
});
const formReady = computed(() => loaded.value && !contextError.value);
const dirty = computed(() => accountEditor.dirty || Boolean(['school', 'account', 'reset'].includes(form.value) && initial.value && JSON.stringify(draft) !== initial.value));
const openingText = computed(() => openingInfo.value?.school === schoolId.value && openingInfo.value?.account === props.state.target ? openingInfo.value.text : '');
const formTitle = computed(() => ({ school: '新增学校', account: '新增校方账号', reset: '重置账号密码', info: '账号开通信息' }[form.value] || '账号操作'));
const canSubmit = computed(() => formReady.value && ['school', 'account', 'reset'].includes(form.value));
const inlineDiscardOpen = ref(false);
let discardResolve = null;
function resolveInlineDiscard(accepted) { inlineDiscardOpen.value = false; const resolve = discardResolve; discardResolve = null; resolve?.(accepted); }
function dismissConfirmation() { const previous = confirm.value; confirm.value = null; previous?.resolve?.(false); }
const accountEditor = reactive(useAccountFieldEditor({
  canEdit: account => !loading.value && !saving.value && !props.suspended && !confirm.value && !inlineDiscardOpen.value && !form.value && account.role === 'school' && schoolAccounts.value.some(item => item.id === account.id),
  save: (id, patch) => schoolApi.patch(`accounts/${id}/`, patch),
  allowDiscard: () => new Promise(resolve => { discardResolve = resolve; inlineDiscardOpen.value = true; }),
  onSaved: saved => { const row = accounts.value.find(item => item.id === saved.id); if (row) Object.assign(row, saved); notice.value = '账号信息已保存。'; },
}));
const accountBusy = computed(() => saving.value || accountEditor.busy);
watch(() => Boolean(confirm.value) || inlineDiscardOpen.value, value => emit('confirm-open-change', value), { flush: 'sync' });
async function refreshAccounts() { if (await accountEditor.cancel()) await load(); }
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(accountBusy, value => emit('busy-change', value), { flush: 'sync' });
function resetDraft() { if (confirm.value?.kind === 'generate') confirm.value = null; passwordVisible.value = false; generationNotice.value = ''; fieldErrors.value = {}; formError.value = ''; Object.assign(draft, { name: '', username: '', password: '', school_identity: '' }); initial.value = JSON.stringify(draft); }
function discard() { resetDraft(); accountEditor.discard(); dismissConfirmation(); resolveInlineDiscard(false); }
defineExpose({ discard });
async function load() {
  const current = ++sequence; loading.value = true; error.value = '';
  try { const values = await Promise.all([schoolApi.get('schools/'), schoolApi.get('accounts/')]); if (sequence === current) { [schools.value, accounts.value] = values; loaded.value = true; } }
  catch (reason) { if (current === sequence) error.value = reason.message; }
  finally { if (current === sequence) loading.value = false; }
}
function rememberScroll() { if (table.value) schoolScroll = { top: table.value.scrollTop, left: table.value.scrollLeft }; }
function enterSchool(school) {
  if (saving.value || loading.value || props.suspended) return;
  rememberScroll(); returnFocus.value = document.activeElement;
  emit('navigate', { section: null, school: school.id, account_q: null, form: null, target: null });
}
function closeSchool() { if (!accountBusy.value && !props.suspended) emit('navigate', { section: null, school: null, account_q: null, form: null, target: null }); }
function openForm(value, account) { if (!accountBusy.value && !props.suspended) emit('navigate', { form: value, target: account?.id || null }); }
function closeForm() { if (!saving.value && !props.suspended) emit('navigate', { form: null, target: null }); }
function searchSchools() { emit('navigate', { q: schoolSearch.value.trim() || null, section: null }); }
function searchAccounts() { emit('navigate', { account_q: accountSearch.value.trim() || null }); }
watch(schoolId, async (value, previous) => {
  if (value && !previous) rememberScroll();
  if (!value && previous) {
    await nextTick();
    if (table.value) { table.value.scrollTop = schoolScroll.top; table.value.scrollLeft = schoolScroll.left; }
    const fallback = table.value?.querySelector(`[data-school-id="${CSS.escape(previous)}"]`);
    (returnFocus.value?.isConnected && !returnFocus.value.closest('[inert]') ? returnFocus.value : fallback || schoolHeading.value)?.focus({ preventScroll: true });
    returnFocus.value = null;
  }
}, { flush: 'post' });
async function focusInvalid() { await nextTick(); document.querySelector('#school-settings-form [aria-invalid="true"]')?.focus(); }
function openingTextFor(account, label, password) { return `学校：${selectedSchool.value.name}\n姓名：${account.name}\n账号：${account.username}\n${label}：${password}`; }
function generateCredentials(replace = false) {
  if (saving.value || props.suspended || !formReady.value || form.value !== 'account' || confirm.value) return;
  if (!replace && (draft.username || draft.password)) { confirm.value = { kind: 'generate' }; return; }
  try {
    const credentials = generateAccountCredentials();
    Object.assign(draft, credentials);
    delete fieldErrors.value.username; delete fieldErrors.value.password; delete fieldErrors.value.new_password;
    formError.value = ''; generationNotice.value = CREDENTIALS_GENERATED_NOTICE;
  } catch {
    generationNotice.value = ''; formError.value = CREDENTIALS_GENERATION_ERROR;
  }
}
async function save() {
  if (saving.value || props.suspended || !formReady.value || !canSubmit.value) return;
  fieldErrors.value = {}; formError.value = '';
  if (form.value !== 'reset' && !draft.name.trim()) fieldErrors.value.name = ['请输入' + (form.value === 'school' ? '学校名称' : '姓名')];
  if (form.value === 'account' && !/^[A-Za-z0-9_.-]{3,64}$/.test(draft.username.trim())) fieldErrors.value.username = ['账号需为 3–64 位字母、数字、下划线、点或短横线。'];
  const passwordError = passwordLengthError(draft.password);
  if (form.value !== 'school' && passwordError) fieldErrors.value.password = [passwordError];
  if (Object.keys(fieldErrors.value).length) { await focusInvalid(); return; }
  saving.value = true; notice.value = '';
  try {
    const action = form.value;
    let account;
    if (action === 'school') await schoolApi.post('schools/', { name: draft.name.trim() });
    else if (action === 'account') account = await schoolApi.post('accounts/', { ...draft, name: draft.name.trim(), username: draft.username.trim(), school_id: schoolId.value, role: 'school' });
    else { account = target.value; await schoolApi.post(`accounts/${account.id}/reset-password/`, { password: draft.password }); }
    if (account) {
      if (action === 'account') accounts.value.push(account);
      openingInfo.value = { school: schoolId.value, account: account.id, text: openingTextFor(account, action === 'reset' ? '重置密码' : '初始密码', draft.password) };
    }
    resetDraft(); emit('dirty-change', false); saving.value = false;
    emit('navigate', { form: account ? 'info' : null, target: account?.id || null });
    notice.value = action === 'reset' ? '密码已重置，原登录会话已失效。' : '保存成功'; await load();
  } catch (reason) {
    fieldErrors.value = reason.data?.fields || reason.fields || {};
    if (fieldErrors.value.new_password && !fieldErrors.value.password) fieldErrors.value.password = fieldErrors.value.new_password;
    formError.value = ['name', 'username', 'password', 'school_identity'].some(key => fieldErrors.value[key]?.length) ? '' : formFailureMessage(reason);
  }
  finally { saving.value = false; }
  if (Object.keys(fieldErrors.value).length) await focusInvalid();
}
async function requestToggle(kind, item) {
  if (!await accountEditor.cancel()) return;
  if (saving.value || props.suspended || (kind === 'accounts' && !schoolAccounts.value.some(account => account.id === item.id)) || (kind === 'schools' && schoolId.value)) return;
  confirm.value = { kind, item };
}
async function toggle() {
  if (!confirm.value || saving.value) return;
  const action = confirm.value; confirm.value = null;
  if (action.kind === 'generate') { generateCredentials(true); return; }
  saving.value = true; error.value = '';
  try {
    await schoolApi.patch(`${action.kind}/${action.item.id}/`, { active: !action.item.active });
    notice.value = '账号或学校状态已更新。'; await load();
  } catch (reason) { error.value = reason.message; }
  finally { saving.value = false; }
}
async function copy() {
  if (!openingText.value) return;
  const field = document.getElementById('school-opening-info');
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(openingText.value);
    else { field?.focus(); field?.select(); if (!document.execCommand('copy')) throw new Error(); }
    notice.value = '已复制开通信息';
  } catch { formError.value = '无法访问剪贴板，请选中开通信息手动复制。'; field?.focus(); field?.select(); }
}
watch(() => [props.state.form, props.state.target, props.state.school], () => { resetDraft(); if (form.value !== 'info') openingInfo.value = null; }, { immediate: true });
watch(() => props.state.q, value => schoolSearch.value = value || '', { immediate: true });
watch(() => props.state.account_q, value => accountSearch.value = value || '', { immediate: true });
watch(() => JSON.stringify(props.state), () => accountEditor.discard());
load();
onBeforeUnmount(() => { sequence++; dismissConfirmation(); resolveInlineDiscard(false); emit('confirm-open-change', false); emit('dirty-change', false); emit('busy-change', false); openingInfo.value = null; });
</script>

<template>
  <section class="prototype-workspace school-workspace" aria-label="学校管理">
    <h1 ref="schoolHeading" class="sr-only" tabindex="-1">学校管理</h1>
    <div class="prototype-list-panel" :inert="schoolId || form || confirm || suspended ? true : undefined">
      <p v-if="error && !schoolId" class="prototype-error" role="alert">{{ error }} <button type="button" class="prototype-text-button" :disabled="loading || saving" @click="load">重试</button></p>
      <p v-if="notice && !schoolId" role="status" class="school-notice">{{ notice }}</p>
      <form class="prototype-toolbar school-filter-surface" @submit.prevent="searchSchools"><label class="prototype-search"><input v-model="schoolSearch" type="search" aria-label="搜索学校" placeholder="搜索学校名称" :disabled="saving" /></label><button type="submit" class="prototype-button" :disabled="saving">查询</button><div class="prototype-toolbar-end"><button type="button" class="prototype-button" :disabled="loading || saving" @click="refreshAccounts">刷新</button><button type="button" class="prototype-button primary" :disabled="saving" @click="openForm('school')"><Plus :size="16" />新增学校</button></div></form>
      <div ref="table" v-on="tablePan" class="prototype-table-scroll" tabindex="0" role="region" aria-label="学校表格，可横向滚动" :aria-busy="loading" @scroll="rememberScroll">
        <table class="prototype-table school-settings-table"><caption class="sr-only">学校列表</caption><thead><tr><th scope="col">学校名称</th><th scope="col">校方账号数</th><th scope="col">状态</th><th scope="col">创建时间</th><th scope="col">操作</th></tr></thead><tbody>
          <tr v-if="loading && !loaded"><td colspan="5" class="school-settings-empty" role="status">正在加载学校…</td></tr>
          <tr v-else-if="loaded && !filteredSchools.length"><td colspan="5" class="school-settings-empty">{{ state.q ? '暂无符合条件的学校' : '暂无学校，请先新增学校。' }}</td></tr>
          <tr v-for="school in filteredSchools" :key="school.id" class="prototype-clickable-row" @click="openRecordFromRow($event, () => enterSchool(school))">
            <td><button type="button" class="prototype-record-name" :data-school-id="school.id" :disabled="saving || loading" :title="school.name" @click="enterSchool(school)">{{ school.name }}</button></td>
            <td><button type="button" class="prototype-text-button" :disabled="saving || loading" :aria-label="`管理 ${school.name} 的 ${accountCounts.get(school.id) || 0} 个校方账号`" @click="enterSchool(school)">{{ accountCounts.get(school.id) || 0 }}</button></td>
            <td><span class="prototype-status" :class="school.active ? 'completed' : 'rejected'">{{ school.active ? '启用中' : '已停用' }}</span></td>
            <td class="prototype-time">{{ time(school.created_at) }}</td>
            <td><div class="prototype-inline-actions"><button type="button" class="prototype-text-button" :disabled="saving || loading" @click="enterSchool(school)">账号管理</button><button type="button" class="prototype-text-button" :disabled="saving" @click="requestToggle('schools', school)">{{ school.active ? '停用学校' : '启用学校' }}</button></div></td>
          </tr>
        </tbody></table>
      </div>
    </div>
  </section>

  <SchoolAccountsDialog :open="Boolean(schoolId)" :title="selectedSchool ? `${selectedSchool.name} · 账号管理` : '学校账号管理'" :busy="accountBusy" :suspended="suspended || Boolean(form) || Boolean(confirm) || inlineDiscardOpen" @cancel-edit="accountEditor.cancel()" :return-focus="returnFocus" @close="closeSchool">
    <template #status><span v-if="selectedSchool" class="prototype-status" :class="selectedSchool.active ? 'completed' : 'rejected'">{{ selectedSchool.active ? '启用中' : '已停用' }}</span></template>
    <p v-if="error" class="prototype-error" role="alert">{{ error }} <button type="button" class="prototype-text-button" :disabled="loading || saving" @click="load">重试</button></p>
    <p v-if="notice" role="status" class="school-notice">{{ notice }}</p>
    <p v-if="!loaded" class="school-settings-empty" :role="loading ? 'status' : undefined">{{ loading ? '正在加载账号…' : '账号信息暂时不可用，请重试。' }}</p>
    <p v-else-if="!selectedSchool" class="school-settings-empty" role="alert">学校不存在或已不可访问，请关闭后重新选择学校。</p>
    <template v-else>
      <p v-if="!selectedSchool.active" class="school-settings-note" role="status">学校已停用，该校账号无法登录；启用学校后才能新增账号，已有账号仍可启停或重置密码。</p>
      <form class="prototype-toolbar school-account-toolbar school-filter-surface" @submit.prevent="searchAccounts"><label class="prototype-search"><input v-model="accountSearch" type="search" aria-label="搜索本校账号" placeholder="搜索姓名或账号" :disabled="saving" /></label><button type="submit" class="prototype-button" :disabled="saving">查询</button><span class="prototype-muted">共 {{ schoolAccounts.length }} 个账号</span><div class="prototype-toolbar-end"><button type="button" class="prototype-button" :disabled="loading || saving" @click="refreshAccounts">刷新</button><button type="button" class="prototype-button primary" :disabled="saving || !selectedSchool.active" @click="openForm('account')"><Plus :size="16" />新增校方账号</button></div></form>
      <div v-on="tablePan" class="prototype-table-scroll" tabindex="0" role="region" aria-label="校方账号表格，可横向滚动" :aria-busy="loading"><table class="prototype-table school-settings-table school-account-table"><caption class="sr-only">校方账号列表</caption><thead><tr><th scope="col">姓名</th><th scope="col">账号</th><th scope="col">校内身份</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead><tbody>
        <tr v-if="!filteredAccounts.length"><td colspan="5" class="school-settings-empty">{{ state.account_q ? '暂无符合条件的账号' : '该学校暂无校方账号' }}</td></tr>
        <tr v-for="account in filteredAccounts" :key="account.id"><td><AccountEditableCell :account="account" field="name" label="姓名" :editor="accountEditor" editable :disabled="accountBusy"/></td><td><span class="prototype-cell-remarks" :title="account.username">{{ account.username }}</span></td><td><AccountEditableCell :account="account" field="school_identity" label="校内身份" :editor="accountEditor" editable :disabled="accountBusy"/></td><td><span class="prototype-status" :class="account.active ? 'completed' : 'rejected'">{{ account.active ? '启用中' : '已停用' }}</span></td><td><div class="prototype-inline-actions"><button type="button" class="prototype-text-button" :disabled="saving" :aria-label="`${account.active ? '停用' : '启用'}账号 ${account.username}`" @click="requestToggle('accounts', account)">{{ account.active ? '停用' : '启用' }}</button><button type="button" class="prototype-text-button" :disabled="saving" :aria-label="`重置 ${account.username} 的密码`" @click="openForm('reset', account)">重置密码</button></div></td></tr>
      </tbody></table></div>
    </template>
  </SchoolAccountsDialog>

  <PlatformDetailDrawer :open="Boolean(form)" :suspended="suspended || Boolean(confirm)" :close-on-backdrop="!saving" :close-on-escape="!saving" labelled-by="school-setting-title" @close="closeForm"><header class="prototype-drawer-header"><div class="prototype-drawer-title"><span v-if="form === 'account'" class="prototype-title-icon" aria-hidden="true"><UserPlus :size="20" /></span><h2 id="school-setting-title">{{ formTitle }}</h2></div><button type="button" class="prototype-icon-button" aria-label="关闭账号表单" :disabled="saving" @click="closeForm"><X :size="18" /></button></header>
    <div class="school-drawer-body">
      <p v-if="!loaded" class="school-settings-empty">{{ loading ? '正在加载账号信息…' : '账号信息暂时不可用，请关闭后重试。' }}</p><p v-else-if="contextError" class="prototype-error" role="alert">{{ contextError }}</p>
      <template v-else-if="form === 'info'"><section class="prototype-info-section"><h3>账号开通信息</h3><label class="sr-only" for="school-opening-info">开通信息</label><textarea id="school-opening-info" class="school-opening-info" :value="openingText || '开通信息仅在创建或重置密码后显示，刷新后不恢复明文密码。'" readonly rows="8" /><button type="button" class="prototype-button primary" :disabled="!openingText" @click="copy"><Copy :size="16" />复制开通信息</button></section></template>
      <form v-else-if="form === 'account'" id="school-settings-form" class="school-account-create" novalidate :aria-busy="saving" @submit.prevent="save">
        <fieldset class="school-fieldset" :disabled="saving || suspended">
          <section class="prototype-info-section" aria-labelledby="school-account-information">
            <h3 id="school-account-information">账号信息</h3>
            <div class="school-account-generator"><button type="button" class="prototype-button" :disabled="saving || suspended" @click="generateCredentials()"><Shuffle :size="16" aria-hidden="true"/>随机生成账号和密码</button><span v-if="generationNotice" class="school-account-hint" role="status">{{ generationNotice }}</span></div>
            <div class="prototype-fields school-account-grid">
              <div class="prototype-field full school-account-school"><span class="school-account-label">所属学校</span><p>{{ selectedSchool.name }}</p></div>
              <div class="prototype-field"><label for="school-setting-name">姓名 <span class="prototype-required" aria-hidden="true">*</span></label><input id="school-setting-name" v-model="draft.name" required maxlength="200" autocomplete="name" placeholder="请输入姓名" :aria-invalid="Boolean(fieldErrors.name)" :aria-describedby="fieldErrors.name ? 'school-error-name' : undefined" /><FieldError :errors="fieldErrors" field="name" /></div>
              <div class="prototype-field"><label for="school-setting-username">账号 <span class="prototype-required" aria-hidden="true">*</span></label><input id="school-setting-username" v-model="draft.username" required maxlength="64" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="请输入登录账号" :aria-invalid="Boolean(fieldErrors.username)" :aria-describedby="['school-account-username-hint', fieldErrors.username ? 'school-error-username' : ''].filter(Boolean).join(' ')" /><FieldError :errors="fieldErrors" field="username" /><p id="school-account-username-hint" class="school-account-hint">3–64 位字母、数字、下划线、点或短横线。</p></div>
            </div>
          </section>
          <section class="prototype-info-section"><div class="prototype-field"><label for="school-account-identity">校内身份</label><input id="school-account-identity" v-model="draft.school_identity" maxlength="100" placeholder="例如：教师、年级主任" :aria-invalid="Boolean(fieldErrors.school_identity)" aria-describedby="school-account-identity-hint school-error-school_identity"/><FieldError :errors="fieldErrors" field="school_identity"/><p id="school-account-identity-hint" class="school-account-hint">选填，最多 100 字，仅用于展示，不影响账号权限。</p></div></section>
          <section class="prototype-info-section" aria-labelledby="school-account-security">
            <h3 id="school-account-security">登录信息</h3>
            <div class="prototype-fields school-account-security-fields">
              <div class="prototype-field full"><label for="school-setting-password">初始密码 <span class="prototype-required" aria-hidden="true">*</span></label><div class="school-account-password"><input id="school-setting-password" v-model="draft.password" :type="passwordVisible ? 'text' : 'password'" required minlength="8" maxlength="64" autocomplete="new-password" :placeholder="PASSWORD_PLACEHOLDER" :aria-invalid="Boolean(fieldErrors.password)" :aria-describedby="['school-account-password-hint', fieldErrors.password ? 'school-error-password' : ''].filter(Boolean).join(' ')" /><button type="button" class="prototype-icon-button school-account-password-toggle" :aria-label="passwordVisible ? '隐藏初始密码' : '显示初始密码'" aria-controls="school-setting-password" :aria-pressed="passwordVisible" @click="passwordVisible = !passwordVisible"><EyeOff v-if="passwordVisible" :size="16" aria-hidden="true" /><Eye v-else :size="16" aria-hidden="true" /></button></div><PasswordErrors id="school-error-password" class="prototype-field-error" :messages="fieldErrors.password"/><p id="school-account-password-hint" class="school-account-hint">{{ PASSWORD_HINT }}</p></div>
            </div>
          </section>
        </fieldset>
      </form>
      <form v-else id="school-settings-form" novalidate @submit.prevent="save"><fieldset class="prototype-fields" :disabled="saving || suspended">
        <div v-if="form !== 'reset'" class="prototype-field full"><label for="school-setting-name">{{ form === 'school' ? '学校名称' : '姓名' }} <span aria-hidden="true">*</span></label><input id="school-setting-name" v-model="draft.name" required maxlength="200" :aria-invalid="Boolean(fieldErrors.name)" aria-describedby="school-error-name" /><FieldError :errors="fieldErrors" field="name" /></div>
        <div v-if="form !== 'school'" class="prototype-field full"><p v-if="form === 'reset'">{{ target?.name }} · {{ target?.username }}</p><label for="school-setting-password">{{ form === 'reset' ? '新密码' : '初始密码' }} <span aria-hidden="true">*</span></label><input id="school-setting-password" v-model="draft.password" type="password" required minlength="8" maxlength="64" autocomplete="new-password" :placeholder="PASSWORD_PLACEHOLDER" :aria-invalid="Boolean(fieldErrors.password)" :aria-describedby="['school-account-password-hint', fieldErrors.password ? 'school-error-password' : ''].filter(Boolean).join(' ')" /><PasswordErrors id="school-error-password" class="prototype-field-error" :messages="fieldErrors.password"/><p id="school-account-password-hint" class="prototype-help">{{ PASSWORD_HINT }}</p></div>
      </fieldset></form>
    </div><p v-if="formError" class="prototype-error" :class="{ 'school-account-error': form === 'account' }" role="alert">{{ formError }}</p><footer class="prototype-drawer-footer"><template v-if="form === 'account' && canSubmit"><button type="button" class="prototype-button" :disabled="saving" @click="closeForm">取消</button><button type="submit" form="school-settings-form" class="prototype-button primary" :disabled="saving">{{ saving ? '创建中…' : '创建账号' }}</button></template><template v-else><button v-if="canSubmit" type="submit" form="school-settings-form" class="prototype-button primary" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button><button type="button" class="prototype-button" :disabled="saving" @click="closeForm">{{ canSubmit ? '取消' : '关闭' }}</button></template></footer>
  </PlatformDetailDrawer>
  <UnsavedChangesDialog :open="Boolean(confirm) && !(confirm?.kind === 'generate' && suspended)" :title="confirm?.kind === 'generate' ? REPLACE_CREDENTIALS_TITLE : '确认更改状态'" :message="confirm?.kind === 'generate' ? REPLACE_CREDENTIALS_MESSAGE : `确定${confirm?.item.active ? '停用' : '启用'}${confirm?.item.name || ''}？停用后将拒绝相关账号访问。`" cancel-text="取消" :confirm-text="confirm?.kind === 'generate' ? '生成并替换' : '确认'" @cancel="dismissConfirmation" @confirm="toggle" />
  <UnsavedChangesDialog :open="inlineDiscardOpen && !suspended" @cancel="resolveInlineDiscard(false)" @confirm="resolveInlineDiscard(true)"/>
</template>

<style scoped>
.school-account-generator{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:var(--mj-space,16px)}
.school-account-create{container:school-account-form / inline-size;--account-checkbox-size:20px;--account-field-gap:16px;--account-label-gap:6px;--account-inline-gap:8px}
.school-account-grid{grid-template-columns:minmax(0,1fr)}
.school-account-label{display:block;margin-bottom:var(--account-label-gap);color:var(--mj-muted);font-size:var(--mj-caption-size)}
.school-account-school{padding-bottom:var(--account-field-gap);border-bottom:1px solid var(--mj-border)}
.school-account-create .school-account-hint{margin:var(--account-label-gap) 0 0;color:var(--mj-muted);font-size:var(--mj-caption-size);line-height:1.6}
.school-account-password{position:relative}
.school-account-password input{padding-right:calc(var(--mj-control-height) + var(--account-label-gap))}
.school-account-password-toggle{position:absolute;top:0;right:0;width:var(--mj-control-height);height:var(--mj-control-height)}
.school-account-error{flex-shrink:0;margin:0;padding:var(--mj-space) var(--prototype-drawer-padding);border-top:1px solid var(--mj-border)}
@container school-account-form (min-width:560px){.school-account-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.school-settings-table{min-width:730px;table-layout:fixed}
.school-settings-table th:first-child{width:26%}
.school-settings-table th:nth-child(2){width:15%}
.school-settings-table th:nth-child(3){width:14%}
.school-settings-table th:nth-child(4){width:21%}
.school-settings-table th:last-child{width:24%}
.school-account-table{min-width:880px}.school-account-table th:first-child,.school-account-table th:nth-child(2){width:17%}
.school-account-table th:nth-child(3){width:30%}
.school-account-table th:nth-child(4){width:16%}
.school-account-table th:last-child{width:20%}
.school-settings-empty{padding:48px 16px;text-align:center;color:var(--mj-muted)}
.school-settings-note{padding:10px 16px;color:var(--mj-muted);background:var(--mj-surface-soft);border-bottom:1px solid var(--mj-border);font-size:var(--mj-caption-size)}
.school-account-toolbar{flex-shrink:0;flex-wrap:wrap}
.school-account-toolbar .prototype-search{max-width:270px}
.school-opening-info{width:100%;resize:vertical;min-height:180px;padding:12px;margin:12px 0;border:1px solid var(--mj-border);border-radius:var(--mj-control-radius);background:var(--mj-surface);font:inherit}
</style>
