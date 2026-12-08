<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch } from 'vue';
import { CheckCheck, ChevronRight, ExternalLink, LoaderCircle } from '@lucide/vue';
import { loadWorkLog, markWorkLogReportRead } from './crm-api_web.js';
import CrmWorkLogComments from './CrmWorkLogComments_web.vue';
import { worklogPlainText } from './worklog-rich-text_web.js';
import { gainContentText } from './worklog-entry_web.js';
import { dateTime, logKey } from './worklog-workbench_web.js';

const Attendance = defineAsyncComponent(() => import('./CrmWorkLogAttendance_web.vue'));
const props = defineProps({
  row: { type: Object, default: null }, currentUserId: { type: String, default: '' },
  hasNext: Boolean, reviewEnabled: Boolean,
});
const emit = defineEmits(['open-log', 'changed', 'next', 'reviewed', 'photo-preview-change']);
const detail = ref(null), loading = ref(false), error = ref(''), actionError = ref(''), saving = ref(false), comments = ref(null);
const attendance = ref(null), attendanceBusy = ref(false);
const busy = computed(() => saving.value || attendanceBusy.value || Boolean(comments.value?.busy));
let sequence = 0;
const target = computed(() => detail.value?.reportTargets?.find(person => person.userId === props.currentUserId));
const activities = computed(() => [
  ...(detail.value?.customerItems ?? detail.value?.visitItems ?? []).map(item => ({ ...item, activityLabel: '线下拜访' })),
  ...(detail.value?.onlineItems || []).map(item => ({ ...item, activityLabel: '线上交流' })),
]);
async function readLog() {
  const id = sequence;
  const result = await loadWorkLog(props.row.employeeUserId, props.row.workDate);
  if (id !== sequence) return;
  if (!result.item) throw new Error('日志不存在或当前账号无权查看。');
  if (props.reviewEnabled && !result.item.submitted) throw new Error('日志当前未提交，请刷新待审核列表。');
  detail.value = { ...result.item, revision: String(result.item.revision || result.revision || '0') };
}
async function load() {
  const id = ++sequence;
  detail.value = null; error.value = ''; actionError.value = '';
  if (!props.row) { loading.value = false; return; }
  loading.value = true;
  try {
    await readLog();
  } catch (failure) { if (id === sequence) error.value = failure?.message || '日志读取失败，请重试'; }
  finally { if (id === sequence) loading.value = false; }
}
async function markRead() {
  if (!target.value || saving.value || comments.value?.busy) return;
  saving.value = true; actionError.value = '';
  const id = sequence;
  try {
    const result = await markWorkLogReportRead(props.row.employeeUserId, props.row.workDate, target.value.userId, target.value.revision);
    if (id !== sequence) return;
    Object.assign(target.value, result.item);
    emit('changed', { key: logKey(props.row), currentViewerUnread: false, unread: false });
  } catch (failure) { if (id === sequence) actionError.value = failure?.message || '标记已阅失败，请重试'; }
  finally { if (id === sequence) saving.value = false; }
}
watch(() => props.row ? logKey(props.row) : '', load, { immediate: true });
onBeforeUnmount(() => { sequence += 1; });
defineExpose({
  hasPendingChanges: () => Boolean(comments.value?.dirty || attendance.value?.hasPendingChanges?.()),
  isBusy: () => busy.value,
  discard() { comments.value?.discardDraft?.(); attendance.value?.discardReviewDraft?.(); },
  refresh: load,
});
</script>

<template>
  <section class="wl-review" :aria-label="reviewEnabled ? '日志审核详情' : '日志审阅详情'">
    <header class="wl-review-header">
      <div><strong>{{ row?.employeeName || '日志详情' }}</strong><span v-if="row">{{ row.workDate }}</span></div>
      <button v-if="row" type="button" class="wl-button" :disabled="busy" @click="emit('open-log', row, $event)"><ExternalLink :size="14" />完整日志</button>
    </header>
    <div class="wl-review-scroll" :aria-busy="loading">
      <p v-if="!row" class="wl-empty">选择左侧日志，查看内容并留下批注</p>
      <p v-else-if="loading" role="status" class="wl-empty"><LoaderCircle class="animate-spin" :size="18" />正在读取日志…</p>
      <p v-else-if="error" role="alert" class="wl-error">{{ error }} <button type="button" class="wl-link" @click="load">重试</button></p>
      <template v-else-if="detail">
        <section class="wl-review-content" :aria-label="reviewEnabled ? '待审日志内容' : '上报日志内容'">
          <h3>销售活动 <span>({{ activities.length }})</span></h3>
          <p v-if="!activities.length" class="wl-muted">暂无销售活动</p>
          <article v-for="(item, index) in activities" :key="`${item.activityLabel}:${item.id || index}`" class="wl-review-activity">
            <div class="wl-review-activity-title"><span class="wl-badge">{{ item.activityLabel }}</span><strong>{{ item.customerName || '未关联客户' }}</strong></div>
            <dl>
              <template v-if="item.purpose"><dt>目的</dt><dd>{{ item.purpose }}</dd></template>
              <template v-if="item.entryDetails?.contacts?.length"><dt>联系人</dt><dd>{{ item.entryDetails.contacts.map(person => [person.name, person.position || person.department].filter(Boolean).join(' · ')).join('、') }}</dd></template>
              <template v-if="item.discoveries || item.result"><dt>结果</dt><dd>{{ item.discoveries || item.result }}</dd></template>
              <template v-if="item.problems"><dt>问题</dt><dd>{{ item.problems }}</dd></template>
              <template v-if="item.nextActions"><dt>下一步</dt><dd>{{ item.nextActions }}</dd></template>
              <template v-if="item.entryDetails?.otherContent || item.content"><dt>补充</dt><dd>{{ worklogPlainText(item.entryDetails?.otherContent || item.content) }}</dd></template>
            </dl>
            <p v-for="(gain, gainIndex) in item.entryDetails?.gains || []" :key="gain.id || gainIndex" class="wl-review-gain"><span>{{ gain.type }}</span>{{ worklogPlainText(gainContentText(gain)) }}</p>
            <p v-if="item.pendingSourceVisit" class="wl-muted">本次提交后新增的打卡</p>
          </article>
          <h3 class="wl-review-note-title">当日小记</h3>
          <p class="wl-review-note">{{ worklogPlainText(detail.otherText) || '未填写' }}</p>
          <p v-if="detail.submittedAt" class="wl-muted">提交于 {{ dateTime(detail.submittedAt) }}</p>
        </section>
        <Attendance v-if="reviewEnabled" ref="attendance" :key="logKey(row)"
          :employee-user-id="row.employeeUserId" :work-date="row.workDate" :revision="detail.revision"
          :model-value="detail.attendanceExplanation || ''" :busy="saving || Boolean(comments?.busy)" :reload-log="readLog" review-enabled
          @busy-change="attendanceBusy = $event" @photo-preview-change="emit('photo-preview-change', $event)"
          @reviewed="emit('reviewed')" />
        <CrmWorkLogComments v-if="detail.submitted" ref="comments" :key="logKey(row)" :employee-user-id="row.employeeUserId"
          :employee-name="row.employeeName" :work-date="row.workDate" :revision="detail.revision"
          :report-targets="detail.reportTargets || []" :busy="saving || attendanceBusy" @published="emit('changed', { key: logKey(row) })" />
      </template>
    </div>
    <footer v-if="row && !reviewEnabled" class="wl-review-footer">
      <p v-if="actionError" role="alert" class="wl-error">{{ actionError }}</p>
      <div>
        <span v-if="target?.readAt" class="wl-read"><CheckCheck :size="15" />已阅 · {{ dateTime(target.readAt) }}</span>
        <button v-else-if="target" type="button" class="wl-button wl-button-primary" :disabled="saving || comments?.busy" @click="markRead"><CheckCheck :size="15" />{{ saving ? '处理中…' : '标记已阅' }}</button>
        <button type="button" class="wl-button" :disabled="!hasNext || saving || comments?.busy" @click="emit('next')">下一条<ChevronRight :size="15" /></button>
      </div>
    </footer>
  </section>
</template>

<style scoped>
.wl-review { display:flex; flex-direction:column; min-width:0; min-height:0; overflow:hidden; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; background:white; }
.wl-review-header { display:flex; align-items:center; justify-content:space-between; gap:12px; min-height:56px; padding:12px 16px; border-bottom:1px solid var(--mj-border,#e2e8f0); }
.wl-review-header > div { display:flex; flex-wrap:wrap; align-items:center; gap:10px; }
.wl-review-header strong { font-size:15px; color:var(--mj-text,#0f172a); }
.wl-review-header span,.wl-muted { font-size:12px; color:var(--mj-muted,#64748b); }
.wl-review-scroll { flex:1; min-height:0; overflow-y:auto; padding:12px; display:flex; flex-direction:column; gap:12px; background:var(--mj-surface-soft,#f8fafc); }
.wl-review-content { padding:14px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; background:white; }
.wl-review-content h3 { margin:0 0 10px; font-size:13px; font-weight:600; color:var(--mj-text,#0f172a); }
.wl-review-content h3 span { color:var(--mj-muted,#64748b); font-weight:400; }
.wl-review-activity { padding:12px 0; border-bottom:1px solid var(--mj-border,#e2e8f0); }
.wl-review-activity:last-child { border-bottom:0; }
.wl-review-activity-title { display:flex; flex-wrap:wrap; align-items:center; gap:8px; font-size:13px; }
.wl-badge { border-radius:4px; padding:2px 6px; font-size:11px; color:var(--mj-primary,#2563eb); background:var(--mj-primary-soft,#eff6ff); }
.wl-review-activity dl { display:grid; grid-template-columns:42px minmax(0,1fr); gap:6px 8px; margin-top:10px; font-size:13px; line-height:1.7; }
.wl-review-activity dt { color:var(--mj-muted,#64748b); }
.wl-review-activity dd,.wl-review-note { white-space:pre-wrap; overflow-wrap:anywhere; color:var(--mj-text-secondary,#475569); font-size:13px; line-height:1.8; }
.wl-review-gain { margin-top:8px; white-space:pre-wrap; font-size:13px; }
.wl-review-gain span { margin-right:8px; color:var(--mj-muted,#64748b); }
.wl-review-content .wl-review-note-title { margin-top:16px; }
.wl-review-footer { padding:10px 12px; border-top:1px solid var(--mj-border,#e2e8f0); }
.wl-review-footer > div { display:flex; align-items:center; justify-content:flex-end; gap:10px; }
.wl-read { display:flex; gap:6px; align-items:center; margin-right:auto; color:var(--mj-success,#047857); font-size:12px; }
.wl-empty { display:flex; align-items:center; justify-content:center; gap:8px; flex:1; padding:36px 12px; font-size:13px; color:var(--mj-muted,#64748b); }
.wl-error { font-size:13px; color:var(--mj-danger,#dc2626); }
.wl-link { color:var(--mj-primary,#2563eb); }
.wl-button,:deep(.worklog-secondary-button),:deep(.worklog-primary-button) { display:inline-flex; flex-shrink:0; align-items:center; justify-content:center; gap:6px; min-height:32px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; padding:0 10px; color:var(--mj-text-secondary,#475569); background:white; font-size:12px; }
.wl-button-primary,:deep(.worklog-primary-button) { border-color:var(--mj-primary,#2563eb); background:var(--mj-primary,#2563eb); color:white; }
.wl-button:hover:not(:disabled) { filter:brightness(.97); }
button:disabled { opacity:.5; cursor:not-allowed; }
:deep(.worklog-textarea) { min-height:76px; padding:8px 10px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; font-size:13px; color:var(--mj-text,#0f172a); }
:deep(.worklog-comment-table-frame) { overflow-x:auto; }
:deep(.worklog-comment-table) { min-width:580px; }
</style>
