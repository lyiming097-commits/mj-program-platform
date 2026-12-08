<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, useId, watch } from "vue";
import { Paperclip, Plus, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { createProjectTask, toErrorMessage } from "@/api/dev-management";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import ProductAttachmentPicker from "./ProductAttachmentPicker.vue";
import ProductDatePicker from "./ProductDatePicker.vue";
import ProductFilterSelect from "./ProductFilterSelect.vue";
import { acceptedAttachmentFiles } from "./attachment-upload";
import { useAttachmentUploadQueue } from "./useAttachmentUploadQueue";
import { sanitizeTaskDetailHtml, sanitizeTaskProgressHtml } from "./task-detail-preview";
import { insertRichTextHtmlAtSelection } from "./rich-text-editor-selection";
import { projectTaskCreateTitleError, projectTaskCreateSortOrder } from "./project-task-create";
import { dialogDraftSnapshot } from "@/data/dialog-draft-state";
import { useDevManagementDirectories } from "@/data/useDevManagementDirectories";

const props = defineProps({
  open: Boolean,
  context: { type: Object, default: null },
  identity: { type: String, default: "" },
  editable: { type: Boolean, default: false },
  statusOptions: { type: Array, default: () => [] },
  riskOptions: { type: Array, default: () => [] },
  tasks: { type: Array, default: () => [] },
});
const emit = defineEmits(["close", "created", "busy-change"]);
const panel = ref(null);
const titleInput = ref(null);
const detailEditor = ref(null);
const progressEditor = ref(null);
const draft = reactive({});
const files = ref([]);
const saving = ref(false);
const exitOpen = ref(false);
const error = ref("");
const titleError = ref("");
const initialSnapshot = ref("");
const id = `project-task-create-${useId()}`;
const uploadQueue = useAttachmentUploadQueue();
const {
  employeeLoading, employeeError, loadEmployees,
  employeeOptionsFor, employeeSelectValue, employeeSelection,
} = useDevManagementDirectories({ purpose: "assignment" });
const ownerOptions = computed(() => employeeOptionsFor(draft.assigneeUserId, draft.owner));
const disabled = computed(() => saving.value || !props.editable);
const dirty = computed(() => props.open && (
  files.value.length > 0 || dialogDraftSnapshot(draft) !== initialSnapshot.value
));
let generation = 0;
let returnFocus = null;
let pendingLeave = null;
let disposed = false;
const previewUrls = new Set();

function releaseFiles() {
  previewUrls.forEach((url) => URL.revokeObjectURL(url));
  previewUrls.clear();
  files.value = [];
}

function chooseFiles(event) {
  if (disabled.value) return;
  const accepted = acceptedAttachmentFiles(event.target.files, (message) => { error.value = message; });
  event.target.value = "";
  files.value = [...files.value, ...accepted.map((file) => {
    // Only preview passive formats. HTML and other active files remain name/size entries.
    const previewable = /^(image\/(png|jpeg|gif|webp)|video\/|application\/pdf)/i.test(file.type);
    const url = previewable ? URL.createObjectURL(file) : "";
    if (url) previewUrls.add(url);
    return { file, url };
  })];
}

function removeFile(index) {
  if (disabled.value) return;
  const item = files.value[index];
  if (item?.url) { URL.revokeObjectURL(item.url); previewUrls.delete(item.url); }
  files.value.splice(index, 1);
}

function changeOwner(userId) {
  if (disabled.value) return;
  const employee = employeeSelection(userId);
  draft.assigneeUserId = employee.userId;
  draft.owner = employee.name;
}

function updateRichText(field, event) {
  if (disabled.value) return;
  draft[field] = event.currentTarget.innerHTML;
}

function pasteRichText(field, event) {
  if (disabled.value) return;
  event.preventDefault();
  const html = event.clipboardData?.getData("text/html") || "";
  const source = html || event.clipboardData?.getData("text/plain") || "";
  const sanitize = field === "detail" ? sanitizeTaskDetailHtml : sanitizeTaskProgressHtml;
  insertRichTextHtmlAtSelection(event.currentTarget, sanitize(source, { inputFormat: html ? "html" : "text" }));
  updateRichText(field, event);
}

function close() {
  if (saving.value) return;
  const action = pendingLeave;
  pendingLeave = null;
  exitOpen.value = false;
  generation += 1;
  releaseFiles();
  emit("close");
  if (action) { returnFocus = null; action(); }
}

function requestClose() {
  if (saving.value || exitOpen.value) return;
  if (dirty.value) exitOpen.value = true;
  else close();
}

function requestLeave(action) {
  if (!props.open) return false;
  if (saving.value || exitOpen.value) return true;
  pendingLeave = action;
  requestClose();
  return true;
}

function continueEditing() { exitOpen.value = false; pendingLeave = null; }

async function submit() {
  if (disabled.value || !props.open) return;
  titleError.value = projectTaskCreateTitleError(draft.name);
  if (titleError.value) { await nextTick(); titleInput.value?.focus(); return; }
  if (!props.statusOptions.length || !props.riskOptions.length) {
    error.value = "任务状态或风险选项尚未加载，请稍后重试";
    return;
  }
  const currentGeneration = generation;
  const identity = props.identity;
  const context = props.context;
  const pendingFiles = files.value.map((item) => item.file);
  saving.value = true;
  error.value = "";
  try {
    const task = await createProjectTask({
      ...draft,
      name: draft.name.trim(),
      detail: sanitizeTaskDetailHtml(draft.detail, { inputFormat: "html" }),
      progress: sanitizeTaskProgressHtml(draft.progress, { inputFormat: "html" }),
      projectId: context.projectId,
      stageId: context.stageId,
      sortOrder: projectTaskCreateSortOrder(props.tasks, context.stageId),
      fixed: false,
    });
    if (disposed || !props.open || currentGeneration !== generation || identity !== props.identity) return;
    // Creation has committed. Upload failures must never retry the creation request.
    uploadQueue.enqueueMany(pendingFiles, {
      entityType: "task", entityId: task.id, targetLabel: task.name,
    });
    const created = { ...task, stageIndex: context.stageIndex };
    releaseFiles();
    initialSnapshot.value = dialogDraftSnapshot(draft);
    emit("created", created);
    emit("close");
  } catch (failure) {
    if (disposed || currentGeneration !== generation || identity !== props.identity || !props.open) return;
    error.value = !failure?.status
      ? "创建结果暂时无法确认，请先核对任务列表，避免重复创建。"
      : toErrorMessage(failure, "任务创建失败，请重试");
  } finally {
    if (currentGeneration === generation) saving.value = false;
  }
}

function handleKeydown(event) {
  if (!props.open || event.defaultPrevented || exitOpen.value) return;
  if (event.key === "Escape") {
    event.preventDefault(); event.stopImmediatePropagation(); requestClose();
  } else if (event.key === "Tab") {
    // Teleported pickers manage their own keyboard navigation.
    if (event.target?.closest?.(".pd-searchable-filter-menu, .pd-date-picker-panel")) return;
    const focusable = [...(panel.value?.querySelectorAll(
      "button:not([disabled]), input:not([disabled]), a[href], [contenteditable='true'], [tabindex='0']",
    ) || [])].filter((element) => element.getClientRects().length);
    const first = focusable[0];
    const last = focusable.at(-1);
    if (event.shiftKey && (document.activeElement === first || !panel.value?.contains(document.activeElement))) {
      event.preventDefault(); last?.focus();
    } else if (!event.shiftKey && (document.activeElement === last || !panel.value?.contains(document.activeElement))) {
      event.preventDefault(); first?.focus();
    }
  }
}

function beforeUnload(event) {
  if (props.open && (dirty.value || saving.value)) { event.preventDefault(); event.returnValue = ""; }
}

function restoreFocus() {
  if (!props.open && returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
  returnFocus = null;
}

watch(saving, (value) => emit("busy-change", value), { flush: "sync" });
watch(() => props.open, async (open) => {
  const currentGeneration = ++generation;
  if (!open) { exitOpen.value = false; pendingLeave = null; releaseFiles(); return; }
  returnFocus = document.activeElement;
  pendingLeave = null;
  error.value = "";
  titleError.value = "";
  saving.value = false;
  Object.assign(draft, props.context.initialDraft);
  initialSnapshot.value = dialogDraftSnapshot(draft);
  await nextTick();
  if (!props.open || generation !== currentGeneration) return;
  detailEditor.value.innerHTML = "";
  progressEditor.value.innerHTML = "";
  titleInput.value?.focus({ preventScroll: true });
  // This hydrates options only, never the user's draft.
  void loadEmployees().catch(() => {});
});
watch(() => props.identity, () => {
  generation += 1;
  saving.value = false;
  releaseFiles();
  if (props.open) emit("close");
}, { flush: "sync" });
window.addEventListener("keydown", handleKeydown);
window.addEventListener("beforeunload", beforeUnload);
onBeforeUnmount(() => {
  disposed = true; generation += 1; releaseFiles();
  window.removeEventListener("keydown", handleKeydown);
  window.removeEventListener("beforeunload", beforeUnload);
});
defineExpose({ hasPendingChanges: () => Boolean(props.open && (dirty.value || saving.value)), requestLeave });
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-leave="restoreFocus">
      <div v-if="open" v-backdrop-dismiss="requestClose" class="task-create-layer">
        <section ref="panel" class="task-create-modal" role="dialog" aria-modal="true" :aria-labelledby="`${id}-title`" :aria-busy="saving" :inert="exitOpen" data-dev-management-layer-panel>
          <header class="task-create-head"><div><h2 :id="`${id}-title`">补充任务</h2><p>{{ context.projectName }} · {{ context.stageName }}</p></div><button type="button" class="task-create-icon" aria-label="关闭补充任务" :disabled="saving" @click="requestClose"><X :size="18" /></button></header>
          <div class="task-create-body">
            <section class="task-create-section" aria-label="任务信息">
              <label class="task-create-field"><span>任务标题 <em>*</em></span><input ref="titleInput" v-model="draft.name" type="text" maxlength="255" :disabled="disabled" :aria-invalid="Boolean(titleError)" :aria-describedby="titleError ? `${id}-title-error` : undefined" @input="titleError = ''" /></label>
              <p v-if="titleError" :id="`${id}-title-error`" class="task-create-error-text" role="alert">{{ titleError }}</p>
              <div class="task-create-field"><span :id="`${id}-detail-label`">任务详情</span><div ref="detailEditor" class="task-create-editor" role="textbox" :aria-labelledby="`${id}-detail-label`" aria-multiline="true" :contenteditable="!disabled" :aria-readonly="disabled" @input="updateRichText('detail', $event)" @paste="pasteRichText('detail', $event)" /><small>支持粘贴图文内容</small></div>
              <div class="task-create-field"><span :id="`${id}-progress-label`">进展情况</span><div ref="progressEditor" class="task-create-editor task-create-editor--short" role="textbox" :aria-labelledby="`${id}-progress-label`" aria-multiline="true" :contenteditable="!disabled" :aria-readonly="disabled" @input="updateRichText('progress', $event)" @paste="pasteRichText('progress', $event)" @drop.prevent /></div>
            </section>
            <section class="task-create-section task-create-grid" aria-label="执行安排">
              <div class="task-create-field"><span>负责人</span><ProductFilterSelect :model-value="employeeSelectValue(draft.assigneeUserId, draft.owner)" :options="ownerOptions" :disabled="disabled" :loading="employeeLoading" :error="employeeError" clear-value="" placeholder="未指定" search-placeholder="搜索姓名、工号或部门" aria-label="选择新任务负责人" control-height="35px" teleport-menu @change="changeOwner" @retry="loadEmployees({ force: true }).catch(() => {})" /></div>
              <div class="task-create-field"><span>截止日期</span><ProductDatePicker v-model="draft.due" :disabled="disabled" aria-label="选择新任务截止日期" control-height="35px" /></div>
              <div class="task-create-field"><span>状态</span><ProductFilterSelect v-model="draft.status" :options="statusOptions" :disabled="disabled || !statusOptions.length" :searchable="false" :clearable="false" aria-label="选择新任务状态" control-height="35px" teleport-menu /></div>
              <div class="task-create-field"><span>风险</span><ProductFilterSelect v-model="draft.risk" :options="riskOptions" :disabled="disabled || !riskOptions.length" :searchable="false" :clearable="false" aria-label="选择新任务风险" control-height="35px" teleport-menu /></div>
              <small class="task-create-wide">完成日期由系统在任务完成时自动记录。</small>
            </section>
            <section class="task-create-section" aria-label="任务附件">
              <div class="task-create-attachment-head"><strong><Paperclip :size="15" />附件</strong><ProductAttachmentPicker multiple accept="image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.zip" :disabled="disabled" @change="chooseFiles" /></div>
              <small>创建任务后自动上传，单个文件不超过 500MB。</small>
              <ul v-if="files.length" class="task-create-files"><li v-for="(item, index) in files" :key="index"><div><a v-if="item.url" :href="item.url" target="_blank" rel="noopener noreferrer">{{ item.file.name }}</a><span v-else>{{ item.file.name }}</span><small>{{ (item.file.size / 1024 / 1024).toFixed(2) }} MB · 待上传</small></div><button type="button" class="task-create-icon" :aria-label="`移除待上传附件：${item.file.name}`" :disabled="disabled" @click="removeFile(index)"><X :size="15" /></button></li></ul><span v-else class="task-create-empty">尚未选择附件</span>
            </section>
          </div>
          <div v-if="error || !editable" class="task-create-error" role="alert">{{ error || '当前项目不可编辑，无法创建任务。' }}</div>
          <footer class="task-create-foot"><button type="button" class="task-create-button" :disabled="saving" @click="requestClose">取消</button><button type="button" class="task-create-button task-create-button--primary" :disabled="disabled" :aria-busy="saving" data-ai-action="project.task.create.submit" @click="submit"><Plus :size="15" />{{ saving ? "正在创建..." : "创建任务" }}</button></footer>
        </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>
  <UnsavedChangesDialog :open="exitOpen" appearance="dev-management" message="当前任务尚未创建，放弃后填写内容及待上传附件将不保留。" :restore-focus="open" @cancel="continueEditing" @confirm="close" />
</template>

<style scoped>
.task-create-layer { --task-create-border: #dbe5ef; --task-create-text: #334155; --task-create-muted: #64748b; --task-create-primary: #2563eb; position: fixed; z-index: 1100; inset: 0; display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 28%); padding: 24px 16px; }
.task-create-modal { display: flex; width: min(680px, calc(var(--platform-layout-width, 100vw) - 32px)); max-height: calc(100dvh - 48px); min-height: 0; flex-direction: column; overflow: hidden; border: 1px solid var(--task-create-border); border-radius: 8px; background: white; color: var(--task-create-text); box-shadow: 0 22px 60px rgb(15 23 42 / 22%); }
.task-create-head, .task-create-foot { display: flex; flex-shrink: 0; align-items: center; justify-content: space-between; gap: 12px; padding: 16px 20px; }
.task-create-head { border-bottom: 1px solid var(--task-create-border); }
.task-create-head h2 { margin: 0; font-size: 18px; }
.task-create-head p { margin: 5px 0 0; color: var(--task-create-muted); font-size: 12px; overflow-wrap: anywhere; }
.task-create-body { display: flex; flex: 1; min-height: 0; flex-direction: column; gap: 12px; overflow-y: auto; overscroll-behavior: contain; padding: 16px; background: #f4f7fa; }
.task-create-section { display: grid; gap: 12px; padding: 14px; border: 1px solid var(--task-create-border); border-radius: 8px; background: white; }
.task-create-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.task-create-field { display: flex; flex-direction: column; gap: 6px; min-width: 0; font-size: 12px; }
.task-create-field > span { font-weight: 600; }
.task-create-field em { color: #dc2626; font-style: normal; }
.task-create-field input, .task-create-editor { width: 100%; box-sizing: border-box; border: 1px solid var(--task-create-border); border-radius: 6px; padding: 8px 10px; color: var(--task-create-text); font: inherit; font-size: 13px; }
.task-create-editor { min-height: 100px; overflow-wrap: anywhere; line-height: 1.6; }
.task-create-editor--short { min-height: 70px; }
.task-create-editor :deep(img), .task-create-editor :deep(video) { max-width: 100%; height: auto; }
.task-create-editor :deep(p) { margin: 0 0 6px; }
.task-create-field input:focus, .task-create-editor:focus { border-color: var(--task-create-primary); outline: 2px solid rgb(37 99 235 / 12%); }
.task-create-field input:disabled, .task-create-editor[contenteditable='false'] { background: #f1f5f9; }
.task-create-wide { grid-column: 1 / -1; }
.task-create-section small, .task-create-empty { color: var(--task-create-muted); font-size: 12px; }
.task-create-attachment-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.task-create-attachment-head strong { display: inline-flex; align-items: center; gap: 5px; font-size: 13px; }
.task-create-files { margin: 0; padding: 0; list-style: none; }
.task-create-files li { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 8px 0; border-bottom: 1px solid var(--task-create-border); font-size: 13px; }
.task-create-files li > div { display: grid; gap: 4px; min-width: 0; overflow-wrap: anywhere; }
.task-create-files a { color: var(--task-create-primary); }
.task-create-icon { display: inline-flex; flex-shrink: 0; width: 32px; height: 32px; align-items: center; justify-content: center; border: 0; border-radius: 6px; background: transparent; color: var(--task-create-muted); cursor: pointer; }
.task-create-icon:hover:not(:disabled) { background: #f1f5f9; }
.task-create-foot { justify-content: flex-end; border-top: 1px solid var(--task-create-border); }
.task-create-button { display: inline-flex; min-height: 35px; align-items: center; justify-content: center; gap: 6px; padding: 0 12px; border: 1px solid var(--task-create-border); border-radius: 6px; background: white; color: var(--task-create-text); font-size: 13px; cursor: pointer; }
.task-create-button--primary { border-color: var(--task-create-primary); background: var(--task-create-primary); color: white; }
button:disabled { cursor: not-allowed; opacity: .55; }
.task-create-error { flex-shrink: 0; padding: 10px 20px; border-top: 1px solid #fecaca; background: #fff7f7; color: #b42318; font-size: 13px; }
.task-create-error-text { margin: 0; color: #b42318; font-size: 12px; }
</style>
