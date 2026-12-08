<script setup>
import { computed, nextTick, ref, watch } from 'vue';
import { ChevronLeft, ChevronRight, RotateCcw, X } from '@lucide/vue';
import CrmLogCommentDialog from './CrmLogCommentDialog_web.vue';
import { loadWorkLogCommentHistory } from './crm-api_web.js';

const props = defineProps({
  employeeId: String, employeeName: String, today: String, month: String,
  workDate: { type: String, default: '' }, returnedId: { type: String, default: '' },
  open: Boolean, requestKey: Number,
});
const emit = defineEmits(['close', 'locate']);
const selectedMonth = ref('');
const period = ref('month');
const filterDay = ref('');
const order = ref('desc');
const author = ref('');
const page = ref(1);
const result = ref(null);
const busy = ref(false);
const error = ref('');
const scroll = ref(null);
let sequence = 0;
const dayValue = date => date.toISOString().slice(0, 10);
const addDays = (day, amount) => {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + amount);
  return dayValue(date);
};
const dateRange = computed(() => {
  if (filterDay.value) return {};
  if (period.value === 'year') return { from: `${props.today.slice(0, 4)}-01-01`, to: `${props.today.slice(0, 4)}-12-31` };
  if (period.value === 'week') {
    const dow = new Date(`${props.today}T00:00:00Z`).getUTCDay();
    const from = addDays(props.today, -((dow + 6) % 7));
    return { from, to: addDays(from, 6) };
  }
  if (!selectedMonth.value) return {};
  const [y, m] = selectedMonth.value.split('-').map(Number);
  return { from: `${selectedMonth.value}-01`, to: dayValue(new Date(Date.UTC(y, m, 0))) };
});
const total = computed(() => result.value?.total || 0);
const pages = computed(() => Math.max(1, Math.ceil(total.value / (result.value?.pageSize || 20))));
const formatter = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hour12: false,
});
const dateTime = value => value ? formatter.format(new Date(value)) : '—';
function changePeriod(value) {
  period.value = value;
  filterDay.value = '';
  if (value === 'month') selectedMonth.value = props.today.slice(0, 7);
  page.value = 1;
  void load();
}
function moveMonth(by) {
  const [year, month] = selectedMonth.value.split('-').map(Number);
  const next = dayValue(new Date(Date.UTC(year, month - 1 + by, 1))).slice(0, 7);
  if (next < '2000-01' || next > '2100-12') return;
  selectMonth(next);
}
function selectMonth(value) {
  if (!value) return;
  selectedMonth.value = value;
  period.value = 'month';
  filterDay.value = '';
  page.value = 1;
  void load();
}
function reset() {
  selectedMonth.value = props.month || props.today.slice(0, 7);
  period.value = 'month';
  filterDay.value = '';
  order.value = 'desc';
  author.value = '';
  page.value = 1;
}
async function load() {
  const id = ++sequence;
  if (!props.open || !props.employeeId) return;
  busy.value = true;
  error.value = '';
  try {
    const data = await loadWorkLogCommentHistory({ employeeUserId: props.employeeId, ...dateRange.value,
      ...(filterDay.value ? { workDate: filterDay.value } : {}), ...(author.value ? { authorUserId: author.value } : {}),
      order: order.value, page: page.value });
    if (id !== sequence) return;
    result.value = data;
    page.value = data.page;
    if (props.returnedId) {
      await nextTick();
      [...(scroll.value?.querySelectorAll('[data-history-comment]') || [])]
        .find(row => row.dataset.historyComment === props.returnedId)?.scrollIntoView({ block: 'nearest' });
    } else if (scroll.value) scroll.value.scrollTop = 0;
  } catch (failure) {
    if (id !== sequence) return;
    result.value = null;
    error.value = failure?.status === 404 ? '评论历史接口暂未上线' : failure?.message || '评论读取失败，请重试';
  } finally {
    if (id === sequence) busy.value = false;
  }
}
watch(() => [props.employeeId, props.requestKey], () => {
  reset();
  filterDay.value = props.workDate;
  result.value = null;
  void load();
}, { immediate: true });
watch(() => props.open, value => {
  if (value) void load();
  else { sequence++; busy.value = false; }
});
</script>

<template>
  <CrmLogCommentDialog v-if="open" :title="`${employeeName || '当前人员'} · 所有评论`" wide @close="emit('close')">
    <div class="comment-history-toolbar" role="group" aria-label="评论筛选">
      <span>评论时间</span>
      <button type="button" :aria-pressed="period === 'year' && !filterDay" @click="changePeriod('year')">本年</button>
      <button type="button" aria-label="上一个评论月份" :disabled="period === 'year'" @click="moveMonth(-1)"><ChevronLeft :size="15" /></button>
      <span v-if="period === 'year'">{{ today.slice(0, 4) }}年全年</span>
      <input v-else :value="selectedMonth" type="month" aria-label="选择评论年月" min="2000-01" max="2100-12" @change="selectMonth($event.target.value)" />
      <button type="button" aria-label="下一个评论月份" :disabled="period === 'year'" @click="moveMonth(1)"><ChevronRight :size="15" /></button>
      <button type="button" :aria-pressed="period === 'week' && !filterDay" @click="changePeriod('week')">本周</button>
      <button type="button" :aria-pressed="period === 'month' && selectedMonth === today.slice(0, 7) && !filterDay" @click="changePeriod('month')">本月</button>
      <label>评论人 <select v-model="author" aria-label="筛选评论人" @change="page = 1; load()">
        <option value="">全部评论人</option>
        <option v-for="person in result?.authors || []" :key="person.userId" :value="person.userId">{{ person.name }}</option>
      </select></label>
      <select v-model="order" aria-label="评论时间排序" @change="page = 1; load()">
        <option value="desc">时间从新到旧</option><option value="asc">时间从旧到新</option>
      </select>
      <button type="button" aria-label="清除评论筛选" @click="reset(); load()"><X :size="15" /></button>
      <button type="button" aria-label="刷新评论列表" :disabled="busy" @click="load"><RotateCcw :size="14" /></button>
      <span v-if="filterDay">日志日期 {{ filterDay }} <button type="button" aria-label="清除日志日期筛选" @click="filterDay = ''; page = 1; load()"><X :size="14" /></button></span>
    </div>
    <p v-if="error" role="alert" class="comment-history-error">{{ error }}</p>
    <div ref="scroll" class="comment-history-scroll" :aria-busy="busy" role="region" aria-label="评论记录列表" tabindex="0">
      <table aria-label="所有评论记录">
        <thead><tr><th scope="col">评论时间</th><th scope="col">评论人</th><th scope="col">客户 / 位置</th><th scope="col">日志日期</th><th scope="col">评论内容</th><th scope="col">阅读状态</th></tr></thead>
        <tbody>
          <tr v-for="row in result?.items || []" :key="row.id" :data-history-comment="row.id" :class="{ 'is-returned': row.id === returnedId }">
            <td><button type="button" class="comment-history-locate" :title="`查看 ${row.workDate} 的日志评论`" @click="emit('locate', row)">{{ dateTime(row.createdAt) }}</button></td>
            <td>{{ row.authorName || '—' }}</td><td>{{ row.activityLabel || '当日日志' }}</td><td>{{ row.workDate }}</td>
            <td class="comment-history-content">{{ row.content }}</td><td :class="{ 'comment-history-unread': row.isUnread }">{{ row.isUnread ? '未读' : '已读' }}</td>
          </tr>
          <tr v-if="!result?.items?.length"><td colspan="6" role="status" class="comment-history-empty">{{ busy ? '正在读取评论…' : error ? '评论暂不可用' : '暂无符合条件的评论' }}</td></tr>
        </tbody>
      </table>
    </div>
    <div class="comment-history-pagination">
      <span>共 {{ total }} 条</span>
      <button type="button" :disabled="busy || page <= 1" aria-label="上一页评论" @click="page--; load()"><ChevronLeft :size="15" /></button>
      <span>{{ page }} / {{ pages }}</span>
      <button type="button" :disabled="busy || page >= pages" aria-label="下一页评论" @click="page++; load()"><ChevronRight :size="15" /></button>
    </div>
  </CrmLogCommentDialog>
</template>

<style scoped>
.comment-history-toolbar,.comment-history-pagination { display:flex; align-items:center; gap:7px; color:#475569; font-size:12px; white-space:nowrap; }
.comment-history-toolbar { overflow-x:auto; padding-bottom:9px; }
.comment-history-toolbar > * { flex:none; }
.comment-history-toolbar button,.comment-history-toolbar input,.comment-history-toolbar select,.comment-history-pagination button { display:inline-flex; min-height:28px; min-width:28px; align-items:center; justify-content:center; border:1px solid #dbe4ee; border-radius:4px; padding:2px 5px; background:#fff; color:#334155; }
.comment-history-toolbar button[aria-pressed="true"],.comment-history-toolbar button:not(:disabled):hover,.comment-history-pagination button:not(:disabled):hover { background:#edf4fd; color:#2563eb; }
.comment-history-toolbar button:disabled,.comment-history-pagination button:disabled { opacity:.45; }
.comment-history-toolbar label { display:inline-flex; gap:5px; align-items:center; }
.comment-history-scroll { max-height:min(580px,calc(100dvh - 210px)); overflow:auto; border-block:1px solid #e2e8f0; }
.comment-history-scroll table { width:100%; min-width:850px; table-layout:fixed; font-size:12px; }
.comment-history-scroll td,.comment-history-scroll th { padding:9px 10px; vertical-align:top; text-align:left; border-bottom:1px solid #e2e8f0; overflow-wrap:anywhere; }
.comment-history-scroll th { position:sticky; top:0; background:#f8fafc; color:#475569; }
.comment-history-scroll th:nth-child(1) { width:174px; }
.comment-history-scroll th:nth-child(2) { width:80px; }
.comment-history-scroll th:nth-child(3) { width:150px; }
.comment-history-scroll th:nth-child(4) { width:105px; }
.comment-history-scroll th:nth-child(6) { width:76px; }
.comment-history-content { white-space:pre-wrap; line-height:1.7; }
.comment-history-locate { color:#2563eb; text-decoration:underline; text-underline-offset:3px; white-space:nowrap; }
.comment-history-error,.comment-history-unread { color:#b91c1c; }
.comment-history-scroll .comment-history-empty { padding:36px 8px; color:#64748b; text-align:center; }
.comment-history-pagination { justify-content:flex-end; margin-top:8px; }
.comment-history-pagination > span:first-child { margin-right:auto; }
.comment-history-scroll .is-returned { background:#eff6ff; }
</style>
