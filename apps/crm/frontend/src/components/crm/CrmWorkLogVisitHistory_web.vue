<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { History, LoaderCircle, RefreshCw, X } from '@lucide/vue';
import { PlatformDetailDrawer, PlatformImagePreviewDialog } from '@platform-ui';
import { API_BASE_URL } from '@/config';
import { loadVisits } from './crm-api_web.js';
import { checkinPhotoUrl } from './worklog-customer-entries_web.js';
import { visitPeopleLabel } from './visit-counting_web.js';
import { customerVisitDays } from './worklog-visit-history_web.js';
import CrmWorkLogVisitDateFilter from './CrmWorkLogVisitDateFilter_web.vue';

const props = defineProps({
  customerId: { type: String, required: true },
  customerName: { type: String, default: '' },
});
const emit = defineEmits(['close', 'loaded']);
const visits = ref([]);
const loading = ref(false);
const error = ref('');
const photoSource = ref('');
const year = ref(''), month = ref(''), dayOfMonth = ref(''), page = ref(1), scroll = ref(null);
const pageSize = 20;
let photoTrigger = null;
let serial = 0;
const days = computed(() => customerVisitDays(visits.value));
const records = computed(() => days.value.flatMap(day => day.items.map((visit, index) => ({
  key: `${day.date}-${visit.id || index}`,
  date: day.date,
  time: visit.startTime || visit.sourceStartTime || day.date,
  people: visitPeopleLabel(visit),
  place: visit.address || visit.place || '—',
  photos: photosFor(visit),
  photoLabel: `查看${day.date}第${index + 1}次打卡照片`,
}))));
const yearOptions = computed(() => [...new Set(days.value.map(day => day.date.slice(0, 4)))].sort().reverse().map(value => ({ value, label: value })));
const monthOptions = Array.from({ length: 12 }, (_, index) => ({ value: String(index + 1), label: String(index + 1) }));
const dayOptions = computed(() => Array.from({ length: year.value && month.value ? new Date(Number(year.value), Number(month.value), 0).getDate() : 31 }, (_, index) => ({ value: String(index + 1), label: String(index + 1) })));
const filteredRecords = computed(() => records.value.filter(record => (!year.value || record.date.slice(0, 4) === year.value)
  && (!month.value || record.date.slice(5, 7) === month.value.padStart(2, '0'))
  && (!dayOfMonth.value || record.date.slice(8, 10) === dayOfMonth.value.padStart(2, '0'))));
const totalPages = computed(() => Math.max(1, Math.ceil(filteredRecords.value.length / pageSize)));
const pageRecords = computed(() => filteredRecords.value.slice((page.value - 1) * pageSize, page.value * pageSize));
const pageNumbers = computed(() => {
  const total = totalPages.value, current = page.value;
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  if (current <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (current >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', current - 1, current, current + 1, '...', total];
});
watch(year, () => { month.value = ''; dayOfMonth.value = ''; });
watch(month, () => { dayOfMonth.value = ''; });
watch([year, month, dayOfMonth], () => { page.value = 1; });
watch(totalPages, total => { page.value = Math.min(page.value, total); });
watch([page, filteredRecords], () => nextTick(() => { if (scroll.value) scroll.value.scrollTop = 0; }));

async function reload() {
  const request = ++serial;
  const customerId = props.customerId;
  year.value = ''; month.value = ''; dayOfMonth.value = ''; page.value = 1;
  visits.value = [];
  loading.value = true;
  error.value = '';
  try {
    let page = 1, received = 0, total = 0, listCacheKey = '';
    const byId = new Map();
    do {
      const data = await loadVisits({ customerId, page, pageSize: 200, includeMeta: 0, ...(listCacheKey ? { listCacheKey } : {}) });
      if (request !== serial || customerId !== props.customerId) return;
      const rows = data.items || data.visits || [];
      total = Number(data.total || 0);
      received += rows.length;
      listCacheKey = data.listCacheKey || listCacheKey;
      for (const row of rows) {
        if (String(row.customerId || '') !== customerId || row.deleted || row.deletedAt) continue;
        byId.set(row.id || row.visitId || row.sourceVisitId, row);
      }
      if (!rows.length) break;
      page += 1;
    } while (received < total);
    visits.value = [...byId.values()];
    emit('loaded', { customerId, count: days.value.length });
  } catch (failure) {
    if (request === serial) error.value = failure?.message || '拜访明细读取失败';
  } finally {
    if (request === serial) loading.value = false;
  }
}

function photosFor(visit) {
  return (visit.photos || []).map(photo => checkinPhotoUrl(photo, API_BASE_URL)).filter(Boolean);
}
function openPhoto(source, event) {
  photoTrigger = event.currentTarget;
  photoSource.value = source;
}
function closePhoto() {
  photoSource.value = '';
  const trigger = photoTrigger;
  photoTrigger = null;
  nextTick(() => { if (trigger?.isConnected) trigger.focus({ preventScroll: true }); });
}
watch(() => props.customerId, reload, { immediate: true });
onBeforeUnmount(() => { serial += 1; });
</script>

<template>
  <PlatformDetailDrawer open :suspended="Boolean(photoSource)" labelled-by="worklog-visit-history-title" @close="emit('close')">
    <header class="visit-history-head">
      <span class="visit-history-icon"><History :size="20" aria-hidden="true" /></span>
      <div class="visit-history-heading">
        <h2 id="worklog-visit-history-title">{{ customerName }} · 拜访明细</h2>
        <p v-if="loading" role="status">正在读取拜访记录…</p>
        <p v-else-if="!error">共 {{ days.length }} 次<span v-if="visits.length"> · {{ visits.length }} 次打卡</span></p>
      </div>
      <button type="button" class="visit-history-close" aria-label="关闭拜访明细" @click="emit('close')"><X :size="20" aria-hidden="true" /></button>
    </header>
    <main class="visit-history-body" :aria-busy="loading">
      <p v-if="loading" class="visit-history-state" role="status"><LoaderCircle :size="18" class="animate-spin" aria-hidden="true" />正在读取拜访明细…</p>
      <div v-else-if="error" class="visit-history-error" role="alert"><span>{{ error }}</span><button type="button" @click="reload"><RefreshCw :size="14" aria-hidden="true" />重新加载</button></div>
      <div v-else ref="scroll" class="visit-history-table-scroll" role="region" aria-label="拜访明细列表" tabindex="0">
        <table class="visit-grid-table visit-history-table" aria-label="按时间倒序的拜访记录">
          <colgroup><col class="visit-history-index-col" /><col class="visit-history-time-col" /><col class="visit-history-people-col" /><col /><col class="visit-history-photo-col" /></colgroup>
          <thead>
            <tr><th scope="col">序号</th><th scope="col">日期</th><th scope="col">拜访人</th><th scope="col">定位</th><th scope="col">图片</th></tr>
            <tr class="visit-history-filter-row">
              <td></td>
              <td>
                <div class="visit-history-date-filters" role="group" aria-label="拜访日期筛选">
                  <CrmWorkLogVisitDateFilter v-model="year" :options="yearOptions" label="拜访年份" placeholder="年" />
                  <CrmWorkLogVisitDateFilter v-model="month" :options="monthOptions" label="拜访月份" placeholder="月" :disabled="!year" />
                  <CrmWorkLogVisitDateFilter v-model="dayOfMonth" :options="dayOptions" label="拜访日期" placeholder="日" :disabled="!year || !month" />
                </div>
              </td>
              <td></td><td></td><td></td>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(record,index) in pageRecords" :key="record.key">
              <td class="visit-history-index">{{ (page - 1) * pageSize + index + 1 }}</td>
              <td class="visit-history-time">{{ record.time }}</td>
              <td>{{ record.people }}</td>
              <td class="visit-history-place"><span :title="record.place">{{ record.place }}</span></td>
              <td>
                <div v-if="record.photos.length" class="visit-history-photos">
                  <button v-for="(photo,index) in record.photos" :key="index" type="button" :aria-label="`${record.photoLabel}${index + 1}`" @click="openPhoto(photo, $event)"><img :src="photo" alt="打卡照片" loading="lazy" /></button>
                </div>
                <span v-else>—</span>
              </td>
            </tr>
            <tr v-if="!pageRecords.length"><td colspan="5" class="visit-history-empty">{{ records.length ? '暂无符合日期条件的拜访记录' : '暂无拜访记录' }}</td></tr>
          </tbody>
        </table>
      </div>
    </main>
    <footer v-if="!loading && !error" class="visit-history-pagination">
      <p role="status" aria-label="拜访记录分页统计">共 {{ filteredRecords.length }} 条 · 每页 {{ pageSize }} 条</p>
      <nav aria-label="拜访记录分页">
        <button type="button" :disabled="page <= 1" @click="page--">上一页</button>
        <template v-for="(number,index) in pageNumbers" :key="`${number}-${index}`">
          <span v-if="number === '...'" class="visit-history-page-gap">...</span>
          <button v-else type="button" :aria-label="`第${number}页`" :aria-current="page === number ? 'page' : undefined" @click="page = number">{{ number }}</button>
        </template>
        <button type="button" :disabled="page >= totalPages" @click="page++">下一页</button>
      </nav>
    </footer>
  </PlatformDetailDrawer>
  <PlatformImagePreviewDialog :open="Boolean(photoSource)" :source="photoSource" @close="closePhoto" />
</template>

<style scoped>
.visit-history-head { display:flex; flex-shrink:0; align-items:center; gap:12px; padding:20px 24px; border-bottom:1px solid var(--mj-border,#e2e8f0); background:var(--mj-surface,#fff); }
.visit-history-icon { display:flex; flex:0 0 40px; height:40px; align-items:center; justify-content:center; border-radius:50%; background:var(--mj-primary-soft,#eff6ff); color:var(--mj-primary,#2563eb); }
.visit-history-heading { flex:1; min-width:0; }
.visit-history-heading h2 { margin:0; color:var(--mj-text,#0f172a); font-size:16px; font-weight:600; overflow-wrap:anywhere; }
.visit-history-heading p { margin:4px 0 0; color:var(--mj-muted,#64748b); font-size:12px; }
.visit-history-close { display:flex; flex:0 0 36px; height:36px; align-items:center; justify-content:center; border:0; border-radius:50%; background:transparent; color:var(--mj-muted,#64748b); }
.visit-history-close:hover { background:var(--mj-surface-soft,#f8fafc); color:var(--mj-text,#0f172a); }
.visit-history-body { --visit-history-photo-size:36px; display:flex; flex-direction:column; flex:1; min-height:0; overflow:hidden; padding:12px 12px 0; background:var(--mj-surface-soft,#f8fafc); }
.visit-history-table-scroll { flex:1; min-height:0; overflow:auto; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px 8px 0 0; background:var(--mj-surface,#fff); }
.visit-history-table-scroll:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
.visit-history-table { --visit-history-header-height:36px; width:100%; min-width:480px; table-layout:fixed; border:0; border-collapse:separate; border-spacing:0; color:var(--mj-text,#0f172a); font-size:13px; line-height:1.5; }
.visit-history-index-col { width:42px; }
.visit-history-time-col { width:178px; }
.visit-history-people-col { width:18%; }
.visit-history-photo-col { width:64px; }
.visit-history-table th,.visit-history-table td { padding:6px 10px; border-right:1px solid var(--mj-table-border,#e5edf6); border-bottom:1px solid var(--mj-table-border,#e5edf6); text-align:center; vertical-align:middle; overflow-wrap:anywhere; }
.visit-history-table th { position:sticky; top:0; z-index:10; height:var(--visit-history-header-height); background:linear-gradient(var(--mj-surface-soft,#f8fafc),var(--mj-page-bg,#eef3f9)); font-weight:600; white-space:nowrap; }
.visit-history-table .visit-history-filter-row td { position:sticky; top:var(--visit-history-header-height); z-index:10; height:40px; padding:4px 6px; background:var(--mj-surface,#fff); }
.visit-history-date-filters { display:grid; grid-template-columns:68px minmax(0,1fr) minmax(0,1fr); gap:4px; }
.visit-history-table td { height:48px; background:var(--mj-surface,#fff); }
.visit-history-table tr > :last-child { border-right:0; }
.visit-history-table tbody tr:last-child > td { border-bottom:0; }
.visit-history-table tbody tr:nth-child(even) td { background:var(--mj-surface-soft,#f8fafc); }
.visit-history-table tbody tr:hover td { background:var(--mj-primary-soft,#eff6ff); }
.visit-history-time { font-variant-numeric:tabular-nums; white-space:nowrap; }
.visit-history-index { color:var(--mj-muted,#64748b); font-variant-numeric:tabular-nums; }
.visit-history-table .visit-history-empty { padding:32px 12px; color:var(--mj-muted,#64748b); }
.visit-history-table .visit-history-place { text-align:left; white-space:pre-wrap; }
.visit-history-place > span { display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:2; overflow:hidden; }
.visit-history-photos { display:flex; flex-wrap:wrap; align-items:center; justify-content:center; gap:4px; }
.visit-history-photos button { width:var(--visit-history-photo-size); height:var(--visit-history-photo-size); overflow:hidden; padding:0; border:1px solid var(--mj-border,#e2e8f0); border-radius:6px; cursor:zoom-in; }
.visit-history-photos img { display:block; width:100%; height:100%; object-fit:cover; }
.visit-history-state { display:flex; align-items:center; justify-content:center; gap:8px; padding:32px 16px; color:var(--mj-muted,#64748b); font-size:14px; }
.visit-history-error { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; color:var(--mj-danger,#dc2626); font-size:14px; }
.visit-history-error button { display:inline-flex; align-items:center; gap:6px; color:var(--mj-primary,#2563eb); }
.visit-history-pagination { display:flex; flex-shrink:0; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px; margin:0 12px 12px; padding:8px 10px; border:1px solid var(--mj-border,#e2e8f0); border-top:0; border-radius:0 0 8px 8px; background:var(--mj-surface,#fff); color:var(--mj-body,#475569); font-size:12px; }
.visit-history-pagination p { margin:0; }
.visit-history-pagination nav { display:flex; flex-wrap:wrap; align-items:center; gap:2px; padding:2px; border:1px solid var(--mj-border,#e2e8f0); border-radius:6px; background:var(--mj-surface-soft,#f8fafc); }
.visit-history-pagination button { min-width:28px; min-height:28px; padding:2px 6px; border:0; border-radius:4px; background:transparent; color:inherit; }
.visit-history-pagination button:hover:not(:disabled),.visit-history-pagination button[aria-current="page"] { background:var(--mj-surface,#fff); color:var(--mj-primary,#2563eb); box-shadow:0 1px 3px rgb(15 23 42 / 8%); }
.visit-history-pagination button:disabled { cursor:not-allowed; opacity:0.4; }
.visit-history-page-gap { padding:0 4px; color:var(--mj-muted,#64748b); }
button:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
</style>
