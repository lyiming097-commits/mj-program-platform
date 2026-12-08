<script setup>

import ProposalDetailDialog from '@/components/ProposalDetailDialog.vue';
import ProposalAIRewrite from './ProposalAIRewrite.vue';
import ProposalAutomaticRewrite from '../components/ProposalAutomaticRewrite.vue';
import ProposalRevisionNotes from '@/components/ProposalRevisionNotes.vue';
import ProposalResubmitEditor from '@/components/ProposalResubmitEditor.vue';

import { projectVisibilitySummary } from '../ui/project-visibility.js';
import { computed, inject, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { attachmentTasks } from '@/ui/attachment-tasks.js';
import { PlatformImagePreviewDialog } from '@platform-ui';
import ProposalImages from './ProposalImages.vue';
import ProposalRichContent from './ProposalRichContent.vue';
import { isProposalImage, useProposalImages } from './proposal-images';
import './proposal-images.css';
import { X, FileText, Layers, School, UserRound, Clock3, CalendarDays, CheckCircle2, Trash2 } from '@lucide/vue';
import PrototypeFileLinks from '@/components/PrototypeFileLinks.vue';
import './proposals.css';
import ProjectActionDialog from './ProjectActionDialog.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import PeopleMultiSelect from './PeopleMultiSelect.vue';
import MultiEmployeeField from './MultiEmployeeField.vue';
import PlatformRichTextEditor from '@/ui/ProposalRichTextEditor.vue';
import ExampleAttachmentField from '@/components/examples/ExampleAttachmentField.vue';
import ProposalRecordContent from './ProposalRecordContent.vue';
import { resultHasContent } from '../ui/proposal-result-upload.js';
import { internalApi, fileMeta, label, proposalStatuses, proposalTime as time, audit, proposalImageBlob } from './api';

const props = defineProps({ embedded: Boolean, id: String, expectedProjectId: String, initialAction: String, projectType: { type: String, default: 'school' }, recycled: Boolean, canEdit: Boolean, suspended: Boolean, currentUserId: String });
const schoolApi = internalApi;
const internal = computed(() => item.value?.recipient_side !== 'school');
const emit = defineEmits(['close', 'dirty-change', 'busy-change', 'overlay-change', 'saved', 'preview', 'download', 'invalidated', 'deleted', 'confirm-open-change']);
const locateInPreview=inject('prototype-preview-locate',null);
async function locateOriginal(){if(!item.value?.preview_anchor||saving.value)return;try{if(locateInPreview)await locateInPreview(item.value.preview_anchor,{proposalId:item.value.id,expectedVersion:item.value.version_id});else{const meta=await schoolApi.get(`attachments/${item.value.preview_anchor.attachmentId}/${props.recycled?'?project_scope=deleted':''}`);emit('preview',{...fileMeta({...meta,internal_project:internal.value},props.recycled),previewAnchor:item.value.preview_anchor,previewProposalId:item.value.id});}}catch(e){error.value=e.message||'原附件已移除或无权查看。';}}
const projectContext = ref(null);
const item = ref(null), loading = ref(false), error = ref(''), body = ref(''), assignee = ref([]), originalAssignees = ref([]), operation = ref(''), operationBusy = ref(false), urls = new Set();
const deliveryOpening = ref(false), deliveryError = ref('');
const deliveryStatus = {
  recorded: '已记录', school_pending: '待向学校开放', confirmation: '已提交确认', manual_review: '待人工核对',
};
let deliveryRequest = null;
function cancelDeliveryPreview() {
  deliveryRequest?.abort();
  deliveryRequest = null;
  deliveryOpening.value = false;
  deliveryError.value = '';
}
async function previewDelivery(receipt) {
  const proposal = item.value;
  if (!proposal || !receipt.version_id || deliveryOpening.value || saving.value || props.suspended || dirty.value) return;
  const request = new AbortController();
  deliveryRequest = request;
  deliveryOpening.value = true;
  deliveryError.value = '';
  try {
    const version = await schoolApi.get(`versions/${receipt.version_id}/${props.recycled ? '?project_scope=deleted' : ''}`,
      { signal: request.signal });
    if (request.signal.aborted || proposal.id !== item.value?.id || props.suspended) return;
    const file = version.attachments?.find(attachment => attachment.kind === 'prototype');
    if (version.project_id !== proposal.project_id || version.status !== 'published' || !file) {
      throw new Error('该交付版本的原型已不可预览。');
    }
    emit('preview', fileMeta({ ...file, internal_project: true }, props.recycled));
  } catch (reason) {
    if (!request.signal.aborted) deliveryError.value = reason.message;
  } finally {
    if (deliveryRequest === request) {
      deliveryOpening.value = false;
      deliveryRequest = null;
    }
  }
}
watch(() => [props.id, props.currentUserId], cancelDeliveryPreview);
onBeforeUnmount(cancelDeliveryPreview);
const editorBusy = ref(false), editorDirty = ref(false);
const rewriteBusy = ref(false);
const saving = computed({ get: () => operationBusy.value || editorBusy.value || rewriteBusy.value, set: value => { operationBusy.value = value; } });
const resultHtml = ref(''), resultFiles = ref([]), resultPreview = ref(false), recordPreview = ref(false), uploadUncertain = ref(false);
const uploadOwner = {};
const resultTaskContext = { owner: uploadOwner, name: '处理结果附件', retry: () => act('complete'), verify: () => { error.value = '请刷新提议核对处理记录；当前输入已保留，核对前请勿重复提交。'; } };
const deleteOpen = ref(false), deleteError = ref(''), unavailable = ref(false);
const canDelete = computed(() => !props.recycled && !unavailable.value && item.value?.allowed_actions?.includes('delete'));
const finishConfirm = ref(false), operationConfirm = ref(false); let pendingOperation = '';
let editTrigger = null;
function chooseOperation(next) { if (['resubmit','execution'].includes(next)) editTrigger = document.activeElement; if (saving.value || props.suspended || (next && !(next === 'execution' ? item.value?.can_edit_execution : permits(next)))) return; if (next === 'assign' && (schoolSide.value || internal.value)) loadRecipients(); if (dirty.value) { pendingOperation = next; operationConfirm.value = true; } else { discard(); operation.value = next; } }
function cancelForm() {
  if (props.initialAction && operation.value === props.initialAction) emit('close');
  else chooseOperation('');
}
function discardOperation() { discard(); operation.value = pendingOperation; operationConfirm.value = false; }
const processingForm = ref(null);
watch(operation, async value => { if (!value) return; await nextTick(); processingForm.value?.querySelector('input, textarea, [contenteditable="true"]')?.focus(); });
const videoError = ref(false);
const videos = ref([]), conflict = ref(false), refreshConfirm = ref(false); let sequence = 0, initialActionConsumed = false;
const acceptanceDenied = ref(false);
const needsRefresh = computed(() => conflict.value || acceptanceDenied.value);
const images = useProposalImages(() => item.value ? { html: item.value.detail_html, attachments: item.value.attachments } : null,
  (file, signal, onProgress) => proposalImageBlob(internal.value ? { ...file, internal_project: true } : file, signal, props.recycled, onProgress));
const otherFiles = computed(() => images.state.files.filter(file => !isProposalImage(file)));
const schoolSide = computed(() => item.value?.recipient_side === 'school');
const permits = action => Boolean(!props.recycled && item.value?.allowed_actions?.includes(action));
const canConfirm = computed(() => permits('confirm'));
const canAccept = computed(() => permits('accept'));
const currentAssigneeIds = computed(() => item.value?.assignees?.map(person => person.id) ?? (item.value?.assigned_to_id ? [item.value.assigned_to_id] : []));
const candidates = ref([]), recipientLoading = ref(false), recipientError = ref(''); let recipientSequence = 0;
const personKey = p => p.id || 'platform:' + p.platform_user_id;
const schoolIds = computed({ get: () => assignee.value.map(personKey), set: ids => { assignee.value = ids.map(id => candidates.value.find(p => personKey(p) === id) || item.value?.people?.find(p => personKey(p) === id) || assignee.value.find(p => personKey(p) === id) || { id }); } });
const recipientOptions = computed(() => [...new Map([...(item.value?.assignees || []).map(p => ({ value: p.id, label: p.name + (p.active ? '' : '（已停用，请移除）') })), ...candidates.value.map(p => ({ value: personKey(p), label: p.name, description: p.username }))].map(p => [p.value, p])).values()]);
async function loadRecipients() {
  const current = ++recipientSequence; recipientError.value = ''; candidates.value = [];
  if (!item.value || !(schoolSide.value || internal.value)) return;
  recipientLoading.value = true;
  try { const people = await schoolApi.get(`projects/${item.value.project_id}/${internal.value ? 'proposal-assignees' : 'school-assignees'}/${!internal.value ? '?proposal=' + item.value.id : ''}`); if (current === recipientSequence) candidates.value = people; }
  catch (reason) { if (current === recipientSequence) recipientError.value = reason.message; }
  finally { if (current === recipientSequence) recipientLoading.value = false; }
}
const assigneeNames = computed(() => item.value?.assignees?.map(p => p.name).join('、') || item.value?.assignee_name || '未分配');
const memberKeys = people => people.map(p => p.platform_user_id || p.id).sort();
const dirty = computed(() => editorDirty.value || !!resultHtml.value || resultFiles.value.length > 0 || Boolean(body.value) || operation.value === 'assign' && JSON.stringify(memberKeys(assignee.value)) !== JSON.stringify(memberKeys(originalAssignees.value)));
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(saving, value => emit('busy-change', value), { flush: 'sync' });
watch(deleteOpen, value => emit('confirm-open-change', value), { flush: 'sync' });
watch(() => resultPreview.value || recordPreview.value || deleteOpen.value || refreshConfirm.value || finishConfirm.value || operationConfirm.value || Boolean(images.state.source), value => emit('overlay-change', value), { flush: 'sync' });
const videoOwner = {}, videoControllers = new Map();
function revoke() { attachmentTasks.releaseOwner(videoOwner); videoControllers.forEach(c => c.abort()); videoControllers.clear(); urls.forEach(url => URL.revokeObjectURL(url)); urls.clear(); }
async function load() {
  const current = ++sequence; projectContext.value = null; loading.value = true; error.value = ''; conflict.value = false; acceptanceDenied.value = false; revoke();
  try {
    const data = await schoolApi.get(`proposals/${props.id}/${props.recycled ? '?project_scope=deleted' : ''}`); if (current !== sequence) return;
    videos.value = []; videoError.value = false;
    if (props.expectedProjectId && data.project_id !== props.expectedProjectId) { item.value = null; unavailable.value = true; error.value = '提议不存在或已删除'; return; }
    const project = await schoolApi.get(`projects/${data.project_id}/${props.recycled ? '?project_scope=deleted' : ''}`);
    if (current !== sequence) return;
    projectContext.value = project;
    item.value = data;
    unavailable.value = false;
    originalAssignees.value = data.assignees || (data.assigned_to_id ? [{ id: data.assigned_to_id, name: data.assignee_name, platform_user_id: data.assigned_platform_user_id }] : []);
    assignee.value = originalAssignees.value.map(p => ({ ...p }));
    await Promise.all(data.attachments.filter(file => file.type.startsWith('video/')).map(file => loadVideo(file, current)));
  } catch (reason) { if (current === sequence) { error.value = reason.message; if (reason.status === 404) { unavailable.value = true; error.value = '提议不存在或已删除'; } if (props.recycled && [403,404,409].includes(reason.status)) emit('invalidated', reason.message); } }
  finally { if (current === sequence) loading.value = false; }
}
async function loadVideo(file, current = sequence) {
  if (current !== sequence || videoControllers.has(file.id)) return;
  const controller = new AbortController(); videoControllers.set(file.id, controller);
  const operation = attachmentTasks.registerOperation({ owner: videoOwner, cancel: () => controller.abort() });
  try {
    const blob = await proposalImageBlob(internal.value ? { ...file, internal_project: true } : file, controller.signal, props.recycled);
    if (current !== sequence || controller.signal.aborted) return;
    const url = URL.createObjectURL(blob); urls.add(url);
    videos.value = [...videos.value.filter(v => v.id !== file.id), { ...file, url }];
  } catch (error) { if (!controller.signal.aborted && current === sequence) videoError.value = true; }
  finally { operation.release(); if (videoControllers.get(file.id) === controller) videoControllers.delete(file.id); }
}
function retryVideos() {
  if (saving.value || props.suspended) return;
  videoError.value = false;
  for (const file of videos.value) { urls.delete(file.url); URL.revokeObjectURL(file.url); }
  videos.value = [];
  void Promise.all((item.value?.attachments || []).filter(file => file.type.startsWith('video/')).map(file => loadVideo(file)));
}
async function act(action) {
  if (action === 'resubmit') return;
  if (saving.value || resultPreview.value || uploadUncertain.value || props.suspended || needsRefresh.value || !permits(action)) return;
  if (action === 'assign' && (schoolSide.value || internal.value) && (recipientLoading.value || recipientError.value)) return;
  if (action === 'assign' && schoolSide.value && schoolIds.value.some(id => !candidates.value.some(p => p.id === id))) { error.value = '请移除已停用账号，并选择本校启用校方账号。'; return; }
  if (action === 'accept' && !canAccept.value) return;
  if (['confirm', 'reopen'].includes(action) && !canConfirm.value) return;
  if (['reopen', 'return'].includes(action) && !body.value.trim()) { error.value = action === 'return' ? '请填写退回原因。' : '请填写继续处理说明。'; return; }
  if (action === 'complete' && !(resultHasContent(resultHtml.value))) { error.value = '请填写处理结果。'; return; }
  if (action === 'assign' && !assignee.value.length) { error.value = '请至少选择一名负责人。'; return; }
  saving.value = true; error.value = '';
  try {
    const localIds = assignee.value.filter(person => !person.platform_user_id).map(person => person.id);
    const platformIds = assignee.value.filter(person => person.platform_user_id).map(person => person.platform_user_id);
    if (action === 'complete') await schoolApi.completeProposal(props.id, resultHtml.value, resultFiles.value, { taskContext: resultTaskContext, revision: item.value?.revision });
    else await schoolApi.post(`proposals/${props.id}/${action}/`, { body: body.value, revision: item.value?.revision, ...(action === 'assign' ? {
      ...(localIds.length ? { assignee_ids: localIds } : {}),
      ...(platformIds.length ? { assignee_platform_user_ids: platformIds } : {}),
    } : {}) });
    discard(); await load(); emit('saved');
  } catch (reason) { uploadUncertain.value = !!reason.uploadUncertain || action === 'return' && (!(reason.status >= 100) || reason.status >= 500); error.value = reason.message; if (reason.status === 404) { unavailable.value = true; error.value = '提议不存在或已删除'; } conflict.value = reason.status === 409; acceptanceDenied.value = reason.status === 403; }
  finally { saving.value = false; }
}

async function deleteProposal() {
  if (saving.value || props.suspended || !canDelete.value) return;
  saving.value = true; deleteError.value = '';
  try {
    await schoolApi.post(`proposals/${props.id}/delete/`, { revision: item.value?.revision });
    discard(); deleteOpen.value = false; saving.value = false; emit('deleted');
  } catch (reason) {
    deleteError.value = reason.message;
    if (reason.status === 404) { deleteOpen.value = false; unavailable.value = true; error.value = '提议不存在或已删除'; }
  } finally { saving.value = false; }
}
function discard() { if (['resubmit','execution'].includes(operation.value)) nextTick(() => { if (editTrigger?.isConnected) editTrigger.focus({ preventScroll: true }); }); editorDirty.value = false; attachmentTasks.releaseOwner(uploadOwner); resultHtml.value = ''; resultFiles.value = []; resultPreview.value = false; uploadUncertain.value = false; body.value = ''; assignee.value = originalAssignees.value.map(p => ({ ...p })); operation.value = ''; }
const returnReason = computed(() => [...(item.value?.records || [])].reverse().find(record => record.action === '退回提议')?.body || '');
const resubmitContext = computed(() => { if (!item.value) return null; const content = operation.value === 'resubmit' && item.value.author_content || item.value; return { id: item.value.id, revision: item.value.revision, projectId: item.value.project_id, detailHtml: content.detail_html, attachments: content.attachments, effectiveContent: item.value.effective_content }; });
const saveExecution = (payload, files, options) => schoolApi.editExecution(props.id, payload, files, options);
function previousRevision(row) {
  const revisions = item.value?.content_revisions || [];
  return revisions.find(entry => entry.id === row.previous_revision) || revisions.find(entry => entry.number === row.number - 1);
}
const revisionRecord = row => ({id:row.id, author_id:row.editor_id, body:'', body_html:row.detail_html, attachments:row.attachments, created_at:row.created_at});
const saveResubmission = (payload, files, options) => schoolApi.resubmitProposal(props.id, payload, files, options);
async function aiSaved() { if (!dirty.value && !saving.value && !operation.value) { await load(); emit('saved'); } }
function applyAutomaticRewrite(data) {
  if (data.id !== item.value?.id || dirty.value || operation.value || props.suspended) return;
  const changed = data.revision !== item.value.revision;
  item.value = data;
  if (changed) emit('saved');
}
function automaticRewriteInvalidated(message) {
  item.value = null; unavailable.value = true; error.value = message || '提议已不可查看。';
}
async function resubmitted() { discard(); editorBusy.value = false; await load(); emit('saved'); }
function reload() { if (dirty.value) refreshConfirm.value = true; else load(); }
async function discardAndReload() { refreshConfirm.value = false; discard(); await load(); emit('saved'); }
defineExpose({ discard });
watch(() => props.id, () => { initialActionConsumed = false; discard(); item.value = null; unavailable.value = false; deleteOpen.value = false; load(); }, { immediate: true });
watch([loading, () => props.suspended, () => props.initialAction], async () => {
  if (loading.value || props.suspended || !item.value || initialActionConsumed || !['execution','return'].includes(props.initialAction)) return;
  const intent = props.initialAction, token = sequence;
  initialActionConsumed = true;
  if (unavailable.value || (intent === 'execution' ? !item.value.can_edit_execution || props.recycled : !permits('return'))) { error.value = '当前状态或权限不允许此操作，请核对提议详情。'; return; }
  await nextTick();
  if (token === sequence && !props.suspended) chooseOperation(intent);
}, { flush: 'post' });
onBeforeUnmount(() => { attachmentTasks.releaseOwner(uploadOwner); sequence++; recipientSequence++; revoke(); emit('confirm-open-change', false); emit('dirty-change', false); emit('busy-change', false); });
</script>
<template>
  <component :is="ProposalDetailDialog" :open="Boolean(id)" :suspended="suspended || resultPreview || recordPreview || deleteOpen || refreshConfirm || finishConfirm || operationConfirm || Boolean(images.state.source)" :close-on-escape="!saving" :close-on-backdrop="!saving" labelled-by="school-proposal-title" @close="emit('close')">
    <header class="prototype-drawer-header proposal-detail-header"><div class="proposal-detail-heading"><span class="proposal-detail-icon"><FileText :size="20" /></span><div><div class="proposal-detail-title-row"><h2 id="school-proposal-title" :title="item?.title">{{ '提议详情' }}</h2><span v-if="item" class="proposal-badge" :class="item.status">{{ label(item.status, proposalStatuses) }}</span></div><p>{{ internal ? item?.departments?.map(d => d.name).join('、') || '内部项目' : item?.school_name }} · {{ item?.project_name }}<template v-if="item?.version_label"> · {{ item.version_label }}</template></p></div></div><button type="button" class="prototype-icon-button" aria-label="关闭提议详情" :disabled="saving" @click="emit('close')"><X :size="20" /></button></header>
    <div class="proposal-detail-body" :inert="operationBusy ? true : undefined">
      <p v-if="loading" role="status">正在加载提议…</p><p v-if="error" id="proposal-action-error" class="prototype-error" role="alert">{{ error }} <button v-if="!item && !unavailable" type="button" class="prototype-text-button" @click="load">重试</button></p>
      <template v-if="item && !unavailable">
        <section class="proposal-card"><h3>{{ item.effective_content ? '当前开发要求' : '提议详情' }}</h3><button v-if="item.can_edit_execution" type="button" class="prototype-button prototype-desktop-only" :disabled="saving || needsRefresh || suspended" @click="chooseOperation('execution')">修改提议</button>
          <ProposalAutomaticRewrite v-if="item.automatic_rewrite && !recycled" class="prototype-desktop-only" :id="item.id" :identity="currentUserId" :task="item.automatic_rewrite"
            :disabled="operationBusy || editorBusy || suspended || dirty || !!operation || needsRefresh" @update="applyAutomaticRewrite" @invalidated="automaticRewriteInvalidated" @busy-change="rewriteBusy=$event"/>
          <ProposalAIRewrite v-else-if="item.can_edit_execution && !recycled" :id="item.id" :revision="item.revision"
            :identity="currentUserId" :disabled="saving || suspended || dirty || !!operation || needsRefresh"
            @saved="aiSaved" @refresh="reload"/>
          <ProposalRevisionNotes v-if="item.effective_content" :revision="item.effective_content" class="prototype-desktop-only"/>
          <dl class="proposal-fields"><div v-if="item.preview_anchor" class="full"><dt>原型位置</dt><dd><button type="button" class="prototype-button" :disabled="saving||suspended" @click="locateOriginal">定位原型</button></dd></div>
          <div class="full"><dt><FileText :size="14"/>标题</dt><dd class="emphasis">{{ item.title }}</dd></div>
          <div><dt><School :size="14"/>{{ internal ? true ? '可见范围' : '归属部门' : '学校' }}</dt><dd :title="internal && projectContext ? projectVisibilitySummary(projectContext) : undefined">{{ internal ? !true ? item.departments?.map(d => d.name).join('、') : projectVisibilitySummary(projectContext) : item.school_name }}</dd></div><div><dt><Layers :size="14"/>所属项目</dt><dd>{{ item.project_name }}</dd></div><div><dt><Layers :size="14"/>关联版本</dt><dd>{{ item.version_label }}</dd></div>
          <div><dt><UserRound :size="14"/>发起人</dt><dd>{{ item.creator_name }}</dd></div><div><dt><Clock3 :size="14"/>发起时间</dt><dd>{{ time(item.created_at) }}</dd></div><div><dt><CalendarDays :size="14"/>期望完成日期</dt><dd>{{ item.expected_date || '未填写' }}</dd></div><div><dt><CheckCircle2 :size="14"/>实际完成时间</dt><dd>{{ time(item.completed_at) }}</dd></div>
          <div class="full"><dt>附件</dt><dd><p v-if="videoError" role="alert">视频预览加载失败。<button type="button" class="prototype-text-button" :disabled="saving || suspended" @click="retryVideos">重试</button></p><div v-if="videos.length" class="proposal-videos"><div v-for="file in videos" :key="file.id"><video controls :preload="true ? 'auto' : 'metadata'" playsinline @error="videoError = true" :src="file.url" :aria-label="`播放视频：${file.name}`"/><p>{{ file.name }}</p></div></div><ProposalImages :images="images" @download="emit('download', $event)"/><div v-if="otherFiles.length || !images.state.gallery.length" class="prototype-desktop-only"><PrototypeFileLinks :files="otherFiles.map(file => fileMeta(internal ? { ...file, internal_project: true } : file, props.recycled))" @preview="emit('preview', $event)" @download="emit('download', $event)" /></div></dd></div>
          <div v-if="item.detail_html.replace(/<[^>]*>/g, '').replace(/&nbsp;/g, '').trim() || /<img[\s>]/i.test(item.detail_html)" class="full"><dt>详情</dt><dd class="proposal-content"><ProposalRichContent class="school-rich-text" :images="images"/></dd></div>
        </dl></section>
        <section v-if="item.original_content" class="proposal-card proposal-content-history prototype-desktop-only"><details><summary>原始提议</summary><p v-if="item.original_content.provenance === 'migration_current'" class="prototype-help">迁移时正文；无法还原更早的首次提交原文。</p><h4>{{ item.original_content.title }}</h4><ProposalRecordContent :record="revisionRecord(item.original_content)" :internal="internal" @preview="emit('preview',$event)" @download="emit('download',$event)" @preview-open-change="recordPreview=$event"/></details><details><summary>修改记录（{{ item.content_revisions?.length || 0 }}）</summary><article v-for="row in item.content_revisions" :key="row.id"><h4>修订 #{{row.number}} · {{ {initial:'首次提交',execution:'人工修改',ai_rewrite:'AI 修改',resubmission:'原提交人重提'}[row.source] }}</h4><p class="prototype-help">{{row.editor_name}} · {{time(row.created_at)}}</p><p v-if="row.note">{{row.note}}</p><div class="proposal-revision-comparison">
          <section v-if="previousRevision(row)">
            <h5>修改前</h5>
            <ProposalRecordContent :record="revisionRecord(previousRevision(row))" :internal="internal" @preview="emit('preview',$event)" @download="emit('download',$event)" @preview-open-change="recordPreview=$event"/>
            <ProposalRevisionNotes :revision="previousRevision(row)"/>
          </section>
          <section>
            <h5>{{ previousRevision(row) ? '修改后' : '修订内容' }}</h5>
            <ProposalRecordContent :record="revisionRecord(row)" :internal="internal" @preview="emit('preview',$event)" @download="emit('download',$event)" @preview-open-change="recordPreview=$event"/>
            <ProposalRevisionNotes :revision="row"/>
          </section>
        </div></article></details></section>
        <section class="proposal-card"><fieldset :disabled="operationBusy || suspended || needsRefresh" class="school-fieldset"><div class="proposal-phase-head"><div><h3>提议阶段</h3><span class="proposal-badge" :class="item.status">{{ label(item.status, proposalStatuses) }}</span></div><div v-if="item.allowed_actions?.some(action => action !== 'delete')" class="prototype-inline-actions proposal-phase-actions">
          <button v-if="permits('return')" type="button" class="prototype-button prototype-desktop-only" :disabled="saving || needsRefresh" @click="chooseOperation('return')">退回提议</button><button v-if="permits('resubmit')" v-show="operation !== 'resubmit'" type="button" class="prototype-button primary prototype-desktop-only" :disabled="saving || needsRefresh" @click="chooseOperation('resubmit')">修改并重新提交</button><button v-if="canAccept" type="button" class="prototype-button primary" @click="act('accept')">受理提议</button>
          <button v-if="permits('complete')" type="button" class="prototype-button" @click="chooseOperation('complete')">提交处理结果</button>
          <button v-if="canConfirm" type="button" class="prototype-button primary" @click="finishConfirm = true">确认办结</button><button v-if="canConfirm" type="button" class="prototype-button" @click="chooseOperation('reopen')">要求继续处理</button><button v-if="permits('assign')" type="button" class="prototype-button" @click="chooseOperation('assign')">转交负责人</button></div></div><div class="proposal-phase-note"><p>处理方：{{ schoolSide ? '校方' : '内部' }} · 负责人：{{ assigneeNames }} · 发起人：{{ item.creator_name }}</p><p v-if="item.status === 'processing'">{{ internal ? '由当前负责人填写处理结果，项目范围内的编辑人员和管理员可调整负责人。' : schoolSide ? '由当前校方负责人填写处理结果，内部人员可以调整负责人。' : '内部人员正在处理本次提议。' }}</p><p v-if="item.status === 'review'">处理结果等待原提交人确认。</p><p v-else-if="item.status === 'pending'">{{ currentAssigneeIds.length ? `等待当前负责人 ${assigneeNames} 受理本次提议。` : '提议尚未分配负责人，请先分配负责人。' }}</p></div>
          <p v-if="uploadUncertain" class="prototype-error" role="alert">保存结果待核对，请勿重复提交。<button type="button" class="prototype-text-button" @click="reload">刷新并核对处理记录</button></p><p v-if="item.status === 'returned' && returnReason" class="proposal-return-reason" role="note"><strong>退回原因：</strong>{{ returnReason }}</p><ProposalResubmitEditor v-if="operation === 'execution' ? item.can_edit_execution : operation === 'resubmit' && permits('resubmit')" :key="item.id + ':' + item.revision" :proposal="resubmitContext" :execution="operation === 'execution'" :save="operation === 'execution' ? saveExecution : saveResubmission" :identity="currentUserId" :voice-project-id="item.project_id" :suspended="suspended || needsRefresh" @saved="resubmitted" @cancel="cancelForm" @reload="reload" @dirty-change="editorDirty = $event" @busy-change="editorBusy = $event" @overlay-change="resultPreview = $event"/><form v-if="operation && operation !== 'resubmit' && permits(operation)" ref="processingForm" id="proposal-processing-form" novalidate class="school-action-form" @submit.prevent="act(operation)"><div v-if="operation === 'assign'" class="prototype-field"><label for="proposal-assignee">新负责人 <span aria-hidden="true">*</span></label><template v-if="schoolSide || internal"><PeopleMultiSelect :menu-z-index="180" v-model="schoolIds" input-id="proposal-assignee" :aria-label="internal ? '内部负责人' : '校方负责人'" :options="recipientOptions" :disabled="saving || recipientLoading || !!recipientError" :loading="recipientLoading" described-by="proposal-recipient-error"/><p v-if="recipientLoading" role="status">{{ internal ? '正在加载内部人员…' : '正在加载校方账号…' }}</p><p v-if="recipientError" id="proposal-recipient-error" class="prototype-error" role="alert">{{ recipientError }} <button type="button" class="prototype-text-button" @click="loadRecipients">重试</button></p><p v-if="!recipientLoading && !recipientError && !candidates.length" class="prototype-help">{{ internal ? '当前项目没有其他可转交人员，请联系管理员调整项目可见范围。' : '该学校暂无启用校方账号，请先开通账号。' }}</p></template><PeopleMultiSelect :menu-z-index="180" v-else-if="!canEdit" v-model="schoolIds" input-id="proposal-assignee" aria-label="内部负责人" :options="item.people.filter(person => person.role === 'admin' && person.active).map(person => ({ value: personKey(person), label: person.name }))" :disabled="saving"/><MultiEmployeeField :menu-z-index="180" v-else v-model="assignee" input-id="proposal-assignee" :disabled="saving" /></div><div v-else class="prototype-field"><label for="proposal-result">{{ operation === 'return' ? '退回原因' : operation === 'reopen' ? '继续处理说明' : '处理结果' }} <span aria-hidden="true">*</span></label><PlatformRichTextEditor v-if="operation === 'complete'" v-model="resultHtml" editor-id="proposal-result" aria-label="处理结果" :disabled="saving || suspended || needsRefresh || uploadUncertain" placeholder="请说明处理内容和验证结果，可粘贴图片" @preview-open-change="resultPreview = $event"/><textarea v-else id="proposal-result" v-model="body" :aria-invalid="Boolean(error)" aria-describedby="proposal-action-error" required maxlength="4000" rows="4" /></div><div v-if="operation === 'complete'" class="prototype-field"><label for="proposal-result-files">处理结果附件</label><ExampleAttachmentField id="proposal-result-files" v-model="resultFiles" :disabled="saving || suspended || needsRefresh || uploadUncertain"/><small class="prototype-help">支持图片、视频及其他附件；附件与正文图片合计最多 20 个，单文件不超过 500 MB，正文图片不超过 40 MB。</small></div><button type="submit" class="prototype-button primary proposal-processing-buttons" :disabled="uploadUncertain || saving || (operation === 'assign' && (schoolSide || internal) && (recipientLoading || !!recipientError))">{{ saving ? '提交中…' : '提交处理' }}</button></form>
        </fieldset><p v-if="conflict" class="prototype-error" role="alert">提议状态已变化，请刷新后继续。<button type="button" class="prototype-text-button" @click="reload">刷新提议</button></p><p v-else-if="acceptanceDenied" class="prototype-error" role="alert">处理权限已变化，请刷新核对当前负责人。<button type="button" class="prototype-text-button" @click="reload">刷新提议</button></p></section>
        <section class="proposal-card proposal-records">
          <h3>处理过程</h3>
          <table aria-label="提议处理记录">
            <tbody>
              <tr v-for="receipt in item.change_deliveries" :key="receipt.version_label + receipt.created_at" class="change-delivery-row">
                <td>{{ receipt.complete ? '完整交付' : '部分交付' }}</td>
                <td>
                  <span class="proposal-record-meta">{{ time(receipt.created_at) }} · {{ deliveryStatus[receipt.state] }}</span>
                  <button v-if="receipt.version_id" type="button" class="text-button"
                          :disabled="deliveryOpening || saving || suspended || dirty"
                          @click="previewDelivery(receipt)">查看交付版本 {{ receipt.version_label }}</button>
                  <span v-else>{{ receipt.version_label }} · 已删除</span>
                  <ul v-if="receipt.items?.length" class="change-delivery-items"><li v-for="issue in receipt.items" :key="issue.id">{{ issue.title }}</li></ul>
                  <p v-else class="muted">交付 {{ receipt.item_count }} 项修改</p>
                </td>
              </tr>
              <tr v-for="record in [...item.records].reverse()" :key="record.id">
                <td>{{ record.action }}</td>
                <td><span class="proposal-record-meta">{{ time(record.created_at) }} · {{ audit(record, item.people) }}</span><ProposalRecordContent :record="record" :internal="internal" :recycled="recycled" @preview="emit('preview', $event)" @download="emit('download', $event)" @preview-open-change="recordPreview = $event"/></td>
              </tr>
              <tr v-if="!item.records.length" :class="{ 'change-delivery-fallback': item.change_deliveries?.length }"><td colspan="2">暂无处理记录</td></tr>
            </tbody>
          </table>
          <p v-if="deliveryError" class="proposal-inline-error" role="alert">{{ deliveryError }}</p>
        </section>
      </template>
    </div><div  class="proposal-detail-task-host" data-proposal-task-host /><footer class="prototype-drawer-footer"><button v-if="canDelete" type="button" class="proposal-delete-button flex items-center gap-1.5 rounded-lg border border-red-100 bg-white px-5 py-1.5 text-[13px] font-bold text-red-500 transition-all hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60" :disabled="saving" @click="deleteError = ''; deleteOpen = true"><Trash2 class="h-3.5 w-3.5" aria-hidden="true" />删除提议</button><button v-if="unavailable" type="button" class="prototype-button" @click="emit('close')">返回列表</button><button type="button" class="prototype-button" :disabled="saving" @click="emit('close')">关闭</button>
<div v-if="item && !unavailable" class="proposal-footer-actions">
  <template v-if="operation && operation !== 'resubmit' && permits(operation)"><button type="button" class="prototype-button" :disabled="saving || needsRefresh" @click="cancelForm">取消操作</button><button type="submit" form="proposal-processing-form" class="prototype-button primary" :disabled="uploadUncertain || saving || needsRefresh || (operation === 'assign' && (schoolSide || internal) && (recipientLoading || !!recipientError))">{{ saving ? '提交中…' : operation === 'assign' ? '保存负责人' : operation === 'return' ? '确认退回' : operation === 'reopen' ? '提交继续处理' : '提交处理结果' }}</button></template>
  <template v-else><button v-if="permits('assign')" type="button" class="prototype-button" :disabled="saving || needsRefresh" @click="chooseOperation('assign')">转交负责人</button><button v-if="permits('return')" type="button" class="prototype-button prototype-desktop-only" :disabled="saving || needsRefresh" @click="chooseOperation('return')">退回提议</button><button v-if="permits('resubmit')" v-show="operation !== 'resubmit'" type="button" class="prototype-button primary prototype-desktop-only" :disabled="saving || needsRefresh" @click="chooseOperation('resubmit')">修改并重新提交</button><button v-if="canAccept" type="button" class="prototype-button primary" :disabled="saving || needsRefresh" @click="act('accept')">受理提议</button><button v-if="permits('complete')" type="button" class="prototype-button primary" :disabled="saving || needsRefresh" @click="chooseOperation('complete')">提交处理结果</button><button v-if="canConfirm" type="button" class="prototype-button" :disabled="saving || needsRefresh" @click="chooseOperation('reopen')">要求继续处理</button><button v-if="canConfirm" type="button" class="prototype-button primary" :disabled="saving || needsRefresh" @click="finishConfirm = true">确认办结</button></template>
</div></footer>
  </component>
  <ProjectActionDialog :open="deleteOpen" title="删除提议" :message="'删除后将无法从正常入口查看此提议，不提供恢复入口。正文、附件和处理记录会保留。' + (dirty ? ' 当前未保存的修改也将放弃。' : '')" confirm-text="确认删除" :busy="saving" :error="deleteError" @cancel="deleteOpen = false" @confirm="deleteProposal"/>
  <PlatformImagePreviewDialog :open="Boolean(images.state.source)" :source="images.state.source" @close="images.close"/>
  <UnsavedChangesDialog :open="finishConfirm" title="确认办结" message="确认处理结果符合预期后，本次提议将办结。" cancel-text="取消" confirm-text="确认办结" @cancel="finishConfirm = false" @confirm="finishConfirm = false; act('confirm')"/>
  <UnsavedChangesDialog :open="operationConfirm" @cancel="operationConfirm = false" @confirm="discardOperation" />
  <UnsavedChangesDialog :open="refreshConfirm" @cancel="refreshConfirm = false" @confirm="discardAndReload" />
</template>

<style scoped>.proposal-content-history{display:grid;gap:12px}.proposal-content-history summary{cursor:pointer;font-weight:600}.proposal-content-history article{padding-top:12px;border-top:1px solid var(--mj-border,#e2e8f0)}</style>

<style scoped>
.change-delivery-row { display: none; }
@media (min-width: 768px) {
  .change-delivery-row { display: table-row; }
  .change-delivery-fallback { display: none; }
}
.change-delivery-items { padding-inline-start: 1.25rem; margin-block: .375rem 0; overflow-wrap: anywhere; }
.proposal-revision-comparison { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.proposal-revision-comparison > section { min-width: 0; overflow-wrap: anywhere; border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-control-radius, 8px); padding: 12px; }
.proposal-revision-comparison > section:only-child { grid-column: 1 / -1; }
.proposal-revision-comparison h5 { margin: 0 0 8px; color: var(--mj-muted, #64748b); font-size: 13px; }
</style>
