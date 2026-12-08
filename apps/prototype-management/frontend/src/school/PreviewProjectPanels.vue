<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import ProjectDrawer from './ProjectDrawer.vue';
import IterationWorkspace from './IterationWorkspace.vue';
import ProjectProposalsDrawer from './ProjectProposalsDrawer.vue';
import ProposalForm from './ProposalForm.vue';
import ProposalDrawer from './ProposalDrawer.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import { fileMeta, downloadFile } from './api';
import { loadLoginSession } from '../session';
const props=defineProps({context:Object,active:String,panelId:String,proposalVersion:String,identityKey:String,canEdit:Boolean,canManage:Boolean,canPropose:Boolean,suspended:Boolean,beforeProjectDelete:Function,refreshKey:Number});
const emit=defineEmits(['preview','changed','project-deleted','invalidated','dirty-change','busy-change','overlay-change','open-versions','proposal-version-change']);
const showLegacy=ref(false),iterations=ref(null);
const state=ref({}),filters=ref({}),seen=reactive({versions:false,proposals:false,project:false}),versions=ref(null),proposalList=ref(null),form=ref(null),detail=ref(null);
const versionDirty=ref(false),versionBusy=ref(false),versionOverlay=ref(false),formDirty=ref(false),formBusy=ref(false),formOverlay=ref(false),detailDirty=ref(false),detailBusy=ref(false),detailOverlay=ref(false);
const project=ref(null),projectDirty=ref(false),projectBusy=ref(false),projectOverlay=ref(false);
const composing=ref(null),proposalId=ref(''),confirmOpen=ref(false),refreshKey=ref(0);
const roundDirty=ref(false),roundBusy=ref(false);
const canChangeRound=computed(()=>{
  if (!props.identityKey || props.context.recycled || props.context.canManageProject !== true || props.context.lifecycleState === 'draft' || props.context.setupState === 'pending') return false;
  const session=loadLoginSession();
  return !!session && !session.isProxying && (!session.actorUserId || session.actorUserId === session.userId);
});
const dirty=computed(()=>projectDirty.value||versionDirty.value||formDirty.value||detailDirty.value||roundDirty.value),busy=computed(()=>projectBusy.value||versionBusy.value||formBusy.value||detailBusy.value||roundBusy.value);
const summaryOverlay=ref(false);
const overlay=computed(()=>summaryOverlay.value||projectOverlay.value||versionOverlay.value||!!composing.value||!!proposalId.value||formOverlay.value||detailOverlay.value||confirmOpen.value);
let leaveResolve,discardPending;
function discard(){project.value?.discard();projectDirty.value=false;versions.value?.discard();iterations.value?.discard();proposalList.value?.discard();form.value?.discard();detail.value?.discard();versionDirty.value=formDirty.value=detailDirty.value=false;}
async function openIterationProposal(id) {
  showLegacy.value = false;
  await nextTick();
  return iterations.value?.openProposal(id);
}
defineExpose({discard,closeDetail,openDetail:open,openIterationProposal,refresh:()=>{refreshKey.value++;iterations.value?.refresh();project.value?.refreshMetadata();}});
watch(()=>props.active,value=>{if(value==='versions'||value==='proposals'||value==='project')seen[value]=true;},{immediate:true});
watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});
watch(busy,value=>emit('busy-change',value),{flush:'sync'});
watch(overlay,value=>emit('overlay-change',value),{flush:'sync'});
function resolveLeave(accept){if(accept)discardPending?.();confirmOpen.value=false;const resolve=leaveResolve;leaveResolve=null;discardPending=null;resolve?.(accept);}
async function leave(isDirty,discard){if(busy.value||props.suspended||confirmOpen.value)return false;if(!isDirty)return true;discardPending=discard;confirmOpen.value=true;return new Promise(resolve=>leaveResolve=resolve);}
async function navigate(patch,reload){
  if((state.value.compose||state.value.version_edit)&&!await leave(versionDirty.value,()=>{versions.value?.discard();versionDirty.value=false;}))return;
  state.value={...state.value,...patch};
  if(reload){versions.value?.discard();await versions.value?.reload();}
}
async function navigateProject(_patch, reload) {
  if (reload && await leave(projectDirty.value, () => project.value?.discard())) await project.value?.reload();
}
let trigger;
function remember(){trigger=document.activeElement;}
async function restoreFocus(){await nextTick();if(trigger?.isConnected&&!trigger.closest('[inert]'))trigger.focus({preventScroll:true});}
function propose(data){if(props.context.recycled||!props.canPropose)return;remember();composing.value={project:props.context.projectId,version:data.version||props.context.versionId};}
async function closeForm(){if(await leave(formDirty.value,()=>form.value?.discard())){composing.value=null;formDirty.value=false;await restoreFocus();}}
function open(id, source) {
  remember();
  if (source instanceof HTMLElement) trigger = source;
  proposalId.value = id;
}
async function closeDetail({ focus = true } = {}) {
  const id = proposalId.value;
  if (!id) return true;
  if (!await leave(detailDirty.value, () => detail.value?.discard()) || proposalId.value !== id) return false;
  proposalId.value = '';
  detailDirty.value = detailBusy.value = detailOverlay.value = false;
  if (focus) await restoreFocus();
  return true;
}
function changed(){refreshKey.value++;void project.value?.refreshMetadata();emit('changed');}
async function created(){composing.value=null;formDirty.value=false;filters.value={...filters.value,pp:null};changed();await proposalList.value?.reset();await restoreFocus();}
async function deleted(){proposalId.value='';detailDirty.value=false;changed();await restoreFocus();}
onBeforeUnmount(()=>{resolveLeave(false);emit('dirty-change',false);emit('busy-change',false);emit('overlay-change',false);});
const proposalFilters=computed(()=>({q:filters.value.pq||'',status:filters.value.ps||'',proposal_type:filters.value.pt||'',scope:filters.value.pscope||'all',page:Number(filters.value.pp)||1}));
</script>
<template>
  <section v-show="active==='versions'" :id="`${panelId}-versions`" class="preview-workspace-panel" role="tabpanel" :aria-labelledby="`${panelId}-tab-versions`" :inert="active!=='versions'||undefined">
    <template v-if="seen.versions"><div v-if="showLegacy" class="iw-legacy-return"><button type="button" class="prototype-button" :disabled="busy||overlay" @click="showLegacy=false">返回协作工作区</button></div><ProjectDrawer v-if="showLegacy" ref="versions" embedded direct :id="context.projectId" :project-type="context.projectType" :recycled="context.recycled" tab="versions" :compose="state.compose==='version'" :version-id="state.version_edit" :version-scope="state.version_scope" :identity-key="identityKey" :can-edit="canEdit&&!context.recycled" :can-manage="canManage" :suspended="suspended" @navigate="navigate" @version-form-navigate="navigate" @saved="changed" @preview="emit('preview',$event)" @download="downloadFile" @propose="propose" @dirty-change="versionDirty=$event" @busy-change="versionBusy=$event" @confirm-open-change="versionOverlay=$event" @invalidated="emit('invalidated')"/><IterationWorkspace v-show="!showLegacy" ref="iterations" :project-id="context.projectId" :project-type="context.projectType" :recycled="context.recycled" :active="active==='versions'&&!showLegacy" :identity-key="identityKey" :suspended="suspended||confirmOpen" @legacy="showLegacy=true" @changed="emit('changed')" @busy-change="versionBusy=$event" @overlay-change="versionOverlay=$event" @dirty-change="versionDirty=$event" @invalidated="emit('invalidated')" @preview="emit('preview',fileMeta({...$event,storage_type:$event.storageType,owner_type:$event.ownerType,owner_id:$event.ownerId,internal_project:context.projectType==='internal'},context.recycled))">
      <template #first-version-actions="{ disabled }">
        <slot name="first-version-actions" :disabled="disabled" />
      </template>
    </IterationWorkspace></template>
  </section>
  <section v-show="active==='proposals'" :id="`${panelId}-proposals`" class="preview-workspace-panel" role="tabpanel" :aria-labelledby="`${panelId}-tab-proposals`" :inert="active!=='proposals'||undefined">
    <template v-if="seen.proposals">
      <ProjectProposalsDrawer ref="proposalList" embedded :can-edit="canEdit" :can-review="canChangeRound" @overlay-change="summaryOverlay=$event" :id="context.projectId" :version-id="context.versionId" :versions="context.versions" :version-filter="proposalVersion" @version-filter-change="emit('proposal-version-change',$event)" @open-versions="emit('open-versions')" :project-type="context.projectType" :identity-key="identityKey" :recycled="context.recycled" :filters="proposalFilters" :refresh-key="refreshKey+Number(props.refreshKey||0)" :selected="proposalId" :suspended="suspended || active!=='proposals' || !!composing || !!proposalId || confirmOpen" @navigate="filters={...filters,...$event}" @proposal="open" @invalidated="emit('invalidated')" @delivered="changed" @dirty-change="roundDirty=$event" @busy-change="roundBusy=$event"/>
    </template>
  </section>
  <section v-show="active==='project'" :id="`${panelId}-project`" class="preview-workspace-panel" role="tabpanel" :aria-labelledby="`${panelId}-tab-project`" :inert="active!=='project'||undefined">
    <ProjectDrawer v-if="seen.project" ref="project" embedded direct details-panel @collaborators-changed="iterations?.refresh()" :before-delete="beforeProjectDelete" @deleted="emit('project-deleted')" :id="context.projectId" :project-type="context.projectType" :recycled="context.recycled" tab="details" :identity-key="identityKey" :can-edit="canEdit&&!context.recycled" :can-manage="canManage" :suspended="suspended||active!=='project'||confirmOpen" @navigate="navigateProject" @saved="changed" @dirty-change="projectDirty=$event" @busy-change="projectBusy=$event" @confirm-open-change="projectOverlay=$event" @invalidated="emit('invalidated')"/>
  </section>
  <ProposalForm v-if="composing" ref="form" above-preview :project-type="context.projectType" :initial-project="composing.project" :initial-version="composing.version" :suspended="suspended||confirmOpen" @close="closeForm" @saved="created" @dirty-change="formDirty=$event" @busy-change="formBusy=$event" @overlay-change="formOverlay=$event"/>
  <ProposalDrawer v-if="proposalId" ref="detail" :id="proposalId" :project-type="context.projectType" :expected-project-id="context.projectId" :recycled="context.recycled" :can-edit="canEdit" :suspended="suspended||confirmOpen" @close="closeDetail" @saved="changed" @deleted="deleted" @preview="emit('preview',$event)" @download="downloadFile" @dirty-change="detailDirty=$event" @busy-change="detailBusy=$event" @overlay-change="detailOverlay=$event" @invalidated="emit('invalidated')"/>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="resolveLeave(false)" @confirm="resolveLeave(true)"/>
</template>
<style>
.iw-legacy-return{padding:10px 16px;border-bottom:1px solid var(--mj-border,#e2e8f0)}
.preview-workspace-unavailable{padding:24px;color:var(--mj-danger,#dc2626);font-size:13px}

.preview-workspace-panel{display:flex;flex:1;min-height:0;min-width:0;flex-direction:column;overflow:hidden;background:var(--mj-surface,#fff)}
.preview-workspace-panel>.preview-embedded-panel{flex:1}
.preview-workspace-panel .school-drawer-body--list{display:flex;flex:1;min-height:0;flex-direction:column}
.preview-workspace-panel .school-list-section{flex:1;min-height:0;display:flex;flex-direction:column}
.preview-workspace-panel .school-version-scroll{flex:1;min-height:0}

.preview-workspace-panel .preview-project-details > :is(.record-body,.school-drawer-body){padding:16px;background:var(--mj-bg,#f1f5f9)}
.preview-workspace-panel .preview-project-details :is(.info-section,.prototype-info-section,.repository-config){width:100%;max-width:1100px;margin:0 auto 16px}
.preview-workspace-panel .preview-project-details :is(.field-grid,.prototype-fields){grid-template-columns:repeat(2,minmax(0,1fr))}
.preview-workspace-panel .preview-project-details :is(.field,.prototype-field){grid-column:auto}
.preview-workspace-panel .preview-project-details :is(.field.full,.prototype-field.full){grid-column:1 / -1}
</style>
