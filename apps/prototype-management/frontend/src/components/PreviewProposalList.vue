<script setup>
import { computed, nextTick, onBeforeUnmount, ref, toRefs, watch } from 'vue';
import { RotateCcw } from '@lucide/vue';
import PreviewFilterSelect from '../school/DesktopFilterSelect.vue';
import { useProposalFeed } from '../ui/proposal-feed.js';
import ProposalTypeBadge from './ProposalTypeBadge.vue';
import ProposalFeedStatus from './ProposalFeedStatus.vue';
import { proposalMarkerAuthor } from '../ui/preview-marker-authors.js';
import { proposalTypeOptions } from '../ui/proposal-types.js';
const props = defineProps({
  context: { type: Object, required: true }, read: { type: Function, required: true }, accept: Function,
  internalViewer: Boolean, canManage: Boolean, locate: Function, identityKey: String,
  author: { type: String, default: '' }, authors: { type: Array, default: () => [] }, authorsLoading: Boolean,
  active: { type: Boolean, default: true }, visible: { type: Boolean, default: true }, disabled: Boolean, hoverBlocked: Boolean,
  process: Function, processDisabled: Boolean, processingId: String,
});
const emit = defineEmits(['open','refresh-markers','select-author','clear-location']);
const accepting = ref(''), actionErrors = ref({});
const selectedAuthor = computed(() => props.authors.find(person => person.value === props.author));
const root = ref(null), scroll = ref(null);
const status = ref(''), proposalType = ref('');
const contextKey = computed(() => JSON.stringify([props.identityKey, props.context.projectId, props.context.versionId, props.context.recycled]));
const listKey = computed(() => JSON.stringify([contextKey.value, props.author, status.value, proposalType.value]));
watch(contextKey, () => { status.value = ''; proposalType.value = ''; }, { flush: 'sync' });
const locatingId = ref(''), locatedId = ref(''), messageId = ref(''), message = ref('');
const hoverDelay = 250;
let hoverTimer, locationJob;
const canLocate = () => !!props.locate && props.active && props.visible && !props.disabled && !accepting.value;
function cancelHover() {
  clearTimeout(hoverTimer);
  if (locationJob) cancelLocation();
}
function cancelLocation() {
  clearTimeout(hoverTimer);
  locationJob?.controller.abort();
  locationJob = null;
  locatingId.value = '';
}
function scheduleHover(row, event) {
  if (event.pointerType !== 'mouse' || props.hoverBlocked || !canLocate()) return;
  if (row.versionPreviewAvailable === false) return;
  const hasAnchorField = Object.hasOwn(row, 'previewAnchor') || Object.hasOwn(row, 'preview_anchor');
  if (hasAnchorField ? !(row.previewAnchor ?? row.preview_anchor) : row.proposalType !== 'annotation') return;
  const target = event.currentTarget;
  clearTimeout(hoverTimer);
  hoverTimer = setTimeout(() => {
    if (target.isConnected && target.matches(':hover')) void locateRow(row);
  }, hoverDelay);
}
async function locateRow(row) {
  if (!canLocate() || props.hoverBlocked) return;
  clearTimeout(hoverTimer);
  if (locationJob?.id === row.id) return;
  cancelLocation();
  const job = { id: row.id, controller: new AbortController() };
  locationJob = job;
  locatedId.value = ''; locatingId.value = row.id; messageId.value = row.id; message.value = '';
  try {
    const result = await props.locate(row, job.controller.signal, { hover: true });
    if (result && locationJob === job) locatedId.value = row.id;
  } catch (reason) {
    if (!job.controller.signal.aborted && locationJob === job) message.value = reason.message || '定位失败，请重新悬停或点击卡片查看详情。';
  } finally { if (locationJob === job) { locatingId.value = ''; locationJob = null; } }
}
async function refresh(first = false) { emit('clear-location');cancelLocation(); locatedId.value = ''; message.value = ''; await feed.reload({ preserve: !first }); if (!feed.error && !feed.moreError) actionErrors.value = {}; }
const feed = useProposalFeed({
  key: () => props.context.versionId ? listKey.value : '',
  root: () => scroll.value, active: () => props.active && !props.disabled,
  read: (page, signal) => {
    if (!props.context.versionId) throw new Error('未能确认当前预览版本，请重新打开预览。');
    if (props.author && !props.author.startsWith('person:')) throw new Error('无法确认该提议人，请清空筛选后重试。');
    return props.read({ project: props.context.projectId, project_type: props.context.projectType,
      version: props.context.versionId, creator: props.author ? props.author.slice(7) : undefined,
      status: status.value || undefined, proposal_type: proposalType.value || undefined,
      project_scope: props.context.recycled ? 'deleted' : undefined, page }, signal);
  },
});
const { items: rows, total, loading, error } = toRefs(feed);
const states = { pending: '待受理', returned: '已退回', processing: '处理中', review: '完成待确认', completed: '已完成' };
const statusOptions = [{ value: 'all', label: '全部状态' }, ...Object.entries(states).map(([value, label]) => ({ value, label }))];
const time = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false, month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit' }) : '—';
function permits(row, action) {
  if (props.context.recycled || props.process) return false;
  if (action !== 'execution') return row.allowedActions?.includes(action);
  if (!props.internalViewer) return false;
  if (typeof row.canEditExecution === 'boolean') return row.canEditExecution;
  // Older list responses omit this capability. Offer an entry only to internal
  // managers/handlers; the existing detail request verifies the live permission.
  return props.canManage || row.allowedActions?.some(value => ['accept', 'assign', 'complete', 'return'].includes(value));
}
function opened(row, event, action = '') { if (!props.disabled && !accepting.value) { cancelLocation(); emit('clear-location'); emit('open', row.id, event.currentTarget, action); } }
async function accepted(row, event) {
  if (props.disabled || accepting.value || !props.accept || !permits(row, 'accept') || actionErrors.value[row.id]) return;
  const token = listKey.value, trigger = event.currentTarget;
  cancelLocation(); emit('clear-location'); accepting.value = row.id;
  try {
    const saved = await props.accept(row);
    if (saved && token === listKey.value) {
      if (feed.moreError) actionErrors.value[row.id] = '提议已受理，列表刷新失败，请重新加载核对。';
      accepting.value = '';
      await nextTick();
      if (!trigger.isConnected || trigger.disabled) await focusRow(row.id);
    }
  } catch (reason) {
    if (token === listKey.value) {
      const status = Number(reason.status || reason.code);
      actionErrors.value[row.id] = status === 409 ? '提议已变化，请重新加载核对后再操作。' : status >= 400 && status < 500 ? reason.message : '操作结果待核对，请重新加载核对处理记录，勿重复提交。';
    }
  } finally { if (token === listKey.value) accepting.value = ''; }
}
async function focusRow(id, action = 'detail') { await nextTick(); const card = root.value?.querySelector(`[data-preview-proposal-id="${CSS.escape(id)}"]`); (card?.querySelector(`[data-proposal-action="${action}"]:not(:disabled)`) || card?.querySelector('[data-proposal-action="detail"]:not(:disabled)') || scroll.value)?.focus({ preventScroll: true }); }
watch(listKey, () => { emit('clear-location');cancelLocation(); locatedId.value = ''; message.value = ''; accepting.value = ''; actionErrors.value = {}; }, { flush: 'sync' });
watch(canLocate, value => { if (!value) cancelLocation(); }, { flush: 'sync' });
watch(() => props.hoverBlocked, value => { if (value) cancelHover(); }, { flush: 'sync' });
onBeforeUnmount(cancelLocation);
defineExpose({ refresh, focusRow, cancelLocation });
</script>
<template>
  <section ref="root" class="preview-proposals" :class="{ 'preview-proposals-edit': process }" aria-label="预览提议列表" :inert="disabled || undefined">
    <header class="preview-proposals-heading">
      <div class="preview-proposals-heading-row">
        <h3 v-if="!process">提议列表 <span>{{ total }}</span></h3>
        <span v-else class="preview-proposals-count">{{ total }} 条提议</span>
        <div class="preview-proposals-heading-actions">
          <slot name="heading-actions"/>
          <div v-if="authors.length || author" class="preview-proposals-author">
            <span v-if="selectedAuthor" class="preview-proposals-author-dot" :style="{backgroundColor:selectedAuthor.color}" aria-hidden="true"/>
            <PreviewFilterSelect :model-value="author" :options="authors" placeholder="全部提议人" search-placeholder="搜索标注提议人" aria-label="标注提议人" :disabled="disabled || authorsLoading" :menu-z-index="180" @update:model-value="emit('select-author',$event)"/>
          </div>
          <button type="button" class="preview-list-button" aria-label="刷新预览提议列表" :disabled="loading || disabled" @click="refresh();emit('refresh-markers')"><RotateCcw :size="16" aria-hidden="true"/></button>
        </div>
      </div>
      <div class="preview-proposals-filters" role="group" aria-label="提议筛选">
        <PreviewFilterSelect :model-value="status" :options="statusOptions" placeholder="全部状态" search-placeholder="搜索提议状态" aria-label="提议状态" :disabled="disabled" :menu-z-index="180" @update:model-value="status = $event === 'all' ? '' : $event"/>
        <PreviewFilterSelect :model-value="proposalType" :options="proposalTypeOptions" placeholder="全部类型" search-placeholder="搜索提议类型" aria-label="提议类型" :disabled="disabled" :menu-z-index="180" @update:model-value="proposalType = $event === 'all' ? '' : $event"/>
      </div>
    </header>
    <div ref="scroll" class="preview-proposals-scroll" :aria-busy="loading || feed.loadingMore" tabindex="0" role="region" aria-label="当前版本的提议，可上下滚动">
      <p v-if="!context.versionId" class="preview-proposals-empty" role="status">未能确认当前预览版本，请重新打开预览。</p>
      <p v-else-if="loading && !rows.length" class="preview-proposals-empty" role="status">正在加载提议…</p>
      <div v-else-if="error" class="preview-proposals-empty" role="alert"><p>{{ error }}</p><button type="button" class="preview-list-link" @click="feed.retry()">重试</button></div>
      <p v-else-if="!rows.length" class="preview-proposals-empty" role="status">{{ status || proposalType ? '当前版本暂无符合筛选条件的提议' : author ? '该提议人在当前版本暂无提议' : '当前版本暂无提议' }}</p>
      <ul v-else class="preview-proposals-items">
        <li v-for="row in rows" :key="row.id" :data-preview-proposal-id="row.id" :class="{'is-located':locatedId===row.id}">
          <button type="button" class="preview-proposal-body" data-proposal-action="detail" :aria-label="`打开提议详情：${row.title}`" :aria-busy="locatingId===row.id" :disabled="disabled || !!accepting" @pointerenter="scheduleHover(row,$event)" @pointerleave="cancelHover" @pointercancel="cancelHover" @click="opened(row,$event)">
            <span class="preview-proposal-title" :title="row.title"><strong>{{ row.title }}</strong></span>
            <span class="preview-proposal-labels"><ProposalTypeBadge :type="row.proposalType"/><span class="preview-proposal-stage" :class="row.status">{{ states[row.status] || row.status }}</span></span>
            <span class="preview-proposal-meta" :title="`发起人：${row.creatorName} · ${time(row.createdAt)}`"><span class="preview-proposal-author-dot" :style="{backgroundColor:proposalMarkerAuthor(row).color}" aria-hidden="true"/>发起人：{{ row.creatorName }} · {{ time(row.createdAt) }}</span>
            <span class="preview-proposal-meta" :title="row.assigneeName">负责人：{{ row.assigneeName || '未分配' }}</span>
            <span class="preview-proposal-location" role="status">{{ locatingId===row.id ? '正在定位…' : messageId===row.id ? message : '' }}</span>
          </button>
          <div v-if="process || permits(row,'accept') || permits(row,'execution') || permits(row,'return')" class="preview-proposal-actions" role="group" :aria-label="`操作提议：${row.title}`" @pointerenter="cancelHover">
            <button v-if="process" type="button" class="preview-list-link preview-proposal-action preview-proposal-ai"
              data-proposal-action="ai-process" :aria-label="`AI 处理：${row.title}`" :aria-busy="processingId === row.id"
              :disabled="disabled || processDisabled || loading" @click.stop="process(row, $event.currentTarget)">
              {{ processingId === row.id ? '提交中…' : 'AI 处理' }}
            </button>
            <button v-if="permits(row,'accept')" type="button" class="preview-list-link preview-proposal-action" data-proposal-action="accept" :aria-label="`通过提议：${row.title}`" :aria-busy="accepting===row.id" :disabled="disabled || !!accepting || !!actionErrors[row.id]" @click.stop="accepted(row,$event)">{{ accepting===row.id ? '处理中' : '通过' }}</button>
            <button v-if="permits(row,'execution')" type="button" class="preview-list-link preview-proposal-action" data-proposal-action="execution" :aria-label="`修改提议：${row.title}`" :disabled="disabled || !!accepting || !!actionErrors[row.id]" @click.stop="opened(row,$event,'execution')">修改</button>
            <button v-if="permits(row,'return')" type="button" class="preview-list-link preview-proposal-action is-return" data-proposal-action="return" :aria-label="`驳回提议：${row.title}`" :disabled="disabled || !!accepting || !!actionErrors[row.id]" @click.stop="opened(row,$event,'return')">驳回</button>
          </div>
          <div v-if="actionErrors[row.id]" class="preview-proposal-failure" role="alert"><span>{{ actionErrors[row.id] }}</span><button type="button" class="preview-list-link" :disabled="disabled || loading" @click="refresh()">重新加载核对</button></div>
        </li>
      </ul>
      <ProposalFeedStatus :feed="feed"/>
    </div>
  </section>
</template>
<style scoped>
.preview-proposals { display:flex; flex-direction:column; height:100%; min-height:0; min-width:0; font-size:13px; color:var(--mj-body,#475569); }
.preview-proposals-heading { --preview-proposals-control-height:30px; --mj-control-height:var(--preview-proposals-control-height); --mj-field-height:var(--preview-proposals-control-height); --mj-field-padding-x:8px; flex-shrink:0; padding:12px; border-bottom:1px solid var(--mj-border,#e2e8f0); }
.preview-proposals-heading-row,.preview-proposals-heading-actions { display:flex; min-width:0; align-items:center; gap:6px; }
.preview-proposals-heading-actions { flex:1; justify-content:flex-end; }
.preview-proposals-heading-actions > button,.preview-proposals-heading-actions :slotted(button) { flex-shrink:0; }
.preview-proposals-filters { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:6px; margin-top:8px; }
.preview-proposals-filters :deep(.platform-search-select) { min-width:0; }
.preview-proposals-author { display:flex; align-items:center; gap:6px; flex:0 1 180px; min-width:80px; }
.preview-proposals-author :deep(.platform-search-select) { flex:1; min-width:0; }
.preview-proposals-author-dot { width:8px; height:8px; flex-shrink:0; border-radius:50%; }
h3 { flex-shrink:0; margin:0; white-space:nowrap; font-size:15px; color:var(--mj-text,#0f172a); } h3 span { margin-left:6px; font-size:12px; color:var(--mj-muted,#64748b); font-weight:400; }
.preview-proposals-scroll { flex:1; min-height:0; overflow:auto; } .preview-proposals-empty { padding:24px 12px; text-align:center; color:var(--mj-muted,#64748b); }
.preview-proposals-items { --proposal-card-inset:10px; --proposal-card-block-inset:8px; --proposal-card-gap:2px; --proposal-card-actions-width:44px; --proposal-card-spacing:8px; display:grid; gap:var(--proposal-card-spacing); margin:0; padding:var(--proposal-card-spacing); list-style:none; } .preview-proposals-items li { display:grid; min-width:0; grid-template-columns:minmax(0,1fr) auto; border:1px solid var(--mj-border,#e2e8f0); border-radius:var(--mj-control-radius,8px); background:var(--mj-surface,#fff); } .preview-proposals-items li:hover,.preview-proposals-items li.is-located { background:var(--mj-selected,#eff6ff); }
.preview-proposal-body { grid-area:1/1; display:block; box-sizing:border-box; width:100%; min-width:0; text-align:left; padding:var(--proposal-card-block-inset) var(--proposal-card-inset); border:0; border-radius:inherit; background:transparent; font:inherit; color:inherit; cursor:pointer; }
.preview-proposal-labels { display:flex; align-items:center; flex-wrap:wrap; gap:4px; margin-top:var(--proposal-card-gap); }
.preview-proposal-location { display:block; margin-top:var(--proposal-card-gap); font-size:12px; line-height:18px; color:var(--mj-muted,#64748b); overflow-wrap:anywhere; }
.preview-proposal-location:empty { display:none; }
.preview-proposal-actions { grid-area:1/2; display:grid; grid-template-columns:minmax(0,1fr); justify-items:end; align-self:center; width:var(--proposal-card-actions-width); gap:var(--proposal-card-gap); margin:var(--proposal-card-block-inset) var(--proposal-card-inset) var(--proposal-card-block-inset) 0; }
.preview-proposals-edit .preview-proposals-items { --proposal-card-actions-width:64px; }
.preview-proposals-count { color:var(--mj-muted,#64748b); }
.preview-proposals-items .preview-proposal-action { min-height:26px; padding:2px 4px; font-size:12px; line-height:18px; background:transparent; }
.preview-proposal-ai { color:var(--mj-primary,#2563eb); white-space:nowrap; }
.preview-proposal-action.is-return { color:var(--mj-danger,#b91c1c); }
.preview-proposal-failure { grid-column:1/-1; display:flex; flex-wrap:wrap; gap:4px; padding:0 var(--proposal-card-inset) var(--proposal-card-block-inset); font-size:12px; color:var(--mj-danger,#b91c1c); overflow-wrap:anywhere; }
.preview-proposal-title { display:block; line-height:20px; } strong { display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:2; overflow:hidden; overflow-wrap:anywhere; color:var(--mj-text,#0f172a); font-weight:600; } .preview-proposal-stage { flex-shrink:0; border-radius:4px; padding:2px 5px; font-size:11px; line-height:16px; white-space:nowrap; color:var(--mj-primary,#2563eb); background:#eff6ff; } .preview-proposal-stage.returned { color:var(--mj-danger,#b91c1c); background:var(--mj-danger-soft,#fef2f2); } .preview-proposal-stage.completed { color:#047857; background:#ecfdf5; } .preview-proposal-stage.review { color:#b45309; background:#fffbeb; }
.preview-proposal-meta { display:block; margin:var(--proposal-card-gap) 0 0; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; font-size:12px; line-height:18px; color:var(--mj-muted,#64748b); }
.preview-proposal-author-dot { display:inline-block; width:7px; height:7px; margin-right:4px; border-radius:50%; vertical-align:1px; }
.preview-list-button,.preview-list-link { display:inline-flex; align-items:center; justify-content:center; min-height:30px; border:1px solid var(--mj-border,#e2e8f0); border-radius:6px; padding:4px 7px; background:var(--mj-surface,#fff); color:inherit; font:inherit; cursor:pointer; } .preview-list-link { align-self:flex-start; border:0; color:var(--mj-primary,#2563eb); padding:0; }
button:disabled { opacity:.5; cursor:not-allowed; } button:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:-2px; }
</style>
