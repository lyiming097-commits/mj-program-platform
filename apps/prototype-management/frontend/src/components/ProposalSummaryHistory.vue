<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from 'vue';
import ProposalSummaryIssues from './ProposalSummaryIssues.vue';
import { changeRoundApi as api, reviewRouteUnavailable } from '../services/change-round';

const props = defineProps({ projectId: String });
const entries = ref(null), result = ref(null), selection = ref(''), page = ref(1), revision = ref('');
const loading = ref(false), error = ref(''), unavailable = ref(false);
const back = ref(null), entryButtons = new Map();
const time = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });
let controller;

async function read(fetch) {
  controller?.abort();
  const request = controller = new AbortController();
  loading.value = true;
  error.value = '';
  try {
    const data = await fetch(request.signal);
    if (!request.signal.aborted) return data;
  } catch (reason) {
    if (!request.signal.aborted) {
      unavailable.value = !selection.value && reviewRouteUnavailable(reason);
      error.value = unavailable.value ? '' : reason.message || '无法读取历史总结，请重试。';
    }
  } finally {
    if (!request.signal.aborted) loading.value = false;
  }
}

async function list(number = 1) {
  const data = await read(signal => api.summaryHistory(props.projectId, number, signal));
  if (!data) return;
  page.value = number;
  entries.value = data;
}

async function selectRevision(number = '') {
  revision.value = number;
  const data = await read(signal => api.summaryResult(props.projectId, selection.value, number, signal));
  if (data) {
    result.value = data;
    revision.value = data.revision;
  }
}

function open(entry) {
  selection.value = entry.id;
  void selectRevision();
  void nextTick(() => back.value?.focus({ preventScroll: true }));
}

function showList() {
  controller?.abort();
  const id = selection.value;
  selection.value = '';
  result.value = null;
  loading.value = false;
  error.value = '';
  void nextTick(() => entryButtons.get(id)?.focus({ preventScroll: true }));
}

watch(() => props.projectId, () => {
  selection.value = '';
  entries.value = result.value = null;
  unavailable.value = false;
  void list();
}, { immediate: true });
onBeforeUnmount(() => controller?.abort());
</script>

<template>
  <section class="saved-summaries" aria-label="历史总结" :aria-busy="loading">
    <button v-if="selection" ref="back" type="button" class="button" @click="showList">返回总结列表</button>
    <p v-if="loading" role="status">正在读取历史总结…</p>
    <p v-else-if="unavailable" role="status">历史总结入口将在服务更新后可用。</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <button v-if="error" type="button" class="button" @click="selection ? selectRevision(revision) : list(page)">重试读取</button>
    <template v-if="selection && result">
      <label v-if="result.revisions.length > 1">总结修订
        <select :value="revision" :aria-disabled="loading || undefined" @change="selectRevision($event.target.value)">
          <option v-for="item in result.revisions" :key="item.number" :value="item.number">第 {{ item.number }} 次修订 · {{ item.editor_name }} · {{ time.format(new Date(item.created_at)) }}</option>
        </select>
      </label>
      <section v-if="result.result && !loading && !error" class="saved-summary-result" aria-label="总结内容">
        <h3>总体概览</h3><p>{{ result.result.overview }}</p>
        <ProposalSummaryIssues v-if="result.format_version === 2" :issues="result.result.issues" :groups="result.groups" />
        <template v-else>
          <h3>主题归纳</h3><ul><li v-for="(item, index) in result.result.themes" :key="index"><strong>{{ item.title }}</strong><p>{{ item.text }}</p></li></ul>
          <h3>后续建议</h3><ul><li v-for="(item, index) in result.result.suggestions" :key="index"><strong>{{ item.title }}</strong><p>{{ item.text }}</p></li></ul>
        </template>
      </section>
    </template>
    <template v-else-if="!selection && entries">
      <ul v-if="entries.results.length">
        <li v-for="entry in entries.results" :key="entry.id">
          <button type="button" class="button" :ref="element => element ? entryButtons.set(entry.id, element) : entryButtons.delete(entry.id)" :disabled="loading" @click="open(entry)">{{ time.format(new Date(entry.created_at)) }} · {{ entry.source_count }} 条提议 · 第 {{ entry.revision }} 次修订</button>
        </li>
      </ul>
      <p v-else-if="!loading" role="status">暂无本人生成的历史总结。</p>
      <nav v-if="entries.previous || entries.next" aria-label="历史总结分页">
        <button type="button" class="button" :disabled="loading || !entries.previous" @click="list(page - 1)">上一页</button>
        <span>第 {{ page }} 页</span>
        <button type="button" class="button" :disabled="loading || !entries.next" @click="list(page + 1)">下一页</button>
      </nav>
    </template>
  </section>
</template>

<style scoped>
.saved-summaries, .saved-summary-result, .saved-summaries ul { display: grid; gap: 8px; }
.saved-summaries > .button, .saved-summaries li > .button { justify-self: start; }
.saved-summaries ul { margin: 0; padding-inline-start: 20px; }
.saved-summaries :is(h3, p) { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.saved-summaries nav { display: flex; gap: 8px; align-items: center; }
.saved-summaries label { display: grid; gap: 4px; }
.saved-summaries select { max-width: 100%; min-height: 32px; }
</style>
