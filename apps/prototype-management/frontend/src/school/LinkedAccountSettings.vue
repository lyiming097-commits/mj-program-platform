<script setup>
import PasswordErrors from './PasswordErrors.vue';
import { PASSWORD_PLACEHOLDER, PASSWORD_HINT, passwordLengthError, formFailureMessage } from './password-policy';
import { generateAccountCredentials, CREDENTIALS_GENERATION_ERROR, CREDENTIALS_GENERATED_NOTICE, REPLACE_CREDENTIALS_TITLE, REPLACE_CREDENTIALS_MESSAGE } from './random-credentials';
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { Copy, Eye, EyeOff, KeyRound, Plus, RotateCcw, ShieldCheck, Shuffle, UserRound, X } from '@lucide/vue';
import PlatformDetailDrawer from '@platform-ui/PlatformDetailDrawer.vue';
import PlatformConfirmDialog from '@platform-ui/PlatformConfirmDialog.vue';
import AccountPersonPicker from './LinkedAccountPersonPicker.vue';
import { schoolApi as api } from './api';

const props = defineProps({ session: Object, state: { type: Object, default: () => ({}) }, suspended: Boolean, internal: { type: Boolean, default: true } });
const emit = defineEmits(['navigate', 'dirty-change', 'busy-change', 'confirm-open-change', 'session-change']);
const content = ref(null);
let returnFocus = null, returnAccount = '';
const mine = ref(null), accounts = ref([]), loading = ref(true), error = ref(''), notice = ref(''), busy = ref(false);
const fields = ref({}), formError = ref(''), passwordVisible = ref(false), confirmation = ref(null), openingInfo = ref('');
const draft = reactive({ username: '', password: '', confirm_password: '', old_password: '', platform_user_id: '' });
const generationNotice = ref('');
const selectedPerson = ref(null), initial = ref(''), search = ref('');
let sequence = 0;
const scope = computed(() => props.state.scope || 'mine');
const manager = computed(() => !!props.session?.canManageLinkedAccounts);
const mode = computed(() => props.state.mode || '');
const target = computed(() => scope.value === 'mine' ? mine.value : accounts.value.find(a => a.id === props.state.account));
const proxy = computed(() => !!props.session?.isProxying);
const contextError = computed(() => {
  if (!['mine', 'all'].includes(scope.value)) return '无效的账号范围。';
  if (scope.value === 'all' && !manager.value) return '缺少关联管理账号管理权限。';
  if (mode.value && !['create', 'password', 'info'].includes(mode.value)) return '无效的账号操作。';
  if (mode.value && scope.value === 'mine' && proxy.value) return '平台代理会话不能维护本人的独立登录凭据。';
  if (mode.value === 'create' && props.state.account) return '新增账号不能指定已有账号。';
  if (mode.value === 'create' && scope.value === 'mine' && mine.value?.linked_login_created_at) return '本人已开通关联账号，请维护已有账号。';
  if (mode.value === 'password' && !target.value?.linked_login_created_at) return '账号不存在或不属于当前范围。';
  if (mode.value === 'password' && !props.internal && target.value?.id === mine.value?.id) return '请在“我的账号”中验证当前密码后修改。';
  return '';
});
const dirty = computed(() => ['create', 'password'].includes(mode.value) && !contextError.value && !!initial.value && JSON.stringify(draft) !== initial.value);
const permissionNames = { admin: '应用管理员' };
const formTitle = computed(() => mode.value === 'create' ? '开通管理账号' : mode.value === 'password' ? '修改管理账号密码' : '账号开通信息');
const format = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '尚未校验';
function resetDraft() { if (confirmation.value?.action === 'generate') confirmation.value = null; Object.assign(draft, { username: '', password: '', confirm_password: '', old_password: '', platform_user_id: '' }); selectedPerson.value = null; initial.value = JSON.stringify(draft); passwordVisible.value = false; generationNotice.value = ''; fields.value = {}; formError.value = ''; }
function discard() { resetDraft(); confirmation.value = null; }
defineExpose({ discard });
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
watch(confirmation, value => emit('confirm-open-change', !!value), { flush: 'sync' });
watch(() => [mode.value, scope.value, props.state.account], () => { resetDraft(); if (mode.value !== 'info') openingInfo.value = ''; }, { immediate: true });
watch(mode, async (value, previous) => {
  if (value && !previous && !returnFocus) { returnFocus = document.activeElement; returnAccount = props.state.account || ''; }
  if (!value && previous) {
    await nextTick();
    window.setTimeout(() => {
      if (mode.value) return;
      const trigger = returnFocus?.isConnected && returnFocus !== document.body && !returnFocus.closest('[inert]') ? returnFocus : null;
      const rowAction = returnAccount ? content.value?.querySelector(`[data-linked-account-id="${CSS.escape(returnAccount)}"] [data-linked-reset]`) : null;
      (trigger || rowAction || content.value?.querySelector(scope.value === 'all' ? '.linked-toolbar .primary' : '.linked-actions button') || content.value?.querySelector('.linked-toolbar button'))?.focus();
      returnFocus = null;
    }, 0);
  }
});
async function load() {
  const current = ++sequence; loading.value = true; error.value = '';
  try {
    const results = await Promise.all([api.get('linked-accounts/mine/'), scope.value === 'all' && manager.value ? api.list('linked-accounts/', { q: props.state.q || '' }) : Promise.resolve([])]);
    if (sequence === current) { [mine.value, accounts.value] = results; }
  } catch (reason) { if (sequence === current) error.value = reason.message; }
  finally { if (sequence === current) loading.value = false; }
}
onBeforeUnmount(() => { sequence++; emit('dirty-change', false); emit('busy-change', false); emit('confirm-open-change', false); });
watch(() => JSON.stringify([scope.value, props.state.q, manager.value]), () => { search.value = props.state.q || ''; load(); }, { immediate: true });
function navigate(patch) { if (!busy.value && !props.suspended) { if (patch.mode && !mode.value) { returnFocus = document.activeElement; returnAccount = patch.account || ''; } emit('navigate', patch); } }
function close() { navigate({ mode: null, account: null }); }
async function focusInvalid() { await nextTick(); document.querySelector('#linked-account-form [aria-invalid="true"]')?.focus(); }
function generateCredentials(replace = false) {
  if (busy.value || props.suspended || contextError.value || mode.value !== 'create' || confirmation.value) return;
  if (!replace && (draft.username || draft.password || draft.confirm_password)) {
    confirmation.value = { action: 'generate', title: REPLACE_CREDENTIALS_TITLE, message: REPLACE_CREDENTIALS_MESSAGE }; return;
  }
  try {
    const credentials = generateAccountCredentials();
    Object.assign(draft, credentials, { confirm_password: credentials.password });
    delete fields.value.username; delete fields.value.password; delete fields.value.new_password; delete fields.value.confirm_password;
    formError.value = ''; generationNotice.value = CREDENTIALS_GENERATED_NOTICE;
  } catch {
    generationNotice.value = ''; formError.value = CREDENTIALS_GENERATION_ERROR;
  }
}
async function save() {
  if (busy.value || props.suspended || contextError.value) return;
  fields.value = {}; formError.value = '';
  if (mode.value === 'create' && !/^[A-Za-z0-9_.-]{3,64}$/.test(draft.username.trim())) fields.value.username = ['请输入 3–64 位字母、数字、下划线、点或短横线。'];
  if (mode.value === 'create' && scope.value === 'all' && !draft.platform_user_id) fields.value.platform_user_id = ['请选择关联人员。'];
  const passwordError = passwordLengthError(draft.password);
  if (passwordError) fields.value.password = [passwordError];
  if (draft.confirm_password !== draft.password) fields.value.confirm_password = ['两次输入的密码不一致。'];
  if (Object.keys(fields.value).length) { await focusInvalid(); return; }
  busy.value = true;
  try {
    const path = mode.value === 'create' ? (scope.value === 'mine' ? 'linked-accounts/mine/' : 'linked-accounts/') : scope.value === 'mine' ? 'linked-accounts/mine/password/' : `linked-accounts/${target.value.id}/reset-password/`;
    const input = mode.value === 'create' ? { username: draft.username.trim(), password: draft.password, ...(scope.value === 'all' ? { platform_user_id: draft.platform_user_id } : {}) } : { password: draft.password };
    const result = await api.post(path, input);
    openingInfo.value = `登录地址：${new URL(result.login_url, window.location.origin).href}\n姓名：${result.name}\n账号：${result.username}\n${mode.value === 'create' ? '初始密码' : '新密码'}：${draft.password}`;
    resetDraft(); await load(); busy.value = false;
    emit('navigate', { mode: 'info', account: scope.value === 'all' ? result.id : null });
    notice.value = '账号信息已保存。'; emit('session-change');
  } catch (reason) {
    fields.value = reason.fields || reason.data?.fields || reason.payload?.fields || {};
    if (fields.value.new_password && !fields.value.password) fields.value.password = fields.value.new_password;
    formError.value = ['username', 'password', 'confirm_password', 'platform_user_id'].some(key => fields.value[key]?.length) ? '' : formFailureMessage(reason);
  }
  finally { busy.value = false; await focusInvalid(); }
}
function toggle(account) {
  if (busy.value || props.suspended) return;
  confirmation.value = { account, title: account.linked_login_enabled ? '停用独立登录' : '启用独立登录', message: account.linked_login_enabled ? '停用后该管理账号的独立登录会话立即失效，平台身份和业务历史保留。' : '重新启用现有管理账号，账号和关联人员保持不变。' };
}
async function confirmToggle() {
  if (!confirmation.value || busy.value) return;
  if (confirmation.value.action === 'generate') { confirmation.value = null; generateCredentials(true); return; }
  const account = confirmation.value.account; confirmation.value = null; busy.value = true;
  try {
    await api.patch(scope.value === 'mine' ? 'linked-accounts/mine/' : `linked-accounts/${account.id}/`, { active: !account.linked_login_enabled });
    notice.value = '独立登录状态已更新。'; await load(); emit('session-change');
  } catch (reason) { error.value = reason.message; }
  finally { busy.value = false; }
}
async function copy() { try { await navigator.clipboard.writeText(openingInfo.value); notice.value = '开通信息已复制。'; } catch { formError.value = '无法自动复制，请选择下方信息后手动复制。'; document.getElementById('linked-opening-info')?.focus(); } }
</script>

<template>
  <section ref="content" class="linked-settings" aria-label="关联管理账号">
    <div :inert="mode || confirmation || suspended ? true : undefined" class="linked-content">
      <header class="linked-toolbar"><div><h2>关联管理账号</h2><p>每人一个独立登录账号，沿用原型管理应用权限。</p></div><button type="button" class="linked-button" :disabled="busy || loading" aria-label="刷新关联管理账号" @click="load"><RotateCcw :size="16"/>刷新</button></header>
      <div v-if="manager" class="linked-tabs" role="tablist" aria-label="账号范围"><button type="button" role="tab" :aria-selected="scope === 'mine'" @click="navigate({ scope: null, q: null, mode: null, account: null })">我的管理账号</button><button type="button" role="tab" :aria-selected="scope === 'all'" @click="navigate({ scope: 'all', mode: null, account: null })">全部关联账号</button></div>
      <p v-if="notice" class="linked-notice" role="status">{{ notice }}</p>
      <p v-if="error" class="linked-error" role="alert">{{ error }} <button type="button" class="linked-link" @click="load">重试</button></p>
      <p v-if="loading" class="linked-state" role="status">正在加载账号…</p>
      <p v-else-if="contextError && !mode" class="linked-error" role="alert">{{ contextError }}</p>
      <article v-else-if="scope === 'mine' && mine" class="linked-card">
        <h3><UserRound :size="18"/>我的管理账号</h3>
        <dl class="linked-details"><div><dt>关联人员</dt><dd>{{ mine.name }} <small>{{ mine.platform_user_id }}</small></dd></div><div><dt>登录账号</dt><dd>{{ mine.linked_login_created_at ? mine.username : '尚未开通' }}</dd></div><div><dt>独立登录</dt><dd>{{ !mine.linked_login_created_at ? '未开通' : mine.linked_login_enabled ? '已启用' : '已停用' }}</dd></div><div><dt>当前权限</dt><dd>{{ permissionNames[mine.app_permission] || '暂无应用权限' }}{{ mine.can_manage_linked_accounts ? ' · 关联账号管理' : '' }}</dd></div><div><dt>快照校验时间</dt><dd>{{ format(mine.permission_checked_at) }}</dd></div><div><dt>快照到期时间</dt><dd>{{ format(mine.permission_expires_at) }}</dd></div></dl>
        <p v-if="proxy" class="linked-hint">当前为平台代理会话，不能维护本人的独立登录凭据。</p>
        <div v-else class="linked-actions"><button v-if="!mine.linked_login_created_at" type="button" class="linked-button primary" @click="navigate({ mode: 'create', account: null })"><Plus :size="16"/>开通管理账号</button><template v-else><button v-if="internal" type="button" class="linked-button" @click="navigate({ mode: 'password', account: null })"><KeyRound :size="16"/>修改密码</button><button type="button" class="linked-button" @click="toggle(mine)">{{ mine.linked_login_enabled ? '停用独立登录' : '启用独立登录' }}</button><a :href="mine.login_url" class="linked-link" target="_blank" rel="noopener">打开管理员登录</a></template></div>
      </article>
      <template v-else-if="scope === 'all' && manager && !contextError"><div class="linked-toolbar"><form @submit.prevent="navigate({ q: search.trim() || null })"><label class="sr-only" for="linked-search">搜索关联账号</label><input id="linked-search" v-model="search" type="search" placeholder="搜索姓名、人员 ID 或账号" @blur="search !== (state.q || '') && navigate({ q: search.trim() || null })"/></form><span>{{ accounts.length }} 个账号</span><button type="button" class="linked-button primary" :disabled="busy" @click="navigate({ mode: 'create', account: null })"><Plus :size="16"/>开通管理账号</button></div><div class="linked-table-scroll" tabindex="0" role="region" aria-label="关联管理账号列表"><table><thead><tr><th>关联人员</th><th>账号</th><th>独立登录</th><th>应用权限</th><th>快照校验时间</th><th>操作</th></tr></thead><tbody><tr v-for="account in accounts" :key="account.id" :data-linked-account-id="account.id"><td>{{ account.name }}<small>{{ account.platform_user_id }}</small></td><td>{{ account.username }}</td><td>{{ account.linked_login_enabled ? '已启用' : '已停用' }}</td><td>{{ permissionNames[account.app_permission] || '暂无权限' }}</td><td>{{ format(account.permission_checked_at) }}</td><td><div class="linked-actions"><button type="button" class="linked-link" :disabled="busy" @click="toggle(account)">{{ account.linked_login_enabled ? '停用' : '启用' }}</button><button data-linked-reset v-if="(!proxy || account.id !== mine?.id) && (internal || account.id !== mine?.id)" type="button" class="linked-link" :disabled="busy" @click="navigate({ mode: 'password', account: account.id })">重置密码</button></div></td></tr><tr v-if="!accounts.length"><td colspan="6" class="linked-state">{{ state.q ? '没有符合条件的账号，请调整搜索条件。' : '暂无关联管理账号。' }}</td></tr></tbody></table></div></template>
    </div>
    <PlatformDetailDrawer :open="!!mode" labelled-by="linked-form-title" :suspended="suspended || !!confirmation" :close-on-escape="!busy" :close-on-backdrop="!busy" @close="close">
      <header class="linked-drawer-header"><div><KeyRound :size="20"/><h2 id="linked-form-title">{{ formTitle }}</h2></div><button type="button" class="linked-button" aria-label="关闭账号表单" :disabled="busy" @click="close"><X :size="18"/></button></header>
      <div class="linked-drawer-body" :inert="busy ? true : undefined">
        <p v-if="contextError" class="linked-error" role="alert">{{ contextError }}</p>
        <template v-else-if="mode === 'info'"><p class="linked-hint">密码仅在本次操作中显示，关闭后不再保留。</p><textarea id="linked-opening-info" readonly :value="openingInfo || '本次开通信息已清除，请按需重置密码。'" rows="7" aria-label="账号开通信息"/><button v-if="openingInfo" id="linked-copy" type="button" class="linked-button primary" @click="copy"><Copy :size="16"/>复制开通信息</button></template>
        <form v-else id="linked-account-form" @submit.prevent="save" novalidate>
          <section class="linked-card"><h3><UserRound :size="17"/>账号信息</h3>
            <div v-if="mode === 'create'" class="linked-credential-generator"><button type="button" class="linked-button" :disabled="busy || suspended" @click="generateCredentials()"><Shuffle :size="16" aria-hidden="true"/>随机生成账号和密码</button><span v-if="generationNotice" class="linked-hint" role="status">{{ generationNotice }}</span></div>
            <div v-if="mode === 'create' && scope === 'all'" class="linked-field"><label for="linked-person">关联人员 <span>*</span></label><AccountPersonPicker v-model="draft.platform_user_id" input-id="linked-person" :invalid="!!fields.platform_user_id" :disabled="busy" @selected="selectedPerson = $event"/><p v-if="fields.platform_user_id" id="linked-person-error" class="linked-error" role="alert">{{ fields.platform_user_id.join(' ') }}</p></div>
            <div v-else class="linked-field"><label>关联人员</label><div class="linked-readonly">{{ target?.name || mine?.name }}<small>{{ target?.platform_user_id || mine?.platform_user_id }}</small></div></div>
            <div class="linked-field"><label for="linked-username">账号 <span v-if="mode === 'create'">*</span></label><input id="linked-username" v-model="draft.username" v-if="mode === 'create'" autocomplete="off" maxlength="64" :aria-invalid="!!fields.username" :aria-describedby="fields.username ? 'linked-username-error' : 'linked-username-help'"/><div v-else class="linked-readonly">{{ target?.username }}</div><p v-if="fields.username" id="linked-username-error" class="linked-error" role="alert">{{ fields.username.join(' ') }}</p><p v-else id="linked-username-help" class="linked-hint">3–64 位字母、数字、下划线、点或短横线，开通后不可更改。</p></div>
          </section>
          <section class="linked-card"><h3><ShieldCheck :size="17"/>登录与权限</h3><div class="linked-field"><label for="linked-password">{{ mode === 'create' ? '初始密码' : '新密码' }} <span>*</span></label><div class="linked-password"><input id="linked-password" v-model="draft.password" :placeholder="PASSWORD_PLACEHOLDER" :type="passwordVisible ? 'text' : 'password'" autocomplete="new-password" maxlength="64" :aria-invalid="!!fields.password" :aria-describedby="['linked-password-help', fields.password ? 'linked-password-error' : ''].filter(Boolean).join(' ')"/><button type="button" :aria-label="passwordVisible ? '隐藏密码' : '显示密码'" :aria-pressed="passwordVisible" @click="passwordVisible = !passwordVisible"><EyeOff v-if="passwordVisible" :size="17"/><Eye v-else :size="17"/></button></div><PasswordErrors id="linked-password-error" class="linked-error" :messages="fields.password"/><p id="linked-password-help" class="linked-hint">{{ PASSWORD_HINT }}</p></div><div class="linked-field"><label for="linked-password-confirm">确认密码 <span>*</span></label><input id="linked-password-confirm" v-model="draft.confirm_password" placeholder="请再次输入新密码" :type="passwordVisible ? 'text' : 'password'" autocomplete="new-password" maxlength="64" :aria-invalid="!!fields.confirm_password" aria-describedby="linked-confirm-error"/><PasswordErrors id="linked-confirm-error" class="linked-error" :messages="fields.confirm_password"/></div><p class="linked-hint">权限跟随平台应用授权；平台暂不可用时，最多使用 7 天内的有效权限快照。</p></section>
        </form>
      </div>
      <p v-if="formError" class="linked-form-error" role="alert">{{ formError }}</p><footer class="linked-drawer-footer"><button type="button" class="linked-button" :disabled="busy" @click="close">{{ mode === 'info' ? '关闭' : '取消' }}</button><button v-if="['create', 'password'].includes(mode) && !contextError" type="submit" form="linked-account-form" class="linked-button primary" :disabled="busy">{{ busy ? '保存中…' : mode === 'create' ? '创建账号' : '保存密码' }}</button></footer>
    </PlatformDetailDrawer>
    <PlatformConfirmDialog :suspended="suspended" :open="!!confirmation" :title="confirmation?.title || ''" :message="confirmation?.message || ''" :confirm-text="confirmation?.action === 'generate' ? '生成并替换' : '确认'" @cancel="confirmation = null" @confirm="confirmToggle"/>
  </section>
</template>

<style scoped>
.linked-credential-generator{display:flex;align-items:center;flex-wrap:wrap;gap:8px;grid-column:1/-1}
.linked-settings{display:flex;flex:1;min-height:0;min-width:0;flex-direction:column;background:#fff;color:#334155;font-size:13px}.linked-content{display:flex;flex:1;min-height:0;flex-direction:column;overflow:auto}.linked-toolbar{display:flex;align-items:center;gap:16px;justify-content:space-between;padding:16px 20px;border-bottom:1px solid #e2e8f0}.linked-toolbar h2,.linked-drawer-header h2{font-size:16px;font-weight:650;margin:0}.linked-toolbar p{color:#64748b;margin:5px 0 0;font-size:12px}.linked-tabs{display:flex;gap:20px;border-bottom:1px solid #e2e8f0;padding:0 20px}.linked-tabs button{border:0;background:none;padding:12px 0;font:inherit;border-bottom:2px solid transparent}.linked-tabs [aria-selected=true]{border-color:#2563eb;color:#2563eb;font-weight:600}.linked-card{border:1px solid #e2e8f0;border-radius:8px;background:#fff;padding:20px;margin:20px;min-width:0}.linked-card h3{display:flex;align-items:center;gap:8px;color:#2563eb;font-size:14px;margin:0 0 18px;font-weight:600}.linked-details{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:22px 28px;margin:0 0 22px}.linked-details dt,.linked-hint{font-size:12px;color:#64748b;line-height:1.65}.linked-details dd{margin:6px 0 0;overflow-wrap:anywhere}.linked-settings small,.linked-readonly small{display:block;color:#64748b;font-size:12px;line-height:1.6}.linked-button{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:34px;border:1px solid #cbd5e1;border-radius:6px;padding:6px 12px;font:inherit;background:#fff;color:#334155;text-decoration:none;cursor:pointer}.linked-button.primary{background:#2563eb;border-color:#2563eb;color:#fff}.linked-button:disabled,.linked-link:disabled{opacity:.5;cursor:default}.linked-actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap}.linked-link{border:0;background:none;color:#2563eb;font:inherit;cursor:pointer;padding:4px 0;text-decoration:none}.linked-settings input,.linked-settings textarea,.linked-drawer-body input,.linked-drawer-body textarea{box-sizing:border-box;width:100%;min-height:36px;border:1px solid #cbd5e1;border-radius:6px;padding:8px 10px;font:inherit;background:#fff}.linked-toolbar form{width:320px;max-width:50%}.linked-table-scroll{flex:1;min-height:0;overflow:auto}.linked-table-scroll table{border-collapse:collapse;width:100%;min-width:880px}.linked-table-scroll th,.linked-table-scroll td{text-align:left;padding:12px 18px;border-bottom:1px solid #e2e8f0;vertical-align:middle}.linked-table-scroll th{background:#f8fafc;color:#64748b;font-weight:500;white-space:nowrap}.linked-table-scroll td{overflow-wrap:anywhere;max-width:240px}.linked-state{padding:36px;text-align:center;color:#64748b}.linked-error{color:#b91c1c;font-size:12px;line-height:1.6}.linked-notice{color:#15803d;margin:12px 20px}.linked-drawer-header{display:flex;justify-content:space-between;align-items:center;padding:18px 22px;border-bottom:1px solid #e2e8f0}.linked-drawer-header>div{display:flex;align-items:center;gap:12px}.linked-drawer-body{flex:1;min-height:0;overflow:auto;background:#f8fafc;padding:0 0 20px;container-type:inline-size}.linked-drawer-body>textarea,.linked-drawer-body>.linked-hint,.linked-drawer-body>.linked-button,.linked-drawer-body>.linked-error{margin:20px;width:calc(100% - 40px)}.linked-field{margin-top:18px;min-width:0}.linked-field label{display:block;font-weight:500;margin-bottom:7px}.linked-field label span{color:#dc2626}.linked-readonly{background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:10px;overflow-wrap:anywhere}.linked-field p{margin:6px 0 0}.linked-password{position:relative}.linked-password input{padding-right:44px}.linked-password button{position:absolute;right:4px;top:3px;display:flex;align-items:center;justify-content:center;width:32px;height:30px;border:0;background:none;color:#64748b}.linked-form-error{padding:12px 22px;margin:0;background:#fef2f2;color:#b91c1c}.linked-drawer-footer{display:flex;justify-content:flex-end;gap:10px;padding:14px 22px;border-top:1px solid #e2e8f0;background:#fff}input[aria-invalid=true]{border-color:#dc2626}.linked-settings :focus-visible,.linked-drawer-body :focus-visible{outline:2px solid #2563eb;outline-offset:3px}@container(min-width:560px){#linked-account-form>.linked-card:first-child{display:grid;grid-template-columns:1fr 1fr;gap:0 20px}#linked-account-form>.linked-card:first-child h3{grid-column:1/-1}.linked-field{margin-top:12px}}

.linked-content:has(> .linked-table-scroll) { overflow: hidden; }

.linked-content > .linked-toolbar { flex-shrink: 0; }

.linked-table-scroll { min-width: 0; flex: 1 1 0; scrollbar-width: thin; }

.linked-table-scroll thead { position: sticky; top: 0; z-index: 1; }
</style>
