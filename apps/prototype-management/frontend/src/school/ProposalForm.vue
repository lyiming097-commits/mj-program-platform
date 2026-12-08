<script setup>
import { noProposalRecipient } from '../ui/api-errors.js';
import ProposalComposer from '@/components/ProposalComposer.vue';
import { plainDetailHtml, proposalTitle, proposalFileError } from '@/ui/proposal-composer.js';
import PreviewEmbeddedPanel from '@/components/PreviewEmbeddedPanel.vue';

import { attachmentTasks, attachmentRecordHref } from "@/ui/attachment-tasks.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { PlatformDetailDrawer, PlatformImagePreviewDialog } from '@platform-ui';
import { X } from '@lucide/vue';



import { schoolApi as schoolService, internalApi } from './api';
const props = defineProps({ embedded: Boolean, initialProject: String, initialVersion: String, initialFiles: Array, projectType: { type: String, default: 'school' }, suspended: Boolean, abovePreview: Boolean });
const internal = computed(() => true);
const schoolApi = internal.value ? internalApi : schoolService;
const projectContext = ref(null);
const emit = defineEmits(['close', 'saved', 'dirty-change', 'busy-change', 'overlay-change']);
const draft = reactive({ project_id: props.initialProject || '', version_id: props.initialVersion || '', title: '', detail_html: '', expected_date: '' });
const files = ref([...(props.initialFiles || [])]), versions = ref([]), ready = ref(false), loading = ref(false), busy = ref(false), error = ref(''), fields = ref({}), snapshot = ref('');
const speechBusy = ref(false),
  composer = ref(null);




const recipientReady = ref(false);
const selectedVersion = computed(() => versions.value.find(version => version.id === draft.version_id));
const contextError = computed(() => {
  if (!ready.value || loading.value) return '';
  if (!props.initialProject || draft.project_id !== props.initialProject) return '缺少有效的所属项目，请返回项目列表新增提议。';
  const project = projectContext.value;
  if (!project) return '项目及版本加载失败，请重试。';
  if (project.id !== props.initialProject) return '项目不存在或当前无权访问，请返回项目列表核对。';
  if (project.deleted_at || project.can_create_proposal !== true) return '当前项目不可新增提议，请返回项目列表核对项目状态和权限。';
  if (!selectedVersion.value) return versions.value.length ? '关联版本不存在、已删除或尚未发布，请返回原入口核对。' : '当前项目没有可用的已发布版本，暂不能新增提议。';
  return '';
});
const composerError = computed(() => error.value || contextError.value || Object.values(fields.value).filter(Boolean).flat().join(' '));
function clearContent() {
  draft.detail_html = ''; draft.title = ''; files.value = []; draft.expected_date = '';
  fields.value = {}; uploadUncertain.value = false;
  draft.project_id = props.initialProject || ''; draft.version_id = props.initialVersion || '';
  snapshot.value = serialized([]); composer.value?.reset();
}
async function reset() { clearContent(); await initialize(); }

let disposed = false;
const preview = ref(''); let imageTrigger = null, sequence = 0, initialization = 0;
const serialized = (fileList = files.value) => JSON.stringify({ ...({
  detail_html: draft.detail_html
}), files: fileList.map(file => [file.name, file.size, file.lastModified]) });
snapshot.value = serialized([]);
const dirty = computed(() => snapshot.value ? serialized() !== snapshot.value : !!props.initialFiles?.length);
watch(dirty, value => emit('dirty-change', value), { flush: 'sync', immediate: true });
watch(() => busy.value || speechBusy.value, value => emit('busy-change', value), { flush: 'sync' });
async function getVersions(id) {
  const current = ++sequence; projectContext.value = null; recipientReady.value = false; versions.value = []; loading.value = true;
  try {
    if (id) {
      const data = await schoolApi.get(`projects/${id}/`);
      if (disposed || current !== sequence) return;
      projectContext.value = data;
      versions.value = data.versions.filter(version => version.status === 'published' && !version.deleted_at).sort((a, b) => b.number - a.number);
      // Bind the project default once; retrying never changes an existing version.
      if (!draft.version_id) draft.version_id = versions.value[0]?.id || '';
      const recipients = data.proposal_recipients || [];
      recipientReady.value = recipients.length > 0;
    }
  } catch (reason) { if (!disposed && current === sequence) { error.value = reason.message; throw reason; } }
  finally { if (!disposed && current === sequence) loading.value = false; }
}
async function initialize() {
  const current = ++initialization;
  error.value = ''; ready.value = false;
  try {
    {
  if (!props.initialProject) return;
}
    await getVersions(draft.project_id);
    if (disposed || current !== initialization) return;

  } catch (reason) { if (!disposed && current === initialization) error.value = reason.message; }
  finally { if (!disposed && current === initialization) { if (!snapshot.value) snapshot.value = serialized(props.initialFiles?.length ? [] : files.value); ready.value = true; } }
}
onMounted(initialize);

async function retryContext() {
  if (busy.value || speechBusy.value || props.suspended || loading.value) return;
  return initialize();

}
function discard() { snapshot.value = serialized(); }
defineExpose({ dismissPopup: () => composer.value?.dismissPopup(), discard, reset, clearContent, appendFiles: files=>composer.value?.addFiles(files), focus:()=>composer.value?.focus() });
async function focusInvalid() {
  await nextTick();
  composer.value?.focus();
}
function openEditorImage(event) {
  const image = event.target.closest?.('[contenteditable] img');
  if (!image || event.type === 'keydown' && !['Enter', ' '].includes(event.key)) return;
  event.preventDefault(); event.stopPropagation();
  if (busy.value || props.suspended) return;
  imageTrigger = image; preview.value = image.getAttribute('src') || '';
}
watch(() => Boolean(preview.value), value => emit('overlay-change', value), { flush: 'sync' });
function closeImage() { preview.value = ''; nextTick(() => imageTrigger?.isConnected && imageTrigger.focus()); }
let submittedProjectId = '';
const uploadOwner = {}, uploadUncertain = ref(false);
const proposalTaskContext = { owner: uploadOwner, name: '提议附件', get verifyHref() { return attachmentRecordHref(submittedProjectId, 'proposals'); }, retry: () => save(), verify: async () => {
  const data = await schoolApi.list('proposals/', { project: submittedProjectId });
  error.value = `当前项目共有 ${data.count} 条提议，请返回提议列表核对是否已提交，确认后再新增。`;
} };
async function save() {
  if (uploadUncertain.value) return;
  if (busy.value || speechBusy.value || props.suspended || !ready.value || loading.value || preview.value) return;
  if (!recipientReady.value) { error.value = noProposalRecipient; await focusInvalid(); return; }
  fields.value = {}; error.value = '';
  {
  if (contextError.value) fields.value.project_id = contextError.value;
}
  const content = document.createElement('div'); content.innerHTML = draft.detail_html;
  const hasContent = draft.detail_html.trim().length > 0;
  if (!hasContent && !files.value.length) fields.value.detail_html = '请输入内容或添加至少一个附件。';
  const fileError=proposalFileError(draft.detail_html,files.value,true);if(fileError)fields.value.files=fileError;
  if (Object.keys(fields.value).length) { await focusInvalid(); return; }
  busy.value = true;
  try {
    submittedProjectId = draft.project_id;
    const data = await schoolApi.createProposal({ ...draft, title: draft.title.trim(), expected_date: draft.expected_date || null, ...({
  title: proposalTitle(draft.detail_html, files.value, true),
  detail_html: plainDetailHtml(draft.detail_html),
  expected_date: null
}) }, files.value, { taskContext: proposalTaskContext });
    if (disposed) return;
    discard(); busy.value = false; emit('saved', data.id, draft.project_id, draft.version_id, `${data.project_name || '所选项目'} · ${data.version_label || '所选版本'}`);
  } catch (reason) { if (disposed) return; error.value = reason.message; uploadUncertain.value = !!reason.uploadUncertain; fields.value = reason.data?.fields || {}; await focusInvalid(); }
  finally { busy.value = false; }
}
function close() { if (!busy.value && !speechBusy.value && !props.suspended && !preview.value) emit('close'); }
onBeforeUnmount(() => { disposed = true; attachmentTasks.releaseOwner(uploadOwner); sequence++; initialization++; emit('dirty-change', false); emit('busy-change', false); });
</script>
<template>
  <component :is="embedded ? 'div' : embedded ? PreviewEmbeddedPanel : PlatformDetailDrawer" :class="embedded ? 'preview-composer-form' : undefined" open :suspended="suspended || Boolean(preview)" :close-on-backdrop="!busy && !speechBusy" :close-on-escape="!busy && !speechBusy" labelled-by="school-proposal-form-title" @close="close">
    <header v-if="!(embedded)" :data-preview-proposal="abovePreview ? '' : undefined" class="prototype-drawer-header"><div class="prototype-drawer-title"><div><h2 id="school-proposal-form-title">新增提议</h2><p class="prototype-help">提交后由项目负责人受理，原提交人确认办结</p></div></div><button type="button" class="prototype-icon-button" aria-label="关闭新增提议" :disabled="busy || speechBusy" @click="close"><X :size="18"/></button></header>
    <div :class="embedded ? undefined : 'school-drawer-body'">
      <p v-if="!ready || loading" role="status">正在加载项目及版本…</p>
      <p v-if="error && false" class="prototype-error" role="alert">{{ error }} <button type="button" class="prototype-text-button" :disabled="busy || loading" @click="retryContext">重新加载项目及版本</button></p>
      <form id="school-proposal-form" novalidate @submit.prevent="save"><ProposalComposer  ref="composer" v-model="draft.detail_html" v-model:files="files" :project-id="internal ? draft.project_id : undefined" :disabled="busy || suspended || !ready" :sending="busy" :send-disabled="uploadUncertain || speechBusy || loading || !ready || !!contextError" :invalid="Boolean(fields.detail_html)" :error="composerError" @submit="save" @busy-change="speechBusy=$event" @overlay-change="emit('overlay-change',$event)"><template #context><slot name="context"/></template><template #after-plus="actions"><slot name="after-plus" v-bind="actions"/></template><template #actions="actions"><slot name="actions" v-bind="actions"/></template><template #status><slot name="status"/></template></ProposalComposer><p v-if="contextError || error" class="prototype-error"><button v-if="initialProject" type="button" class="prototype-text-button" :disabled="busy || speechBusy || loading" @click="retryContext">重新加载项目及版本</button><span v-else>请关闭此窗口，从项目列表新增提议。</span></p><p v-if="uploadUncertain" role="alert" class="field-error">保存结果待核对，请勿重复提交。<a :href="proposalTaskContext.verifyHref" target="_blank" rel="noopener">在新页面核对提议记录</a></p></form>
      <p v-if="busy" role="status">正在上传并提交提议，请稍候…</p>
    </div>

  </component>
  <PlatformImagePreviewDialog :open="Boolean(preview)" :source="preview" @close="closeImage"/>
</template>

<style scoped>
.prototype-field :deep(.prototype-field-error) { color: var(--mj-danger); font-size: var(--mj-caption-size); margin-top: 4px; }
</style>

<style>
  .platform-detail-drawer-root:has([data-preview-proposal]) { z-index: var(--mj-layer-dialog-menu, 180); }
</style>

<style>
.composer-fieldset{border:0;padding:0;margin:0;min-width:0}.preview-composer-form{padding:10px 12px;min-width:0}.preview-composer-form form{margin:0}
</style>
