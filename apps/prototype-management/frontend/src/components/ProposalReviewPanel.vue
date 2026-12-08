<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { PlatformSearchSelect as SearchSelect } from '@platform-ui';
import ChangeRoundIssues from './ChangeRoundIssues.vue';
import { changeRoundApi as api, reviewRouteUnavailable } from '../services/change-round';

const props = defineProps({ projectId: String, versionId: String, suspended: Boolean });
const emit = defineEmits(['busy-change', 'dirty-change', 'unavailable', 'history', 'started', 'source']);
const state = ref(null), draft = ref([]), version = ref(props.versionId || '');
const attachment = ref(''), selected = ref([]), previous = ref(false), confirmed = ref(false);
const loading = ref(false), saving = ref(false), error = ref(''), conflicted = ref(false), confirmStart = ref(false);
const staleDetails = ref(false), currentAttachments = ref([]), confirmRefresh = ref(false);
let controller, timer, generation = 0;
let startReceipt;
const same = (left, right) => JSON.stringify(left) === JSON.stringify(right);
const order = computed(() => draft.value.map(item => item.id));
const dirty = computed(() => !!state.value && (!same(draft.value, state.value.issues || []) || selected.value.length > 0 || previous.value));
const busy = computed(() => loading.value || saving.value || props.suspended);
const options = computed(() => (state.value?.attachments || []).map(item => ({ value: item.id, label: item.name })));
const group = computed(() => draft.value.filter(item => item.target === attachment.value && !item.frozen_round && !item.stale && !item.target_state && !item.awaiting_round));
const retired = computed(() => draft.value.filter(item => item.stale || item.frozen_round || item.awaiting_round || item.target_state === 'unavailable'));
const approved = computed(() => group.value.filter(item => item.decision === 'approved' && !item.requires_review));
const context = computed(() => state.value?.contexts?.find(item => (item.attachment_id || '') === attachment.value));
const assignable = computed(() => (state.value?.sources || []).filter(item => item.id && !item.attachment_id && !item.locked && !item.is_previous));
const unavailableTargets = computed(() => (state.value?.issues || []).some(item => item.target_state === 'unavailable'));
const selectedTarget = computed(() => options.value.some(option => option.value === attachment.value));
const targetOptions = computed(() => [{value: 'unassigned', label: '未指定原型'}, ...options.value]);
const current = computed(() => state.value?.version_id && state.value.version_id === state.value.current_version_id);
const startDisabled = computed(() => busy.value || dirty.value || conflicted.value || !state.value?.can_start || state.value.updating
  || state.value.status !== 'ready' || !selectedTarget.value || !approved.value.length || group.value.some(item => item.requires_review || item.decision === 'pending'));

function clear() { window.clearTimeout(timer); controller?.abort(); generation++; }
function apply(next) {
  state.value = next;
  version.value = next.version_id || '';
  draft.value = JSON.parse(JSON.stringify(next.issues || []));
  const choices = next.attachments || [];
  if (attachment.value && !choices.some(item => item.id === attachment.value)) attachment.value = '';
  if (choices.length === 1 && !attachment.value && !(next.issues || []).some(item => !item.target && !item.stale)) attachment.value = choices[0].id;
  selected.value = [];
  previous.value = confirmed.value = false;
  confirmStart.value = conflicted.value = confirmRefresh.value = false;
}
function schedule() {
  window.clearTimeout(timer);
  if (!props.suspended && !saving.value && !confirmStart.value && state.value?.enabled)
    timer = window.setTimeout(() => read({ poll: true }), 2500);
}
async function read({ poll = false } = {}) {
  if (!props.projectId || props.suspended || saving.value) return;
  clear();
  const request = controller = new AbortController(), token = generation;
  if (!poll) loading.value = true;
  try {
    const next = await api.review(props.projectId, version.value, request.signal);
    if (token !== generation) return;
    if (!next.enabled) { state.value = null; draft.value = []; selected.value = []; previous.value = false; emit('unavailable'); return; }
    if (next.withheld) {
      apply(next);
      error.value = '部分来源的访问范围已变化，归纳结果已收起。';
      return;
    }
    if (poll && dirty.value && state.value?.revision !== next.revision) {
      conflicted.value = true;
      error.value = '审阅清单已有更新。当前编辑已保留，请核对后刷新。';
    } else if (!poll || !dirty.value && (state.value?.revision !== next.revision || state.value?.updating !== next.updating || !state.value)) {
      apply(next);
      error.value = '';
    } else if (!dirty.value) {
      state.value = next;
    }
  } catch (reason) {
    if (token !== generation) return;
    const status = Number(reason.status || reason.code);
    if (!state.value && reviewRouteUnavailable(reason)) { emit('unavailable'); return; }
    if ([401, 403, 404].includes(status)) { state.value = null; draft.value = []; selected.value = []; previous.value = false; }
    error.value = reason.message || '读取归纳失败，请重试。';
  } finally {
    if (token === generation) { loading.value = false; schedule(); }
  }
}
async function perform(callback, after = apply) {
  if (busy.value || conflicted.value || !state.value) return;
  clear();
  const request = controller = new AbortController(), token = generation;
  saving.value = true;
  error.value = '';
  try {
    const next = await callback(request.signal);
    if (token === generation) after(next);
  } catch (reason) {
    if (token !== generation) return;
    const status = Number(reason.status || reason.code);
    if ([401, 403, 404].includes(status)) { state.value = null; draft.value = []; selected.value = []; previous.value = false; }
    conflicted.value = status === 409;
    error.value = reason.message || '操作未完成，请重试。';
  } finally {
    if (token === generation) { saving.value = false; schedule(); }
  }
}
function patch(values) {
  return perform(signal => api.editReview(props.projectId, { version_id: state.value.version_id, revision: state.value.revision, ...values }, signal));
}
function save() {
  const saved = new Map(state.value.issues.map(item => [item.id, item]));
  const changes = draft.value.filter(item => !item.frozen_round && !same(item, saved.get(item.id))).map(item => {
    const before = saved.get(item.id);
    if (!before) return { target: item.target, decision: item.decision, decision_note: item.decision_note, content: item.content };
    return { id: item.id, revision: item.revision, decision: item.decision, decision_note: item.decision_note,
      ...(same(item.content, before.content) ? {} : { content: item.content }),
      confirm: !item.requires_review && (before.requires_review || item.decision === 'approved' && !same(item.content, before.content)) };
  });
  const existingOrder = order.value.filter(id => saved.has(id));
  const ordered = !same(existingOrder, state.value.issues.map(item => item.id));
  if (changes.length || ordered) void patch({ ...(changes.length ? { issues: changes } : {}), ...(ordered ? { order: existingOrder } : {}) });
}
function addIssue() {
  draft.value.push({ id: crypto.randomUUID(), target: attachment.value, decision: 'pending', decision_note: '',
    content: { category: 'feature_rule', title: '', location: '', description: '', recommendation: '', verification: '', confirmation: '', sources: [], files: [] } });
}
function decide(item, key, value) {
  item[key] = value;
  if (key === 'decision' && value !== 'pending') item.requires_review = false;
}
function move(index, delta) {
  const subset = group.value;
  const a = draft.value.indexOf(subset[index]), b = draft.value.indexOf(subset[index + delta]);
  if (a >= 0 && b >= 0) [draft.value[a], draft.value[b]] = [draft.value[b], draft.value[a]];
}
function openSource(item) { if (!dirty.value && !saving.value) emit('source', item); }
function chooseVersion(next) {
  if (dirty.value || next === version.value) return;
  version.value = next;
  attachment.value = '';
  state.value = null;
  void read();
}
function chooseAttachment(value) { attachment.value = value === 'unassigned' ? '' : value; selected.value = []; confirmed.value = false; }
async function confirmPrevious() {
  await perform(signal => api.review(props.projectId, state.value.current_version_id, signal), next => {
    currentAttachments.value = (next.attachments || []).map(item => ({ value: item.id, label: item.name }));
    previous.value = true;
    attachment.value = currentAttachments.value.length === 1 ? currentAttachments.value[0].value : '';
  });
}
function carry() {
  const sourceIds = selected.value;
  const target = { attachment_id: attachment.value, source_ids: sourceIds, confirm_previous: true };
  const body = { version_id: state.value.current_version_id, revision: 0, target };
  void perform(async signal => {
    const currentReview = await api.review(props.projectId, body.version_id, signal);
    return api.editReview(props.projectId, { ...body, revision: currentReview.revision }, signal);
  });
}
function assign() {
  void patch({ target: { attachment_id: attachment.value, source_ids: selected.value } });
}
function start() {
  if (startDisabled.value) return;
  const body = { revision: state.value.revision, version_id: state.value.version_id, attachment_id: attachment.value,
    confirm_text_only: context.value?.state !== 'verified' };
  const key = JSON.stringify(body);
  if (startReceipt?.key !== key) startReceipt = { key, id: crypto.randomUUID() };
  void perform(signal => api.startReview(props.projectId, { ...body, request_id: startReceipt.id }, signal), result => emit('started', result));
}
watch(() => props.projectId, () => {
  clear(); state.value = null; draft.value = []; selected.value = []; version.value = props.versionId || '';
  attachment.value = ''; error.value = ''; loading.value = saving.value = false; conflicted.value = previous.value = false;
  void read();
}, { immediate: true });
watch(() => props.suspended, value => { if (!value) { if (state.value) schedule(); else if (!error.value) void read(); } });
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(saving, value => emit('busy-change', value), { flush: 'sync' });
onBeforeUnmount(() => { clear(); emit('dirty-change', false); emit('busy-change', false); });
</script>

<template>
  <section class="review-panel" aria-label="自动归纳清单" :aria-busy="loading || saving">
    <p v-if="loading" role="status">正在读取自动归纳…</p>
    <p v-if="error" class="review-error" role="alert">{{ error }}</p>
    <div v-if="error" class="review-actions">
      <button type="button" class="review-button" :disabled="busy" @click="dirty ? confirmRefresh = true : read()">{{ dirty ? '放弃本地修改并刷新' : '重新读取' }}</button>
      <template v-if="confirmRefresh">
        <span>重新读取将清除本地审阅输入。</span>
        <button type="button" class="review-button" :disabled="busy" @click="confirmRefresh = false">继续编辑</button>
        <button type="button" class="review-button primary" :disabled="busy" @click="read()">确认放弃</button>
      </template>
    </div>
    <template v-if="state">
      <div class="review-controls">
        <label>提议版本<SearchSelect :model-value="version" :options="state.versions.map(item => ({value: item.id, label: item.label}))" aria-label="提议版本" :disabled="busy || dirty" @update:model-value="chooseVersion"/></label>
        <label>目标原型<SearchSelect :model-value="attachment || 'unassigned'" :options="targetOptions" aria-label="目标原型" :disabled="busy || dirty || previous" @update:model-value="chooseAttachment"/></label>
        <button type="button" class="review-button" :disabled="busy || dirty" @click="emit('history')">构建记录</button>
      </div>
      <p v-if="state.updating" role="status">后台正在更新归纳结果。</p>
      <p v-else-if="state.status === 'idle'" role="status">{{ state.versions.length ? '暂无归纳结果。收到新提议后会自动更新。' : '发布正式版本后即可查看归纳。' }}</p>
      <p v-if="state.task?.status === 'failed'" class="review-error" role="alert">{{ state.task.error || '自动归纳未完成。' }}
        <button type="button" class="review-button" :disabled="busy || dirty || conflicted" @click="patch({ retry_task: state.task.id })">重试归纳</button>
      </p>
      <div v-for="(item, index) in (state.overviews || []).filter(item => (item.attachment_id || '') === attachment)" :key="index" class="review-overview">
        <h3>总体概览</h3><p>{{ item.text }}</p>
      </div>
      <p v-if="context?.warning" class="review-notice">{{ context.warning }}</p>
      <details v-if="context?.files?.length" class="review-details"><summary>原型文件依据</summary><ul><li v-for="file in context.files" :key="file.id">{{ file.path }}</li></ul></details>
      <p v-if="unavailableTargets" class="review-notice">部分建议所关联的原型已不可用，可在历史建议中查看。</p>
      <section v-if="assignable.length && selectedTarget && !previous" class="review-section" aria-label="关联原型">
        <details><summary>为普通提议关联所选原型</summary>
          <div class="review-source-options">
            <label v-for="source in assignable" :key="source.id"><input v-model="selected" type="checkbox" :value="source.id" :disabled="busy || conflicted || selected.length >= 100 && !selected.includes(source.id)">{{ source.title }}</label>
          </div>
          <button type="button" class="review-button" :disabled="busy || conflicted || !selected.length" @click="assign">保存关联并自动核对</button>
        </details>
      </section>
      <div v-if="!current && state.current_version_id && state.sources.some(item => item.id)" class="review-section">
        <button v-if="!previous" type="button" class="review-button" :disabled="busy || dirty" @click="confirmPrevious">沿用到当前正式版本</button>
        <template v-else>
          <label>当前正式版本的原型<SearchSelect :options="currentAttachments" :model-value="attachment" aria-label="当前正式版本的原型" :disabled="busy" @update:model-value="attachment = $event"/></label>
          <div class="review-source-options">
            <label v-for="source in state.sources.filter(item => item.id && !item.locked)" :key="source.id"><input v-model="selected" type="checkbox" :value="source.id" :disabled="busy || selected.length >= 100 && !selected.includes(source.id)">{{ source.title }}</label>
          </div>
          <label class="review-check"><input v-model="confirmed" type="checkbox" :disabled="busy">已确认所选旧版问题仍适用于当前版本</label>
          <div class="review-actions"><button type="button" class="review-button primary" :disabled="busy || conflicted || !confirmed || !attachment || !selected.length" @click="carry">沿用并自动核对</button>
            <button type="button" class="review-button" :disabled="busy" @click="previous = confirmed = false; selected = []; attachment = ''">取消</button></div>
        </template>
      </div>
      <details v-if="state.uncovered?.length" class="review-details">
        <summary>待人工核对（{{ state.uncovered.length }}）</summary>
        <ul><li v-for="entry in state.uncovered" :key="entry.number">
          <button type="button" class="review-link" :disabled="busy || dirty || !state.sources[entry.number - 1]?.id" @click="openSource(state.sources[entry.number - 1])">{{ state.sources[entry.number - 1]?.title }}</button>
          <span> · {{ entry.reason }}</span></li></ul>
      </details>
      <ChangeRoundIssues v-if="!previous" :issues="group" :sources="state.sources || []" :editable="true" :blocked="busy || conflicted || state.withheld || confirmStart"
        @edit="decide" @review-confirm="$event.requires_review = false" @content="(item, key, value) => { item.content[key] = value; if (item.decision === 'approved') item.requires_review = true; }" @source="openSource" @move="move"/>
      <details v-if="retired.length" class="review-details" @toggle="staleDetails = $event.target.open">
        <summary>历史建议与关联轮次（{{ retired.length }}）</summary>
        <ChangeRoundIssues v-if="staleDetails" :issues="retired" :sources="state.sources || []" :blocked="busy || dirty" @source="openSource"/>
      </details>
      <p v-if="state.status === 'ready' && !group.length && !previous && !state.withheld" role="status">所选原型暂无待审阅的修改项。</p>
      <div v-if="!previous" class="review-actions">
        <button v-if="selectedTarget && state.sources.some(item => item.id)" type="button" class="review-button" :disabled="busy || conflicted || state.withheld" @click="addIssue">补充修改项</button>
        <button v-if="dirty && !selected.length" type="button" class="review-button" :disabled="busy || conflicted" @click="save">保存审阅</button>
        <button v-if="current && selectedTarget && group.length" type="button" class="review-button primary" :disabled="startDisabled" @click="confirmStart = true">开始构建</button>
      </div>
      <div v-if="confirmStart" class="review-section" role="group" aria-label="确认开始构建">
        <p>{{ context?.state === 'verified' ? '将按当前顺序构建已通过的修改项。' : '当前结果只依据提议文字。请核对所选原型后确认构建。' }} 共 {{ approved.length }} 项。</p>
        <div class="review-actions"><button type="button" class="review-button" :disabled="saving" @click="confirmStart = false; schedule()">取消</button>
          <button type="button" class="review-button primary" :disabled="startDisabled" @click="start">确认开始构建</button></div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.review-panel, .review-section, .review-overview { display: grid; gap: 10px; min-width: 0; }
.review-panel :is(p,h3) { margin: 0; overflow-wrap: anywhere; }
.review-panel h3 { font-size: 14px; }
.review-controls, .review-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: end; }
.review-controls label { display: grid; flex: 1 1 160px; min-width: 0; gap: 4px; }
.review-button { padding: 4px 10px; min-height: 32px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface, #fff); color: var(--mj-text, #0f172a); font: inherit; cursor: pointer; }
.review-button.primary { color: #fff; border-color: var(--mj-primary, #2563eb); background: var(--mj-primary, #2563eb); }
.review-button:disabled { opacity: .55; cursor: default; }
.review-section, .review-details, .review-overview, .review-notice { padding: 10px 12px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); }
.review-details :is(ul,ol) { margin: 8px 0 0; padding-inline-start: 20px; overflow-wrap: anywhere; }
.review-source-options { display: grid; gap: 4px; max-height: 200px; overflow: auto; padding-block: 8px; }
.review-source-options label, .review-check { display: flex; align-items: baseline; gap: 6px; }
.review-error { color: var(--mj-danger, #dc2626); }
.review-link { border: 0; padding: 0; background: transparent; color: var(--mj-primary, #2563eb); font: inherit; cursor: pointer; }
.review-panel summary { color: var(--mj-primary, #2563eb); cursor: pointer; }
</style>
