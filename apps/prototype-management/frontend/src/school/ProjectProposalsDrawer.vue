<script setup>
import PreviewEmbeddedPanel from '@/components/PreviewEmbeddedPanel.vue';
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { PlatformDetailDrawer, PlatformSearchSelect } from '@platform-ui';
import { MessageSquareText, RotateCcw, X } from '@lucide/vue';
import ProposalTable from './ProposalTable.vue';
import ProposalSummaryAction from '../components/ProposalSummaryAction.vue';
import ProposalReviewWorkspace from '../components/ProposalReviewWorkspace.vue';
import { loadLoginSession } from '../session';
import { proposalSummaryFilters } from '../ui/proposal-summary.js';
import ProposalFeedStatus from '../components/ProposalFeedStatus.vue';
import { useProposalFeed } from '../ui/proposal-feed.js';
import { internalApi } from './api';
import { proposalVersionFilter } from '../ui/proposal-version-filter.js';

const props = defineProps({ id: String, versionId: String, versions: Array, versionFilter: String, embedded: Boolean, projectType: String, identityKey: String, filters: Object, refreshKey: Number, suspended: Boolean, selected: String, recycled: Boolean, canEdit: Boolean, canReview: { type: Boolean, default: undefined } });
const emit = defineEmits(['close', 'navigate', 'proposal', 'invalidated', 'propose', 'version-filter-change', 'open-versions', 'overlay-change', 'dirty-change', 'busy-change', 'delivered']);
const selectedVersion = computed(() => props.versions ? proposalVersionFilter(props.versions, props.versionFilter) : null);
const versionId = computed(() => selectedVersion.value ? selectedVersion.value.versionId : props.versionId);
const service = internalApi;
const item = ref(null), loading = ref(false), error = ref('');
const useReview = computed(() => {
  if (props.recycled || props.canReview === false) return false;
  const session = loadLoginSession();
  return !!session && !session.isProxying && (props.canReview || item.value?.lifecycle_state === 'active' && item.value?.can_manage_project);
});
const scroll = ref(null), summaryOpen = ref(false), review = ref(null);
const summaryFilters = computed(() => proposalSummaryFilters(filters.value, { versionLabel: selectedVersion.value ? selectedVersion.value.label + (selectedVersion.value.value === 'latest' ? '（最新）' : '') : props.versionId ? '指定版本' : '全部版本' }));
const summaryKey = computed(() => JSON.stringify([props.id, versionId.value, props.projectType, props.recycled, filters.value]));
const filters = computed(() => ({ q: props.filters?.q || '', status: props.filters?.status || '', proposal_type: props.filters?.proposal_type || '', scope: props.filters?.scope || 'all', page: Math.max(1, Number(props.filters?.page) || 1) }));
const latest = computed(() => (item.value?.versions || []).filter(v => v.status === 'published' && !v.deleted_at).sort((a,b) => b.number-a.number)[0]);
const canPropose = computed(() => !props.recycled && !!(props.versionId || latest.value) && item.value?.can_create_proposal);
let sequence = 0;
let pendingFocus = '', focusTimer = null, disposed = false;
async function restoreFocus() {
  if (!pendingFocus) return;
  await nextTick();
  if (disposed) return;
  window.clearTimeout(focusTimer);
  focusTimer = window.setTimeout(() => {
    if (disposed || props.selected || props.suspended || feed.loading || feed.loadingMore || !pendingFocus) return;
    const target = scroll.value?.querySelector(`[data-proposal-id="${CSS.escape(pendingFocus)}"] .proposal-record-link`)
      || scroll.value?.querySelector('[aria-label="刷新当前项目提议"]')
      || scroll.value?.querySelector('.proposal-scroll');
    target?.focus({ preventScroll: true });
    pendingFocus = '';
  }, 0);
}
async function load() {
  const current = ++sequence;
  item.value = null; loading.value = true; error.value = '';
  try {
    const data = await service.get(`projects/${props.id}/${props.recycled ? '?project_scope=deleted' : ''}`);
    if (current !== sequence) return;
    item.value = data;
  } catch (reason) { if (current === sequence) error.value = reason.message; }
  finally { if (current === sequence) loading.value = false; }
}
const feed = useProposalFeed({
  key: () => item.value && (!selectedVersion.value || selectedVersion.value.valid) ? JSON.stringify([props.id, versionId.value, props.versionFilter, props.projectType, props.recycled, props.identityKey, filters.value]) : '',
  root: () => scroll.value?.querySelector('.proposal-scroll'),
  active: () => !summaryOpen.value && !props.suspended && !props.selected,
  initialPage: () => props.versions ? 1 : filters.value.page,
  read: (page, signal) => service.list('proposals/', { project: props.id, version: versionId.value, ...filters.value, page, ...(props.recycled ? { project_scope: 'deleted' } : {}) }, { signal }),
  invalidated: fail, settled: restoreFocus,
});
async function loadList(first = false) { return feed.reload({ preserve: first !== true }); }
defineExpose({ reset: () => feed.reload(), refresh: () => feed.reload({ preserve: true }), discard: () => review.value?.discard() });

function fail(reason) {
  if ([401, 403, 404, 409].includes(Number(reason.status || reason.code))) { item.value = null; error.value = reason.message; emit('invalidated'); }
}
function filter(key, value) { emit('navigate', { [{ q: 'pq', status: 'ps', proposal_type: 'pt', scope: 'pscope' }[key]]: value || null, pp: null }); }
watch(() => [props.id, props.versionId, props.identityKey], load, { immediate: true });

watch(() => props.refreshKey, () => loadList());
watch(() => props.selected, (current, previous) => { if (!current && previous) { pendingFocus = previous; restoreFocus(); } }, { flush: 'post' });
watch(() => props.suspended, suspended => { if (!suspended) restoreFocus(); });
onBeforeUnmount(() => { disposed = true; sequence++; window.clearTimeout(focusTimer); });
</script>

<template>
  <component :is="embedded ? PreviewEmbeddedPanel : PlatformDetailDrawer" :open="true" :suspended="suspended || summaryOpen" :aria-label="embedded ? '按版本筛选项目提议' : undefined" :labelled-by="embedded ? undefined : 'project-proposals-title'" @close="emit('close')">
    <header v-if="!embedded" class="prototype-drawer-header" data-version-layout data-project-proposals><div class="prototype-drawer-title"><MessageSquareText :size="20"/><div><h2 id="project-proposals-title">提议列表</h2><p v-if="item">{{ item.name }}</p></div></div><button type="button" class="prototype-icon-button" aria-label="关闭提议列表" @click="emit('close')"><X :size="18"/></button></header>
    <div class="school-drawer-body school-drawer-body--list">
      <p v-if="loading && !item" class="prototype-empty" role="status">正在加载项目…</p>
      <div v-else-if="error" class="prototype-empty"><p class="prototype-error" role="alert">{{ error }}</p><button type="button" class="prototype-button" @click="load">重试</button></div>
      <section v-if="item" ref="scroll" class="school-list-section proposal-related" aria-label="当前项目提议" :inert="summaryOpen || undefined">
        <div v-if="!embedded" class="school-section-toolbar project-proposals-toolbar"><h3>提议列表</h3><button v-if="canPropose" type="button" class="prototype-button primary" @click="emit('propose', { project: id, version: versionId })">新增提议</button><PlatformSearchSelect :model-value="filters.scope" :options="[{ value: 'all', label: '全部提议' }, { value: 'mine', label: '我提交的' }, { value: 'assigned', label: '我负责的' }]" aria-label="当前项目提议范围" @update:model-value="filter('scope', $event)"/><button type="button" class="prototype-text-button" @click="emit('navigate', { pq: null, ps: null, pt: null, pp: null, pscope: null })">重置筛选</button><button type="button" class="prototype-icon-button" aria-label="刷新当前项目提议" :disabled="feed.loading" @click="loadList(true)"><RotateCcw :size="16"/></button></div>
        <div class="project-proposal-tools">
          <ProposalReviewWorkspace v-if="useReview" ref="review" :project-id="id" :project-name="item.name" :version-id="versionId" :identity-key="identityKey" :suspended="suspended || !!selected" @overlay-change="summaryOpen=$event; emit('overlay-change', $event)" @source="emit('proposal',$event)" @open-versions="emit('open-versions')" @delivered="emit('delivered'); feed.reload({preserve:true})" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)"/>
          <ProposalSummaryAction v-else :project-id="recycled ? undefined : id" :query="{ ...filters, version: versionId }" @source="emit('proposal', $event)" @applied="feed.reload({ preserve: true })" :scope="item.name" :filters="summaryFilters" :total="feed.total" :loading="loading || feed.loading || feed.loadingMore" :error="error || feed.error || feed.moreError" :unavailable="selectedVersion?.error" :suspended="suspended || !!selected" :scope-key="summaryKey" :identity-key="identityKey" @overlay-change="summaryOpen=$event; emit('overlay-change', $event)"/>
        </div>
        <ProposalTable :versions="versions" :version-filter="versionFilter" :version-filter-disabled="suspended" @version-filter-change="emit('version-filter-change', $event)" project-only :items="feed.items" :page="1" :loading="feed.loading && !feed.items.length" :error="feed.error" :filters="filters" :selected="selected" @filter="filter" @retry="feed.retry()" @open="emit('proposal', $event)">
          <template v-if="selectedVersion && !selectedVersion.valid" #version-state>
            <div class="proposal-version-guidance" role="status">
              <strong>{{ selectedVersion.options.length ? '所选版本已不可用' : '暂无可查看的正式版本' }}</strong>
              <p v-if="selectedVersion.options.length">请在表头的「版本」筛选中选择其他版本，继续查看提议。</p>
              <template v-else-if="embedded && canEdit && !recycled">
                <p>创建或选择一个版本并发布，之后即可在这里查看该版本的提议。</p>
                <button type="button" class="prototype-button primary" :disabled="suspended" @click="emit('open-versions')">前往协作与版本管理</button>
              </template>
              <p v-else>请联系项目管理员，确认是否已有可供你查看的正式版本。版本可见后，可回到这里查看提议。</p>
            </div>
          </template>
          <template #more><ProposalFeedStatus :feed="feed"/></template></ProposalTable>

      </section>
    </div>
    <footer v-if="!embedded" class="prototype-drawer-footer"><button type="button" class="prototype-button" @click="emit('close')">关闭</button></footer>
  </component>
</template>

<style scoped>
  .project-proposals-toolbar { display: flex; gap: 8px; }
.project-proposals-toolbar h3 { margin-right: auto; white-space: nowrap; }
.project-proposals-toolbar :deep(.platform-search-select) { width: 160px; flex: 0 0 160px; }
.project-proposal-tools { display: flex; align-items: center; min-width: 0; }
.project-proposal-tools > :deep(.proposal-list-summary) { flex: 1; }
</style>

<style>
  /* Keep this parent locked when an upper shared drawer completes its cleanup. */
body:has([data-project-proposals]) { overflow: hidden; }
/* Keep the desktop table usable below 1024px; scroll the local drawer instead of squeezing it. */
html[data-platform-layout="desktop"] .platform-detail-drawer-root:has(> .platform-detail-drawer-panel > [data-project-proposals]) { overflow: auto; }
html[data-platform-layout="desktop"] .platform-detail-drawer-panel:has(> [data-project-proposals]) { max-width: calc(var(--prototype-desktop-width) - var(--mj-sidebar-width)); }
</style>
