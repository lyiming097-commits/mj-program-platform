<script setup>
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { ListChecks } from '@lucide/vue';
import IterationModal from '../school/iteration/IterationModal.vue';
import BuildCandidatePreview from './BuildCandidatePreview.vue';
import AnnotationLocationView from './AnnotationLocationView.vue';
import ChangeRoundIssues from './ChangeRoundIssues.vue';
import { changeRoundApi as api } from '../services/change-round.js';

const RoundLocationPreview = defineAsyncComponent(() => import('./PrototypePreviewDialog.vue'));

const props = defineProps({ projectId: String, identityKey: String, suspended: Boolean, embedded: Boolean, historyOnly: Boolean });
const emit = defineEmits(['overlay-change', 'dirty-change', 'busy-change', 'source', 'delivered', 'open-versions']);
const show = ref(false), pane = ref('history'), available = ref(false), rows = ref([]), round = ref(null);
const loading = ref(''), saving = ref(false), error = ref(''), scopeError = ref(''), artifactError = ref('');
const scope = ref(null), attachment = ref(''), previous = ref(false), query = ref(''), search = ref(''), selections = ref({});
const carryoverConfirmed = ref(false);
const draft = ref([]), checks = ref({}), artifact = ref(null), preview = ref(null), confirm = ref(null);
const title = ref(''), notes = ref(''), conflicted = ref(false), trigger = ref(null), discardOpen = ref(false);
const acknowledged = ref(false), previewClose = ref(null);
const located = ref(null), locationView = ref(null), locating = ref(false), locationError = ref('');
let generation = 0, controller, scopeRequest, artifactRequest, locationRequest, timer, previewTrigger;
const commands = new Map();
const stateLabels = {
  draft: '待总结', summarizing: '正在总结', review: '待审阅', building: '正在构建',
  paused: '已暂停', acceptance: '待验收', ready: '待交付', delivering: '正在交付', completed: '已交付', cancelled: '已取消',
};
const revisionLabels = { edit: '人工审阅', summarize: '生成总结', start: '开始构建', pause: '暂停构建', retry: '继续构建', skip: '跳过问题', accept: '验收问题', rebuild: '重新构建', deliver: '确认交付', cancel: '取消轮次' };
const pollingStates = new Set(['summarizing', 'building', 'delivering']);
const version = computed(() => scope.value?.versions.find(item => item.current) || scope.value?.versions[0]);
const chosen = computed(() => Object.values(selections.value));
const hasCarryover = computed(() => chosen.value.some(source => source.is_previous));
const wrongAttachment = source => !source.is_previous && !!source.attachment_id && !!attachment.value && source.attachment_id !== attachment.value;
const attachmentMismatch = computed(() => chosen.value.some(wrongAttachment));
const isReview = computed(() => round.value?.status === 'review');
const isAccepting = computed(() => round.value?.status === 'acceptance' && !!artifact.value);
const approvalPending = computed(() => !draft.value.some(item => item.decision === 'approved') || draft.value.some(item => item.decision === 'pending'));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const draftFields = item => ({ content: item.content, decision: item.decision, decision_note: item.decision_note });
const edited = computed(() => isReview.value && (draft.value.length !== round.value.issues.length || draft.value.some((item, index) => {
  const saved = round.value.issues[index];
  return !saved || item.id !== saved.id || !same(draftFields(item), draftFields(saved));
})));
const checkItems = computed(() => Object.entries(checks.value).flatMap(([id, selection]) => {
  const issue = round.value?.issues.find(item => item.id === id);
  return issue && selection.acceptance !== 'pending' && (selection.acceptance !== issue.acceptance || selection.note !== issue.acceptance_note)
    ? [{ id, revision: issue.revision, ...selection }] : [];
}));
const checksDirty = computed(() => Object.keys(checks.value).length > 0);
const dirty = computed(() => show.value && (pane.value === 'setup' && (chosen.value.length > 0 || !!attachment.value)
  || edited.value || checksDirty.value || !!notes.value.trim() || !!title.value.trim()));
const blocked = computed(() => props.suspended || saving.value || locating.value || !!confirm.value || discardOpen.value);
const deliveryAction = computed(() => round.value?.delivery_action || (artifact.value?.actions?.includes('create_proposal') ? 'create_proposal' : 'publish'));
const deliveryBlocked = computed(() => round.value?.delivery_blocked || (artifact.value && !artifact.value.actions?.includes(deliveryAction.value)
  ? '当前候选不具备交付条件，请核对项目版本和原型附件。' : ''));
const unverifiedAnnotations = computed(() => (artifact.value?.annotation_results || []).filter(item => item.status !== 'verified'));
const rejectedItem = computed(() => round.value?.issues?.find(item => item.acceptance === 'rejected'));
const stopping = computed(() => round.value?.status === 'paused' && round.value.issues.some(issue => issue.build_status === 'building'));
const canCancel = computed(() => round.value && !['delivering', 'completed', 'cancelled'].includes(round.value.status));

function errorText(reason, fallback) { return reason?.message || fallback; }
function statusOf(reason) { return Number(reason?.status || reason?.code); }
function stopReads() { generation++; controller?.abort(); scopeRequest?.abort(); artifactRequest?.abort(); locationRequest?.abort(); window.clearTimeout(timer); }
function resetDraft() { draft.value = []; checks.value = {}; notes.value = title.value = ''; acknowledged.value = false; }
function close(restore = true) {
  show.value = false;
  stopReads();
  resetDraft();
  rows.value = []; round.value = scope.value = artifact.value = null;
  selections.value = {};
  attachment.value = error.value = scopeError.value = artifactError.value = '';
  loading.value = ''; saving.value = false; conflicted.value = false;
  preview.value = located.value = null; locating.value = false; locationError.value = '';
  previewTrigger = null; discardOpen.value = false; confirm.value = null;
  commands.clear();
  if (restore) void nextTick(() => { if (trigger.value?.isConnected && !trigger.value.closest('[inert]')) trigger.value.focus({ preventScroll: true }); });
}
function open() {
  if (show.value || props.suspended) return;
  show.value = true;
  controller = new AbortController();
  void history();
}
function openBuilt(next) {
  if (show.value || props.suspended) return;
  show.value = true;
  controller = new AbortController();
  setRound(next);
}
defineExpose({ open, openBuilt });
watch(show, value => emit('overlay-change', value), { flush: 'sync' });
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(saving, value => emit('busy-change', value), { flush: 'sync' });
watch(() => [props.projectId, props.identityKey], () => { if (show.value) close(false); }, { flush: 'sync' });
watch(() => props.suspended, value => { if (!value && show.value) schedule(); });
onBeforeUnmount(() => { stopReads(); emit('overlay-change', false); emit('dirty-change', false); emit('busy-change', false); });

async function history() {
  const token = generation;
  pane.value = 'history';
  loading.value = 'history'; error.value = '';
  try {
    const data = await api.list(props.projectId, controller.signal);
    if (token !== generation) return;
    available.value = data.enabled === true && data.can_manage === true;
    rows.value = data.rounds || [];
  } catch (reason) {
    if (token !== generation) return;
    available.value = false; rows.value = [];
    error.value = statusOf(reason) === 404 ? '本轮修改功能尚未启用。' : errorText(reason, '读取修改轮次失败，请重试。');
  } finally { if (token === generation) loading.value = ''; }
}
function setup() {
  pane.value = 'setup';
  previous.value = carryoverConfirmed.value = false; query.value = search.value = attachment.value = '';
  selections.value = {}; scope.value = null; error.value = '';
  void readScope();
}
async function readScope(offset = 0) {
  scopeRequest?.abort();
  const pending = scopeRequest = new AbortController(), token = generation;
  loading.value = 'scope'; scopeError.value = '';
  try {
    const result = await api.scope(props.projectId, { include_previous: String(previous.value), q: search.value, offset }, pending.signal);
    if (token !== generation || pending.signal.aborted) return;
    scope.value = { ...result, sources: offset ? [...scope.value.sources, ...result.sources] : result.sources };
    if (attachment.value && !result.attachments.some(item => item.id === attachment.value)) attachment.value = '';
  } catch (reason) {
    if (token === generation && !pending.signal.aborted) {
      if ([401, 403, 404].includes(statusOf(reason))) handleProblem(reason);
      else scopeError.value = errorText(reason, '读取可用原型或提议失败，请重试。');
    }
  } finally { if (token === generation && !pending.signal.aborted) loading.value = ''; }
}
function togglePrevious(value) {
  previous.value = value;
  carryoverConfirmed.value = false;
  if (!value) selections.value = Object.fromEntries(Object.entries(selections.value).filter(([, source]) => !source.is_previous));
  void readScope();
}
function toggleSource(source, selected) {
  if (selected && chosen.value.length >= (scope.value?.limit || 100)) return;
  const next = { ...selections.value };
  if (selected) next[source.id] = source;
  else delete next[source.id];
  selections.value = next;
  if (source.is_previous) carryoverConfirmed.value = false;
}
function trackedRequest(action, data) {
  const key = JSON.stringify([round.value?.id, action, data]);
  if (!commands.has(key)) commands.set(key, crypto.randomUUID());
  return { ...data, request_id: commands.get(key) };
}
function handleProblem(reason) {
  if ([401, 403, 404].includes(statusOf(reason))) {
    round.value = artifact.value = null;
    rows.value = []; scope.value = null; selections.value = {};
    available.value = false; pane.value = 'history'; resetDraft();
  }
  error.value = errorText(reason, '操作未完成，请核对后重试。');
}
async function perform(operation) {
  if (saving.value || props.suspended || conflicted.value) return false;
  const token = generation;
  saving.value = true; error.value = '';
  try {
    const next = await operation(controller.signal);
    if (token !== generation) return false;
    setRound(next);
    return true;
  } catch (reason) {
    if (token === generation) {
      conflicted.value = statusOf(reason) === 409 && pane.value === 'detail';
      handleProblem(reason);
    }
    return false;
  } finally { if (token === generation) { saving.value = false; schedule(); } }
}
function create() {
  const data = { version_id: version.value?.id, attachment_id: attachment.value,
    sources: chosen.value.map(source => ({ id: source.id, revision: source.revision, ...(source.is_previous ? { allow_previous: true } : {}) })) };
  if (!data.version_id || !data.attachment_id || !data.sources.length || attachmentMismatch.value || hasCarryover.value && !carryoverConfirmed.value) return;
  void perform(signal => api.create(props.projectId, trackedRequest('create', data), signal));
}
function setRound(next) {
  if (!next || next.project_id !== props.projectId) return;
  const before = round.value;
  if (before?.id === next.id && before.revision > next.revision) return;
  round.value = next;
  pane.value = 'detail';
  if (next.status === 'review') draft.value = (next.issues || []).map(item => JSON.parse(JSON.stringify(item)));
  if (before?.id === next.id && before.status !== 'completed' && next.status === 'completed') emit('delivered', next);
  schedule();
}
async function readRound(id, { poll = false, recheck = false } = {}) {
  const token = generation;
  if (!poll) { loading.value = 'detail'; error.value = ''; }
  try {
    const next = await api.detail(id, controller.signal);
    if (token !== generation) return;
    if (poll && (pane.value !== 'detail' || blocked.value)) return;
    if (recheck && (edited.value || checksDirty.value)) {
      const current = round.value;
      if (next.id === current.id && next.revision >= current.revision && next.status === current.status && same(next.issues.map(item => [item.id, item.revision]), current.issues.map(item => [item.id, item.revision]))) {
        round.value = next;
      } else {
        error.value = '本轮问题或验收状态已变化。当前编辑已保留，核对最新结果前请先放弃本地编辑。';
        return;
      }
    } else {
      if (!recheck) resetDraft();
      if (poll) error.value = '';
      setRound(next);
    }
    conflicted.value = false;
  } catch (reason) { if (token === generation) handleProblem(reason); }
  finally { if (token === generation) { if (!poll) loading.value = ''; schedule(); } }
}
function schedule() {
  window.clearTimeout(timer);
  if (show.value && pane.value === 'detail' && round.value && (pollingStates.has(round.value.status) || stopping.value) && !blocked.value) {
    timer = window.setTimeout(() => readRound(round.value.id, { poll: true }), 1800);
  }
}
function openRound(id) { if (!blocked.value) void readRound(id); }
function leaveDetail() {
  if (blocked.value) return;
  if (dirty.value) { discardOpen.value = true; return; }
  resetDetail();
}
function resetDetail() {
  round.value = artifact.value = null;
  resetDraft();
  conflicted.value = discardOpen.value = false;
  void history();
}
function discardForRefresh() {
  discardOpen.value = false;
  draft.value = round.value.issues.map(item => JSON.parse(JSON.stringify(item)));
  checks.value = {};
  void readRound(round.value.id, { recheck: true });
}
async function loadArtifact(id) {
  artifactRequest?.abort();
  artifact.value = null; artifactError.value = '';
  if (!id) return;
  const pending = artifactRequest = new AbortController();
  try {
    const result = await api.artifact(id, pending.signal);
    if (!pending.signal.aborted && id === round.value?.checkpoint_artifact_id) artifact.value = result;
  } catch (reason) {
    if (!pending.signal.aborted) artifactError.value = errorText(reason, '候选变更读取失败，请重试。');
  }
}
watch(() => artifact.value?.digest, () => { acknowledged.value = false; });
watch(() => round.value?.checkpoint_artifact_id, loadArtifact);
watch(() => [round.value?.status, round.value?.revision], ([status], [before]) => {
  if (round.value?.checkpoint_artifact_id && status === 'ready' && status !== before) void loadArtifact(round.value.checkpoint_artifact_id);
});
function editIssue(issue, key, value) { issue[key] = value; }
function editContent(issue, key, value) {
  if (key === 'category' && value === 'irrelevant') {
    issue.content.verification = '';
    if (issue.decision === 'approved') issue.decision = 'pending';
  }
  if (key === 'sources' && new Set(value.map(number => round.value.sources[number - 1]?.version_id)).size > 1) {
    error.value = '同一问题只能关联来自同一版本的提议。请拆分问题后再调整来源。';
    return;
  }
  issue.content[key] = value;
}
function move(index, direction) {
  const next = index + direction;
  [draft.value[index], draft.value[next]] = [draft.value[next], draft.value[index]];
  void nextTick(() => document.activeElement?.scrollIntoView?.({ block: 'nearest' }));
}
function addIssue() {
  draft.value.push({ key: crypto.randomUUID(), decision: 'pending', decision_note: '', content: {
    category: 'feature_rule', title: '', location: '', description: '', recommendation: '', verification: '', confirmation: '', sources: [], files: [],
  } });
}
function saveReview() {
  const savedById = new Map(round.value.issues.map(item => [item.id, item]));
  const issues = draft.value.flatMap((item, index) => {
    const position = index + 1;
    const saved = savedById.get(item.id);
    if (saved && saved.position === position && same(draftFields(item), draftFields(saved))) return [];
    return [{ ...(item.id ? { id: item.id, revision: item.revision } : {}), position, ...draftFields(item) }];
  });
  if (!issues.length) return;
  const invalid = issues.find(({ content }) => !content.sources.length || ['title', 'location', 'description', 'recommendation'].some(field => !content[field].trim()) || content.category !== 'irrelevant' && !content.verification.trim());
  if (invalid) { error.value = `请补全第 ${invalid.position} 项的问题、来源和验收方式。`; return; }
  void perform(signal => api.update(round.value.id, trackedRequest('edit', { revision: round.value.revision, issues }), signal));
}
function verify(issue, key, value) {
  const next = { acceptance: issue.acceptance, note: issue.acceptance_note, ...checks.value[issue.id], [key]: value };
  const entries = { ...checks.value };
  if (next.acceptance === issue.acceptance && next.note === issue.acceptance_note) delete entries[issue.id];
  else entries[issue.id] = next;
  checks.value = entries;
}
async function saveChecks() {
  if (!checkItems.value.length) return;
  if (await action('accept', { items: checkItems.value })) checks.value = {};
}
function action(name, extras = {}) {
  if (!round.value || blocked.value) return Promise.resolve(false);
  const data = trackedRequest(name, { revision: round.value.revision, ...extras });
  return perform(signal => api.action(round.value.id, name, data, signal));
}
async function confirmAction() {
  const choice = confirm.value;
  if (!choice || saving.value) return;
  confirm.value = null;
  if (await action(choice.action, choice.data) && choice.action === 'deliver') notes.value = title.value = '';
}
function openSource(source) { if (source?.id && !blocked.value) emit('source', source.id); }
async function locateSource(source, event) {
  if (!source?.attachment_id || blocked.value) return;
  locationRequest?.abort();
  const pending = locationRequest = new AbortController();
  const deadline = Date.now() + 12000;
  const timer = setTimeout(() => pending.abort('timeout'), 12000);
  previewTrigger = event.currentTarget;
  locating.value = true;
  locationError.value = '';
  try {
    const record = await api.proposal(source.id, pending.signal);
    pending.signal.throwIfAborted();
    const anchor = record.previewAnchor || record.preview_anchor;
    if ((record.projectId || record.project_id) !== props.projectId || (record.versionId || record.version_id) !== source.version_id
        || record.revision !== source.revision || anchor?.attachmentId !== source.attachment_id) {
      throw new Error('提议版本或标注已变化，请刷新后再定位。');
    }
    located.value = { ...record, locatingDeadline: deadline };
    await nextTick();
    locationView.value?.focus();
  } catch (reason) {
    if (!pending.signal.aborted) locationError.value = errorText(reason, '无法恢复此提议的标注位置。');
    else if (pending.signal.reason === 'timeout') locationError.value = '读取原标注超时，请重试。';
  } finally {
    clearTimeout(timer);
    if (locationRequest === pending) { locating.value = false; schedule(); }
  }
}
function showPreview(event) {
  if (!artifact.value || blocked.value) return;
  previewTrigger = event.currentTarget;
  preview.value = artifact.value;
  void nextTick(() => previewClose.value?.focus({ preventScroll: true }));
}
function dismissView() {
  if (saving.value || props.suspended) return;
  if (preview.value || located.value) {
    preview.value = located.value = null;
    const source = previewTrigger;
    previewTrigger = null;
    void nextTick(() => { if (source?.isConnected) source.focus({ preventScroll: true }); });
  }
  else if (confirm.value) confirm.value = null;
  else if (discardOpen.value) discardOpen.value = false;
  else close();
  schedule();
}
async function openVersions() {
  close();
  await nextTick();
  emit('open-versions');
}
function historyDate(value) { return value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : ''; }
function deliveryPrompt() {
  const git = deliveryAction.value === 'create_proposal';
  confirm.value = { action: 'deliver', title: git ? '确认保存为修改方案' : '确认发布正式版本',
    message: git ? '最终候选将保存为修改方案，并进入现有 Git 审核流程。' : '将本轮验收通过的最终候选发布为新的正式版本。',
    data: { title: title.value.trim(), notes: notes.value.trim(), ...(unverifiedAnnotations.value.length ? { acknowledged_annotation_ids: unverifiedAnnotations.value.map(item => item.id) } : {}) } };
}
</script>

<template>
  <div v-if="!embedded" class="round-entry">
    <button ref="trigger" class="round-button" type="button" :disabled="suspended || show" aria-haspopup="dialog" @click="open"><ListChecks :size="16" aria-hidden="true"/>本轮修改</button>
  </div>
  <IterationModal v-if="show" :title="located ? '来源标注' : preview ? '本轮候选预览' : confirm?.title || '本轮修改'" drawer wide :busy="saving" :suspended="suspended" :dirty="!preview && !located && !confirm && !discardOpen && dirty" @close="dismissView">
    <div v-if="preview" class="round-preview">
      <BuildCandidatePreview :key="preview.id" :artifact="preview" active :suspended="suspended" @close="dismissView" @escape="dismissView"/>
    </div>
    <div v-else-if="located" class="round-preview"><AnnotationLocationView ref="locationView" :record="located" :preview-component="RoundLocationPreview" :metadata="api.attachment" :scenes="api.scenes" :suspended="suspended" @close="dismissView"/></div>
    <div v-else-if="confirm" class="round-confirm"><p>{{ confirm.message }}</p></div>
    <div v-else-if="discardOpen" class="round-confirm"><p>{{ conflicted ? '重新读取会清除此轮未保存内容。' : '返回轮次记录会清除此轮未保存内容。' }}</p></div>
    <div v-show="!preview && !located && !confirm && !discardOpen" class="round-workspace" :aria-busy="!!loading || saving || locating">
      <p v-if="error" class="round-error" role="alert">{{ error }}</p>
      <p v-if="locationError" class="round-error" role="alert">{{ locationError }}</p>
      <div v-if="conflicted && round" class="round-actions">
        <button type="button" class="round-button" :disabled="blocked || !!loading" @click="readRound(round.id, { recheck: true })">重新读取并核对</button>
        <button v-if="dirty" type="button" class="round-button" :disabled="blocked || !!loading" @click="discardOpen = true">放弃编辑并刷新</button>
      </div>
      <p v-if="loading === 'history' || loading === 'detail'" class="round-muted" role="status">{{ loading === 'history' ? '正在读取修改轮次…' : '正在读取轮次详情…' }}</p>
      <section v-if="pane === 'history'" class="round-section" aria-label="轮次记录">
        <header class="round-heading"><h3>轮次记录</h3><button v-if="available && !historyOnly" type="button" class="round-button primary" :disabled="blocked || !!loading" @click="setup">创建本轮修改</button></header>
        <p v-if="!loading && !error && !available" class="round-muted" role="status">本轮修改功能尚未启用或当前身份没有操作权限。</p>
        <button v-if="error" type="button" class="round-button" :disabled="blocked || !!loading" @click="history">重试读取</button>
        <p v-if="available && !rows.length && !loading" class="round-muted">暂无修改轮次。</p>
        <ul v-if="rows.length" class="round-history">
          <li v-for="entry in rows" :key="entry.id">
            <button type="button" class="round-link" :disabled="blocked || !!loading" @click="openRound(entry.id)">{{ entry.version_label }} · {{ entry.attachment_name }}</button>
            <span>{{ stateLabels[entry.status] }}</span><time :datetime="entry.created_at">{{ historyDate(entry.created_at) }}</time>
          </li>
        </ul>
      </section>
      <section v-else-if="pane === 'setup'" class="round-section" aria-label="选择本轮范围">
        <header class="round-heading"><h3>选择本轮范围</h3><button type="button" class="round-button" :disabled="blocked || !!loading" @click="leaveDetail">轮次记录</button></header>
        <button v-if="error" type="button" class="round-button" :disabled="blocked || !!loading" @click="readScope()">重新读取可选范围</button>
        <p v-if="loading === 'scope'" class="round-muted" role="status">正在读取可用原型与提议…</p>
        <p v-if="scopeError" class="round-error" role="alert">{{ scopeError }} <button type="button" class="round-link" :disabled="blocked || !!loading" @click="readScope()">重试</button></p>
        <template v-if="scope">
          <p v-if="!version" class="round-muted">项目暂无正式版本。请发布一个版本后再创建本轮修改。</p>
          <template v-else>
            <p>当前正式版本 <strong>{{ version.label }}</strong></p>
            <label class="round-field">基准原型附件<select v-model="attachment" :disabled="blocked || !!loading || !scope.attachments.length"><option value="">请选择一个原型</option><option v-for="file in scope.attachments" :key="file.id" :value="file.id">{{ file.name }} · {{ file.kind === 'folder' ? '文件夹' : 'HTML' }}</option></select></label>
            <p v-if="!scope.attachments.length" class="round-muted">当前版本没有可编辑的 HTML 或文件夹原型。</p>
            <div class="round-heading"><h4>来源提议</h4><span>{{ chosen.length }} 条已选 · 最多 {{ scope.limit }} 条</span></div>
            <label class="round-check"><input type="checkbox" :checked="previous" :disabled="blocked || !!loading" @change="togglePrevious($event.target.checked)">查看历史版本提议</label>
            <form class="round-actions" @submit.prevent="search = query.trim(); readScope()">
              <label class="round-field">搜索提议<input v-model="query" type="search" maxlength="200" :disabled="blocked"></label>
              <button type="submit" class="round-button" :disabled="blocked || !!loading">搜索</button>
            </form>
            <ul v-if="scope.sources.length" class="round-sources">
              <li v-for="source in scope.sources" :key="source.id">
                <label class="round-check"><input type="checkbox" :checked="!!selections[source.id]" :disabled="blocked || !selections[source.id] && (source.already_delivered || wrongAttachment(source) || chosen.length >= scope.limit)" @change="toggleSource(source, $event.target.checked)">{{ source.title }}</label>
                <span>{{ source.version_label }}<template v-if="source.is_previous"> · 历史版本</template><template v-if="source.already_delivered"> · 已交付</template></span>
                <small v-if="wrongAttachment(source)">标注属于同版本的另一原型</small>
                <button type="button" class="round-link" :disabled="blocked" @click="openSource(source)">{{ source.is_previous ? '查看历史提议' : '查看提议' }}</button>
                <button v-if="source.attachment_id" type="button" class="round-link" :disabled="blocked" :aria-label="`定位标注 · ${source.title}`" @click="locateSource(source, $event)">定位标注</button>
                <small v-for="delivery in source.prior_deliveries" :key="delivery.version_id" class="round-prior">曾交付于 {{ delivery.version_label }}<template v-if="delivery.titles?.length"> · {{ delivery.titles.join('、') }}</template></small>
              </li>
            </ul>
            <p v-else-if="!loading" class="round-muted">当前条件下暂无可选提议。</p>
            <button v-if="scope.next_offset != null" type="button" class="round-button" :disabled="blocked || !!loading" @click="readScope(scope.next_offset)">加载更多提议</button>
            <details v-if="chosen.length"><summary>已选提议（{{ chosen.length }}）</summary><ul class="round-sources"><li v-for="source in chosen" :key="source.id"><span>{{ source.title }} · {{ source.version_label }}</span><button type="button" class="round-link" :disabled="blocked" @click="toggleSource(source, false)">移除</button></li></ul></details>
            <label v-if="hasCarryover" class="round-check"><input v-model="carryoverConfirmed" type="checkbox" :disabled="blocked">已核对所选历史提议仍适用于当前正式版本</label>
            <p v-if="attachmentMismatch" class="round-error" role="alert">所选提议含其他原型的标注，请移除这些提议或调整基准原型。</p>
            <div class="round-actions"><button type="button" class="round-button primary" :disabled="blocked || !!loading || !attachment || !chosen.length || attachmentMismatch || hasCarryover && !carryoverConfirmed" @click="create">保存轮次范围</button></div>
          </template>
        </template>
      </section>
      <template v-else-if="round">
        <section class="round-section" aria-label="轮次进度">
          <header class="round-heading"><h3>{{ stateLabels[round.status] }}</h3><button type="button" class="round-button" :disabled="blocked || !!loading" @click="leaveDetail">轮次记录</button></header>
          <p>基准 {{ round.version_label }} · {{ round.attachment_name }} · {{ round.sources.length }} 条提议</p>
          <p v-if="round.error" class="round-error" role="alert">{{ round.error }}</p>
          <p v-if="round.status === 'summarizing'" role="status">正在结合原型和提议生成总结<template v-if="round.summary?.steps">（{{ round.summary.done }}/{{ round.summary.steps }}）</template>。</p>
          <p v-if="round.status === 'building'" role="status">审阅通过的问题按确认顺序逐项构建。</p>
          <p v-if="round.status === 'delivering'" role="status">{{ round.delivery?.proposal_id ? '已交付修改方案，请前往「协作与版本管理」完成 Git 审核。' : '正在处理本轮交付。' }}</p>
          <button v-if="round.status === 'delivering' && round.delivery?.proposal_id" type="button" class="round-button" :disabled="blocked" @click="openVersions">前往协作与版本管理</button>
          <p v-if="round.delivery?.error" class="round-error" role="alert">{{ round.delivery.error }}</p>
          <p v-if="round.status === 'completed' && round.delivered_version_label">已发布正式版本 {{ round.delivered_version_label }}</p>
          <details v-if="round.sources.length"><summary>已锁定来源（{{ round.sources.length }} 条）</summary><ul class="round-sources"><li v-for="(source, index) in round.sources" :key="source.id || source.number || index"><button type="button" class="round-link" :disabled="blocked || !source.id" @click="openSource(source)">{{ source.title }}</button><span>{{ source.version_label }}<template v-if="source.allow_previous"> · 历史版本</template></span><button v-if="source.attachment_id" type="button" class="round-link" :disabled="blocked" :aria-label="`定位标注 · ${source.title}`" @click="locateSource(source, $event)">定位标注</button><small v-for="delivery in source.prior_deliveries" :key="delivery.version_id" class="round-prior">曾交付于 {{ delivery.version_label }}<template v-if="delivery.titles?.length"> · {{ delivery.titles.join('、') }}</template></small></li></ul></details>
          <details v-if="round.revision_history?.length"><summary>操作记录</summary><ul class="round-history"><li v-for="record in round.revision_history" :key="`${record.revision}-${record.action}-${record.created_at}`"><span>{{ revisionLabels[record.action] || record.action }} · 修订 {{ record.revision }}</span><span v-if="record.actor_name">{{ record.actor_name }}</span><span v-if="record.changed_issue_count">{{ record.changed_issue_count }} 项</span><time :datetime="record.created_at">{{ historyDate(record.created_at) }}</time></li></ul></details>
          <div class="round-actions">
            <button v-if="round.status === 'draft'" type="button" class="round-button primary" :disabled="blocked || conflicted" @click="action('summarize')">{{ round.summary ? '重试 AI 总结' : '生成 AI 总结' }}</button>
            <button v-if="round.status === 'building'" type="button" class="round-button" :disabled="blocked || conflicted" @click="action('pause')">暂停构建</button>
            <template v-if="round.status === 'paused'"><button type="button" class="round-button primary" :disabled="blocked || conflicted || stopping" @click="action('retry')">{{ stopping ? '正在停止当前构建…' : '重试或继续构建' }}</button><button v-if="round.issues.some(issue => issue.build_status === 'failed')" type="button" class="round-button" :disabled="blocked || conflicted || stopping" @click="confirm = { action: 'skip', title: '跳过当前问题？', message: '该问题计入本轮未完成项，后续问题从上次成功候选继续构建。' }">跳过当前问题</button></template>
            <button v-if="canCancel" type="button" class="round-button" :disabled="blocked || conflicted || dirty" @click="confirm = { action: 'cancel', title: '取消本轮修改？', message: '取消后，该轮次将停止执行并保留在轮次记录中。' }">取消本轮</button>
          </div>
        </section>
        <section v-if="round.summary?.overview" class="round-section" aria-label="AI 问题总结">
          <h3>AI 问题总结</h3><p class="round-description">{{ round.summary.overview }}</p>
          <details v-if="round.uncovered_sources.length"><summary>待复核提议（{{ round.uncovered_sources.length }} 条）</summary><ul class="round-sources"><li v-for="number in round.uncovered_sources" :key="number"><button type="button" class="round-link" :disabled="blocked || !round.sources[number - 1]?.id" @click="openSource(round.sources[number - 1])">{{ round.sources[number - 1]?.title }}</button><span>{{ round.sources[number - 1]?.version_label }}</span></li></ul></details>
        </section>
        <section v-if="round.checkpoint_artifact_id" class="round-section" aria-label="候选与变更">
          <header class="round-heading"><h3>{{ ['acceptance','ready','delivering','completed'].includes(round.status) ? '最终候选与累计变更' : '当前候选与累计变更' }}</h3><button type="button" class="round-button" :disabled="blocked || !artifact" @click="showPreview">预览候选</button></header>
          <p v-if="artifactError" class="round-error" role="alert">{{ artifactError }} <button type="button" class="round-link" :disabled="blocked" @click="loadArtifact(round.checkpoint_artifact_id)">重试</button></p>
          <p v-else-if="!artifact" class="round-muted" role="status">正在读取候选变更…</p>
          <template v-else>
            <p>{{ artifact.change_count }} 个文件发生变化<span v-if="artifact.digest"> · 候选摘要 {{ artifact.digest.slice(0, 12) }}</span></p>
            <details v-if="artifact.changes?.length"><summary>查看累计文件变更</summary><ul class="round-sources"><li v-for="(change, index) in artifact.changes" :key="change.path || index"><span>{{ change.path }}</span><span>{{ ({added:'新增', modified:'修改', removed:'删除', deleted:'删除'})[change.change] || change.change }}</span><details v-if="change.diff" class="round-patch"><summary>查看文件差异</summary><pre>{{ change.diff }}</pre><p v-if="change.truncated" class="round-muted">差异已截断。</p></details></li></ul><p v-if="artifact.change_count > artifact.changes.length" class="round-muted">显示前 {{ artifact.changes.length }} 项。</p></details>
          </template>
          <p v-if="isAccepting">请用上方同一份最终候选逐项核对验收方式。</p>
        </section>
        <ChangeRoundIssues :issues="isReview ? draft : round.issues" :sources="round.sources" :editable="isReview" :verifying="isAccepting" :acceptance="checks" :blocked="blocked || conflicted || !!loading" @edit="editIssue" @content="editContent" @source="openSource" @move="move" @verify="verify"/>
        <div v-if="isReview" class="round-review-actions round-actions">
          <button type="button" class="round-button" :disabled="blocked || conflicted || draft.length >= 100" @click="addIssue">补充问题</button>
          <button type="button" class="round-button" :disabled="blocked || conflicted || !edited" @click="saveReview">保存审阅</button>
          <button type="button" class="round-button primary" :disabled="blocked || conflicted || edited || approvalPending" @click="confirm = { action: 'start', title: '开始构建本轮修改？', message: '开始后将锁定问题、处理决定及顺序，并逐项构建审阅通过的问题。' }">开始构建</button>
        </div>
        <div v-if="isAccepting" class="round-actions">
          <button type="button" class="round-button primary" :disabled="blocked || conflicted || !checkItems.length" @click="saveChecks">保存验收结果</button>
          <button v-if="rejectedItem" type="button" class="round-button" :disabled="blocked || conflicted || checksDirty" @click="confirm = { action: 'rebuild', title: '从未通过的问题重新构建？', message: '将从该问题之前的检查点继续。本项及其后续问题会重新构建，所有通过的验收都需要结合新候选重新确认。', data: { issue_id: rejectedItem.id } }">从未通过的问题重新构建</button>
        </div>
        <section v-if="round.status === 'ready' && artifact" class="round-section" aria-label="交付本轮修改">
          <h3>交付本轮修改</h3>
          <p v-if="deliveryBlocked" class="round-error" role="alert">{{ deliveryBlocked }}</p>
          <template v-else>
            <label v-if="deliveryAction === 'create_proposal'" class="round-field">修改方案名称<input v-model="title" maxlength="200" :disabled="blocked"></label>
            <label class="round-field">{{ deliveryAction === 'create_proposal' ? '修改说明' : '版本更新日志' }}<textarea v-model="notes" maxlength="3000" rows="3" :disabled="blocked"/></label>
            <template v-if="unverifiedAnnotations.length"><ul class="round-sources"><li v-for="item in unverifiedAnnotations" :key="item.id">{{ item.summary || item.detail || '标注需要人工核对' }}</li></ul><label class="round-check"><input v-model="acknowledged" type="checkbox" :disabled="blocked">已在候选中核对 {{ unverifiedAnnotations.length }} 条需人工确认的标注</label></template>
            <div class="round-actions"><button type="button" class="round-button primary" :disabled="blocked || conflicted || !notes.trim() || deliveryAction === 'create_proposal' && !title.trim() || unverifiedAnnotations.length > 0 && !acknowledged" @click="deliveryPrompt">{{ deliveryAction === 'create_proposal' ? '保存为修改方案' : '发布正式版本' }}</button></div>
          </template>
        </section>
      </template>
    </div>
    <template v-if="preview || located || confirm || discardOpen" #footer>
      <button ref="previewClose" type="button" class="round-button" :disabled="saving || suspended" @click="dismissView">{{ preview || located ? '返回本轮修改' : '取消' }}</button>
      <button v-if="confirm || discardOpen" type="button" class="round-button primary" :disabled="saving || suspended" @click="confirm ? confirmAction() : conflicted ? discardForRefresh() : resetDetail()">{{ confirm ? '确认' : '确认放弃' }}</button>
    </template>
  </IterationModal>
</template>

<style scoped>
.round-entry { display: flex; justify-content: flex-end; flex: none; padding: 4px 12px; }
.round-workspace, .round-section { display: grid; gap: 12px; min-width: 0; }
.round-section { border-bottom: 1px solid var(--mj-border, #e2e8f0); padding-bottom: 12px; }
.round-section :is(h3,h4,p), .round-confirm p, .round-workspace > p { margin: 0; }
.round-heading, .round-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.round-heading { justify-content: space-between; }
.round-heading h3 { font-size: 15px; }
.round-heading h4 { font-size: 14px; }
.round-button { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 30px; padding: 3px 10px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface, #fff); color: var(--mj-text, #0f172a); font: inherit; cursor: pointer; }
.round-button.primary { color: #fff; border-color: var(--mj-primary, #2563eb); background: var(--mj-primary, #2563eb); }
.round-button:disabled, .round-link:disabled { opacity: .55; cursor: default; }
.round-link { border: 0; padding: 0; background: transparent; color: var(--mj-primary, #2563eb); font: inherit; text-align: left; cursor: pointer; }
.round-field { display: grid; gap: 4px; min-width: 0; }
.round-field :is(input,textarea,select) { width: 100%; min-width: 0; padding: 5px 8px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface, #fff); color: var(--mj-text, #0f172a); font: inherit; }
.round-actions:has(input[type=search]) { align-items: end; }
.round-check { display: inline-flex; align-items: flex-start; gap: 8px; }
.round-check input { flex: none; margin-top: 3px; accent-color: var(--mj-primary, #2563eb); }
.round-sources, .round-history { margin: 0; padding: 0; list-style: none; }
.round-sources li, .round-history li { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; padding: 7px 0; border-top: 1px solid var(--mj-border, #e2e8f0); overflow-wrap: anywhere; }
.round-sources li:first-child, .round-history li:first-child { border-top: 0; }
.round-history time { color: var(--mj-muted, #64748b); margin-inline-start: auto; }
.round-sources li > span, .round-muted { color: var(--mj-muted, #64748b); }
.round-prior { flex-basis: 100%; color: var(--mj-muted, #64748b); }
.round-patch { flex-basis: 100%; min-width: 0; }
.round-patch pre { max-height: 220px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; background: var(--mj-surface-soft, #f8fafc); padding: 8px; }
.round-error { color: var(--mj-danger, #dc2626); overflow-wrap: anywhere; }
.round-description { white-space: pre-wrap; overflow-wrap: anywhere; }
.round-workspace summary { color: var(--mj-primary, #2563eb); cursor: pointer; }
.round-preview { display: flex; height: min(62dvh, 620px); min-width: 0; }
</style>

<style>
.iteration-detail-root > .platform-detail-drawer-panel:has(.round-workspace) { width: min(780px, calc(100vw - 48px)); }
</style>
