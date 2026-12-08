<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { Sparkles } from '@lucide/vue';
import { PlatformSearchSelect as SearchSelect } from '@platform-ui';
import IterationModal from '../school/iteration/IterationModal.vue';
import ChangeRoundWorkspace from './ChangeRoundWorkspace.vue';
import ProposalReviewPanel from './ProposalReviewPanel.vue';
import ProposalSummaryHistory from './ProposalSummaryHistory.vue';
import { changeRoundApi as api, reviewRouteUnavailable } from '../services/change-round';

const props = defineProps({ projectId: String, projectName: String, versionId: String, identityKey: String, suspended: Boolean });
const emit = defineEmits(['overlay-change', 'dirty-change', 'busy-change', 'source', 'delivered', 'open-versions']);
const trigger = ref(null), open = ref(false), legacy = ref(false), history = ref(false), rounds = ref(null);
const savedSummaries = ref(false), overviewTrigger = ref(null), historyTrigger = ref(null);
const project = ref(''), projects = ref([]), error = ref(''), loading = ref(false);
const dirty = ref(false), busy = ref(false), roundDirty = ref(false), roundBusy = ref(false);
let listing, ticket = 0;
const showing = computed(() => open.value || history.value);
const options = computed(() => projects.value.map(item => ({ value: item.id, label: item.name })));

async function listProjects() {
  listing?.abort();
  const request = listing = new AbortController();
  error.value = '';
  loading.value = true;
  try {
    let result;
    try {
      result = await api.reviewProjects(request.signal);
    } catch (reason) {
      if (request.signal.aborted || !reviewRouteUnavailable(reason)) throw reason;
      result = await api.legacyProjects(request.signal);
    }
    if (request.signal.aborted) return;
    projects.value = result;
    if (result.length === 1) project.value = result[0].id;
  } catch (reason) {
    if (!request.signal.aborted) error.value = reason.message || '读取可管理项目失败，请重试。';
  } finally { if (!request.signal.aborted) loading.value = false; }
}
function show() {
  if (showing.value || props.suspended) return;
  project.value = props.projectId || '';
  error.value = '';
  legacy.value = false;
  savedSummaries.value = false;
  open.value = true;
  if (!project.value) void listProjects();
}
function close(restore = true) {
  ticket++;
  listing?.abort();
  loading.value = false;
  error.value = '';
  projects.value = [];
  savedSummaries.value = false;
  open.value = history.value = legacy.value = dirty.value = busy.value = roundDirty.value = roundBusy.value = false;
  if (restore) nextTick(() => { if (trigger.value?.isConnected && !trigger.value.closest('[inert]')) trigger.value.focus({ preventScroll: true }); });
}
async function openHistory(result, manual = false) {
  const current = ++ticket;
  legacy.value = manual;
  history.value = true;
  open.value = false;
  await nextTick();
  if (current !== ticket) return;
  if (result) rounds.value?.openBuilt(result);
  else rounds.value?.open();
}
function unavailable() {
  error.value = '当前项目尚未启用自动归纳。';
  legacy.value = true;
}
function select(value) {
  if (dirty.value || busy.value) return;
  legacy.value = false;
  error.value = '';
  project.value = value;
}
function showSavedSummaries() {
  savedSummaries.value = true;
  void nextTick(() => overviewTrigger.value?.focus({ preventScroll: true }));
}
function showOverview() {
  savedSummaries.value = false;
  void nextTick(() => historyTrigger.value?.focus({ preventScroll: true }));
}
function changeHistory(value) {
  if (value) return;
  history.value = false;
  close();
}
function source(item) {
  if (dirty.value || busy.value || !item?.id) return;
  close(false);
  void nextTick(() => emit('source', item.id));
}
function historySource(id) {
  if (roundDirty.value || roundBusy.value) return;
  close(false);
  void nextTick(() => emit('source', id));
}
defineExpose({ discard: () => close(false) });
watch(showing, value => emit('overlay-change', value), { flush: 'sync' });
watch(() => dirty.value || roundDirty.value, value => emit('dirty-change', value), { flush: 'sync' });
watch(() => busy.value || roundBusy.value, value => emit('busy-change', value), { flush: 'sync' });
watch(() => [props.projectId, props.versionId, props.identityKey], () => close(false), { flush: 'sync' });
onBeforeUnmount(() => { close(false); emit('overlay-change', false); emit('dirty-change', false); emit('busy-change', false); });
</script>

<template>
  <div class="review-entry">
    <button ref="trigger" type="button" class="review-entry-button" :disabled="suspended || showing" aria-haspopup="dialog" @click="show"><Sparkles :size="16" aria-hidden="true"/>AI 归纳</button>
  </div>
  <IterationModal v-if="open" drawer wide title="AI 归纳" :dirty="dirty" :busy="busy" :suspended="suspended" @close="close()">
    <div class="review-workspace">
      <label v-if="!projectId">项目<SearchSelect :model-value="project" :options="options" aria-label="归纳项目" :disabled="busy || dirty || loading" @update:model-value="select"/></label>
      <p v-else-if="projectName">{{ projectName }}</p>
      <p v-if="loading" role="status">正在读取可管理项目…</p>
      <p v-else-if="!project && !error && !options.length" role="status">暂无有权审阅的项目。</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <button v-if="error && !project" type="button" class="review-entry-button" @click="listProjects">重试读取</button>
      <div v-if="project" class="review-workspace-actions">
        <button v-if="savedSummaries" ref="overviewTrigger" type="button" class="review-entry-button" @click="showOverview">返回归纳清单</button>
        <template v-else>
          <button v-if="legacy" type="button" class="review-entry-button" @click="openHistory(null, true)">查看本轮修改</button>
          <button ref="historyTrigger" type="button" class="review-entry-button" :disabled="dirty || busy" @click="showSavedSummaries">历史总结</button>
        </template>
      </div>
      <ProposalSummaryHistory v-if="project && savedSummaries" :key="project" :project-id="project"/>
      <ProposalReviewPanel v-if="project && !legacy" v-show="!savedSummaries" :key="project" :project-id="project" :version-id="project === projectId ? versionId : undefined"
        :suspended="suspended || savedSummaries" @unavailable="unavailable" @history="openHistory(null)" @started="openHistory" @source="source"
        @dirty-change="dirty=$event" @busy-change="busy=$event"/>
    </div>
  </IterationModal>
  <ChangeRoundWorkspace v-if="history" ref="rounds" embedded :history-only="!legacy" :project-id="project" :identity-key="identityKey" :suspended="suspended"
    @overlay-change="changeHistory" @source="historySource" @delivered="emit('delivered', $event)" @open-versions="emit('open-versions')"
    @dirty-change="roundDirty=$event" @busy-change="roundBusy=$event"/>
</template>

<style scoped>
.review-entry { display: flex; justify-content: flex-end; margin-inline-start: auto; margin-block: 4px; }
.review-entry-button { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; min-height: 32px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface, #fff); color: var(--mj-text, #0f172a); font: inherit; cursor: pointer; }
.review-entry-button:disabled { opacity: .55; cursor: default; }
.review-workspace { display: grid; gap: 12px; min-width: 0; }
.review-workspace-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.review-workspace > label { display: grid; gap: 4px; }
.review-workspace > p { margin: 0; }
.review-workspace > p[role="alert"] { color: var(--mj-danger, #dc2626); }
</style>

<style>
.iteration-detail-root > .platform-detail-drawer-panel:has(.review-workspace) { width: min(780px, calc(100vw - 48px)); }
</style>
