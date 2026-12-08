<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { GitCompareArrows, Save, WandSparkles } from '@lucide/vue';
import { apiGet, apiPost } from '@/api';
import ProposalSummaryEditor from './ProposalSummaryEditor.vue';
import ProposalSummaryIssues from './ProposalSummaryIssues.vue';
import UnsavedChangesDialog from './UnsavedChangesDialog.vue';
import { proposalIssueCategories } from './proposalSummaryIssues';
import { BASE } from '../school/api';

const props = defineProps({
  projectId: { type: String, required: true },
  task: { type: Object, required: true },
  files: { type: Array, default: () => [] },
});
const emit = defineEmits([
  'task-updated', 'busy-change', 'editing-change', 'open-source', 'download-file',
  'applied', 'discard-and-close',
]);
const issueCategories = proposalIssueCategories;
const current = computed(() => props.task.result);
const revision = computed(() => Number(props.task.revision || 1));
const canEditSummary = computed(() => props.task.can_edit_summary === true && props.task.stale !== true);
const history = ref([]);
const viewedRevision = ref(revision.value);
const draft = ref(copy(current.value));
const editorDirty = ref(false);
const draftDirty = computed(() => editorDirty.value || note.value !== savedNote.value);
const editorKey = ref(0);
const editor = ref(null);
const reviewEditing = ref(false);
const saving = ref(false);
const error = ref('');
const discardConfirmation = ref(false);
const note = ref('');
const savedNote = ref('');
const editBaseRevision = ref(revision.value);
const revisionConflict = ref(false);
const loadingHistory = ref(false);
const historyReady = ref(false);
const historyStale = ref(false);
const historyStaleReason = ref('');
const taskStale = computed(() => props.task.stale === true);
const stale = computed(() => taskStale.value || historyStale.value);
const staleReason = computed(() => historyStaleReason.value || props.task.stale_reason || props.task.error || '');
const selectedIssues = ref([]);
const sourceSelection = ref({});
const previewBusy = ref(false);
const applyBusy = ref(false);
const previewToken = ref('');
const previewTargets = ref([]);
const pendingSelection = ref([]);
const previewError = ref('');
const appliedMessage = ref('');
const appliedSelections = ref(new Set());
const localSourceRevisions = ref(new Map());
const viewedResult = computed(() => history.value.find(item => Number(item.revision) === viewedRevision.value)?.result || (historyReady.value ? current.value : null));
const editing = computed(() => reviewEditing.value && canEditSummary.value && !stale.value);
const currentRevisionWritable = computed(() => historyReady.value && viewedRevision.value === revision.value
  && canEditSummary.value && !stale.value && !props.task.result_pending);
const selectionControlsDisabled = computed(() => !currentRevisionWritable.value || draftDirty.value
  || loadingHistory.value || saving.value || previewBusy.value || applyBusy.value);
const canSave = computed(() => editing.value && draftDirty.value && !saving.value && !props.task.result_pending
  && editorDirty.value && !revisionConflict.value && !editor.value?.validationError);
const historyOptions = computed(() => history.value.map(item => ({
  ...item,
  label: `第 ${item.revision} 次修订 · ${item.source === 'ai' ? 'AI 生成' : item.editor_name || '人工修改'}`,
})));
const sources = computed(() => (props.task.sources || []).map((source, index) => ({ ...source, n: index + 1 })));
const proposalById = computed(() => new Map(sources.value.map(source => [source.id, source])));
const filesById = computed(() => new Map(props.files.map(file => [file.id, file])));
const viewedGroups = computed(() => Object.entries(issueCategories).flatMap(([category]) => {
  const issues = (viewedResult.value?.issues || []).filter(issue => issue.category === category);
  return issues.length ? [{ category, issue_count: issues.length,
    source_count: new Set(issues.flatMap(issue => issue.sources)).size }] : [];
}));
const viewedDiff = computed(() => {
  const item = history.value.find(row => Number(row.revision) === viewedRevision.value);
  if (!item) return [];
  if (Number(item.revision) === 1) return [];
  const previous = history.value.find(row => Number(row.revision) === Number(item.revision) - 1);
  return previous ? diffResults(previous.result, item.result) : [];
});
watch(draftDirty, () => emit('editing-change', reviewEditing.value));
const selectedTargets = computed(() => {
  if (!currentRevisionWritable.value || draftDirty.value) return [];
  const indexesByProposal = new Map();
  for (const issueIndex of selectedIssues.value) {
    const issue = viewedResult.value?.issues?.[issueIndex];
    if (!issue || issue.category === 'irrelevant') continue;
    for (const number of issue?.sources || []) {
      if (!sourceSelection.value[`${issueIndex}:${number}`]) continue;
      const source = sources.value[number - 1];
      const sourceRevision = sourceRevisionFor(source);
      if (!source?.id || !Number.isInteger(sourceRevision) || sourceRevision < 1
          || appliedSelections.value.has(applicationKey(source.id, issueIndex))) continue;
      const indexes = indexesByProposal.get(source.id) || [];
      indexes.push(issueIndex);
      indexesByProposal.set(source.id, indexes);
    }
  }
  return [...indexesByProposal].flatMap(([proposal_id, issue_indices]) => {
    const source = proposalById.value.get(proposal_id);
    const sourceRevision = sourceRevisionFor(source);
    return source && Number.isInteger(sourceRevision) ? [{ proposal_id, issue_indices: [...new Set(issue_indices)], revision: sourceRevision }] : [];
  });
});

function copy(value) {
  return value == null ? null : JSON.parse(JSON.stringify(value));
}

const issueFields = [
  ['category', '问题分类', value => categoryLabel(value)],
  ['title', '问题标题', value => value || ''],
  ['location', '所在位置', value => value || ''],
  ['description', '问题描述', value => value || ''],
  ['recommendation', '修改建议', value => value || ''],
  ['verification', '验收方式', value => value || ''],
  ['confirmation', '待确认事项', value => value || ''],
  ['sources', '来源提议', value => value.map(sourceTitle).join('、')],
  ['files', '原型文件', value => value.map(fileName).join('、')],
];

function diffResults(before, after) {
  const changes = [];
  const summaryFields = [['overview', '总体概览'], ['suggestions', '后续建议'], ['questions', '待确认事项']];
  for (const [field, label] of summaryFields) {
    const format = value => Array.isArray(value) ? value.join('\n') : value || '';
    const previous = format(before?.[field]);
    const next = format(after?.[field]);
    if (previous !== next) changes.push({ key: field, label, before: previous, after: next });
  }

  const oldIssues = before?.issues || [];
  const newIssues = after?.issues || [];
  const unusedOld = new Set(oldIssues.map((_, index) => index));
  const pairs = newIssues.map((newIssue, newIndex) => {
    const newSources = new Set(newIssue.sources || []);
    const candidates = [...unusedOld].map(oldIndex => {
      const oldIssue = oldIssues[oldIndex];
      const overlap = (oldIssue.sources || []).filter(source => newSources.has(source)).length;
      const sameTitle = oldIssue.title.trim() === newIssue.title.trim() ? 1 : 0;
      return { oldIndex, overlap, sameTitle };
    }).sort((a, b) => b.overlap - a.overlap || b.sameTitle - a.sameTitle);
    const match = candidates[0];
    if (!match || (!match.overlap && !match.sameTitle)) return { before: null, after: newIssue, key: `added:${newIndex}` };
    unusedOld.delete(match.oldIndex);
    return { before: oldIssues[match.oldIndex], after: newIssue, key: `matched:${match.oldIndex}:${newIndex}` };
  });
  for (const oldIndex of unusedOld) pairs.push({ before: oldIssues[oldIndex], after: null, key: `removed:${oldIndex}` });

  for (const pair of pairs) {
    const name = pair.after?.title || pair.before?.title || '新增问题';
    for (const [field, label, format] of issueFields) {
      if (field === 'files' && stale.value) continue;
      const previous = pair.before ? format(pair.before[field] || (field === 'sources' || field === 'files' ? [] : '')) : '';
      const next = pair.after ? format(pair.after[field] || (field === 'sources' || field === 'files' ? [] : '')) : '';
      if (previous !== next) changes.push({ key: `${pair.key}:${field}`, label: `${name} · ${label}`, before: previous, after: next });
    }
  }
  return changes;
}

function applicationKey(proposalId, issueIndex) {
  return `${revision.value}:${proposalId}:${issueIndex}`;
}

function initDraft(value = current.value) {
  draft.value = copy(value);
  editorDirty.value = false;
  editorKey.value += 1;
  note.value = '';
  savedNote.value = '';
  editBaseRevision.value = revision.value;
  revisionConflict.value = false;
  selectedIssues.value = [];
  sourceSelection.value = {};
  (draft.value?.issues || []).forEach((issue, index) => issue.sources.forEach(number => {
    sourceSelection.value[`${index}:${number}`] = true;
  }));
  previewToken.value = '';
  previewTargets.value = [];
  pendingSelection.value = [];
  previewError.value = '';
  localSourceRevisions.value = new Map();
}

function initializeSelection(value) {
  selectedIssues.value = [];
  sourceSelection.value = {};
  (value?.issues || []).forEach((issue, index) => issue.sources.forEach(number => {
    const source = sources.value[number - 1];
    const sourceRevision = sourceRevisionFor(source);
    sourceSelection.value[`${index}:${number}`] = !!source?.id && Number.isInteger(sourceRevision) && sourceRevision > 0;
  }));
  initializeAppliedSelections();
}

function initializeAppliedSelections() {
  const appliedRows = new Set();
  for (const [proposalId, indexes] of Object.entries(props.task.applied_targets || {})) {
    if (!Array.isArray(indexes)) continue;
    for (const issueIndex of indexes) {
      if (Number.isInteger(issueIndex) && issueIndex >= 0) {
        appliedRows.add(applicationKey(proposalId, issueIndex));
      }
    }
  }
  appliedSelections.value = appliedRows;
}

let historyRequestId = 0;
async function loadHistory() {
  if (draftDirty.value) return;
  const requestId = ++historyRequestId;
  const requestTaskKey = `${props.projectId}:${props.task.id}`;
  loadingHistory.value = true;
  error.value = '';
  try {
    const data = await apiGet(endpoint() + 'revisions/');
    if (requestId !== historyRequestId || requestTaskKey !== `${props.projectId}:${props.task.id}` || draftDirty.value) return;
    history.value = Array.isArray(data.results) ? data.results : [];
    historyStale.value = data.stale === true;
    historyStaleReason.value = data.stale_reason || '';
    viewedRevision.value = Number(data.revision || revision.value);
    const active = history.value.find(item => Number(item.revision) === Number(data.revision));
    initDraft(active?.result || current.value);
    initializeSelection(active?.result || current.value);
    historyReady.value = true;
  } catch (reason) {
    if (requestId !== historyRequestId || draftDirty.value) return;
    history.value = [];
    historyReady.value = false;
    historyStale.value = true;
    reviewEditing.value = false;
    editorDirty.value = false;
    emit('editing-change', false);
    error.value = reason.message || '无法读取总结修订历史。';
  } finally {
    if (requestId === historyRequestId) loadingHistory.value = false;
  }
}

// Polling replaces the task object even when every field below is unchanged.
watch([() => props.projectId, () => props.task.id, revision, taskStale, canEditSummary],
  ([projectId, taskId, nextRevision, isStale, canEdit], [oldProjectId, oldTaskId, oldRevision, wasStale, couldEdit]) => {
    const taskChanged = projectId !== oldProjectId || taskId !== oldTaskId;
    const revisionChanged = nextRevision !== oldRevision;
    const staleChanged = isStale !== wasStale;
    const permissionLost = couldEdit && !canEdit;
    const refreshHistory = taskChanged || revisionChanged || staleChanged;
    if (!refreshHistory && !permissionLost) return;

    if (!taskChanged && !staleChanged && !permissionLost && draftDirty.value && reviewEditing.value) {
      historyRequestId += 1;
      loadingHistory.value = false;
      const preserved = editor.value?.snapshot();
      if (preserved) draft.value = preserved;
      revisionConflict.value = true;
      error.value = '总结已在其他操作中更新。当前编辑内容已保留，放弃本次编辑后可刷新查看最新修订。';
      return;
    }

    reviewEditing.value = false;
    emit('editing-change', false);
    if (!refreshHistory) {
      initDraft(viewedResult.value);
      return;
    }

    history.value = [];
    historyReady.value = false;
    historyStale.value = false;
    historyStaleReason.value = '';
    viewedRevision.value = nextRevision;
    initDraft();
    appliedSelections.value = new Set();
    void loadHistory();
  }, { immediate: true });

watch(() => props.task.applied_targets, initializeAppliedSelections, { deep: true });

onBeforeUnmount(() => { historyRequestId += 1; });

function endpoint() {
  return BASE + `projects/${encodeURIComponent(props.projectId)}/proposal-ai-summaries/${encodeURIComponent(props.task.id)}/`;
}

function startEditing() {
  if (!canEditSummary.value || viewedRevision.value !== revision.value || stale.value) return;
  draft.value = copy(viewedResult.value);
  editorDirty.value = false;
  editorKey.value += 1;
  note.value = '';
  savedNote.value = '';
  previewToken.value = '';
  previewTargets.value = [];
  previewError.value = '';
  reviewEditing.value = true;
  emit('editing-change', true);
}

function stopEditing(discard = false) {
  if (saving.value || previewBusy.value || applyBusy.value) return;
  if (discard) {
    draft.value = copy(viewedResult.value);
    editorKey.value += 1;
    editor.value?.reset();
    editorDirty.value = false;
    note.value = '';
    savedNote.value = '';
    previewToken.value = '';
    previewTargets.value = [];
    previewError.value = '';
  }
  reviewEditing.value = false;
  emit('editing-change', false);
}

function onDirty(value) {
  editorDirty.value = !!value;
  if (editorDirty.value) {
    previewToken.value = '';
    previewTargets.value = [];
    previewError.value = '';
  }
  emit('editing-change', reviewEditing.value);
}

function requestClose() {
  if (saving.value || previewBusy.value || applyBusy.value) return false;
  if (draftDirty.value) {
    discardConfirmation.value = true;
    return false;
  }
  return true;
}

async function save() {
  if (!canSave.value) return;
  const result = editor.value?.snapshot();
  if (!result) return;
  saving.value = true;
  emit('busy-change', true);
  error.value = '';
  try {
    const response = await apiPost(endpoint() + 'revisions/', {
      revision: editBaseRevision.value, result, note: note.value,
    });
    editor.value?.markSaved();
    editorDirty.value = false;
    savedNote.value = note.value;
    emit('editing-change', reviewEditing.value);
    emit('task-updated', response);
  } catch (reason) {
    error.value = reason.status === 409
      ? '总结已被更新，请刷新修订历史后再编辑。当前修改仍保留。'
      : reason.message || '保存修订失败，请重试。';
  } finally {
    saving.value = false;
    emit('busy-change', false);
  }
}

async function previewApply() {
  if (!selectedTargets.value.length || draftDirty.value || !currentRevisionWritable.value) return;
  const selection = selectedTargets.value.map(target => ({ ...target, issue_indices: [...target.issue_indices] }));
  previewBusy.value = true;
  emit('busy-change', true);
  previewError.value = '';
  appliedMessage.value = '';
  try {
    const response = await apiPost(endpoint() + 'apply/preview/', {
      result_revision: revision.value, targets: selection,
    });
    previewToken.value = response.preview_token;
    previewTargets.value = response.targets || [];
    pendingSelection.value = selection;
  } catch (reason) {
    previewError.value = reason.status === 409
      ? '所选提议已更新或总结修订已变化，请刷新后重新选择。'
      : reason.message || '无法生成执行稿预览。';
    previewToken.value = '';
    previewTargets.value = [];
    pendingSelection.value = [];
  } finally {
    previewBusy.value = false;
    emit('busy-change', false);
  }
}

async function confirmApply() {
  if (!previewToken.value || !previewTargets.value.length) return;
  applyBusy.value = true;
  emit('busy-change', true);
  previewError.value = '';
  try {
    const response = await apiPost(endpoint() + 'apply/', { preview_token: previewToken.value });
    const appliedRows = new Set(appliedSelections.value);
    const nextSourceRevisions = new Map(localSourceRevisions.value);
    for (const receipt of response.applied || []) {
      if (receipt.proposal_id && Number.isInteger(Number(receipt.revision))) {
        nextSourceRevisions.set(receipt.proposal_id, Number(receipt.revision));
      }
    }
    localSourceRevisions.value = nextSourceRevisions;
    for (const target of pendingSelection.value) {
      for (const issueIndex of target.issue_indices) appliedRows.add(applicationKey(target.proposal_id, issueIndex));
    }
    appliedSelections.value = appliedRows;
    selectedIssues.value = [];
    appliedMessage.value = '所选修改已追加到对应执行稿修订，提议状态和历史内容均已保留。';
    previewToken.value = '';
    pendingSelection.value = [];
    emit('applied', response);
  } catch (reason) {
    previewError.value = reason.status === 409
      ? errorCode(reason) === 'recommendation_already_applied' ? '部分所选修改已应用。请重新读取总结后核对当前执行稿。'
        : '预览后提议正文已变化，请重新生成预览。'
      : reason.message || '应用修改失败，请重试。';
    if (!isRetryableApplyError(reason)) {
      previewToken.value = '';
      pendingSelection.value = [];
    } else {
      previewError.value += ' 预览仍有效，可以使用同一预览重试，避免重复创建。';
    }
  } finally {
    applyBusy.value = false;
    emit('busy-change', false);
  }
}

function sourcesFor(number) {
  return sources.value.find(source => source.n === number);
}

function fileName(id) {
  return filesById.value.get(id)?.label || filesById.value.get(id)?.path || id;
}

function sourceTitle(number) {
  const source = sourcesFor(number);
  return source?.title || `提议 ${number}`;
}

function sourceSelectionLabel(index, number) {
  const source = sourcesFor(number);
  const sourceRevision = sourceRevisionFor(source);
  return `${sourceTitle(number)} · 修订 ${sourceRevision || '—'}`;
}

function sourceRevisionFor(source) {
  const raw = source?.id ? localSourceRevisions.value.get(source.id) ?? source.revision : null;
  return Number.isInteger(Number(raw)) ? Number(raw) : NaN;
}

function categoryLabel(value) {
  return issueCategories[value] || value;
}

function sourceCanBeSelected(index, number) {
  const source = sourcesFor(number);
  const sourceRevision = sourceRevisionFor(source);
  return !selectionControlsDisabled.value && selectedIssues.value.includes(index)
    && source?.id && Number.isInteger(sourceRevision) && sourceRevision > 0
    && !appliedSelections.value.has(applicationKey(source.id, index));
}

function issueCanBeSelected(issue) {
  return !selectionControlsDisabled.value && issue.category !== 'irrelevant'
    && issue.sources.some(number => {
      const source = sourcesFor(number);
      return source?.id && Number.isInteger(sourceRevisionFor(source)) && sourceRevisionFor(source) > 0
        && !appliedSelections.value.has(applicationKey(source.id, viewedResult.value.issues.indexOf(issue)));
    });
}

function selectionChanged() {
  previewToken.value = '';
  previewTargets.value = [];
  previewError.value = '';
  appliedMessage.value = '';
}

function selectHistory(event) {
  if (draftDirty.value || saving.value || previewBusy.value || applyBusy.value) return;
  const selectedRevision = Number(event.target.value);
  const entry = history.value.find(row => Number(row.revision) === selectedRevision);
  if (!entry) return;
  viewedRevision.value = selectedRevision;
  reviewEditing.value = false;
  emit('editing-change', false);
  initDraft(entry.result);
  initializeSelection(entry.result);
  if (selectedRevision === revision.value) initializeAppliedSelections();
  else appliedSelections.value = new Set();
}

function errorCode(reason) {
  return reason.businessCode || reason.data?.code || reason.code || '';
}

function isRetryableApplyError(reason) {
  const status = Number(reason.code || reason.status || 0);
  return status === 0 || status >= 500 || status === 408 || status === 429;
}

defineExpose({ requestClose, dirty: draftDirty });
</script>

<template>
  <section class="summary-review" aria-label="修订与应用">
    <header class="summary-review-header">
      <div><h3>修订与应用</h3><p>AI 结果仅为建议。可先编辑分类及问题，再选择要写入执行稿的提议。</p></div>
      <label class="summary-review-history">修订历史
        <select :value="viewedRevision" :disabled="loadingHistory || saving || previewBusy || applyBusy || draftDirty" @change="selectHistory">
          <option v-for="item in historyOptions" :key="item.revision" :value="item.revision">{{ item.label }}</option>
        </select>
      </label>
      <button type="button" class="prototype-button summary-review-refresh" :disabled="loadingHistory || saving || previewBusy || applyBusy || draftDirty || !!previewToken" @click="loadHistory">
        {{ loadingHistory ? '正在刷新…' : '刷新历史' }}
      </button>
    </header>

    <p v-if="error" class="summary-review-error" role="alert">{{ error }}</p>
    <p v-if="loadingHistory" class="summary-review-status" role="status">正在读取修订历史…</p>
    <p v-if="historyReady && stale" class="summary-review-warning" role="note">
      {{ staleReason || '来源提议已变化，此总结仅供历史查看，不能继续修订或应用。' }}
    </p>
    <template v-if="historyReady">
      <section class="summary-review-selection" aria-label="选择执行稿写入内容">
        <header><strong>选择问题</strong><span>{{ selectedTargets.length }} 条提议将追加执行稿修订</span></header>
        <p v-if="viewedRevision !== revision" class="summary-review-status">历史修订仅供对照查看，请切回最新修订后选择写入内容。</p>
        <p v-else-if="!canEditSummary" class="summary-review-status">当前身份只能查看修订记录。</p>
        <fieldset v-for="(issue, index) in viewedResult?.issues || []" :key="index" :disabled="selectionControlsDisabled">
          <legend>
            <label><input v-model="selectedIssues" type="checkbox" :value="index" :disabled="!issueCanBeSelected(issue)" @change="selectionChanged"> {{ categoryLabel(issue.category) }} · {{ issue.title }}</label>
          </legend>
          <label v-for="number in issue.sources" :key="number" class="summary-review-source">
            <input v-model="sourceSelection[`${index}:${number}`]" type="checkbox" :disabled="!sourceCanBeSelected(index, number)" @change="selectionChanged">
            {{ sourceSelectionLabel(index, number) }}
          </label>
          <p v-if="issue.category === 'irrelevant'" class="summary-review-hint">无用提议只保留归类原因与处理建议，不写入执行稿。</p>
        </fieldset>
        <p v-if="!viewedResult?.issues?.length" class="summary-review-status">当前修订没有可选择的问题。</p>
        <p v-if="currentRevisionWritable && draftDirty" class="summary-review-status">请先保存人工修订，再预览执行稿变更。</p>
      </section>

      <details class="summary-review-editor" :open="draftDirty">
        <summary>{{ draftDirty ? '正在编辑当前修订' : '查看当前修订' }}</summary>
        <div>
        <button v-if="viewedRevision === revision && canEditSummary && !reviewEditing && !stale"
          type="button" class="prototype-button" @click="startEditing">编辑分类与问题</button>
        </div>
        <div v-if="editing">
          <ProposalSummaryEditor ref="editor" :key="editorKey" :model-value="draft" :sources="sources" :files="files"
            @update:model-value="draft = $event"
            @dirty-change="onDirty" @open-source="emit('open-source', $event)" @download-file="emit('download-file', $event)"/>
          <p v-if="editor?.validationError" class="summary-review-error" role="status">{{ editor.validationError }}</p>
          <label class="summary-review-note">修改说明<input v-model="note" maxlength="1000" placeholder="内容修订保存时一并记录修改说明"/><span>修改说明会随内容修订保存，单独修改说明不会新建修订。</span></label>
          <div class="summary-review-actions">
            <button type="button" class="prototype-button primary" :disabled="!canSave" @click="save"><Save :size="15"/>保存人工修订</button>
            <button type="button" class="prototype-button" :disabled="saving" @click="stopEditing(true)">放弃修改</button>
          </div>
        </div>
        <div v-if="!editing">
          <ProposalSummaryIssues :issues="viewedResult?.issues || []" :groups="viewedGroups" :sources="sources"
            :files="stale ? [] : files" @open-source="emit('open-source', $event)" @download-file="emit('download-file', $event)"/>
          <section v-if="viewedRevision > 1" class="summary-review-original">
            <strong>修改前后对照 · 第 {{ viewedRevision }} 次修订</strong>
            <p v-if="history.find(row => Number(row.revision) === viewedRevision)?.note" class="summary-review-note-text">
              修改说明：{{ history.find(row => Number(row.revision) === viewedRevision)?.note }}
            </p>
            <div v-for="(change, index) in viewedDiff" :key="change.key + index" class="summary-review-diff">
              <span>{{ change.label }}</span>
              <div><del>{{ change.before || '（空）' }}</del><ins>{{ change.after || '（空）' }}</ins></div>
            </div>
            <p v-if="!viewedDiff.length" class="summary-review-status">本次修订内容与上一条一致。</p>
          </section>
          <p v-else class="summary-review-status">第 1 次修订为 AI 初始总结。</p>
        </div>
      </details>

      <section v-if="currentRevisionWritable" class="summary-review-apply">
        <header><h4>将问题写入当前执行稿</h4><span v-if="previewTargets.length">已生成修改前后预览</span></header>
        <p>确认后会按所选来源提议追加执行稿修订，保留此前内容和附件历史。无用提议不会写入，提议处理状态不会改变。</p>
        <p v-if="previewError" class="summary-review-error" role="alert">{{ previewError }}</p>
        <div class="summary-review-actions">
          <button type="button" class="prototype-button" :disabled="!selectedTargets.length || draftDirty || loadingHistory || saving || previewBusy || applyBusy" @click="previewApply"><GitCompareArrows :size="15"/>预览修改</button>
          <button type="button" class="prototype-button primary" :disabled="!previewToken || previewBusy || applyBusy" @click="confirmApply"><WandSparkles :size="15"/>确认并保存执行稿</button>
        </div>
        <article v-for="target in previewTargets" :key="target.proposal_id" class="summary-review-target">
          <h5>{{ target.title }} · 执行稿修订 {{ target.revision }}</h5>
          <div class="summary-review-diff">
            <span>原执行稿</span>
            <div><p>{{ target.before.requirements }}</p><p v-for="item in target.before.suggestions" :key="item">建议：{{ item }}</p><p v-for="item in target.before.questions" :key="item">待确认：{{ item }}</p></div>
          </div>
          <div class="summary-review-diff">
            <span>新执行稿</span>
            <div><p>{{ target.after.requirements }}</p><p v-for="item in target.after.suggestions" :key="item">建议：{{ item }}</p><p v-for="item in target.after.questions" :key="item">待确认：{{ item }}</p></div>
          </div>
        </article>
        <p v-if="appliedMessage" class="summary-review-status" role="status">{{ appliedMessage }}</p>
      </section>
    </template>
    <p v-else-if="!loadingHistory" class="summary-review-status" role="status">修订历史暂不可用。可以刷新重试，刷新成功后才能继续修订或应用。</p>
    <UnsavedChangesDialog :open="discardConfirmation" title="是否放弃总结修改"
      message="当前分类、问题或修改说明尚未保存，关闭后将放弃本次编辑。"
      cancel-text="继续编辑" confirm-text="确认放弃"
      @cancel="discardConfirmation = false"
      @confirm="emit('discard-and-close')"/>
  </section>
</template>

<style scoped>
.summary-review { display: grid; gap: 12px; min-width: 0; padding-top: 12px; border-top: 1px solid var(--mj-border); }
.summary-review-header, .summary-review-selection > header, .summary-review-apply > header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; }
.summary-review-header h3, .summary-review-apply h4, .summary-review-target h5 { margin: 0; font-size: 14px; font-weight: 600; }
.summary-review-header p, .summary-review-apply > p { margin: 3px 0 0; color: var(--mj-muted); font-size: 12px; }
.summary-review-history, .summary-review-note { display: grid; gap: 4px; font-size: 12px; color: var(--mj-muted); }
.summary-review-note > span { font-size: 12px; }
.summary-review-history select, .summary-review-note input { max-width: 100%; min-width: 220px; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); padding: 6px 8px; background: var(--mj-surface); color: var(--mj-text); }
.summary-review-selection, .summary-review-apply { display: grid; gap: 8px; }
.summary-review-selection > header > span, .summary-review-apply header > span { color: var(--mj-muted); font-size: 12px; }
.summary-review-selection fieldset { display: grid; gap: 6px; min-width: 0; padding: 8px 10px; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); }
.summary-review-selection fieldset:disabled { opacity: .8; }
.summary-review-selection legend, .summary-review-source { font-size: 13px; color: var(--mj-body); }
.summary-review-selection input { accent-color: var(--mj-primary); }
.summary-review-source { display: flex; gap: 7px; padding-inline-start: 17px; }
.summary-review-editor, .summary-review-apply { min-width: 0; padding: 10px; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); }
.summary-review-editor > summary { cursor: pointer; font-size: 13px; font-weight: 600; }
.summary-review-editor > div, .summary-review-apply > div { display: grid; gap: 10px; margin-top: 10px; }
.summary-review-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.summary-review-actions :deep(button) { display: inline-flex; align-items: center; gap: 6px; }
.summary-review-note input { width: min(100%, 560px); }
.summary-review-error { margin: 0; color: var(--mj-danger); font-size: 13px; }
.summary-review-warning { margin: 0; padding: 8px 10px; border-radius: var(--mj-control-radius); color: var(--mj-warning, #92400e); background: var(--mj-warning-soft, #fffbeb); font-size: 13px; }
.summary-review-hint, .summary-review-note-text { margin: 0; color: var(--mj-muted); font-size: 12px; }
.summary-review-status { margin: 0; color: var(--mj-muted); font-size: 13px; }
.summary-review-original { display: grid; gap: 8px; padding-top: 8px; }
.summary-review-diff { display: grid; grid-template-columns: 94px minmax(0, 1fr); gap: 10px; }
.summary-review-diff > span { color: var(--mj-muted); font-size: 12px; }
.summary-review-diff > div { display: grid; gap: 6px; min-width: 0; }
.summary-review-diff :is(del, ins, p) { margin: 0; padding: 6px 8px; border-radius: 6px; overflow-wrap: anywhere; white-space: pre-wrap; }
.summary-review-diff del { color: #991b1b; background: #fef2f2; text-decoration: line-through; }
.summary-review-diff ins { color: #166534; background: #f0fdf4; text-decoration: none; }
.summary-review-diff p { color: var(--mj-body); background: var(--mj-surface-soft); }
.summary-review-target { display: grid; gap: 8px; padding-top: 8px; border-top: 1px solid var(--mj-border); }
@media (max-width: 700px) { .summary-review-diff { grid-template-columns: 1fr; gap: 4px; } }
</style>
