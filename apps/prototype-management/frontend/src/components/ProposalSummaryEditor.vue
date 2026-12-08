<script setup>
import { computed, ref, watch } from 'vue';
import { Plus, Split, Trash2 } from '@lucide/vue';
import ProposalSummaryIssues from './ProposalSummaryIssues.vue';
import { proposalIssueCategories } from './proposalSummaryIssues';

const props = defineProps({
  modelValue: { type: Object, required: true },
  sources: { type: Array, default: () => [] },
  files: { type: Array, default: () => [] },
});
const emit = defineEmits(['update:modelValue', 'open-source', 'download-file', 'dirty-change']);

function cloneResult(value) {
  return JSON.parse(JSON.stringify(value));
}

const draft = ref(cloneResult(props.modelValue));
const saved = ref(cloneResult(props.modelValue));
const selected = ref([]);
const splitSources = ref({});
const actionError = ref('');
const dirty = computed(() => JSON.stringify(draft.value) !== JSON.stringify(saved.value));
const categories = Object.entries(proposalIssueCategories).map(([value, label]) => ({ value, label }));
function versionOfSource(number) {
  const source = props.sources[number - 1];
  return source?.version_id || source?.versionId || '';
}
const groups = computed(() => Object.keys(proposalIssueCategories).flatMap(category => {
  const issues = draft.value.issues.filter(issue => issue.category === category);
  return issues.length ? [{ category, issue_count: issues.length,
    source_count: new Set(issues.flatMap(issue => issue.sources)).size }] : [];
}));
const validationError = computed(() => {
  if (!draft.value?.overview?.trim()) return '请填写总结概览。';
  if (draft.value.overview.length > 3000) return '总结概览不能超过 3,000 个字符。';
  if (draft.value.issues.length > 100) return '问题数量不能超过 100 条。';
  for (const [index, issue] of draft.value.issues.entries()) {
    const label = `第 ${index + 1} 条问题`;
    if (!issue.sources.length) return `${label}至少需要关联一条来源提议。`;
    const sourceVersions = issue.sources.map(versionOfSource);
    if (sourceVersions.some(version => !version) && issue.sources.length > 1) return `${label}缺少来源版本信息，暂不能合并保存。请刷新后重试。`;
    if (new Set(sourceVersions.filter(Boolean)).size > 1) return `${label}关联了不同版本的提议，请拆分后再保存。`;
    if (issue.title.length > 200) return `${label}的标题不能超过 200 个字符。`;
    if (!issue.title.trim()) return `${label}请填写问题标题。`;
    if (issue.location.length > 1000) return `${label}的位置不能超过 1,000 个字符。`;
    if (!issue.location.trim()) return `${label}请填写问题位置。`;
    if (issue.description.length > 1600) return `${label}的描述不能超过 1,600 个字符。`;
    if (!issue.description.trim()) return `${label}请填写问题描述。`;
    if (issue.recommendation.length > 1600) return `${label}的建议不能超过 1,600 个字符。`;
    if (!issue.recommendation.trim()) return `${label}请填写修改建议。`;
    if (issue.category !== 'irrelevant' && !issue.verification.trim()) return `${label}请填写验收方式。`;
    if (issue.verification.length > 1000) return `${label}的验收方式不能超过 1,000 个字符。`;
    if (issue.confirmation.length > 1000) return `${label}的待确认事项不能超过 1,000 个字符。`;
  }
  return '';
});

watch(dirty, value => emit('dirty-change', value));
watch(() => props.modelValue, value => {
  draft.value = cloneResult(value);
  saved.value = cloneResult(value);
  selected.value = [];
  splitSources.value = {};
  actionError.value = '';
}, { deep: true });

function updateIssue(index, key, value) {
  const issues = draft.value.issues.slice();
  issues[index] = { ...issues[index], [key]: value };
  if (key === 'category' && value === 'irrelevant') issues[index].verification = '';
  draft.value = { ...draft.value, issues };
}

function toggleSelection(index) {
  selected.value = selected.value.includes(index)
    ? selected.value.filter(value => value !== index)
    : [...selected.value, index];
  splitSources.value = {};
  if (selected.value.length === 1) splitSources.value[selected.value[0]] = [];
}

function toggleSplitSource(index, number) {
  const selectedSources = splitSources.value[index] || [];
  splitSources.value[index] = selectedSources.includes(number)
    ? selectedSources.filter(value => value !== number)
    : [...selectedSources, number];
}

function toggleIssueSource(index, number) {
  const issue = draft.value.issues[index];
  const removing = issue.sources.includes(number);
  const selectedVersions = issue.sources.filter(value => value !== number).map(versionOfSource).filter(Boolean);
  const candidateVersion = versionOfSource(number);
  if (!removing && candidateVersion && selectedVersions.some(value => value !== candidateVersion)) {
    actionError.value = '一个问题只能关联同一版本内的提议。请将不同版本的来源拆分成多个问题。';
    return;
  }
  actionError.value = '';
  const sources = issue.sources.includes(number)
    ? issue.sources.filter(value => value !== number)
    : [...issue.sources, number].sort((a, b) => a - b);
  updateIssue(index, 'sources', sources);
  splitSources.value = {};
}

function mergeSelected() {
  if (selected.value.length < 2) return;
  const indexes = [...selected.value].sort((a, b) => a - b);
  const sourceVersions = indexes.flatMap(index => draft.value.issues[index].sources.map(versionOfSource));
  const versions = new Set(sourceVersions.filter(Boolean));
  if (sourceVersions.some(version => !version) || versions.size > 1) {
    actionError.value = '不同版本的提议不能合并到同一个问题，请按版本分别合并。';
    return;
  }
  actionError.value = '';
  const first = draft.value.issues[indexes[0]];
  const merged = { ...first };
  const distinct = key => [...new Set(indexes.flatMap(index => draft.value.issues[index][key].filter(Boolean)))];
  for (const key of ['sources', 'files']) merged[key] = distinct(key);
  for (const key of ['title', 'location']) {
    merged[key] = [...new Set(indexes.map(index => draft.value.issues[index][key].trim()).filter(Boolean))].join('；');
  }
  for (const key of ['description', 'recommendation', 'verification', 'confirmation']) {
    merged[key] = [...new Set(indexes.map(index => draft.value.issues[index][key].trim()).filter(Boolean))].join('\n\n');
  }
  const issues = draft.value.issues.filter((_, index) => !indexes.includes(index));
  issues.splice(indexes[0], 0, merged);
  draft.value = { ...draft.value, issues };
  selected.value = [];
  splitSources.value = {};
}

function splitSelected() {
  if (selected.value.length !== 1) return;
  const index = selected.value[0];
  const issue = draft.value.issues[index];
  const second = splitSources.value[index] || [];
  const first = issue.sources.filter(source => !second.includes(source));
  if (!first.length || !second.length) return;
  const issues = draft.value.issues.slice();
  issues.splice(index, 1, { ...issue, sources: first }, { ...issue, sources: second });
  draft.value = { ...draft.value, issues };
  selected.value = [];
  delete splitSources.value[index];
}

function addIssue() {
  draft.value = { ...draft.value, issues: [...draft.value.issues, {
    category: 'feature_rule', title: '', location: '', description: '', recommendation: '',
    verification: '', confirmation: '', sources: [], files: [],
  }] };
}

function removeIssue(index) {
  draft.value = { ...draft.value, issues: draft.value.issues.filter((_, row) => row !== index) };
  selected.value = selected.value.filter(row => row !== index).map(row => row > index ? row - 1 : row);
  splitSources.value = {};
}

function snapshotDiff() {
  return cloneResult(draft.value);
}

function markSaved() {
  saved.value = cloneResult(draft.value);
}

function discard() {
  draft.value = cloneResult(saved.value);
  selected.value = [];
  splitSources.value = {};
  actionError.value = '';
}

defineExpose({ dirty, validationError, snapshot: snapshotDiff, markSaved, reset: discard });
</script>

<template>
  <section class="summary-editor" aria-label="编辑总结分类与问题">
    <header class="summary-editor-toolbar">
      <span>{{ selected.length }} 项已选</span>
      <button type="button" class="prototype-button" :disabled="selected.length < 2" @click="mergeSelected">合并问题</button>
      <button type="button" class="prototype-button" :disabled="selected.length !== 1" @click="splitSelected"><Split :size="15"/>按来源拆分</button>
      <button type="button" class="prototype-button" @click="addIssue"><Plus :size="15"/>新增问题</button>
    </header>
    <p class="summary-editor-hint">可调整问题分类与内容，合并相近问题，或按来源提议拆分。</p>
    <p v-if="actionError" class="summary-editor-validation" role="alert">{{ actionError }}</p>
    <article v-for="(issue, index) in draft.issues" :key="index" class="summary-editor-item">
      <label class="summary-editor-select">
        <input type="checkbox" :checked="selected.includes(index)" @change="toggleSelection(index)">
        选择问题 {{ index + 1 }}
      </label>
      <label>问题分类
        <select :value="issue.category" @change="updateIssue(index, 'category', $event.target.value)">
          <option v-for="category in categories" :key="category.value" :value="category.value">{{ category.label }}</option>
        </select>
      </label>
      <label>问题标题<input :value="issue.title" maxlength="200" @input="updateIssue(index, 'title', $event.target.value)"></label>
      <label>所在位置<input :value="issue.location" maxlength="1000" @input="updateIssue(index, 'location', $event.target.value)"></label>
      <label>问题描述<textarea :value="issue.description" maxlength="1600" rows="3" @input="updateIssue(index, 'description', $event.target.value)"/></label>
      <label>修改建议<textarea :value="issue.recommendation" maxlength="1600" rows="3" @input="updateIssue(index, 'recommendation', $event.target.value)"/></label>
      <label v-if="issue.category !== 'irrelevant'">验收方式<textarea :value="issue.verification" maxlength="1000" rows="2" @input="updateIssue(index, 'verification', $event.target.value)"/></label>
      <label>待确认事项<textarea :value="issue.confirmation" maxlength="1000" rows="2" @input="updateIssue(index, 'confirmation', $event.target.value)"/></label>
      <div class="summary-editor-relations">
        <details class="summary-editor-source-picker">
          <summary>来源提议（{{ issue.sources.length }} 条）</summary>
          <div v-for="(source, sourceIndex) in sources" :key="source.id || sourceIndex" class="summary-editor-source-row">
            <label>
              <input :checked="issue.sources.includes(sourceIndex + 1)" type="checkbox" @change="toggleIssueSource(index, sourceIndex + 1)">
              <span>{{ source.title || `提议 ${sourceIndex + 1}` }}<small v-if="source.version_label || source.versionLabel"> · {{ source.version_label || source.versionLabel }}</small></span>
            </label>
            <button type="button" class="prototype-text-button" @click="emit('open-source', sourceIndex + 1)">查看</button>
            <input v-if="selected.length === 1 && selected[0] === index && issue.sources.includes(sourceIndex + 1)"
              :checked="splitSources[index]?.includes(sourceIndex + 1)"
              type="checkbox" :aria-label="`拆分时将来源 ${source.title || sourceIndex + 1} 放入第二条问题`"
              @change="toggleSplitSource(index, sourceIndex + 1)">
          </div>
        </details>
        <span v-if="issue.files.length">原型文件</span>
        <button v-for="file in issue.files" :key="file" type="button" class="prototype-text-button" @click="emit('download-file', file)">{{ files.find(item => item.id === file)?.label || files.find(item => item.id === file)?.path || file }}</button>
      </div>
      <button type="button" class="prototype-text-button summary-editor-remove" @click="removeIssue(index)"><Trash2 :size="15"/>移除此问题</button>
    </article>
    <p v-if="!draft.issues.length" class="summary-editor-empty">没有问题。可以从总结覆盖范围中选择提议并重新生成。</p>
    <p v-if="validationError" class="summary-editor-validation" role="status">{{ validationError }}</p>
    <ProposalSummaryIssues :issues="draft.issues" :groups="groups" :sources="sources" :files="files" @open-source="emit('open-source', $event)" @download-file="emit('download-file', $event)"/>
  </section>
</template>

<style scoped>
.summary-editor { display: grid; gap: 12px; min-width: 0; }
.summary-editor-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.summary-editor-hint, .summary-editor-empty { margin: 0; color: var(--mj-muted); font-size: 13px; }
.summary-editor-item { display: grid; gap: 8px; padding: 12px; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius, 8px); }
.summary-editor-item > label { display: grid; gap: 4px; color: var(--mj-body); font-size: 12px; }
.summary-editor-item :is(input:not([type=checkbox]), textarea, select) { width: 100%; min-width: 0; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius, 8px); padding: 7px 9px; color: var(--mj-text); background: var(--mj-surface); font: inherit; font-size: 14px; }
.summary-editor-item textarea { resize: vertical; }
.summary-editor-select { display: flex !important; align-items: center; gap: 7px !important; }
.summary-editor-select input, .summary-editor-relations input { accent-color: var(--mj-primary); }
.summary-editor-relations { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
.summary-editor-relations > span { color: var(--mj-muted); font-size: 12px; }
.summary-editor-relations label { display: inline-flex; align-items: center; gap: 4px; }
.summary-editor-source-picker { display: grid; gap: 6px; flex-basis: 100%; }
.summary-editor-source-picker > summary { color: var(--mj-body); font-size: 13px; cursor: pointer; }
.summary-editor-source-row { display: flex; align-items: center; gap: 8px; padding-inline-start: 8px; }
.summary-editor-source-row > label { display: flex; align-items: center; gap: 6px; min-width: 0; }
.summary-editor-source-row > label > span { overflow-wrap: anywhere; }
.summary-editor-validation { margin: 0; color: var(--mj-danger); font-size: 13px; }
.summary-editor-remove { justify-self: start; color: var(--mj-danger); }
</style>
