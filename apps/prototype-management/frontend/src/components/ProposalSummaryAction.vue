<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { Info, Sparkles, X } from '@lucide/vue';
import { PlatformDetailDrawer, PlatformSearchSelect } from '@platform-ui';
import { apiDelete, apiFetchRaw, apiGet, apiPost } from '@/api';
import { readResponseBlob, trackDownload } from '@/ui/attachment-tasks.js';
import { annotationScenesApi, BASE, fileMeta } from '../school/api';
import AnnotationLocationView from './AnnotationLocationView.vue';
import PrototypePreviewDialog from './PrototypePreviewDialog.vue';
import ProposalSummaryIssues from './ProposalSummaryIssues.vue';
import ProposalSummaryReview from './ProposalSummaryReview.vue';
import { demoProposalSummary } from './proposalSummaryIssues';

const props = defineProps({
  scope: { type: String, default: '提议列表' },
  filters: { type: Array, default: () => [] },
  total: { type: Number, default: 0 },
  loading: Boolean,
  error: String,
  unavailable: String,
  suspended: Boolean,
  scopeKey: String,
  identityKey: String,
  projectId: String,
  query: Object,
});
const emit = defineEmits(['overlay-change', 'source', 'applied']);
const id = useId(), snapshot = ref(null);
const mode = ref('demo'), task = ref(null), problem = ref(''), busy = ref(false);
const versions = ref([]), version = ref(''), contextMode = ref('prototype'), contextReady = ref(false);
const classifiedReady = ref(false), regenerationProblem = ref('');
const review = ref(null), reviewBusy = ref(false), reviewEditing = ref(false);
const located = ref(null), locationView = ref(null), locatingSource = ref(0), locationError = ref('');
let locationController, locationTrigger;
const canRegenerate = computed(() => classifiedReady.value && task.value?.status === 'succeeded'
  && !!task.value.result && task.value.result_version !== 2);
const numberedSources = computed(() => (task.value?.sources || []).map((source, index) => ({
  ...source,
  n: index + 1,
})));
const files = computed(() => (task.value?.progress?.prototype?.attachments || []).flatMap(attachment =>
  attachment.files.map(file => ({
    ...file, attachmentId: attachment.id, folder: attachment.storage_type === 'folder',
    name: file.path.split('/').pop(),
    label: attachment.storage_type === 'folder' ? attachment.name + '/' + file.path : file.path,
  }))));
const fileById = computed(() => new Map(files.value.map(file => [file.id, file])));
function downloadEvidence(file) {
  if (!file || !snapshot.value) return;
  const suffix = file.folder ? `files/${file.id}/content/` : 'content/';
  return trackDownload(file, async options => {
    const response = await apiFetchRaw(BASE + `attachments/${file.attachmentId}/` + suffix,
      { cache: 'no-store' }, null, { signal: options.signal, timeoutMs: 60000 });
    return readResponseBlob(response, options);
  }, blob => {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = file.name;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
}
const detailQuery = () => ({ ...snapshot.value.query, ...(contextReady.value ? { version: version.value } : {}) });
const taskRequest = (extra = {}) => ({
  filters: detailQuery(), ...(contextReady.value ? { context_mode: contextMode.value } : {}), ...extra,
});
let trigger = null, focusTimer, pollTimer, controller;
const running = computed(() => ['queued', 'running'].includes(task.value?.status));
const taskStatus = computed(() => task.value?.status === 'queued' ? '正在排队'
  : task.value?.status === 'running' ? '正在生成总结'
    : task.value?.status === 'cancelled' ? '已取消生成' : '');
const collectionPath = () => BASE + `projects/${props.projectId}/proposal-ai-summaries/`;
const taskPath = () => collectionPath() + `${task.value.id}/`;
function stopRequest() {
  window.clearTimeout(pollTimer);
  controller?.abort();
  controller = undefined;
  busy.value = false;
}
function schedule() {
  window.clearTimeout(pollTimer);
  if (reviewEditing.value || reviewBusy.value) return;
  if (running.value || task.value?.status === 'succeeded') {
    pollTimer = window.setTimeout(poll, running.value ? 1500 : 5000);
  }
}
async function request(operation, onError) {
  stopRequest();
  const local = controller = new AbortController();
  busy.value = true;
  problem.value = '';
  try {
    await operation(local.signal);
    if (!local.signal.aborted) schedule();
  } catch (error) {
    if (local.signal.aborted) return;
    if ([401, 403, 404, 409].includes(Number(error.status))) task.value = null;
    else if (onError) {
      onError(error);
      schedule();
      return;
    }
    problem.value = error.message || '暂时无法获取总结，请重试。';
  } finally {
    if (!local.signal.aborted) busy.value = false;
  }
}
async function poll() {
  const path = taskPath();
  await request(async signal => {
    const data = await apiGet(path, null, { signal });
    if (!signal.aborted) task.value = data;
  });
}
function setReviewEditing(value) {
  if (reviewEditing.value === value) return;
  reviewEditing.value = value;
  if (value) stopRequest();
  else if (snapshot.value && !busy.value) schedule();
}
function setReviewBusy(value) {
  reviewBusy.value = value;
  if (value) stopRequest();
  else if (snapshot.value && !busy.value) schedule();
}
function reviewUpdated(updated) {
  task.value = updated;
}
function executionApplied() {
  emit('applied');
  if (snapshot.value) void poll();
}
async function resume(generate = true) {
  mode.value = 'checking';
  await request(async signal => {
    let data;
    try {
      data = await apiGet(collectionPath(), {
        filters: JSON.stringify(detailQuery()), context_mode: contextMode.value,
      }, { signal });
    } catch (error) {
      if (error.status === 404 && error.data?.code === 'NOT_FOUND' && !signal.aborted) {
        mode.value = 'demo';
        return;
      }
      throw error;
    }
    if (signal.aborted) return;
    if (data.automatic) {
      mode.value = 'automatic';
      return;
    }
    mode.value = data.enabled ? 'live' : 'demo';
    if (!data.enabled) return;
    contextReady.value = data.context_version === 2;
    classifiedReady.value = data.result_version === 2;
    versions.value = data.versions || [];
    task.value = data.task || null;
    if (contextReady.value && !versions.value.some(item => item.id === version.value)) version.value = '';
    if (!task.value && generate && (!contextReady.value || version.value)) {
      const created = await apiPost(collectionPath(), taskRequest(), { signal });
      if (!signal.aborted) task.value = created;
    }
  });
}
async function retry() {
  if (!task.value || problem.value) return resume();
  const retryTask = task.value.id;
  await request(async signal => {
    const data = await apiPost(collectionPath(), taskRequest({ retry_task: retryTask }), { signal });
    if (!signal.aborted) task.value = data;
  });
}
async function regenerate() {
  if (!canRegenerate.value || busy.value) return;
  const previous = task.value.id;
  regenerationProblem.value = '';
  await request(async signal => {
    const data = await apiPost(collectionPath(), {
      regenerate: true,
      retry_task: previous,
    }, { signal });
    if (!signal.aborted) task.value = data;
  }, error => {
    regenerationProblem.value = error.message || '暂时无法重新生成总结，请重试。';
  });
}
function selectVersion(value) {
  version.value = value;
  task.value = null;
  if (value) void resume();
}
function summarizeProposals() {
  contextMode.value = 'proposals';
  task.value = null;
  void resume();
}
async function cancel() {
  const path = taskPath();
  await request(async signal => {
    const data = await apiDelete(path, { signal });
    if (!signal.aborted) task.value = data;
  });
}
function openSource(source) {
  if (!source || reviewBusy.value) return;
  close(false);
  emit('source', source.id);
}
function resetLocation() {
  locationController?.abort();
  locationController = undefined;
  locatingSource.value = 0;
  located.value = null;
  locationError.value = '';
}
async function returnFromLocation() {
  resetLocation();
  await nextTick();
  if (locationTrigger?.isConnected) locationTrigger.focus({ preventScroll: true });
  locationTrigger = null;
}
async function locateSource(number) {
  const source = task.value?.sources[number - 1];
  if (!source?.has_annotation || reviewBusy.value || reviewEditing.value) return;
  resetLocation();
  const local = locationController = new AbortController();
  locatingSource.value = number;
  locationTrigger = document.activeElement;
  try {
    const record = await apiGet(BASE + `proposals/${source.id}/`, null, { signal: local.signal });
    if (local.signal.aborted) return;
    if (record.project_id !== props.projectId || record.version_id !== source.version_id || !record.preview_anchor) {
      throw new Error('提议的标注或版本已变化，请重新读取总结。');
    }
    located.value = record;
    await nextTick();
    if (!local.signal.aborted) locationView.value?.focus();
  } catch (error) {
    if (!local.signal.aborted) locationError.value = error.message || '标注位置读取失败，请重试。';
  } finally {
    if (!local.signal.aborted) locatingSource.value = 0;
  }
}
const evidenceMetadata = async (attachmentId, signal) =>
  fileMeta(await apiGet(BASE + `attachments/${attachmentId}/`, null, { signal }));
const uncoveredSources = computed(() => (task.value?.coverage?.uncovered_sources || [])
  .map(number => numberedSources.value[number - 1]).filter(Boolean));
const reason = computed(() => props.suspended ? '当前面板暂不可操作。'
  : props.unavailable || (props.loading ? '提议列表正在加载，请稍后再试。'
    : props.error ? '提议列表读取失败，请刷新后重试。'
      : props.total <= 0 ? '当前筛选没有可总结的提议。' : ''));
function open(event) {
  if (reason.value || snapshot.value) return;
  window.clearTimeout(focusTimer);
  trigger = event.currentTarget;
  const query = Object.fromEntries(Object.entries(props.query || {}).filter(([key, value]) =>
    !['page', 'project', 'project_scope'].includes(key) && typeof value === 'string' && value));
  mode.value = props.projectId ? 'checking' : 'demo';
  task.value = null;
  problem.value = '';
  regenerationProblem.value = '';
  versions.value = [];
  version.value = query.version || '';
  contextReady.value = false;
  classifiedReady.value = false;
  contextMode.value = 'prototype';
  snapshot.value = { scope: props.scope, total: props.total, filters: props.filters.map(filter => ({ ...filter })), query };
  if (props.projectId) void resume();
}
function close(restore = true) {
  if (!snapshot.value) return;
  stopRequest();
  resetLocation();
  locationTrigger = null;
  reviewEditing.value = reviewBusy.value = false;
  task.value = null;
  snapshot.value = null;
  if (restore) nextTick(() => {
    // The opening action becomes inert before the shared shell captures focus.
    // Restore only after that shell and the underlying panel finish cleanup.
    focusTimer = window.setTimeout(() => {
      if (trigger?.isConnected && !trigger.disabled && !trigger.closest('[inert]')) trigger.focus({ preventScroll: true });
    }, 0);
  });
}
function requestClose() {
  if (reviewBusy.value) return;
  if (located.value) {
    void returnFromLocation();
    return;
  }
  if (review.value && !review.value.requestClose()) return;
  close();
}
watch(() => !!snapshot.value, value => emit('overlay-change', value), { flush: 'sync' });
// A stale result surface must not survive an identity, scope or permission change.
watch(() => [props.identityKey, props.scopeKey, props.projectId, props.suspended, props.error, props.unavailable], () => close(false));
watch(() => task.value?.status, value => { if (value !== 'succeeded') resetLocation(); });
onBeforeUnmount(() => { stopRequest(); resetLocation(); window.clearTimeout(focusTimer); emit('overlay-change', false); });
</script>

<template>
  <div class="proposal-list-summary">
    <span v-if="!loading && !error && !unavailable" class="proposal-list-summary-count">共 {{ total.toLocaleString('zh-CN') }} 条提议</span>
    <span class="proposal-summary-action" :title="reason || undefined">
      <button type="button" class="prototype-button proposal-summary-button" :disabled="!!reason || !!snapshot" :aria-describedby="reason ? `${id}-reason` : undefined" aria-haspopup="dialog" @click="open"><Sparkles :size="16" aria-hidden="true"/>AI 总结</button>
      <span v-if="reason" :id="`${id}-reason`" class="proposal-summary-sr">{{ reason }}</span>
    </span>
  </div>
  <PlatformDetailDrawer v-if="snapshot" open :labelled-by="`${id}-title`" @close="requestClose">
    <header class="proposal-summary-header" data-proposal-summary-header>
      <div class="proposal-summary-heading"><span class="proposal-summary-icon"><Sparkles :size="20" aria-hidden="true"/></span><h2 :id="`${id}-title`">AI 总结</h2><span v-if="mode === 'demo'" class="proposal-summary-demo">界面演示</span></div>
      <button type="button" class="proposal-summary-close" aria-label="关闭 AI 总结" :disabled="reviewBusy" @click="requestClose"><X :size="18" aria-hidden="true"/></button>
    </header>
    <AnnotationLocationView v-if="located" ref="locationView" class="proposal-summary-location"
      :record="located" :preview-component="PrototypePreviewDialog" :metadata="evidenceMetadata"
      :scenes="annotationScenesApi" @close="returnFromLocation"/>
    <div v-show="!located" class="proposal-summary-body" role="region" aria-label="AI 总结内容" tabindex="0">
      <div v-if="mode === 'demo'" class="proposal-summary-notice" role="note"><Info :size="18" aria-hidden="true"/><p><strong>AI 尚未接入，以下为界面演示。</strong><span>示例仅展示总结结构，不代表对当前提议的分析结果。</span></p></div>
      <div v-if="mode === 'automatic'" class="proposal-summary-notice" role="status"><Info :size="18" aria-hidden="true"/><p>项目已启用自动归纳。项目负责人和应用管理员可通过「AI 归纳」审阅。</p></div>
      <section class="proposal-summary-scope" :aria-labelledby="`${id}-scope`">
        <h3 :id="`${id}-scope`">总结范围</h3>
        <dl>
          <div><dt>当前列表</dt><dd>{{ snapshot.scope }}</dd></div>
          <div v-if="task || !contextReady"><dt>匹配提议</dt><dd><strong>{{ task?.total ?? snapshot.total }}</strong> 条 <span class="proposal-summary-muted">· 包含未加载分页</span></dd></div>
          <div v-if="task?.coverage"><dt>归纳覆盖</dt><dd>{{ task.coverage.covered_count }} 条已归纳 · {{ uncoveredSources.length }} 条待复核</dd></div>
          <div v-if="contextReady"><dt>总结版本</dt><dd>
            <span v-if="version && (task || busy)">{{ versions.find(item => item.id === version)?.label }}</span>
            <PlatformSearchSelect v-else-if="versions.length" aria-label="总结版本" placeholder="选择已发布版本"
              :model-value="version" :options="versions.map(item => ({ value: item.id, label: item.label }))"
              :disabled="busy" @update:model-value="selectVersion"/>
            <span v-else>暂无已发布版本</span>
          </dd></div>
        </dl>
        <ul class="proposal-summary-filters" aria-label="当前筛选条件"><li v-for="filter in snapshot.filters" :key="filter.label"><span>{{ filter.label }}：</span>{{ filter.value }}</li></ul>
        <details v-if="uncoveredSources.length" class="proposal-summary-uncovered">
          <summary tabindex="0">查看待复核提议（{{ uncoveredSources.length }}）</summary>
          <ul>
            <li v-for="source in uncoveredSources" :key="source.n">
              <button type="button" class="prototype-text-button" @click="openSource(source)">{{ source.title }}</button>
            </li>
          </ul>
        </details>
      </section>
      <details v-if="files.length" class="proposal-summary-files">
        <summary>原型文件（{{ files.length }}）</summary>
        <ul>
          <li v-for="file in files" :key="file.id">
            {{ file.label }} · {{ file.kind === 'listed' ? '仅列入清单' : task?.status === 'succeeded' ? '已参与分析' : '待分析' }}
          </li>
        </ul>
      </details>
      <p v-if="contextReady && contextMode === 'proposals'" class="proposal-summary-muted">本次仅总结提议。</p>
      <template v-if="mode === 'demo'">
        <section class="proposal-summary-section" :aria-labelledby="`${id}-overview`">
          <h3 :id="`${id}-overview`">总体概览</h3>
          <p>{{ demoProposalSummary.overview }}</p>
        </section>
        <ProposalSummaryIssues :issues="demoProposalSummary.issues" :groups="demoProposalSummary.groups"
          :sources="demoProposalSummary.sources" :files="demoProposalSummary.files" example/>
      </template>
      <p v-else-if="problem || (task?.error && !task?.result)" class="prototype-error" role="alert">{{ problem || task.error }}</p>
      <template v-else-if="task?.result">
        <section class="proposal-summary-section">
          <h3>总体概览</h3>
          <p>{{ task.result.overview }}</p>
        </section>
        <p v-if="task.stale" class="proposal-summary-stale" role="note">{{ task.error || '来源已变化，此总结仅供历史查看。' }} 可以查看修订历史，但不能继续编辑或应用。</p>
        <ProposalSummaryIssues v-if="task.result_version === 2" :key="task.id" :issues="task.result.issues"
          :groups="task.groups" :sources="numberedSources" :files="files"
          :locating-source="locatingSource" @locate-source="locateSource"
          @open-source="number => openSource(task.sources[number - 1])"
          @download-file="fileId => downloadEvidence(fileById.get(fileId))"/>
        <p v-if="locationError" class="prototype-error" role="alert">{{ locationError }}</p>
        <p v-if="regenerationProblem" class="prototype-error" role="alert">{{ regenerationProblem }}</p>
        <section v-for="group in task.result_version === 2 ? [] : [{ label: '主题归纳', entries: task.result.themes }, { label: '后续建议', entries: task.result.suggestions }]" :key="group.label" class="proposal-summary-section">
          <h3>{{ group.label }}</h3>
          <dl class="proposal-summary-themes">
            <div v-for="(entry, index) in group.entries" :key="index">
              <dt>{{ entry.title }}</dt>
              <dd>{{ entry.text }}</dd>
              <dd v-if="entry.location">位置：{{ entry.location }}</dd>
              <dd v-if="entry.verification">验收：{{ entry.verification }}</dd>
              <dd v-if="entry.files?.length" class="proposal-summary-sources" aria-label="原型证据">
                <button v-for="id in entry.files" :key="id" type="button" class="prototype-text-button"
                  @click="downloadEvidence(fileById.get(id))">{{ fileById.get(id)?.label }}</button>
              </dd>
              <dd class="proposal-summary-sources" aria-label="来源提议">
                <button v-for="number in entry.sources" :key="number" type="button" class="prototype-text-button" @click="openSource(task.sources[number - 1])">{{ task.sources[number - 1].title }}</button>
              </dd>
            </div>
          </dl>
        </section>
      </template>
      <p v-else role="status">
        {{ taskStatus || (contextReady && !version ? '请选择要总结的版本。' : '正在确认总结范围…') }}
        <span v-if="running && task.progress?.steps">（{{ task.progress.done }}/{{ task.progress.steps }} 批已处理）</span>
      </p>
      <ProposalSummaryReview v-if="task?.status === 'succeeded' && task.result_version === 2 && task.revision"
        :key="task.id" ref="review" :project-id="projectId" :task="task" :files="files"
        @task-updated="reviewUpdated" @busy-change="setReviewBusy" @editing-change="setReviewEditing"
        @open-source="openSource(task.sources[$event - 1])" @download-file="downloadEvidence(fileById.get($event))"
        @applied="executionApplied" @discard-and-close="close()"/>
    </div>
    <footer class="proposal-summary-footer">
      <button v-if="running && !problem" type="button" class="prototype-button" :disabled="busy" @click="cancel">取消生成</button>
      <button v-if="contextReady && version && contextMode === 'prototype' && (problem || task?.status === 'failed')"
        type="button" class="prototype-button" :disabled="busy" @click="summarizeProposals">仅总结提议</button>
      <button v-if="problem || ['failed', 'cancelled'].includes(task?.status)" type="button" class="prototype-button primary" :disabled="busy" @click="retry">重试</button>
      <button v-if="canRegenerate" type="button" class="prototype-button" :disabled="busy" @click="regenerate">重新生成</button>
      <button type="button" class="prototype-button" :disabled="reviewBusy" @click="requestClose">{{ located ? '返回总结' : '关闭' }}</button>
    </footer>
  </PlatformDetailDrawer>
</template>

<style>
.proposal-summary-files { overflow-wrap: anywhere; }
.proposal-summary-files ul { max-height: 140px; overflow: auto; }
.proposal-list-summary { display: flex; align-items: center; gap: 8px; flex-shrink: 0; padding: 8px 12px; }
.proposal-list-summary-count { color: var(--mj-muted); font-size: var(--mj-caption-size, 12px); font-variant-numeric: tabular-nums; }
.proposal-summary-action { display: inline-flex; flex-shrink: 0; margin-inline-start: auto; }
.proposal-summary-button { display: inline-flex; align-items: center; justify-content: center; gap: 6px; white-space: nowrap; }
.proposal-summary-sr { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
.platform-detail-drawer-root:has(> .platform-detail-drawer-panel > [data-proposal-summary-header]) {
  --summary-inset: 20px;
  --summary-gap: 16px;
  z-index: var(--mj-layer-dialog-menu, 180);
  align-items: center;
  justify-content: center;
  padding: var(--summary-inset);
}
.platform-detail-drawer-root > .platform-detail-drawer-panel:has(> [data-proposal-summary-header]) {
  width: min(860px, calc(100vw - 2 * var(--summary-inset)));
  height: auto;
  max-height: calc(100dvh - 2 * var(--summary-inset));
  margin: 0;
  border-radius: var(--mj-radius, 10px);
  overflow: hidden;
  animation: none;
  background: var(--mj-surface, white);
  color: var(--mj-text, #0f172a);
}
.proposal-summary-header, .proposal-summary-heading, .proposal-summary-footer { display: flex; align-items: center; }
.proposal-summary-header { flex-shrink: 0; justify-content: space-between; gap: var(--summary-gap); padding: var(--summary-gap) var(--summary-inset); border-bottom: 1px solid var(--mj-border, #e2e8f0); }
.proposal-summary-heading { min-width: 0; gap: 10px; }
.proposal-summary-heading h2 { margin: 0; font-size: 18px; line-height: 26px; font-weight: 600; }
.proposal-summary-icon { display: inline-flex; align-items: center; justify-content: center; width: 36px; height: 36px; border-radius: var(--mj-control-radius, 8px); color: var(--mj-primary, #2563eb); background: var(--mj-primary-soft, #eff6ff); }
.proposal-summary-demo { padding: 2px 8px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-tag-radius, 6px); font-size: 12px; font-weight: 500; color: var(--mj-muted, #64748b); background: var(--mj-surface-soft, #f8fafc); }
.proposal-summary-close { display: inline-flex; justify-content: center; align-items: center; flex-shrink: 0; width: 32px; height: 32px; padding: 0; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface, white); color: var(--mj-muted, #64748b); cursor: pointer; }
.proposal-summary-close:hover { color: var(--mj-text, #0f172a); background: var(--mj-surface-soft, #f8fafc); }
.proposal-summary-body { min-height: 0; overflow: auto; overscroll-behavior: contain; display: grid; gap: var(--summary-gap); padding: var(--summary-inset); font-size: 14px; line-height: 1.65; }
.proposal-summary-location { height: min(640px, calc(100dvh - 160px)); flex: 0 1 auto; }
.proposal-summary-uncovered { margin-top: 8px; }
.proposal-summary-uncovered summary { color: var(--mj-primary, #2563eb); cursor: pointer; }
.proposal-summary-uncovered ul { margin: 4px 0 0; padding-inline-start: 20px; max-height: 140px; overflow: auto; }
.proposal-summary-uncovered button { white-space: normal; text-align: start; overflow-wrap: anywhere; }
.proposal-summary-stale { margin: 0; padding: 8px 10px; border-radius: var(--mj-control-radius, 8px); color: var(--mj-warning, #92400e); background: var(--mj-warning-soft, #fffbeb); font-size: 13px; }
.proposal-summary-notice { display: flex; gap: 10px; padding: 12px; border-radius: var(--mj-control-radius, 8px); background: var(--mj-primary-soft, #eff6ff); color: var(--mj-primary, #2563eb); }
.proposal-summary-notice > svg { flex-shrink: 0; margin-top: 3px; }
.proposal-summary-notice p { margin: 0; }
.proposal-summary-notice span { display: block; margin-top: 2px; font-size: 13px; }
.proposal-summary-scope { padding-bottom: var(--summary-gap); border-bottom: 1px solid var(--mj-border, #e2e8f0); }
.proposal-summary-body h3 { display: flex; align-items: center; gap: 8px; margin: 0 0 10px; font-size: 14px; line-height: 22px; font-weight: 600; }
.proposal-summary-scope dl { display: grid; gap: 6px; margin: 0; }
.proposal-summary-scope dl > div { display: flex; gap: 12px; min-width: 0; }
.proposal-summary-scope dt { flex: 0 0 60px; color: var(--mj-muted, #64748b); }
.proposal-summary-scope dd { min-width: 0; margin: 0; overflow-wrap: anywhere; }
.proposal-summary-muted { color: var(--mj-muted, #64748b); font-size: 12px; }
.proposal-summary-filters { display: flex; flex-wrap: wrap; gap: 6px; margin: 12px 0 0; padding: 0; list-style: none; }
.proposal-summary-filters li { max-width: 100%; padding: 3px 8px; border-radius: var(--mj-tag-radius, 6px); background: var(--mj-surface-soft, #f8fafc); color: var(--mj-body, #475569); font-size: 12px; overflow-wrap: anywhere; white-space: pre-wrap; }
.proposal-summary-filters li > span { color: var(--mj-muted, #64748b); }
.proposal-summary-section p { margin: 0; color: var(--mj-body, #475569); white-space: pre-wrap; overflow-wrap: anywhere; }
.proposal-summary-themes { margin: 0; padding: 0 0 0 12px; border-left: 2px solid var(--mj-border, #e2e8f0); display: grid; gap: 12px; }
.proposal-summary-themes dt { font-size: 13px; font-weight: 600; }
.proposal-summary-themes dd { margin: 2px 0 0; color: var(--mj-body, #475569); font-size: 13px; }
.proposal-summary-sources { display: flex; flex-wrap: wrap; gap: 4px 8px; }
.proposal-summary-footer { flex-shrink: 0; justify-content: flex-end; gap: 8px; padding: 12px var(--summary-inset); border-top: 1px solid var(--mj-border, #e2e8f0); }
.proposal-summary-footer .prototype-button { min-height: 32px; }
.proposal-summary-close:focus-visible, .proposal-summary-body:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: -2px; }
</style>
