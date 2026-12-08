<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch } from 'vue';
import { X } from '@lucide/vue';
import { PlatformDetailDrawer, PlatformUnsavedChangesDialog } from '@platform-ui';
import { apiGet, apiPut } from '@/api';
import { loadWorkLogReviewQueue } from './crm-api_web.js';

const LogQuality = defineAsyncComponent(() => import('./CrmWorkbenchLogQuality_web.vue'));
const props = defineProps({
  enabled: Boolean, admin: Boolean, userId: String, employeeId: String, period: Object,
  people: { type: Array, default: () => [] },
});
const emit = defineEmits(['select']);
const endpoint = '/api/crm/business-settings/worklog-quality';
const mode = ref('visits'), drawer = ref(''), discard = ref(false);
const selected = ref(null), review = ref(null), reviewBusy = ref(false);
const reward = ref(null), rewardLoading = ref(false), rewardError = ref('');
const tasks = ref(null), tasksLoading = ref(false), tasksError = ref('');
const setting = ref(null), draft = ref(null), settingsLoading = ref(false), settingsSaving = ref(false), settingsError = ref('');
const dirty = computed(() => Boolean(draft.value) && JSON.stringify(draft.value) !== JSON.stringify(setting.value?.settings));
const isBusy = computed(() => settingsSaving.value || reviewBusy.value);
const peopleById = computed(() => new Map(props.people.map(row => [String(row.userId || row.id), row])));
const rows = computed(() => (reward.value?.items || []).filter(item => peopleById.value.has(item.userId))
  .sort((a, b) => (b.rewardCents ?? -1) - (a.rewardCents ?? -1) || b.count - a.count));
const selectedReward = computed(() => rows.value.find(item => item.userId === selected.value));
const title = computed(() => ({ mine: '我的审核', settings: '日志质量审核设置', reward: '奖罚明细' })[drawer.value] || '');
const money = value => value == null ? '—' : (value / 100).toLocaleString('zh-CN', { style: 'currency', currency: 'CNY' });
const personName = id => peopleById.value.get(id)?.name || '—';
let rewardSequence = 0, taskSequence = 0, settingsSequence = 0;

async function loadRewards() {
  const id = ++rewardSequence;
  if (!props.enabled || mode.value !== 'rewards' || !props.period?.start || !props.period?.end) return;
  reward.value = null;
  rewardLoading.value = true;
  rewardError.value = '';
  try {
    const result = await loadWorkLogReviewQueue({ rewardRanking: 1, start: props.period.start, end: props.period.end });
    if (id !== rewardSequence) return;
    if (!result.rewardRankingAvailable) throw new Error('奖励排行接口暂未上线');
    reward.value = result;
  } catch (error) {
    if (id === rewardSequence) rewardError.value = error?.message || '奖励排行读取失败';
  } finally {
    if (id === rewardSequence) rewardLoading.value = false;
  }
}
async function loadTasks() {
  const id = ++taskSequence;
  tasks.value = null;
  if (!props.enabled || !props.userId) return;
  tasksLoading.value = true;
  tasksError.value = '';
  try {
    const result = await loadWorkLogReviewQueue({ qualityOnly: 1, pendingOnly: 1 });
    if (id !== taskSequence) return;
    if (!result.qualityReviewAvailable) throw new Error('日志质量审核接口暂未上线');
    tasks.value = (result.items || []).filter(item => item.canReview && item.submitted);
  } catch (error) {
    if (id === taskSequence) tasksError.value = error?.message || '审核事项读取失败';
  } finally {
    if (id === taskSequence) tasksLoading.value = false;
  }
}
async function loadSettings() {
  const id = ++settingsSequence;
  settingsLoading.value = true;
  settingsError.value = '';
  try {
    const result = await apiGet(endpoint);
    if (id !== settingsSequence) return;
    setting.value = result;
    draft.value = structuredClone(result.settings);
  } catch (error) {
    if (id === settingsSequence) settingsError.value = error?.status === 404 ? '审核设置接口暂未上线' : error?.message || '审核设置读取失败';
  } finally {
    if (id === settingsSequence) settingsLoading.value = false;
  }
}
async function saveSettings() {
  if (!props.admin || !dirty.value || isBusy.value) return;
  const id = settingsSequence;
  settingsSaving.value = true;
  settingsError.value = '';
  try {
    const result = await apiPut(endpoint, { settings: draft.value, revision: setting.value.revision });
    if (id !== settingsSequence) return;
    setting.value = result;
    draft.value = structuredClone(result.settings);
    void loadRewards();
  } catch (error) {
    if (id === settingsSequence) settingsError.value = error?.message || '审核设置保存失败';
  } finally {
    if (id === settingsSequence) settingsSaving.value = false;
  }
}
function closeDrawer(force = false) {
  if (isBusy.value || review.value) return;
  if (!force && dirty.value) { discard.value = true; return; }
  settingsSequence += 1;
  discard.value = false;
  drawer.value = '';
  draft.value = null;
}
function openSettings() {
  drawer.value = 'settings';
  setting.value = null;
  void loadSettings();
}
function showReward(row) {
  const person = peopleById.value.get(row.userId);
  if (!person) return;
  emit('select', person);
  selected.value = row.userId;
  drawer.value = 'reward';
}
watch([() => props.enabled, () => props.userId, mode, () => props.period?.start, () => props.period?.end], loadRewards, { immediate: true });
watch([() => props.enabled, () => props.userId], loadTasks, { immediate: true });
onBeforeUnmount(() => { rewardSequence += 1; taskSequence += 1; settingsSequence += 1; });
defineExpose({ hasPendingChanges: () => dirty.value, isBusy: () => isBusy.value });
</script>

<template>
  <div v-if="enabled" class="visit-quality-toolbar" aria-label="拜访排行视图" role="group">
    <button type="button" :aria-pressed="mode === 'visits'" @click="mode = 'visits'">拜访排行</button>
    <button type="button" :aria-pressed="mode === 'rewards'" @click="mode = 'rewards'">奖励排行</button>
    <button type="button" @click="drawer = 'mine'">我的审核({{ tasks?.length ?? '—' }})</button>
    <button v-if="admin" type="button" @click="openSettings">审核设置</button>
  </div>
  <slot name="filters" />
  <slot v-if="mode === 'visits' || !enabled" />
  <section v-else class="visit-quality-scroll" aria-label="奖励排行" :aria-busy="rewardLoading">
    <p v-if="rewardLoading" class="visit-quality-note" role="status">正在读取奖励排行…</p>
    <p v-else-if="rewardError" class="visit-quality-note" role="alert">{{ rewardError }} <button type="button" @click="loadRewards">重试</button></p>
    <template v-else-if="reward">
      <p class="visit-quality-note">{{ reward.enabled ? '已评分日志按当前规则估算奖励，费用结算以正式记录为准。' : '奖励尚未启用。有效客户数按已留存提交快照的日志统计。' }}</p>
      <table aria-label="拜访奖励排行">
        <thead><tr><th>名次</th><th>姓名</th><th>有效客户</th><th>奖励</th><th>扣罚</th><th>净额</th><th scope="col"><span class="sr-only">操作</span></th></tr></thead>
        <tbody>
          <tr v-for="(row, index) in rows" :key="row.userId" :class="{ 'visit-quality-selected': row.userId === employeeId }">
            <td>{{ row.rewardCents == null ? '—' : index + 1 }}</td>
            <td><button type="button" @click="emit('select', peopleById.get(row.userId))">{{ personName(row.userId) }}</button></td>
            <td>{{ row.count }}</td><td>{{ money(row.rewardCents) }}</td><td>—</td><td>—</td>
            <td><button type="button" :aria-label="`${personName(row.userId)}奖罚详情`" @click="showReward(row)">详情</button></td>
          </tr>
          <tr v-if="!rows.length"><td colspan="7" class="visit-quality-note">当前范围暂无已留存提交快照的日志</td></tr>
        </tbody>
      </table>
    </template>
  </section>
  <PlatformDetailDrawer :open="Boolean(drawer)" :suspended="discard || Boolean(review)" :labelled-by="'visit-quality-drawer-title'"
    :close-on-backdrop="!isBusy" :close-on-escape="!isBusy" width="640px" @close="closeDrawer()">
    <header class="visit-quality-drawer-head">
      <h2 id="visit-quality-drawer-title">{{ title }}</h2>
      <button type="button" aria-label="关闭" :disabled="isBusy" @click="closeDrawer()"><X :size="18" aria-hidden="true" /></button>
    </header>
    <section v-if="drawer === 'mine'" class="visit-quality-drawer-body">
      <p v-if="tasksLoading" role="status">正在读取审核事项…</p>
      <p v-else-if="tasksError" role="alert">{{ tasksError }} <button type="button" @click="loadTasks">重试</button></p>
      <table v-else-if="tasks?.length" aria-label="待审核日志">
        <thead><tr><th>姓名</th><th>日期</th><th>状态</th><th scope="col"><span class="sr-only">操作</span></th></tr></thead>
        <tbody><tr v-for="row in tasks" :key="`${row.employeeUserId}:${row.workDate}`">
          <td>{{ row.employeeName }}</td><td>{{ row.workDate }}</td><td>待评</td>
          <td><button type="button" @click="review = row">去评价</button></td>
        </tr></tbody>
      </table>
      <p v-else>暂无待审核事项</p>
    </section>
    <form v-else-if="drawer === 'settings'" class="visit-quality-drawer-body" @submit.prevent="saveSettings">
      <p v-if="settingsLoading" role="status">正在读取审核设置…</p>
      <p v-if="settingsError" role="alert">{{ settingsError }} <button v-if="!draft" type="button" @click="loadSettings">重试</button></p>
      <fieldset v-if="draft" :disabled="isBusy">
        <label><input v-model="draft.enabled" type="checkbox" />启用有效拜访奖励</label>
        <p>按业务员、日期和客户去重。客户需要当天有实际线下拜访，已保存登记，并填写拜访目的、联系人和内容。</p>
        <table aria-label="每个有效客户奖励">
          <thead><tr><th>业务员级别</th><th>奖励基数（元／客户）</th></tr></thead>
          <tbody><tr v-for="(amount, grade) in draft.ratesByGrade" :key="grade">
            <th scope="row">{{ grade }}</th>
            <td><input type="number" :aria-label="`${grade}奖励基数`" :value="amount / 100" min="0" max="10000" step="0.01" required
              @change="draft.ratesByGrade[grade] = Math.round($event.target.valueAsNumber * 100)" /></td>
          </tr></tbody>
        </table>
        <table aria-label="日志评分系数">
          <thead><tr><th>日志评分</th><th>系数（%）</th></tr></thead>
          <tbody><tr v-for="(_, rating) in draft.factors" :key="rating">
            <th scope="row">{{ rating }}</th><td><input v-model.number="draft.factors[rating]" :aria-label="`${rating}评分系数`" type="number" min="0" max="1000" required /></td>
          </tr></tbody>
        </table>
        <p>审核人按现有 CRM 销售管理权限确定。</p>
        <button type="submit" :disabled="!dirty || isBusy">{{ settingsSaving ? '正在保存…' : '保存设置' }}</button>
      </fieldset>
    </form>
    <section v-else-if="drawer === 'reward' && selectedReward" class="visit-quality-drawer-body">
      <p>{{ personName(selectedReward.userId) }} · {{ selectedReward.grade || '—' }}</p>
      <table aria-label="每日奖励明细">
        <thead><tr><th>日期</th><th>有效客户</th><th>评分</th><th>奖励</th></tr></thead>
        <tbody><tr v-for="day in selectedReward.days" :key="day.date">
          <td>{{ day.date }}</td><td>{{ day.count }}</td><td>{{ day.rating || '待评' }}</td><td>{{ money(day.rewardCents) }}</td>
        </tr></tbody>
      </table>
    </section>
  </PlatformDetailDrawer>
  <LogQuality v-if="review" :row="review" :actor-id="userId" @close="review = null" @busy="reviewBusy = $event" @reviewed="loadTasks(); loadRewards()" />
  <PlatformUnsavedChangesDialog :open="discard" @cancel="discard = false" @confirm="closeDrawer(true)" />
</template>

<style scoped>
.visit-quality-toolbar { display:flex; flex-wrap:wrap; flex-shrink:0; gap:4px; padding:6px 8px; border-bottom:1px solid var(--mj-border,#e2e8f0); }
button { border:1px solid var(--mj-border,#e2e8f0); border-radius:5px; padding:3px 6px; background:white; font-size:12px; line-height:1.5; white-space:nowrap; }
button[aria-pressed="true"] { border-color:var(--mj-primary,#2563eb); background:var(--mj-primary-soft,#eff6ff); color:var(--mj-primary,#2563eb); }
button:hover:not(:disabled) { color:var(--mj-primary,#2563eb); }
button:disabled { opacity:.5; cursor:not-allowed; }
.visit-quality-selected { background:var(--mj-primary-soft,#eff6ff); }
.visit-quality-scroll { flex:1; min-height:0; overflow:auto; }
.visit-quality-note { padding:8px; color:var(--mj-text-muted,#64748b); font-size:12px; }
.visit-quality-drawer-head { display:flex; align-items:center; justify-content:space-between; flex-shrink:0; gap:8px; padding:12px 16px; border-bottom:1px solid var(--mj-border,#e2e8f0); }
.visit-quality-drawer-head h2 { font-weight:650; }
.visit-quality-drawer-body { flex:1; min-height:0; overflow:auto; padding:12px 16px; }
.visit-quality-drawer-body p { padding-block:8px; font-size:13px; }
table { width:100%; border-collapse:collapse; font-size:12px; }
th,td { padding:5px; border-bottom:1px solid var(--mj-border,#e2e8f0); text-align:left; white-space:nowrap; }
th { background:var(--mj-surface-soft,#f8fafc); }
input[type="number"] { width:100%; border:1px solid var(--mj-border,#e2e8f0); border-radius:4px; padding:4px 6px; }
</style>
