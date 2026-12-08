<script setup>
import ProjectListActions from './ProjectListActions.vue';
import { projectVisibilitySummary, openSchoolSummary } from '../ui/project-visibility.js';

import { loginSessionIdentityKey } from '@platform-ui';
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { RotateCcw } from '@lucide/vue';
import DepartmentField from './DepartmentField.vue';
import SchoolFilterSelect from './SchoolFilterSelect.vue';
import ProjectActionDialog from './ProjectActionDialog.vue';
import DesktopProjectEntry from './DesktopProjectEntry.vue';
import ProjectProposalsDrawer from './ProjectProposalsDrawer.vue';
import ProposalDrawer from './ProposalDrawer.vue';
import ProposalPagination from './ProposalPagination.vue';
import RecycleRangeFilter from './RecycleRangeFilter.vue';
import TextColumnFilter from './TextColumnFilter.vue';
import PrototypePreviewDialog from '@/components/PrototypePreviewDialog.vue';
import { schoolApi, query, time, fileMeta, downloadFile } from './api';
import { useTablePan } from './useTablePan';
import { writeAppHistory } from '@/navigation';
import './school.css';
import './proposals.css';
import './filters.css';
const props = defineProps({ session: Object,  suspended: Boolean });
const emit = defineEmits(['busy-change', 'confirm-open-change', 'dirty-change']);
const canEdit = computed(() => !!(props.session?.canManageApp || props.session?.canViewInternalPrototypes || props.session?.canViewApp));
const canManage = computed(() => !!props.session?.canManageApp);
const state = ref({}), q = ref(''), items = ref([]), schools = ref([]), people = ref([]), total = ref(0), loading = ref(false), error = ref(''), busy = ref(false), notice = ref('');
const target = ref(null), action = ref('restore'), actionError = ref('');
const previewFile = ref(null), previewFocus = ref(null);
const tablePan = useTablePan(), base = '/prototype-management/recycle/';
const summaryActions = ref(null);
const internal = computed(() => true);
const keys = ['project_type', 'department', 'q', 'name', 'school', 'owner', 'version_count_min', 'version_count_max', 'proposal_count_min', 'proposal_count_max', 'deleted_from', 'deleted_to', 'deleted_by'];
const page = computed(() => Math.max(1, Number(state.value.page) || 1));
const selected = computed(() => state.value.project || ''), proposalsProject = computed(() => state.value.project_proposals || ''), proposal = computed(() => state.value.proposal || '');
const tab = computed(() => (internal.value ? ['details','versions','activities'] : ['details','versions','proposals','activities']).includes(state.value.tab) ? state.value.tab : 'versions');
const filtered = computed(() => keys.some(key => !!state.value[key]));
const personOptions = computed(() => people.value.filter(u => u.role === 'admin').map(u => ({ value: u.id, label: `${u.name}${u.active ? '' : ' · 已停用'}` })));
let entryFocus = null;
let sequence = 0, location = window.location.pathname + window.location.search;
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
watch(target, value => emit('confirm-open-change', !!value), { flush: 'sync' });
function readLocation() { const p = new URLSearchParams(window.location.search); if (p.get('project')) { if (p.get('tab') === 'proposals') { p.set('project_proposals', p.get('project')); p.delete('project'); p.delete('tab'); } else if (!p.get('tab') || p.get('tab') === 'details') p.set('tab', 'versions'); } const next = base + (p.toString() ? '?' + p.toString() : ''); if (next !== window.location.pathname + window.location.search) writeAppHistory(next, true); state.value = Object.fromEntries(p); q.value = state.value.q || ''; location = window.location.pathname + window.location.search; }
const listKey = () => JSON.stringify([...keys, 'page'].map(key => state.value[key] || ''));
async function load() {
  if (!canEdit.value) return;
  const current = ++sequence; loading.value = true; error.value = '';
  try {
    const parameters = Object.fromEntries(keys.map(key => [key, state.value[key]]));
    const [result, directory, persons] = await Promise.all([schoolApi.list('projects/', { ...parameters, scope: 'deleted', page: page.value }), canManage.value ? schoolApi.get('schools/') : [], canManage.value ? schoolApi.get('directory/') : []]);
    if (current === sequence) { items.value = result.results; total.value = result.count; schools.value = directory; people.value = persons; }
  } catch (reason) {
    if (current === sequence) {
      if (reason.status === 404 && page.value > 1) update({ page: page.value - 1 }, false, true);
      else error.value = reason.message;
    }
  } finally { if (current === sequence) loading.value = false; }
}
function update(patch, filter = false, replace = false) {
  if (busy.value || target.value || props.suspended) return;
  const oldKey = listKey();
  state.value = Object.fromEntries(Object.entries({ ...state.value, ...(filter ? { page: null } : {}), ...patch }).filter(([, value]) => value !== '' && value != null));
  location = base + (query(state.value) ? '?' + query(state.value) : '');
  writeAppHistory(location, replace); q.value = state.value.q || ''; if (oldKey !== listKey()) load();
}
function navigate() { const old = listKey(); readLocation(); target.value = null; previewFile.value = null; if (old !== listKey()) load(); }
function filter(values) { update(values, true); }
function reset() { filter(Object.fromEntries(keys.map(key => [key, null]))); }
function open(row, tab = 'versions') { entryFocus = document.activeElement; update({ project: row.id, project_proposals: null, tab, proposal: null }); }
function openProposals(row) { entryFocus = document.activeElement; update({ project_proposals: row.id, project: null, tab: null, proposal: null }); }
function close() { update({ project: null, project_proposals: null, tab: null, proposal: null, pq: null, ps: null, pt: null, pp: null, version_scope: null }); }
async function invalidated(message) { target.value = null; notice.value = message; previewFile.value = null; close(); await load(); }
function choose(row, kind) { actionError.value = ''; action.value = kind; target.value = row; }
function preview(file) { previewFocus.value = document.activeElement; previewFile.value = fileMeta(internal.value ? { ...file, internal_project: true } : file, true); }
async function download(file) { try { await downloadFile(fileMeta(internal.value ? { ...file, internal_project: true } : file, true)); } catch (reason) { notice.value = reason.message; } }
watch(() => [selected.value, proposal.value], async (next, old) => {
  previewFile.value = null;
  if (old?.[1] && !next[1] && next[0]) { await nextTick(); requestAnimationFrame(() => document.getElementById(`school-tab-${tab.value}`)?.focus({ preventScroll: true })); }
  if (old?.[0] && !next[0]) { await nextTick(); requestAnimationFrame(() => (entryFocus?.isConnected ? entryFocus : document.querySelector(`[data-recycle-project="${CSS.escape(old[0])}"]`) || document.querySelector('[aria-label="刷新项目回收站"]'))?.focus({ preventScroll: true })); }
});
async function submit(name) {
  if (busy.value || !target.value || props.suspended) return;
  busy.value = true; actionError.value = '';
  try {
    const row = target.value;
    await schoolApi.post(`projects/${row.id}/${action.value}/`, { revision: row.revision, ...(action.value === 'purge' ? { confirm_name: name } : {}) });
    notice.value = action.value === 'restore' ? '项目已恢复。' : '项目已彻底删除，附件及平台关联清理已提交。';
    target.value = null; busy.value = false; previewFile.value = null;
    if (selected.value === row.id) close();
    if (items.value.length === 1 && page.value > 1) update({ page: page.value - 1 }, false, true);
    else await load();
    await nextTick(); document.querySelector('[aria-label="刷新项目回收站"]')?.focus();
  } catch (reason) { if ([404,409].includes(reason.status)) { busy.value = false; await invalidated(reason.message); } else actionError.value = reason.message; }
  finally { busy.value = false; }
}
defineExpose({ navigate, getLocation: () => location, discard: () => { target.value = null; } });
onBeforeUnmount(() => { sequence++; previewFile.value = null; emit('busy-change', false); emit('confirm-open-change', false); });
readLocation(); load();
</script>
<template>
  <section v-if="!canEdit" class="prototype-empty" role="alert"><h2>{{ '无权限访问原型项目回收站' }}</h2><p>仅内部编辑人员和管理员可以访问。</p></section>
  <section v-else class="prototype-workspace school-workspace project-recycle-workspace" aria-label="原型项目回收站"><div :inert="!!target || !!selected || !!proposalsProject || undefined" class="prototype-list-panel project-recycle-panel">
    <form class="prototype-toolbar school-toolbar school-filter-surface" @submit.prevent="filter({ q: q.trim() })"><strong>原型项目回收站</strong><input v-model="q" type="search" class="school-input" aria-label="搜索回收站项目" placeholder="搜索项目、学校或备注"/><button type="submit" class="prototype-button">查询</button><button type="button" class="prototype-text-button" @click="reset">重置</button><button type="button" class="prototype-button" :disabled="loading" aria-label="刷新项目回收站" @click="load"><RotateCcw :size="16"/></button></form>
    <p class="project-recycle-hint">项目及关联数据保留在回收站，恢复后重新可用。项目负责人及应用管理员可彻底删除有权管理的项目。</p><p v-if="notice" class="school-notice" role="status">{{ notice }}</p>
    <div class="prototype-table-scroll" tabindex="0" role="region" aria-label="项目回收站表格，可横向滚动" :aria-busy="loading" v-on="tablePan"><table class="prototype-table project-recycle-table"><caption class="sr-only">已删除的原型项目</caption><thead><tr><th scope="col">项目名称</th><th scope="col">内部可见范围</th><th>开放学校</th><th scope="col">负责人</th><th scope="col">版本数</th><th scope="col">提议数</th><th scope="col">删除时间</th><th scope="col">删除人</th><th scope="col">操作</th></tr>
    <tr class="prototype-filter-row school-filter-surface school-filter-table"><td><TextColumnFilter :model-value="state.name || ''" label="回收站项目名称筛选" placeholder="搜索项目名称" @update:model-value="filter({ name: $event })"/></td><td><DepartmentField compact :model-value="state.department" label="可见部门" placeholder="全部部门" @update:model-value="filter({ department: $event || null })"/></td><td><SchoolFilterSelect :model-value="state.school" :options="schools.map(s => ({ value: s.id, label: s.name }))" placeholder="全部学校" aria-label="回收站学校筛选" @update:model-value="filter({ school: $event || null })"/></td><td><SchoolFilterSelect :model-value="state.owner || ''" :options="personOptions" placeholder="全部负责人" aria-label="回收站负责人筛选" @update:model-value="filter({ owner: $event })"/></td><td><RecycleRangeFilter label="版本数筛选" :lower="state.version_count_min || ''" :upper="state.version_count_max || ''" @apply="(a,b) => filter({ version_count_min: a, version_count_max: b })"/></td><td><RecycleRangeFilter label="提议数筛选" :lower="state.proposal_count_min || ''" :upper="state.proposal_count_max || ''" @apply="(a,b) => filter({ proposal_count_min: a, proposal_count_max: b })"/></td><td><RecycleRangeFilter label="删除日期筛选" kind="date" :lower="state.deleted_from || ''" :upper="state.deleted_to || ''" @apply="(a,b) => filter({ deleted_from: a, deleted_to: b })"/></td><td><SchoolFilterSelect :model-value="state.deleted_by || ''" :options="personOptions" placeholder="全部删除人" aria-label="回收站删除人筛选" @update:model-value="filter({ deleted_by: $event })"/></td><td></td></tr></thead><tbody>
      <tr v-if="loading"><td colspan="9" class="prototype-empty" role="status">正在加载回收站…</td></tr><tr v-else-if="error"><td colspan="9" class="prototype-empty"><p role="alert">{{ error }}</p><button class="prototype-button" @click="load">重试</button></td></tr><tr v-else-if="!items.length"><td colspan="9" class="prototype-empty">{{ filtered ? '没有符合条件的项目，请调整筛选。' : '回收站为空，删除的项目将在这里保留。' }}</td></tr>
      <tr v-for="row in loading || error ? [] : items" :key="row.id" ><td class="prototype-long-text"><button type="button" class="prototype-record-name" :data-recycle-project="row.id" :title="row.name" @click="open(row)">{{ row.name }}</button></td><td><button type="button" class="prototype-text-button recycle-summary" :aria-label="`查看 ${row.name} 的内部可见范围`" :title="projectVisibilitySummary(row)" @click="summaryActions?.scope(row)">{{ projectVisibilitySummary(row) }}</button></td><td><button type="button" class="prototype-text-button recycle-summary" :aria-label="`查看 ${row.name} 的开放学校`" :title="openSchoolSummary(row)" @click="summaryActions?.schools(row)">{{ openSchoolSummary(row) }}</button></td><td>{{ row.owners.map(person => person.name).join('、') }}</td><td><button type="button" class="prototype-text-button" :aria-label="`查看 ${row.name} 的版本`" @click="open(row)">{{ row.version_count }}</button></td><td><button type="button" class="prototype-text-button" :aria-label="`查看 ${row.name} 的提议`" @click="openProposals(row)">{{ row.proposal_count }}</button></td><td>{{ time(row.deleted_at) }}</td><td>{{ row.deleted_by_name || '—' }}</td><td><div class="project-recycle-actions"><button type="button" class="prototype-text-button" :aria-label="`查看操作记录：${row.name}`" @click="open(row, 'activities')">操作记录</button><button type="button" class="prototype-text-button" :aria-label="`恢复项目：${row.name}`" @click="choose(row, 'restore')">恢复项目</button><button v-if="canEdit" type="button" class="prototype-text-button danger" :aria-label="`彻底删除项目：${row.name}`" @click="choose(row, 'purge')">彻底删除</button></div></td></tr>
    </tbody></table></div><ProposalPagination label="项目回收站" :total="total" :page="page" :pages="Math.max(1, Math.ceil(total / 20))" :busy="loading" @change="update({ page: $event })"/>
  </div><DesktopProjectEntry v-if="selected && !proposalsProject" :project-type="internal ? 'internal' : 'school'" :key="selected" :id="selected" :tab="tab" recycled :can-edit="false" :can-manage="canEdit" :suspended="suspended || !!proposal || !!target || !!previewFile" :version-scope="state.version_scope" :proposal-filters="{ q: state.pq, status: state.ps, proposal_type: state.pt, page: Number(state.pp) || 1 }" :identity-key="session?.userId" @close="close" @navigate="update($event)" @proposal="update({ proposal: $event })" @preview="preview" @download="download" @invalidated="invalidated" @restore="choose($event, 'restore')" @purge="choose($event, 'purge')"/>
  <ProjectProposalsDrawer v-if="proposalsProject" :key="`${proposalsProject}:${session?.userId}`" :id="proposalsProject" :project-type="internal ? 'internal' : 'school'" recycled :identity-key="session?.userId" :filters="{ q: state.pq, status: state.ps, proposal_type: state.pt, scope: state.pscope, page: Number(state.pp) || 1 }" :selected="proposal" :suspended="suspended || !!proposal || !!target || !!previewFile" @close="close" @navigate="update($event)" @proposal="update({ proposal: $event })" @invalidated="invalidated('项目不存在或当前无权访问。')"/>
  <ProposalDrawer v-if="proposal" :key="proposal" :id="proposal" recycled :can-edit="false" :suspended="suspended || !!previewFile" @close="update({ proposal: null })" @preview="preview" @download="download" @invalidated="invalidated"/>
  <PrototypePreviewDialog :file="previewFile" :return-focus="previewFocus" :suspended="suspended" @close="previewFile = null"/>
  <ProjectListActions ref="summaryActions" :identity-key="loginSessionIdentityKey(session)" :suspended="suspended || !!target || !!selected || !!proposalsProject"/>
  <ProjectActionDialog :open="!!target" :title="action === 'restore' ? '恢复项目' : '彻底删除项目'" :message="action === 'restore' ? `恢复“${target?.name}”及其原有版本、提议和附件，单独删除的版本仍保留在版本回收站。` : `永久删除“${target?.name}”及全部版本、提议、记录和附件，此操作无法从回收站恢复。`" :confirm-text="action === 'restore' ? '确认恢复' : '确认彻底删除'" :verification-text="action === 'purge' ? target?.name || '' : ''" :busy="busy" :error="actionError" :suspended="suspended" @cancel="target = null" @confirm="submit"/></section>
</template>
<style scoped>
.recycle-summary{display:block;max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;text-align:left}
.project-recycle-panel{display:flex;flex:1;min-height:0;flex-direction:column;min-width:0}.project-recycle-workspace{min-width:0}.school-toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:12px 16px}.school-toolbar>strong,.school-toolbar>button{flex:none;white-space:nowrap}.school-toolbar input{max-width:260px}.project-recycle-table{min-width:1730px}.project-recycle-table th:first-child{width:240px}.project-recycle-table th:nth-child(2){width:180px}.project-recycle-table th:nth-child(3){width:180px}.project-recycle-table th:nth-child(4),.project-recycle-table th:nth-child(5){width:130px}.project-recycle-table th:nth-child(6){width:190px}.project-recycle-table th:nth-child(7){width:180px}.project-recycle-table th:last-child{width:260px}.project-recycle-table th:last-child,.project-recycle-table td:last-child{position:sticky;right:0;background:var(--mj-surface,#fff);border-left:1px solid var(--mj-border);z-index:2}.project-recycle-table th:last-child{z-index:4}.project-recycle-hint{padding:0 16px;color:var(--mj-muted,#64748b);font-size:13px}.project-recycle-actions{display:flex;gap:12px;white-space:nowrap}
</style>
