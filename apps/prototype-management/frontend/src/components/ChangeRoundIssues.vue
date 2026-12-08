<script setup>
import { computed, useId } from 'vue';
import { ArrowDown, ArrowUp } from '@lucide/vue';
import { proposalIssueCategories as categories } from './proposalSummaryIssues';

const props = defineProps({ issues: Array, sources: Array, editable: Boolean, verifying: Boolean, acceptance: Object, blocked: Boolean });
const emit = defineEmits(['edit', 'content', 'source', 'move', 'verify', 'review-confirm']);
const uid = useId();
const decisions = { pending: '待审阅', approved: '通过', deferred: '暂缓', rejected: '不采用' };
const builds = { pending: '待构建', building: '正在构建', succeeded: '已构建', failed: '失败', skipped: '已跳过' };
const attempts = { queued: '排队中', preparing: '正在准备', running: '正在构建', cancelling: '正在取消', cancelled: '已取消', ...builds };
const checks = { pending: '待验收', accepted: '通过', rejected: '不通过', skipped: '已跳过' };
const fields = [
  { name: 'title', label: '问题名称', limit: 200 },
  { name: 'location', label: '所在位置', limit: 1000 },
  { name: 'description', label: '问题描述', limit: 1600, area: true },
  { name: 'recommendation', label: '修改建议', limit: 1600, area: true },
  { name: 'verification', label: '验收方式', limit: 1000, area: true },
  { name: 'confirmation', label: '待确认事项', limit: 1000, area: true },
];
const positionsByCategory = computed(() => Object.keys(categories).map(category => ({
  category, count: props.issues.filter(issue => issue.content.category === category).length,
})).filter(group => group.count));
function fieldLabel(issue, field) {
  if (issue.content.category !== 'irrelevant') return field.label;
  return ({ description: '归类原因', recommendation: '处理建议' })[field.name] || field.label;
}
function toggleSource(issue, number, selected) {
  const values = issue.content.sources;
  emit('content', issue, 'sources', selected ? [...values, number].sort((a, b) => a - b) : values.filter(value => value !== number));
}
</script>

<template>
  <section v-if="issues.length" class="round-issues" aria-label="本轮问题">
    <div class="round-categories" aria-label="问题分类统计">
      <span v-for="group in positionsByCategory" :key="group.category">{{ categories[group.category] }} {{ group.count }} 项</span>
    </div>
    <article v-for="(issue, index) in issues" :key="issue.key || issue.id" class="round-issue" :aria-labelledby="`${uid}-${index}`">
      <header>
        <div>
          <h4 :id="`${uid}-${index}`">{{ index + 1 }}. {{ issue.content.title || '新问题' }}</h4>
          <p>{{ categories[issue.content.category] }} · {{ decisions[issue.decision] }}<template v-if="issue.requires_review"> · 需重新审阅</template><template v-if="issue.frozen_round"> · 已进入构建</template><template v-else-if="issue.awaiting_round"> · 等待关联轮次结束</template><template v-else-if="issue.stale"> · 已被新归纳替代</template><template v-else-if="issue.decision === 'approved' && !editable"> · {{ builds[issue.build_status] }} · {{ checks[issue.acceptance] }}</template></p>
        </div>
        <div v-if="editable" class="round-order">
          <button type="button" :aria-label="`上移第 ${index + 1} 项`" :disabled="blocked || index === 0" @click="emit('move', index, -1)"><ArrowUp :size="15" aria-hidden="true"/></button>
          <button type="button" :aria-label="`下移第 ${index + 1} 项`" :disabled="blocked || index === issues.length - 1" @click="emit('move', index, 1)"><ArrowDown :size="15" aria-hidden="true"/></button>
        </div>
      </header>
      <details>
        <summary>{{ editable ? '查看与编辑问题' : '查看问题内容' }}</summary>
        <div class="round-issue-body">
          <details v-if="issue.history?.length"><summary>审阅历史</summary><ul><li v-for="(revision, entry) in issue.history" :key="entry"><time :datetime="revision.at">{{ new Date(revision.at).toLocaleString('zh-CN') }}</time> · {{ decisions[revision.decision] }}<p v-if="revision.decision_note">{{ revision.decision_note }}</p><p>{{ revision.content?.title }}</p><p>{{ revision.content?.recommendation }}</p></li></ul></details>
          <label v-if="editable">问题分类<select :value="issue.content.category" :disabled="blocked" @change="emit('content', issue, 'category', $event.target.value)"><option v-for="(label, value) in categories" :key="value" :value="value">{{ label }}</option></select></label>
          <template v-for="field in fields" :key="field.name">
            <template v-if="issue.content.category !== 'irrelevant' || field.name !== 'verification'">
              <label v-if="editable">{{ fieldLabel(issue, field) }}
                <textarea v-if="field.area" :value="issue.content[field.name]" :maxlength="field.limit" :disabled="blocked" rows="2" @input="emit('content', issue, field.name, $event.target.value)"/>
                <input v-else :value="issue.content[field.name]" :maxlength="field.limit" :disabled="blocked" @input="emit('content', issue, field.name, $event.target.value)">
              </label>
              <p v-else-if="issue.content[field.name] && field.name !== 'title'" class="round-issue-text"><strong>{{ fieldLabel(issue, field) }}</strong><span>{{ issue.content[field.name] }}</span></p>
            </template>
          </template>
          <div class="round-issue-sources">
            <strong>来源提议</strong>
            <button v-for="number in issue.content.sources" :key="number" type="button" class="round-link" :disabled="blocked || !sources[number - 1]?.id" @click="emit('source', sources[number - 1])">{{ sources[number - 1]?.title || '来源已不可用' }}<template v-if="sources[number - 1]?.version_label"> · {{ sources[number - 1].version_label }}</template></button>
          </div>
          <details v-if="editable">
            <summary>调整来源</summary>
            <div class="round-source-options">
              <label v-for="(source, sourceIndex) in sources" :key="source.id || sourceIndex"><input type="checkbox" :checked="issue.content.sources.includes(sourceIndex + 1)" :disabled="blocked || !source.id" @change="toggleSource(issue, sourceIndex + 1, $event.target.checked)">{{ source.title }} · {{ source.version_label }}</label>
            </div>
          </details>
          <details v-if="issue.original"><summary>AI 原始建议</summary><p class="round-issue-text">{{ issue.original.title }} · {{ categories[issue.original.category] }}<br>{{ issue.original.description }}<br>{{ issue.original.recommendation }}<template v-if="issue.original.verification"><br>{{ issue.original.verification }}</template></p></details>
        </div>
      </details>
      <div v-if="editable" class="round-decision">
        <label>审阅决定<select :value="issue.decision" :disabled="blocked" @change="emit('edit', issue, 'decision', $event.target.value)"><option v-for="(label, value) in decisions" :key="value" :value="value" :disabled="value === 'approved' && issue.content.category === 'irrelevant'">{{ label }}</option></select></label>
        <label>审阅备注<input :value="issue.decision_note" maxlength="1000" :disabled="blocked" @input="emit('edit', issue, 'decision_note', $event.target.value)"></label>
        <button v-if="issue.requires_review && issue.decision !== 'pending'" type="button" class="round-link" :disabled="blocked" @click="emit('review-confirm', issue)">确认当前决定</button>
      </div>
      <p v-else-if="issue.decision_note" class="round-issue-text">审阅备注：{{ issue.decision_note }}</p>
      <p v-if="(verifying || issue.acceptance !== 'pending') && issue.content.verification" class="round-issue-text"><strong>验收方式</strong><span>{{ issue.content.verification }}</span></p>
      <div v-if="verifying && issue.decision === 'approved' && issue.build_status === 'succeeded'" class="round-decision">
        <label>验收结果<select :value="acceptance[issue.id]?.acceptance || issue.acceptance" :disabled="blocked" @change="emit('verify', issue, 'acceptance', $event.target.value)"><option value="pending" disabled>请选择验收结果</option><option value="accepted">通过</option><option value="rejected">不通过</option></select></label>
        <label>验收备注<input :value="acceptance[issue.id]?.note ?? issue.acceptance_note" maxlength="1000" :disabled="blocked" @input="emit('verify', issue, 'note', $event.target.value)"></label>
      </div>
      <p v-else-if="issue.acceptance_note" class="round-issue-text">验收备注：{{ issue.acceptance_note }}</p>
      <details v-if="issue.attempts?.length" class="round-attempts">
        <summary>构建尝试（{{ issue.attempts.length }}）</summary>
        <ul><li v-for="attempt in issue.attempts" :key="attempt.run_id">第 {{ attempt.number }} 次 · {{ attempts[attempt.status] || '待核对' }}<template v-if="attempt.error"> · {{ attempt.error }}</template></li></ul>
      </details>
    </article>
  </section>
</template>

<style scoped>
.round-issues, .round-issue, .round-issue-body, .round-decision { display: grid; gap: 8px; min-width: 0; }
.round-categories, .round-order, .round-issue header { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.round-categories span { padding: 3px 8px; border-radius: var(--mj-tag-radius, 6px); background: var(--mj-surface-soft, #f8fafc); }
.round-issue { padding: 10px 12px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); }
.round-issue header { justify-content: space-between; }
.round-issue h4, .round-issue p, .round-attempts ul { margin: 0; }
.round-issue header p { color: var(--mj-muted, #64748b); font-size: 12px; }
.round-order button { display: grid; place-content: center; width: 28px; height: 28px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface, #fff); color: var(--mj-body, #475569); cursor: pointer; }
.round-order button:disabled { opacity: .5; cursor: default; }
.round-issue summary { cursor: pointer; color: var(--mj-primary, #2563eb); }
.round-issue-body { margin-top: 8px; }
.round-issue label, .round-issue-text { display: grid; gap: 4px; white-space: pre-wrap; overflow-wrap: anywhere; }
.round-issue :is(input:not([type=checkbox]), textarea, select) { min-width: 0; width: 100%; padding: 5px 8px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface, #fff); color: var(--mj-text, #0f172a); font: inherit; }
.round-issue-sources { display: flex; flex-wrap: wrap; gap: 4px 12px; }
.round-link { padding: 0; border: 0; background: transparent; color: var(--mj-primary, #2563eb); text-align: left; font: inherit; cursor: pointer; }
.round-link:disabled { color: var(--mj-muted, #64748b); cursor: default; }
.round-source-options { display: grid; gap: 4px; max-height: 180px; overflow: auto; }
.round-source-options label { display: flex; gap: 6px; align-items: center; }
.round-decision { grid-template-columns: minmax(115px, .35fr) minmax(0, 1fr); }
</style>
