<script setup>
import ProjectEditChat from '../components/ProjectEditChat.vue';
import ProjectEditSources from '../components/ProjectEditSources.vue';
import { useProjectEditActions } from '../composables/project-edit-actions.js';
import { usePreviewWorkspaceNavigation } from '../composables/preview-workspace-navigation.js';
import { useBuildAnnotationTarget } from '../composables/build-annotation-target.js';
import BuildCandidatePreview from '../components/BuildCandidatePreview.vue';
import ProjectEditModeNotice from '../components/ProjectEditModeNotice.vue';
import ProjectEditModeButton from '../components/ProjectEditModeButton.vue';
import ProjectProposalSettings from './ProjectProposalSettings.vue';
import { usePreviewMarkers } from '../composables/preview-markers.js';
import PreviewMarkerControls from '@/components/PreviewMarkerControls.vue';
import ProposalExportDialog from '@/components/ProposalExportDialog.vue';
import {proposalExportApi} from './api';
import PreviewSelectionComment from '@/components/PreviewSelectionComment.vue';
import PreviewSelectionToggle from '@/components/PreviewSelectionToggle.vue';
import AnnotationLocationView from '@/components/AnnotationLocationView.vue';
import AnnotationLocationBubble from '@/components/AnnotationLocationBubble.vue';
import {annotationScenePreparer,sceneValue} from '../ui/annotation-scenes.js';
import {annotationScenesApi} from './api';
import { useProjectEditSession } from '../composables/project-edit-session.js';
import { usePreviewSelection } from '../composables/preview-selection.js';

import { computed,nextTick,onBeforeUnmount,provide,ref,shallowRef,useId,watch } from 'vue';
import { Camera,Video,MonitorOff,RotateCcw,Download,Plus } from '@lucide/vue';

import PreviewWorkspaceTabs from '@/components/PreviewWorkspaceTabs.vue';
import PreviewProjectPanels from './PreviewProjectPanels.vue';
import PrototypePreviewDialog from '@/components/PrototypePreviewDialog.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import PreviewProposalList from '@/components/PreviewProposalList.vue';
import ProposalForm from './ProposalForm.vue';
import ProposalDrawer from './ProposalDrawer.vue';
import PreviewCaptureControls from '@/components/PreviewCaptureControls.vue';
import PreviewCaptureHelp from '@/components/PreviewCaptureHelp.vue';
import {schoolApi,internalApi,fileMeta,downloadFile,readPreviewProposals} from './api';
import {usePreviewProposalContext} from './usePreviewProposalContext';
const deviceSettingsOpen=ref(false);
const props=defineProps({file:Object,returnFocus:Object,suspended:Boolean,canPropose:Boolean,canEdit:Boolean,canManage:Boolean,identityKey:String});

const exportOpen=ref(false),exportBusy=ref(false),exportAvailable=ref(false);let exportProbe;
const readExport=(query,signal)=>proposalExportApi.candidates(currentFile.value.id,query,signal);
const downloadExport=(payload,options)=>proposalExportApi.archive(currentFile.value.id,payload,options);
let exportTrigger=null;
async function closeExport(){exportOpen.value=false;await nextTick();await nextTick();if(exportTrigger?.isConnected&&!exportTrigger.closest('[inert]'))exportTrigger.focus({preventScroll:true});exportTrigger=null;}
async function openExport(event) {
  const trigger = event.currentTarget, token = generation;
  if (!proposalVisible.value || navigationBlocked()) return;
  if (!await selection.dismiss({ focus: false }) || token !== generation || !proposalVisible.value || navigationBlocked()) return;
  exportTrigger = trigger;
  exportOpen.value = true;
}
const panelId=`prototype-workspace-${useId()}`,panels=ref(null),panelDirty=ref(false),panelBusy=ref(false),panelOverlay=ref(false),currentFile=shallowRef(null);
const proposalVersion = ref('latest');
const service = () => currentFile.value?.internal_project ? internalApi : schoolApi;
const enabled = () => !!props.identityKey;
const scopedPath = path => path + (currentFile.value?.project_scope === 'deleted' ? '?project_scope=deleted' : '');
const { context, eligible, loading, error, refresh } = usePreviewProposalContext({
  file: () => currentFile.value && ({ id: currentFile.value.id, recycled: currentFile.value.project_scope === 'deleted', internal: currentFile.value.internal_project }),
  enabled, identity: () => props.identityKey,
  attachment: async (id, signal) => { const d = await service().get(scopedPath(`attachments/${id}/`), { signal }); return { kind: d.kind, ownerType: d.owner_type, ownerId: d.owner_id }; },
  version: async (id, signal) => { const d = await service().get(scopedPath(`versions/${id}/`), { signal }); return { id:d.id, projectId:d.project_id, number:d.number, versionLabel:d.version_label, status:d.status, deletedAt:d.deleted_at, canCreateProposal:d.can_create_proposal }; },
  project: async (id, signal) => { const d = await service().get(scopedPath(`projects/${id}/`), { signal }); return { id:d.id, name:d.name, projectType:d.project_type, versions:d.versions || [], setupState:d.setup_state, lifecycleState:d.lifecycle_state, deletedAt:d.deleted_at, canCreateProposal:d.can_create_proposal, proposalRecipients:d.proposal_recipients, proposalEnabled:d.proposal_enabled, canManageProject:d.can_manage_project, canUseOnlineBuild:d.can_use_online_build, canManageProposalSettings:d.can_manage_proposal_settings, revision:d.revision }; },
});
const editSession = useProjectEditSession({
  context: () => context.value, file: () => currentFile.value, identityKey: () => props.identityKey,
  canAutoReveal: () => !selection.selected.value && !selection.commentBusy.value,
});
const sourceOverridesPreview = computed(() => editSession.availability.value === 'ready'
  && editSession.sourceAttachment.value?.id !== currentFile.value?.id);
const candidateVisible = computed(() => editVisible.value
  && (!!editSession.candidate.value || sourceOverridesPreview.value)
  && !captureBusy.value && !locationRecord.value);
async function closeCandidate() {
  const token = generation;
  if (!editVisible.value || locationBlocked() || !await selection.dismiss({ focus: false })) return;
  if (token !== generation || !editVisible.value || locationBlocked()) return;
  editSession.followLatest();
  await nextTick();
  editChat.value?.focus();
}
async function buildDelivered() {
  await changed();
}
function resetEditSession() {
  editChat.value?.reset();
  editActions.reset();
  editSession.reset();
}
const editChat=ref(null),editSessionDialog=ref(false);
const editBusy = computed(() => editActions.pending.value);
const editNotice=ref(null),editNoticeOpen=ref(false);
const canUseOnlineBuild = computed(() => !!context.value?.canUseOnlineBuild && !context.value.recycled);
const navigationBlocked = () => !context.value || locationBlocked() || !!proposalId.value || editActions.composing.value
  || confirmOpen.value;
const { tab: activeTab, editing, editVisible, navigate, reset: resetNavigation } = usePreviewWorkspaceNavigation({
  blocked: navigationBlocked,
  canEnterEdit: () => canUseOnlineBuild.value && !error.value,
  dismissComment: () => selection.dismiss({ focus: false }),
  confirmEditing: trigger => editNotice.value?.request(trigger),
  beforeViewChange: modeChanged => {
    if (modeChanged) composer.value?.dismissPopup();
    onEditSessionChange();
  },
});
async function setEditing(value, trigger) {
  if (activeTab.value !== 'preview' || error.value) return;
  const token = generation;
  if (!await navigate({ editing: value, trigger })) return;
  preview.value?.expandSidebar();
  await nextTick();
  if (token !== generation || activeTab.value !== 'preview' || editing.value !== value || navigationBlocked()) return;
  if (value) editChat.value?.focus();
  else {
    trigger?.focus({ preventScroll: true });
    composer.value?.focus();
  }
}
const detailAction = ref('');
watch(()=>props.file,file=>{currentFile.value=file;},{immediate:true});
async function openVersions() {
  if (!await switchTab('versions')) return;
  await nextTick();
  document.getElementById(`${panelId}-tab-versions`)?.focus({ preventScroll: true });
}
function switchTab(value) { return navigate({ tab: value }); }
async function selectProposalVersion(value) {
  if (locationBlocked() || proposalId.value) return;
  const token = generation;
  if (!await selection.dismiss({ focus:false }) || token !== generation || locationBlocked()) return;
  proposalVersion.value = value || 'latest';
}
async function switchFile(file){
  if(props.suspended || childBusy.value || captureBusy.value || opening.value || nestedFile.value) return;
  if (file.id === currentFile.value?.id && !panelOverlay.value) { await switchTab('preview'); return; }
  if(file.kind!=='prototype'||panelOverlay.value || (file.ownerType ?? file.owner_type) === 'iteration'){openNested(file);return;}
  const token = generation;
  if(!await allowLeave() || token !== generation)return;
  resetEditSession();composer.value?.discard();currentFile.value={...file,internal_project:context.value?.projectType==='internal',project_scope:context.value?.recycled?'deleted':undefined};
}
async function panelsChanged(){emit('saved');await Promise.all([list.value?.refresh(),editChat.value?.refreshProposals()]);await refresh();await annotations.reload({supersede:true});await editSession.refreshSources({ restore: true });}
const emit=defineEmits(['close','saved','project-deleted','dirty-change','busy-change','confirm-open-change']);
const preview=ref(null),list=ref(null),composer=ref(null),childDetail=ref(null),proposalId=ref(''),sidebarRoot=ref(null);
const formDirty=ref(false),formBusy=ref(false),formOverlay=ref(false),detailDirty=ref(false),detailBusy=ref(false),detailOverlay=ref(false),nestedFile=ref(null);
const selectionDirty=ref(false),selectionBusy=ref(false),selectionConfirm=ref(null);let selectionConfirmResolve;
function askSelection(title,message){selectionConfirm.value={title,message};return new Promise(resolve=>selectionConfirmResolve=resolve);}
function resolveSelection(value){selectionConfirm.value=null;const done=selectionConfirmResolve;selectionConfirmResolve=null;done?.(value);}

const proposalSettings=ref(null),proposalSettingsBusy=ref(false),proposalSettingsOpen=ref(false);
const childDirty=computed(()=>editSession.dirty.value||formDirty.value||detailDirty.value||panelDirty.value||selectionDirty.value),childBusy=computed(()=>editBusy.value||exportBusy.value||formBusy.value||detailBusy.value||panelBusy.value||selectionBusy.value||proposalSettingsBusy.value),otherOverlay=computed(()=>editNoticeOpen.value||exportOpen.value||formOverlay.value||detailOverlay.value||panelOverlay.value||!!selectionConfirm.value||proposalSettingsOpen.value);
const childOverlay = computed(() => otherOverlay.value || editSessionDialog.value);
const editDisabled = computed(() => props.suspended || activeTab.value !== 'preview' || !!error.value || otherOverlay.value || captureBusy.value || opening.value || detailBusy.value || panelBusy.value || formBusy.value || !!proposalId.value || confirmOpen.value);
const editActions = useProjectEditActions(editSession, {
  active: () => editVisible.value,
  disabled: () => editDisabled.value,
  overlay: () => editSessionDialog.value,
  commentBusy: () => selection.commentBusy.value,
  stashComment: () => selection.dismiss({ focus: false }),
});
watch(editSession.completedDelivery, value => { if (value) void buildDelivered(); });
const captureControls=ref(null),captureState=ref({phase:'idle'}),pendingFile=shallowRef(null),opening=ref(false),captureOpenError=ref(''),notice=ref(''),confirmOpen=ref(false),formOpen=ref(false);
const captureBusy=computed(()=>captureState.value.phase!=='idle'),canCreate=computed(()=>!!context.value?.canCreate&&props.canPropose);
let generation=0,returnMode='',leaveResolve=null,leaveDetail=false;
const locationRecord=shallowRef(null),locationView=ref(null),locatedRecord=shallowRef(null),locationError=ref('');let locationReturn='';
const sceneApi=annotationScenesApi;
const locationMetadata=async(id,signal)=>{const meta=await service().get(scopedPath(`attachments/${id}/`),{signal});return {...meta,...fileMeta({...meta,internal_project:currentFile.value?.internal_project},context.value?.recycled)};};
let locationController, currentLocationId = '';
function dismissLocation({keyboard=false}={}) {
  const id=locatedRecord.value?.id||locationReturn;
  locatedRecord.value=null;currentLocationId='';preview.value?.clearLocation();
  if(keyboard)nextTick(()=>list.value?.focusRow(id,'detail'));
}
function invalidLocation(message){dismissLocation();locationError.value=message;}
function clearLocation() {
  locationError.value='';
  locatedRecord.value=null;
  currentLocationId = '';
  list.value?.cancelLocation();
  locationController?.abort();
  locationRecord.value = null;
  preview.value?.clearLocation();
}
function closeLocation() {
  const id = locationReturn;
  clearLocation();
  nextTick(() => list.value?.focusRow(id, 'detail'));
}
async function requestSceneScreenshot(source){selection.supplementBusy.value=true;try{const image=await captureControls.value?.start('screenshot',source,{emitResult:false});if(image&&selection.selected.value)selection.supplementFile.value=image;else selection.supplementBusy.value=false;}catch(e){selection.supplementBusy.value=false;selection.sceneError.value=e.message;}}
async function proposalSettingsSaved(data) {
  if (context.value?.projectId === data.id) {
    context.value.projectRevision = data.revision;
    context.value.proposalEnabled = data.proposal_enabled;
  }
  await refresh();
  await changed();
}
watch(()=>[context.value?.versionId,currentFile.value?.id,props.identityKey],async()=>{exportOpen.value=false;exportAvailable.value=false;exportProbe?.abort();if(!context.value||context.value.recycled)return;const probe=new AbortController();exportProbe=probe;try{const data=await readExport({page:1},probe.signal);if(!probe.signal.aborted)exportAvailable.value=!!data.can_export;}catch{/* No granted capability. */}},{flush:'post'});
const annotations=usePreviewMarkers({context,file:()=>currentFile.value,identity:()=>props.identityKey,enabled,
 read:readProposals,detail:(id,signal)=>service().get(scopedPath(`proposals/${id}/`),{signal}),
 locations:(id,signal)=>service().get(scopedPath(`attachments/${id}/proposal-locations/`),{signal}),metadata:locationMetadata,
 active:()=>activeTab.value==='preview'&&!props.suspended,
 updated:ids=>{if(ids.includes(currentLocationId))clearLocation();},invalidated:()=>{clearLocation();void refresh();}});
async function openEditProposal(id, onOpen) {
  const token = generation;
  if (!await navigate({ tab: 'versions' })) return;
  await nextTick();
  if (token !== generation || activeTab.value !== 'versions') return;
  document.getElementById(`${panelId}-tab-versions`)?.focus({ preventScroll: true });
  if (await panels.value?.openIterationProposal(id) && token === generation) onOpen();
}
async function openFeedback(id, trigger) {
  if (!editVisible.value || navigationBlocked() || editBusy.value) return;
  const token = generation, version = editSession.feedbackVersionId.value;
  if (!await selection.dismiss({ focus: false }) || token !== generation || version !== editSession.feedbackVersionId.value
      || !editVisible.value || navigationBlocked() || editBusy.value) return;
  panels.value?.openDetail(id, trigger);
}
const buildTarget = useBuildAnnotationTarget({ session: editSession, candidateVisible, basePreview: preview, baseFile: () => editSession.sourceAttachment.value || currentFile.value });
const { artifactPreview, sourcePreview, candidatePreview, candidateKey, initialViewport, selectingLatest } = buildTarget;
const canStashEditAnnotation = computed(() => editing.value && !!context.value && !context.value.recycled
  && !error.value && !loading.value && editSession.annotationTargeting.value && editSession.availability.value === 'ready');
const canSelectEdit = computed(() => canStashEditAnnotation.value && !editSession.state.value.busy && !editSession.state.value.loading && editSession.sourceEditable.value && !editSession.sourceBlocked.value);
const canSelectLatest = computed(() => canSelectEdit.value && !!editSession.latestArtifact.value && !buildTarget.canSelectPreview.value);
const canSelect = computed(() => editing.value
  ? canSelectEdit.value && (candidateVisible.value ? buildTarget.canSelectPreview.value :
    !!buildTarget.source() && !editSession.latestArtifact.value && !editSession.state.value.proposalId && editSession.state.value.base?.kind !== 'proposal')
  : canCreate.value);
function latestSelectionAllowed() {
  return canSelectEdit.value && activeTab.value === 'preview' && !props.suspended && !deviceSettingsOpen.value
    && !editBusy.value && !formBusy.value && !panelBusy.value && !detailBusy.value
    && !childOverlay.value && !captureBusy.value && !opening.value && !nestedFile.value && !proposalId.value && !locationRecord.value;
}
const selection=usePreviewSelection({localSession:editSession,local:()=>editing.value,scenes:annotationScenePreparer({api:annotationScenesApi,file:()=>currentFile.value,preview}),context,localSource:buildTarget.source,file:()=>currentFile.value,preview:buildTarget.preview,persistedMarkers:annotations.markers,markersVisible:annotations.visible,identity:()=>props.identityKey,
 enabled:()=>canSelect.value&&!props.suspended,canStashLocal:()=>canStashEditAnnotation.value,
 active:()=>!editBusy.value&&!props.suspended&&!nestedFile.value&&!opening.value&&!formBusy.value&&!panelBusy.value&&!detailBusy.value&&!error.value&&activeTab.value==='preview'&&!locationRecord.value&&!childOverlay.value&&!captureBusy.value&&!proposalId.value,
 confirmNavigate:()=>askSelection('切换原型页面？','定位需要切换原型页面，原型内临时输入可能丢失；已发送提议会保留。'),
 submit:(payload,signal)=>service().batchProposals(payload,signal),refresh:()=>refresh({throwOnError:true}),saved:async()=>{await changed(true);}});
const elementSelectionKinds = ['html', 'folder'];
const regionSelectionKinds = ['pdf', 'image', 'video', 'text', 'docx', 'spreadsheet'];
function toggleSelection() {
  if (canSelectLatest.value) return buildTarget.selectLatest(selection, latestSelectionAllowed);
  if (candidateVisible.value) return candidatePreview.value?.toggleSelection();
  composer.value?.dismissPopup();
  selection.toggle();
}
function onEditSessionChange() {
  buildTarget.cancelSelection();
  selection.picking.value = false;
  selection.error.value = '';
  clearLocation();
}

async function editAnnotation(item,source){
 if(locationBlocked()||!editing.value||activeTab.value!=='preview')return;
 const token=generation, sessionId=editSession.currentId.value;
 const active=()=>token===generation&&sessionId===editSession.currentId.value&&editVisible.value&&!locationBlocked();
 if(!await selection.dismiss({focus:false})||!active())return;
 try {
   await buildTarget.showSource(item);
   if(!active())return;
   const rect=source?.getBoundingClientRect();
   selection.editDraft(item.id,rect?{x:rect.left,y:rect.top}:undefined,source);
 } catch(cause) { if(active())selection.error.value=cause.message; }
}
async function removeAnnotation(item){
 if(locationBlocked()||!editing.value||!selection.removeDraft(item.id))return;
 await nextTick();
 if(!selection.selected.value)editChat.value?.focus();
}
async function reselectEditAnnotation(item, trigger) {
  if (locationBlocked() || !editing.value || activeTab.value !== 'preview') return;
  const token = generation, sessionId = editSession.currentId.value;
  const active = () => token === generation && sessionId === editSession.currentId.value && editVisible.value && !locationBlocked();
  if (!await selection.dismiss({ focus: false }) || !active()) return;
  clearLocation();
  if (!await buildTarget.reselect(item, trigger, selection) && active()) selection.error.value = '请先打开可编辑的方案预览，再重新选择。';
}
async function locateEditAnnotation(item){
 if(locationBlocked()||!editing.value||activeTab.value!=='preview')return;
 const token=generation, sessionId=editSession.currentId.value;
 if(!await selection.dismiss({focus:false})||token!==generation||sessionId!==editSession.currentId.value||!editVisible.value||locationBlocked())return;
 if(item.project_id!==context.value?.projectId){selection.error.value='标注所属项目或版本已变化，请返回对应原型查看。';return;}
 locationController?.abort();
 const controller=new AbortController();locationController=controller;
 try{const anchor=await buildTarget.showSource(item);controller.signal.throwIfAborted();await selection.locate(anchor,{signal:controller.signal,throwOnError:true,exact:false});}
 catch(reason){if(!controller.signal.aborted)selection.error.value=reason.message;}
 finally{if(locationController===controller)locationController=null;}
}
watch(selection.dirty,v=>selectionDirty.value=v,{flush:'sync'});watch([selection.busy,selection.commentBusy],([sending,comment])=>selectionBusy.value=sending||comment,{flush:'sync'});
const monochrome=ref(false);
function toggleMonochrome(){if(!locationBlocked() && activeTab.value==='preview' && !proposalId.value)monochrome.value=!monochrome.value;}
function locationBlocked(){return deviceSettingsOpen.value||props.suspended||childBusy.value||captureBusy.value||opening.value||childOverlay.value||!!nestedFile.value;}
const proposalVisible = computed(() => !editing.value && activeTab.value === 'preview');
const hoverBlocked = computed(() => !proposalVisible.value || navigationBlocked() || !!selection.selected.value || selection.uncertain.value || !!error.value);
async function locateCard(row, callerSignal, options = {}) {
  const fromHover = () => !!options.hover;
  const blocked = () => fromHover() ? hoverBlocked.value : !proposalVisible.value || navigationBlocked();
  if (blocked()) return false;
  callerSignal.throwIfAborted();
  locationController?.abort();
  const controller = new AbortController();
  locationController = controller;
  const { signal } = controller;
  const abort = () => controller.abort(callerSignal.reason);
  callerSignal.addEventListener('abort', abort, { once: true });
  const token = generation, original = { ...context.value }, deadline = Date.now() + 12000;
  const active = () => token === generation && !signal.aborted && !blocked();
  try {
    if (!fromHover() && !await selection.dismiss({ focus: false })) return false;
    if (!active()) return false;
    locationError.value='';locationRecord.value = null;locatedRecord.value=null;
    preview.value?.clearLocation();
    const hit = annotations.cached(row);
    if (hit && hit.anchor.attachmentId === currentFile.value?.id
      && hit.sourceSignature === preview.value?.sourceSignature()
      && (!hit.sceneSourceSignature || hit.sceneSourceSignature === hit.sourceSignature)
      && !preview.value?.wouldNavigate(hit.anchor)) {
      try {
        // Same-page cache hits intentionally make no business request. Background
        // synchronization discovers remote revocation; new resources and writes
        // retain server-side authorization. The list already owns readable text.
        await preview.value.locate(hit.anchor, { signal, currentOnly:true, persistent:true });
        if (!active()) return false;
        const record = { ...row, previewAnchor:hit.anchor };
        currentLocationId=locationReturn=row.id;locatedRecord.value=record;
        if (!fromHover()) annotations.reveal(row.id);
        return true;
      } catch (reason) { if (!active() || [401,403].includes(Number(reason.status || reason.code))) throw reason; }
    }
    const record = await service().get(scopedPath(`proposals/${row.id}/`),{signal});
    if (!active()) return false;
    const version = row.versionId ?? row.version_id;
    if ((record.projectId ?? record.project_id) !== original.projectId || (version && (record.versionId ?? record.version_id) !== version)) {
      throw new Error('提议所属项目或版本已变化，请刷新列表后核对。');
    }
    const anchor = record.previewAnchor ?? record.preview_anchor;
    if (!anchor) throw new Error('该提议没有位置标记，请点击查看详情。');
    if (anchor.schema !== 1 || !anchor.attachmentId || !['element','region'].includes(anchor.kind)) throw new Error('该提议的位置标记不可用，请点击查看详情。');
    const meta = await locationMetadata(anchor.attachmentId, signal).catch(reason => {
      if ([401,403].includes(Number(reason.status || reason.code))) throw reason;
      return null;
    });
    if (!active()) return false;
    const scene = sceneValue(record.annotationScene ?? record.annotation_scene);
    if (anchor.attachmentId === currentFile.value?.id && meta && (!scene?.sourceSignature || (
      (meta.sourceSignature ?? meta.source_signature) === scene.sourceSignature && preview.value?.sourceSignature() === scene.sourceSignature
    )) && !preview.value?.wouldNavigate(anchor)) {
      try {
        await preview.value.locate(anchor, { signal, currentOnly: true, persistent:true });
        if (!active()) return false;
        currentLocationId=locationReturn=row.id;locatedRecord.value=record;
        if (!fromHover()) annotations.reveal(row.id);
        return true;
      } catch (reason) {
        if (!active() || [401,403].includes(Number(reason.status || reason.code))) throw reason;
      }
    }
    if (!active()) return false;
    currentLocationId = locationReturn = row.id;
    locationRecord.value = { ...record, locatingDeadline: deadline };
    if (!options.hover) {
      await nextTick();
      if (active()) locationView.value?.focus();
    }
    return true;
  } catch (reason) {
    if (!active()) return false;
    const status = Number(reason.status || reason.code);
    if ([401,403].includes(status)) { clearLocation();locationError.value=reason.message||'当前无权限查看该提议。';annotations.clear(fromHover()); void refresh(); }
    if (status === 404) {
      notice.value = '提议已删除或无法访问，列表已刷新。';
      void list.value?.refresh();
      void annotations.reload();
    }
    throw reason;
  } finally {
    callerSignal.removeEventListener('abort', abort);
    if (locationController === controller) locationController = null;
  }
}
async function locateProposal(_anchor, options = {}) {
  const token = generation;
  const signal = options.signal || new AbortController().signal;
  const id = options.markerProposalId || options.proposalId;
  if (!id || signal.aborted || props.suspended || childBusy.value || captureBusy.value || opening.value || confirmOpen.value) return false;
  if (proposalId.value) {
    if (!await closeChild({ focus: false })) return false;
    await nextTick();
  } else if (panelOverlay.value) {
    if (!await panels.value?.closeDetail({ focus: false })) return false;
    await nextTick();
  }
  if (token !== generation || !await navigate({ tab: 'preview', editing: false, signal })) return false;
  await nextTick();
  if (token !== generation || signal.aborted || !proposalVisible.value || navigationBlocked()) return false;
  // The proposal may have been opened while the desktop canvas was scrolled to the right.
  document.getElementById(`${panelId}-tab-preview`)?.focus();
  list.value?.cancelLocation();
  try {
    return await locateCard({ id, versionId: options.expectedVersion }, signal);
  } catch (reason) {
    if (options.throwOnError || signal.aborted) throw reason;
    selection.error.value = reason.message || '标注位置恢复失败。';
    return false;
  }
}

provide('prototype-preview-locate',locateProposal);
watch(() => currentFile.value?.previewAnchor || currentFile.value?.meta?.previewAnchor, async (anchor, _previous, onCleanup) => {
  if (!anchor) return;
  const token = generation;
  const controller = new AbortController();
  const { signal } = controller;
  const file = currentFile.value;
  const stop = watch([activeTab, editing, () => props.identityKey], () => controller.abort(), { flush: 'sync' });
  onCleanup(() => { stop(); controller.abort(); });
  const active = () => token === generation && !signal.aborted && proposalVisible.value;
  try {
    for (let attempt = 0; attempt < 40; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 250));
      if (!active()) return;
      if (!preview.value || !context.value) continue;
      try {
        const proposalId = file.previewProposalId ?? file.meta?.previewProposalId;
        if (proposalId) await locateProposal(anchor, { proposalId, signal, throwOnError: true });
        else await preview.value.locate(anchor, { signal });
        return;
      } catch (reason) {
        if (!active()) return;
        if (reason.message?.includes('尚未就绪')) continue;
        selection.error.value = reason.message || '原位置已不存在，请对照提议描述查看。';
        return;
      }
    }
    if (active()) selection.error.value = '原附件尚未就绪或原位置已不存在，请重新定位。';
  } finally { stop(); }
}, { immediate: true });
function readProposals(query, signal) { return readPreviewProposals(service(), query, signal); }
watch(()=>childDirty.value||!!pendingFile.value||!!captureState.value.annotationDirty,v=>emit('dirty-change',v),{flush:'sync'});
watch(()=>childBusy.value||captureBusy.value||opening.value,v=>emit('busy-change',v),{flush:'sync'});
watch(()=>childOverlay.value||confirmOpen.value,v=>emit('confirm-open-change',v),{flush:'sync'});
function resolveLeave(accept){if(accept){if(leaveDetail){childDetail.value?.discard();detailDirty.value=false;}else{resetEditSession();composer.value?.discard();childDetail.value?.discard();panels.value?.discard();formDirty.value=detailDirty.value=false;pendingFile.value=null;formOpen.value=false;}}confirmOpen.value=false;const resolve=leaveResolve;leaveResolve=null;resolve?.(accept);}
async function allowLeave(detail=false){if(childBusy.value||props.suspended||childOverlay.value||confirmOpen.value||opening.value)return false;if(!(detail?detailDirty.value:childDirty.value||!!pendingFile.value))return true;leaveDetail=detail;confirmOpen.value=true;return new Promise(resolve=>leaveResolve=resolve);}
async function focusTrigger() { await nextTick(); composer.value?.focus(); }
async function openForm(fromCapture=false) {
  if(props.suspended || opening.value || captureBusy.value || childBusy.value)return;
  const token=generation;captureOpenError.value='';opening.value=true;
  try{const current=await refresh();if(token!==generation||props.suspended)return;if(current?.canCreate && props.canPropose){formOpen.value=true;preview.value?.expandSidebar();opening.value=false;await nextTick();if(token!==generation||props.suspended||!canCreate.value||childBusy.value||captureBusy.value)return;if(pendingFile.value){if(composer.value?.appendFiles([pendingFile.value]))pendingFile.value=null;else captureOpenError.value='生成文件仍保留，请移除部分附件后重试。';}await focusTrigger();}else captureOpenError.value='当前项目、版本或权限不允许新增；生成文件仍保留，可重试或丢弃。';}catch(e){if(token===generation)captureOpenError.value=e.message||'校验失败，请重试。';}finally{if(token===generation)opening.value=false;}
}
function captured(file,mode){pendingFile.value=file;returnMode=mode;void openForm(true);}
function startCapture(mode,event,close){selection.picking.value=false;const source=event.currentTarget;close();captureControls.value?.start(mode,source);}
async function discardCapture(){pendingFile.value=null;captureOpenError.value='';await focusTrigger();}
async function closeChild({ focus = true } = {}) {
  if (props.suspended || childOverlay.value || opening.value) return false;
  const id = proposalId.value, token = generation;
  if (!await allowLeave(true) || token !== generation || proposalId.value !== id) return false;
  const marker = markerReturn, trigger = detailTrigger;
  proposalId.value = '';
  detailDirty.value = detailBusy.value = detailOverlay.value = false;
  formOpen.value = false;
  markerReturn = ''; detailTrigger = null;
  if (focus) {
    await nextTick();
    if (token !== generation || !proposalVisible.value) return false;
    if (marker) preview.value?.selectionFocus(marker);
    else if (trigger?.isConnected) trigger.focus({ preventScroll: true });
    else await list.value?.focusRow(id, 'detail');
  }
  return true;
}
async function requestClose(){if(props.suspended||captureBusy.value||childBusy.value||childOverlay.value||nestedFile.value||opening.value)return;const token=generation;if(await allowLeave()&&token===generation)emit('close');}
async function beforeProjectDelete() {
  if (props.suspended || childBusy.value || captureBusy.value || opening.value || childOverlay.value) return false;
  const token = generation;
  return await allowLeave() && token === generation;
}
function escape(){if(editChat.value?.escapeSessionUi())return;if(editing.value&&selection.selected.value&&selection.escape())return;if(buildTarget.cancelSelection())return;if(editing.value&&editChat.value?.escape())return;if(locatedRecord.value){dismissLocation({keyboard:true});return;}if(locationView.value?.dismissBubble({keyboard:true}))return;if(locationRecord.value){closeLocation();return;}if(document.fullscreenElement?.closest('.iw-graph')){void document.exitFullscreen().catch(()=>{});return;}if(composer.value?.dismissPopup())return;if(selection.escape())return;if(proposalId.value)void closeChild();else void requestClose();}
let markerReturn='',detailTrigger=null;
async function toggleMarkers(){
 if(props.suspended||childBusy.value||captureBusy.value||opening.value||childOverlay.value||proposalId.value)return;
 if(!await selection.dismiss({focus:false}))return;
 if(editing.value)selection.localVisible.value=!selection.localVisible.value;else annotations.visible.value=!annotations.visible.value;
}
async function selectMarkerAuthor(value){
 if(!proposalVisible.value||navigationBlocked())return;
 const token=generation;
 if(!await selection.dismiss({focus:false})||token!==generation||!proposalVisible.value||navigationBlocked())return;
 annotations.selectAuthor(value);
}
async function openMarker(value){
 if(props.suspended||childBusy.value||captureBusy.value||opening.value||childOverlay.value||activeTab.value!=='preview')return;
 if(selection.selected.value){await selection.dismiss({focus:false});return;}
 if(editing.value){selection.editDraft(value.id,value.position);return;}
 const marker=annotations.markers.value.find(m=>m.id===value.id);
 if(!marker)return;
 await openDetail(marker.proposalId);
 if(proposalId.value===marker.proposalId){markerReturn=marker.id;preview.value?.expandSidebar();}
}
async function openDetail(id,source,action=''){
 if(!proposalVisible.value || navigationBlocked())return;
 const token=generation;
 if(!await selection.dismiss({focus:false}) || token!==generation || !proposalVisible.value || navigationBlocked())return;
 clearLocation();markerReturn='';detailTrigger=source||null;detailAction.value=action;proposalId.value=id;notice.value='';
}
async function acceptCard(row) {
 if(!proposalVisible.value||navigationBlocked()||context.value?.recycled||row.projectId!==context.value?.projectId||row.versionId!==context.value?.versionId||!row.allowedActions?.includes('accept'))return false;
 const token=generation;
 if(!await selection.dismiss({focus:false})||token!==generation||!proposalVisible.value||navigationBlocked())return false;
 if(!Number.isInteger(row.revision))throw new Error('提议版本信息缺失，请重新加载核对。');
 opening.value=true;clearLocation();
 try {
  await service().post(`proposals/${row.id}/accept/`,{body:'',revision:row.revision});
  if(token!==generation)return false;
  await changed();return token===generation;
 } catch(reason) {
  if(token===generation&&[401,403,404].includes(Number(reason.status||reason.code))){annotations.clear(true);void refresh();}
  throw reason;
 } finally {if(token===generation)opening.value=false;}
}
async function protectedReload(reload){if(captureBusy.value||childBusy.value||props.suspended)return;const token=generation;if(!await allowLeave()||token!==generation)return;await composer.value?.reset();resetEditSession();proposalId.value='';pendingFile.value=null;selection.discard();clearLocation();void annotations.reload({reset:true});reload();}
async function changed(first=false){emit('saved');await Promise.all([list.value?.refresh(first),editChat.value?.refreshProposals(),panels.value?.refresh(),annotations.reload({supersede:true})]);}
async function saved(id,projectId,versionId,location){const original=context.value;proposalId.value='';formOpen.value=false;await composer.value?.reset();notice.value=projectId!==original?.projectId||versionId!==original?.versionId?`提议已提交至 ${location || '所选项目和版本'}，已发送给项目负责人，当前原型预览保持不变。`:'提议已提交，已发送给项目负责人。';await changed(true);await focusTrigger();}
async function deleted(){annotations.remove(proposalId.value);proposalId.value='';detailDirty.value=detailBusy.value=detailOverlay.value=false;await changed();await focusTrigger();}
function openNested(file){nestedFile.value={...fileMeta(context.value?.projectType==='internal'?{...file,internal_project:true}:file,!!context.value?.recycled),returnFocus:document.activeElement};}
function discard(){proposalSettings.value?.discard();resetNavigation();void editNotice.value?.cancel();resetEditSession();proposalVersion.value='latest';detailTrigger=null;markerReturn='';resolveSelection(false);selection.discard();generation++;panels.value?.discard();panelDirty.value=panelBusy.value=panelOverlay.value=false;resolveLeave(false);captureControls.value?.cancel();captureState.value={phase:'idle'};opening.value=false;pendingFile.value=null;captureOpenError.value='';notice.value='';nestedFile.value=null;proposalId.value='';formOpen.value=false;composer.value?.discard();childDetail.value?.discard();formDirty.value=formBusy.value=formOverlay.value=detailDirty.value=detailBusy.value=detailOverlay.value=false;}
defineExpose({discard});
watch([()=>currentFile.value?.id,()=>props.identityKey],()=>{monochrome.value=false;discard();},{flush:'sync'});
watch([() => props.identityKey, () => currentFile.value?.id, () => context.value?.projectId,
  () => context.value?.versionId, () => context.value?.recycled], clearLocation, { flush: 'sync' });
watch(error, value => { if (value) clearLocation(); });
watch(()=>selection.picking.value,value=>{if(value)clearLocation();});
watch([childOverlay,proposalId,()=>props.suspended],()=>{if(childOverlay.value||proposalId.value||props.suspended){dismissLocation();locationView.value?.dismissBubble();}});
onBeforeUnmount(()=>{exportProbe?.abort();locationController?.abort();generation++;captureControls.value?.cancel();});
watch(() => candidateVisible.value ? (editSession.candidate.value?.id || editSession.sourcePreviewKey.value) : null, () => {
  selection.picking.value = false;
  selection.error.value = '';
  preview.value?.clearLocation();
  candidatePreview.value?.clearLocation();
}, { flush: 'sync' });
</script>

<template>
<UnsavedChangesDialog :open="!!selectionConfirm" :title="selectionConfirm?.title" :message="selectionConfirm?.message" @confirm="resolveSelection(true)" @cancel="resolveSelection(false)"/>
<PrototypePreviewDialog :candidate-visible="candidateVisible" @device-change="clearLocation" @device-settings-open="deviceSettingsOpen=$event" :editing="editing" :monochrome="monochrome" :locating="!!locationRecord" :selection="selection" @selected="selection.selectedTarget" @selection-escape="editChat?.escapeSessionUi() || selection.escape()" @selection-dismiss="selection.dismiss({focus:false})" @selection-edit="openMarker" @location-dismiss="dismissLocation" :unavailable="error && !context ? error : undefined" :preview-active="activeTab==='preview'" :panel-id="context ? panelId : undefined" ref="preview" :file="currentFile" :return-focus="returnFocus" :workspace="eligible" :escape-handler="escape" :suspended="suspended || confirmOpen || childOverlay || !!nestedFile || !!captureState.overlayOpen || !!proposalId" :controls-blocked="captureBusy || opening || !!pendingFile || childBusy" @close="requestClose">
  <template #location-view><AnnotationLocationView :monochrome="monochrome" v-if="locationRecord" ref="locationView" :record="locationRecord" :preview-component="PrototypePreviewDialog" :metadata="locationMetadata" :scenes="sceneApi" :scope="context?.recycled?'deleted':''" :suspended="suspended || activeTab!=='preview' || childOverlay || !!proposalId" @close="closeLocation" @bubble-close="options=>options.keyboard && list?.focusRow(locationReturn,'detail')" @invalidated="annotations.clear(true)"/></template>
  <template #build-controls>
    <ProjectEditSources v-if="context && !context.recycled" :session="editSession" :actions="editActions"
      :active="editVisible" :disabled="editDisabled || editSessionDialog" @session-change="onEditSessionChange"/>
  </template>
  <template #candidate="{ focus }">
    <BuildCandidatePreview v-if="editSession.candidate.value" hide-header ref="artifactPreview" :key="candidateKey" :artifact="editSession.candidate.value"
      track-viewport :initial-viewport="initialViewport" @preview-error="editSession.handlePreviewError"
      :active="candidateVisible && !!editSession.candidate.value" :suspended="suspended || childOverlay || childBusy" :annotation-enabled="canSelect" :selection="selection"
      @selected="selection.selectedTarget" @selection-edit="openMarker" @close="closeCandidate" @focus="focus" @escape="buildTarget.cancelSelection() || closeCandidate()"/>
    <BuildCandidatePreview v-if="sourceOverridesPreview && editSession.sourceAttachment.value" hide-header ref="sourcePreview"
      :key="editSession.sourcePreviewKey.value" track-viewport :initial-viewport="initialViewport"
      :source-attachment="editSession.sourceAttachment.value" :active="candidateVisible && !editSession.candidate.value"
      :suspended="suspended || childOverlay || childBusy || captureBusy" :annotation-enabled="canSelectEdit" :selection="selection"
      @selected="selection.selectedTarget" @selection-edit="openMarker" @focus="focus" @escape="escape"/>
    <p v-if="candidateVisible && !editSession.candidate.value && !editSession.sourceAttachment.value" class="preview-sidebar-message" role="status">{{ editSession.sourceNotice.value || '当前编辑来源没有可预览的原型。' }}</p>
  </template>
  <template #navigation><PreviewWorkspaceTabs v-if="context" :model-value="activeTab" :panel-id="panelId" :disabled="navigationBlocked()" @update:model-value="switchTab"/></template>
  <template #mode-control>
    <ProjectProposalSettings v-if="context && !context.recycled && activeTab==='preview'" ref="proposalSettings"
      :project-id="context.projectId" :identity-key="identityKey" :revision="context.projectRevision" :enabled="context.proposalEnabled"
      :can-manage="context.canManageProposalSettings" :api="service()" :suspended="suspended"
      :disabled="locationBlocked() || !!proposalId || !!error || confirmOpen"
      @open-change="proposalSettingsOpen=$event" @busy-change="proposalSettingsBusy=$event"
      @saved="proposalSettingsSaved" @permission-change="refresh"/>
    <ProjectEditModeButton v-if="(canUseOnlineBuild || editing) && activeTab==='preview'" :active="editing" :disabled="navigationBlocked() || !!error" @toggle="setEditing"/>
  </template>
  <template #marker-controls="{ready,kind}">
    <PreviewSelectionToggle v-if="activeTab==='preview' && !locationRecord && (canSelectLatest || (canSelect && (candidateVisible || elementSelectionKinds.includes(kind) || regionSelectionKinds.includes(kind))))"
      :picking="selection.picking.value" :region="!canSelectLatest && !candidateVisible && regionSelectionKinds.includes(kind)" :busy="selectingLatest"
      :disabled="(!canSelectLatest && !(candidateVisible ? candidatePreview?.selectionReady : ready)) || suspended || childBusy || captureBusy || opening || childOverlay || !!proposalId || selection.uncertain.value"
      @toggle="toggleSelection"/>
    <button v-if="captureState.sharing" type="button" class="prototype-button" title="共享已开启；结束后再次采集需要重新授权" @click="captureControls?.endSharing($event.currentTarget)"><MonitorOff :size="16" aria-hidden="true"/>结束共享</button>
    <PreviewMarkerControls :monochrome="monochrome" @toggle-monochrome="toggleMonochrome" v-if="context && activeTab==='preview'" :visible="editing ? selection.localVisible.value : annotations.visible.value" :loading="!editing && annotations.loading.value" :disabled="suspended || childBusy || captureBusy || opening || childOverlay || !!proposalId" @toggle="toggleMarkers"/>
  </template>
  <template #panels><div v-if="error && !context && activeTab!=='preview'" class="preview-workspace-unavailable" role="alert"><p>{{error}}</p><button type="button" @click="refresh">重试项目校验</button></div><PreviewProjectPanels @open-versions="openVersions" v-if="context" ref="panels" :proposal-version="proposalVersion" @proposal-version-change="selectProposalVersion" :key="currentFile.id" :context="context" :before-project-delete="beforeProjectDelete" @project-deleted="emit('project-deleted')" :active="activeTab" :panel-id="panelId" :identity-key="identityKey" :can-edit="canEdit" :can-manage="canManage" :can-propose="canPropose" :suspended="suspended||!!nestedFile" @preview="switchFile" @changed="panelsChanged" @invalidated="refresh" @dirty-change="panelDirty=$event" @busy-change="panelBusy=$event" @overlay-change="panelOverlay=$event"/></template>
  <template #sidebar="{visible}"><ProjectEditChat v-if="context && !context.recycled" ref="editChat" :session="editSession" :actions="editActions"
      :active="editVisible && visible" :disabled="editDisabled"
      :proposal-context="context" :read-proposals="readProposals" :identity-key="identityKey" @open-feedback="openFeedback"
      :pending-comment="!!selection.selected.value" @open-proposal-details="openEditProposal" @edit-annotation="editAnnotation" @remove-annotation="removeAnnotation"
      @locate-annotation="locateEditAnnotation" @reselect-annotation="reselectEditAnnotation"
      @session-change="onEditSessionChange" @session-dialog="editSessionDialog=$event"/><div v-show="proposalVisible" :inert="!proposalVisible || undefined" ref="sidebarRoot" class="preview-sidebar-content"><template v-if="context"><PreviewProposalList ref="list" :visible="visible && proposalVisible" :hover-blocked="hoverBlocked" :active="proposalVisible && !proposalId" :key="`${context.projectId}:${context.versionId}:${context.recycled}`" :context="context" :author="annotations.author.value" :authors="annotations.authors.value" :authors-loading="annotations.loading.value" @select-author="selectMarkerAuthor" :read="readProposals" :accept="acceptCard" internal-viewer :can-manage="context.canManageProject" :locate="locateCard" :identity-key="identityKey" :disabled="suspended || confirmOpen || childOverlay || captureBusy || opening || childBusy || !!proposalId" @open="openDetail" @refresh-markers="annotations.reload()" @clear-location="clearLocation"><template #heading-actions><button v-if="exportAvailable" type="button" class="prototype-button" :disabled="suspended||childBusy||captureBusy||opening||childOverlay||!!proposalId" @click="openExport">导出</button></template></PreviewProposalList><ProposalDrawer v-if="proposalId" :key="proposalId" ref="childDetail" embedded :suspended="suspended || confirmOpen || !!nestedFile" :id="proposalId" :project-type="context.projectType" :can-edit="canPropose" :expected-project-id="context.projectId" :initial-action="detailAction" :recycled="context.recycled"  @close="closeChild" @saved="changed()" @deleted="deleted" @invalidated="refresh" @preview="openNested" @download="downloadFile" @dirty-change="detailDirty=$event" @busy-change="detailBusy=$event" @overlay-change="detailOverlay=$event"/></template><p v-else class="preview-sidebar-message" :role="error?'alert':'status'">{{error || '正在确认附件所属项目和版本…'}} <button v-if="error" type="button" @click="refresh">重试</button></p></div></template>
  <template #annotation-overlay>
    <p v-if="locationError" class="preview-proposal-error" role="alert">{{locationError}}</p>
    <AnnotationLocationBubble v-if="locatedRecord && activeTab==='preview' && !suspended && !childOverlay && !proposalId" :record="locatedRecord" :geometry="()=>preview?.locationGeometry()" @close="dismissLocation" @invalidated="invalidLocation"/>
    <PreviewSelectionComment :before-escape="()=>editChat?.escapeSessionUi()" v-if="activeTab==='preview'&&!locationRecord&&!suspended&&!childOverlay&&!proposalId" @request-screenshot="requestSceneScreenshot" :selection="selection" :project-id="context?.projectId" :disabled="editing ? !canStashEditAnnotation : !canSelect"/>
    <p v-if="selection.error.value" class="preview-proposal-error" role="alert">{{selection.error.value}}</p><p v-if="annotations.error.value" class="preview-proposal-error" role="alert">{{annotations.error.value}} <button type="button" :disabled="suspended || childBusy || captureBusy || opening || childOverlay || !!proposalId" @click="annotations.reload()">重新加载标注</button></p><p v-if="error" class="preview-proposal-error" role="alert">{{error}} <button type="button" :disabled="loading" @click="refresh">重试项目校验</button></p>
  </template>
  <template #composer="{ready,reload,download,downloadAllowed,blocked}">


    <ProposalForm v-if="context && (canCreate || formDirty)" v-show="proposalVisible" ref="composer" :key="`${currentFile.id}:${context.projectId}:${identityKey}`" embedded above-preview  :project-type="context.projectType" :initial-project="context.projectId" :initial-version="context.versionId" :suspended="!canCreate || !proposalVisible || suspended || !!locationRecord || !!error || confirmOpen || childOverlay || captureBusy || opening || detailBusy || selectionBusy || !!selection.selected.value || !!proposalId" @saved="saved" @dirty-change="formDirty=$event" @busy-change="formBusy=$event" @overlay-change="formOverlay=$event">
      <template #after-plus="{close}"><button type="button" class="composer-icon" aria-label="区域截屏" title="区域截屏" :disabled="!ready || suspended || childBusy || captureBusy || opening || childOverlay || !!proposalId || !!selection.selected.value || selection.uncertain.value" @click="startCapture('screenshot',$event,close)"><Camera :size="16" aria-hidden="true"/></button><button type="button" class="composer-icon" aria-label="区域录屏" title="区域录屏" :disabled="!ready || suspended || childBusy || captureBusy || opening || childOverlay || !!proposalId || !!selection.selected.value || selection.uncertain.value" @click="startCapture('recording',$event,close)"><Video :size="16" aria-hidden="true"/></button></template>
      <template #actions="{close}"><button type="button" role="menuitem" :disabled="blocked" @click="close();protectedReload(reload)"><RotateCcw :size="16"/>重新加载</button><button v-if="downloadAllowed" type="button" role="menuitem" :disabled="blocked" @click="close();download()"><Download :size="16"/>下载原文件</button></template>
    </ProposalForm>
    <details v-else class="preview-read-actions"><summary aria-label="预览操作"><Plus :size="20"/>预览操作</summary><button type="button" class="prototype-button" :disabled="blocked" @click="protectedReload(reload)">重新加载</button><button v-if="downloadAllowed" type="button" class="prototype-button" :disabled="blocked" @click="download()">下载原文件</button></details>
    <PreviewCaptureControls v-if="canCreate" ref="captureControls" menu-only :ready="ready" :disabled="editing || suspended || opening || detailBusy || formBusy || !!proposalId" @state-change="captureState=$event" @captured="captured"/>
  </template>
  <template #proposal-status><p v-if="pendingFile" class="preview-capture-status" role="status">已生成 {{pendingFile.name}}，尚未上传。<button type="button" class="prototype-text-button" :disabled="opening" @click="openForm(true)">重新加入提议</button><button type="button" class="prototype-text-button" :disabled="opening" @click="discardCapture">丢弃</button></p><p v-if="captureOpenError" class="preview-proposal-error" role="alert">{{captureOpenError}}</p><p v-if="captureState.reason || captureState.error" class="preview-capture-status" role="status">{{captureState.reason || captureState.error}}</p><PreviewCaptureHelp v-if="canCreate && !captureBusy" :state="captureState" :disabled="suspended || childBusy || opening"/><p v-if="notice" class="preview-capture-status" role="status">{{notice}}</p><p v-if="context && !canCreate" class="preview-capture-status">{{context.recycled?'回收站中的提议仅供查看。':context.proposalEnabled === false ? '项目尚未开启提议，请联系项目负责人。' : '当前版本不可新增提议，请核对版本状态和访问权限。'}}</p></template>
</PrototypePreviewDialog>
<PrototypePreviewDialog v-if="nestedFile" nested :return-focus="nestedFile.returnFocus" :file="nestedFile" @close="nestedFile=null"/>
<UnsavedChangesDialog :open="confirmOpen" @cancel="resolveLeave(false)" @confirm="resolveLeave(true)"/>
<ProposalExportDialog v-if="exportOpen && context" :key="currentFile.id" :file="currentFile" :context="context" :read="readExport" :download="downloadExport" :suspended="suspended" @close="closeExport" @busy-change="exportBusy=$event"/>
<ProjectEditModeNotice ref="editNotice" :scope-key="`${identityKey}:${currentFile?.id}:${context?.projectId || ''}`" :suspended="suspended || !!error || !canUseOnlineBuild" @open-change="editNoticeOpen=$event"/>
</template>
<style>
.preview-sidebar-content { display:flex; flex-direction:column; height:100%; min-height:0; min-width:0; }
.preview-sidebar-content > .preview-embedded-panel { flex:1; height:auto; }
.preview-sidebar-return { flex-shrink:0; padding:8px 12px; border-bottom:1px solid var(--mj-border); }
.preview-sidebar-return button { display:inline-flex; align-items:center; gap:6px; }
.preview-sidebar-message { margin:0; padding:24px 12px; font-size:13px; color:var(--mj-muted); }
.preview-proposal-error { flex-shrink:0; margin:0; padding:8px 12px; border-bottom:1px solid var(--mj-border); color:var(--mj-danger); background:#fef2f2; font-size:12px; }
.preview-capture-status { flex-shrink:0; margin:0; padding:8px 12px; border-bottom:1px solid var(--mj-border); color:var(--mj-muted); font-size:var(--mj-caption-size,12px); }
.preview-capture-status button { margin-left:8px; }
</style>

<style>.preview-read-actions{padding:10px 12px}.preview-read-actions summary{display:flex;align-items:center;gap:6px;cursor:pointer}.preview-read-actions button{margin:6px 6px 0 0}.prototype-preview-composer-slot>.preview-capture-wait,.prototype-preview-composer-slot>.preview-capture-timer{margin:0 12px 8px}</style>
