<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { DraftingCompass, Search, RefreshCw, FileText, Download, X, Save, Check, RotateCcw, UserRound, CalendarDays, Package, History, ArrowRight, FolderOpen, AlertCircle, ChevronLeft, ChevronRight } from '@lucide/vue';
import { PlatformDetailDrawer, PlatformSearchSelect, PlatformDateField, PlatformAttachmentField } from '@platform-ui';
import { apiGet, apiPatch, apiPost, apiUpload, apiFetchRaw } from '@/api';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import { listResult, taskResult } from '@/design-response';
const props = defineProps({ session: { type: Object, default: null }, suspended: Boolean });
const emit = defineEmits(['dirty-change', 'busy-change', 'navigate']);
const API = '/api/design-management';
const labels = { pending: '待接单', in_progress: '设计中', completed: '已完成' };
const eventLabels = { receive: '接收设计任务', save: '保存设计信息', start: '接单开始', upload: '上传待交付图纸', deliver: '交付图纸', complete: '完成确认', restart: '重启任务', 'source-change': '商务更新来源要求', 'accept-source': '确认来源变更', 'remove-draft': '移除待交付图纸' };
const sourceFields = [ ['orderNo','订单编号'], ['projectName','项目'], ['customerName','客户'], ['productName','产品'], ['specification','规格型号'], ['quantity','数量'], ['unit','单位'], ['requirements','定制要求'], ['expectedDate','期望日期'], ['salesperson','业务员'], ['commercialOwner','商务'], ['references','参考资料'] ];
const rows = ref([]), counts = ref({}), total = ref(0), page = ref(1), status = ref(''), search = ref('');
const orderId = ref(new URLSearchParams(window.location.search).get('orderId') || '');
const loading = ref(true), busy = ref(false), loadError = ref(''), error = ref('');
const selected = ref(null), detailLoading = ref(false), assignees = ref([]), directoryError = ref('');
const draft = reactive({ assigneeId: '', dueDate: '', progressNote: '', deliveryNote: '' });
const baseline = ref(''), files = ref([]), historyOpen = ref(false);
const confirm = ref(null), pendingLeave = ref(null), leaveOpen = ref(false);
let generation = 0, alive = true;
const dirty = computed(() => Boolean(selected.value) && (JSON.stringify(draft) !== baseline.value || files.value.length > 0));
const active = computed(() => selected.value?.status !== 'completed' && selected.value?.canEdit);
const blocked = computed(() => busy.value || detailLoading.value);
const grouped = computed(() => {
  const result = new Map();
  for (const row of rows.value) {
    const key = row.sourceOrderId;
    if (!result.has(key)) result.set(key, { key, source: row.source, rows: [] });
    result.get(key).rows.push(row);
  }
  return [...result.values()];
});
const assigneeOptions = computed(() => assignees.value.map(e => ({ value: e.id, label: e.name, searchText: [e.id, e.pinyin, e.pinyinInitials, e.namePinyin, e.namePinyinInitials].filter(Boolean).join(' ') })));
const changedFields = computed(() => selected.value?.pendingSource ? sourceFields.filter(([key]) => String(selected.value.source[key] || '') !== String(selected.value.pendingSource[key] || '')) : []);
const pages = computed(() => Math.max(1, Math.ceil(total.value / 30)));
function when(value) { return value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—'; }
function size(bytes) { return bytes > 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`; }
function taskPath() { return `${API}/tasks/${selected.value.id}`; }
function apply(item, reset = true) {
  if (!alive) return;
  selected.value = item;
  const index = rows.value.findIndex(r => r.id === item.id);
  if (index >= 0) rows.value[index] = item;
  if (reset) {
    Object.assign(draft, { assigneeId: item.assigneeId || '', dueDate: item.dueDate || '', progressNote: item.progressNote || '', deliveryNote: item.deliveryNote || '' });
    baseline.value = JSON.stringify(draft);
  }
}
async function load() {
  const current = ++generation;
  loading.value = true; loadError.value = '';
  rows.value = []; counts.value = {}; total.value = 0;
  try {
    const data = await apiGet(`${API}/tasks`, { q: search.value, status: status.value, page: page.value, orderId: orderId.value });
    if (!alive || current !== generation) return;
    listResult(data);
    rows.value = data.items; counts.value = data.counts; total.value = data.total; page.value = data.page;
  } catch (reason) {
    if (alive && current === generation) loadError.value = [404, 502, 503].includes(Number(reason.status)) ? '设计服务暂不可用，首次部署完成后即可接收订单任务。' : reason.message;
  } finally { if (alive && current === generation) loading.value = false; }
}
function guard(fn) {
  if (busy.value || detailLoading.value) return;
  if (dirty.value) { pendingLeave.value = fn; leaveOpen.value = true; }
  else fn();
}
function discard() {
  files.value = []; draft.deliveryNote = ''; error.value = '';
  if (selected.value) apply(selected.value);
}
function discardContinue() { const fn = pendingLeave.value; pendingLeave.value = null; leaveOpen.value = false; discard(); fn?.(); }
function filter(value) { guard(() => { status.value = value; page.value = 1; load(); }); }
async function open(row) {
  guard(async () => {
    detailLoading.value = true; error.value = ''; directoryError.value = '';
    selected.value = null; assignees.value = [];
    try {
      const data = await apiGet(`${API}/tasks/${row.id}`);
      if (!alive) return;
      apply(taskResult(data, row.id)); historyOpen.value = false;
      if (data.item.canManage) {
        try {
          const directory = await apiGet(`${API}/directory/designers`);
          if (!alive) return;
          if (!Array.isArray(directory?.items) || !directory.items.every(row => row && typeof row.id === 'string' && typeof row.name === 'string')) {
            throw new Error('设计人员目录返回数据异常，请重新加载任务。');
          }
          assignees.value = directory.items;
        } catch (reason) { if (alive) directoryError.value = reason.message; }
      }
    } catch (reason) { if (alive) loadError.value = reason.message; }
    finally { if (alive) detailLoading.value = false; }
  });
}
function clearOrderFilter() {
  const target = new URL(window.location.href);
  target.searchParams.delete('orderId');
  emit('navigate', `${target.pathname}${target.search}`);
}
function close() { guard(() => { selected.value = null; discard(); }); }
async function saveChanges() {
  if (JSON.stringify(draft) !== baseline.value) {
    const payload = { revision: selected.value.revision, progressNote: draft.progressNote, deliveryNote: draft.deliveryNote };
    if (selected.value.canManage) Object.assign(payload, { assigneeId: draft.assigneeId, dueDate: draft.dueDate });
    const id = selected.value.id;
    apply(taskResult(await apiPatch(taskPath(), payload), id));
  }
  while (alive && files.value.length) {
    const file = files.value[0], form = new FormData();
    form.append('file', file); form.append('revision', String(selected.value.revision));
    const id = selected.value.id;
    apply(taskResult(await apiUpload(`${taskPath()}/drawings`, form), id));
    if (!alive) return;
    files.value = files.value.slice(1);
  }
}
async function run(fn) {
  if (blocked.value || !alive || !selected.value) return;
  busy.value = true; error.value = '';
  try { await fn(); if (alive) await load(); }
  catch (reason) { if (alive) error.value = reason.message || '操作失败，输入已保留'; }
  finally { if (alive) busy.value = false; }
}
function save() { run(saveChanges); }
function action(kind) {
  run(async () => {
    if (kind === 'start') await saveChanges();
    if (!alive) return;
    const data = await apiPost(`${taskPath()}/${kind}`, { revision: selected.value.revision, note: draft.deliveryNote });
    apply(taskResult(data, selected.value.id));
  });
}
function askAction(kind) {
  if (blocked.value) return;
  if (dirty.value && kind !== 'deliver') { error.value = '请先保存当前修改，再进行此操作。'; return; }
  const copy = {
    restart: ['重启任务', '重启后需要重新交付图纸并完成确认，已有图纸与交付版本会保留。', '确认重启'],
    complete: ['完成确认', '确认当前产品的设计图纸已经交付完成？', '完成确认'],
    'accept-source': ['确认来源变更', '按新要求继续设计，旧交付版本仍可查阅。若已有图纸交付，需要按新要求重新交付。', '确认变更'],
    deliver: ['交付图纸', '本次图纸将生成新的交付版本，交付后不能删除。', '确认交付'],
  };
  confirm.value = { kind, title: copy[kind][0], message: copy[kind][1], label: copy[kind][2] };
}
function confirmAction() {
  const kind = confirm.value.kind; confirm.value = null;
  if (kind === 'deliver') run(async () => {
    await saveChanges();
    if (!alive) return;
    apply(taskResult(await apiPost(`${taskPath()}/deliver`, { revision: selected.value.revision, note: draft.deliveryNote }), selected.value.id));
  });
  else action(kind);
}
function remove(file) {
  if (dirty.value) { error.value = '请先保存当前修改，再移除已上传图纸。'; return; }
  run(async () => apply(taskResult(await apiPost(`${taskPath()}/drawings/${file.id}/remove`, { revision: selected.value.revision }), selected.value.id)));
}
async function download(file) {
  if (blocked.value) return;
  busy.value = true; error.value = '';
  try {
    const response = await apiFetchRaw(file.downloadUrl);
    const blob = await response.blob();
    if (!alive) return;
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a'); link.href = url; link.download = file.name; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);
  } catch (reason) { if (alive) error.value = reason.message; }
  finally { if (alive) busy.value = false; }
}
watch(dirty, value => emit('dirty-change', value), { immediate: true });
watch([busy, detailLoading], ([value, detail]) => emit('busy-change', value || detail));
onMounted(load);
onBeforeUnmount(() => { alive = false; generation++; emit('dirty-change', false); emit('busy-change', false); });
defineExpose({ discard, hasPendingChanges: () => dirty.value });
</script>

<template>
  <section class="design-workspace" aria-label="设计任务工作台">
    <header class="design-header">
      <div class="design-heading"><span class="design-app-icon"><DraftingCompass :size="21" /></span><div><h1>设计任务</h1><p>订单定制产品 · 图纸交付</p></div></div>
      <button class="design-btn" :disabled="loading || busy" @click="guard(load)"><RefreshCw :size="15" />刷新</button>
    </header>
    <div class="design-statuses" aria-label="任务状态筛选">
      <button :class="{ chosen: status === '' }" :aria-pressed="status === ''" @click="filter('')"><span>全部任务</span><strong>{{ Object.values(counts).reduce((a,b) => a+b,0) }}</strong></button>
      <button v-for="(label,key) in labels" :key="key" :class="[key, { chosen: status === key }]" :aria-pressed="status === key" @click="filter(key)"><span><i class="status-dot" />{{ label }}</span><strong>{{ counts[key] || 0 }}</strong></button>
    </div>
    <div class="design-list-panel">
      <form class="design-toolbar" role="search" @submit.prevent="guard(() => { page = 1; load(); })"><label class="design-search"><Search :size="16" /><input v-model="search" aria-label="搜索设计任务" placeholder="搜索订单、项目、客户、产品或设计人员" /></label><button class="design-btn" type="submit">搜索</button><span class="design-muted">按订单分组 · {{ total }} 个产品</span><button v-if="orderId" type="button" class="design-link" @click="clearOrderFilter">清除订单筛选</button></form>
      <div v-if="loadError" role="alert" class="design-error"><AlertCircle :size="16" />{{ loadError }}<button class="design-link" @click="load">重试</button></div>
      <div v-if="loading || detailLoading" role="status" class="design-loading">{{ detailLoading ? '正在读取设计任务…' : '正在加载任务…' }}</div>
      <div class="design-table-scroll" :aria-busy="loading">
        <table class="design-table"><thead><tr><th class="design-index">序号</th><th>定制产品 / 规格</th><th>数量</th><th>设计人员</th><th>计划交付</th><th>设计状态</th><th>图纸版本</th><th>操作</th></tr></thead>
          <tbody v-for="group in grouped" :key="group.key"><tr class="design-order-row"><th colspan="8" scope="rowgroup"><FolderOpen :size="15" /><span>{{ group.source.projectName || '未填写项目' }}</span><span class="design-muted">{{ group.source.orderNo || '未填写订单编号' }}</span><span class="design-order-customer">{{ group.source.customerName || '未填写客户' }}</span></th></tr>
            <tr v-for="(row,index) in group.rows" :key="row.id"><td class="design-index">{{ index + 1 }}</td><td><button class="design-product" @click="open(row)">{{ row.source.productName }}</button><p class="design-muted">{{ row.source.specification || '—' }}</p><span v-if="row.hasSourceChange" class="design-change-label">来源要求有变更</span></td><td>{{ row.source.quantity }} <span class="design-muted">{{ row.source.unit }}</span></td><td>{{ row.assigneeName || '待分配' }}</td><td>{{ row.dueDate || '—' }}</td><td><span class="design-badge" :class="row.status"><i class="status-dot" />{{ labels[row.status] }}</span></td><td>{{ row.deliveryCount ? `V${row.deliveryCount}` : '未交付' }}</td><td><button class="design-link" :aria-label="`查看${row.source.productName}`" @click="open(row)">查看<ArrowRight :size="13" /></button></td></tr>
          </tbody>
        </table>
        <div v-if="!loading && !rows.length" class="design-empty"><DraftingCompass :size="36" /><h2>{{ loadError ? '暂时无法读取任务' : '暂无设计任务' }}</h2><p>{{ search || status || orderId ? '可调整筛选条件后重新查询。' : '商务在订单中下发定制产品后，设计任务会出现在这里。' }}</p></div>
      </div>
      <footer class="design-pagination"><span>{{ total }} 条任务 · 每页 30 条</span><div><button class="design-btn" aria-label="上一页" :disabled="page <= 1 || loading" @click="guard(() => { page--; load(); })"><ChevronLeft :size="16" /></button><span>{{ page }} / {{ pages }}</span><button class="design-btn" aria-label="下一页" :disabled="page >= pages || loading" @click="guard(() => { page++; load(); })"><ChevronRight :size="16" /></button></div></footer>
    </div>
  </section>

  <PlatformDetailDrawer :open="Boolean(selected)" :suspended="suspended || leaveOpen || Boolean(confirm)" labelled-by="design-task-title" @close="close">
    <template v-if="selected">
      <header class="design-drawer-header"><div><div class="design-eyebrow">{{ selected.number }} <span class="design-badge" :class="selected.status">{{ labels[selected.status] }}</span></div><h2 id="design-task-title">{{ selected.source.productName }}</h2></div><button class="design-btn icon-only" aria-label="关闭任务详情" :disabled="blocked" @click="close"><X :size="19" /></button></header>
      <div v-if="error" role="alert" class="design-error">{{ error }}<button :disabled="blocked" class="design-link" @click="guard(() => open(selected))">重新加载</button></div>
      <div class="design-drawer-body" :inert="blocked ? true : undefined" :aria-busy="blocked">
        <section class="design-section"><h3><Package :size="16" />订单与定制要求</h3><dl class="design-facts"><template v-for="[key,label] in sourceFields.filter(([key]) => !['productName','requirements','references'].includes(key))" :key="key"><dt>{{ label }}</dt><dd>{{ selected.source[key] || '—' }}</dd></template></dl><div class="design-requirements"><span>定制要求</span><p>{{ selected.source.requirements || '暂未填写定制要求' }}</p></div><div v-if="selected.source.references" class="design-requirements"><span>参考资料</span><p>{{ selected.source.references }}</p></div></section>
        <section v-if="selected.hasSourceChange" class="design-section design-source-change"><h3><AlertCircle :size="16" />来源要求已变更</h3><table class="design-compare"><thead><tr><th>字段</th><th>当前要求</th><th>新要求</th></tr></thead><tbody><tr v-for="[key,label] in changedFields" :key="key"><th>{{ label }}</th><td>{{ selected.source[key] || '—' }}</td><td>{{ selected.pendingSource[key] || '—' }}</td></tr></tbody></table><button v-if="selected.canManage && active" class="design-btn" @click="askAction('accept-source')">确认来源变更</button><p v-else class="design-muted">{{ selected.status === 'completed' ? '重启任务后可确认新要求。' : '等待设计负责人确认新要求。' }}</p></section>
        <section class="design-section"><h3><UserRound :size="16" />设计安排</h3><div v-if="directoryError" class="design-error" role="alert">{{ directoryError }}<button class="design-link" :disabled="blocked" @click="open(selected)">重新加载</button></div><div class="design-form-grid"><label><span>设计人员</span><PlatformSearchSelect v-if="selected.canManage && active" v-model="draft.assigneeId" :disabled="blocked || Boolean(directoryError)" :options="assigneeOptions" :selected-label="selected.assigneeName" aria-label="设计人员" placeholder="选择设计人员" search-placeholder="姓名、拼音或工号" /><strong v-else>{{ selected.assigneeName || '待分配' }}</strong></label><label><span>计划交付日期</span><PlatformDateField v-if="selected.canManage && active" id="design-due-date" v-model="draft.dueDate" name="dueDate" type="date" aria-label="计划交付日期" /><strong v-else>{{ selected.dueDate || '—' }}</strong></label></div><label class="design-text-field"><span>设计进度</span><textarea v-model="draft.progressNote" :disabled="!active" rows="3" maxlength="10000" placeholder="记录当前进度、待确认问题或设计说明" /></label></section>
        <section v-if="selected.status === 'in_progress' && active" class="design-section"><h3><FileText :size="16" />本次交付图纸<span class="design-muted">第 {{ selected.cycle }} 轮</span></h3><ul v-if="selected.drafts.length" class="design-files"><li v-for="file in selected.drafts" :key="file.id"><FileText :size="16" /><button class="design-file-name" @click="download(file)">{{ file.name }}</button><span class="design-muted">{{ size(file.size) }}</span><button class="design-btn icon-only" :aria-label="`移除${file.name}`" @click="remove(file)"><X :size="14" /></button></li></ul><PlatformAttachmentField id="design-drawing-upload" v-model="files" dropzone :max-files="50 - selected.drafts.length" :max-file-size="51380224" @error="error = $event" /><p class="design-muted design-file-hint">PDF、CAD、STEP、图片及 ZIP，每份不超过 49 MB。</p><label class="design-text-field"><span>本次交付说明</span><textarea v-model="draft.deliveryNote" rows="2" maxlength="5000" placeholder="说明本次图纸版本的交付内容" /></label><button class="design-btn" :disabled="!selected.drafts.length && !files.length || selected.hasSourceChange" @click="askAction('deliver')"><FileText :size="15" />交付图纸</button></section>
        <section class="design-section"><h3><FolderOpen :size="16" />交付记录<span class="design-muted">{{ selected.deliveries.length }} 个版本</span></h3><p v-if="!selected.deliveries.length" class="design-muted">暂无已交付图纸</p><article v-for="delivery in selected.deliveries" :key="delivery.id" class="design-delivery"><header><strong>V{{ delivery.version }}</strong><span>第 {{ delivery.cycle }} 轮</span><span>{{ delivery.authorName }}</span><time>{{ when(delivery.createdAt) }}</time></header><p v-if="delivery.note">{{ delivery.note }}</p><ul class="design-files"><li v-for="file in delivery.drawings" :key="file.id"><FileText :size="15" /><button class="design-file-name" @click="download(file)">{{ file.name }}</button><span class="design-muted">{{ size(file.size) }}</span><button class="design-btn icon-only" :aria-label="`下载${file.name}`" @click="download(file)"><Download :size="14" /></button></li></ul></article></section>
        <section class="design-section"><button class="design-history-toggle" :aria-expanded="historyOpen" @click="historyOpen = !historyOpen"><History :size="16" />操作记录<span>{{ historyOpen ? '收起' : '展开' }}</span></button><ol v-if="historyOpen" class="design-events"><li v-for="event in selected.events" :key="event.id"><strong>{{ eventLabels[event.action] || event.action }}</strong><span>{{ event.userName }}<small v-if="event.actorId && event.actorId !== event.userId"> · {{ event.actorId }}</small></span><time>{{ when(event.createdAt) }}</time></li></ol></section>
      </div>
      <footer class="design-drawer-footer"><span class="design-muted">{{ busy ? '正在处理…' : dirty ? '有未保存的修改' : selected.status === 'completed' ? '已完成确认' : '设计任务独立管理' }}</span><button v-if="selected.canEdit && selected.status === 'completed'" class="design-btn warning" :disabled="blocked" @click="askAction('restart')"><RotateCcw :size="15" />重启任务</button><template v-if="active"><button class="design-btn primary" :disabled="blocked" @click="save"><Save :size="15" />保存</button><button v-if="selected.status === 'pending'" class="design-btn primary" :disabled="blocked || !draft.assigneeId" @click="action('start')"><ArrowRight :size="15" />接单开始</button><button v-else class="design-btn primary" :disabled="blocked || selected.hasSourceChange" @click="askAction('complete')"><Check :size="15" />完成确认</button></template></footer>
    </template>
  </PlatformDetailDrawer>
  <UnsavedChangesDialog :open="leaveOpen" @cancel="leaveOpen = false; pendingLeave = null" @confirm="discardContinue" />
  <UnsavedChangesDialog :open="Boolean(confirm)" :title="confirm?.title" :message="confirm?.message" cancel-text="取消" :confirm-text="confirm?.label" @cancel="confirm = null" @confirm="confirmAction" />
</template>
