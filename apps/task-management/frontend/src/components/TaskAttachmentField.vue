<script setup>
import { computed, ref, watch } from "vue";
import { Download, LoaderCircle, Paperclip, Trash2, Upload, X } from "@lucide/vue";

const MAX_FILE_SIZE = 20 * 1024 * 1024;
const MAX_FILE_COUNT = 20;
const ALLOWED_EXTENSIONS = new Set([
  ".csv",
  ".doc",
  ".docx",
  ".gif",
  ".heic",
  ".heif",
  ".jpeg",
  ".jpg",
  ".mov",
  ".mp4",
  ".pdf",
  ".png",
  ".ppt",
  ".pptx",
  ".txt",
  ".webm",
  ".webp",
  ".xls",
  ".xlsx",
  ".zip",
]);
const FILE_ACCEPT = [...ALLOWED_EXTENSIONS].join(",");

const props = defineProps({
  inputId: { type: String, default: "task-attachment-input" },
  existingAttachments: { type: Array, default: () => [] },
  pendingFiles: { type: Array, default: () => [] },
  removedAttachmentIds: { type: Array, default: () => [] },
  editing: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  uploading: { type: Boolean, default: false },
  error: { type: String, default: "" },
});

const emit = defineEmits([
  "update:pendingFiles",
  "update:removedAttachmentIds",
  "invalid",
  "dismiss-error",
]);

const inputRef = ref(null);
const dragActive = ref(false);
let dragDepth = 0;

function normalizedId(value) {
  return String(value ?? "").trim();
}

const existingAttachmentValues = computed(() => (
  Array.isArray(props.existingAttachments) ? props.existingAttachments : []
));
const pendingFileValues = computed(() => (
  Array.isArray(props.pendingFiles) ? props.pendingFiles : []
));
const removedAttachmentIdValues = computed(() => (
  Array.isArray(props.removedAttachmentIds) ? props.removedAttachmentIds : []
));
const removedIdSet = computed(() => new Set(
  removedAttachmentIdValues.value.map(normalizedId).filter(Boolean),
));

const visibleExistingAttachments = computed(() => {
  if (!props.editing) return existingAttachmentValues.value;
  return existingAttachmentValues.value.filter((attachment) => (
    !removedIdSet.value.has(normalizedId(attachment?.id))
  ));
});

const visiblePendingFiles = computed(() => (props.editing ? pendingFileValues.value : []));
const visibleFileCount = computed(() => (
  visibleExistingAttachments.value.length + visiblePendingFiles.value.length
));
const interactionDisabled = computed(() => props.disabled || props.uploading);
const inputDisabled = computed(() => (
  !props.editing || interactionDisabled.value || visibleFileCount.value >= MAX_FILE_COUNT
));
const labelId = computed(() => `${props.inputId}-label`);
const hintId = computed(() => `${props.inputId}-hint`);
const errorId = computed(() => `${props.inputId}-error`);
const uploadStatusId = computed(() => `${props.inputId}-upload-status`);
const describedBy = computed(() => [
  hintId.value,
  props.uploading ? uploadStatusId.value : "",
  props.error ? errorId.value : "",
].filter(Boolean).join(" "));
const pickerTitle = computed(() => {
  if (props.uploading) return "正在上传...";
  if (visibleFileCount.value >= MAX_FILE_COUNT) return "已达附件上限";
  if (visibleFileCount.value) return "继续添加附件";
  return "选择或拖拽附件";
});

watch([() => props.editing, interactionDisabled], () => {
  dragDepth = 0;
  dragActive.value = false;
});

function fileName(value) {
  return String(value?.name ?? value?.originalName ?? value?.original_name ?? "").trim();
}

function fileKey(file) {
  return [
    fileName(file).toLowerCase(),
    Number(file?.size || 0),
    Number(file?.lastModified || 0),
  ].join(":");
}

function existingKey(attachment, index) {
  return `existing:${normalizedId(attachment?.id) || `${fileName(attachment)}:${Number(attachment?.size || 0)}:${index}`}`;
}

function extensionOf(file) {
  const name = fileName(file).toLowerCase();
  const dotIndex = name.lastIndexOf(".");
  return dotIndex > 0 ? name.slice(dotIndex) : "";
}

function formatFileSize(value) {
  const bytes = Number(value || 0);
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function attachmentUrl(attachment) {
  return String(attachment?.downloadUrl ?? attachment?.download_url
    ?? attachment?.contentUrl ?? attachment?.content_url ?? "").trim();
}

function summarizeProblems(problems) {
  const unique = [...new Set(problems.filter(Boolean))];
  if (unique.length <= 3) return unique.join("；");
  return `${unique.slice(0, 3).join("；")}；另有 ${unique.length - 3} 个文件未加入`;
}

function mergeFiles(value) {
  if (inputDisabled.value) return;
  const incoming = Array.from(value || []);
  if (!incoming.length) return;

  const nextFiles = [...pendingFileValues.value];
  const knownFiles = new Set(nextFiles.map(fileKey));
  const problems = [];
  let count = visibleExistingAttachments.value.length + nextFiles.length;

  for (const file of incoming) {
    const name = fileName(file) || "未命名文件";
    const size = Number(file?.size || 0);
    if (name.length > 255) {
      problems.push(`“${name.slice(0, 30)}...”的文件名不能超过 255 个字符`);
      continue;
    }
    if (!ALLOWED_EXTENSIONS.has(extensionOf(file))) {
      problems.push(`“${name}”的格式不支持`);
      continue;
    }
    if (!Number.isFinite(size) || size <= 0) {
      problems.push(`“${name}”不能为空文件`);
      continue;
    }
    if (size > MAX_FILE_SIZE) {
      problems.push(`“${name}”超过 20MB`);
      continue;
    }
    const key = fileKey(file);
    if (knownFiles.has(key)) {
      problems.push(`“${name}”已在待上传列表中`);
      continue;
    }
    if (count >= MAX_FILE_COUNT) {
      problems.push(`附件总数不能超过 ${MAX_FILE_COUNT} 个`);
      continue;
    }
    knownFiles.add(key);
    nextFiles.push(file);
    count += 1;
  }

  if (nextFiles.length !== pendingFileValues.value.length) {
    emit("update:pendingFiles", nextFiles);
  }
  if (problems.length) emit("invalid", summarizeProblems(problems));
}

function handleInput(event) {
  mergeFiles(event.currentTarget?.files);
  event.currentTarget.value = "";
}

function selectFiles() {
  if (inputDisabled.value) {
    if (props.editing && !interactionDisabled.value && visibleFileCount.value >= MAX_FILE_COUNT) {
      emit("invalid", `附件总数不能超过 ${MAX_FILE_COUNT} 个`);
    }
    return;
  }
  inputRef.value?.click?.();
}

function handlePickerKeydown(event) {
  if (!["Enter", " "].includes(event.key)) return;
  event.preventDefault();
  selectFiles();
}

function enterDrag(event) {
  event.preventDefault();
  if (inputDisabled.value) return;
  dragDepth += 1;
  dragActive.value = true;
}

function leaveDrag(event) {
  event.preventDefault();
  if (inputDisabled.value) return;
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) dragActive.value = false;
}

function dropFiles(event) {
  event.preventDefault();
  dragDepth = 0;
  dragActive.value = false;
  if (inputDisabled.value) {
    if (props.editing && !interactionDisabled.value && visibleFileCount.value >= MAX_FILE_COUNT) {
      emit("invalid", `附件总数不能超过 ${MAX_FILE_COUNT} 个`);
    }
    return;
  }
  mergeFiles(event.dataTransfer?.files);
}

function removePending(file) {
  if (interactionDisabled.value) return;
  const key = fileKey(file);
  emit("update:pendingFiles", pendingFileValues.value.filter((candidate) => fileKey(candidate) !== key));
}

function removeExisting(attachment) {
  if (interactionDisabled.value || attachment?.canDelete === false) return;
  const attachmentId = normalizedId(attachment?.id);
  if (!attachmentId) {
    emit("invalid", "该附件缺少有效标识，暂时无法删除");
    return;
  }
  emit("update:removedAttachmentIds", [
    ...new Set([...removedAttachmentIdValues.value.map(normalizedId).filter(Boolean), attachmentId]),
  ]);
}
</script>

<template>
  <section
    class="task-attachment-field"
    :aria-labelledby="labelId"
    :aria-busy="uploading ? 'true' : undefined"
  >
    <div class="task-attachment-heading">
      <div class="task-attachment-label">
        <Paperclip class="task-attachment-heading-icon" aria-hidden="true" />
        <span :id="labelId">附件</span>
        <span v-if="editing" class="task-attachment-optional">可选</span>
      </div>
      <span class="task-attachment-type">{{ editing ? "附件类型：文件" : `${visibleFileCount} 个` }}</span>
    </div>

    <div
      v-if="editing"
      class="task-attachment-dropzone"
      :class="{
        'is-active': dragActive,
        'is-disabled': inputDisabled,
      }"
      role="button"
      tabindex="0"
      :aria-disabled="inputDisabled ? 'true' : 'false'"
      :aria-describedby="describedBy"
      :aria-invalid="error ? 'true' : undefined"
      @click="selectFiles"
      @keydown="handlePickerKeydown"
      @dragenter="enterDrag"
      @dragover.prevent
      @dragleave="leaveDrag"
      @drop="dropFiles"
    >
      <input
        :id="inputId"
        ref="inputRef"
        type="file"
        class="task-attachment-input"
        name="taskAttachments"
        multiple
        tabindex="-1"
        :accept="FILE_ACCEPT"
        :disabled="inputDisabled"
        @change="handleInput"
      />
      <LoaderCircle v-if="uploading" class="task-attachment-upload-icon is-spinning" aria-hidden="true" />
      <Upload v-else class="task-attachment-upload-icon" aria-hidden="true" />
      <span class="task-attachment-drop-title">{{ pickerTitle }}</span>
      <span :id="hintId" class="task-attachment-drop-hint">
        拖拽到这里，或点击选择文件（常用办公、图片、ZIP、文本，单个最大 20MB，最多 20 个）
      </span>
    </div>

    <TransitionGroup
      v-if="visibleExistingAttachments.length || visiblePendingFiles.length"
      name="task-attachment-list"
      tag="ul"
      class="task-attachment-list"
      aria-label="任务附件"
    >
      <li
        v-for="(attachment, index) in visibleExistingAttachments"
        :key="existingKey(attachment, index)"
        class="task-attachment-row"
      >
        <Paperclip class="task-attachment-file-icon" aria-hidden="true" />
        <a
          v-if="attachmentUrl(attachment)"
          class="task-attachment-file-name"
          :href="attachmentUrl(attachment)"
          :download="fileName(attachment) || 'attachment'"
          :title="`下载附件：${fileName(attachment) || '未命名附件'}`"
        >
          {{ fileName(attachment) || "未命名附件" }}
        </a>
        <span v-else class="task-attachment-file-name" :title="fileName(attachment)">
          {{ fileName(attachment) || "未命名附件" }}
        </span>
        <span class="task-attachment-file-state">
          已上传{{ formatFileSize(attachment.size) ? ` · ${formatFileSize(attachment.size)}` : "" }}
        </span>
        <a
          v-if="attachmentUrl(attachment)"
          class="task-attachment-icon-action"
          :href="attachmentUrl(attachment)"
          :download="fileName(attachment) || 'attachment'"
          :aria-label="`下载附件：${fileName(attachment) || '未命名附件'}`"
          :title="`下载附件：${fileName(attachment) || '未命名附件'}`"
        >
          <Download aria-hidden="true" />
        </a>
        <span v-else class="task-attachment-unavailable">暂不可下载</span>
        <button
          v-if="editing"
          type="button"
          class="task-attachment-icon-action is-danger"
          :disabled="interactionDisabled || attachment.canDelete === false"
          :aria-label="`删除附件：${fileName(attachment) || '未命名附件'}`"
          :title="attachment.canDelete === false ? '没有删除该附件的权限' : `删除附件：${fileName(attachment) || '未命名附件'}`"
          @click="removeExisting(attachment)"
        >
          <Trash2 aria-hidden="true" />
        </button>
      </li>

      <li
        v-for="file in visiblePendingFiles"
        :key="`pending:${fileKey(file)}`"
        class="task-attachment-row is-pending"
      >
        <Paperclip class="task-attachment-file-icon" aria-hidden="true" />
        <span class="task-attachment-file-name" :title="fileName(file)">{{ fileName(file) || "未命名附件" }}</span>
        <span class="task-attachment-file-state">
          待上传{{ formatFileSize(file.size) ? ` · ${formatFileSize(file.size)}` : "" }}
        </span>
        <button
          type="button"
          class="task-attachment-icon-action is-danger"
          :disabled="interactionDisabled"
          :aria-label="`移除待上传附件：${fileName(file) || '未命名附件'}`"
          :title="`移除待上传附件：${fileName(file) || '未命名附件'}`"
          @click="removePending(file)"
        >
          <X aria-hidden="true" />
        </button>
      </li>
    </TransitionGroup>

    <p v-else-if="!editing" class="task-attachment-empty">暂无附件</p>

    <p
      v-if="uploading"
      :id="uploadStatusId"
      class="task-attachment-upload-status"
      role="status"
      aria-live="polite"
    >
      正在上传附件，请稍候...
    </p>

    <div v-if="error" class="task-attachment-error-row">
      <p :id="errorId" class="task-attachment-error" role="alert">{{ error }}</p>
      <button
        type="button"
        class="task-attachment-error-dismiss"
        :disabled="interactionDisabled"
        aria-label="清除附件错误"
        title="清除附件错误"
        @click="emit('dismiss-error')"
      >
        <X aria-hidden="true" />
      </button>
    </div>
  </section>
</template>

<style scoped>
.task-attachment-field {
  min-width: 0;
  --task-attachment-active-border: #bfdbfe;
  --task-attachment-active-surface: #f8fbff;
  --task-attachment-strong-text: #334155;
  --task-attachment-subtle-text: #94a3b8;
  --task-attachment-disabled-text: #cbd5e1;
}

.task-attachment-heading {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.task-attachment-label {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 7px;
  color: #1e293b;
  font-size: 14px;
  font-weight: 650;
}

.task-attachment-heading-icon,
.task-attachment-upload-icon {
  width: 16px;
  height: 16px;
  flex: 0 0 auto;
}

.task-attachment-heading-icon {
  color: var(--task-attachment-subtle-text);
}

.task-attachment-optional,
.task-attachment-type,
.task-attachment-drop-hint {
  color: var(--task-attachment-subtle-text);
  font-size: 11px;
  font-weight: 400;
}

.task-attachment-type {
  flex: 0 0 auto;
}

.task-attachment-dropzone {
  display: flex;
  position: relative;
  min-width: 0;
  min-height: 64px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: 1px dashed var(--task-attachment-active-border);
  border-radius: 6px;
  background: var(--task-attachment-active-surface);
  color: var(--task-body, #475569);
  cursor: pointer;
  outline: none;
  padding: 10px 12px;
  transition: border-color 160ms ease, background-color 160ms ease, box-shadow 160ms ease;
}

.task-attachment-dropzone:hover,
.task-attachment-dropzone:focus-visible,
.task-attachment-dropzone.is-active {
  border-color: var(--task-primary, #2563eb);
  background: var(--task-primary-soft, #eff6ff);
  box-shadow: 0 0 0 3px rgb(37 99 235 / 10%);
}

.task-attachment-dropzone.is-disabled {
  border-color: var(--task-border, #e2e8f0);
  background: var(--task-surface-soft, #f8fafc);
  box-shadow: none;
  cursor: not-allowed;
  opacity: 0.6;
}

.task-attachment-input {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  overflow: hidden;
  border: 0;
  padding: 0;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
  white-space: nowrap;
}

.task-attachment-upload-icon {
  color: var(--task-primary, #2563eb);
}

.task-attachment-upload-icon.is-spinning {
  animation: task-attachment-spin 0.9s linear infinite;
}

.task-attachment-drop-title {
  color: var(--task-body, #475569);
  font-size: 12px;
  font-weight: 650;
}

.task-attachment-empty,
.task-attachment-upload-status,
.task-attachment-error {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.5;
}

.task-attachment-empty {
  color: var(--task-attachment-subtle-text);
}

.task-attachment-list {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
  margin: 6px 0 0;
  padding: 0;
  list-style: none;
}

.task-attachment-row {
  display: flex;
  min-width: 0;
  min-height: 36px;
  align-items: center;
  gap: 8px;
  border: 1px solid var(--task-border, #e2e8f0);
  border-radius: 6px;
  background: var(--task-surface-soft, #f8fafc);
  padding: 4px 7px 4px 9px;
}

.task-attachment-row.is-pending {
  border-color: var(--task-attachment-active-border);
  background: var(--task-primary-soft, #eff6ff);
}

.task-attachment-file-icon {
  width: 15px;
  height: 15px;
  flex: 0 0 auto;
  color: var(--task-attachment-subtle-text);
}

.task-attachment-row.is-pending .task-attachment-file-icon {
  color: var(--task-primary, #2563eb);
}

.task-attachment-file-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: var(--task-attachment-strong-text);
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
  text-overflow: ellipsis;
  white-space: nowrap;
}

a.task-attachment-file-name:hover,
a.task-attachment-file-name:focus-visible {
  color: var(--task-primary, #2563eb);
  text-decoration: underline;
}

.task-attachment-file-state,
.task-attachment-unavailable {
  flex: 0 0 auto;
  color: var(--task-attachment-subtle-text);
  font-size: 11px;
}

.task-attachment-icon-action,
.task-attachment-error-dismiss {
  display: inline-flex;
  width: 28px;
  height: 28px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--task-attachment-subtle-text);
  cursor: pointer;
  text-decoration: none;
}

.task-attachment-icon-action > svg,
.task-attachment-error-dismiss > svg {
  width: 15px;
  height: 15px;
}

.task-attachment-icon-action:hover,
.task-attachment-icon-action:focus-visible {
  background: var(--task-primary-soft, #eff6ff);
  color: var(--task-primary, #2563eb);
}

.task-attachment-icon-action.is-danger:hover,
.task-attachment-icon-action.is-danger:focus-visible,
.task-attachment-error-dismiss:hover,
.task-attachment-error-dismiss:focus-visible {
  background: var(--task-danger-soft, #fef2f2);
  color: var(--task-danger, #dc2626);
}

.task-attachment-icon-action:disabled,
.task-attachment-error-dismiss:disabled {
  background: transparent;
  color: var(--task-attachment-disabled-text);
  cursor: not-allowed;
  opacity: 0.7;
}

.task-attachment-upload-status {
  color: var(--task-primary, #2563eb);
  font-weight: 500;
}

.task-attachment-error-row {
  display: flex;
  min-width: 0;
  align-items: flex-start;
  gap: 8px;
  margin-top: 6px;
}

.task-attachment-error {
  min-width: 0;
  flex: 1;
  color: var(--task-danger, #dc2626);
  font-weight: 500;
}

.task-attachment-error-dismiss {
  color: var(--task-danger, #dc2626);
}

.task-attachment-list-enter-active,
.task-attachment-list-leave-active {
  transition: opacity 140ms ease, transform 140ms ease;
}

.task-attachment-list-enter-from,
.task-attachment-list-leave-to {
  opacity: 0;
  transform: translateY(-3px);
}

@keyframes task-attachment-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .task-attachment-dropzone,
  .task-attachment-list-enter-active,
  .task-attachment-list-leave-active {
    transition: none;
  }

  .task-attachment-upload-icon.is-spinning {
    animation-duration: 1.8s;
  }
}
</style>
