<script setup>
import {computed,nextTick,onBeforeUnmount,ref,useId,watch} from 'vue';
import PreviewSidebarDivider from '../components/PreviewSidebarDivider.vue';
import {usePreviewSplit} from '../composables/preview-split.js';
import { useProjectEditSession } from '../composables/project-edit-session.js';
import ProjectEditChat from '../components/ProjectEditChat.vue';
import ProjectEditSources from '../components/ProjectEditSources.vue';
import { useProjectEditActions } from '../composables/project-edit-actions.js';
import { usePreviewWorkspaceNavigation } from '../composables/preview-workspace-navigation.js';
import PreviewSelectionComment from '../components/PreviewSelectionComment.vue';
import PreviewSelectionToggle from '../components/PreviewSelectionToggle.vue';
import { useBuildAnnotationTarget } from '../composables/build-annotation-target.js';
import { usePreviewSelection } from '../composables/preview-selection.js';
import BuildCandidatePreview from '../components/BuildCandidatePreview.vue';
import ProjectEditModeNotice from '../components/ProjectEditModeNotice.vue';
import ProjectEditModeButton from '../components/ProjectEditModeButton.vue';
import ProjectProposalSettings from './ProjectProposalSettings.vue';
import {ArrowLeft,FileImage,SquarePen,Upload} from '@lucide/vue';
import PreviewWorkspaceTabs from '../components/PreviewWorkspaceTabs.vue';
import PreviewProjectPanels from './PreviewProjectPanels.vue';
import PreviewLoadingIndicator from '../components/PreviewLoadingIndicator.vue';
import {PREVIEW_PAGE_HOST,usePreviewPage} from '../ui/preview-page.js';
import {internalApi} from './api';
import VersionForm from './VersionForm.vue';
import IterationModal from './iteration/IterationModal.vue';
import {attachmentTasks,attachmentRecordHref} from '../ui/attachment-tasks.js';
import {fileMeta,readPreviewProposals} from './api';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
defineOptions({inheritAttrs:false});
const props=defineProps({id:String,projectType:String,returnFocus:Object,identityKey:String,canEdit:Boolean,canManage:Boolean,suspended:Boolean,refreshKey:Number});
const emit=defineEmits(['close','changed','deleted','invalidated','preview','dirty-change','busy-change','confirm-open-change']);
const identityKey=computed(()=>props.identityKey),suspended=computed(()=>props.suspended);
const readProject=signal=>internalApi.get(`projects/${props.id}/`,{signal});
const readProposals = (query, signal) => readPreviewProposals(internalApi, query, signal);
const page=ref(null),back=ref(null),panels=ref(null),proposalVersion=ref('latest');
const panelId=`project-workspace-${useId()}`,opened=ref(true),context=ref(null),files=ref([]);
const loading=ref(false),error=ref(''),panelDirty=ref(false),panelBusy=ref(false),panelOverlay=ref(false);
const confirmOpen=ref(false);let leaveResolve;
const uploadOpen=ref(false),uploadForm=ref(null),chooser=ref(null),pendingVersion=ref(null),versionNotice=ref(''),uploadRefreshing=ref(false);
const uploadDirty=ref(false),uploadBusy=ref(false),uploadConflict=ref(false),uploadError=ref(''),uploadConfirm=ref(false),newVersion=ref(null);
const uploadOwner={};let uploadEpoch=0,uploadTrigger=null,uploadReload=false;
const proposalSettings=ref(null),proposalSettingsBusy=ref(false),proposalSettingsOpen=ref(false);
const editNotice=ref(null),editNoticeOpen=ref(false),overlay=computed(()=>panelOverlay.value||editNoticeOpen.value||editSessionDialog.value||uploadOpen.value||!!chooser.value||proposalSettingsOpen.value);
const editSession = useProjectEditSession({
  context: () => context.value, file: () => null, identityKey: () => identityKey.value,
  canAutoReveal: () => !selection.selected.value && !selection.commentBusy.value,
});
const candidateVisible = computed(() => editVisible.value && !!(editSession.candidate.value || editSession.sourceAttachment.value));
async function closeCandidate() {
  if (annotationBlocked() || !await selection.dismiss({ focus: false })) return;
  editSession.followLatest();
  await nextTick();
  editChat.value?.focus();
}
async function buildDelivered() {
  await changed();
  await panels.value?.refresh();
}
function resetEditSession() {
  selection.discard();
  editChat.value?.reset();
  editActions.reset();
  editSession.reset();
}
const editChat=ref(null),editDirty=computed(()=>editSession.dirty.value||selection.dirty.value),editSessionDialog=ref(false);
const canUseOnlineBuild = computed(() => !!context.value?.canUseOnlineBuild && !context.value.recycled);
const navigationBlocked = () => !context.value || suspended.value || busy.value || overlay.value || confirmOpen.value
  || editActions.composing.value;
const modeSwitchBlocked = () => navigationBlocked() || !!error.value;
const { tab: active, editing, editVisible, navigate, reset: resetNavigation } = usePreviewWorkspaceNavigation({
  blocked: navigationBlocked,
  canEnterEdit: () => canUseOnlineBuild.value && !error.value,
  dismissComment: () => selection.dismiss({ focus: false }),
  confirmEditing: trigger => editNotice.value?.request(trigger),
  beforeViewChange: resetAnnotationMode,
});
const editBusy = computed(() => editActions.pending.value);
const dirty=computed(()=>panelDirty.value||editDirty.value||uploadDirty.value),busy=computed(()=>panelBusy.value||editBusy.value||selection.commentBusy.value||uploadBusy.value||uploadRefreshing.value||proposalSettingsBusy.value);
const editDisabled = computed(() => suspended.value || !editVisible.value || panelOverlay.value || editNoticeOpen.value || panelBusy.value || uploadOpen.value || !!chooser.value || uploadRefreshing.value || !!error.value);
const editActions = useProjectEditActions(editSession, {
  active: () => editVisible.value,
  disabled: () => editDisabled.value,
  overlay: () => editSessionDialog.value,
  commentBusy: () => selection.commentBusy.value,
  stashComment: () => selection.dismiss({ focus: false }),
});
watch(editSession.completedDelivery, value => { if (value) void buildDelivered(); });
async function openEditProposal(id, onOpen) {
  const token = generation;
  if (!await navigate({ tab: 'versions' })) return;
  await nextTick();
  if (token !== generation || active.value !== 'versions') return;
  document.getElementById(`${panelId}-tab-versions`)?.focus({ preventScroll: true });
  if (await panels.value?.openIterationProposal(id) && token === generation) onOpen();
}
async function openFeedback(id, trigger) {
  if (!editVisible.value || modeSwitchBlocked()) return;
  const token = generation, version = editSession.feedbackVersionId.value;
  if (!await selection.dismiss({ focus: false }) || token !== generation || version !== editSession.feedbackVersionId.value
      || !editVisible.value || modeSwitchBlocked()) return;
  panels.value?.openDetail(id, trigger);
}
const buildTarget = useBuildAnnotationTarget({ session: editSession, candidateVisible, baseFile: () => editSession.sourceAttachment.value });
const { artifactPreview, sourcePreview, candidatePreview, candidateKey, initialViewport, selectingLatest } = buildTarget;
const canStashEditAnnotation = computed(() => editVisible.value && !!context.value && !context.value.recycled
  && !error.value && editSession.annotationTargeting.value && editSession.availability.value === 'ready');
const canSelectEdit = computed(() => canStashEditAnnotation.value && !editSession.state.value.busy && !editSession.state.value.loading && editSession.sourceEditable.value && !editSession.sourceBlocked.value);
const canSelectLatest = computed(() => canSelectEdit.value && !!editSession.latestArtifact.value && !buildTarget.canSelectPreview.value);
const latestSelectionAllowed = () => canSelectEdit.value && !suspended.value && !overlay.value;
const annotationBlocked = () => suspended.value || busy.value || overlay.value || !!error.value;
const selection = usePreviewSelection({
  context, localSession: editSession, local: () => true, localSource: buildTarget.source,
  file: () => null, preview: buildTarget.preview, identity: () => identityKey.value,
  enabled: () => canSelectEdit.value && buildTarget.canSelectPreview.value,
  canStashLocal: () => canStashEditAnnotation.value,
  active: () => editVisible.value && !suspended.value && !overlay.value && !editBusy.value && !error.value,
});
let annotationLocation;
function toggleSelection() {
  if (canSelectLatest.value) return buildTarget.selectLatest(selection, latestSelectionAllowed);
  return candidatePreview.value?.toggleSelection();
}
function resetAnnotationMode() {
  buildTarget.cancelSelection();
  annotationLocation?.abort();
  selection.picking.value = false;
  selection.error.value = '';
  candidatePreview.value?.clearLocation();
}
watch(() => candidateVisible.value ? (editSession.candidate.value?.id || editSession.sourcePreviewKey.value) : null, () => {
  selection.picking.value = false;
  selection.error.value = '';
}, { flush: 'sync' });
onBeforeUnmount(() => annotationLocation?.abort());
async function annotationAction(item, trigger, action) {
  if (annotationBlocked() || !editVisible.value) return;
  const token = generation, sessionId = editSession.currentId.value;
  if (!await selection.dismiss({ focus: false }) || token !== generation || sessionId !== editSession.currentId.value || !editVisible.value || annotationBlocked()) return;
  resetAnnotationMode();
  if (action === 'reselect') {
    if (!await buildTarget.reselect(item, trigger, selection) && editVisible.value && token === generation) selection.error.value = '请先打开可编辑的方案预览，再重新选择标注。';
    return;
  }
  const controller = new AbortController();
  annotationLocation = controller;
  try {
    const anchor = await buildTarget.showSource(item);
    controller.signal.throwIfAborted();
    if (action === 'locate') await selection.locate(anchor, { signal: controller.signal, throwOnError: true, exact: false });
    else {
      const rect = trigger?.getBoundingClientRect();
      selection.editDraft(item.id, rect ? { x: rect.left, y: rect.top } : undefined, trigger);
    }
  } catch (cause) {
    if (!controller.signal.aborted) selection.error.value = cause.message;
  } finally {
    if (annotationLocation === controller) annotationLocation = undefined;
  }
}
async function removeAnnotation(item) {
  if (annotationBlocked() || !selection.removeDraft(item.id)) return;
  await nextTick();
  editChat.value?.focus();
}
const {body:splitBody,width:sidebarWidth,minimum,maximum,dragging,start:resizeStart,move:resizeMove,end:resizeEnd,key:resizeKey}=usePreviewSplit(()=>!editVisible.value||suspended.value||busy.value||overlay.value||!!error.value,{initialWidth:400});
const canUploadFirst=computed(()=>!!context.value&&context.value.canManageProject&&!context.value.recycled&&!context.value.repositoryEnabled&&!context.value.versions.some(version=>!version.deleted_at));
const emptyState=computed(()=>{
  if(context.value?.repositoryEnabled)return {title:'项目尚无可预览原型',description:'项目已启用 Git 仓库模式，请在项目详情的 Git 配置中导入正式版本。'};
  if(context.value?.versionId)return {title:'当前正式版本没有原型文件',description:'请通过顶部「协作与版本管理」页签维护版本与原型文件。'};
  if(context.value?.versions.some(version=>!version.deleted_at))return {title:'原型版本尚未发布',description:'请在顶部「协作与版本管理」页签核对原型文件与发布状态。'};
  if(!canUseOnlineBuild.value)return {title:'项目尚未创建原型',description:canUploadFirst.value?'上传已有原型。':''};
  return {title:'项目尚未创建原型',description:canUploadFirst.value?'上传已有原型，或通过「在线构建」描述需求、添加参考资料。':'项目尚无原型版本，可通过「在线构建」描述需求、添加参考资料。'};
});
async function setEditing(value, trigger) {
  const projectId = context.value?.projectId, identity = identityKey.value;
  if (modeSwitchBlocked() || !await navigate({ tab: 'preview', editing: value, trigger })) return;
  await nextTick();
  if (projectId !== context.value?.projectId || identity !== identityKey.value
    || active.value !== 'preview' || editing.value !== value || navigationBlocked()) return;
  if (value) editChat.value?.focus();
  else trigger?.focus({ preventScroll: true });
}
let generation=0,controller,initialized=false,previewTrigger=null;
function discard(){proposalSettings.value?.discard();resetNavigation();void editNotice.value?.cancel();resetEditSession();panels.value?.discard();panelDirty.value=false;}
async function switchTab(value){
  const focused=document.activeElement;
  if(!await navigate({tab:value}))return;
  void nextTick(()=>{if(focused?.closest('[inert]'))document.getElementById(`${panelId}-tab-${value}`)?.focus({preventScroll:true});});
}
async function load(){
  const request=++generation,identity=identityKey.value;
  controller?.abort();controller=new AbortController();loading.value=true;error.value='';
  try{
    const item=await readProject(controller.signal);
    if(request!==generation||identity!==identityKey.value)return;
    const versions=item.versions||[];
    const latest=versions.filter(v=>v.status==='published'&&!v.deleted_at).sort((a,b)=>(b.number||0)-(a.number||0))[0];
    context.value={projectId:item.id,projectName:item.name,projectType:item.project_type||props.projectType||'internal',versions,versionId:latest?.id||'',versionLabel:latest?.version_label||(latest?`V${latest.number}`:''),recycled:!!item.deleted_at,repositoryEnabled:!!item.repository_enabled,canManageProject:item.can_manage_project===true,canManageProposalSettings:item.can_manage_proposal_settings===true,projectRevision:item.revision,proposalEnabled:item.proposal_enabled,canCreate:!!latest&&item.can_create_proposal===true};
    context.value.canUseOnlineBuild = (item.can_use_online_build ?? item.can_manage_project) === true;
    context.value.lifecycleState=item.lifecycle_state;
    context.value.setupState=item.setup_state;
    files.value=(item.attachments||[]).filter(f=>latest&&f.kind==='prototype'&&f.owner_id===latest?.id);
    context.value.hasPrototype=!!files.value.length;
    if(!initialized){initialized=true;if(canUseOnlineBuild.value&&!files.value.length)void nextTick(()=>{if(request===generation&&active.value==='preview')void setEditing(true);});}
    return item;
  }catch(reason){
    if(request!==generation||identity!==identityKey.value||reason.name==='AbortError')return;
    error.value=reason.message||'项目加载失败，请重试。';
    if([401,403,404].includes(Number(reason.code||reason.status))){context.value=null;files.value=[];emit('invalidated',error.value);}
  }finally{if(request===generation)loading.value=false;}
}
async function changed(){emit('changed');await load();await Promise.all([editSession.refreshSources({ restore: true }),editChat.value?.refreshProposals()]);}
async function proposalSettingsSaved(data) {
  if (context.value?.projectId === data.id) {
    context.value.projectRevision = data.revision;
    context.value.proposalEnabled = data.proposal_enabled;
  }
  await changed();
  await panels.value?.refresh();
}
function invalidated(){void load();}
function deleted(){discard();emit('deleted');}
usePreviewPage(opened,page,{initialFocus:back,returnFocus:computed(()=>props.returnFocus),onEscape:()=>{if(editChat.value?.escapeSessionUi()||buildTarget.cancelSelection())return;if(!editing.value||!editChat.value?.escape())void close();},suspended:()=>suspended.value||busy.value||overlay.value});
watch([()=>props.id,identityKey],()=>{generation++;controller?.abort();resetNavigation();void editNotice.value?.cancel();resetEditSession();context.value=null;files.value=[];initialized=false;resetUpload();void load();},{immediate:true});
watch(suspended,async value=>{if(value||!previewTrigger)return;await nextTick();const target=previewTrigger?.isConnected&&!previewTrigger.closest('[inert]')?previewTrigger:back.value;target?.focus({preventScroll:true});previewTrigger=null;});
onBeforeUnmount(()=>{generation++;controller?.abort();previewTrigger=null;});

async function beforeDelete(){if(busy.value||suspended.value)return false;if(!dirty.value)return true;confirmOpen.value=true;return new Promise(resolve=>leaveResolve=resolve);}
function resolveLeave(accept){if(accept)discard();confirmOpen.value=false;const resolve=leaveResolve;leaveResolve=null;resolve?.(accept);}
function close(){if(!suspended.value&&!busy.value&&!overlay.value)emit('close');}
function preview(file,automatic=false){if(!suspended.value&&!busy.value&&!overlay.value){previewTrigger=automatic?back.value:document.activeElement;emit('preview',fileMeta({...file,internal_project:true}),previewTrigger);}}
watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});
watch(busy,value=>emit('busy-change',value),{flush:'sync'});
watch(()=>overlay.value||confirmOpen.value||uploadConfirm.value,value=>emit('confirm-open-change',value),{flush:'sync'});
watch(()=>props.refreshKey,()=>{if(!uploadRefreshing.value)void load();});
onBeforeUnmount(()=>{uploadEpoch++;attachmentTasks.releaseOwner(uploadOwner);resolveLeave(false);emit('dirty-change',false);emit('busy-change',false);emit('confirm-open-change',false);});

function resetUpload(){
  uploadEpoch++;uploadDirty.value=false;uploadBusy.value=false;uploadConflict.value=false;uploadError.value='';uploadConfirm.value=false;newVersion.value=null;
  uploadOpen.value=false;chooser.value=null;pendingVersion.value=null;versionNotice.value='';uploadRefreshing.value=false;uploadTrigger=null;
}
async function restoreUploadFocus(){
  await nextTick();
  const target=uploadTrigger?.isConnected&&!uploadTrigger.closest('[inert]')?uploadTrigger:back.value;
  target?.focus({preventScroll:true});
}
function openUpload(){
  if(!canUploadFirst.value||suspended.value||busy.value||overlay.value||loading.value||error.value||pendingVersion.value)return;
  uploadTrigger=document.activeElement;
  uploadEpoch++;newVersion.value={id:'new',project_id:props.id,notes:'',attachments:[]};uploadDirty.value=false;uploadConflict.value=false;uploadError.value='';
  uploadOpen.value=true;
}
const uploadTaskContext={owner:uploadOwner,name:'版本附件',get verifyHref(){return attachmentRecordHref(props.id,'versions');},retry:()=>uploadForm.value?.retry(),verify:async()=>{const current=await readProject();uploadError.value=`当前已保存版本：${current.versions.map(v=>v.version_label||(v.number?'V'+v.number:'草稿')).join('、')}。请核对后再提交。`;}};
async function saveUpload(payload){
  if(!uploadOpen.value||uploadBusy.value||uploadConflict.value||suspended.value||!canUploadFirst.value)return;
  const epoch=uploadEpoch,identity=identityKey.value;
  uploadBusy.value=true;uploadError.value='';
  try{
    const {prototype_files,other_files,architecture_files,notes,prototypeFolders}=payload;
    const saved=await internalApi.version(props.id,notes,{prototype_files,other_files,architecture_files},{taskContext:uploadTaskContext,prototypeFolders});
    if(epoch!==uploadEpoch||identity!==identityKey.value)return;
    uploadBusy.value=false;uploadForm.value?.discard();uploadDirty.value=false;
    await versionSaved({id:saved.id});
  }catch(reason){
    if(epoch!==uploadEpoch||identity!==identityKey.value)return;
    uploadError.value=reason.message;uploadConflict.value=reason.status===409||!!reason.uploadUncertain;
  }finally{if(epoch===uploadEpoch)uploadBusy.value=false;}
}
async function closeUpload(reload=false){
  if(!uploadOpen.value||uploadBusy.value||suspended.value||uploadConfirm.value)return;
  if(uploadDirty.value){uploadReload=reload;uploadConfirm.value=true;return;}
  await finishUploadClose(reload);
}
async function finishUploadClose(reload=false){
  uploadEpoch++;uploadOpen.value=false;uploadDirty.value=false;newVersion.value=null;
  if(reload)await load();
  await restoreUploadFocus();
}
function resolveUploadLeave(accept){
  uploadConfirm.value=false;
  if(accept)void finishUploadClose(uploadReload);
}

async function versionSaved(result){
  if(!uploadOpen.value)return;
  uploadOpen.value=false;pendingVersion.value=result;versionNotice.value='';
  emit('changed');
  await refreshSavedVersion();
}
async function refreshSavedVersion(){
  const scope=`${identityKey.value}:${props.id}`,result=pendingVersion.value;
  if(!result||uploadRefreshing.value)return;
  uploadRefreshing.value=true;
  const item=await load();
  if(scope!==`${identityKey.value}:${props.id}`||pendingVersion.value!==result)return;
  uploadRefreshing.value=false;
  if(!item)return;
  void panels.value?.refresh();
  const saved=item.versions?.find(version=>version.id===result.id&&!version.deleted_at);
  if(!saved||saved.status!=='published'){
    error.value='版本已保存，但尚未读取到本次发布记录。请重试核对，无需重复上传。';return;
  }
  const candidates=(item.attachments||[]).filter(file=>file.kind==='prototype'&&file.owner_id===result.id);
  pendingVersion.value=null;
  if(!candidates.length){versionNotice.value='本次发布的版本没有原型附件，请通过顶部「协作与版本管理」页签维护。';await restoreUploadFocus();return;}
  await nextTick();
  if(scope!==`${identityKey.value}:${props.id}`||suspended.value)return;
  if(candidates.length===1)preview(candidates[0],true);
  else chooser.value=candidates;
}
function retryLoad(){if(pendingVersion.value)void refreshSavedVersion();else void load();}
async function closeChooser(){if(suspended.value)return;chooser.value=null;await restoreUploadFocus();}
async function chooseFile(file){
  if(suspended.value)return;
  chooser.value=null;await nextTick();preview(file,true);
}

defineExpose({ discard, refreshProposals: () => {
  if (!uploadRefreshing.value) void load();
  return Promise.all([panels.value?.refresh(), editChat.value?.refreshProposals()]);
} });
</script>
<template>
  <Teleport :to="PREVIEW_PAGE_HOST">
    <section ref="page" class="project-workspace-page" role="region" aria-label="项目工作区" tabindex="-1" :inert="suspended || editNoticeOpen || editSessionDialog || uploadOpen || !!chooser || proposalSettingsOpen || undefined" :aria-hidden="suspended || editNoticeOpen || editSessionDialog || uploadOpen || !!chooser || proposalSettingsOpen || undefined">
      <div class="project-workspace-surface">
        <header class="project-workspace-header">
          <button ref="back" type="button" class="prototype-button project-workspace-back" :disabled="suspended || busy || overlay" @click="close"><ArrowLeft :size="16" aria-hidden="true"/>返回</button>
          <PreviewWorkspaceTabs :panel-id="panelId" :model-value="active" :disabled="navigationBlocked()" @update:model-value="switchTab"/>
          <div v-if="context && active==='preview'" class="project-workspace-actions">
            <ProjectProposalSettings v-if="!context.recycled" ref="proposalSettings"
              :project-id="context.projectId" :identity-key="identityKey" :revision="context.projectRevision" :enabled="context.proposalEnabled"
              :can-manage="context.canManageProposalSettings" :api="internalApi" :suspended="suspended" :disabled="busy||overlay||!!error"
              @open-change="proposalSettingsOpen=$event" @busy-change="proposalSettingsBusy=$event"
              @saved="proposalSettingsSaved" @permission-change="load"/>
            <ProjectEditModeButton v-if="canUseOnlineBuild || editing" :active="editing" :disabled="modeSwitchBlocked()" @toggle="setEditing"/>
            <PreviewSelectionToggle v-if="canSelectLatest || (canSelectEdit && buildTarget.canSelectPreview.value)"
              :picking="selection.picking.value" :busy="selectingLatest"
              :disabled="annotationBlocked() || (!canSelectLatest && !candidatePreview?.selectionReady) || selection.uncertain.value"
              @toggle="toggleSelection"/>
          </div>
        </header>
        <div class="project-workspace-content">
          <PreviewLoadingIndicator v-if="loading && !context" page/>
          <div v-else-if="error && !context" class="project-workspace-empty" role="alert">
            <h2>无法打开项目工作区</h2><p>{{ error }}</p><button type="button" class="prototype-button" :disabled="loading || suspended" @click="retryLoad">重试</button>
          </div>
          <template v-else-if="context">
            <p v-if="error" class="project-workspace-error" role="alert">{{ error }} <button type="button" class="prototype-button" :disabled="loading || suspended || busy || overlay" @click="retryLoad">重试</button></p>
            <div ref="splitBody" class="project-workspace-body" :class="{'is-editing':editVisible,'is-dragging':dragging}" :style="{'--project-edit-sidebar-width':`${sidebarWidth}px`}">
              <div class="project-workspace-main" :inert="editBusy || undefined">
                <section v-show="active==='preview'" :id="`${panelId}-preview`" class="project-workspace-preview" role="tabpanel" :aria-labelledby="`${panelId}-tab-preview`" :inert="active!=='preview' || undefined">
                  <ProjectEditSources :session="editSession" :actions="editActions"
                    :active="editVisible" :disabled="editDisabled || editSessionDialog" @session-change="resetAnnotationMode"/>
                  <BuildCandidatePreview v-if="editSession.candidate.value" hide-header ref="artifactPreview" :key="candidateKey" :artifact="editSession.candidate.value"
                    track-viewport :initial-viewport="initialViewport" @preview-error="editSession.handlePreviewError"
                    :active="candidateVisible && !!editSession.candidate.value" :suspended="suspended || overlay || (busy && !selection.selected.value)"
                    :annotation-enabled="canSelectEdit && buildTarget.canSelectCandidate.value" :selection="selection"
                    @selected="selection.selectedTarget" @selection-edit="event => selection.editDraft(event.id, event.position)"
                    @close="closeCandidate" @escape="buildTarget.cancelSelection() || closeCandidate()"/>
                  <BuildCandidatePreview v-if="editSession.sourceAttachment.value" hide-header ref="sourcePreview"
                    :key="editSession.sourcePreviewKey.value" track-viewport :initial-viewport="initialViewport"
                    :source-attachment="editSession.sourceAttachment.value" :active="candidateVisible && !editSession.candidate.value"
                    :suspended="suspended || overlay || busy" :annotation-enabled="canSelectEdit" :selection="selection"
                    @selected="selection.selectedTarget" @selection-edit="event => selection.editDraft(event.id, event.position)"/>
                  <PreviewSelectionComment v-if="candidateVisible && !overlay && !suspended" :selection="selection" :project-id="context.projectId"
                    :disabled="!canStashEditAnnotation" :before-escape="()=>editChat?.escapeSessionUi()"/>
                  <p v-if="candidateVisible && selection.error.value" class="project-workspace-error" role="alert">{{ selection.error.value }}</p>
                  <div v-show="!candidateVisible" class="project-workspace-empty"><FileImage :size="40" aria-hidden="true"/>
                  <h2>{{ editVisible ? '当前来源没有可预览的原型' : files.length ? '选择原型开始预览' : emptyState.title }}</h2>
                  <p class="project-workspace-empty-description">{{ editVisible ? editSession.sourceNotice.value : files.length ? '选择下方原型文件即可预览。' : emptyState.description }}</p>
                  <p v-if="versionNotice" role="status" class="project-workspace-empty-description">{{ versionNotice }}</p>
                  <div v-if="!editVisible" class="project-workspace-empty-actions">
                    <button v-if="canUseOnlineBuild && !files.length" type="button" class="prototype-button primary" :disabled="modeSwitchBlocked()" :aria-controls="`${panelId}-edit`" :aria-describedby="`${panelId}-build-notice`" @click="setEditing(true, $event.currentTarget)"><SquarePen :size="16" aria-hidden="true"/>在线构建</button>
                    <button v-if="canUploadFirst" type="button" class="prototype-button" :disabled="suspended||busy||overlay||loading||!!error||!!pendingVersion" @click="openUpload"><Upload :size="16" aria-hidden="true"/>上传原型</button>
                    <button v-for="file in files" :key="file.id" type="button" class="prototype-button" @click="preview(file)">查看原型：{{ file.name }}</button>
                    <button type="button" class="prototype-button" :disabled="suspended||busy||overlay" @click="switchTab('project')">查看项目详情</button>
                  </div>
                  <p v-if="canUseOnlineBuild && !files.length" :id="`${panelId}-build-notice`" class="project-workspace-build-notice">构建成功后自动保存为修改方案。</p>
                  </div>
                </section>
                <PreviewProjectPanels @open-versions="switchTab('versions')" ref="panels" :context="context" :active="active" :panel-id="panelId" :proposal-version="proposalVersion" :identity-key="identityKey" :can-edit="canEdit" :can-manage="canManage" :can-propose="context.canCreate" :refresh-key="refreshKey"
                  :suspended="suspended||editBusy||uploadOpen||!!chooser" :before-project-delete="beforeDelete"
                  @proposal-version-change="proposalVersion=$event" @preview="preview" @changed="changed" @invalidated="invalidated" @project-deleted="deleted"
                  @dirty-change="panelDirty=$event" @busy-change="panelBusy=$event" @overlay-change="panelOverlay=$event">
                  <template #first-version-actions="{ disabled }">
                    <div v-if="!context.recycled && !files.length" class="project-first-version-actions">
                      <button v-if="canUploadFirst" type="button" class="prototype-button primary" :disabled="disabled||busy||overlay||loading||!!error||!!pendingVersion" @click="openUpload"><Upload :size="16" aria-hidden="true"/>上传原型</button>
                      <button v-if="canUseOnlineBuild" type="button" class="prototype-button" :class="{ primary: !canUploadFirst }" :disabled="disabled || modeSwitchBlocked()" @click="setEditing(true, $event.currentTarget)"><SquarePen :size="16" aria-hidden="true"/>在线构建</button>
                      <p v-if="context.repositoryEnabled || canUseOnlineBuild">{{ context.repositoryEnabled ? '正式版本请通过项目仓库导入。' : '构建成功后自动保存为修改方案。' }}</p>
                    </div>
                  </template>
                </PreviewProjectPanels>
              </div>
              <PreviewSidebarDivider v-show="editVisible" :width="sidebarWidth" :minimum="minimum" :maximum="maximum" :controls="`${panelId}-edit`" label="调整编辑对话区域宽度" :disabled="suspended||busy||overlay||!!error" :dragging="dragging" @start="resizeStart" @move="resizeMove" @end="resizeEnd" @resize-key="resizeKey"/>
              <aside v-show="editVisible" :id="`${panelId}-edit`" class="project-workspace-edit" aria-label="项目编辑侧栏" :inert="!editVisible || undefined"><ProjectEditChat ref="editChat" :session="editSession" :actions="editActions"
                :active="editVisible" :disabled="editDisabled"
                :proposal-context="context" :read-proposals="readProposals" :identity-key="identityKey" @open-feedback="openFeedback"
                :pending-comment="!!selection.selected.value" @open-proposal-details="openEditProposal" @locate-annotation="(item, trigger) => annotationAction(item, trigger, 'locate')"
                @edit-annotation="(item, trigger) => annotationAction(item, trigger, 'edit')"
                @reselect-annotation="(item, trigger) => annotationAction(item, trigger, 'reselect')" @remove-annotation="removeAnnotation"
      @session-change="resetAnnotationMode" @session-dialog="editSessionDialog=$event"/></aside>
            </div>
          </template>
        </div>
      </div>
    </section>
  </Teleport>
  <ProjectEditModeNotice ref="editNotice" :scope-key="`${identityKey}:${context?.projectId || ''}`" :suspended="suspended || !!error || !canUseOnlineBuild" @open-change="editNoticeOpen=$event"/>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="resolveLeave(false)" @confirm="resolveLeave(true)"/>
  <VersionForm v-if="uploadOpen" ref="uploadForm" above-preview :version="newVersion" :busy="uploadBusy" :suspended="suspended||uploadConfirm" :conflict="uploadConflict" :error="uploadError" :return-focus="uploadTrigger" @close="closeUpload()" @reload="closeUpload(true)" @dirty-change="uploadDirty=$event" @save="saveUpload"/>
  <UnsavedChangesDialog :open="uploadConfirm" @cancel="resolveUploadLeave(false)" @confirm="resolveUploadLeave(true)"/>
  <IterationModal v-if="chooser" title="选择原型附件" :suspended="suspended" @close="closeChooser"><div class="project-workspace-empty-actions"><button v-for="file in chooser" :key="file.id" type="button" class="prototype-button" @click="chooseFile(file)">{{ file.name }}</button></div></IterationModal>
</template>
<style scoped>
.project-workspace-page{position:fixed;inset:0;z-index:auto;overflow:auto;background:var(--mj-bg,#f1f5f9);outline:none}
.project-workspace-surface{display:flex;flex-direction:column;min-width:1024px;height:100%;min-height:480px;background:var(--mj-surface,#fff)}
.project-workspace-header{display:flex;align-items:center;flex-shrink:0;gap:12px;min-height:56px;padding:6px 14px;border-bottom:1px solid var(--mj-border,#e2e8f0)}
.project-workspace-back{display:inline-flex;align-items:center;gap:6px;flex-shrink:0}
.project-workspace-actions{display:flex;align-items:center;flex-shrink:0;gap:var(--mj-space-2,.5rem)}
.project-workspace-actions:empty{display:none}
.project-workspace-content{position:relative;display:flex;flex:1;min-height:0;flex-direction:column;overflow:hidden}
.project-workspace-body{display:flex;flex:1;min-height:0;min-width:0}.project-workspace-body.is-editing{display:grid;grid-template-columns:minmax(0,1fr) var(--project-edit-sidebar-width);grid-template-rows:minmax(0,1fr)}
.project-workspace-main{grid-column:1;grid-row:1;display:flex;flex-direction:column;min-height:0;min-width:0;flex:1;overflow:hidden}.project-workspace-preview{display:flex;flex-direction:column;flex:1;min-height:0;min-width:0}.project-workspace-edit{grid-column:2;grid-row:1;min-height:0;min-width:0}
.project-workspace-body.is-dragging{cursor:col-resize;user-select:none}.project-workspace-body.is-dragging :deep(iframe){pointer-events:none}
.project-workspace-empty{display:flex;flex:1;min-height:0;flex-direction:column;align-items:center;justify-content:center;gap:12px;overflow:auto;padding:32px;color:var(--mj-muted,#64748b);text-align:center}
.project-workspace-empty h2{margin:0;font-size:18px;font-weight:600;color:var(--mj-text,#0f172a)}
.project-workspace-empty p{margin:0;font-size:13px;line-height:1.7}
.project-workspace-empty-description{max-width:460px;overflow-wrap:anywhere}
.project-workspace-empty .project-workspace-build-notice{max-width:460px;font-size:12px}
.project-workspace-empty-actions{display:flex;flex-wrap:wrap;justify-content:center;gap:12px;margin-top:4px}
.project-workspace-error{margin:0;padding:12px 16px;color:var(--mj-danger,#dc2626);font-size:13px;border-bottom:1px solid var(--mj-border,#e2e8f0)}
.project-first-version-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; margin-top: 12px; }
.project-first-version-actions p { flex-basis: 100%; }
</style>
