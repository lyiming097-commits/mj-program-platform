<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { RefreshCw } from '@lucide/vue';
import PlatformDetailDrawer from '@platform-ui/PlatformDetailDrawer.vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { apiGet } from '@/api';
import { homeTaskCreatedTime } from './crm-home_web.js';

const DuplicateReview = defineAsyncComponent(() => import('./CrmOpportunityDuplicateReview_web.vue'));
const Borrowing = defineAsyncComponent(() => import('./CrmWorkbenchBorrowing_web.vue'));
const ContractApproval = defineAsyncComponent(() => import('./CrmWorkbenchContracts_web.vue'));
const SpecialPrice = defineAsyncComponent(() => import('./CrmSpecialPrice_web.vue'));
const props = defineProps({
  actorId: { type: String, required: true },
  disabled: Boolean,
  legacy: Object,
  refreshKey: Number,
  crmPermission: { type: Object, default: () => ({}) },
});
const emit = defineEmits(['business', 'dirty-change', 'busy-change', 'detail-open-change', 'changed', 'refresh-legacy']);
const data = ref(null), loading = ref(false), error = ref(''), legacyMode = ref(false);
const mode = ref('pending'), query = ref(''), detail = ref(null);
const busy = ref(false), dirty = ref(false), confirmClose = ref(false);
const formatter = new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' });
let sequence = 0;
let refreshTimer;

function time(value) { return value ? homeTaskCreatedTime(value) : ''; }
function money(value) { return Number.isFinite(value) ? formatter.format(value) : ''; }
const items = computed(() => legacyMode.value ? (props.legacy?.data?.items || []).map(row => ({
  id: row.id, title: row.name, typeLabel: '商务审核', statusLabel: '待商务审核',
  applicantName: row.owner, canReview: true, target: { kind: 'contract', opportunityId: row.id },
})) : data.value?.items || []);
const ready = computed(() => legacyMode.value ? Array.isArray(props.legacy?.data?.items) : Boolean(data.value));
const pending = computed(() => items.value.filter(item => item.canReview));
const reviewed = computed(() => items.value.filter(item => item.reviewedByMe));
const decisionFacts = computed(() => {
  const item = detail.value;
  if (!['contract', 'workbench-contract'].includes(item?.target?.kind)) return [];
  return [['提交时间', time(item.submittedAt)], ['合同金额', money(item.amount)],
    ['审批人', item.reviewerName], ['审批时间', time(item.decidedAt)], ['审批意见', item.note]]
    .filter(([, value]) => value);
});
const visibleBoxes = computed(() => {
  const text = query.value.trim().toLowerCase();
  const filter = rows => text ? rows.filter(item => [item.title, item.typeLabel, item.applicantName, item.statusLabel]
    .filter(Boolean).join(' ').toLowerCase().includes(text)) : rows;
  return [
    { title: '我提交的审批', rows: filter(items.value.filter(item => item.submittedByMe)), empty: '暂无我提交的审批', available: !legacyMode.value },
    { title: '我审批的内容', rows: filter(mode.value === 'pending' ? pending.value : reviewed.value),
      empty: mode.value === 'pending' ? '暂无待我审批的申请' : '暂无我已审批的记录', available: !legacyMode.value || mode.value === 'pending' },
  ];
});

async function reload() {
  if (!props.actorId) return;
  const token = ++sequence;
  loading.value = true;
  error.value = '';
  try {
    const result = await apiGet('/api/crm/workbench-approvals');
    if (token !== sequence) return;
    if (String(result?.actorId ?? '') !== props.actorId || !Array.isArray(result.items)) throw new Error('审批列表与当前登录身份不匹配');
    data.value = result;
    if (detail.value) detail.value = result.items.find(item => item.id === detail.value.id) || detail.value;
    legacyMode.value = false;
  } catch (failure) {
    if (token !== sequence) return;
    legacyMode.value = failure?.status === 404;
    data.value = null;
    if (!legacyMode.value) error.value = failure?.message || '审批读取失败';
  } finally {
    if (token === sequence) loading.value = false;
  }
}
async function refresh() {
  await reload();
  if (legacyMode.value) emit('refresh-legacy');
}
function open(item, event) {
  if (props.disabled) return;
  if (item.target?.kind === 'contract' && item.canReview) {
    emit('business', item, event);
    return;
  }
  event.currentTarget.focus({ preventScroll: true });
  detail.value = item;
}
function close(discard = false) {
  if (busy.value) return;
  if (dirty.value && !discard) { confirmClose.value = true; return; }
  dirty.value = false;
  confirmClose.value = false;
  detail.value = null;
  void reload();
}
function updated() { void reload(); emit('changed'); }
function scheduleRefresh() {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(reload, 180);
}
function handleDetailKeydown(event) {
  if (event.target.closest?.('dialog:modal')) event.stopPropagation();
}

watch([() => props.actorId, () => props.refreshKey], ([actor], previous) => {
  if (actor !== previous?.[0]) {
    data.value = null;
    detail.value = null;
    query.value = '';
    mode.value = 'pending';
  }
  void reload();
}, { immediate: true });
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(() => Boolean(detail.value), value => emit('detail-open-change', value), { flush: 'sync' });
onMounted(() => window.addEventListener('focus', scheduleRefresh));
onBeforeUnmount(() => {
  sequence++;
  clearTimeout(refreshTimer);
  window.removeEventListener('focus', scheduleRefresh);
  emit('dirty-change', false);
  emit('busy-change', false);
  emit('detail-open-change', false);
});
</script>

<template>
  <section class="workbench-approvals" aria-label="审批管理" :aria-busy="loading || (legacyMode && legacy?.loading) || undefined">
    <header class="approvals-toolbar">
      <h2>审批管理</h2>
      <input v-model="query" type="search" aria-label="搜索审批" placeholder="搜索审批" />
      <button type="button" class="approvals-refresh" :disabled="loading || (legacyMode && legacy?.loading) || disabled" aria-label="刷新审批" title="刷新审批" @click="refresh">
        <RefreshCw :size="14" aria-hidden="true" />
      </button>
    </header>
    <p v-if="error || legacyMode && legacy?.error" role="alert" class="approvals-error">
      {{ error || legacy.error }} <button type="button" :disabled="loading || legacy?.loading" @click="refresh">重试</button>
    </p>
    <div class="approvals-columns">
      <section v-for="(box, index) in visibleBoxes" :key="box.title" class="approvals-box" :aria-label="box.title">
        <header><h3>{{ box.title }}</h3><span>{{ ready && box.available ? `${box.rows.length} 项` : '—' }}</span></header>
        <div v-if="index === 1" class="approvals-modes" role="group" aria-label="我的审批状态">
          <button v-for="[key, label, count] in [['pending', '待我审批', pending.length], ['reviewed', '我已审批', reviewed.length]]"
            :key="key" type="button" :aria-pressed="mode === key" @click="mode = key">{{ label }}{{ ready && (!legacyMode || key === 'pending') ? ` ${count}` : '' }}</button>
        </div>
        <div class="approvals-scroll" tabindex="0" :aria-label="`${box.title}列表`">
          <ul v-if="box.rows.length">
            <li v-for="item in box.rows" :key="item.id">
              <button type="button" class="approval-entry" :disabled="disabled"
                :aria-label="`${item.canReview ? '审批' : '查看'} ${item.typeLabel} ${item.title || item.typeLabel}`" @click="open(item, $event)">
                <span><strong>{{ item.title || item.typeLabel }}</strong><small>{{ item.canReview ? '审批' : '查看' }}</small></span>
                <span><small :class="{ 'is-pending': item.canReview }">{{ item.statusLabel }}</small>
                  <small>{{ [item.typeLabel, item.applicantName, time(item.submittedAt), money(item.amount)].filter(Boolean).join(' · ') }}</small></span>
              </button>
            </li>
          </ul>
          <p v-else-if="!error && !(legacyMode && legacy?.error)" role="status">{{ loading || legacyMode && legacy?.loading ? '正在读取审批…' : !box.available ? '当前服务暂未提供此审批列表' : query.trim() ? '没有匹配的审批记录' : box.empty }}</p>
        </div>
      </section>
    </div>
    <PlatformDetailDrawer :open="Boolean(detail)" labelled-by="crm-workbench-approval-title" restore-focus-prevent-scroll
      :suspended="confirmClose" :close-on-backdrop="false" :close-on-escape="!busy" @close="close()">
      <template v-if="detail">
        <header class="approvals-toolbar">
          <h2 id="crm-workbench-approval-title">{{ detail.target?.kind === 'special-price' ? '特价申请' : detail.typeLabel }}</h2>
          <button type="button" class="approvals-refresh" :disabled="busy" :aria-label="detail.target?.kind === 'special-price' ? '关闭特价申请' : '关闭审批详情'" @click="close()">×</button>
        </header>
        <div class="approvals-detail" :aria-busy="busy" @keydown="handleDetailKeydown">
          <p v-if="detail.target?.kind !== 'special-price'">{{ [detail.title, detail.applicantName, detail.statusLabel].filter(Boolean).join(' · ') }}</p>
          <dl v-if="decisionFacts.length" class="approval-facts">
            <div v-for="[label, value] in decisionFacts" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></div>
          </dl>
          <Borrowing v-if="detail.target?.kind === 'borrowing'" :actor-id="actorId" approval-only
            :approval-target="detail.target" @busy-change="busy = $event" @dirty-change="dirty = $event" @changed="updated" />
          <DuplicateReview v-else-if="detail.target?.kind === 'duplicate'" :request-id="detail.target.requestId"
            @busy-change="busy = $event" @dirty-change="dirty = $event" @changed="updated" />
          <ContractApproval v-else-if="detail.target?.kind === 'workbench-contract'" :key="detail.id" :approval="detail" :crm-permission="crmPermission"
            @busy-change="busy = $event" @dirty-change="dirty = $event" @submitted="updated" @close="close()" />
          <SpecialPrice v-else-if="detail.target?.kind === 'special-price'" :key="detail.id" embedded
            :opportunity-id="detail.target.opportunityId" :request-id="detail.target.requestId"
            @busy-change="busy = $event" @dirty-change="dirty = $event" @changed="updated" />
          <button v-else-if="detail.target?.kind === 'contract'" type="button" class="approval-open" @click="emit('business', detail, $event); close(true)">查看商机</button>
        </div>
      </template>
    </PlatformDetailDrawer>
    <PlatformUnsavedChangesDialog :open="confirmClose" @cancel="confirmClose = false" @confirm="close(true)" />
  </section>
</template>

<style>
html .platform-detail-drawer-root[aria-labelledby="crm-workbench-approval-title"] {
  align-items: center;
  justify-content: center;
  padding: 12px;
}
html .platform-detail-drawer-root[aria-labelledby="crm-workbench-approval-title"] > .platform-detail-drawer-panel {
  width: min(840px, 100%);
  height: auto;
  max-height: 100%;
  margin: 0;
  overflow: hidden;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 15px 36px #17203338;
  animation: none;
}
</style>

<style scoped>
.workbench-approvals { display:flex; flex-direction:column; height:100%; min-height:0; min-width:0; color:var(--mj-text,#0f172a); font-size:13px; }
.approvals-toolbar { display:flex; flex:none; align-items:center; gap:8px; min-height:36px; padding:4px 9px; border-bottom:1px solid var(--mj-border,#e2e8f0); }
.approvals-toolbar h2 { margin:0 auto 0 0; font-size:13px; font-weight:600; white-space:nowrap; }
.approvals-toolbar input { width:180px; max-width:50%; min-height:26px; padding:3px 7px; border:1px solid #cbd5e1; border-radius:4px; font-size:12px; background:white; }
.approvals-refresh { display:grid; place-items:center; width:26px; height:26px; border:1px solid var(--mj-border,#e2e8f0); border-radius:4px; background:white; color:var(--mj-muted,#64748b); }
.approvals-columns { display:grid; flex:1; min-height:0; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; padding:8px; overflow:auto; }
@container crm-workbench-left (max-width:720px) {
  .approvals-columns { grid-template-columns:minmax(0,1fr); grid-template-rows:repeat(2,minmax(180px,1fr)); }
}
.approvals-box { display:flex; flex-direction:column; min-width:0; min-height:0; overflow:hidden; border:1px solid var(--mj-border,#e2e8f0); border-radius:6px; background:white; }
.approvals-box header { display:flex; flex:none; align-items:center; gap:8px; padding:6px 8px; border-bottom:1px solid #e2e8f0; background:var(--mj-surface-soft,#f8fafc); }
.approvals-box h3 { margin:0; font-size:13px; font-weight:600; }
.approvals-box header span,.approvals-scroll p { color:var(--mj-muted,#64748b); font-size:12px; }
.approvals-modes { display:flex; flex:none; gap:5px; padding:5px 8px; border-bottom:1px solid #e2e8f0; }
.approvals-modes button { padding:3px 8px; border:1px solid transparent; border-radius:4px; color:#475569; font-size:12px; white-space:nowrap; }
.approvals-modes button[aria-pressed="true"] { border-color:#c6dbfb; background:#eef5ff; color:#1d4ed8; }
.approval-entry:hover:not(:disabled) { background:var(--mj-primary-soft,#eff6ff); color:var(--mj-primary,#2563eb); }
.approvals-scroll { flex:1; min-height:0; overflow:auto; }
.approvals-scroll ul { margin:0; padding:0 10px 8px; list-style:none; }
.approvals-scroll li + li { border-top:1px solid #e5ebf3; }
.approvals-scroll p { margin:24px 10px; text-align:center; }
.approvals-error { padding:6px 8px; }
.approvals-error { color:var(--mj-danger,#dc2626); }
.approval-entry { display:block; width:100%; min-height:58px; padding:9px 4px; background:#fff; text-align:left; }
.approval-entry:disabled { cursor:default; opacity:.65; }
.approval-entry > span { display:flex; min-width:0; align-items:baseline; gap:8px; }
.approval-entry strong { flex:1; min-width:0; overflow-wrap:anywhere; font-size:13px; font-weight:600; }
.approval-entry > span:first-child small { flex:none; color:var(--mj-primary,#2563eb); font-size:12px; }
.approval-entry > span:last-child { flex-wrap:wrap; gap:4px 12px; margin-top:6px; color:var(--mj-muted,#64748b); }
.approval-entry > span:last-child small { overflow-wrap:anywhere; font-size:11px; }
.approval-entry .is-pending { color:var(--mj-primary,#2563eb); }
.approvals-detail { overflow:auto; min-height:0; padding:10px 12px; }
.approvals-detail > p { margin:6px 0 12px; overflow-wrap:anywhere; color:#475569; }
.approval-facts { display:grid; gap:8px; margin:0 0 9px; }
.approval-facts > div { display:grid; grid-template-columns:88px minmax(0,1fr); gap:8px; }
.approval-facts dt { color:var(--mj-muted,#64748b); }
.approval-facts dd { margin:0; overflow-wrap:anywhere; white-space:pre-wrap; }
.approval-open { color:var(--mj-primary,#2563eb); }
</style>
