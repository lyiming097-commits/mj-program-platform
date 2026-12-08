<script setup lang="ts">
import { computed, useId } from 'vue';
import { ChevronRight } from '@lucide/vue';
import {
  proposalIssueCategories,
  type ProposalSummaryFile,
  type ProposalSummaryGroup,
  type ProposalSummaryIssue,
  type ProposalSummarySource,
} from './proposalSummaryIssues';

const props = withDefaults(defineProps<{
  issues: ProposalSummaryIssue[];
  groups: ProposalSummaryGroup[];
  sources?: ProposalSummarySource[];
  files?: ProposalSummaryFile[];
  example?: boolean;
  locatingSource?: number;
  emptyMessage?: string;
}>(), {
  sources: () => [],
  files: () => [],
  emptyMessage: '本次总结没有可列出的问题。',
});
const emit = defineEmits<{
  (event: 'open-source', number: number): void;
  (event: 'download-file', id: string): void;
  (event: 'locate-source', number: number): void;
}>();
const id = useId();
const sourcesByNumber = computed(() => new Map(props.sources.map(source => [source.n, source])));
const filesById = computed(() => new Map(props.files.map(file => [file.id, file])));
const sections = computed(() => Object.entries(proposalIssueCategories).flatMap(([category, label]) => {
  const group = props.groups.find(item => item.category === category);
  if (!group?.issue_count) return [];
  return [{
    ...group,
    label,
    issues: props.issues.filter(issue => issue.category === category).map(issue => ({
      ...issue,
      sourceLinks: issue.sources.flatMap(number => sourcesByNumber.value.get(number) || []),
      fileLinks: issue.files.flatMap(fileId => filesById.value.get(fileId) || []),
    })),
  }];
}));
</script>

<template>
  <section class="summary-issues" :aria-labelledby="id">
    <h3 :id="id">问题清单</h3>
    <p v-if="!sections.length" class="summary-issues-empty">{{ emptyMessage }}</p>
    <details v-for="(section, index) in sections" :key="section.category" class="summary-category" :open="index === 0">
      <summary class="summary-category-toggle" tabindex="0">
        <ChevronRight :size="16" aria-hidden="true"/>
        <span class="summary-category-name">{{ section.label }}</span>
        <span class="summary-category-count">{{ section.issue_count }} 个问题 · {{ section.source_count }} 条来源提议</span>
      </summary>
      <div class="summary-issue-list">
        <details v-for="(issue, issueIndex) in section.issues" :key="issueIndex" class="summary-issue">
          <summary class="summary-issue-toggle" tabindex="0">
            <ChevronRight :size="16" aria-hidden="true"/>
            <span>
              <strong>{{ issue.title }}</strong>
              <span v-if="issue.location" class="summary-issue-location">{{ issue.location }}</span>
              <span class="summary-issue-short">{{ issue.recommendation }}</span>
            </span>
          </summary>
          <dl class="summary-issue-detail">
            <div><dt>{{ issue.category === 'irrelevant' ? '归类原因' : '现象' }}</dt><dd>{{ issue.description }}</dd></div>
            <div><dt>{{ issue.category === 'irrelevant' ? '处理建议' : '完整建议' }}</dt><dd>{{ issue.recommendation }}</dd></div>
            <div v-if="issue.verification.trim()"><dt>验收方式</dt><dd>{{ issue.verification }}</dd></div>
            <div v-if="issue.confirmation"><dt>待确认事项</dt><dd>{{ issue.confirmation }}</dd></div>
            <div v-if="!example && issue.sourceLinks.length">
              <dt>证据来源</dt>
              <dd>提议文字<span v-if="issue.fileLinks.length"> · 已分析的原型文件</span><span v-if="issue.sourceLinks.some(source => source.has_scene)"> · 可核对的标注画面</span></dd>
            </div>
            <div v-if="issue.sourceLinks.length">
              <dt>来源提议</dt>
              <dd class="summary-issue-links">
                <template v-for="source in issue.sourceLinks" :key="source.n">
                  <span v-if="example">{{ source.title }}</span>
                  <span v-else class="summary-source-link">
                    <button type="button" class="prototype-text-button" @click="emit('open-source', source.n)">{{ source.title }}</button>
                    <button v-if="source.has_annotation" type="button" class="prototype-text-button"
                      :disabled="locatingSource === source.n" :aria-label="`定位原型 · ${source.title}`"
                      @click="emit('locate-source', source.n)">
                      {{ locatingSource === source.n ? '正在读取位置…' : '定位原型' }}
                    </button>
                  </span>
                </template>
              </dd>
            </div>
            <div v-if="issue.fileLinks.length">
              <dt>原型文件</dt>
              <dd class="summary-issue-links">
                <template v-for="file in issue.fileLinks" :key="file.id">
                  <span v-if="example">{{ file.label || file.path }}</span>
                  <button v-else type="button" class="prototype-text-button" @click="emit('download-file', file.id)">
                    {{ file.label || file.path }}
                  </button>
                </template>
              </dd>
            </div>
          </dl>
        </details>
      </div>
    </details>
  </section>
</template>

<style scoped>
.summary-issues {
  --issue-border: var(--mj-border, #e2e8f0);
  --issue-muted: var(--mj-muted, #64748b);
  --issue-background: var(--mj-surface-soft, #f8fafc);
  min-width: 0;
  overflow-wrap: anywhere;
}
.summary-issues-empty { margin: 0; color: var(--issue-muted); }
.summary-category { border: 1px solid var(--issue-border); border-radius: var(--mj-control-radius, 8px); }
.summary-category + .summary-category { margin-top: 8px; }
.summary-category-toggle, .summary-issue-toggle {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
  padding: 9px 12px;
  cursor: pointer;
  list-style: none;
}
.summary-category-toggle::-webkit-details-marker, .summary-issue-toggle::-webkit-details-marker { display: none; }
.summary-category-toggle > svg, .summary-issue-toggle > svg { flex-shrink: 0; align-self: flex-start; margin-top: 3px; color: var(--issue-muted); }
details[open] > summary > svg { transform: rotate(90deg); }
summary:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: -2px; border-radius: var(--mj-control-radius, 8px); }
.summary-category-toggle:hover, .summary-category[open] > .summary-category-toggle { background: var(--issue-background); }
.summary-category-toggle { border-radius: var(--mj-control-radius, 8px); flex-wrap: wrap; }
.summary-category-name { flex: 1; font-weight: 600; }
.summary-category-count { color: var(--issue-muted); font-size: 12px; white-space: nowrap; }
.summary-issue-list { border-top: 1px solid var(--issue-border); padding-inline: 12px; }
.summary-issue + .summary-issue { border-top: 1px solid var(--issue-border); }
.summary-issue-toggle { padding-inline: 4px; }
.summary-issue-toggle:hover strong { color: var(--mj-primary, #2563eb); }
.summary-issue-location, .summary-issue-short { display: block; font-size: 13px; }
.summary-issue-location { color: var(--issue-muted); margin-block: 2px; }
.summary-issue-short { color: var(--mj-body, #475569); }
.summary-issue:not([open]) .summary-issue-short { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 1; overflow: hidden; }
.summary-issue[open] .summary-issue-short { display: none; }
.summary-issue-detail {
  display: grid;
  gap: 6px;
  margin: 0 0 12px 28px;
  padding: 10px 12px;
  background: var(--issue-background);
  border-radius: var(--mj-control-radius, 8px);
  font-size: 13px;
}
.summary-issue-detail > div { display: grid; grid-template-columns: 68px minmax(0, 1fr); gap: 8px; }
.summary-issue-detail dt { color: var(--issue-muted); }
.summary-issue-detail dd { margin: 0; white-space: pre-wrap; color: var(--mj-body, #475569); }
.summary-issue-links { display: flex; flex-wrap: wrap; gap: 4px 12px; }
.summary-issue-links button { max-width: 100%; text-align: start; white-space: normal; overflow-wrap: anywhere; }
.summary-source-link { display: inline-flex; flex-wrap: wrap; gap: 4px 8px; max-width: 100%; }
</style>
