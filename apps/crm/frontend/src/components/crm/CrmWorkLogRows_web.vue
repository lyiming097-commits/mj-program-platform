<script setup>
import { computed, nextTick, ref, watch } from 'vue';
import { ageDays, hasFeedback, isPendingLog, isSubmitted, logState, logStateLabels, requiresLogSubmission } from './worklog-workbench_web.js';
const props = defineProps({ rows: { type: Array, default: () => [] }, today: { type: String, required: true }, peopleColumns: Boolean, reportStatus: Boolean, readOnly: Boolean, emptyText: { type: String, default: '没有符合条件的日志' }, label: { type: String, default: '工作日志列表' } });
defineEmits(['open']);
const page = ref(1), scroll = ref(null), size = 20;
const pageCount = computed(() => Math.max(1, Math.ceil(props.rows.length / size)));
const visible = computed(() => props.rows.slice((page.value - 1) * size, page.value * size));
const pageNumbers = computed(() => {
  const total = pageCount.value, current = page.value;
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  if (current <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (current >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', current - 1, current, current + 1, '...', total];
});
watch(() => props.rows, () => { page.value = 1; });
watch([page, () => props.rows], () => nextTick(() => { if (scroll.value) scroll.value.scrollTop = 0; }));
function ageText(row) {
  if (!requiresLogSubmission(row)) return '—';
  if (row.workDate > props.today) return '未到日期';
  if (row.workDate === props.today) return '今天';
  return isSubmitted(row) ? '—' : `${ageDays(row, props.today)} 天未交`;
}
function keyScroll(event) {
  if (event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
  event.preventDefault(); event.currentTarget.scrollBy({ left: event.key === 'ArrowRight' ? 160 : -160 });
}
</script>
<template>
  <section class="wl-rows visit-list-panel">
    <div ref="scroll" class="wl-rows-scroll" tabindex="0" :aria-label="`${label}，可横向滚动`" @keydown="keyScroll">
      <table class="visit-grid-table visit-list-table" :aria-label="label" :class="{ 'with-people': peopleColumns }">
        <colgroup><col class="sequence" /><col class="date" /><template v-if="peopleColumns"><col class="person" /><col class="department" /></template><col class="state" /><col class="visits" /><col class="age" /><col class="feedback" /><col class="action" /></colgroup>
        <thead>
          <tr><th scope="col">序号</th><th scope="col">日志日期</th><template v-if="peopleColumns"><th scope="col">业务员</th><th scope="col">部门</th></template><th scope="col">{{ reportStatus ? '审阅状态' : '提交状态' }}</th><th scope="col">拜访次数</th><th scope="col">未交时长</th><th scope="col">反馈</th><th scope="col">操作</th></tr>
          <tr v-if="$slots['filter-person'] || $slots['filter-date']" class="wl-column-filters" aria-label="日志列筛选">
            <td></td><td><slot name="filter-date" /></td><template v-if="peopleColumns"><td><slot name="filter-person" /></td><td><slot name="filter-department" /></td></template><td><slot name="filter-state" /></td><td></td><td></td><td></td><td></td>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, index) in visible" :key="row.key" class="visit-list-row" @click="$emit('open', row, $event)">
            <td class="wl-muted">{{ (page - 1) * size + index + 1 }}</td>
            <td class="wl-date">{{ row.workDate }}</td>
            <template v-if="peopleColumns"><td class="wl-person">{{ row.employeeName }}</td><td class="wl-department" :title="row.departments?.map(item => item.name).join('、')">{{ row.departments?.map(item => item.name).join('、') || '—' }}</td></template>
            <td><span v-if="reportStatus" class="wl-status" :class="row.currentViewerUnread || row.unread ? 'is-awaiting-review' : 'is-submitted'">{{ row.currentViewerUnread || row.unread ? '待审阅' : '已阅' }}</span><span v-else class="wl-status" :class="`is-${logState(row)}`">{{ logStateLabels[logState(row)] }}</span></td>
            <td>{{ row.visitCount ?? '—' }}</td>
            <td :class="{ 'wl-overdue': isPendingLog(row) && row.workDate < today }">{{ ageText(row) }}</td>
            <td><div class="wl-feedbacks"><span v-if="hasFeedback(row)" class="wl-feedback">有回复</span><span v-else class="wl-muted">—</span></div></td>
            <td><button type="button" :aria-label="`${readOnly || isSubmitted(row) ? '查看' : '填写'}${row.employeeName} ${row.workDate}日志`" @click.stop="$emit('open', row, $event)">{{ readOnly || isSubmitted(row) ? '查看' : '去填写' }}</button></td>
          </tr>
          <tr v-if="!visible.length" class="empty"><td :colspan="peopleColumns ? 9 : 7">{{ emptyText }}</td></tr>
        </tbody>
      </table>
    </div>
    <footer>
      <span class="wl-page-total">共 <strong>{{ rows.length }}</strong> 条 · 每页 {{ size }} 条</span>
      <nav class="wl-pagination" aria-label="日志分页">
        <button type="button" aria-label="上一页日志" :disabled="page <= 1" @click="page--">上一页</button>
        <template v-for="(number, index) in pageNumbers" :key="`${number}-${index}`">
          <span v-if="number === '...'" class="wl-page-gap">...</span>
          <button v-else type="button" :aria-label="`第${number}页日志`" :aria-current="page === number ? 'page' : undefined" @click="page = number">{{ number }}</button>
        </template>
        <button type="button" aria-label="下一页日志" :disabled="page >= pageCount" @click="page++">下一页</button>
      </nav>
      <div class="wl-page-actions"><slot name="footer" /></div>
    </footer>
  </section>
</template>
<style scoped>
.wl-rows { display:flex; flex-direction:column; min-height:0; flex:1; min-width:0; overflow:hidden; }
.wl-rows-scroll { flex:1; min-height:0; overflow:auto; scrollbar-width:none; background:var(--mj-surface-soft,#f8fafc); }
table { width:100%; min-width:650px; table-layout:fixed; border-collapse:separate; border-spacing:0; font-size:14px; color:var(--mj-text-secondary,#475569); }
table.with-people { min-width:950px; }
.sequence { width:48px; }.date { width:172px; }.person { width:150px; }.department { width:140px; }.state { width:120px; }.visits { width:76px; }.age { width:100px; }.feedback { width:76px; }.action { width:76px; }
thead { position:sticky; top:0; z-index:2; background:white; }
th { padding:6px 10px; text-align:center; white-space:nowrap; }
td { padding:8px 10px; text-align:center; }
th:last-child,td:last-child { border-right:0; }
thead th:first-child,thead td:first-child,tbody tr:not(.empty) td:first-child { position:sticky; left:0; z-index:1; }
.wl-column-filters td { padding:6px 10px; background:#fbfdff; }
.wl-column-filters :deep(.inline-search-trigger) { font-size:12px; }
tbody tr:not(.empty) { cursor:pointer; }
.wl-rows .visit-list-row:active td { background:#dbeafe; }
.wl-date { white-space:nowrap; font-variant-numeric:tabular-nums; }
.wl-person,.wl-department { text-align:left; }
.wl-department { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.wl-muted,.empty { color:var(--mj-muted,#64748b); }.empty td { height:160px; }
.wl-status { display:inline-block; border:1px solid var(--mj-border,#e2e8f0); border-radius:5px; padding:2px 7px; background:var(--mj-surface-soft,#f8fafc); white-space:nowrap; font-size:12px; }
.is-pending { color:var(--mj-muted,#64748b); background:white; }.is-awaiting-review { color:var(--mj-warning,#b45309); border-color:#fde68a; background:#fffbeb; }.is-submitted { color:var(--mj-primary,#2563eb); border-color:#bfdbfe; background:var(--mj-primary-soft,#eff6ff); }
.wl-overdue { color:var(--mj-warning,#b45309); }.wl-feedback { color:var(--mj-primary,#2563eb); }
.wl-feedbacks { display:flex; flex-direction:column; gap:2px; }
tbody td button { color:var(--mj-primary,#2563eb); padding:5px 7px; border-radius:5px; white-space:nowrap; font-size:12px; }
tbody td button:hover { background:#dbeafe; }
footer { display:grid; grid-template-columns:minmax(0,1fr) auto minmax(0,1fr); align-items:center; gap:12px; min-height:44px; padding:8px 16px; border-top:1px solid var(--mj-border,#e2e8f0); background:white; color:var(--mj-muted,#64748b); font-size:12px; }
.wl-page-total { white-space:nowrap; }.wl-page-total strong { font-weight:500; color:var(--mj-text-secondary,#475569); }
.wl-pagination { display:flex; align-items:center; gap:4px; padding:2px; border:1px solid #f3f4f6; border-radius:6px; background:#f9fafb; }
.wl-pagination button { min-width:28px; padding:4px 6px; border-radius:4px; font-size:12px; color:var(--mj-text-secondary,#475569); white-space:nowrap; }
.wl-pagination button:first-child,.wl-pagination button:last-child { padding-right:10px; padding-left:10px; }
.wl-pagination button:hover:not(:disabled),.wl-pagination button[aria-current="page"] { background:white; color:var(--mj-primary,#2563eb); box-shadow:0 1px 2px rgb(15 23 42 / .08); }
.wl-pagination button[aria-current="page"] { outline:1px solid #e5e7eb80; font-weight:500; }.wl-page-gap { padding:4px 6px; }
.wl-page-actions { justify-self:end; display:flex; align-items:center; gap:8px; min-width:0; }
button:disabled { opacity:.4; cursor:not-allowed; }
button:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
</style>
