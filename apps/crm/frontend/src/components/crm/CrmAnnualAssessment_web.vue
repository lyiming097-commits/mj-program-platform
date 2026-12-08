<script setup>
import { computed, ref } from 'vue';
import { PlatformConfirmDialog, PlatformUnsavedChangesDialog } from '@platform-ui';
import { apiGet, apiPost, apiPut, apiUpload } from '@/api';
import './crm-business-settings_web.css';

const year = ref(new Date().getFullYear() + (Number(new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' }).slice(5, 7)) >= 10 ? 1 : 0));
const selectedRule = ref(''), view = ref('rules'), search = ref(''), selectedUser = ref(''), inputs = ref({}), calculation = ref(null);
const editorOpen = ref(false), confirmActive = ref(false), discardOpen = ref(false), error = ref(''), loading = ref(false), actionBusy = ref(false);
const historyVersion = ref(null);
let pendingNavigation = null;
const endpoint = computed(() => `/api/crm/annual-assessment/settings?year=${year.value}`);
const sessionData = ref(null), draftValue = ref(null), revision = ref(0), dirty = ref(false);
const baseline = ref('');
const canManage = computed(() => Boolean(sessionData.value));
const busy = computed(() => loading.value || actionBusy.value);
const active = computed(() => sessionData.value?.settings?.active || null);
const draft = computed(() => draftValue.value);
const rules = computed(() => draft.value?.rules || []);
const metrics = [
  { id: 'signed_amount', name: '已签合同我方金额' }, { id: 'received_amount', name: '实际收款金额' },
  { id: 'own_product_a1', name: '自有产品A1金额' }, { id: 'valid_visits', name: '有效客户拜访数' },
  { id: 'manual', name: '手工核定基数' },
];
const filteredRules = computed(() => rules.value.filter(row => `${row.name} ${row.metric} ${row.sourceQuote}`.toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase())));
const currentRule = computed(() => rules.value.find(row => row.id === selectedRule.value));
const historyItems = computed(() => sessionData.value?.history || []);
const people = computed(() => sessionData.value?.people || []);
const calculationRules = computed(() => (active.value?.rules || []).filter(rule => rule.userIds.includes(selectedUser.value)));
const calculationPeople = computed(() => people.value.filter(person => active.value?.rules.some(rule => rule.userIds.includes(person.user_id))));

function adopt(result) {
  const previousActive = JSON.stringify(active.value);
  sessionData.value = { ...result, people: result.people || people.value };
  if (JSON.stringify(active.value) !== previousActive) {
    inputs.value = {};
    calculation.value = null;
  }
  if (!calculationPeople.value.some(person => person.user_id === selectedUser.value)) selectedUser.value = '';
  revision.value = Number(result.revision || 0);
  draftValue.value = result.settings.draft ? structuredClone(result.settings.draft) : null;
  baseline.value = JSON.stringify(draftValue.value);
  dirty.value = false;
  if (!rules.value.some(row => row.id === selectedRule.value)) selectedRule.value = rules.value[0]?.id || '';
}

async function load() {
  if (loading.value || actionBusy.value) return;
  loading.value = true; error.value = '';
  try { adopt(await apiGet(endpoint.value)); }
  catch (cause) { error.value = cause?.status === 404 ? '当前服务尚未提供考核设置接口' : cause?.message || '年度考核规则读取失败'; }
  finally { loading.value = false; }
}

function mutate() { dirty.value = JSON.stringify(draftValue.value) !== baseline.value; }
function updateReviewed(value) { currentRule.value.reviewed = value; mutate(); }
function updateRule(key, value) {
  const target = currentRule.value;
  if (!target) return;
  target[key] = value;
  target.reviewed = false;
  mutate();
}
async function writeDraft({ activate = false, reason = '' } = {}) {
  if (!sessionData.value || actionBusy.value) return false;
  actionBusy.value = true; error.value = '';
  try {
    const result = await apiPut(endpoint.value, {
      revision: revision.value, reason, settings: { draft: draftValue.value, activate },
    });
    adopt(result);
    return true;
  } catch (cause) { error.value = cause?.message || '规则保存失败'; return false; }
  finally { actionBusy.value = false; }
}

async function newDraft() {
  if (!sessionData.value || actionBusy.value) return;
  if (draft.value) return;
  view.value = 'rules';
  draftValue.value = active.value ? JSON.parse(JSON.stringify(active.value)) : { title: '', start: `${year.value - 1}-10-01`, end: `${year.value}-09-30`, sourceName: '', sourceText: '', rules: [] };
  selectedRule.value = rules.value[0]?.id || '';
  editorOpen.value = true;
  mutate();
}
function addRule() {
  const id = `rule-${crypto.randomUUID()}`;
  draftValue.value.rules.push({ id, name: '', metric: '', sourceQuote: '', type: 'percent', value: null, divisor: null, coefficient: null,
    minimum: null, cap: null, threshold: null, userIds: [], reviewed: false });
  selectedRule.value = id;
  editorOpen.value = true;
  mutate();
}
function deleteRule(id) {
  draftValue.value.rules = draftValue.value.rules.filter(row => row.id !== id);
  if (selectedRule.value === id) selectedRule.value = draftValue.value.rules[0]?.id || '';
  mutate();
}

async function upload(event) {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  if (file.size > 5 * 1024 * 1024) { error.value = '制度文件不能超过 5 MB'; return; }
  actionBusy.value = true; error.value = '';
  try {
    const form = new FormData(); form.set('file', file);
    const extracted = await apiUpload('/api/crm/annual-assessment/import', form);
    draftValue.value = draft.value || { title: '', start: `${year.value - 1}-10-01`, end: `${year.value}-09-30`, sourceName: '', sourceText: '', rules: [] };
    draftValue.value.sourceName = extracted.name;
    draftValue.value.sourceText = extracted.text;
    if (!draftValue.value.title) draftValue.value.title = `${year.value}年度考核草稿`;
    view.value = 'rules';
    editorOpen.value = true;
    mutate();
  } catch (cause) { error.value = cause?.status === 404 ? '当前服务尚未提供考核文件导入接口' : cause?.message || '制度文件解析失败'; }
  finally { actionBusy.value = false; }
}

function coverage() {
  return [...new Set(rules.value.flatMap(rule => rule.userIds))].sort();
}
async function calculate() {
  if (busy.value) return;
  if (!active.value || !selectedUser.value) { error.value = '请选择有已确认规则的人员'; return; }
  actionBusy.value = true; error.value = '';
  calculation.value = null;
  try {
    calculation.value = await apiPost(`/api/crm/annual-assessment/calculate?year=${year.value}`, { userId: selectedUser.value, inputs: inputs.value });
    view.value = 'calculation';
  } catch (cause) { error.value = cause?.message || '考核计算失败'; }
  finally { actionBusy.value = false; }
}
function requestLeave(action) {
  if (busy.value) return;
  if (dirty.value) { pendingNavigation = action; discardOpen.value = true; }
  else action();
}
function discard() {
  draftValue.value = JSON.parse(baseline.value); dirty.value = false;
  editorOpen.value = false; discardOpen.value = false;
  const action = pendingNavigation; pendingNavigation = null; action?.();
}
async function activate() {
  if (dirty.value && !(await writeDraft())) return;
  if (!draft.value || !draft.value.rules.every(row => row.reviewed)) { error.value = '请先核对全部规则条款'; return; }
  if (await writeDraft({ activate: true, reason: '管理员确认执行年度规则' })) confirmActive.value = false;
}
function changeYear(event) {
  const nextYear = Number(event.target.value);
  event.target.value = year.value;
  if (!Number.isInteger(nextYear) || nextYear < 2000 || nextYear > 2099 || busy.value || nextYear === year.value) return;
  requestLeave(() => {
    year.value = nextYear;
    sessionData.value = null;
    draftValue.value = null;
    historyVersion.value = null;
    selectedUser.value = '';
    inputs.value = {};
    calculation.value = null;
    view.value = 'rules';
    void load();
  });
}

async function openVersion(version) {
  actionBusy.value = true; error.value = '';
  historyVersion.value = null;
  try { historyVersion.value = await apiGet(`${endpoint.value}&version=${version}`); }
  catch (cause) { error.value = cause?.message || '历史版本读取失败'; }
  finally { actionBusy.value = false; }
}

defineExpose({ hasPendingChanges: () => dirty.value, isBusy: () => actionBusy.value || loading.value, requestLeave });
void load();
</script>

<template>
  <section class="crm-business-settings annual-settings flex h-full min-h-0 flex-col bg-white" aria-label="考核设置" :aria-busy="loading || actionBusy">
    <header class="settings-panel settings-row">
      <label class="settings-field">考核年度
        <input type="number" min="2000" max="2099" :value="year" class="settings-input w-24" :disabled="busy" @change="changeYear">
      </label>
      <label class="settings-button">导入考核文件 <input class="sr-only" type="file" accept=".pdf,.docx,.xlsx,.txt,.csv,.md" :disabled="!canManage || busy" @change="upload"></label>
      <button class="settings-button" type="button" :disabled="!canManage || busy || draft" @click="newDraft">{{ active ? '调整规则' : '新建规则' }}</button>
      <button type="button" class="settings-button" :class="{ 'is-active': view === 'history' }" :disabled="busy || !historyItems.length" @click="requestLeave(() => view = 'history')">版本与调整记录</button>
      <button class="settings-button" type="button" :disabled="busy" @click="requestLeave(load)">重新读取</button>
      <div class="settings-actions" role="group" aria-label="考核功能">
        <button type="button" class="settings-button" :class="{ 'is-active': view === 'rules' }" :disabled="busy" @click="view = 'rules'">规则</button>
        <button type="button" class="settings-button" :class="{ 'is-active': view === 'calculation' }" :disabled="busy || !active" @click="requestLeave(() => view = 'calculation')">奖金计算</button>
      </div>
    </header>
    <p v-if="error" role="alert" class="settings-error">{{ error }}</p>
    <fieldset v-if="draft && view === 'rules'" class="flex min-h-0 flex-1 flex-col gap-2" :disabled="busy || confirmActive">
      <div class="settings-panel settings-row"><label class="settings-field">规则名称 <input v-model="draft.title" class="settings-input" maxlength="160" @input="mutate"></label>
        <label class="settings-field">考核开始 <input v-model="draft.start" class="settings-input" type="date" @change="mutate"></label>
        <label class="settings-field">考核结束 <input v-model="draft.end" class="settings-input" type="date" @change="mutate"></label>
        <div class="settings-field flex-1">人员范围 <span>{{ coverage().length ? coverage().map(id => people.find(person => person.user_id === id)?.name || id).join('、') : '—' }}</span></div>
      </div>
      <div class="settings-panel settings-row"><label class="settings-field">搜索规则 <input v-model="search" class="settings-input" type="search"></label>
        <div class="settings-actions">
          <button class="settings-button" type="button" :disabled="!canManage || actionBusy" @click="addRule">新增规则</button>
          <button class="settings-button" type="button" :disabled="!dirty || actionBusy" @click="writeDraft()">保存草稿</button>
          <button class="settings-button is-primary" type="button" :disabled="!canManage || dirty || !rules.length || rules.some(row => !row.reviewed) || actionBusy" @click="confirmActive = true">确认执行</button>
        </div>
      </div>
      <div class="grid min-h-0 flex-1 grid-cols-[minmax(190px,0.8fr)_minmax(480px,2fr)] gap-2">
        <div class="settings-panel min-h-0 overflow-auto"><h3 class="settings-subheading mb-2">规则与条款</h3>
          <button v-for="rule in filteredRules" :key="rule.id" type="button" class="settings-button mb-1 block w-full text-left" :class="{ 'is-active': selectedRule === rule.id }" @click="selectedRule = rule.id; editorOpen = true">{{ rule.name || '未命名规则' }} <span>{{ rule.reviewed ? '已核对' : '待核对' }}</span></button>
          <p v-if="draft.sourceText" class="settings-muted mt-2 whitespace-pre-wrap">{{ draft.sourceText }}</p>
        </div>
        <div class="settings-panel min-h-0 overflow-auto">
          <template v-if="currentRule && editorOpen">
            <div class="settings-row mb-2"><h3 class="settings-subheading flex-1">{{ currentRule.name || '规则编辑' }}</h3><button type="button" class="settings-button" :disabled="!canManage" @click="deleteRule(currentRule.id)">删除规则</button></div>
            <div class="settings-form-grid">
              <label class="settings-field is-stacked">规则名称 <input v-model="currentRule.name" class="settings-input" maxlength="120" @input="updateRule('name', currentRule.name)"></label>
              <label class="settings-field is-stacked">公式类型 <select :value="currentRule.type" class="settings-input" @change="updateRule('type', $event.target.value)"><option value="fixed">固定金额</option><option value="percent">按比例</option><option value="unit">按单价</option></select></label>
              <label v-if="currentRule.type !== 'fixed' || currentRule.threshold != null" class="settings-field is-stacked">计算基数 <select v-model="currentRule.metric" class="settings-input" @change="updateRule('metric', currentRule.metric)"><option value="">未选择</option><option v-for="item in metrics" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
              <label class="settings-field is-stacked">标准数值 <input v-model="currentRule.value" class="settings-input" type="number" step="0.01" @input="updateRule('value', currentRule.value)"></label>
              <label class="settings-field is-stacked">除数 <input v-model="currentRule.divisor" class="settings-input" type="number" step="0.01" @input="updateRule('divisor', currentRule.divisor)"></label>
              <label class="settings-field is-stacked">系数 <input v-model="currentRule.coefficient" class="settings-input" type="number" step="0.01" @input="updateRule('coefficient', currentRule.coefficient)"></label>
              <label class="settings-field is-stacked">保底 <input v-model="currentRule.minimum" class="settings-input" type="number" step="0.01" @input="updateRule('minimum', currentRule.minimum)"></label>
              <label class="settings-field is-stacked">封顶 <input v-model="currentRule.cap" class="settings-input" type="number" step="0.01" @input="updateRule('cap', currentRule.cap)"></label>
              <label class="settings-field is-stacked">起奖基数 <input v-model="currentRule.threshold" class="settings-input" type="number" step="0.01" @input="updateRule('threshold', currentRule.threshold)"></label>
              <label class="settings-field is-stacked">适用人员 <select v-model="currentRule.userIds" class="settings-input" multiple @change="updateRule('userIds', currentRule.userIds)"><option v-for="person in people" :key="person.user_id" :value="person.user_id">{{ person.name }}</option></select></label>
              <label class="settings-field is-stacked">制度依据 <textarea v-model="currentRule.sourceQuote" class="settings-input" rows="3" maxlength="2400" @input="updateRule('sourceQuote', currentRule.sourceQuote)"></textarea></label>
              <label class="settings-field"><input type="checkbox" :checked="currentRule.reviewed" @change="updateReviewed($event.target.checked)">已核对此条款</label>
            </div>
          </template>
          <p v-else class="settings-muted">请选择一条规则。未配置的数据不会自动补值。</p>
        </div>
      </div>
    </fieldset>
    <section v-else-if="view === 'calculation' && active" class="settings-panel">
      <h3 class="settings-subheading mb-2">规则试算</h3>
      <p class="settings-muted">业绩和奖金基数未接入真实工资核算，本页不自动代入金额。仅对人工输入的核对数据计算。</p>
      <label class="settings-field">人员 <select v-model="selectedUser" class="settings-input" aria-label="人员" :disabled="busy" @change="inputs = {}; calculation = null"><option value="">选择人员</option><option v-for="person in calculationPeople" :key="person.user_id" :value="person.user_id">{{ person.name }}</option></select></label>
      <label v-for="rule in calculationRules.filter(row => row.type !== 'fixed' || row.threshold != null)" :key="rule.id" class="settings-field mt-2">{{ rule.name }} · {{ metrics.find(metric => metric.id === rule.metric)?.name || rule.metric }} <input v-model="inputs[rule.id]" class="settings-input" type="number" step="0.01" :placeholder="'输入用于试算的基数'" :disabled="busy" @input="calculation = null"></label>
      <button class="settings-button is-primary mt-3" type="button" :disabled="actionBusy || !selectedUser" @click="calculate">试算</button>
      <div v-if="calculation" class="settings-table-frame mt-3"><table class="settings-table"><thead><tr><th>规则</th><th>试算金额（元）</th></tr></thead><tbody><tr v-for="(row, index) in calculation.rows" :key="index"><td>{{ row.name }}</td><td>{{ row.amount ?? '—' }}</td></tr></tbody><tfoot><tr><th>{{ calculation.total == null ? '已核定小计' : '合计' }}</th><td>{{ calculation.total ?? calculation.knownTotal }}</td></tr></tfoot></table></div>
    </section>
    <section v-else-if="view === 'history'" class="settings-panel min-h-0 overflow-auto">
      <h3 class="settings-subheading mb-2">考核计算与版本</h3><p class="settings-muted">有修改后保存会保留版本记录。真实核算金额来源未接入，历史金额显示空。</p>
      <div class="settings-table-frame"><table class="settings-table"><thead><tr><th>版本</th><th>修改人</th><th>修改时间</th><th>原因</th></tr></thead><tbody><tr v-for="row in historyItems" :key="row.revision"><td><button type="button" class="settings-button" :disabled="busy" @click="openVersion(row.revision)">V{{ row.revision }}</button></td><td>{{ row.updatedBy || '—' }}</td><td>{{ row.updatedAt ? new Date(row.updatedAt).toLocaleString('zh-CN') : '—' }}</td><td>{{ row.reason || '—' }}</td></tr></tbody></table></div>
      <div v-if="historyVersion" class="mt-3"><h4 class="settings-subheading">V{{ historyVersion.revision }} · {{ (historyVersion.settings.draft || historyVersion.settings.active)?.title || '—' }}</h4><ul class="mt-2"><li v-for="rule in (historyVersion.settings.draft || historyVersion.settings.active)?.rules || []" :key="rule.id">{{ rule.name }} · {{ rule.sourceQuote || '—' }}</li></ul></div>
    </section>
    <section v-else-if="active" class="settings-panel min-h-0 overflow-auto">
      <div class="settings-row"><h3 class="settings-subheading">{{ active.title }}</h3><span class="settings-muted">已确认 · {{ active.start }} 至 {{ active.end }}</span></div>
      <details v-if="active.sourceName" class="mt-2"><summary class="cursor-pointer text-blue-700">制度附件 · {{ active.sourceName }}</summary><p class="mt-1 whitespace-pre-wrap text-slate-600">{{ active.sourceText }}</p></details>
      <ul class="mt-2"><li v-for="rule in active.rules" :key="rule.id">{{ rule.name }} · {{ rule.sourceQuote || '—' }}</li></ul>
    </section>
    <p v-else-if="sessionData && !loading" class="settings-muted mt-8 text-center">该年度暂无启用的计算规则</p>
    <PlatformConfirmDialog :open="confirmActive" title="确认年度考核规则" message="已核对的规则将成为当前年度执行版本。确认前请核验适用人员与公式。" confirm-text="确认执行" :busy="actionBusy" :error="error" @cancel="confirmActive = false" @confirm="activate" />
    <PlatformUnsavedChangesDialog :open="discardOpen" @cancel="discardOpen = false; pendingNavigation = null" @confirm="discard" />
  </section>
</template>

<style scoped>
.annual-settings { padding: 4px 16px; }
.annual-settings .settings-panel { border-radius: 0; }
.annual-settings > .settings-panel { border: 0; border-bottom: 1px solid #dce4ec; padding-inline: 0; }
.annual-settings .settings-button, .annual-settings .settings-input { font-size: 12px; }
</style>
