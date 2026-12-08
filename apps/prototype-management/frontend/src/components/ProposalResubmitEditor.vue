<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import DOMPurify from 'dompurify';
import ProposalComposer from './ProposalComposer.vue';
import { attachmentTasks } from '../ui/attachment-tasks.js';
import { plainDetailHtml, proposalText, proposalFileError } from '../ui/proposal-composer.js';
const props = defineProps({ proposal: { type: Object, required: true }, save: { type: Function, required: true }, suspended: Boolean, identity: String, voiceProjectId: String, execution: Boolean });
const emit = defineEmits(['saved', 'cancel', 'reload', 'dirty-change', 'busy-change', 'overlay-change']);
const note = ref('');
const initialSuggestions = (props.proposal.effectiveContent?.suggestions || []).join('\n');
const initialQuestions = (props.proposal.effectiveContent?.questions || []).join('\n');
const suggestions = ref(initialSuggestions), questions = ref(initialQuestions);
const splitNotes = value => value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
const initial = proposalText(props.proposal.detailHtml || '').trim();
const text = ref(initial), files = ref([]), retained = ref(props.proposal.attachments.map(file => file.id));
const saving = ref(false), speech = ref(false), error = ref(''), uncertain = ref(false), needsRefresh = ref(false), composer = ref(null);
const owner = {}, identity = props.identity; let disposed = false;
const busy = computed(() => saving.value || speech.value);
const dirty = computed(() => !!note.value || suggestions.value !== initialSuggestions || questions.value !== initialQuestions || text.value !== initial || files.value.length > 0 || JSON.stringify(retained.value) !== JSON.stringify(props.proposal.attachments.map(file => file.id)));
const allLocked = computed(() => busy.value || props.suspended || uncertain.value || needsRefresh.value || props.identity !== identity);
watch(dirty, value => emit('dirty-change', value), { immediate: true, flush: 'sync' });
watch(busy, value => emit('busy-change', value), { immediate: true, flush: 'sync' });
watch(() => props.identity, () => { text.value = ''; files.value = []; retained.value = []; needsRefresh.value = true; error.value = '身份已变化，请关闭后重新打开提议。'; });
function remove(id) { if (!allLocked.value) retained.value = retained.value.filter(value => value !== id); }
function restore(id) { if (!allLocked.value) retained.value = props.proposal.attachments.filter(file => file.id === id || retained.value.includes(file.id)).map(file => file.id); }
function payload() {
  const source = document.createElement('template');
  source.innerHTML = DOMPurify.sanitize(props.proposal.detailHtml || '');
  const images = [...source.content.querySelectorAll('img')];
  for (const image of images) if (!retained.value.includes(image.getAttribute('data-attachment-id'))) image.remove();
  const html = text.value === initial ? source.innerHTML : plainDetailHtml(text.value) + images.filter(image => source.content.contains(image)).map(image => image.outerHTML).join('');
  return { revision: props.proposal.revision, detail_html: html, retained_attachment_ids: [...retained.value], ...(props.execution ? {
    note: note.value,
    ...(suggestions.value !== initialSuggestions ? { suggestions: splitNotes(suggestions.value) } : {}),
    ...(questions.value !== initialQuestions ? { questions: splitNotes(questions.value) } : {}),
  } : {}) };
}
async function submit() {
  if (allLocked.value) return;
  error.value = proposalFileError(text.value, files.value, true);
  if (retained.value.length + files.value.length > 20) error.value = '附件与正文图片合计最多 20 个。';
  if (!text.value.trim() && !retained.value.length && !files.value.length) error.value = '请输入内容或添加至少一个附件。';
  if (props.execution && [[suggestions.value, initialSuggestions], [questions.value, initialQuestions]].some(([value, original]) => {
    if (value === original) return false;
    const lines = splitNotes(value);
    return lines.length > 8 || lines.some(line => Array.from(line).length > 720);
  })) error.value = '修改建议和待确认事项各最多 8 条，每条最多 720 字。';
  if (error.value) { composer.value?.focus(); return; }
  saving.value = true;
  try {
    await props.save(payload(), files.value, { taskContext: { owner, name: props.execution ? '执行稿附件' : '重新提交提议附件', verify: () => emit('reload') } });
    if (!disposed && props.identity === identity) emit('saved');
  } catch (cause) {
    if (disposed || props.identity !== identity) return;
    error.value = cause.message || '重新提交失败，输入已保留。';
    const status = Number(cause.status ?? cause.code);
    uncertain.value = !!cause.uploadUncertain || !status || status < 100 || props.execution && status >= 500;
    needsRefresh.value = [403, 404, 409].includes(status);
  } finally { if (!disposed) saving.value = false; }
}
onMounted(() => nextTick(() => composer.value?.focus()));
onBeforeUnmount(() => { disposed = true; attachmentTasks.releaseOwner(owner); emit('busy-change', false); emit('dirty-change', false); });
</script>
<template>
  <section class="proposal-resubmit-editor" :aria-label="execution ? '修改提议执行稿' : '修改并重新提交提议'">
    <h3>{{ execution ? '修改提议' : '修改并重新提交' }}</h3>
    <label v-if="execution" class="execution-note">修改说明（选填）<textarea v-model="note" rows="2" maxlength="4000" :disabled="allLocked" placeholder="说明本次调整的原因"/></label>
    <template v-if="execution && (proposal.effectiveContent?.source === 'ai_rewrite' || initialSuggestions || initialQuestions)">
      <label class="execution-note">AI 修改建议（待确认）<textarea v-model="suggestions" rows="3" :disabled="allLocked" placeholder="每行一条"/></label>
      <label class="execution-note">待确认事项<textarea v-model="questions" rows="3" :disabled="allLocked" placeholder="每行一条"/></label>
    </template>
    <ul v-if="proposal.attachments.length" class="proposal-retained-files" aria-label="已上传附件">
      <li v-for="file in proposal.attachments" :key="file.id" :class="{'is-removed': !retained.includes(file.id)}">
        <span :title="file.name">{{ file.name }}</span>
        <button v-if="retained.includes(file.id)" type="button" :disabled="allLocked" :aria-label="`移除已上传附件 ${file.name}`" @click="remove(file.id)">移除</button>
        <button v-else type="button" :disabled="allLocked" :aria-label="`恢复附件 ${file.name}`" @click="restore(file.id)">撤销移除</button>
      </li>
    </ul>
    <ProposalComposer ref="composer" v-model="text" v-model:files="files" :project-id="voiceProjectId" :disabled="saving || suspended" :input-locked="uncertain || needsRefresh" :sending="saving" :send-disabled="allLocked" :send-label="execution ? '保存执行稿' : '重新提交提议'" :error="error" @submit="submit" @busy-change="speech = $event" @overlay-change="emit('overlay-change', $event)"/>
    <p v-if="uncertain" role="alert">提交结果待核对，请勿重复提交；当前修改已保留。</p>
    <div class="proposal-resubmit-actions">
      <button v-if="needsRefresh || uncertain" type="button" :disabled="busy || suspended" @click="emit('reload')">刷新并核对提议</button>
      <button type="button" :disabled="busy || suspended" @click="emit('cancel')">取消修改</button>
    </div>
  </section>
</template>
<style scoped>
.execution-note{display:grid;gap:6px;margin-bottom:12px;font-size:13px}.execution-note textarea{width:100%;box-sizing:border-box;resize:vertical;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-control-radius,6px);padding:8px;font:inherit}.proposal-resubmit-editor{margin-top:16px;min-width:0}.proposal-resubmit-editor h3{margin:0 0 12px;font-size:14px}.proposal-retained-files{display:flex;flex-wrap:wrap;gap:8px;padding:0;margin:0 0 12px;list-style:none}.proposal-retained-files li{display:flex;align-items:center;gap:8px;min-width:0;max-width:100%;padding:6px 10px;border:1px solid var(--mj-border,#e2e8f0);border-radius:8px;font-size:12px}.proposal-retained-files span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:260px}.proposal-retained-files .is-removed span{text-decoration:line-through;opacity:.6}.proposal-resubmit-editor button{font:inherit}.proposal-retained-files button{border:0;background:transparent;color:var(--mj-primary,#2563eb);cursor:pointer;white-space:nowrap}.proposal-resubmit-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:10px}.proposal-resubmit-actions button{padding:6px 12px;border:1px solid var(--mj-border,#e2e8f0);border-radius:6px;background:var(--mj-surface,#fff);cursor:pointer}.proposal-resubmit-editor button:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}.proposal-resubmit-editor button:disabled{opacity:.5;cursor:not-allowed}
</style>
