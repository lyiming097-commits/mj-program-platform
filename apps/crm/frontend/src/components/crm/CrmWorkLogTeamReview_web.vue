<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { PlatformRichTextEditor } from '@platform-ui';
import { worklogRichText } from './worklog-rich-text_web.js';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import CrmWorkLogAttendance from './CrmWorkLogAttendance_web.vue';
import { loadWorkLog, loadWorkLogReviewQueue, downloadWorkLogAttachment } from './crm-api_web.js';
import { matchesEmployeeSearch } from './employee-search.js';

const props = defineProps({ year: Number, month: Number });
const emit = defineEmits(['open-log', 'loaded']);
const items = ref([]);
const people = ref([]);
const canReviewTeam = ref(false);
const loading = ref(false);
const error = ref('');
const selectedKey = ref('');
const keyword = ref('');
const filter = ref('pending');
const detail = ref(null);
const activities = computed(() => [
  ...(detail.value?.customerItems ?? detail.value?.visitItems ?? []).map(row => ({ ...row, activityLabel: '线下拜访' })),
  ...(detail.value?.onlineItems || []).map(row => ({ ...row, activityLabel: '线上交流' })),
]);
const detailLoading = ref(false);
const detailError = ref('');
const reviewBusy = ref(false);
const reviewDirty = ref(false);
const attendanceRef = ref(null);
const success = ref('');
const confirmOpen = ref(false);
let pendingAction = null;
let queueSerial = 0;
let detailSerial = 0;
const keyOf = row => `${row.employeeUserId}:${row.workDate}`;
const selected = computed(() => items.value.find(row => keyOf(row) === selectedKey.value));
const filters = computed(() => [
  { id: 'pending', label: '待处理', count: items.value.filter(row => row.needsReview).length },
  { id: 'missing', label: '未交日志', count: items.value.filter(row => row.missingLog).length },
  { id: 'returned', label: '退回补充', count: items.value.filter(row => row.reviewStatus === 'returned').length },
  { id: 'approved', label: '已审批', count: items.value.filter(row => row.reviewStatus === 'approved').length },
  { id: 'all', label: '全部', count: items.value.length },
]);
const filtered = computed(() => items.value.filter(row => {
  if (filter.value === 'pending' && !row.needsReview) return false;
  if (filter.value === 'missing' && !row.missingLog) return false;
  if (filter.value === 'returned' && row.reviewStatus !== 'returned') return false;
  if (filter.value === 'approved' && row.reviewStatus !== 'approved') return false;
  const text = keyword.value.trim();
  if (!text) return true;
  const person = people.value.find(person => person.userId === row.employeeUserId) || {};
  return matchesEmployeeSearch(text, { ...person, userId: row.employeeUserId, name: row.employeeName })
    || row.departments.some(department => department.name.toLowerCase().includes(text.toLowerCase()))
    || row.workDate.includes(text);
}));
function requestLeave(action) {
  if (reviewBusy.value) return;
  if (reviewDirty.value) { pendingAction = action; confirmOpen.value = true; }
  else action();
}
function confirmLeave() {
  const action = pendingAction;
  pendingAction = null;
  confirmOpen.value = false;
  reviewDirty.value = false;
  attendanceRef.value?.discardReviewDraft?.();
  action?.();
}
async function refresh() {
  const id = ++queueSerial;
  loading.value = true;
  error.value = '';
  try {
    const result = await loadWorkLogReviewQueue({ year: props.year, month: props.month, includeSubmissionPolicy: true });
    if (id !== queueSerial) return;
    items.value = result.items || [];
    people.value = result.people || [];
    canReviewTeam.value = Boolean(result.canReviewTeam);
    if (!filtered.value.some(row => keyOf(row) === selectedKey.value)) {
      selectedKey.value = filtered.value[0] ? keyOf(filtered.value[0]) : '';
    }
    emit('loaded', { canReviewTeam: canReviewTeam.value });
  } catch (failure) {
    if (id === queueSerial) error.value = failure.message || '团队待办加载失败';
  } finally {
    if (id === queueSerial) loading.value = false;
  }
}
function select(row) {
  if (selectedKey.value === keyOf(row)) return;
  requestLeave(() => { selectedKey.value = keyOf(row); success.value = ''; });
}
function changeFilter(id) {
  requestLeave(() => {
    filter.value = id;
    if (!filtered.value.some(row => keyOf(row) === selectedKey.value)) selectedKey.value = filtered.value[0] ? keyOf(filtered.value[0]) : '';
  });
}
async function loadDetail() {
  const id = ++detailSerial;
  detail.value = null;
  detailError.value = '';
  const row = selected.value;
  if (!row) { detailLoading.value = false; return; }
  detailLoading.value = true;
  try {
    const result = await loadWorkLog(row.employeeUserId, row.workDate);
    if (id === detailSerial) detail.value = { ...result.item, revision: result.revision };
  } catch (failure) {
    if (id === detailSerial) detailError.value = failure.message || '当天日志加载失败';
  } finally { if (id === detailSerial) detailLoading.value = false; }
}
async function reviewed({ next }) {
  const previousKey = selectedKey.value;
  const previousIndex = filtered.value.findIndex(row => keyOf(row) === previousKey);
  await refresh();
  if (next) {
    const remaining = filtered.value.filter(row => keyOf(row) !== previousKey);
    const row = remaining[Math.max(0, Math.min(previousIndex, remaining.length - 1))];
    selectedKey.value = row ? keyOf(row) : '';
    success.value = row ? '已处理，已打开下一条' : '当前筛选下的待办已处理完成';
  } else {
    success.value = '处理结果已保存';
    await loadDetail();
  }
}
async function download(attachment) {
  try {
    const file = await downloadWorkLogAttachment(selected.value.employeeUserId, selected.value.workDate, attachment.id);
    const url = URL.createObjectURL(file.blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = file.filename;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (failure) { detailError.value = failure.message || '附件下载失败'; }
}
watch(() => [props.year, props.month], () => { selectedKey.value = ''; detail.value = null; void refresh(); }, { immediate: true });
watch(selectedKey, loadDetail);
onBeforeUnmount(() => { queueSerial += 1; detailSerial += 1; });
defineExpose({ refresh, requestLeave, hasPendingChanges: () => reviewDirty.value, isBusy: () => reviewBusy.value });
</script>

<template>
  <section class="flex min-h-0 flex-1 flex-col gap-3 overflow-hidden" aria-label="团队日志审批" data-testid="crm.work-log.team">
    <div class="flex shrink-0 flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-white p-3" :inert="confirmOpen">
      <div class="flex flex-wrap gap-1" aria-label="审批状态筛选">
        <button v-for="option in filters" :key="option.id" type="button" class="h-8 rounded-md px-3 text-xs font-medium transition-colors" :class="filter === option.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'" :aria-pressed="filter === option.id" @click="changeFilter(option.id)">{{ option.label }} {{ option.count }}</button>
      </div>
      <label class="ml-auto flex h-9 min-w-48 items-center rounded-md border border-slate-200 px-3"><span class="sr-only">搜索团队日志</span><input v-model="keyword" type="search" class="w-full min-w-0 bg-transparent text-xs outline-none" placeholder="姓名、部门、日期或拼音" /></label>
      <button type="button" class="h-9 rounded-md border border-slate-200 px-3 text-xs text-slate-600 disabled:opacity-50" :disabled="loading || reviewBusy" @click="requestLeave(refresh)">刷新待办</button>
    </div>
    <p v-if="success" class="shrink-0 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700" role="status">{{ success }}</p>
    <p v-if="error" class="shrink-0 rounded-md bg-rose-50 p-3 text-xs text-rose-700" role="alert">{{ error }}</p>
    <div class="flex min-h-0 flex-1 gap-3" :inert="confirmOpen">
      <aside class="flex w-64 shrink-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white xl:w-72" aria-label="团队待办列表">
        <div class="flex h-11 shrink-0 items-center justify-between border-b border-slate-200 px-3 text-xs text-slate-500"><span>人员 · 工作日期</span><span>{{ filtered.length }} 条</span></div>
        <p v-if="loading && !items.length" role="status" class="p-5 text-center text-xs text-slate-500">团队待办加载中…</p>
        <p v-else-if="!filtered.length" class="p-5 text-center text-xs leading-6 text-slate-400">{{ canReviewTeam ? '当前筛选下暂无日志待办' : '当前账号没有团队审批任务，可在“我的日志”填写工作记录' }}</p>
        <ul class="min-h-0 flex-1 divide-y divide-slate-100 overflow-y-auto">
          <li v-for="row in filtered" :key="keyOf(row)">
            <button type="button" class="w-full space-y-2 px-3 py-3 text-left hover:bg-slate-50 disabled:opacity-60" :class="selectedKey === keyOf(row) ? 'bg-blue-50' : ''" :aria-pressed="selectedKey === keyOf(row)" :aria-label="`${row.employeeName} ${row.workDate} ${row.reviewStatusLabel} ${row.attendanceStatusLabel}`" :disabled="reviewBusy" @click="select(row)">
              <span class="flex items-center justify-between gap-2"><strong class="truncate text-sm text-slate-800">{{ row.employeeName }}</strong><span class="shrink-0 text-xs tabular-nums text-slate-500">{{ row.workDate.slice(5) }}</span></span>
              <span class="block truncate text-xs text-slate-400">{{ row.departments.map(item => item.name).join('、') || '未分配部门' }}</span>
              <span class="flex flex-wrap gap-1">
                <span class="rounded border px-1.5 py-0.5 text-xs" :class="row.reviewStatus === 'returned' ? 'border-amber-200 bg-amber-50 text-amber-700' : 'border-slate-200 bg-white text-slate-600'">{{ row.missingLog ? '未交日志' : row.reviewStatusLabel }}</span>
                <span v-if="row.systemIsAbnormal" class="rounded border border-rose-200 bg-rose-50 px-1.5 py-0.5 text-xs text-rose-700">{{ row.attendanceStatusLabel }}</span>
                <span v-if="row.hasExplanation" class="rounded bg-blue-50 px-1.5 py-0.5 text-xs text-blue-700">有说明</span>
              </span>
            </button>
          </li>
        </ul>
      </aside>
      <main class="flex min-w-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white" aria-label="当天日志与审批">
        <header v-if="selected" class="flex min-h-12 shrink-0 flex-wrap items-center gap-3 border-b border-slate-200 px-4 py-3">
          <h3 class="text-sm font-semibold text-slate-900">{{ selected.employeeName }} · {{ selected.workDate }}</h3>
          <button type="button" class="ml-auto h-8 rounded-md border border-slate-200 px-3 text-xs text-blue-600" :disabled="reviewBusy" @click="requestLeave(() => emit('open-log', selected))">查看完整日志</button>
        </header>
        <div v-if="!selected" class="flex min-h-0 flex-1 items-center justify-center p-8 text-sm text-slate-400">选择一条日志，查看工作内容与考勤说明</div>
        <div v-else class="min-h-0 flex-1 space-y-4 overflow-y-auto bg-slate-50 p-4" :aria-busy="detailLoading">
          <p v-if="detailLoading" role="status" class="p-6 text-center text-sm text-slate-500">正在加载当天日志…</p>
          <div v-else-if="detailError" role="alert" class="rounded-lg border border-rose-200 bg-white p-4 text-sm text-rose-700">{{ detailError }}<button type="button" class="ml-3 text-blue-600" @click="loadDetail">重新加载</button></div>
          <template v-else-if="detail">
            <section class="rounded-lg border border-slate-200 bg-white p-4" aria-label="当日工作内容">
              <h4 class="mb-3 text-sm font-semibold text-slate-900">当日工作内容</h4>
              <p v-if="!activities.length && !detail.otherText" class="text-sm text-slate-400">暂无工作内容</p>
              <article v-for="visit in activities" :key="`${visit.activityLabel}:${visit.id || visit.sourceVisitId}`" class="space-y-2 border-b border-slate-100 py-3 first:pt-0 last:border-b-0">
                <p class="text-sm font-semibold text-slate-800">{{ visit.activityLabel }} · {{ visit.customerName }}</p>
                <p v-if="visit.pendingSourceVisit" class="text-xs text-amber-700">提交后新增的拜访，尚未纳入提交版本</p>
                <p v-if="visit.purpose" class="whitespace-pre-wrap text-sm leading-6 text-slate-600">拜访目的：{{ visit.purpose }}</p>
                <p v-if="visit.people || visit.objectRecord" class="whitespace-pre-wrap text-sm leading-6 text-slate-600">见到的人：{{ visit.people || visit.objectRecord }}</p>
                <p v-if="visit.discoveries || visit.result" class="whitespace-pre-wrap text-sm leading-6 text-slate-600">工作收获：{{ visit.discoveries || visit.result }}</p>
                <p v-if="visit.entryDetails?.otherContent || visit.content" class="whitespace-pre-wrap text-sm leading-6 text-slate-600">{{ visit.entryDetails?.otherContent || visit.content }}</p>
                <p v-if="visit.entryDetails?.contacts?.length" class="whitespace-pre-wrap text-sm leading-6 text-slate-600">联系人：{{ visit.entryDetails.contacts.map(contact => [contact.name, contact.position || contact.department, contact.phone].filter(Boolean).join(' · ')).join('；') }}</p>
                <p v-if="visit.entryDetails?.gains?.length" class="whitespace-pre-wrap text-sm leading-6 text-slate-600">收获分类：{{ visit.entryDetails.gains.map(gain => [gain.type, gain.title || gain.note, gain.product, gain.amount, gain.stage].filter(Boolean).join(' · ')).join('；') }}</p>
                <p v-if="visit.problems" class="whitespace-pre-wrap text-sm leading-6 text-slate-600">问题：{{ visit.problems }}</p>
                <p v-if="visit.nextActions" class="whitespace-pre-wrap text-sm leading-6 text-slate-600">下一步：{{ visit.nextActions }}</p>
              </article>
              <div v-if="detail.otherText" class="space-y-2 border-t border-slate-100 pt-3"><h5 class="text-xs font-medium text-slate-500">当日随笔</h5><PlatformRichTextEditor :model-value="worklogRichText(detail.otherText)" disabled :show-toolbar="false" aria-label="当日随笔" /></div>
              <div v-if="detail.attachments?.length" class="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3"><button v-for="attachment in detail.attachments" :key="attachment.id" type="button" class="rounded-md border border-slate-200 px-2 py-1 text-xs text-blue-600" @click="download(attachment)">{{ attachment.name }}</button></div>
            </section>
            <CrmWorkLogAttendance ref="attendanceRef" :key="selectedKey" :employee-user-id="selected.employeeUserId" :work-date="selected.workDate" :model-value="detail.attendanceExplanation || ''" :revision="detail.revision" review-enabled next-enabled @busy-change="reviewBusy = $event" @dirty-change="reviewDirty = $event" @reviewed="reviewed" />
          </template>
        </div>
      </main>
    </div>
    <PlatformUnsavedChangesDialog :open="confirmOpen" @cancel="confirmOpen = false; pendingAction = null" @confirm="confirmLeave" />
  </section>
</template>
