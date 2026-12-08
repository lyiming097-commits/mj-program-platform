<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { PlatformImagePreviewDialog } from '@platform-ui';
import { loadWorkLogReview, reviewWorkLog } from './crm-api_web.js';

const props = defineProps({
  employeeUserId: { type: String, required: true },
  workDate: { type: String, required: true },
  modelValue: { type: String, default: '' },
  editable: Boolean,
  busy: Boolean,
  revision: { type: String, default: '0' },
  reviewEnabled: Boolean,
  nextEnabled: Boolean,
  evidenceOnly: Boolean,
  reloadLog: { type: Function, default: null },
});
const emit = defineEmits(['update:modelValue', 'reviewed', 'busy-change', 'dirty-change', 'photo-preview-change']);
const context = ref(null);
const loading = ref(false);
const error = ref('');
const saving = ref(false);
const note = ref('');
const decision = ref('');
const revisionConflict = ref(false);
const showExplanation = ref(props.editable || Boolean(props.modelValue));
const explanationError = ref('');
const explanationInput = ref(null);
const photoPreviewSource = ref('');
let photoReturnFocus = null;
let explanationDraft = props.modelValue;
let serial = 0;
const targetKey = computed(() => `${props.employeeUserId}:${props.workDate}`);
const disabled = computed(() => props.busy || saving.value || loading.value);
const canReview = computed(() => props.reviewEnabled && context.value?.canReview && context.value?.submitted);
const canReviewLog = computed(() => canReview.value && ['pending', 'returned'].includes(context.value?.reviewStatus));
const canReviewAttendance = computed(() => canReview.value && needsDecision.value);
const needsDecision = computed(() => context.value?.systemIsAbnormal);
const explanationOpen = computed(() => showExplanation.value || Boolean(props.modelValue));
function setExplanation(enabled) {
  if (!props.editable || disabled.value || !context.value?.canEditExplanation) return;
  showExplanation.value = enabled;
  explanationError.value = '';
  if (!enabled) { explanationDraft = props.modelValue; emit('update:modelValue', ''); }
  else emit('update:modelValue', explanationDraft);
}
function validateExplanation() {
  if (props.evidenceOnly) return true;
  explanationError.value = props.editable && context.value?.canEditExplanation && explanationOpen.value && !props.modelValue.trim() ? '请填写情况说明' : '';
  if (explanationError.value) explanationInput.value?.focus();
  return !explanationError.value;
}
function punchResult(punch) {
  return ({ Normal: '正常', Late: '迟到', Early: '早退', SeriousLate: '严重迟到', Absenteeism: '旷工', NotSigned: '缺卡' })[punch.label] || punch.label || '—';
}
function isOutsidePunch(punch) {
  return punch.attendanceType === 'outside' || punch.attendanceTypeLabel === '外勤';
}
function openPhotoPreview(source, trigger) {
  photoReturnFocus = trigger;
  photoPreviewSource.value = source;
  emit('photo-preview-change', true);
}
function closePhotoPreview() {
  photoPreviewSource.value = '';
  emit('photo-preview-change', false);
  const trigger = photoReturnFocus;
  photoReturnFocus = null;
  if (trigger) nextTick(() => { if (trigger.isConnected) trigger.focus({ preventScroll: true }); });
}
const stateClass = computed(() => {
  const status = context.value?.attendanceStatus;
  if (status === 'pending' || status === 'confirmed_abnormal') return 'border-rose-200 bg-rose-50 text-rose-700';
  if (status === 'confirmed_normal' || status === 'normal') return 'border-emerald-200 bg-emerald-50 text-emerald-700';
  return 'border-slate-200 bg-slate-50 text-slate-600';
});
const changed = computed(() => Boolean(note.value.trim() || decision.value));
watch(changed, value => emit('dirty-change', value));
watch(saving, value => emit('busy-change', value), { flush: 'sync' });
function discardReviewDraft() {
  note.value = '';
  decision.value = '';
  error.value = '';
}

function dateTime(value) {
  if (!value) return '';
  return new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(value));
}
async function reload() {
  const id = ++serial;
  loading.value = true;
  error.value = '';
  context.value = null;
  try {
    const data = await loadWorkLogReview(props.employeeUserId, props.workDate);
    if (id !== serial) return;
    context.value = data;
  } catch (failure) {
    if (id === serial) error.value = failure.message || '考勤与审批信息加载失败';
  } finally {
    if (id === serial) loading.value = false;
  }
}
async function reloadReview() {
  if (!revisionConflict.value) return reload();
  const revision = props.revision;
  loading.value = true;
  try {
    await props.reloadLog();
    revisionConflict.value = false;
    await nextTick();
    if (revision === props.revision) await reload();
  } catch (failure) {
    loading.value = false;
    error.value = failure.message || '日志重新加载失败，请重试';
  }
}
async function act(action, next = false) {
  if (disabled.value || revisionConflict.value || !canReview.value) return;
  if (action === 'return' && !note.value.trim()) {
    error.value = '请填写退回补充的原因';
    return;
  }
  if (action !== 'return' && context.value.attendanceStatus === 'pending' && !decision.value) {
    error.value = '请选择当天的考勤结论';
    return;
  }
  saving.value = true;
  error.value = '';
  try {
    await reviewWorkLog(props.employeeUserId, props.workDate, {
      action, revision: props.revision, reviewRevision: context.value.reviewRevision,
      attendanceVersion: context.value.attendanceVersion, note: note.value,
      attendanceDecision: action === 'return' ? '' : decision.value,
    });
    note.value = '';
    decision.value = '';
    await reload();
    saving.value = false;
    emit('reviewed', { next });
  } catch (failure) {
    revisionConflict.value = Boolean(props.reloadLog && failure?.status === 409);
    error.value = failure.message || '审批未完成，请重试';
  } finally {
    saving.value = false;
  }
}
watch(targetKey, () => {
  closePhotoPreview();
  note.value = '';
  decision.value = '';
  revisionConflict.value = false;
  showExplanation.value = props.editable || Boolean(props.modelValue);
  explanationDraft = props.modelValue;
  explanationError.value = '';
}, { flush: 'sync' });
watch(() => [targetKey.value, props.revision], reload, { immediate: true });
onBeforeUnmount(() => { serial += 1; emit('busy-change', false); emit('dirty-change', false); emit('photo-preview-change', false); });
defineExpose({ hasPendingChanges: () => saving.value || changed.value, discardReviewDraft, validateExplanation });
</script>

<template>
  <section class="rounded-lg border border-slate-200 bg-white" :aria-label="evidenceOnly ? '打卡依据' : '情况说明'" data-testid="crm.work-log.attendance" :inert="Boolean(photoPreviewSource)">
    <header class="flex flex-wrap items-center gap-2 border-b border-slate-100 px-4 py-3">
      <h3 class="text-sm font-semibold text-slate-900">{{ evidenceOnly ? '打卡依据' : '情况说明' }}</h3>
      <template v-if="!evidenceOnly">
        <span v-if="context?.canViewAttendance" class="rounded border px-2 py-0.5 text-xs font-medium" :class="stateClass">{{ context.attendanceStatusLabel }}</span>
        <span v-if="context && !evidenceOnly" class="ml-auto text-xs text-slate-500">日志：{{ context.reviewStatusLabel }}</span>
      </template>
    </header>
    <div class="space-y-3 p-4">
      <p v-if="loading" class="text-xs text-slate-500" role="status">{{ evidenceOnly ? '正在加载打卡依据…' : '正在加载考勤与审批信息…' }}</p>
      <div v-if="error" class="flex items-center justify-between gap-2 rounded-md bg-rose-50 p-3 text-xs text-rose-700" role="alert">
        <span>{{ evidenceOnly ? '打卡依据加载失败' : error }}</span><button type="button" class="shrink-0 underline" :disabled="disabled" @click="reloadReview">重新加载</button>
      </div>
      <template v-if="context">
        <div v-if="context.canViewAttendance" class="attendance-evidence">
          <h4 v-if="!evidenceOnly">打卡依据</h4>
          <div class="attendance-table-scroll" role="region" aria-label="打卡依据子表单" tabindex="0">
            <table class="attendance-table" aria-label="打卡依据">
              <colgroup><col class="attendance-index-col" /><col class="attendance-time-col" /><col class="attendance-type-col" /><col class="attendance-result-col" /><col /></colgroup>
              <thead><tr><th scope="col">序号</th><th scope="col">时间</th><th scope="col">类型</th><th scope="col">结果</th><th scope="col">地点与说明</th></tr></thead>
              <tbody>
                <tr v-for="(punch,index) in context.punches" :key="punch.id || punch.recordId || index">
                  <td>{{ index + 1 }}</td><td>{{ punch.time || punch.actualCheckTime || '—' }}</td><td>{{ punch.checkTypeLabel || punch.checkType || '—' }}<span v-if="punch.attendanceTypeLabel"> · {{ punch.attendanceTypeLabel }}</span></td><td>{{ punchResult(punch) }}</td>
                  <td class="attendance-evidence-detail">
                    <div :class="{ 'attendance-outside-detail': isOutsidePunch(punch) }">
                      <template v-if="isOutsidePunch(punch)">
                        <button v-if="punch.outsidePhotoUrl" type="button" class="attendance-photo-thumb" aria-label="查看外勤打卡照片" title="查看考勤图片" @click="openPhotoPreview(punch.outsidePhotoUrl, $event.currentTarget)">
                          <img :src="punch.outsidePhotoUrl" alt="外勤打卡照片" loading="lazy" />
                        </button>
                        <span v-else class="attendance-photo-empty">暂无照片</span>
                      </template>
                      <div class="attendance-location-copy">
                        <p>{{ punch.outsideAddress || '—' }}</p>
                        <p v-if="punch.outsideRemark" class="attendance-location-remark">{{ punch.outsideRemark }}</p>
                      </div>
                    </div>
                  </td>
                </tr>
                <tr v-for="(leave,index) in context.leaves" :key="`leave-${leave.id || index}`"><td>{{ (context.punches?.length || 0) + index + 1 }}</td><td>{{ leave.startTime }} 至 {{ leave.endTime }}</td><td>请假</td><td>{{ leave.leaveCode || '—' }}</td><td>—</td></tr>
                <tr v-if="!context.punches?.length && !context.leaves?.length"><td colspan="5" class="text-slate-400">当日暂无打卡或请假记录</td></tr>
              </tbody>
            </table>
          </div>
        </div>
        <template v-if="!evidenceOnly">
        <p v-if="context.systemIsAbnormal" class="text-xs leading-5 text-rose-700">系统提示：当天无有效拜访，且公司考勤与请假未覆盖要求时段。外勤打卡的“正常”标签不代表当天考勤已核实。</p>
        <p v-else-if="context.attendanceStatus === 'unchecked'" class="text-xs leading-5 text-slate-500">当天考勤尚未完成系统核对。有外勤、漏打卡或其他特殊情况，可提前说明；后续核对会关联这份日志。</p>
        <p v-if="context.attendanceReviewedBy" class="text-xs text-slate-500">考勤确认：{{ context.attendanceReviewedBy }}<span v-if="context.attendanceReviewerRole === 'system'">（系统处理）</span> · {{ dateTime(context.attendanceReviewedAt) }}</p>
        <p v-if="context.changedAfterReview" class="rounded-md bg-amber-50 p-3 text-xs leading-5 text-amber-800">日志在审批后有更新，重新提交后需再次审批。原审批版本已留存。</p>
        <p v-if="context.reviewNote" class="rounded-md bg-slate-50 p-3 text-sm leading-6 text-slate-700">{{ context.reviewStatus === 'returned' ? '退回原因' : '上次审批意见' }}：{{ context.reviewNote }}</p>
        <fieldset class="attendance-explanation-choice" :disabled="!editable || disabled || !context.canEditExplanation">
          <legend>情况说明</legend>
          <label><input type="radio" :name="`explanation-${targetKey}`" :checked="explanationOpen" @change="setExplanation(true)" />有</label>
          <label><input type="radio" :name="`explanation-${targetKey}`" :checked="!explanationOpen" @change="setExplanation(false)" />无</label>
        </fieldset>
        <label v-if="explanationOpen" class="block space-y-2">
          <span class="block text-xs font-medium text-slate-900">说明内容<span class="text-red-600"> *</span></span>
          <textarea ref="explanationInput" :value="modelValue" class="min-h-24 w-full resize-y rounded-md border border-slate-200 bg-white px-3 py-2 text-sm leading-6 text-slate-800 disabled:bg-slate-50" :disabled="!editable || disabled || !context.canEditExplanation" :required="editable && context.canEditExplanation" :aria-invalid="!!explanationError" :aria-describedby="explanationError ? 'worklog-explanation-error' : undefined" placeholder="说明当前考勤报废情况，如无异常可不说明" aria-label="情况说明内容" data-ai-field="work-log.attendance-explanation" @input="explanationError = ''; emit('update:modelValue', $event.target.value)" />
          <span v-if="explanationError" id="worklog-explanation-error" role="alert" class="text-xs text-red-600">{{ explanationError }}</span>
          <span v-if="!editable && !modelValue" class="block text-xs text-slate-400">销售尚未填写特殊情况说明</span>
          <span v-if="editable && !context.canEditExplanation" class="block text-xs text-amber-700">该日期的考勤说明已锁定，其他日志内容仍可编辑。</span>
        </label>
        <p v-if="context.legacyRemark && context.legacyRemark !== modelValue" class="whitespace-pre-wrap rounded-md bg-slate-50 p-3 text-xs leading-5 text-slate-600">原异常管理说明：{{ context.legacyRemark }}</p>
        <div v-if="canReviewLog || canReviewAttendance" class="space-y-3 border-t border-slate-200 pt-4">
          <fieldset v-if="needsDecision" :disabled="disabled">
            <legend class="mb-2 text-xs font-medium text-slate-600">当天考勤结论</legend>
            <div class="flex flex-wrap gap-4 text-sm text-slate-700">
              <label class="inline-flex items-center gap-2"><input v-model="decision" type="radio" value="confirmed_normal" :name="`attendance-decision-${targetKey}`" />确认非异常</label>
              <label class="inline-flex items-center gap-2"><input v-model="decision" type="radio" value="confirmed_abnormal" :name="`attendance-decision-${targetKey}`" />确认异常</label>
            </div>
          </fieldset>
          <label class="block space-y-2"><span class="block text-xs font-medium text-slate-600">审批意见（退回时必填）</span><textarea v-model="note" aria-label="审批意见" class="min-h-20 w-full rounded-md border border-slate-200 px-3 py-2 text-sm" :disabled="disabled" placeholder="填写处理意见或需要补充的内容" /></label>
          <div class="flex flex-wrap justify-end gap-2">
            <button v-if="canReviewLog" type="button" class="h-9 rounded-md border border-slate-200 px-3 text-xs font-medium text-slate-700 disabled:opacity-50" :disabled="disabled || revisionConflict" @click="act('return')">退回补充</button>
            <button v-if="canReviewAttendance && !canReviewLog" type="button" class="h-9 rounded-md bg-blue-600 px-3 text-xs font-medium text-white disabled:opacity-50" :disabled="disabled || revisionConflict || !decision" @click="act('attendance', nextEnabled)">{{ saving ? '处理中…' : '保存考勤结论' }}</button>
            <button v-if="canReviewLog" type="button" class="h-9 rounded-md bg-blue-600 px-3 text-xs font-medium text-white disabled:opacity-50" :disabled="disabled || revisionConflict" data-ai-action="work-log.review.approve" @click="act('approve', nextEnabled)">{{ saving ? '处理中…' : nextEnabled ? '审批并查看下一条' : '通过日志' }}</button>
          </div>
        </div>
        <p v-else-if="reviewEnabled && !context.submitted" class="rounded-md bg-amber-50 p-3 text-xs leading-5 text-amber-800">当天日志尚未提交，请销售补充并提交后处理。</p>
        <p v-else-if="reviewEnabled && !context.canReview" class="text-xs text-slate-500">当前账号可查看，审批需由该人员的组长、主管或有权限的管理员处理。</p>
        </template>
      </template>
    </div>
    <PlatformImagePreviewDialog :open="Boolean(photoPreviewSource)" :source="photoPreviewSource" @close="closePhotoPreview" />
  </section>
</template>

<style scoped>
.attendance-evidence { display:grid; gap:8px; }
.attendance-evidence h4,.attendance-explanation-choice legend { color:var(--mj-text,#0f172a); font-size:13px; font-weight:600; }
.attendance-table-scroll { overflow:auto; border:1px solid var(--worklog-border,#e2e8f0); border-radius:var(--worklog-control-radius,8px); }
.attendance-table { width:100%; min-width:520px; table-layout:fixed; border-collapse:collapse; font-size:12px; color:var(--mj-text,#0f172a); }
.attendance-index-col { width:48px; }
.attendance-time-col { width:20%; }
.attendance-type-col { width:17%; }
.attendance-result-col { width:72px; }
.attendance-table th,.attendance-table td { padding:8px; border-right:1px solid var(--worklog-border,#e2e8f0); border-bottom:1px solid var(--worklog-border,#e2e8f0); text-align:center; overflow-wrap:anywhere; }
.attendance-table th { background:var(--worklog-soft,#f8fafc); font-weight:600; }
.attendance-table tr > :last-child { border-right:0; }
.attendance-table tbody tr:last-child > * { border-bottom:0; }
.attendance-table tbody tr:hover { background:var(--mj-primary-soft,#eff6ff); }
.attendance-table .attendance-evidence-detail { text-align:left; white-space:pre-wrap; }
.attendance-outside-detail { --attendance-photo-size:48px; display:grid; grid-template-columns:var(--attendance-photo-size) minmax(0,1fr); align-items:start; gap:8px; }
.attendance-photo-thumb,.attendance-photo-empty { width:var(--attendance-photo-size); aspect-ratio:1; overflow:hidden; border:1px solid var(--worklog-border,#e2e8f0); border-radius:6px; background:var(--worklog-soft,#f8fafc); }
.attendance-photo-thumb { padding:0; cursor:zoom-in; transition:border-color 150ms; }
.attendance-photo-thumb:hover { border-color:var(--worklog-accent,#2563eb); }
.attendance-photo-thumb:focus-visible { outline:2px solid var(--worklog-accent,#2563eb); outline-offset:2px; }
.attendance-photo-thumb img { display:block; width:100%; height:100%; object-fit:cover; }
.attendance-photo-empty { display:flex; align-items:center; justify-content:center; color:var(--mj-text-muted,#64748b); font-size:11px; }
.attendance-location-copy { min-width:0; line-height:1.5; }
.attendance-location-remark { margin-top:4px; color:var(--mj-text-secondary,#475569); }
.attendance-explanation-choice { display:flex; gap:16px; align-items:center; font-size:13px; min-height:36px; }
.attendance-explanation-choice legend { float:left; margin-right:20px; }
.attendance-explanation-choice label { display:inline-flex; align-items:center; gap:6px; cursor:pointer; }
.attendance-explanation-choice input { accent-color:var(--worklog-accent,#2563eb); }
</style>
