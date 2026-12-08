<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { ArrowRight, FolderKanban, Pencil, RefreshCw, Search, Trash2, X } from 'lucide-vue-next';
import { PlatformConfirmDialog, PlatformDetailDrawer } from '@platform-ui';
import PlatformTableFilterMenu from '@platform-ui/PlatformTableFilterMenu.vue';
import { apiGet, apiPost } from '@/api';
import ExpensePagination from '../ExpensePagination.vue';
import ExpenseConfirmDialog from '../ExpenseConfirmDialog.vue';
import ProjectMetadataFields from './ProjectMetadataFields.vue';
import { useExpenseLeaveGuard } from '@/composables/useExpenseLeaveGuard';
import { useExpenseSettingsState } from '@/composables/useExpenseSettingsState';
import { projectBearers, projectBearerNames } from '@/utils/projectSettings';
import { expenseBearerLabel } from '@/utils/accountingDepartment';

const emit = defineEmits(['saved', 'error', 'dirty-change', 'busy-change']);
const params = new URLSearchParams(window.location.search);
const crmQuery = ref(params.get('crmProjectSearch') || ''), projectQuery = ref(params.get('engineeringProjectSearch') || '');
const crmPage = ref(1), projectPage = ref(1), crmTotal = ref(0), crmPages = ref(1);
const crmRows = ref([]), projects = ref([]), employees = ref([]), selected = ref(new Map());
const loading = ref(false), crmLoading = ref(false), saving = ref(false), supported = ref(false), loaded = ref(false);
const error = ref(''), crmError = ref(''), message = ref(''), revision = ref(0), orgRevision = ref(0), conflict = ref(false);
const editor = ref(null), editorSnapshot = ref(''), editorError = ref(''), bulkBearers = ref([]), bulkYear = ref(new Date().getFullYear());
const deleteOpen = ref(false), deleteError = ref(''), bearerSupported = ref(false), deleteSupported = ref(false);
const editorDirty = computed(() => Boolean(editor.value) && JSON.stringify(editor.value) !== editorSnapshot.value);
const dirty = computed(() => selected.value.size > 0 || editorDirty.value || deleteOpen.value);
const busy = computed(() => loading.value || saving.value);
useExpenseSettingsState(emit, dirty, busy);
const guard = useExpenseLeaveGuard(dirty, busy);
const editorGuard = useExpenseLeaveGuard(editorDirty, busy);
const people = computed(() => employees.value.map(row => ({ value: String(row.userId || row.id), label: row.name,
  department: row.departments?.find(dept => dept && typeof dept === 'object')?.name || row.departmentName || '',
  description: (row.departments || []).map(dept => dept.name).join(' / '), pinyin: row.pinyin, pinyinInitials: row.pinyinInitials })));
const bearerPeople = computed(() => people.value.map(person => ({ ...person, label: expenseBearerLabel({ name: person.label }, person) })));
const convertedIds = computed(() => new Set(projects.value.map(row => row.crmProjectId)));
const selectableRows = computed(() => crmRows.value.filter(row => !convertedIds.value.has(row.id)));
const allPageSelected = computed(() => selectableRows.value.length > 0 && selectableRows.value.every(row => selected.value.has(row.id)));
const filteredProjects = computed(() => projects.value.filter(row => `${row.name} ${row.crmProjectId} ${projectBearerNames(row, employees.value)} ${row.year} ${row.converterName}`.toLowerCase().includes(projectQuery.value.trim().toLowerCase())));
const projectPages = computed(() => Math.max(1, Math.ceil(filteredProjects.value.length / 20)));
const visibleProjects = computed(() => filteredProjects.value.slice((projectPage.value - 1) * 20, projectPage.value * 20));
let disposed = false, crmGeneration = 0, timer, attempt = null, deleteAttempt = null;
const bulkBearerNames = computed(() => bulkBearers.value.map(id => bearerPeople.value.find(row => row.value === id)?.label || '').filter(Boolean).join('、'));

watch([crmQuery, projectQuery], () => {
  const url = new URL(window.location.href);
  for (const [key, value] of [['crmProjectSearch', crmQuery.value], ['engineeringProjectSearch', projectQuery.value]]) {
    if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
  }
  window.history.replaceState(window.history.state, '', url);
});
watch(crmQuery, () => { crmPage.value = 1; crmGeneration++; clearTimeout(timer); crmLoading.value = true; timer = setTimeout(loadCrm, 250); });
watch(projectQuery, () => { projectPage.value = 1; });

async function loadCrm() {
  if (disposed) return;
  const ticket = ++crmGeneration;
  crmLoading.value = true; crmError.value = '';
  try {
    const search = new URLSearchParams({ view: 'list-lite', q: crmQuery.value, page: String(crmPage.value), pageSize: '20' });
    const data = await apiGet(`/api/crm/opportunities?${search}`);
    if (disposed || ticket !== crmGeneration) return;
    if (!Array.isArray(data.items)) throw new Error('CRM 项目列表格式异常');
    crmRows.value = data.items.filter(row => row.id && row.name && !row.deleted && !row.deletedAt).map(row => ({ id: String(row.id), name: String(row.name) }));
    crmTotal.value = Number(data.total ?? data.count ?? crmRows.value.length);
    crmPages.value = Math.max(crmPage.value + (data.hasNext ? 1 : 0), Math.ceil(crmTotal.value / 20), 1);
  } catch (reason) { if (!disposed && ticket === crmGeneration) crmError.value = reason?.message || 'CRM 项目加载失败，请重试'; }
  finally { if (!disposed && ticket === crmGeneration) crmLoading.value = false; }
}
function accept(data) {
  if (!Array.isArray(data?.items) || data.projectSettingsVersion !== 1) throw new Error('项目设置返回格式异常，请重新加载');
  projects.value = data.items; revision.value = data.revision; orgRevision.value = data.orgRevision;
  bearerSupported.value = data.projectBearerVersion >= 1; deleteSupported.value = data.projectDeleteVersion >= 1;
  supported.value = true; loaded.value = true; conflict.value = false;
  projectPage.value = Math.min(projectPage.value, projectPages.value);
}
async function load() {
  if (busy.value || disposed) return;
  loading.value = true; supported.value = false; loaded.value = false; error.value = ''; message.value = '';
  try {
    const [catalog, directory] = await Promise.all([apiGet('/api/maijie-expense/settings/projects').catch(reason => {
      if (reason?.status === 404) return null;
      throw reason;
    }), apiGet('/api/maijie-expense/directory')]);
    if (disposed) return;
    employees.value = directory.employees || [];
    if (!catalog) { supported.value = false; loaded.value = true; return; }
    if (catalog.orgRevision !== directory.orgRevision) throw new Error('员工目录已更新，请重新加载项目设置');
    accept(catalog);
  } catch (reason) { if (!disposed) error.value = reason?.message || '项目设置加载失败，请重试'; }
  finally { if (!disposed) loading.value = false; }
}
function reload() { guard.requestLeave(() => { selected.value = new Map(); editor.value = null; deleteOpen.value = false; attempt = null; void load(); void loadCrm(); }); }
function toggle(row, checked) {
  if (busy.value || crmLoading.value || !supported.value || convertedIds.value.has(row.id)) return;
  const next = new Map(selected.value);
  if (checked && next.size >= 50) { error.value = '每次最多转换 50 个项目，请先转换已选项目'; return; }
  if (checked) next.set(row.id, row); else next.delete(row.id);
  selected.value = next;
}
function togglePage(checked) {
  if (checked && new Set([...selected.value.keys(), ...selectableRows.value.map(row => row.id)]).size > 50) {
    error.value = '每次最多转换 50 个项目，请减少选择'; return;
  }
  for (const row of selectableRows.value) toggle(row, checked);
}
function openConversion() {
  if (busy.value || !supported.value || !selected.value.size || conflict.value) return;
  editorError.value = ''; bulkBearers.value = []; bulkYear.value = new Date().getFullYear(); attempt = null;
  editor.value = { action: 'convert', items: [...selected.value.values()].map(row => ({ crmProjectId: row.id, name: row.name, bearerIds: [], year: bulkYear.value })) };
  editorSnapshot.value = JSON.stringify(editor.value);
}
function localDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
function edit(row) {
  if (busy.value || conflict.value) return;
  attempt = null; deleteAttempt = null; editorError.value = '';
  editor.value = { action: 'update', items: [{ ...row, bearers: projectBearers(row), bearerIds: projectBearers(row).map(person => person.id), convertedAtLocal: localDate(row.convertedAt) }] };
  editorSnapshot.value = JSON.stringify(editor.value);
}
function applyBulk() {
  if (busy.value || !editor.value) return;
  editor.value.items.forEach(row => { if (bulkBearers.value.length) row.bearerIds = [...bulkBearers.value]; row.year = bulkYear.value; });
}
function closeEditor() { if (!deleteOpen.value) editorGuard.requestLeave(() => { editor.value = null; attempt = null; }); }
async function save() {
  if (busy.value || deleteOpen.value || !editor.value || conflict.value || !supported.value || (editor.value.action === 'update' && !editorDirty.value)) return;
  editorError.value = '';
  if (!bearerSupported.value) { editorError.value = '多人承担配置服务尚未更新，请稍后重新加载'; return; }
  const rows = editor.value.items;
  const invalid = rows.find(row => !row.name.trim() || !row.bearerIds?.length || !Number.isInteger(row.year) || row.year < 1900 || row.year > 9999);
  if (invalid) { editorError.value = '请为每个项目填写名称、费用承担人和有效年份'; return; }
  const body = { action: editor.value.action, revision: revision.value, orgRevision: orgRevision.value };
  if (body.action === 'convert') { body.confirmed = true; body.items = rows.map(row => ({ crmProjectId: row.crmProjectId, name: row.name.trim(), bearerIds: row.bearerIds, year: row.year })); }
  else {
    const row = rows[0], date = new Date(row.convertedAtLocal);
    if (!row.converterId || !row.convertedAtLocal || Number.isNaN(date.getTime())) { editorError.value = '请填写转换人员和有效转换时间'; return; }
    body.item = { id: row.id, name: row.name.trim(), bearerIds: row.bearerIds, year: row.year, converterId: row.converterId,
      convertedAt: row.convertedAtLocal === localDate(row.convertedAt) ? row.convertedAt : date.toISOString() };
  }
  const signature = JSON.stringify(body);
  if (!attempt || attempt.signature !== signature) attempt = { signature, body: { ...body, operationKey: crypto.randomUUID() } };
  saving.value = true;
  try {
    const result = await apiPost('/api/maijie-expense/settings/projects', attempt.body);
    if (disposed) return;
    accept(result);
    if (body.action === 'convert') selected.value = new Map();
    editor.value = null; attempt = null;
    message.value = body.action === 'convert' ? `已转换 ${rows.length} 个工程项目` : '工程项目已保存';
    emit('saved', message.value);
    if (body.action === 'convert') { await nextTick(); document.getElementById('engineering-project-heading')?.focus({ preventScroll: true }); }
  } catch (reason) {
    if (!disposed) { conflict.value = reason?.status === 409; editorError.value = reason?.message || '保存失败，修改已保留，请重试'; }
  } finally { if (!disposed) saving.value = false; }
}
function openDelete() {
  if (busy.value || conflict.value || !deleteSupported.value || editor.value?.action !== 'update') return;
  deleteError.value = ''; deleteOpen.value = true;
}
async function deleteProject() {
  if (busy.value || !deleteOpen.value || conflict.value || !deleteSupported.value || editor.value?.action !== 'update') return;
  const row = editor.value.items[0];
  const body = { action: 'delete', confirmed: true, revision: revision.value, orgRevision: orgRevision.value, item: { id: row.id } };
  const signature = JSON.stringify(body);
  if (!deleteAttempt || deleteAttempt.signature !== signature) deleteAttempt = { signature, body: { ...body, operationKey: crypto.randomUUID() } };
  saving.value = true; deleteError.value = '';
  try {
    const result = await apiPost('/api/maijie-expense/settings/projects', deleteAttempt.body);
    if (disposed) return;
    accept(result); deleteOpen.value = false; editor.value = null; deleteAttempt = null;
    message.value = '工程项目已删除，历史报销记录已保留'; emit('saved', message.value);
    await nextTick(); document.getElementById('engineering-project-heading')?.focus({ preventScroll: true });
  } catch (reason) {
    if (!disposed) {
      deleteError.value = reason?.message || '删除失败，请重试';
      if (reason?.status === 409) { conflict.value = true; deleteOpen.value = false; editorError.value = deleteError.value; }
    }
  } finally { if (!disposed) saving.value = false; }
}
function formatTime(value) { return new Date(value).toLocaleString('zh-CN', { hour12: false }); }
function changeCrmPage(value) { if (busy.value || crmLoading.value) return; crmPage.value = value; void loadCrm(); }
onMounted(() => { void load(); void loadCrm(); });
onBeforeUnmount(() => { disposed = true; crmGeneration++; clearTimeout(timer); });
</script>

<template>
  <section class="project-settings flex min-h-0 flex-col gap-3" aria-label="项目设置">
    <p v-if="error" class="expense-panel px-5 py-3 text-sm text-rose-700" role="alert">{{ error }} <button class="ml-2 text-blue-700 underline" :disabled="busy" @click="reload">重试</button></p>
    <p v-if="message" class="text-sm text-emerald-700" role="status">{{ message }}</p>
    <p v-if="loading" class="px-5 py-3 text-sm text-slate-500" role="status">正在加载项目设置…</p>
    <p v-else-if="loaded && !supported" class="expense-panel px-5 py-3 text-sm text-amber-700" role="status">项目设置正在预览，配套服务发布后可转换和保存工程项目。</p>
    <div class="project-settings-columns grid min-h-0 gap-3">
      <section class="expense-panel flex min-w-0 flex-col overflow-hidden" aria-labelledby="crm-project-heading">
        <header class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3"><h3 id="crm-project-heading" class="text-sm font-semibold">CRM 项目</h3><span class="text-xs text-slate-500">已选 {{ selected.size }} / 50</span></header>
        <div class="flex flex-wrap items-center gap-2 border-b border-slate-200 bg-slate-50 p-3">
          <label class="expense-table-search min-w-0 flex-1"><Search class="h-3.5 w-3.5" /><input v-model="crmQuery" :disabled="saving" type="search" placeholder="搜索项目名称或编号" aria-label="搜索 CRM 项目" /></label>
          <button type="button" class="expense-button-primary" :disabled="busy || !supported || !selected.size || conflict" @click="openConversion">转为工程项目<ArrowRight class="h-4 w-4" /></button>
        </div>
        <p v-if="selected.size" class="flex items-center justify-between gap-2 px-4 py-2 text-xs text-blue-700" role="status">跨页已选 {{ selected.size }} 个项目<button class="underline" type="button" :disabled="busy" @click="selected = new Map()">清空选择</button></p>
        <p v-if="crmLoading" class="p-4 text-sm text-slate-500" role="status">正在加载 CRM 项目…</p>
        <p v-else-if="crmError" class="p-4 text-sm text-rose-700" role="alert">{{ crmError }} <button type="button" class="underline" @click="loadCrm">重试</button></p>
        <div v-else class="project-table-scroll min-h-48 flex-1 overflow-auto">
          <table class="project-settings-table w-full text-left text-sm" aria-label="CRM 项目列表">
            <thead><tr><th class="w-10"><input type="checkbox" aria-label="选择本页可转换 CRM 项目" :checked="allPageSelected" :indeterminate="!allPageSelected && selectableRows.some(row => selected.has(row.id))" :disabled="busy || !supported || !selectableRows.length" @change="togglePage($event.target.checked)" /></th><th>项目名称</th><th class="w-20">状态</th></tr></thead>
            <tbody><tr v-for="row in crmRows" :key="row.id"><td><input type="checkbox" :aria-label="`选择 CRM 项目 ${row.name}`" :checked="selected.has(row.id)" :disabled="busy || !supported || convertedIds.has(row.id)" @change="toggle(row, $event.target.checked)" /></td><td><span class="block break-words font-medium text-slate-800">{{ row.name }}</span><small class="text-slate-500">{{ row.id }}</small></td><td class="whitespace-nowrap text-xs" :class="convertedIds.has(row.id) ? 'text-emerald-700' : 'text-slate-500'">{{ convertedIds.has(row.id) ? '已转换' : '未转换' }}</td></tr></tbody>
          </table><p v-if="!crmRows.length" class="p-8 text-center text-sm text-slate-500">{{ crmQuery ? '没有匹配的 CRM 项目' : '暂无可见的 CRM 项目' }}</p>
        </div>
        <ExpensePagination :page="crmPage" :pages="crmPages" :total="crmTotal" aria-label="CRM 项目分页" @change="changeCrmPage" />
      </section>
      <section class="expense-panel flex min-w-0 flex-col overflow-hidden" aria-labelledby="engineering-project-heading">
        <header class="flex items-center justify-between gap-3 border-b border-slate-200 px-4 py-3"><h3 id="engineering-project-heading" tabindex="-1" class="text-sm font-semibold">工程项目</h3><span class="text-xs text-slate-500">共 {{ projects.length }} 个</span></header>
        <div class="flex items-center gap-2 border-b border-slate-200 bg-slate-50 p-3"><label class="expense-table-search min-w-0 flex-1"><Search class="h-3.5 w-3.5" /><input v-model="projectQuery" type="search" placeholder="搜索项目、承担人、年份或转换人员" aria-label="搜索工程项目" /></label><button type="button" class="expense-button-secondary" :disabled="busy" @click="reload"><RefreshCw class="h-4 w-4" />重新加载</button></div>
        <div class="project-table-scroll min-h-48 flex-1 overflow-auto" tabindex="0" role="region" aria-label="工程项目表格，可横向滚动">
          <table class="project-settings-table engineering-project-table w-full text-left text-sm" aria-label="工程项目列表"><thead><tr><th>项目名称</th><th>费用承担人</th><th>年份</th><th>转换人员</th><th>转换时间</th><th>操作</th></tr></thead>
            <tbody><tr v-for="row in visibleProjects" :key="row.id"><td class="project-name-cell"><span class="block break-words font-medium text-slate-800">{{ row.name }}</span><small class="text-slate-500">{{ row.crmProjectId }}</small></td><td>{{ projectBearerNames(row, employees) }}</td><td class="tabular-nums">{{ row.year }}</td><td>{{ row.converterName }}</td><td class="text-xs tabular-nums">{{ formatTime(row.convertedAt) }}</td><td><button type="button" class="inline-flex items-center gap-1 text-blue-700 hover:underline" :aria-label="`编辑工程项目 ${row.name}`" :disabled="busy || conflict" @click="edit(row)"><Pencil class="h-3.5 w-3.5" />编辑</button></td></tr></tbody>
          </table><p v-if="!visibleProjects.length" class="p-8 text-center text-sm text-slate-500">{{ projectQuery ? '没有匹配的工程项目' : '暂无工程项目，请在左侧选择 CRM 项目并确认转换' }}</p>
        </div>
        <ExpensePagination :page="projectPage" :pages="projectPages" :total="filteredProjects.length" aria-label="工程项目分页" @change="projectPage = $event" />
      </section>
    </div>
    <PlatformDetailDrawer :open="Boolean(editor)" labelled-by="project-editor-title" :suspended="deleteOpen || editorGuard.confirmOpen.value || guard.confirmOpen.value" :close-on-backdrop="!saving" :close-on-escape="!saving" @update:open="!$event && closeEditor()">
      <template v-if="editor">
        <header class="flex shrink-0 items-start justify-between gap-3 border-b border-slate-200 bg-white p-4"><div class="flex gap-3"><span class="flex h-10 w-10 items-center justify-center rounded-full bg-blue-50 text-blue-600"><FolderKanban class="h-5 w-5" /></span><div><h2 id="project-editor-title" class="text-base font-semibold">{{ editor.action === 'convert' ? '确认转换工程项目' : '编辑工程项目' }}</h2><p class="mt-1 text-xs text-slate-500">{{ editor.action === 'convert' ? `已选 ${editor.items.length} 个 CRM 项目，核对以下信息后确认转换。` : '编辑项目资料，保存后用于后续项目选择。' }}</p></div></div><button type="button" class="rounded-full p-2 text-slate-500 hover:bg-slate-100" aria-label="关闭项目编辑" :disabled="saving" @click="closeEditor"><X class="h-5 w-5" /></button></header>
        <form id="engineering-project-form" class="min-h-0 flex-1 space-y-4 overflow-y-auto bg-slate-50 p-4" @submit.prevent="save">
          <section v-if="editor.action === 'convert'" class="rounded-lg border border-slate-200 bg-white p-4" aria-label="批量填写"><h3 class="mb-3 text-sm font-semibold">批量填写</h3><div class="grid grid-cols-2 gap-3"><div class="expense-field"><label for="project-bulk-bearer">统一费用承担人</label><PlatformTableFilterMenu input-id="project-bulk-bearer" v-model="bulkBearers" :options="bearerPeople" :disabled="saving" aria-label="统一费用承担人" mode="search" size="field" multiple searchable placeholder="选择费用承担人（可多选）" search-placeholder="搜索姓名、人员编号或拼音" /><small class="text-slate-600">{{ bulkBearerNames || '可选择多位员工' }}</small></div><div class="expense-field"><label for="project-bulk-year">统一年份</label><input id="project-bulk-year" v-model.number="bulkYear" class="expense-input" type="number" min="1900" max="9999" :disabled="saving" /></div></div><button type="button" class="expense-button-secondary mt-3" :disabled="saving" @click="applyBulk">应用到全部项目</button></section>
          <section v-for="(row, index) in editor.items" :key="row.id || row.crmProjectId" class="rounded-lg border border-slate-200 bg-white p-4" :aria-label="`项目 ${index + 1}`"><h3 class="mb-3 border-l-4 border-blue-600 pl-2 text-sm font-semibold">{{ editor.action === 'convert' ? `项目 ${index + 1}` : '项目信息' }}<span class="ml-2 font-normal text-slate-500">{{ row.crmProjectId }}</span></h3><ProjectMetadataFields v-model="editor.items[index]" :field-key="`project-${index}`" :people="people" :editing="editor.action === 'update'" :show-errors="Boolean(editorError)" :disabled="saving" /></section>
          <p v-if="editor.action === 'convert'" class="text-xs leading-5 text-slate-500">转换人员和转换时间在确认时自动记录。同一 CRM 项目只转换一次。</p>
        </form>
        <div v-if="editorError" class="shrink-0 border-t border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700" role="alert">{{ editorError }}<button v-if="conflict" class="ml-2 underline" :disabled="saving" @click="reload">重新加载</button></div>
        <footer class="flex shrink-0 justify-center gap-3 border-t border-slate-200 bg-white p-4"><button v-if="editor.action === 'update'" type="button" class="expense-button-warning mr-auto" :disabled="saving || conflict || !deleteSupported" @click="openDelete"><Trash2 class="h-4 w-4" />删除工程项目</button><button type="button" class="expense-button-secondary" :disabled="saving" @click="closeEditor">取消</button><button type="submit" form="engineering-project-form" class="expense-button-primary" :disabled="saving || conflict || (editor.action === 'update' && !editorDirty)">{{ saving ? '正在保存…' : editor.action === 'convert' ? `确认转换（${editor.items.length}）` : '保存修改' }}</button></footer>
      </template>
    </PlatformDetailDrawer>
    <PlatformConfirmDialog :open="deleteOpen" title="删除工程项目？"
      :message="`删除后将不再提供新选择，已有报销单的项目和承担人记录会保留。${editorDirty ? '当前未保存的项目编辑将一并放弃。' : ''}`"
      :busy="saving" :error="deleteError" :suspended="guard.confirmOpen.value" @cancel="!saving && (deleteOpen = false)" @confirm="deleteProject" />
    <ExpenseConfirmDialog :open="guard.confirmOpen.value" @cancel="guard.cancelLeave" @confirm="guard.discardLeave" />
    <ExpenseConfirmDialog :open="editorGuard.confirmOpen.value" @cancel="editorGuard.cancelLeave" @confirm="editorGuard.discardLeave" />
  </section>
</template>
<style scoped>
.project-settings-columns { grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); }
.project-table-scroll { max-height: 52vh; }
.project-settings-table th { position: sticky; top: 0; z-index: 1; background: var(--color-slate-50); color: var(--color-slate-600); font-size: 12px; font-weight: 600; white-space: nowrap; }
.project-settings-table th, .project-settings-table td { border-bottom: 1px solid var(--color-slate-200); padding: 10px 12px; vertical-align: middle; }
.project-settings-table tbody tr:hover { background: var(--color-blue-50); }
.project-settings-table input[type='checkbox'] { width: 16px; height: 16px; accent-color: var(--color-blue-600); }
.engineering-project-table { min-width: 680px; }
.engineering-project-table td { max-width: 160px; overflow-wrap: anywhere; }
.engineering-project-table .project-name-cell { min-width: 160px; }
</style>
