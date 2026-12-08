<script setup>
import { projectVisibilitySummary, openSchoolSummary } from '../ui/project-visibility.js';

import ProjectLifecycleTabs from '../components/ProjectLifecycleTabs.vue';
import ProjectCardGrid from '../components/ProjectCardGrid.vue';
import '../project-cards.css';
import PeopleSummary from './PeopleSummary.vue';
import { useTablePan } from './useTablePan';

const tablePan = useTablePan();
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import DepartmentField from './DepartmentField.vue';
import SchoolFilterSelect from './SchoolFilterSelect.vue';
import TextColumnFilter from './TextColumnFilter.vue';
import RecycleRangeFilter from './RecycleRangeFilter.vue';
import ProjectUpdatedFilter from './ProjectUpdatedFilter.vue';
import { Plus, RotateCcw, Search, LayoutGrid, List } from '@lucide/vue';
import PrototypeFileLinks from '@/components/PrototypeFileLinks.vue';
import AttachmentPreviewWithProposal from './AttachmentPreviewWithProposal.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';

import DesktopProjectEntry from './DesktopProjectEntry.vue';
import ProjectListActions from './ProjectListActions.vue';
import ProjectProposalsDrawer from './ProjectProposalsDrawer.vue';
import ProjectOwnershipDialog from './ProjectOwnershipDialog.vue';
import SchoolSharingDialog from './SchoolSharingDialog.vue';
import ProposalDrawer from './ProposalDrawer.vue';
import ProposalForm from './ProposalForm.vue';
import ProposalTable from './ProposalTable.vue';
import ProposalSummaryAction from '../components/ProposalSummaryAction.vue';
import ProposalReviewWorkspace from '../components/ProposalReviewWorkspace.vue';
import { proposalSummaryFilters } from '../ui/proposal-summary.js';

import ProposalFeedStatus from '../components/ProposalFeedStatus.vue';
import { useProposalFeed } from '../ui/proposal-feed.js';
import SchoolSettings from './SchoolSettings.vue';
import { thumbnailApi, internalApi, projectStatuses, proposalStatuses, fileMeta as baseFileMeta, downloadFile, time, label, query } from './api';
import './school.css';
import './proposals.css';
import './filters.css';
import { loginSessionIdentityKey } from '@platform-ui';
import { writeAppHistory } from '@/navigation';
import { projectNavigation } from '../ui/project-navigation.js';
const props = defineProps({ session: Object, projectType: { type: String, default: 'school' }, mode: { type: String, default: 'projects' }, suspended: Boolean,  });
const internal = computed(() => true);
const listScroll = ref(null);
function rememberScroll() { if (props.mode === 'projects' && !loading.value) projectNavigation.saveScroll(location, listScroll.value); }
const schoolApi = internalApi;
const fileMeta = (file, recycled = false) => baseFileMeta(internal.value ? { ...file, internal_project: true } : file, recycled);
const emit = defineEmits(['dirty-change', 'busy-change', 'confirm-open-change']);
const state = ref({}), items = ref([]), total = ref(0), schools = ref([]), projects = ref([]), loading = ref(false), error = ref(''), notice = ref('');
const owners = ref([]), businessUser = ref(null), sessionError = ref('');
const proposalForm = ref(null), formDirty = ref(false), formFocus = ref(null);
const projectDrawer = ref(null), proposalDrawer = ref(null), settings = ref(null), previewFile = ref(null), previewFocus = ref(null), downloadingId = ref('');
const listActions = ref(null);
const lifecycleReady=ref(false);
const projectView=computed(()=>projectNavigation.preferredProjectView(window.location.pathname+'?'+new URLSearchParams(state.value)));
function clearedProjectFilters() {
  return { ...Object.fromEntries(Object.keys(filter).map(key => [key, null])), page: null };
}
function setProjectView(view) {
  if (!lifecycleReady.value) return;
  update({
    ...clearedProjectFilters(),
    ...projectNavigation.projectQuery(view),
    project_view: view,
    view: cardView.value ? 'cards' : 'table',
  });
}
let projectLeavingDrafts = '';
function projectLeftDrafts(event) {
  const id = event.detail?.id;
  if (id === projectId.value && projectView.value === 'drafts') projectLeavingDrafts = id;
}
window.addEventListener('prototype-project-left-drafts', projectLeftDrafts);
onBeforeUnmount(() => window.removeEventListener('prototype-project-left-drafts', projectLeftDrafts));
function projectCreated(id) {
  projectDirty.value = false;
  busy.value = false;
  update({ ...clearedProjectFilters(), filter_project: null, project: id, tab: 'workspace', project_view: 'drafts' });
  void load(true);
}

const cardView=computed(()=>projectNavigation.preferredView(window.location.pathname+'?'+new URLSearchParams(state.value))==='cards');
const cards=computed(()=>items.value.map(row=>({source:row,id:row.id,name:row.name,status:row.status,statusLabel:label(row.status,projectStatuses),
 versionLabel:row.latest_version?.version_label || (row.latest_version?.number?`V${row.latest_version.number}`:''),versionCount:row.version_count,proposalCount:row.proposal_count,
 ownerNames:row.owners?.map(person=>person.name).join('、')||row.owner_name,audience:projectVisibilitySummary(row),schools:openSchoolSummary(row),
 homepagePreview:row.homepage_preview?{attachmentId:row.homepage_preview.attachment_id,versionId:row.homepage_preview.version_id,signature:row.homepage_preview.signature,status:row.homepage_preview.status,error:row.homepage_preview.error}:undefined,
 hasPrototype:!!row.latest_attachments?.length,updatedAt:row.updated_at,updatedByName:row.updated_by_name,updatedLabel:row.updated_at?new Date(row.updated_at).toLocaleDateString('zh-CN'):'—'})));
function setView(view){if((cardView.value?'cards':'table')===view)return;rememberScroll();update({view});}
watch(cardView,async()=>{await nextTick();projectNavigation.restoreScroll(location,listScroll.value);});
let lastCoverInvalidation=0;
function coverInvalidated(){if(Date.now()-lastCoverInvalidation>5000){lastCoverInvalidation=Date.now();void load(true);}}

async function loadActionProject(id, signal) {
 const item = await schoolApi.get(`projects/${id}/`, { signal });
 const latest = (item.versions || []).filter(v => v.status === 'published' && !v.deleted_at).sort((a,b) => b.number-a.number)[0];
 return { ...item, prototypeFiles: latest ? (latest.attachments || item.attachments || []).filter(f => f.kind === 'prototype' && f.owner_id === latest.id).map(fileMeta) : [] };
}
const ownershipDialog = ref(null), sharingDialog = ref(null), sharingDirty = ref(false), ownershipDirty = ref(false);
const projectDirty = ref(false), proposalDirty = ref(false), settingsDirty = ref(false), busy = ref(false), confirmOpen = ref(false), refreshKey = ref(0);
const projectConfirmOpen = ref(false), proposalConfirmOpen = ref(false), settingsConfirmOpen = ref(false);
const previewComposer = ref(null), previewDirty = ref(false), previewBusy = ref(false), previewConfirmOpen = ref(false);
const canView = computed(() => Boolean(props.session?.canViewInternalPrototypes || props.session?.canViewApp || props.session?.canManageApp));
const canEdit = computed(() => Boolean(props.session?.canManageApp));
const canManage = computed(() => Boolean(props.session?.canManageApp));
const reviewDirty = ref(false), reviewBusy = ref(false), review = ref(null);
const dirty = computed(() => projectDirty.value || proposalDirty.value || formDirty.value || settingsDirty.value || previewDirty.value || ownershipDirty.value || sharingDirty.value || reviewDirty.value);
const filter = reactive({ q: '', department: '', school: '', status: '', sort: 'updated_desc', name: '', owner: '', remarks: '', latest_prototype: '', latest_notes: '', version_count_min: '', version_count_max: '', updated_from: '', updated_to: '', updated_by: '' });
const hasProjectFilters = computed(() => Object.keys(filter).some(key => key !== 'sort' && !!String(state.value[key] || '').trim()));
const emptyProjectHint = computed(() => hasProjectFilters.value ? '请调整搜索或筛选条件后重试。' : canEdit.value ? '创建项目后，将在这里显示。' : '当前没有可查看的项目，请联系管理员。');
const scopeOptions = computed(() => [{
  value: 'all',
  label: '全部提议'
}, {
  value: 'mine',
  label: '我提交的'
}, {
  value: 'assigned',
  label: '我负责的'
}]);
const isProposals = computed(() => props.mode === 'proposals');
const proposalSummaryOpen = ref(false), projectListSummaryOpen = ref(false);
const proposalSummaryFiltersForDisplay = computed(() => proposalSummaryFilters(proposalParameters.value, { projects: projects.value, schools: schools.value, people: creators.value, assignees: proposalOwners.value }));
const summary = ref(null), summaryError = ref(''), creators = ref([]), proposalOwners = ref([]);

const stageOptions = computed(() => [{
  value: 'pending',
  label: '受理池',
  count: summary.value?.by_status.pending
}, {
  value: 'accept',
  label: '待我受理',
  count: summary.value?.pending_for_me
}, {
  value: 'processing',
  label: '处理中',
  count: summary.value?.by_status.processing
}, {
  value: 'review',
  label: '完成待确认',
  count: summary.value?.by_status.review
}, {
  value: 'confirm',
  label: '待我确认',
  count: summary.value?.confirmation_for_me
}, {
  value: 'returned',
  label: '已退回',
  count: summary.value?.by_status.returned
}, {
  value: 'completed',
  label: '已完成',
  count: summary.value?.by_status.completed
}]);
function stageActive(value) { return state.value.attention ? state.value.attention === value : state.value.status === value; }
function selectStage(value) {
  const personal = ['accept', 'confirm'].includes(value), active = stageActive(value);
  update({ status: active || personal ? null : value, attention: !active && personal ? value : null, page: null });
}
const proposalParameters = computed(() => ({ q: state.value.q || '', school: state.value.school || '', project: state.value.filter_project || '', creator: state.value.creator || '', assignee: state.value.assignee || '', status: state.value.status || '', proposal_type: state.value.proposal_type || '', attention: state.value.attention || '', scope: state.value.scope || 'all', page: page.value }));
const hasProposalFilters = computed(() => ['q', 'school', 'filter_project', 'creator', 'assignee', 'status', 'proposal_type', 'attention'].some(key => state.value[key]));
function setProposalFilter(key, value) { update({ [key === 'project' ? 'filter_project' : key]: value || null, ...(key === 'status' ? { attention: null } : {}), page: null }); }
function resetProposalFilters() { update({ q: null, school: null, filter_project: null, creator: null, assignee: null, status: null, proposal_type: null, attention: null, page: null }); }
function scopeKey(event, index) { let next = index; if (event.key === 'ArrowRight') next = (index + 1) % scopeOptions.value.length; else if (event.key === 'ArrowLeft') next = (index + scopeOptions.value.length - 1) % scopeOptions.value.length; else if (event.key === 'Home') next = 0; else if (event.key === 'End') next = scopeOptions.value.length - 1; else return; event.preventDefault(); update({ scope: scopeOptions.value[next].value, page: null }); event.currentTarget.parentElement.querySelectorAll('[role=tab]')[next].focus(); }

const schoolOptions = computed(() => schools.value.map(school => ({ value: school.id, label: school.name })));
const pages = computed(() => Math.max(1, Math.ceil(total.value / 20)));
const page = computed(() => Math.max(1, Number(state.value.page) || 1));
const projectId = computed(() => state.value.project || '');
const proposalsProjectId = computed(() => props.mode === 'projects' ? state.value.project_proposals || '' : '');
const sharingId = computed(() => props.mode === 'projects' && lifecycleReady.value ? state.value.school_sharing || '' : '');
function closeSharing() { update({school_sharing:null}); }
async function sharingSaved() { sharingDirty.value=false; busy.value=false; update({school_sharing:null},false,true); notice.value='学校开放已保存。'; await load(true); }
function reloadSharing() { const reload = () => { sharingDialog.value?.discard(); sharingDialog.value?.reload(); }; if(sharingDirty.value) { pending=reload;confirmOpen.value=true; } else reload(); }
const ownershipId = computed(() => props.mode === 'projects' ? state.value.ownership || '' : '');
const formOpen = computed(() => state.value.proposal_mode === 'new');
const proposalId = computed(() => state.value.proposal || '');
const projectTab = computed(() => state.value.project === 'new' ? 'details' : (['details', 'versions', 'proposals', 'activities', 'workspace']).includes(state.value.tab) ? state.value.tab : 'versions');
const projectProposalFilters = computed(() => ({ scope: state.value.pscope || 'all', q: state.value.pq || '', status: state.value.ps || '', proposal_type: state.value.pt || '', page: Math.max(1, Number(state.value.pp) || 1) }));
let location = window.location.pathname + window.location.search, pending = null, sequence = 0, optionsSequence = 0;
let proposalFocusTimer = null, disposed = false, projectEntryFocus = null;
function restoreProjectEntryFocus(id) {
 const expected = location, identity = loginSessionIdentityKey(props.session);
 nextTick(() => setTimeout(() => {
  if (disposed || props.suspended || location !== expected || projectId.value || proposalsProjectId.value || loginSessionIdentityKey(props.session) !== identity) return;
  (projectEntryFocus?.isConnected ? projectEntryFocus : document.querySelector(`[data-school-project="${CSS.escape(id)}"]`) || document.querySelector('[aria-label="刷新列表"]'))?.focus({ preventScroll: true });
 }, 0));
}
function projectPanelFocus() { return document.querySelector('.school-drawer-body button, .school-drawer-body[role=region]') || document.getElementById(`school-tab-${projectTab.value}`); }
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(() => proposalSummaryOpen.value || projectListSummaryOpen.value || confirmOpen.value || projectConfirmOpen.value || proposalConfirmOpen.value || previewConfirmOpen.value || settingsConfirmOpen.value, value => emit('confirm-open-change', value), { flush: 'sync' });
watch(() => busy.value || previewBusy.value || reviewBusy.value, value => emit('busy-change', value), { flush: 'sync' });
function discard() { review.value?.discard(); projectProposals.value?.discard(); sharingDialog.value?.discard(); sharingDirty.value=false; ownershipDialog.value?.discard(); ownershipDirty.value = false; previewComposer.value?.discard(); previewDirty.value = false; proposalForm.value?.discard(); formDirty.value = false; projectDrawer.value?.discard(); proposalDrawer.value?.discard(); settings.value?.discard(); projectDirty.value = proposalDirty.value = settingsDirty.value = false; confirmOpen.value = false; }
function syncFilters() { Object.keys(filter).forEach(key => filter[key] = state.value[key] || (key === 'sort' ? 'updated_desc' : '')); }
function readLocation() {
  const parameters = new URLSearchParams(window.location.search);
  if(props.mode==='projects'&&!['drafts','mine','all'].includes(parameters.get('project_view'))){parameters.set('project_view',projectNavigation.preferredProjectView(window.location.pathname+window.location.search));window.history.replaceState(window.history.state,'',window.location.pathname+'?'+parameters.toString()+window.location.hash);}
  if (props.mode === 'projects' && !['cards','table'].includes(parameters.get('view'))) {
    parameters.set('view', projectNavigation.preferredView(window.location.pathname + window.location.search));
    window.history.replaceState(window.history.state, '', window.location.pathname + '?' + parameters.toString() + window.location.hash);
  }
  const rejectedStatus = isProposals.value && parameters.get('status') === 'rejected';
  const legacyPool = window.location.pathname.replace(/\/+$/, '') === '/prototype-management/school-proposals/pool';
  if (isProposals.value && (legacyPool || (['pending', 'confirm'].includes(parameters.get('scope'))))) {
    const confirm = parameters.get('scope') === 'confirm';
    parameters.delete('scope'); parameters.delete('attention');
    if (confirm) { parameters.delete('status'); parameters.set('attention', 'confirm'); }
    else parameters.set('status', 'pending');
    window.history.replaceState(window.history.state, '', '/prototype-management/school-proposals/?' + parameters.toString() + window.location.hash);
  }
  let legacyStatus = false;
  if (parameters.has('category')) {
    parameters.delete('category'); legacyStatus = true;
  }
  if (props.mode === 'projects' && parameters.has('sharing_status')) {
    parameters.delete('sharing_status'); legacyStatus = true;
  }
  if (rejectedStatus) {
    parameters.set('status', 'pending'); parameters.delete('page'); legacyStatus = true;
  }
  if (props.mode === 'projects' && parameters.get('ps') === 'rejected') {
    parameters.set('ps', 'pending'); parameters.delete('pp'); legacyStatus = true;
  }
  if (legacyStatus) window.history.replaceState(window.history.state, '', window.location.pathname + '?' + parameters.toString() + window.location.hash);
  if (props.mode === 'projects' && normalizeProjectEntry(parameters)) window.history.replaceState(window.history.state, '', window.location.pathname + '?' + parameters.toString() + window.location.hash);
  location = window.location.pathname + window.location.search; state.value = Object.fromEntries(new URLSearchParams(window.location.search)); syncFilters();
  if (props.mode === 'projects' && canView.value) projectNavigation.remember(location);
}
function normalizeProjectEntry(parameters) {
 const before = parameters.toString();
 const openDetails = parameters.get('edit') === '1' && parameters.has('project');
 parameters.delete('edit');
 if (parameters.get('project') && parameters.get('project') !== 'new') {
  if (openDetails) parameters.set('tab', 'details');
  else if (parameters.get('tab') === 'proposals' && !parameters.get('proposal_mode')) { parameters.set('project_proposals', parameters.get('project')); parameters.delete('project'); parameters.delete('tab'); }
  else if (!parameters.get('tab')) parameters.set('tab', 'versions');
 }
 return before !== parameters.toString();
}
const listState = value => JSON.stringify(['project_view', 'department', 'q', 'school', 'status', 'sort', 'name', 'owner', 'remarks', 'latest_prototype', 'latest_notes', 'version_count_min', 'version_count_max', 'updated_from', 'updated_to', 'updated_by', 'page', 'filter_project', 'scope', 'creator', 'assignee', 'attention'].map(key => value[key] || ''));
async function navigate() {
  rememberScroll();
  previewComposer.value?.discard(); previewFile.value = null;
  const previous = listState(state.value), wasForm = formOpen.value, oldProposal = proposalId.value, oldProject = projectId.value, oldOwnership = ownershipId.value, oldProposalsProject = proposalsProjectId.value;
  readLocation();
  if (previous !== listState(state.value)) await load(false, true);
  if (oldProposal && !proposalId.value && oldProject === projectId.value) restoreProposalFocus(oldProposal);
  if (wasForm && !formOpen.value && !proposalId.value) restoreFormFocus();
  if (oldOwnership && !ownershipId.value) restoreOwnershipFocus(oldOwnership);
  if (oldProposalsProject && !proposalsProjectId.value) restoreProjectProposalsFocus(oldProposalsProject);
  if (oldProject && !projectId.value) restoreProjectEntryFocus(oldProject);
}
function restoreProposalFocus(id) {

  const expectedLocation = location, identity = loginSessionIdentityKey(props.session);
  // Run after the closing drawer's own focus cleanup; never move the list scroll.
  nextTick(() => {
    if (disposed) return;
    window.clearTimeout(proposalFocusTimer);
    proposalFocusTimer = window.setTimeout(() => {
      proposalFocusTimer = null;
      if (disposed || location !== expectedLocation || loginSessionIdentityKey(props.session) !== identity || props.suspended || proposalId.value || formOpen.value || previewFile.value || confirmOpen.value) return;
      const target = document.querySelector(`[data-proposal-id="${CSS.escape(id)}"] .proposal-record-link`)
        || (proposalsProjectId.value ? document.querySelector('[data-project-proposals]')?.parentElement?.querySelector('[aria-label="刷新当前项目提议"]') : null)
        || document.getElementById(`school-tab-${projectTab.value}`) || document.querySelector('.proposal-toolbar button');
      target?.focus({ preventScroll: true });
    }, 0);
  });
}
defineExpose({ discard, getLocation: () => location, navigate });
function updateVersionForm(patch, reload) {
  if (busy.value || confirmOpen.value || !projectId.value || !(state.value.compose === 'version' || state.value.version_edit)) return;
  update(patch, reload, { fromVersionForm: true });
}
function update(patch, reload = false, { preserveDraft = false, fromVersionForm = false } = {}) {
  if (proposalSummaryOpen.value || props.suspended || settingsConfirmOpen.value || (props.mode === 'settings' && busy.value) || (!preserveDraft && (proposalConfirmOpen.value || (projectConfirmOpen.value && !fromVersionForm))) || ((proposalId.value || sharingId.value || ownershipId.value || proposalsProjectId.value) && busy.value)) return;
  const apply = () => {
    rememberScroll();
    const previousList = listState(state.value);
    const next = { ...state.value };
    delete next.category;
    Object.entries(patch).forEach(([key, value]) => value == null || value === '' ? delete next[key] : next[key] = String(value));
    if (props.mode === 'projects') { const normalized = new URLSearchParams(next); normalizeProjectEntry(normalized); Object.keys(next).forEach(key => delete next[key]); Object.assign(next, Object.fromEntries(normalized)); }
    const url = window.location.pathname + (query(next) ? '?' + query(next) : '');
    if (url !== location) {
      writeAppHistory(url);
    }
    const oldProject = projectId.value, oldProposal = proposalId.value, oldForm = formOpen.value, oldOwnership = ownershipId.value, oldProposalsProject = proposalsProjectId.value; location = url; state.value = next; syncFilters();
    if (props.mode === 'projects') projectNavigation.remember(location);
    if (previousList !== listState(next)) load(false, true);
    if (reload) { refreshKey.value++; }
    if (oldProposal && !next.proposal && oldProject === projectId.value) restoreProposalFocus(oldProposal);
    if (oldForm && next.proposal_mode !== 'new' && !next.proposal) restoreFormFocus();
    if (!fromVersionForm && !oldProposal && !oldForm && oldProject && next.project === oldProject && !next.proposal) nextTick(() => projectPanelFocus()?.focus());
    if (oldProject && !next.project) restoreProjectEntryFocus(oldProject);
    if (oldOwnership && !next.ownership) restoreOwnershipFocus(oldOwnership);
    if (oldProposalsProject && !next.project_proposals) restoreProjectProposalsFocus(oldProposalsProject);
  };
  if (dirty.value && !preserveDraft) { pending = () => { discard(); apply(); }; confirmOpen.value = true; }
  else apply();
}
function confirmDiscard() { const action = pending; pending = null; confirmOpen.value = false; action?.(); }
const proposalRoot = ref(null), projectProposals = ref(null);
const proposalFeed = useProposalFeed({
  key: () => isProposals.value && canView.value ? JSON.stringify([loginSessionIdentityKey(props.session), props.projectType, proposalParameters.value]) : '',
  root: () => proposalRoot.value?.querySelector('.proposal-scroll'),
  active: () => isProposals.value && !proposalSummaryOpen.value && !props.suspended && !proposalId.value && !formOpen.value && !previewFile.value && !confirmOpen.value && !proposalConfirmOpen.value,
  initialPage: () => page.value,
  read: (page, signal) => schoolApi.list('proposals/', { ...proposalParameters.value, page }, { signal }),
});
async function load(afterDelete = false, metadataOnly = false) {
  if (isProposals.value && !metadataOnly) void proposalFeed.reload({ preserve: afterDelete === true });
  if (!canView.value || props.mode === 'settings') return;
  const current = ++sequence; loading.value = true; error.value = '';
  try {
    const parameters = Object.fromEntries(Object.entries(state.value).filter(([key]) => !['school_sharing', 'ownership', 'project', 'tab', 'proposal', 'edit', 'compose', 'version_edit', 'version_scope', 'pq', 'ps', 'pp', 'proposal_mode', 'proposal_project', 'proposal_version'].includes(key)));
    let result;
    if (isProposals.value) {
      summaryError.value = '';
      const counts = schoolApi.list('proposals/summary/', proposalParameters.value).catch(() => { if (current === sequence) summaryError.value = '阶段统计加载失败，请刷新重试。'; return null; });
      const [rows, statistics] = await Promise.all([Promise.resolve({
  results: [],
  count: 0
}), counts]);
      result = rows;
      if (sequence === current) summary.value = statistics;
    } else result = await schoolApi.list('projects/', { ...parameters });
    if (sequence === current) { if (afterDelete === true && page.value > Math.max(1, Math.ceil(result.count / 20))) { update({ page: Math.max(1, Math.ceil(result.count / 20)) }); return; } if(props.mode==='projects')lifecycleReady.value=['v1', 'v2'].includes(result.capabilities?.project_lifecycle); items.value = result.results; total.value = result.count; if (internal.value && !props.session?.canViewApp) owners.value = [...new Map(result.results.flatMap(row => row.owners || []).map(person => [person.id, person])).values()]; }
  } catch (reason) { if (sequence === current) {
    if (afterDelete === true && reason.status === 404 && page.value > 1) {
      try { const first = await schoolApi.list(isProposals.value ? 'proposals/' : 'projects/', { ...(isProposals.value ? proposalParameters.value : { ...filter }), page: 1 }); if (current === sequence) update({ page: Math.max(1, Math.ceil(first.count / 20)) }); }
      catch (failure) { if (current === sequence) error.value = failure.message; }
    } else error.value = reason.message;
  } }
  finally { if (sequence === current) { loading.value = false; await nextTick(); if (sequence === current && props.mode === 'projects') { projectNavigation.restoreScroll(location, listScroll.value); if (pendingOwnershipFocus) restoreOwnershipFocus(pendingOwnershipFocus); if (pendingProposalsFocus) restoreProjectProposalsFocus(pendingProposalsFocus); } } }
}
async function loadBusinessSession() {
  sessionError.value = ''; businessUser.value = null;
  try { businessUser.value = (await schoolApi.get('session/')).user; }
  catch (reason) { sessionError.value = reason.message || '无法获取当前业务身份，请重试。'; }
}
async function loadOptions() {
  const current = ++optionsSequence;
  try {
    if (internal.value) {
      const [directory, availableSchools] = await Promise.all([canManage.value ? schoolApi.get('directory/') : [], canManage.value ? schoolApi.get('schools/') : []]);
      if (current === optionsSequence) { owners.value = directory; schools.value = availableSchools; projects.value = []; }
      return;
    }
    const options = await Promise.all([schoolApi.get('schools/'), schoolApi.get('projects/options/'), schoolApi.get('directory/'), isProposals.value ? schoolApi.get('directory/proposal-creators/') : Promise.resolve([]), isProposals.value ? schoolApi.get('directory/proposal-assignees/') : Promise.resolve([])]);
    if (current === optionsSequence) [schools.value, projects.value, owners.value, creators.value, proposalOwners.value] = options;
  } catch (reason) { if (current === optionsSequence) error.value = reason.message; }
}
function applyFilters() { update({ ...filter, page: null }); }
function resetFilters() { update({ ...clearedProjectFilters(), filter_project: null }); }
function openProject(id, tab = 'versions') { if (!projectId.value) projectEntryFocus = document.activeElement; update({ project_proposals: null, ownership: null, project: id, tab: id === 'new' ? 'details' : tab, compose: null, version_version_scope: null, proposal: null, pq: null, ps: null, pt: null, pp: null, pscope: null }); }
function openWorkspace(id, focus) { openProject(id, 'workspace'); projectEntryFocus = focus; }
function openOwnership(id) {
  if(!lifecycleReady.value)return; rememberScroll(); update({ project_proposals: null, ownership: id, project: null }); }
function openProjectProposals(id) { rememberScroll(); update({ project_proposals: id, project: null, ownership: null, proposal: null, pq: null, ps: null, pt: null, pp: null, pscope: null }); }
function closeProjectProposals() { update({ project_proposals: null, proposal: null, pq: null, ps: null, pt: null, pp: null, pscope: null }); }
function restoreProjectProposalsFocus(id) {
  const expected = location;
  nextTick(() => setTimeout(() => {
    if (disposed || props.suspended || location !== expected || proposalsProjectId.value) return;
    if (loading.value) { pendingProposalsFocus = id; return; }
    pendingProposalsFocus = '';
    (document.querySelector(`[data-project-proposals-link="${CSS.escape(id)}"]`) || document.querySelector('[aria-label="刷新列表"]'))?.focus({ preventScroll: true });
  }, 0));
}
let pendingProposalsFocus = '';
let pendingOwnershipFocus = '';
function restoreOwnershipFocus(id) {
  const expectedLocation = location;
  nextTick(() => setTimeout(() => {
    if (disposed || props.suspended || sharingId.value || ownershipId.value || location !== expectedLocation) return;
    if (loading.value) { pendingOwnershipFocus = id; return; }
    pendingOwnershipFocus = '';
    (document.querySelector(`[data-project-ownership="${CSS.escape(id)}"]`) || document.querySelector('[aria-label="刷新列表"]'))?.focus({ preventScroll: true });
  }, 0));
}
function reloadOwnership() {
  if (busy.value || props.suspended) return;
  const reload = () => { ownershipDialog.value?.discard(); ownershipDialog.value?.reload(); };
  if (ownershipDirty.value) { pending = reload; confirmOpen.value = true; } else reload();
}
async function ownershipSaved(accessLost = false, leftDrafts = false, invalidated = false) {
  const id = ownershipId.value;
  ownershipDirty.value = false; busy.value = false;
  update({ ownership: null, ...(leftDrafts && projectView.value === 'drafts' ? { project_view: 'all', page: null } : {}) }, false, { preserveDraft: true });
  notice.value = invalidated ? '项目不存在或当前无权访问，已刷新列表。' : accessLost ? '可见范围已保存，当前账号已不在可见范围。' : '';
  await Promise.all([load(true), loadOptions()]); restoreOwnershipFocus(id);
}
function closeProject() { const leftDrafts = !!projectLeavingDrafts && projectLeavingDrafts === projectId.value; projectLeavingDrafts = ''; update({...(leftDrafts?{project_view:'all',page:null}:{}), project: null, tab: null, compose: null, version_version_scope: null, pq: null, ps: null, pt: null, pp: null, pscope: null }); }
async function projectDeleted() { previewFile.value = null; previewDirty.value = previewBusy.value = previewConfirmOpen.value = false; projectDirty.value = false; closeProject(); notice.value = '项目已移入回收站。'; await load(true); loadOptions(); await nextTick(); document.querySelector('[aria-label="刷新列表"]')?.focus(); }
function saved(message = '保存成功') { projectDirty.value = proposalDirty.value = false; notice.value = message; load(); loadOptions(); }
async function proposalDeleted() {
  proposalDirty.value = false; busy.value = false; proposalConfirmOpen.value = false;
  update({ proposal: null }, false, { preserveDraft: true }); notice.value = '提议已删除。'; refreshKey.value++;
  await Promise.all([load(true), loadOptions()]);
  await nextTick();
  if (!projectId.value && !proposalId.value && !proposalsProjectId.value) document.querySelector('.proposal-toolbar button')?.focus();
}
function proposalSaved() { proposalDirty.value = false; notice.value = '提议已更新'; refreshKey.value++; load(true); loadOptions(); }
function openProposal(context = {}) {
  if (!(internal.value ? canView.value : canEdit.value) || busy.value) return;
  formFocus.value = document.activeElement;
  update({ ...(projectId.value && false ? { tab: 'proposals' } : {}), proposal_mode: 'new', proposal_project: context.project || null, proposal_version: context.version || null, proposal: null });
}
function restoreFormFocus() {
  nextTick(() => setTimeout(() => {
    const target = formFocus.value?.isConnected ? formFocus.value : document.getElementById(`school-tab-${projectTab.value}`) || document.getElementById('school-new-proposal') || document.querySelector('.prototype-create-desktop');
    target?.focus();
  }, 0));
}
function closeProposalForm() { update({ proposal_mode: null, proposal_project: null, proposal_version: null }); }
function proposalCreated(id) {
  formDirty.value = false; busy.value = false; notice.value = '提议已提交，已发送给项目负责人。'; refreshKey.value++;
  update({ proposal_mode: null, proposal_project: null, proposal_version: null, proposal: projectId.value || proposalsProjectId.value ? null : id, ...(projectId.value || proposalsProjectId.value ? { project_proposals: projectId.value || proposalsProjectId.value, project: null, tab: null, compose: null, version_pq: null, ps: null, pt: null, pp: null, pscope: null } : {}) });
  void projectProposals.value?.reset();
  load(); loadOptions();
}
async function previewProposalCreated() {
  refreshKey.value++;
  await Promise.all([load(), loadOptions(), projectDrawer.value?.refreshProposals()]);
}
function preview(file, focus) { previewFocus.value = focus || document.activeElement; previewFile.value = fileMeta(file); }
async function download(file) { if (downloadingId.value) return; downloadingId.value = file.id; try { await downloadFile(file); } catch (reason) { error.value = reason.message; } finally { downloadingId.value = ''; } }

readLocation(); loadOptions(); loadBusinessSession(); load();
onBeforeUnmount(() => { disposed = true; sequence++; optionsSequence++; window.clearTimeout(proposalFocusTimer); emit('confirm-open-change', false); emit('dirty-change', false); emit('busy-change', false); });
</script>
<template>
  <section v-if="!canView || (mode === 'settings' && !canManage)" class="prototype-empty"><h1>暂无访问权限</h1><p>请联系应用管理员分配相应权限。</p></section>
  <SchoolSettings v-else-if="mode === 'settings'" ref="settings" :state="state" :suspended="suspended || confirmOpen" @navigate="update" @dirty-change="settingsDirty = $event" @busy-change="busy = $event" @confirm-open-change="settingsConfirmOpen = $event" />
  <section v-else class="prototype-workspace school-workspace" :class="{ 'proposal-workspace': isProposals }" :aria-label="mode === 'projects' ? '原型管理工作台' : '校方提议工作台'">
    <h1 class="sr-only">{{ mode === 'projects' ? '原型管理' : '项目提议' }}</h1>
    <p v-if="sessionError" class="prototype-error" role="alert">{{ sessionError }}<button type="button" class="prototype-text-button" @click="loadBusinessSession">重新加载身份</button></p>
    <p v-if="notice" class="school-notice" role="status">{{ notice }}</p>
    <div v-if="isProposals" class="proposal-navigation" :inert="proposalSummaryOpen || proposalId || formOpen || previewFile ? true : undefined">
      <nav class="proposal-scopes" aria-label="提议范围"><div role="tablist" aria-label="校方提议范围" style="display:flex;gap:8px"><button v-for="(entry, index) in scopeOptions" :key="entry.value" type="button" role="tab" :aria-selected="(state.scope || 'all') === entry.value" :tabindex="(state.scope || 'all') === entry.value ? 0 : -1" :class="{ active: (state.scope || 'all') === entry.value }" @click="update({ scope: entry.value, page: null })" @keydown="scopeKey($event, index)">{{ entry.label }}</button></div></nav>
      <div class="proposal-stages" role="group" aria-label="提议阶段筛选" :aria-busy="loading"><button v-for="entry in stageOptions" :key="entry.value" type="button" :class="{ active: stageActive(entry.value) }" :aria-pressed="stageActive(entry.value)" :aria-label="`${entry.label}，${entry.count ?? '正在统计'}条`" @click="selectStage(entry.value)"><span>{{ entry.label }}</span><span class="proposal-stage-count" aria-hidden="true">{{ entry.count ?? '—' }}</span></button></div>
    </div>
    <div v-if="isProposals" class="proposal-panel-space" :inert="proposalSummaryOpen || proposalId || formOpen || previewFile ? true : undefined"><section ref="proposalRoot" class="proposal-shell" aria-label="校方提议列表">
      <div class="proposal-toolbar"><p class="proposal-toolbar-title">所有学校的提议与处理进度</p><div class="proposal-toolbar-actions"><button v-if="canEdit" id="school-new-proposal" type="button" class="prototype-button primary" @click="openProposal()"><Plus :size="16"/>新增提议</button><button v-if="hasProposalFilters" type="button" class="proposal-reset" @click="resetProposalFilters"><RotateCcw :size="16"/>重置</button><button type="button" class="prototype-button" :disabled="loading" @click="load"><RotateCcw :size="16"/>刷新</button></div></div>
      <p v-if="summaryError" class="proposal-inline-error" role="alert">{{ summaryError }}</p>
      <ProposalReviewWorkspace v-if="!session?.isProxying" ref="review" :project-id="proposalParameters.project || undefined" :identity-key="loginSessionIdentityKey(session)" :suspended="suspended || !canView || !!proposalId || formOpen || !!previewFile || confirmOpen || proposalConfirmOpen" @source="update({ proposal: $event })" @delivered="proposalFeed.reload({ preserve: true })" @overlay-change="proposalSummaryOpen=$event" @dirty-change="reviewDirty=$event" @busy-change="reviewBusy=$event"/>
      <ProposalSummaryAction v-else :project-id="proposalParameters.project" :query="proposalParameters" @source="update({ proposal: $event })" @applied="proposalFeed.reload({ preserve: true })" scope="全部项目提议" :filters="proposalSummaryFiltersForDisplay" :total="proposalFeed.total" :loading="loading || proposalFeed.loading || proposalFeed.loadingMore" :error="error || proposalFeed.error || proposalFeed.moreError" :suspended="suspended || !canView || !!proposalId || formOpen || !!previewFile || confirmOpen || proposalConfirmOpen" :scope-key="JSON.stringify(proposalParameters)" :identity-key="loginSessionIdentityKey(session)" @overlay-change="proposalSummaryOpen=$event"/>
      <ProposalTable :items="proposalFeed.items" :loading="proposalFeed.loading && !proposalFeed.items.length" :error="proposalFeed.error" :page="1" :filters="proposalParameters" :schools="schools" :projects="projects" :people="creators" :owners="proposalOwners" :selected="proposalId" @filter="setProposalFilter" @open="update({ proposal: $event })" @retry="proposalFeed.retry()"><template  #more><ProposalFeedStatus :feed="proposalFeed"/></template></ProposalTable>

    </section></div>
    <div v-else class="prototype-list-panel" :inert="projectId || proposalId || formOpen || previewFile || sharingId || ownershipId || proposalsProjectId ? true : undefined">
      <ProjectLifecycleTabs :model-value="projectView" :disabled="!lifecycleReady" @update:model-value="setProjectView"/>
      <p v-if="!loading && !lifecycleReady" class="prototype-error" role="status">项目草稿流程尚未就绪，当前列表仅供查看，暂不能新建或维护项目。</p>
      <form id="school-filters" class="prototype-toolbar school-filter-surface" @submit.prevent="applyFilters">
        <div class="school-section-toolbar"><label class="prototype-search"><Search :size="16" /><input v-model="filter.q" type="search" :aria-label="mode === 'projects' ? '搜索原型' : '搜索校方提议'" :placeholder="mode === 'projects' ? '搜索项目、部门、学校或需求' : '搜索标题、学校或项目'" /></label><SchoolFilterSelect v-model="filter.status" :options="mode === 'projects' ? projectStatuses : proposalStatuses" placeholder="全部状态" aria-label="状态筛选" @change="applyFilters" /><button type="submit" class="prototype-button">查询</button></div>
        <div class="prototype-toolbar-end"><div v-if="mode==='projects'" class="project-view-switch" role="group" aria-label="原型列表显示方式"><button type="button" :aria-pressed="cardView" @click="setView('cards')"><LayoutGrid :size="15" aria-hidden="true"/>卡片</button><button type="button" :aria-pressed="!cardView" @click="setView('table')"><List :size="15" aria-hidden="true"/>列表</button></div><button type="button" class="prototype-text-button" :class="{ 'prototype-desktop-only': mode === 'projects' }" @click="resetFilters">重置</button><SchoolFilterSelect v-model="filter.school" class="school-filter" :class="{ 'prototype-false-only': mode === 'projects' }" :options="schoolOptions" placeholder="全部学校" aria-label="学校筛选" @change="applyFilters" /><SchoolFilterSelect v-if="mode === 'proposals'" class="school-filter" :model-value="state.filter_project || ''" :options="projects.map(item => ({ value: item.id, label: `${item.school_name} · ${item.name}` }))" placeholder="全部项目" aria-label="项目筛选" @update:model-value="update({ filter_project: $event, page: null })" />
          <SchoolFilterSelect v-if="mode === 'projects'" v-model="filter.sort" class="prototype-sort" :options="[{ value: 'updated_desc', label: '更新时间降序' }, { value: 'updated_asc', label: '更新时间升序' }, { value: 'name_asc', label: '项目名称升序' }]" aria-label="排序方式" @change="applyFilters" /><button type="button" class="prototype-icon-button" aria-label="刷新列表" :disabled="loading" @click="load"><RotateCcw :size="16" /></button><button v-if="mode === 'projects' && canEdit" type="button" class="prototype-button primary prototype-create-desktop" :disabled="!lifecycleReady" @click="lifecycleReady && openProject('new')"><Plus :size="16" />新建原型项目</button></div>
      </form>
      <div v-if="cardView" ref="listScroll" class="project-cards-scroll" role="region" aria-label="原型卡片列表" :aria-busy="loading" @scroll.passive="rememberScroll">
        <p v-if="loading" class="project-cards-state" role="status">正在加载原型…</p>
        <div v-else-if="error" class="project-cards-state" role="alert"><p>{{ error }}</p><button type="button" class="prototype-button" @click="load">重试</button></div>
        <div v-else-if="!items.length" class="project-cards-state"><h2>{{ hasProjectFilters?'没有符合条件的项目':'没有项目' }}</h2><p>{{ emptyProjectHint }}</p></div>
        <ProjectCardGrid v-else :cards="cards" :thumbnail-api="thumbnailApi" :identity-key="loginSessionIdentityKey(session)" :show-audience="true" :suspended="suspended || !!projectId || !!proposalId || formOpen || !!previewFile || !!sharingId || !!ownershipId || !!proposalsProjectId || confirmOpen" @preview="listActions?.preview($event)" @versions="openProject($event.id,'versions')" @proposals="openProjectProposals($event.id)" @people="listActions?.people($event)" @ownership="openOwnership($event.id)" @schools="$event.can_manage_project ? update({school_sharing:$event.id}) : listActions?.schools($event)" @invalidated="coverInvalidated"/>
      </div>
      <div v-else ref="listScroll" class="prototype-table-scroll" tabindex="0" role="region" aria-label="原型表格，可横向滚动" :aria-busy="loading" v-on="tablePan" @scroll.passive="rememberScroll"><table class="prototype-table prototype-requirement-table school-project-table"><caption class="sr-only">原型项目列表</caption><thead><tr><th class="prototype-number">序号</th><th>项目名称</th><th class="prototype-desktop-only">内部可见范围</th><th  class="prototype-desktop-only">开放学校</th><th class="prototype-desktop-only">负责人</th><th>备注</th><th>状态</th><th><span class="prototype-desktop-only">版本数</span></th><th  class="prototype-desktop-only">提议</th><th>最新版本原型</th><th><span class="prototype-desktop-only">最新版本备注</span></th><th :aria-sort="filter.sort === 'updated_asc' ? 'ascending' : filter.sort === 'updated_desc' ? 'descending' : 'none'">更新时间 / 更新人</th></tr>
        <tr class="prototype-filter-row school-filter-surface school-filter-table">
          <td></td>
          <td><TextColumnFilter :model-value="state.name || ''" label="项目名称筛选" placeholder="搜索项目名称" @update:model-value="update({ name: $event || null, page: null })"/></td>
          <td><DepartmentField v-if="internal" compact v-model="filter.department" label="可见部门" placeholder="全部部门" @update:model-value="applyFilters"/><SchoolFilterSelect v-else v-model="filter.school" :options="schoolOptions" placeholder="全部学校" aria-label="学校筛选" @change="applyFilters" /></td>
          <td ><SchoolFilterSelect v-model="filter.school" :options="schoolOptions" aria-label="开放学校筛选" placeholder="全部学校" @change="applyFilters"/></td><td><SchoolFilterSelect v-model="filter.owner" :options="owners.filter(person => person.role === 'admin').map(person => ({ value: person.id, label: person.name }))" aria-label="负责人筛选" placeholder="全部负责人" @change="applyFilters" /></td><td><input v-model="filter.remarks" class="school-input" aria-label="备注筛选" placeholder="备注" form="school-filters" /></td><td><SchoolFilterSelect v-model="filter.status" :options="projectStatuses" placeholder="全部状态" aria-label="状态筛选" @change="applyFilters" /></td><td><RecycleRangeFilter label="版本数筛选" :lower="state.version_count_min || ''" :upper="state.version_count_max || ''" @apply="(min,max) => update({ version_count_min: min || null, version_count_max: max || null, page: null })"/></td><td ></td><td><input v-model="filter.latest_prototype" class="school-input" aria-label="原型附件筛选" placeholder="附件名称" form="school-filters" /></td><td><input v-model="filter.latest_notes" class="school-input" aria-label="更新日志筛选" placeholder="更新日志" form="school-filters" /></td><td><ProjectUpdatedFilter :from="state.updated_from || ''" :to="state.updated_to || ''" :by="state.updated_by || ''" :people="owners" @apply="update({ ...$event, page: null })"/></td></tr></thead>
        <tbody v-if="!loading && !error"><tr v-for="(row, index) in items" :key="row.id" :class="{ 'prototype-clickable-row': false }" ><td class="prototype-muted">{{ (page - 1) * 20 + index + 1 }}</td><td><button type="button" class="prototype-record-name" :data-school-project="row.id" :title="row.name" @click="listActions?.preview(row)">{{ row.name }}</button></td><td class="prototype-desktop-only"><button  type="button" class="prototype-text-button prototype-cell-remarks ownership-link" :data-project-ownership="row.id" :aria-label="`管理 ${row.name} 的${internal ? '可见范围' : '归属范围'}`" :title="internal ? projectVisibilitySummary(row) : row.setup_state === 'pending' ? '待完善归属' : row.school_name" @click.stop="openOwnership(row.id)">{{ internal ? projectVisibilitySummary(row) : row.setup_state === 'pending' ? '待完善归属' : row.school_name }}</button></td><td  class="prototype-desktop-only"><button type="button" class="prototype-text-button prototype-cell-remarks ownership-link" :title="openSchoolSummary(row)" :aria-label="`${row.can_manage_school_sharing ? '设置' : '查看'} ${row.name} 的学校开放`" @click="row.can_manage_school_sharing ? update({school_sharing:row.id}) : listActions?.schools(row)">{{ openSchoolSummary(row) }}</button></td><td class="prototype-desktop-only"><PeopleSummary :people="row.owners" :fallback="row.owner_name" @open="listActions?.people(row)"/></td><td><span class="prototype-cell-remarks" :title="row.remarks">{{ row.remarks || '—' }}</span></td><td><span class="prototype-status" :class="row.status">{{ label(row.status, projectStatuses) }}</span></td><td><button type="button" class="prototype-text-button" :aria-label="`查看 ${row.name} 的 ${row.version_count} 个版本`" @click="openProject(row.id, 'versions')"><span class="prototype-desktop-only">{{ row.version_count }}</span></button></td><td  class="prototype-desktop-only"><button type="button" class="prototype-text-button" :data-project-proposals-link="row.id" :aria-label="`查看 ${row.name} 的 ${row.proposal_count} 条提议`" @click.stop="openProjectProposals(row.id)">{{ row.proposal_count }}</button></td><td><PrototypeFileLinks :files="row.latest_attachments.map(fileMeta)" :max-rows="2" :downloading-id="downloadingId" @preview="preview" @download="download" @more="openProject(row.id, 'versions')" /></td><td><span class="prototype-cell-remarks prototype-desktop-only" :title="row.latest_version?.notes">{{ row.latest_version?.notes || '—' }}</span></td><td><span class="prototype-time">{{ time(row.updated_at) }}</span><p class="prototype-cell-caption">{{ row.updated_by_name }}</p></td></tr></tbody>
      </table><div v-if="error" class="prototype-error prototype-empty" role="alert">{{ error }}<button type="button" class="prototype-button" @click="load">重试</button></div><p v-else-if="loading" class="prototype-empty" role="status">正在加载原型…</p><div v-else-if="!items.length" class="prototype-empty"><h2>{{ hasProjectFilters ? '没有符合条件的项目' : '没有项目' }}</h2><p>{{ emptyProjectHint }}</p></div></div>
      <footer class="prototype-pagination"><span>共 {{ total }} 条</span><div><button type="button" class="prototype-button" :disabled="loading || page <= 1" @click="update({ page: page - 1 })">上一页</button><span>第 {{ page }} / {{ pages }} 页</span><button type="button" class="prototype-button" :disabled="loading || page >= pages" @click="update({ page: page + 1 })">下一页</button></div></footer>
    </div>
  </section>
  <ProjectListActions  ref="listActions" :identity-key="loginSessionIdentityKey(session)" :can-delete="canEdit" :load-project="loadActionProject" :delete-project="(id, revision) => schoolApi.post(`projects/${id}/delete/`, { revision })" :suspended="suspended || confirmOpen" @preview="preview" @workspace="openWorkspace" @invalidated="load(true)" @deleted="projectDeleted" @busy-change="busy = $event" @confirm-open-change="projectConfirmOpen = $event"/>
  <SchoolSharingDialog v-if="sharingId" ref="sharingDialog" :project-id="sharingId" :identity-key="loginSessionIdentityKey(session)" :suspended="suspended || confirmOpen" @close="closeSharing" @saved="sharingSaved" @reload="reloadSharing" @dirty-change="sharingDirty=$event" @busy-change="busy=$event"/>
  <ProjectOwnershipDialog v-if="canView && ownershipId" :key="`${projectType}:${ownershipId}:${loginSessionIdentityKey(session)}`" ref="ownershipDialog" :id="ownershipId" :project-type="projectType" :can-edit="canEdit" :can-manage="canManage" :identity-key="loginSessionIdentityKey(session)" :suspended="suspended || confirmOpen" @close="update({ ownership: null })" @saved="ownershipSaved" @invalidated="ownershipSaved(false, false, true)" @reload="reloadOwnership" @dirty-change="ownershipDirty = $event" @busy-change="busy = $event"/>
  <ProjectProposalsDrawer ref="projectProposals" @overlay-change="projectListSummaryOpen=$event" @dirty-change="reviewDirty=$event" @busy-change="reviewBusy=$event" :can-edit="canEdit" @propose="openProposal" v-if="canView && proposalsProjectId" :key="`${projectType}:${proposalsProjectId}:${loginSessionIdentityKey(session)}`" :id="proposalsProjectId" :project-type="projectType" :identity-key="loginSessionIdentityKey(session)" :filters="projectProposalFilters" :refresh-key="refreshKey" :selected="proposalId" :suspended="suspended || confirmOpen || Boolean(proposalId || formOpen || previewFile)" @close="closeProjectProposals" @navigate="update" @proposal="update({ proposal: $event })" @invalidated="load(true)"/>
  <component :is="DesktopProjectEntry" v-if="canView && projectId && !ownershipId && !proposalsProjectId" :key="`${projectType}:${projectId}:${loginSessionIdentityKey(session)}`" :project-type="projectType" ref="projectDrawer" :id="projectId" :return-focus="projectEntryFocus"  :identity-key="loginSessionIdentityKey(session)" @confirm-open-change="projectConfirmOpen = $event" :tab="projectTab" :compose="state.compose === 'version'" :schools="schools" :can-edit="canEdit && lifecycleReady" :can-manage="canManage && lifecycleReady" :version-id="state.version_edit" :version-scope="state.version_scope" :proposal-filters="projectProposalFilters" :refresh-key="refreshKey" :suspended="suspended || confirmOpen || Boolean(proposalId || formOpen || previewFile)" @close="closeProject" @navigate="update" @version-form-navigate="updateVersionForm" @dirty-change="projectDirty = $event" @busy-change="busy = $event" @created="projectCreated" @saved="saved" @changed="load(true)" @deleted="projectDeleted" @preview="preview" @download="download" @proposal="update({ proposal: $event })" @propose="openProposal" @invalidated="message => { notice = message; load(true); }" />
  <ProposalDrawer :project-type="projectType" v-if="proposalId" ref="proposalDrawer" :id="proposalId" :expected-project-id="proposalsProjectId" :can-edit="canEdit" :current-user-id="businessUser?.id" :suspended="suspended || confirmOpen || Boolean(formOpen || previewFile)" @close="update({ proposal: null })" @dirty-change="proposalDirty = $event" @busy-change="busy = $event" @saved="proposalSaved" @deleted="proposalDeleted" @confirm-open-change="proposalConfirmOpen = $event" @preview="preview" @download="download" />
  <ProposalForm :project-type="projectType" v-if="formOpen && (internal ? canView : canEdit)" :key="`${state.proposal_project || ''}:${state.proposal_version || ''}`" ref="proposalForm" :initial-project="state.proposal_project" :initial-version="state.proposal_version" :suspended="suspended || confirmOpen" @close="closeProposalForm" @saved="proposalCreated" @dirty-change="formDirty = $event" @busy-change="busy = $event"/>
  <section v-if="formOpen && !(internal ? canView : canEdit)" class="prototype-error" role="alert">无权限新增提议。<button class="prototype-button" @click="closeProposalForm">关闭</button></section>
  <AttachmentPreviewWithProposal :can-edit="canEdit" :can-manage="canManage" ref="previewComposer" :file="previewFile" :return-focus="previewFocus" :identity-key="loginSessionIdentityKey(session)" :can-propose="internal ? canView : canEdit && !formOpen" :suspended="suspended || confirmOpen" @close="previewFile = null" @saved="previewProposalCreated" @project-deleted="projectDeleted" @dirty-change="previewDirty = $event" @busy-change="previewBusy = $event" @confirm-open-change="previewConfirmOpen = $event" />
  <UnsavedChangesDialog :open="confirmOpen" fallback-focus-selector="#school-tab-proposals" @cancel="confirmOpen = false; pending = null" @confirm="confirmDiscard" />
</template>

<style scoped> .ownership-link { max-width: 100%; text-align: left; }
</style>
