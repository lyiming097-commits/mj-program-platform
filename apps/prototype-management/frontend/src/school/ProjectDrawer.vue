<script setup>
import PreviewEmbeddedPanel from '@/components/PreviewEmbeddedPanel.vue';
import { openSchoolSummary, projectVisibilitySummary } from '../ui/project-visibility.js';
import { attachmentTasks, attachmentRecordHref } from "@/ui/attachment-tasks.js";
import { useTablePan } from './useTablePan';
const tablePan = useTablePan();
import { computed, nextTick, onMounted, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { PlatformDetailDrawer, PlatformSearchSelect, loginSessionIdentityKey } from '@platform-ui';
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from '@/session';
import { X } from '@lucide/vue';
import PrototypeFileLinks from '@/components/PrototypeFileLinks.vue';
import { versionTableWheel as vVersionTableWheel } from './version-table-wheel';
import MultiEmployeeField from './MultiEmployeeField.vue';
import ProposalTable from './ProposalTable.vue';
import ProposalSummaryAction from '../components/ProposalSummaryAction.vue';
import ProposalReviewWorkspace from '../components/ProposalReviewWorkspace.vue';
import { proposalSummaryFilters } from '../ui/proposal-summary.js';

import ProposalFeedStatus from '../components/ProposalFeedStatus.vue';
import { useProposalFeed } from '../ui/proposal-feed.js';
import FieldError from './FieldError.vue';
import VersionNotes from './VersionNotes.vue';
import RepositoryConfigPanel from './iteration/RepositoryConfigPanel.vue';
const repositoryPanel = ref(null), repositoryDirty = ref(false), repositoryBusy = ref(false);
import VersionForm from './VersionForm.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import ProjectActionDialog from './ProjectActionDialog.vue';
import ProjectDetailsOverview from './ProjectDetailsOverview.vue';
import ProjectFieldDialog from './ProjectFieldDialog.vue';
import ProjectOwnershipDialog from './ProjectOwnershipDialog.vue';
import ProjectProposalSettings from './ProjectProposalSettings.vue';
import SchoolSharingDialog from './SchoolSharingDialog.vue';
import { iterationService } from './iteration/service';
const deleteOpen = ref(false), deleteError = ref(''), deleteStale = ref(false), deletePreparing = ref(false);
const purgeTarget = ref(null), purgeError = ref(''), purgeStale = ref(false);
const fieldErrors = ref({});
import { schoolApi as schoolService, projectStatuses, label, time, fileMeta as baseFileMeta, audit } from './api';
const props = defineProps({ id: String, projectType: { type: String, default: 'school' }, recycled: Boolean, detailsPanel: Boolean, beforeDelete: Function, embedded: Boolean, direct: Boolean, tab: { type: String, default: 'details' }, compose: Boolean, schools: Array, canEdit: Boolean, canManage: Boolean, versionId: String, versionScope: String, suspended: Boolean, proposalFilters: Object, refreshKey: Number,  identityKey: String });
const projectManage = computed(() => creating.value ? props.canManage : item.value?.can_manage_project === true);
const projectEdit = computed(() => !props.recycled && projectManage.value);
const canDelete = computed(() => !props.recycled && projectEdit.value && projectManage.value);
const pendingScopeLabel = computed(() => internal.value ? '待设置可见范围' : '待完善归属');
const internal = computed(() => true);
const schoolApi = schoolService;
const fileMeta = (file, recycled = false) => baseFileMeta(internal.value ? { ...file, internal_project: true } : file, recycled);
const emit = defineEmits(['close', 'navigate', 'version-form-navigate', 'dirty-change', 'busy-change', 'created', 'saved', 'preview', 'download', 'proposal', 'propose', 'confirm-open-change', 'collaborators-changed', 'deleted', 'invalidated', 'restore', 'purge']);
const uploadOwner = {};
onBeforeUnmount(() => attachmentTasks.releaseOwner(uploadOwner));
const versionTaskContext = { owner: uploadOwner, name: "版本附件", get verifyHref() { return attachmentRecordHref(props.id, "versions"); }, retry: () => versionForm.value?.retry(), verify: async () => { const current = await schoolApi.get(`projects/${props.id}/`); versionError.value = `当前已保存版本：${current.versions.map(v => v.number ? "V" + v.number : "草稿").join("、")}。请返回版本记录核对后再提交。`; } };
const item = ref(null), loading = ref(false), error = ref(''), saving = ref(false);
const draft = reactive({ name: '', owners: [] });
const editedField = ref('');
const fieldTrigger = ref(null);
const fieldDirty = ref(false), fieldBusy = ref(false);
const versionForm = ref(null), addVersionButton = ref(null), versionDirty = ref(false), versionConflict = ref(false), versionError = ref('');
const deletedVersions = ref([]), trashLoading = ref(false), trashError = ref(''), actionTarget = ref(null);
const proposals = ref([]), proposalTotal = ref(0), proposalLoading = ref(false), proposalError = ref('');
const proposalSummaryOpen = ref(false), proposalReviewDirty = ref(false), proposalReviewBusy = ref(false), proposalReview = ref(null);
const proposalSummaryDisplayFilters = computed(() => proposalSummaryFilters(props.proposalFilters || {}));
const proposalSearch = ref(''), proposalStatus = ref(''), proposalsRoot = ref(null);
let sequence = 0, proposalSequence = 0, trashSequence = 0;
const initial = ref('');
const memberService = computed(() => iterationService(props.id, props.recycled, props.projectType));
const busy = computed(() => saving.value || fieldBusy.value || repositoryBusy.value || sharingBusy.value || proposalSettingsBusy.value || proposalReviewBusy.value);
const creating = computed(() => props.id === 'new');
const simpleCreate = computed(() => creating.value);
const draftProject=computed(()=>item.value?.lifecycle_state==='draft');
const scopeReady = computed(() => item.value?.capabilities?.project_lifecycle === 'v2');
const pendingSetup = computed(() => item.value?.setup_state === 'pending');
const usesDetailsOverview = computed(() => props.detailsPanel && !props.recycled);
const showDetailsOverview = computed(() => activeTab.value === 'details' && !!item.value);
const editableFields = computed(() => {
  if (!usesDetailsOverview.value || !item.value?.lifecycle_state) return [];
  return [
    ...(projectEdit.value ? ['name', 'status', 'owners', 'description', 'remarks'] : []),
    ...(item.value.can_manage_collaborators && Array.isArray(item.value.collaborators) ? ['collaborators'] : []),
  ];
});
const scopeDisabled = computed(() => busy.value || loading.value || props.suspended);
function editField(field, trigger) {
  if (busy.value || loading.value || props.suspended || drawerSuspended.value) return;
  if (field === 'scope' ? projectEdit.value && scopeReady.value : editableFields.value.includes(field)) {
    fieldTrigger.value = trigger;
    editedField.value = field;
  }
}
function closeField() {
  editedField.value = '';
  fieldTrigger.value = null;
  fieldDirty.value = fieldBusy.value = false;
}
function fieldSaved(data, field) {
  const leftDrafts = draftProject.value && data.lifecycle_state === 'active';
  if (leftDrafts) window.dispatchEvent(new CustomEvent('prototype-project-left-drafts', { detail: { id: data.id } }));
  if (data.access_lost) {
    closeField();
    item.value = null;
    emit('saved', '项目已保存，当前账号已不在可见范围。');
    emit('invalidated', '当前账号已不在项目可见范围。');
    return;
  }
  item.value = data;
  closeField();
  if (field === 'collaborators') {
    emit('collaborators-changed');
    void nextTick(() => refreshMetadata());
  }
  emit('saved', null);
}
const proposalSettingsOpen = ref(false), proposalSettingsBusy = ref(false);
const sharingOpen = ref(false), sharingBusy = ref(false), sharingDirty = ref(false);
const sharingConfirm = ref(null), sharingDialog = ref(null), sharingTrigger = ref(null);
const schoolSharingStatus = computed(() => item.value?.school_sharing_status === 'open'
  ? (item.value.open_schools?.length ? openSchoolSummary(item.value) : '已开放')
  : '未开放');
const recentActivities = computed(() => [...(item.value?.activities || [])].sort(
  (first, second) => Date.parse(second.created_at) - Date.parse(first.created_at),
));
function settingsSaved(project) {
  if (project && project.id === props.id) {
    item.value = project;
    populate();
  }
  emit('saved');
}
async function dismissSchoolSharing() {
  sharingOpen.value = false;
  await nextTick();
  sharingTrigger.value?.focus({ preventScroll: true });
}
function sharingAction(action) {
  if (!sharingOpen.value || sharingBusy.value) return;
  if (sharingDirty.value) sharingConfirm.value = action;
  else applySharingAction(action);
}
function applySharingAction(action) {
  sharingConfirm.value = null;
  if (action === 'reload') void sharingDialog.value?.reload();
  else void dismissSchoolSharing();
}
function sharingSaved() {
  void refreshMetadata(true);
  settingsSaved();
  void dismissSchoolSharing();
}
const localPeople = ref([]);
const trash = computed(() => props.versionScope === 'deleted' && projectManage.value);
const canPropose = computed(() => !props.recycled && item.value?.can_create_proposal === true);
const showVersionActions = computed(() => !props.recycled && (projectEdit.value || canPropose.value));
const versions = computed(() => trash.value ? deletedVersions.value : (item.value?.versions || []));
const selectedVersion = computed(() => props.recycled || activeTab.value !== 'versions' ? null : props.compose && projectEdit.value && !item.value?.repository_enabled ? { id: 'new', notes: '', attachments: [] }
  : projectEdit.value ? versionForEdit() : null);
function versionForEdit() {
  const version = item.value?.versions.find(version => version.id === props.versionId);
  return version && !version.content_frozen ? { ...version, attachments: (version.attachments || item.value.attachments.filter(file => file.owner_id === version.id)).map(fileMeta) } : null;
}
const formOpen = computed(() => Boolean(selectedVersion.value));
const drawerSuspended = computed(() => proposalSummaryOpen.value || props.suspended || formOpen.value || Boolean(actionTarget.value)
  || Boolean(purgeTarget.value) || deleteOpen.value || sharingOpen.value || proposalSettingsOpen.value || !!editedField.value);
const latestPublishedVersionId = computed(() => (item.value?.versions || [])
  .filter(version => version.status === 'published')
  .reduce((latest, version) => !latest || version.number > latest.number ? version : latest, null)?.id);
const editing = computed(() => creating.value && projectEdit.value);
const dirty = computed(() => repositoryDirty.value || fieldDirty.value || (editing.value && initial.value && JSON.stringify(draft) !== initial.value)
  || versionDirty.value || sharingDirty.value || proposalReviewDirty.value);
watch(dirty, value => emit('dirty-change', Boolean(value)), { flush: 'sync' });
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
function propose(version = latestPublishedVersionId.value) {
  if (props.recycled || busy.value || props.suspended || !canPropose.value) return;
  if (!version) { error.value = '当前项目暂无已发布版本，请先发布版本。'; return; }
  emit('propose', { project: props.id, version });
}
function populate() {
  if (!creating.value) return;
  const session = loadLoginSession();
  const owners = session?.userId
    ? [{ platform_user_id: String(session.userId), name: session.name || String(session.userId), active: true }]
    : [];
  Object.assign(draft, { name: '', owners });
  initial.value = JSON.stringify(draft);
}
function discard() { proposalReview.value?.discard(); closeField(); repositoryPanel.value?.discard(); repositoryDirty.value = false; if (props.detailsPanel) { error.value = ''; fieldErrors.value = {}; } versionForm.value?.discard(); versionDirty.value = false; sharingDialog.value?.discard(); populate(); }
async function refreshProposals() {
  if (props.recycled || creating.value) return;
  const current = sequence;
  try {
    const data = await schoolApi.get(`projects/${props.id}/`);
    if (current === sequence && item.value) { item.value.activities = data.activities; item.value.proposal_count = data.proposal_count; }
  } catch (reason) { if (current === sequence) error.value = reason.message; }
  if (activeTab.value === 'proposals') { await proposalFeed.reload({
  preserve: true
}); }
}
async function refreshMetadata(force = false) {
  if (creating.value || (busy.value && !force)) return;
  const current = sequence;
  try {
    const data = await schoolApi.get(`projects/${props.id}/${props.recycled ? '?project_scope=deleted' : ''}`);
    if (current !== sequence || !item.value || Number(data.revision) < Number(item.value.revision)) return;
    if (editedField.value) {
      Object.assign(item.value, {
        activities: data.activities, proposal_count: data.proposal_count,
        can_manage_collaborators: data.can_manage_collaborators, can_manage_project: data.can_manage_project,
        proposal_enabled: data.proposal_enabled, can_manage_proposal_settings: data.can_manage_proposal_settings,
        can_manage_school_sharing: data.can_manage_school_sharing, school_sharing_status: data.school_sharing_status,
        open_schools: data.open_schools,
      });
    }
    else { item.value = data; populate(); }
  } catch (reason) {
    if (current === sequence) {
      error.value = reason.message;
      if ([401, 403, 404].includes(Number(reason.status || reason.code))) {
        projectInvalidated(reason.message);
      }
    }
  }
}
function projectInvalidated(message) {
  closeField();
  item.value = null;
  error.value = message;
  emit('invalidated', message);
}
defineExpose({ discard, refreshProposals, refreshMetadata, reload: load });
async function load() {
  const current = ++sequence; error.value = ''; fieldErrors.value = {};
  if (creating.value) { item.value = null; populate(); if (simpleCreate.value) { try { const people = await schoolApi.get('directory/'); if (current === sequence) localPeople.value = people; } catch (reason) { if (current === sequence) error.value = reason.message; } await nextTick(); if (current === sequence) document.getElementById('school-project-name')?.focus(); } return; }
  loading.value = true;
  try { const data = await schoolApi.get(`projects/${props.id}/${props.recycled ? '?project_scope=deleted' : ''}`); if (current === sequence) { item.value = data; populate(); } }
  catch (reason) { if (current === sequence) { error.value = reason.message; if ((props.recycled || props.direct) && [403,404,409].includes(reason.status)) emit('invalidated', reason.message); } }
  finally { if (current === sequence) loading.value = false; }
}
async function save() {
  if (!editing.value || busy.value || props.suspended) return;
  if (!draft.name.trim() || !draft.owners.length) {
    error.value = '请检查必填项。';
    fieldErrors.value = { ...(!draft.name.trim() ? { name: ['请输入项目名称。'] } : {}), ...(!draft.owners.length ? { owner_ids: ['请至少选择一名负责人。'] } : {}) };
    nextTick(() => document.querySelector('[aria-invalid="true"]')?.focus());
    return;
  }
  saving.value = true; error.value = ''; fieldErrors.value = {};
  const payload = {
    project_type: props.projectType, name: draft.name,
    owner_ids: draft.owners.filter(p => !p.platform_user_id).map(p => p.id),
    owner_platform_user_ids: draft.owners.filter(p => p.platform_user_id).map(p => p.platform_user_id),
    defer_ownership: true,
  };
  const request = sequence, identity = purgeSessionIdentity();
  try {
    const data = await schoolApi.post('projects/', payload);
    if (request !== sequence || identity !== purgeSessionIdentity()) return;
    saving.value = false; initial.value = JSON.stringify(draft); emit('dirty-change', false); emit('created', data.id);
  } catch (reason) { if (request !== sequence || identity !== purgeSessionIdentity()) return; error.value = reason.message; fieldErrors.value = reason.data?.fields || {}; }
  finally { saving.value = false; }
}
const tabs = computed(() => [{ value: 'details', label: '项目信息' }, { value: 'versions', label: '版本记录' }, { value: 'proposals', label: '提议列表' }, { value: 'activities', label: '操作记录' }]);
const dialogTitle = computed(() => creating.value ? '新建原型项目' : activeTab.value === 'details' ? '项目详情' : activeTab.value === 'activities' ? '操作记录' : activeTab.value === 'proposals' ? '提议列表' : '版本管理');
const activeTab = computed(() => tabs.value.some(tab => tab.value === props.tab) ? props.tab : 'details');
watch(() => proposalSummaryOpen.value || Boolean(actionTarget.value) || Boolean(purgeTarget.value) || deleteOpen.value || formOpen.value
  || sharingOpen.value || proposalSettingsOpen.value || !!editedField.value, value => emit('confirm-open-change', value), { flush: 'sync' });

function selectTab(index) { emit('navigate', { tab: tabs.value[(index + tabs.value.length) % tabs.value.length].value, compose: null, version_edit: null }); }
function tabKey(event, index) { if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) { event.preventDefault(); selectTab(event.key === 'Home' ? 0 : event.key === 'End' ? tabs.value.length - 1 : index + (event.key === 'ArrowRight' ? 1 : -1)); } }
function filesFor(version, kind) { return (version.attachments || item.value?.attachments || []).filter(file => file.owner_id === version.id && file.kind === kind).map(file => fileMeta(file, props.recycled)); }
function versionPerson(version) {
  const personId = version.status === 'draft' ? version.created_by_id : version.published_by_id;
  return version.published_by_name || item.value?.people.find(person => person.id === personId)?.name || '—';
}
function versionTimestamp(version) { return version.status === 'draft' ? version.created_at : version.published_at; }
function versionDate(version) {
  const value = versionTimestamp(version);
  return value ? new Date(value).toLocaleDateString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' }) : '—';
}
function versionTime(version) {
  const value = versionTimestamp(version);
  return value ? new Date(value).toLocaleTimeString('zh-CN', { hour12: false }) : '—';
}

function versionLabel(version) { return version.number ? `V${version.number}` : '草稿'; }
async function loadTrash() {
  const current = ++trashSequence;
  if (!trash.value || !props.id || creating.value) { trashLoading.value = false; trashError.value = ''; return; }
  trashLoading.value = true; trashError.value = '';
  try { const data = await schoolApi.list(`projects/${props.id}/versions/`, { scope: 'deleted', ...(props.recycled ? { project_scope: 'deleted' } : {}) }); if (current === trashSequence) deletedVersions.value = data; }
  catch (reason) { if (current === trashSequence) { trashError.value = reason.message; if ((props.recycled || props.direct) && [403,404,409].includes(reason.status)) emit('invalidated', reason.message); } }
  finally { if (current === trashSequence) trashLoading.value = false; }
}
async function saveVersion(payload) {
  if (props.recycled || saving.value || props.suspended || versionConflict.value) return;
  const request = sequence, identity = purgeSessionIdentity();
  saving.value = true; versionError.value = '';
  const { prototype_files, other_files, architecture_files, ...data } = payload;
  data.projectId = props.id;
  try {
    const groups = { prototype_files, other_files, architecture_files };
    if (props.compose) await schoolApi.version(props.id, data.notes, groups, { taskContext: versionTaskContext, prototypeFolders: data.prototypeFolders });
    else await schoolApi.updateVersion(props.versionId, data, groups, { taskContext: versionTaskContext });
  } catch (reason) {
    if (request === sequence && identity === purgeSessionIdentity()) {
      versionError.value = reason.message;
      versionConflict.value = reason.status === 409 || !!reason.uploadUncertain;
    }
    return;
  }
  finally { saving.value = false; }
  if (request !== sequence || identity !== purgeSessionIdentity()) return;
  versionForm.value?.discard(); versionDirty.value = false;
  emit('version-form-navigate', { compose: null, version_edit: null });
  emit('saved');
  await load();
}
function closeVersionForm(reload = false) {
  if (!saving.value && !props.suspended) emit('version-form-navigate', { compose: null, version_edit: null }, reload);
}
function requestVersionAction(version) { if (!props.recycled && !saving.value && !props.suspended) actionTarget.value = version; }
async function confirmVersionAction() {
  if (props.recycled || saving.value || !actionTarget.value) return;
  const target = actionTarget.value;
  actionTarget.value = null; saving.value = true; error.value = '';
  try {
    await schoolApi.post(`versions/${target.id}/${trash.value ? 'restore' : 'delete'}/`, { revision: target.revision });
    await load(); await loadTrash(); emit('saved');
  } catch (reason) { error.value = reason.message; }
  finally { saving.value = false; await nextTick(); document.getElementById('school-version-scope')?.focus(); }
}
function requestVersionPurge(version) {
  if (!projectManage.value || props.recycled || props.suspended || busy.value || loading.value || !trash.value) return;
  purgeTarget.value = version; purgeError.value = ''; purgeStale.value = false;
}
const purgeSessionIdentity = () => loginSessionIdentityKey(loadLoginSession());
function purgeIdentityChanged() {
  // The shell retains drafts and blocks writes until identity refresh is
  // confirmed, so its session prop can intentionally lag the session store.
  if (props.identityKey && props.identityKey !== purgeSessionIdentity()) { purgeTarget.value = null; purgeError.value = ''; }
}
onMounted(() => window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, purgeIdentityChanged));
onBeforeUnmount(() => window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, purgeIdentityChanged));
async function purgeVersion() {
  if (!purgeTarget.value || !projectManage.value || props.recycled || props.suspended || busy.value || purgeStale.value) return;
  const target = purgeTarget.value, current = sequence, identity = purgeSessionIdentity();
  saving.value = true; purgeError.value = '';
  try {
    await schoolApi.post(`versions/${target.id}/purge/`, { revision: target.revision });
    if (current !== sequence || identity !== purgeSessionIdentity() || !projectManage.value) return;
    purgeTarget.value = null;
    emit('saved', '版本已彻底删除，仅回收末尾编号；附件正在后台清理。'); await load(); await loadTrash();
  } catch (reason) {
    if (current !== sequence || identity !== purgeSessionIdentity() || !projectManage.value) return;
    purgeError.value = reason.message;
    purgeStale.value = reason.status === 404 || ['VERSION_REVISION_CONFLICT', 'VERSION_NOT_DELETED'].includes(reason.data?.code);
  } finally {
    saving.value = false;
    if (identity === purgeSessionIdentity() && !purgeTarget.value) { await nextTick(); document.getElementById('school-version-scope')?.focus({ preventScroll: true }); }
  }
}
async function reloadPurgeVersions() {
  if (saving.value) return;
  purgeTarget.value = null; await load(); await loadTrash();
  await nextTick(); document.getElementById('school-version-scope')?.focus({ preventScroll: true });
}
watch([() => props.id, () => props.identityKey, () => projectManage.value, () => false, () => props.tab, () => props.versionScope], () => { purgeTarget.value = null; });
watch(() => [props.id, props.versionScope, props.refreshKey], loadTrash, { immediate: true });
watch(() => [props.compose, props.versionId], () => { versionError.value = ''; versionConflict.value = false; });

const proposalFeed = useProposalFeed({
  key: () => item.value && activeTab.value === 'proposals' ? JSON.stringify([props.id, props.projectType, props.recycled, props.identityKey, props.proposalFilters]) : '',
  root: () => proposalsRoot.value?.querySelector('.proposal-scroll'),
  active: () => activeTab.value === 'proposals' && !drawerSuspended.value,
  initialPage: () => props.proposalFilters?.page || 1,
  read: (page, signal) => schoolApi.list('proposals/', { project: props.id, scope: props.proposalFilters?.scope || 'all', q: props.proposalFilters?.q || '', status: props.proposalFilters?.status || '', proposal_type: props.proposalFilters?.proposal_type || '', page, ...(props.recycled ? { project_scope: 'deleted' } : {}) }, { signal }),
  invalidated: reason => emit('invalidated', reason.message),
});
watch(() => props.refreshKey, () => { if (activeTab.value === 'proposals') void proposalFeed.reload({ preserve: true }); });
async function loadProposals() {
  return;

}
function applyProposalFilters() { emit('navigate', { pq: proposalSearch.value, ps: proposalStatus.value, pp: null }); }
watch(() => [props.id, props.refreshKey], load, { immediate: true });
watch(() => props.identityKey, () => { closeField(); item.value = null; void load(); });
watch(() => JSON.stringify([activeTab.value, item.value?.id, props.proposalFilters, props.refreshKey]), () => {
  proposalSearch.value = props.proposalFilters?.q || ''; proposalStatus.value = props.proposalFilters?.status || '';
  if (activeTab.value === 'proposals') loadProposals();
}, { immediate: true });
onBeforeUnmount(() => { sequence++; proposalSequence++; trashSequence++; emit('confirm-open-change', false); emit('dirty-change', false); emit('busy-change', false); });
async function requestProjectDelete() {
  if (!canDelete.value || busy.value || loading.value || props.suspended || deletePreparing.value) return;
  const trigger = document.activeElement;
  deletePreparing.value = true;
  const current = sequence, identity = purgeSessionIdentity();
  try {
    if (props.beforeDelete && !await props.beforeDelete()) return;
    if (current !== sequence || identity !== purgeSessionIdentity() || !canDelete.value || props.suspended) return;
    deletePreparing.value = false; await nextTick();
    if (current !== sequence || identity !== purgeSessionIdentity() || !canDelete.value || props.suspended) return;
    if (trigger instanceof HTMLElement && trigger.isConnected && !trigger.closest('[inert]')) trigger.focus({ preventScroll: true });
    deleteError.value = ''; deleteStale.value = false; deleteOpen.value = true;
  } finally { deletePreparing.value = false; }
}
async function reloadDeleteProject() {
  if (busy.value) return;
  await load(); deleteError.value = error.value; deleteStale.value = !!error.value;
}
async function deleteProject() {
  if (!canDelete.value || busy.value || loading.value || props.suspended || deleteStale.value || !item.value) return;
  const current = sequence, identity = purgeSessionIdentity();
  saving.value = true; deleteError.value = '';
  try {
    await schoolApi.post(`projects/${item.value.id}/delete/`, { revision: item.value.revision });
    if (current !== sequence || identity !== purgeSessionIdentity()) return;
    deleteOpen.value = false; saving.value = false; await nextTick(); emit('deleted');
  } catch (reason) {
    if (current !== sequence || identity !== purgeSessionIdentity()) return;
    deleteError.value = reason.message; deleteStale.value = [403,404,409].includes(reason.status);
  } finally { if (current === sequence && identity === purgeSessionIdentity()) saving.value = false; }
}
</script>
<template>
  <component :is="embedded ? PreviewEmbeddedPanel : PlatformDetailDrawer" :open="Boolean(id)" :suspended="drawerSuspended" :close-on-backdrop="!busy" :close-on-escape="!busy" :aria-label="embedded ? detailsPanel ? '项目详情内容' : '版本管理' : undefined" :class="{ 'preview-project-details': detailsPanel }" :labelled-by="embedded ? undefined : 'school-project-title'" @close="emit('close')">
    <header v-if="!embedded" class="prototype-drawer-header" :data-prototype-dialog="simpleCreate ? 'compact' : undefined" :data-project-create="simpleCreate ? '' : undefined" :data-version-layout="simpleCreate ? undefined : ''"><div class="prototype-drawer-title"><div><h2 id="school-project-title">{{ direct ? dialogTitle : simpleCreate ? '新建原型项目' : creating ? '新建原型' : item?.name || '原型详情' }}</h2><p v-if="!simpleCreate"><span v-if="direct">{{ item?.name }} · </span>{{ pendingSetup ? pendingScopeLabel : internal ? item ? projectVisibilitySummary(item) : '内部项目' : item?.school_name || '学校项目' }}<span v-if="item" class="prototype-status" :class="item.status">{{ label(item.status, projectStatuses) }}</span></p></div></div><button type="button" class="prototype-icon-button" :aria-label="direct ? `关闭${dialogTitle}` : '关闭原型详情'" :disabled="busy" @click="emit('close')"><X :size="18" /></button></header>
    <nav v-if="!direct && !creating" class="prototype-detail-tabs" role="tablist" aria-label="项目详情导航"><button v-for="(entry, index) in tabs" :id="`school-tab-${entry.value}`" :key="entry.value" type="button" role="tab" :aria-selected="activeTab === entry.value" :tabindex="activeTab === entry.value ? 0 : -1" :class="{ active: activeTab === entry.value }" :disabled="busy" @click="selectTab(index)" @keydown="tabKey($event, index)">{{ entry.label }}</button></nav>
    <div class="school-drawer-body" :class="{ 'school-drawer-body--list': !creating && ['versions', 'proposals'].includes(activeTab) }" :role="direct ? 'region' : 'tabpanel'" :tabindex="direct ? -1 : undefined" :aria-labelledby="embedded ? undefined : direct ? 'school-project-title' : creating ? undefined : `school-tab-${activeTab}`">
      <p v-if="loading" role="status">正在加载项目…</p><div v-if="error" class="prototype-error" role="alert">{{ error }} <button v-if="!item" type="button" class="prototype-text-button" :disabled="busy || suspended" @click="emit('navigate', direct ? {} : { compose: null }, true)">刷新项目</button></div>
      <section v-if="recycled && item" class="prototype-info-section"><h3>回收站信息 · 只读</h3><dl class="prototype-fields"><div class="prototype-field"><dt>删除人</dt><dd>{{ item.deleted_by_name || '—' }}</dd></div><div class="prototype-field"><dt>删除时间</dt><dd>{{ time(item.deleted_at) }}</dd></div><div class="prototype-field"><dt>保留版本数（含单独删除）</dt><dd>{{ item.version_count }}</dd></div><div class="prototype-field"><dt>保留提议数</dt><dd>{{ item.proposal_count || 0 }}</dd></div></dl></section><ProjectDetailsOverview v-if="showDetailsOverview"
        :name="item.name" :stage="label(item.status, projectStatuses)" :owners="item.owners?.map(person => person.name).join('、') || item.owner_name"
        :collaborators="item.collaborators?.map(person => person.name + (person.active ? '' : '（已停用）')).join('、') || (item.collaborators ? '未添加' : '暂时无法读取')"
        :description="item.description" :remarks="item.remarks" :scope="projectVisibilitySummary(item)"
        :private-draft="draftProject || pendingSetup" :can-configure-scope="projectEdit && scopeReady"
        :proposal-enabled="item.proposal_enabled" :school-sharing="schoolSharingStatus" :settings-visible="!recycled"
        :editable="editableFields" :disabled="busy || suspended || loading" @edit="editField">
        <template #scope>
          <button v-if="projectEdit && scopeReady" type="button" class="prototype-button" :disabled="scopeDisabled" @click="editField('scope', $event.currentTarget)">
            {{ draftProject || pendingSetup ? '配置可见范围' : '管理可见范围' }}
          </button>
        </template>
        <template #proposal>
          <ProjectProposalSettings v-if="typeof item.proposal_enabled === 'boolean'" :project-id="id" :identity-key="identityKey"
            :revision="item.revision" :enabled="item.proposal_enabled" :can-manage="item.can_manage_proposal_settings" :api="schoolApi"
            :disabled="saving || repositoryBusy || sharingOpen" :suspended="suspended" @open-change="proposalSettingsOpen = $event"
            @busy-change="proposalSettingsBusy = $event" @saved="settingsSaved" @permission-change="refreshMetadata(true)"/>
        </template>
        <template #school-sharing>
          <button v-if="item.can_manage_school_sharing" ref="sharingTrigger" type="button" class="prototype-button" :disabled="scopeDisabled" @click="sharingOpen = true">
            管理学校开放
          </button>
        </template>
      </ProjectDetailsOverview>
      <section v-else-if="creating && editing" class="prototype-info-section">
        <form id="school-project-form" @submit.prevent="save">
          <fieldset class="prototype-fields project-create-fields" :disabled="busy || suspended">
            <div class="prototype-field">
              <label for="school-project-name">项目名称<span aria-hidden="true"> *</span></label>
              <input id="school-project-name" v-model="draft.name" :aria-invalid="Boolean(fieldErrors.name)"
                aria-describedby="school-error-name" required maxlength="200"/>
              <FieldError :errors="fieldErrors" field="name"/>
            </div>
            <div class="prototype-field">
              <label for="school-project-owner">负责人<span aria-hidden="true"> *</span></label>
              <MultiEmployeeField v-model="draft.owners" :people="localPeople" input-id="school-project-owner"
                :disabled="busy || suspended" :invalid="Boolean(fieldErrors.owner_ids || fieldErrors.owner_platform_user_ids)"/>
              <FieldError :errors="fieldErrors" field="owner_platform_user_ids"/>
              <FieldError :errors="fieldErrors" field="owner_ids"/>
            </div>
          </fieldset>
        </form>
      </section>

      <RepositoryConfigPanel v-if="detailsPanel && item && item.lifecycle_state" ref="repositoryPanel" :key="`${id}:${identityKey}`" :service="memberService" :identity-key="identityKey" :recycled="recycled" :collapsible="usesDetailsOverview" :suspended="suspended || saving || !!editedField" @changed="refreshMetadata(); emit('collaborators-changed'); emit('saved')" @dirty-change="repositoryDirty=$event" @busy-change="repositoryBusy=$event"/>

      <section v-if="activeTab === 'versions' && !creating" class="school-list-section">
        <div class="school-section-toolbar"><h3>{{ trash ? '版本回收站' : '版本记录' }}</h3><button v-if="projectManage" id="school-version-scope" type="button" class="prototype-button" :disabled="saving" @click="emit('navigate', { version_scope: trash ? null : 'deleted', compose: null, version_edit: null })">{{ trash ? '返回版本记录' : '版本回收站' }}</button><button v-if="projectEdit && !trash && !item?.repository_enabled" ref="addVersionButton" type="button" class="prototype-button primary" :disabled="saving" @click="emit('navigate', { compose: 'version', version_version_scope: null })">新增版本</button></div>
        <div v-on="tablePan" v-version-table-wheel class="prototype-table-scroll prototype-version-scroll prototype-desktop-only school-version-scroll" :class="{ 'has-version-actions': showVersionActions }" tabindex="0" role="region" aria-label="版本记录表格，可横向滚动" :aria-busy="loading || trashLoading">
          <table class="prototype-table prototype-version-table school-version-table">
            <caption class="sr-only">项目版本记录</caption>
            <colgroup>
              <col class="school-version-col-number" /><col class="school-version-col-notes" /><col class="school-version-col-prototype" />
              <col class="school-version-col-attachment" /><col class="school-version-col-attachment" /><col class="school-version-col-publication" />
              <col v-if="showVersionActions" class="school-version-col-actions" />
            </colgroup>
            <thead><tr><th scope="col" class="school-version-number">版本</th><th scope="col">更新日志</th><th scope="col">原型附件</th><th scope="col">架构图</th><th scope="col">其他附件</th><th scope="col">发布信息</th><th v-if="showVersionActions" scope="col" class="school-version-actions">操作</th></tr></thead>
            <tbody>
              <tr v-for="version in versions" :key="`${id}-${version.id}`">
                <td class="school-version-number"><strong>{{ version.status === 'draft' ? '—' : `V${version.number}` }}</strong><span v-if="version.status === 'draft' && !item?.repository_enabled" class="school-version-badge is-draft">草稿</span><template v-else><span class="school-version-badge is-published">已发布</span><span v-if="!trash && version.id === latestPublishedVersionId" class="school-version-badge">最新</span></template></td>
                <td><p v-if="version.content_frozen" class="prototype-help">曾向学校开放，内容已冻结；修改请新增版本。</p><VersionNotes :text="version.notes" :version-label="version.status === 'draft' ? '草稿' : `V${version.number}`" :disabled="saving" /></td>
                <td v-for="kind in ['prototype', 'architecture', 'other']" :key="kind"><template v-if="trash"><span v-for="file in filesFor(version, kind)" :key="file.id" class="school-deleted-file" :title="file.name">{{ file.name }}</span><span v-if="!filesFor(version, kind).length" class="prototype-muted">—</span></template><PrototypeFileLinks v-else :files="filesFor(version, kind)" :disabled="saving" @preview="emit('preview', $event)" @download="emit('download', $event)" /></td>
                <td><div class="school-version-publication"><span class="school-version-person" :title="versionPerson(version)">{{ versionPerson(version) }}</span><time :datetime="versionTimestamp(version)"><span>{{ versionDate(version) }}</span><span>{{ versionTime(version) }}</span></time><span v-if="version.status === 'draft' && !item?.repository_enabled" class="school-version-unpublished">未发布</span><small v-if="version.updated_by_name" :title="time(version.updated_at)">修改：{{ version.updated_by_name }}</small><small v-if="trash">删除：{{ version.deleted_by_name }}<br />{{ time(version.deleted_at) }}</small></div></td>
                <td v-if="showVersionActions" class="school-version-actions"><div class="school-version-action-group"><button v-if="trash" type="button" class="prototype-text-button" :disabled="saving" :aria-label="`恢复${versionLabel(version)}`" @click="requestVersionAction(version)">恢复</button><button v-if="trash && projectManage && !recycled" type="button" class="prototype-text-button danger" :disabled="saving" :aria-label="`彻底删除${versionLabel(version)}`" @click="requestVersionPurge(version)">彻底删除</button><template v-else-if="!trash"><button v-if="canPropose && version.status === 'published'" type="button" class="prototype-text-button" :disabled="saving" :aria-label="`针对V${version.number}提议`" @click="propose(version.id)">针对该版本提议</button><button v-if="projectEdit && !version.content_frozen" type="button" class="prototype-text-button" :disabled="saving" :aria-label="`修改${versionLabel(version)}`" @click="emit('navigate', { version_edit: version.id, compose: null })">修改</button><button v-if="projectManage" type="button" class="prototype-text-button danger" :disabled="saving || version.school_open" :title="version.school_open ? '请先撤销版本开放' : undefined" :aria-label="`删除${versionLabel(version)}`" @click="requestVersionAction(version)">删除</button></template></div></td>
              </tr>
              <tr v-if="!loading && !trashLoading && !versions.length"><td :colspan="showVersionActions ? 7 : 6" class="school-version-empty"><p>{{ trash ? '回收站为空' : '暂无版本记录' }}</p><span>{{ trash ? '删除的版本将在这里保留，可恢复原版本与附件。' : projectEdit ? '点击“新增版本”上传附件并记录本次更新。' : '项目发布版本后将在此展示。' }}</span></td></tr>
            </tbody>
          </table>
        </div>
        <p v-if="trashLoading" role="status">正在加载回收站…</p><p v-if="trashError" class="prototype-error" role="alert">{{ trashError }} <button type="button" class="prototype-text-button" @click="loadTrash">重试</button></p><p v-if="versionId && !selectedVersion && !loading" class="prototype-error" role="alert">{{ item?.versions.find(v => v.id === versionId)?.content_frozen ? '此版本曾向学校开放，附件、入口和备注已永久冻结，请新增版本。' : '版本不存在、已删除或无权限修改。' }}</p>


      </section>
      <section ref="proposalsRoot" v-if="activeTab === 'proposals'" class="proposal-related school-list-section">
        <div v-if="internal" class="school-section-toolbar prototype-desktop-only project-proposal-toolbar"><h3>提议列表</h3><PlatformSearchSelect class="project-proposal-scope" :model-value="proposalFilters?.scope || 'all'" aria-label="当前项目提议范围" :options="[{ value: 'all', label: '全部提议' }, { value: 'mine', label: '我提交的' }, { value: 'assigned', label: '我负责的' }]" @update:model-value="emit('navigate', { pscope: $event, pp: null })"/></div>
        <ProposalReviewWorkspace v-if="!recycled && item?.lifecycle_state === 'active' && item?.can_manage_project && !loadLoginSession()?.isProxying" ref="proposalReview" :project-id="id" :project-name="item.name" :identity-key="identityKey" :suspended="suspended || formOpen || !!actionTarget || !!purgeTarget || deleteOpen" @overlay-change="proposalSummaryOpen=$event" @source="emit('proposal',$event)" @delivered="proposalFeed.reload({preserve:true})" @dirty-change="proposalReviewDirty=$event" @busy-change="proposalReviewBusy=$event"/>
        <ProposalSummaryAction v-else-if="internal" :project-id="recycled ? undefined : id" :query="proposalFilters" @source="emit('proposal', $event)" @applied="proposalFeed.reload({ preserve: true })" :scope="item?.name" :filters="proposalSummaryDisplayFilters" :total="proposalFeed.total" :loading="loading || proposalFeed.loading || proposalFeed.loadingMore" :error="error || proposalFeed.error || proposalFeed.moreError" :suspended="suspended || formOpen || !!actionTarget || !!purgeTarget || deleteOpen" :scope-key="JSON.stringify([id, activeTab, proposalFilters])" :identity-key="identityKey" @overlay-change="proposalSummaryOpen=$event"/>
        <ProposalTable project-only :page="1" :filters="{ q: proposalFilters?.q || '', status: proposalFilters?.status || '', proposal_type: proposalFilters?.proposal_type || '' }" @filter="(key, value) => emit('navigate', { [{ q: 'pq', status: 'ps', proposal_type: 'pt' }[key]]: value || null, pp: null })" :items="proposalFeed.items" :loading="proposalFeed.loading && !proposalFeed.items.length" :error="proposalFeed.error" @open="emit('proposal', $event)" @retry="proposalFeed.retry()"><template  #more><ProposalFeedStatus :feed="proposalFeed"/></template></ProposalTable>
      </section>
      <component :is="usesDetailsOverview ? 'details' : 'section'" v-if="activeTab === 'activities' || detailsPanel && item"
        class="prototype-info-section" :class="{ 'project-details-activity': usesDetailsOverview }">
        <summary v-if="usesDetailsOverview">
          <strong>操作记录</strong><span class="prototype-muted">{{ recentActivities[0] ? '最近 · ' + recentActivities[0].action : '暂无操作记录' }}</span>
        </summary>
        <h3 v-else>操作记录</h3>
        <ol v-if="recentActivities.length" class="school-timeline">
          <li v-for="record in usesDetailsOverview ? recentActivities : item?.activities" :key="record.id">
            <strong>{{ record.action }}</strong><small>{{ time(record.created_at) }} · {{ audit(record, item.people) }}</small>
            <p class="prototype-long-text">{{ record.body }}</p>
          </li>
        </ol>
        <p v-else-if="!usesDetailsOverview" class="prototype-muted">暂无操作记录</p>
      </component>
      <div v-if="showDetailsOverview && canDelete" class="project-details-delete">
        <button type="button" class="prototype-button danger" :disabled="busy || suspended || deletePreparing" @click="requestProjectDelete">删除项目</button>
      </div>
    </div>
    <footer v-if="!embedded" class="prototype-drawer-footer">
      <template v-if="editing">
        <button type="button" class="prototype-button" :disabled="busy" @click="emit('close')">取消</button>
        <button type="submit" form="school-project-form" class="prototype-button primary" :disabled="busy">
          {{ saving ? '保存中…' : '创建项目' }}
        </button>
      </template>
      <template v-else-if="direct">
        <button v-if="activeTab !== 'details' && !recycled" type="button" class="prototype-button"
          :disabled="busy || loading || suspended" @click="emit('navigate', { tab: 'details' })">项目详情</button>
        <button type="button" class="prototype-button" :disabled="busy" @click="emit('close')">关闭</button>
      </template>
      <template v-else>
        <button v-if="recycled && item" type="button" class="prototype-button primary" @click="emit('restore', item)">恢复项目</button>
        <button v-if="recycled && projectManage && item" type="button" class="prototype-button danger" @click="emit('purge', item)">彻底删除</button>
        <button v-if="canDelete && item" type="button" class="prototype-button danger" :disabled="busy || loading" @click="requestProjectDelete">删除项目</button>
        <button v-if="canPropose && item" type="button" class="prototype-button primary" :disabled="busy || loading" @click="propose()">新增提议</button>
        <button type="button" class="prototype-button" :disabled="busy" @click="emit('close')">关闭</button>
      </template>
    </footer>

  </component>
  <ProjectOwnershipDialog v-if="editedField === 'scope' && item" :id="id" :project-type="projectType" above-preview
    :initial-project="item" :return-focus="fieldTrigger" :identity-key="identityKey" :suspended="suspended"
    @close="closeField" @committed="fieldSaved($event, 'scope')" @refreshed="item = $event"
    @permission-change="refreshMetadata(true)" @invalidated="projectInvalidated"
    @dirty-change="fieldDirty = $event" @busy-change="fieldBusy = $event"/>
  <ProjectFieldDialog v-else-if="editedField && item" :key="editedField" :field="editedField" :project="item" :service="memberService" :return-focus="fieldTrigger"
    :identity-key="identityKey" :suspended="suspended" @close="closeField" @saved="fieldSaved"
    @dirty-change="fieldDirty = $event" @busy-change="fieldBusy = $event" @invalidated="refreshMetadata(true)" @refreshed="item = $event"/>
  <SchoolSharingDialog v-if="sharingOpen" ref="sharingDialog" :project-id="id" :identity-key="identityKey" above-preview
    :suspended="suspended || !!sharingConfirm" @dirty-change="sharingDirty = $event" @busy-change="sharingBusy = $event"
    @close="sharingAction('close')" @reload="sharingAction('reload')" @saved="sharingSaved"/>
  <UnsavedChangesDialog :open="!!sharingConfirm" @cancel="sharingConfirm = null" @confirm="applySharingAction(sharingConfirm)"/>
  <ProjectActionDialog :open="Boolean(purgeTarget)" title="彻底删除版本" :message="`彻底删除 ${purgeTarget ? versionLabel(purgeTarget) : ''} 后无法恢复，版本及附件将被清理。仅回收末尾编号，不补中间空号；有关联提议（包括已删除提议）的版本无法彻底删除。`" confirm-text="确认彻底删除" :busy="busy" :error="purgeError" :confirm-disabled="purgeStale" :suspended="suspended" @cancel="purgeTarget = null" @confirm="purgeVersion"><button v-if="purgeStale" type="button" class="prototype-text-button" :disabled="busy" @click="reloadPurgeVersions">重新加载版本</button></ProjectActionDialog>
  <ProjectActionDialog :open="deleteOpen" title="删除项目" message="项目及其版本、已办结提议和附件将从正常入口隐藏，可在原型项目回收站恢复。有未办结提议时无法删除。" confirm-text="确认删除" :busy="busy || loading" :error="deleteError" :confirm-disabled="deleteStale" :suspended="suspended" @cancel="deleteOpen = false" @confirm="deleteProject"><button v-if="deleteStale" type="button" class="prototype-text-button" :disabled="busy || loading" @click="reloadDeleteProject">重新加载并核对</button></ProjectActionDialog>

  <VersionForm :repository-enabled="item?.repository_enabled" :above-preview="embedded" ref="versionForm" :version="selectedVersion" :busy="saving" :suspended="suspended" :conflict="versionConflict" :error="versionError" :return-focus="compose ? addVersionButton : undefined" @close="closeVersionForm()" @save="saveVersion" @reload="closeVersionForm(true)" @dirty-change="versionDirty = $event" @preview="emit('preview', $event)" @download="emit('download', $event)" />
  <UnsavedChangesDialog :open="Boolean(actionTarget)" :title="trash ? '恢复版本' : '删除版本'" :message="trash ? `恢复${actionTarget ? versionLabel(actionTarget) : ''}后，原编号和附件重新可用。` : `删除${actionTarget ? versionLabel(actionTarget) : ''}后，版本和附件暂不可访问，已有提议关联保留；可在回收站恢复。`" cancel-text="取消" :confirm-text="trash ? '确认恢复' : '确认删除'" fallback-focus-selector="#school-tab-versions" @cancel="actionTarget = null" @confirm="confirmVersionAction" />
</template>

<style>
.platform-detail-drawer-panel:has([data-project-create]) .project-create-fields{grid-template-columns:minmax(0,1fr)}
.platform-detail-drawer-panel:has([data-project-create]) .prototype-drawer-footer{justify-content:flex-end}
</style>

<style scoped>
.project-details-activity summary { cursor: pointer; }
.project-details-activity summary span { margin-inline-start: var(--mj-space-2, 8px); }
.project-details-activity .school-timeline { margin-top: var(--mj-space-3, 12px); }
.project-details-delete {
  display: flex;
  justify-content: flex-end;
  max-width: 1100px;
  margin: 0 auto;
}
  .project-proposal-toolbar { display: flex !important; }
.project-proposal-toolbar h3 { margin-right: auto; white-space: nowrap; }
.project-proposal-scope { width: 160px; flex: 0 0 160px; }
</style>
