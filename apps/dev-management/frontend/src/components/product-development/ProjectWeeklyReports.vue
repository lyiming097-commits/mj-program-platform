<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { X, Plus, Trash2, RefreshCw } from '@lucide/vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import DevManagementLayerTransition from '@/components/DevManagementLayerTransition.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import RequirementRichTextEditor from './RequirementRichTextEditor.vue';
import RequirementRichTextContent from './RequirementRichTextContent.vue';
import ProductFilterSelect from './ProductFilterSelect.vue';
import ProductAttachmentPicker from './ProductAttachmentPicker.vue';
import ProductAttachmentLink from './ProductAttachmentLink.vue';
import { acceptedAttachmentFiles } from './attachment-upload.js';
import { useAttachmentUploadQueue } from './useAttachmentUploadQueue.js';
import { listProjectWeeklyReports, saveProjectWeeklyReport, deleteProjectWeeklyReport, discardWeeklyReportUpload, receiveWeeklySummary } from '@/api/project-weekly-reports.js';
import { reportWeekOptions, weeklyReportState, weeklyTime, nextWeeklySyncAt, weeklyAttachmentTypeAllowed } from './weekly-report-state.js';

const props = defineProps({ open: Boolean, embedded: Boolean, openHistory: Boolean, project: { type: Object, default: null }, identity: { type: String, default: '' } });
const emit = defineEmits(['close', 'updated', 'restore-focus']);
const panel = ref(null);
const data = ref(null);
const loading = ref(false);
const busy = ref(false);
const error = ref('');
const readFailed = ref(false);
const accessDenied = ref(false);
const notice = ref('');
const editing = ref(false);
const week = ref('');
const locatedWeek = ref('');
const content = ref('');
const attachments = ref([]);
const uploads = ref([]);
const baseline = ref('');
const baseRevision = ref(0);
const baseId = ref(null);
const confirmDiscard = ref(false);
const deleteTarget = ref(null);
const conflict = ref(false);
const uncertain = ref(false);
const latestChecked = ref(false);
const queue = useAttachmentUploadQueue();
let sessionId = '';
let generation = 0;
let readGeneration = 0;
let disposed = false;
let previousFocus = null;
let previousBodyOverflow = null;
let pendingLeave = null;
let refreshTimer = null;
let refreshAt = 0;
let locateHistoryOnLoad = false;
const now = ref(Date.now());
const canEdit = computed(() => Boolean(data.value?.current?.canEdit) && !accessDenied.value);
const currentStatus = computed(() => weeklyReportState(readFailed.value ? null : data.value?.current, now.value));
const options = computed(() => reportWeekOptions(data.value?.firstWeekStart, data.value?.current?.weekStart));
const snapshot = () => JSON.stringify([week.value, content.value, attachments.value.map(a => a.id)]);
const dirty = computed(() => editing.value && (uploads.value.length > 0 || snapshot() !== baseline.value));
const tasks = computed(() => uploads.value.map(item => ({ ...item, task: queue.tasks.value.find(task => task.id === item.taskId) })));
const pending = computed(() => tasks.value.some(item => ['queued', 'uploading', 'processing'].includes(item.task?.status)));
const failed = computed(() => uploads.value.some(item => !item.attachment));
const currentRow = computed(() => (data.value?.items || []).find(row => row.weekStart === week.value));
const locked = computed(() => busy.value || !canEdit.value);

function contextCurrent(token, identity = props.identity) { return !disposed && props.open && token === generation && identity === props.identity; }
function publishCurrent(current) {
  if (!current) return;
  const received = receiveWeeklySummary(current);
  if (data.value) data.value.current = received;
  emit('updated', { projectId: props.project.id, current: received });
}
async function load({ preserveDraft = true } = {}) {
  if (!props.open || !props.project?.id) return;
  const token = generation;
  const identity = props.identity;
  const readToken = ++readGeneration;
  const current = () => contextCurrent(token, identity) && readToken === readGeneration;
  loading.value = true;
  error.value = '';
  try {
    const result = await listProjectWeeklyReports(props.project.id);
    if (!current()) return;
    data.value = result;
    readFailed.value = accessDenied.value = false;
    publishCurrent(result.current);
    latestChecked.value = true;
    refreshAt = nextWeeklySyncAt(data.value.current);
    if (locateHistoryOnLoad) {
      const oldest = result.current?.oldestMissingWeekStart;
      if (oldest) {
        if (!result.items.some(row => row.weekStart === oldest && row.status === 'overdue')) {
          error.value = '历史缺交状态已变化，请刷新核对。';
          return false;
        }
        locateHistoryOnLoad = false;
        if (canEdit.value) startEdit(oldest);
        else {
          locatedWeek.value = oldest;
          await nextTick();
          if (!current()) return false;
          const record = panel.value?.querySelector(`[data-week-start="${CSS.escape(oldest)}"]`);
          record?.focus({ preventScroll: true });
          record?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        }
        return true;
      }
      locateHistoryOnLoad = false;
      if (result.current?.historicalMissingCount === 0) notice.value = '历史周报已补齐。';
    }
    if (!preserveDraft) {
      if (!props.embedded && canEdit.value) startEdit(week.value || result.current.weekStart);
      else editing.value = false;
    }
    return true;
  } catch (failure) {
    if (!current()) return;
    error.value = [404, 405, 501].includes(failure?.status)
      ? '生产接口尚未支持项目周报，当前预览暂不可提交。正式发布后即可使用。'
      : String(failure?.message || '周报读取失败，请重试');
    emit('updated', { projectId: props.project.id, current: null });
    readFailed.value = true;
    accessDenied.value = [401, 403, 404].includes(failure?.status);
    latestChecked.value = false;
    return false;
  } finally { if (current()) loading.value = false; }
}
function startEdit(targetWeek) {
  const action = () => {
    week.value = targetWeek;
    const row = data.value?.items.find(item => item.weekStart === targetWeek);
    content.value = row?.content || '';
    attachments.value = [...(row?.attachments || [])];
    baseRevision.value = row?.revision || 0;
    baseId.value = row?.submittedAt ? row.id : null;
    sessionId = crypto.randomUUID();
    uploads.value = [];
    editing.value = true;
    conflict.value = uncertain.value = false;
    baseline.value = snapshot();
    void nextTick(() => panel.value?.querySelector('[role="textbox"]')?.focus({ preventScroll: true }));
  };
  if (!requestLeave(action)) action();
}
async function discardFile(item) {
  if (!item.attachment) return;
  try { await discardWeeklyReportUpload(item.attachment.id); }
  catch { /* The backend also expires abandoned draft files after 24 hours. */ }
}
function removeUpload(item) {
  if (busy.value) return;
  const task = queue.tasks.value.find(task => task.id === item.taskId);
  if (task?.status === 'processing') return;
  queue.cancel(item.taskId);
  queue.dismiss(item.taskId);
  uploads.value = uploads.value.filter(entry => entry !== item);
  void discardFile(item);
}
function chooseFiles(event) {
  if (locked.value) return;
  const files = acceptedAttachmentFiles(event.target.files, message => { error.value = message; });
  event.target.value = '';
  const token = generation;
  const identity = props.identity;
  for (const file of files) {
    if (!weeklyAttachmentTypeAllowed(file)) { error.value = '周报附件请选择图片、视频、PDF、Office文档、文本或ZIP文件'; continue; }
    const item = { key: crypto.randomUUID(), file, attachment: null, taskId: '' };
    uploads.value.push(item);
    item.taskId = queue.enqueue({ entityType: 'projectWeeklyReportDraft', entityId: props.project.id, file, targetLabel: `${props.project.name} · ${week.value}周报`,
      uploadOptions: { formFields: { metadata: JSON.stringify({ weeklyReportDraft: { weekStart: week.value, sessionId } }) } },
      onSuccess: (attachment) => {
        const current = uploads.value.find(entry => entry.key === item.key);
        if (!contextCurrent(token, identity)) return;
        if (current) current.attachment = attachment;
        else void discardFile({ attachment });
      },
    });
  }
}
function requestLeave(action) {
  if (!props.open) return false;
  if (busy.value || confirmDiscard.value || deleteTarget.value || tasks.value.some(item => item.task?.status === 'processing')) return true;
  if (!dirty.value && !pending.value) return false;
  pendingLeave = action;
  confirmDiscard.value = true;
  return true;
}
function discard() {
  const action = pendingLeave;
  pendingLeave = null;
  confirmDiscard.value = false;
  uploads.value.forEach(item => { queue.cancel(item.taskId); queue.dismiss(item.taskId); void discardFile(item); });
  uploads.value = [];
  editing.value = false;
  action?.();
}
function close() {
  const action = () => emit('close');
  if (!requestLeave(action)) action();
}
function cancelEdit() {
  const action = () => { editing.value = false; };
  if (!requestLeave(action)) action();
}
async function submit() {
  if (locked.value || pending.value || failed.value || uncertain.value) return;
  const token = generation;
  const identity = props.identity;
  readGeneration += 1;
  loading.value = false;
  busy.value = true;
  error.value = '';
  try {
    const result = await saveProjectWeeklyReport(props.project.id, baseId.value, {
      weekStart: week.value, revision: baseRevision.value, content: content.value,
      attachmentIds: [...attachments.value, ...uploads.value.map(item => item.attachment)].map(item => item.id), sessionId,
    });
    if (!contextCurrent(token, identity)) return;
    uploads.value.forEach(item => queue.dismiss(item.taskId));
    uploads.value = [];
    publishCurrent(result.current);
    editing.value = false;
    notice.value = '周报已提交';
    await load();
  } catch (failure) {
    if (!contextCurrent(token, identity)) return;
    conflict.value = failure?.status === 409;
    uncertain.value = !failure?.status;
    error.value = uncertain.value ? '提交结果暂时无法确认，请刷新核对周报，避免重复提交。' : String(failure?.message || '周报提交失败，请重试');
    if (conflict.value || uncertain.value) {
      latestChecked.value = false;
      const message = error.value;
      await load();
      if (contextCurrent(token, identity)) error.value = message;
    }
  } finally { if (contextCurrent(token, identity)) busy.value = false; }
}
function acknowledgeLatest() {
  if (!latestChecked.value || loading.value || busy.value) return;
  baseRevision.value = currentRow.value?.revision || 0;
  baseId.value = currentRow.value?.submittedAt ? currentRow.value.id : null;
  conflict.value = uncertain.value = false;
  error.value = '';
}
async function confirmDelete() {
  if (busy.value || !deleteTarget.value) return;
  const target = deleteTarget.value;
  const token = generation;
  const identity = props.identity;
  readGeneration += 1;
  loading.value = false;
  busy.value = true;
  try {
    const result = await deleteProjectWeeklyReport(props.project.id, target.id, { weekStart: target.weekStart, revision: target.revision });
    if (!contextCurrent(token, identity)) return;
    deleteTarget.value = null;
    notice.value = '周报已删除';
    publishCurrent(result.current);
    await load();
  } catch (failure) {
    if (contextCurrent(token, identity)) { deleteTarget.value = null; error.value = String(failure?.message || '删除失败，请刷新核对'); }
  } finally { if (contextCurrent(token, identity)) busy.value = false; }
}
function beforeUnload(event) {
  if (props.open && (dirty.value || busy.value || pending.value)) { event.preventDefault(); event.returnValue = ''; }
}
function keydown(event) {
  if (!props.open || event.defaultPrevented || confirmDiscard.value || deleteTarget.value || event.target?.closest?.('.attachment-preview-layer')) return;
  if (event.key === 'Escape' && !props.embedded) { event.preventDefault(); event.stopImmediatePropagation(); close(); }
  if (event.key !== 'Tab' || props.embedded) return;
  if (!panel.value?.contains(event.target)) return; // Teleported pickers own their focus.
  const nodes = [...panel.value.querySelectorAll('button:not(:disabled),input:not(:disabled),textarea:not(:disabled),[tabindex="0"],[contenteditable="true"]')].filter(node => node.getClientRects().length);
  if (event.shiftKey && event.target === nodes[0]) { event.preventDefault(); nodes.at(-1)?.focus(); }
  else if (!event.shiftKey && event.target === nodes.at(-1)) { event.preventDefault(); nodes[0]?.focus(); }
}
function afterLeave() {
  if (props.open) return;
  if (previousFocus?.isConnected) previousFocus.focus({ preventScroll: true });
  else emit('restore-focus', props.project?.id);
}
function tick() {
  now.value = Date.now();
  if (props.open && document.visibilityState !== 'hidden' && !loading.value && !busy.value && now.value >= refreshAt) {
    refreshAt = now.value + 60_000;
    void load();
  }
}
function resume() { refreshAt = 0; tick(); }
watch(() => [props.open, props.project?.id, props.identity, props.openHistory], async ([open]) => {
  generation += 1;
  uploads.value.forEach(item => { queue.cancel(item.taskId); queue.dismiss(item.taskId); void discardFile(item); });
  uploads.value = [];
  data.value = null;
  editing.value = false;
  locateHistoryOnLoad = open && props.openHistory;
  locatedWeek.value = '';
  notice.value = '';
  week.value = '';
  busy.value = false;
  confirmDiscard.value = false;
  deleteTarget.value = null;
  clearInterval(refreshTimer);
  if (!props.embedded && !open && previousBodyOverflow !== null) { document.body.style.overflow = previousBodyOverflow; previousBodyOverflow = null; }
  if (!open) return;
  if (!props.embedded && previousBodyOverflow === null) { previousBodyOverflow = document.body.style.overflow; document.body.style.overflow = 'hidden'; }
  previousFocus = document.activeElement;
  const token = generation;
  if (!props.embedded) { await nextTick(); if (contextCurrent(token)) panel.value?.focus({ preventScroll: true }); }
  await load({ preserveDraft: false });
  if (!contextCurrent(token)) return;
  if (!props.embedded) {
    await nextTick();
    if (contextCurrent(token) && document.activeElement === panel.value) {
      panel.value.querySelector('button')?.focus({ preventScroll: true });
    }
  }
  refreshTimer = setInterval(tick, 1000);
}, { immediate: true });
window.addEventListener('keydown', keydown, true);
window.addEventListener('beforeunload', beforeUnload);
document.addEventListener('visibilitychange', resume);
onBeforeUnmount(() => {
  disposed = true; generation += 1; clearInterval(refreshTimer);
  uploads.value.forEach(item => { queue.cancel(item.taskId); queue.dismiss(item.taskId); void discardFile(item); });
  if (previousBodyOverflow !== null) document.body.style.overflow = previousBodyOverflow;
  window.removeEventListener('keydown', keydown, true);
  window.removeEventListener('beforeunload', beforeUnload);
  document.removeEventListener('visibilitychange', resume);
});
defineExpose({ requestLeave, hasPendingChanges: () => Boolean(props.open && (dirty.value || busy.value || pending.value)), refresh: load });
</script>

<template>
  <Teleport to="body" :disabled="embedded">
    <DevManagementLayerTransition kind="dialog" @after-leave="afterLeave">
      <div v-if="open" :class="embedded ? 'pd-weekly-embedded' : 'pd-weekly-layer'" v-backdrop-dismiss="embedded ? () => {} : close">
        <section ref="panel" :class="embedded ? 'pd-weekly-panel' : 'pd-modal pd-weekly-dialog'" :role="embedded ? 'region' : 'dialog'" :aria-modal="embedded ? undefined : true" :aria-label="`${project?.name || ''}项目周报`" :aria-busy="busy" :inert="confirmDiscard || Boolean(deleteTarget)" tabindex="-1" data-dev-management-layer-panel>
          <header class="pd-modal-head"><div><h2>项目周报</h2><p>{{ project?.name }} <span :class="{ 'pd-weekly-overdue': currentStatus.overdue }">{{ currentStatus.label }}</span></p></div><div class="pd-weekly-actions"><button type="button" class="pd-quiet-button" :disabled="loading || busy" aria-label="刷新周报" @click="load()"><RefreshCw :size="14" />刷新</button><button v-if="!embedded" type="button" class="pd-icon-button" :disabled="busy" aria-label="关闭项目周报" @click="close"><X :size="18" /></button></div></header>
          <div class="pd-weekly-body">
            <p v-if="error" class="pd-weekly-error" role="alert">{{ error }} <button type="button" class="pd-text-button" :disabled="loading || busy" @click="load({ preserveDraft: Boolean(editing) })">刷新核对</button></p>
            <p v-if="notice" role="status">{{ notice }}</p>
            <p v-if="loading && !data" role="status">正在读取周报…</p>
            <template v-if="data">
              <div class="pd-weekly-notice">每周五17:30（北京时间）截止。{{ data.current.required ? '本周需提交周报。' : '本周无需催交，可按需提交。' }} 文字或附件至少提供一项。</div>
              <button v-if="!editing && canEdit" type="button" class="pd-primary-button" data-ai-action="project.weekly-report.edit" @click="startEdit(data.current.weekStart)"><Plus :size="14" />{{ data.current.submittedAt ? '修改本周周报' : '编写／上传本周周报' }}</button>
              <form v-if="editing && canEdit" class="pd-weekly-editor" @submit.prevent="submit">
                <label class="pd-form-field"><span>周报周期</span><ProductFilterSelect :model-value="week" :options="options" :clearable="false" :searchable="false" :disabled="busy || pending" aria-label="选择周报周期" teleport-menu @change="startEdit($event)" /></label>
                <p class="pd-weekly-meta">截止时间：{{ weeklyTime(currentRow?.deadline || (week === data.current.weekStart ? data.current.deadline : new Date(`${week}T09:30:00Z`).getTime() + 4 * 86400000)) }}（北京时间）</p>
                <RequirementRichTextEditor v-model="content" aria-label="周报正文" placeholder="记录本周完成情况、遇到的问题及下周计划，也可仅上传周报文件" :disabled="locked" />
                <div class="pd-weekly-actions"><strong>周报附件</strong><ProductAttachmentPicker multiple accept="image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.zip" :disabled="locked" @change="chooseFiles" /><small>单个文件不超过500MB，上传完成后还需提交周报。</small></div>
                <ul class="pd-weekly-files"><li v-for="attachment in attachments" :key="attachment.id"><ProductAttachmentLink :attachment="attachment" show-size /><button type="button" class="pd-icon-button" :disabled="locked" :aria-label="`移除周报附件：${attachment.originalName || attachment.name}`" @click="attachments = attachments.filter(item => item.id !== attachment.id)"><X :size="14" /></button></li><li v-for="item in tasks" :key="item.key"><ProductAttachmentLink v-if="item.attachment" :attachment="item.attachment" show-size /><span v-else>{{ item.file.name }} · {{ item.task?.status === 'failed' ? item.task.error : item.task?.status === 'processing' ? '服务器处理中' : `上传中 ${item.task?.progress || 0}%` }}</span><button v-if="item.task?.status === 'failed'" type="button" class="pd-text-button" @click="queue.retry(item.taskId)">重试</button><button type="button" class="pd-icon-button" :disabled="busy || item.task?.status === 'processing'" :aria-label="`移除待提交附件：${item.file.name}`" @click="removeUpload(uploads.find(entry => entry.key === item.key))"><X :size="14" /></button></li></ul>
                <p v-if="conflict || uncertain" class="pd-weekly-error">请核对下方最新记录，当前输入已保留。<button type="button" class="pd-text-button" :disabled="!latestChecked || loading || busy" @click="acknowledgeLatest">核对后使用最新修订</button></p>
                <div class="pd-weekly-actions"><button type="button" class="pd-quiet-button" :disabled="busy" @click="cancelEdit">取消编辑</button><button type="submit" class="pd-primary-button" data-ai-action="project.weekly-report.submit" :disabled="locked || pending || failed || conflict || uncertain">{{ busy ? '正在提交…' : '提交周报' }}</button></div>
              </form>
              <div class="pd-weekly-history-heading"><h3>历周周报</h3><small>按周倒序 · {{ data.items.length }}周</small></div>
              <div v-if="!data.items.length" class="pd-detail-empty">暂无周报记录</div>
              <article v-for="row in data.items" :key="row.id" class="pd-weekly-record" :aria-label="`${row.weekStart}周报`" :data-week-start="row.weekStart" :tabindex="row.weekStart === locatedWeek ? 0 : undefined">
                <header><strong>{{ row.weekStart }} ～ {{ row.weekEnd }}</strong><span :class="{ 'pd-weekly-overdue': row.status === 'overdue' }">{{ row.submittedAt ? row.late ? '已补交' : '已提交' : row.status === 'overdue' ? '未完成' : row.required ? '待提交' : '无需提交' }}</span><div v-if="canEdit" class="pd-weekly-actions"><button type="button" class="pd-text-button" :disabled="busy" @click="startEdit(row.weekStart)">{{ row.submittedAt ? '修改' : '补交／填写' }}</button><button v-if="row.submittedAt" type="button" class="pd-icon-button" :disabled="busy || dirty" :aria-label="`删除${row.weekStart}周报`" @click="deleteTarget = row"><Trash2 :size="14" /></button></div></header>
                <template v-if="row.submittedAt"><RequirementRichTextContent :content="row.content" empty-text="本周周报通过附件提交" /><ul class="pd-weekly-files"><li v-for="attachment in row.attachments" :key="attachment.id"><ProductAttachmentLink :attachment="attachment" show-size /></li></ul><p class="pd-weekly-meta">{{ row.submittedBy }} · 提交于 {{ weeklyTime(row.submittedAt) }}<span v-if="row.revision > 1"> · 最近修改 {{ row.updatedBy }} {{ weeklyTime(row.updatedAt) }}</span></p></template>
                <p v-else class="pd-weekly-meta">截止 {{ weeklyTime(row.deadline) }}（北京时间）</p>
              </article>
            </template>
          </div>
        </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
  <UnsavedChangesDialog :open="confirmDiscard" appearance="dev-management" message="周报尚未提交，放弃后正文和待提交附件将不保留。" @cancel="confirmDiscard = false; pendingLeave = null" @confirm="discard" />
  <UnsavedChangesDialog :open="Boolean(deleteTarget)" appearance="dev-management" title="删除周报" :message="`确认删除${deleteTarget?.weekStart || ''}周报？删除后将重新判断该周提交状态，操作记录继续保留。`" confirm-text="确认删除" :busy="busy" @cancel="deleteTarget = null" @confirm="confirmDelete" />
</template>

<style scoped src="./project-controls.css"></style>

<style scoped>
.pd-weekly-layer { position: fixed; inset: 0; z-index: 1900; display: flex; align-items: center; justify-content: center; padding: 16px; background: rgb(15 23 42 / 42%); --pd-filter-menu-z-index: 1901; }
.pd-weekly-dialog { width: min(960px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: calc(100dvh - 32px); display: flex; flex-direction: column; }
.pd-weekly-embedded, .pd-weekly-panel { min-width: 0; height: 100%; }
.pd-weekly-panel { display: flex; flex-direction: column; }
.pd-weekly-body { overflow: auto; min-height: 0; flex: 1; padding: 20px; display: flex; flex-direction: column; gap: 16px; }
.pd-weekly-body > .pd-primary-button { align-self: flex-start; }
.pd-weekly-body > * { flex-shrink: 0; }
.pd-form-field { display: flex; min-width: 0; flex-direction: column; gap: 6px; color: var(--pd-text-muted, #64748b); font-size: 12px; }
.pd-text-button { padding: 0 8px; }
button:disabled { cursor: not-allowed; opacity: .6; }
button:focus-visible { outline: 2px solid var(--pd-primary, #246bfe); outline-offset: 2px; }
.pd-weekly-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pd-weekly-actions small, .pd-weekly-meta { color: var(--pd-text-muted, #64748b); font-size: 12px; line-height: 1.6; }
.pd-weekly-notice { border-radius: 8px; padding: 12px 14px; background: var(--pd-surface-muted, #f8fafc); color: var(--pd-text-muted, #64748b); font-size: 13px; }
.pd-weekly-editor { display: grid; gap: 14px; padding-bottom: 20px; border-bottom: 1px solid var(--pd-border, #e2e8f0); }
.pd-weekly-files { list-style: none; padding: 0; margin: 0; display: grid; gap: 6px; }
.pd-weekly-files li { display: flex; align-items: center; gap: 8px; min-width: 0; font-size: 13px; overflow-wrap: anywhere; }
.pd-weekly-record { border: 1px solid var(--pd-border, #e2e8f0); border-radius: 10px; padding: 16px; }
.pd-weekly-record:focus-visible { outline: 2px solid var(--pd-primary, #246bfe); outline-offset: 2px; }
.pd-weekly-record > header, .pd-weekly-history-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; font-size: 13px; }
.pd-weekly-record > header .pd-weekly-actions { margin-left: auto; }
.pd-weekly-history-heading h3, .pd-weekly-meta { margin: 0; }
.pd-weekly-history-heading small { color: var(--pd-text-muted, #64748b); }
.pd-weekly-record .pd-weekly-meta { margin-top: 10px; }
.pd-weekly-overdue, .pd-weekly-error { color: var(--pd-danger-text, #b91c1c); }
.pd-weekly-error { margin: 0; font-size: 13px; }
</style>
