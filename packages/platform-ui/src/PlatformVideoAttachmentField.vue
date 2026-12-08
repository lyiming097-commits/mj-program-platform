<script setup>
import { computed, ref } from "vue";
import { FileVideo, LoaderCircle, Trash2, Upload, X } from "@lucide/vue";

const VIDEO_EXTENSIONS = new Set([".mp4", ".mov", ".webm"]);
const VIDEO_MIME_BY_EXTENSION = {
  ".mp4": new Set(["video/mp4"]),
  ".mov": new Set(["video/quicktime", "video/mp4"]),
  ".webm": new Set(["video/webm"]),
};
const VIDEO_ACCEPT = "video/mp4,video/quicktime,video/webm,.mov,.mp4,.webm";

const props = defineProps({
  id: { type: String, default: "platform-video-attachment" },
  modelValue: { type: Object, default: null },
  existingAttachments: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
  uploading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  maxSizeMb: { type: Number, default: 20 },
  asyncUpload: { type: Boolean, default: false },
  uploadStatus: { type: String, default: "" },
  uploadProgress: { type: Number, default: 0 },
});

const emit = defineEmits(["update:modelValue", "remove-existing", "invalid", "dismiss-error", "retry"]);

const inputRef = ref(null);
const dragActive = ref(false);
let dragDepth = 0;

const labelId = computed(() => `${props.id}-label`);
const hintId = computed(() => `${props.id}-hint`);
const errorId = computed(() => `${props.id}-error`);
const describedBy = computed(() => (
  props.error ? `${hintId.value} ${errorId.value}` : hintId.value
));
const hasExisting = computed(() => props.existingAttachments.length > 0);
const locked = computed(() => props.disabled || (props.uploading && !props.asyncUpload));
const uploadLabel = computed(() => ({
  uploading: `正在上传 ${props.uploadProgress}%`,
  processing: "正在处理视频…",
  uploaded: "已上传，保存后生效",
  failed: "上传失败",
}[props.uploadStatus] || "待上传"));
const pendingLabel = computed(() => {
  if (props.asyncUpload && props.modelValue) return "重新选择视频";
  if (props.uploading) return "正在上传...";
  if (props.modelValue) return "替换待上传视频";
  if (hasExisting.value) return "替换已上传视频";
  return "选择或拖拽视频";
});

function extensionOf(file) {
  const name = String(file?.name || "").trim().toLowerCase();
  const index = name.lastIndexOf(".");
  return index >= 0 ? name.slice(index) : "";
}

function isVideoFile(file) {
  const extension = extensionOf(file);
  const mimeType = String(file?.type || "").trim().toLowerCase();
  return VIDEO_EXTENSIONS.has(extension)
    && (!mimeType || VIDEO_MIME_BY_EXTENSION[extension]?.has(mimeType));
}

function selectFiles() {
  if (locked.value) return;
  inputRef.value?.click?.();
}

function emitFile(file) {
  if (!file || locked.value) return;
  if (!isVideoFile(file)) {
    emit("invalid", "仅支持 MP4、MOV 或 WebM 视频");
    return;
  }
  if (Number(file.size || 0) <= 0) {
    emit("invalid", "不能上传空视频文件");
    return;
  }
  if (Number(file.size || 0) > props.maxSizeMb * 1024 * 1024) {
    emit("invalid", `视频附件不能超过 ${props.maxSizeMb}MB`);
    return;
  }
  emit("update:modelValue", file);
}

function handleInput(event) {
  const [file] = Array.from(event.currentTarget?.files || []);
  event.currentTarget.value = "";
  emitFile(file);
}

function enterDrag(event) {
  event.preventDefault();
  if (locked.value) return;
  dragDepth += 1;
  dragActive.value = true;
}

function leaveDrag(event) {
  event.preventDefault();
  if (locked.value) return;
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) dragActive.value = false;
}

function dropFiles(event) {
  event.preventDefault();
  if (locked.value) return;
  dragDepth = 0;
  dragActive.value = false;
  const [file] = Array.from(event.dataTransfer?.files || []);
  emitFile(file);
}

function handleKeydown(event) {
  if (!["Enter", " "].includes(event.key)) return;
  event.preventDefault();
  selectFiles();
}

function clearPending(event) {
  event.stopPropagation();
  if (!locked.value) emit("update:modelValue", null);
}

function removeExisting(event, attachment) {
  event.stopPropagation();
  if (locked.value) return;
  emit("remove-existing", attachment);
}

function formatSize(value) {
  const bytes = Number(value || 0);
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(1)} GB`;
}
</script>

<template>
  <section class="platform-video-attachment" :aria-labelledby="labelId">
    <div class="platform-video-attachment-heading">
      <div class="platform-video-attachment-label">
        <FileVideo class="platform-video-attachment-icon" aria-hidden="true" />
        <span :id="labelId">视频附件</span>
        <span class="platform-video-attachment-optional">可选</span>
      </div>
      <span class="platform-video-attachment-type">附件类型：视频</span>
    </div>

    <div
      class="platform-video-dropzone"
      :class="{
        'is-active': dragActive,
        'is-disabled': locked,
      }"
      role="button"
      tabindex="0"
      :aria-disabled="locked ? 'true' : 'false'"
      aria-label="选择视频附件"
      :aria-describedby="describedBy"
      :aria-invalid="error ? 'true' : undefined"
      @click="selectFiles"
      @keydown="handleKeydown"
      @dragenter="enterDrag"
      @dragover.prevent
      @dragleave="leaveDrag"
      @drop="dropFiles"
    >
      <input
        :id="id"
        ref="inputRef"
        type="file"
        class="platform-video-input"
        tabindex="-1"
        :accept="VIDEO_ACCEPT"
        :disabled="locked"
        aria-label="视频附件文件"
        @change="handleInput"
      />
      <LoaderCircle v-if="uploading" class="platform-video-upload-icon is-spinning" aria-hidden="true" />
      <Upload v-else class="platform-video-upload-icon" aria-hidden="true" />
      <span class="platform-video-drop-title">{{ pendingLabel }}</span>
      <span :id="hintId" class="platform-video-drop-hint">拖拽到这里，或点击选择文件（MP4、MOV、WebM，最大 {{ maxSizeMb }}MB）</span>
    </div>

    <div v-if="modelValue" class="platform-video-file-row is-pending">
      <FileVideo class="platform-video-file-icon is-pending-icon" aria-hidden="true" />
      <span class="platform-video-file-name" :title="modelValue.name">{{ modelValue.name }}</span>
      <span class="platform-video-file-size" role="status">{{ asyncUpload ? uploadLabel : '待上传' }}{{ formatSize(modelValue.size) ? ` · ${formatSize(modelValue.size)}` : "" }}</span>
      <button v-if="asyncUpload && uploadStatus === 'failed'" type="button" class="platform-video-retry" :disabled="disabled" @click="emit('retry')">重试上传</button>
      <button
        type="button"
        class="platform-video-remove-button"
        :disabled="locked"
        :aria-label="asyncUpload && uploading ? '取消上传视频' : '移除待上传视频'"
        title="移除待上传视频"
        @click="clearPending"
      >
        <X class="platform-video-remove-icon" aria-hidden="true" />
      </button>
    </div>

    <div v-if="asyncUpload && modelValue && uploading" class="platform-video-progress">
      <progress :value="uploadProgress" max="100" aria-label="视频上传进度" />
      <span class="platform-video-drop-hint">上传期间可继续填写，完成后即可保存</span>
    </div>

    <div v-for="attachment in existingAttachments" :key="attachment.id || attachment.originalName" class="platform-video-file-row">
      <FileVideo class="platform-video-file-icon" aria-hidden="true" />
      <span class="platform-video-file-name" :title="attachment.originalName">{{ attachment.originalName || "未命名视频" }}</span>
      <span class="platform-video-file-size">已上传{{ formatSize(attachment.size) ? ` · ${formatSize(attachment.size)}` : "" }}</span>
      <button
        type="button"
        class="platform-video-remove-button"
        :disabled="locked || attachment.canDelete === false"
        :aria-label="`删除视频附件：${attachment.originalName || '未命名视频'}`"
        title="删除视频附件"
        @click="removeExisting($event, attachment)"
      >
        <Trash2 class="platform-video-remove-icon" aria-hidden="true" />
      </button>
    </div>

    <div v-if="error" class="platform-video-error-row">
      <p :id="errorId" class="platform-video-error" role="alert">{{ error }}</p>
      <button
        type="button"
        class="platform-video-error-dismiss"
        aria-label="清除视频附件错误"
        title="清除提示"
        :disabled="locked"
        @click="emit('dismiss-error')"
      >
        <X class="platform-video-remove-icon" aria-hidden="true" />
      </button>
    </div>
  </section>
</template>

<style scoped>
.platform-video-attachment {
  min-width: 0;
}

.platform-video-progress {
  display: grid;
  gap: 6px;
  margin-top: 6px;
}
.platform-video-progress progress {
  width: 100%;
  height: 6px;
  accent-color: #2563eb;
}
.platform-video-retry {
  border: 0;
  background: transparent;
  color: #2563eb;
  font: inherit;
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
}

.platform-video-error-row {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 6px;
}

.platform-video-error-row .platform-video-error {
  margin: 0;
}

.platform-video-error-dismiss {
  display: inline-flex;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #dc2626;
  cursor: pointer;
}

.platform-video-error-dismiss:hover,
.platform-video-error-dismiss:focus-visible {
  background: #fef2f2;
}

.platform-video-error-dismiss:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.platform-video-attachment-heading {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.platform-video-attachment-label {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 7px;
  color: #1e293b;
  font-size: 14px;
  font-weight: 650;
}

.platform-video-attachment-icon,
.platform-video-upload-icon {
  height: 16px;
  width: 16px;
  flex-shrink: 0;
}

.platform-video-attachment-icon {
  color: #94a3b8;
}

.platform-video-attachment-optional,
.platform-video-attachment-type,
.platform-video-drop-hint,
.platform-video-file-size {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 400;
}

.platform-video-attachment-type {
  flex-shrink: 0;
}

.platform-video-dropzone {
  display: flex;
  min-width: 0;
  min-height: 64px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: 1px dashed #bfdbfe;
  border-radius: 6px;
  background: #f8fbff;
  color: #475569;
  cursor: pointer;
  outline: none;
  padding: 10px 12px;
  transition: border-color 160ms ease, background-color 160ms ease, box-shadow 160ms ease;
}

.platform-video-dropzone:hover,
.platform-video-dropzone:focus-visible,
.platform-video-dropzone.is-active {
  border-color: #2563eb;
  background: #eff6ff;
  box-shadow: 0 0 0 3px rgb(37 99 235 / 10%);
}

.platform-video-dropzone.is-disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.platform-video-input {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
  white-space: nowrap;
}

.platform-video-upload-icon {
  color: #2563eb;
}

.platform-video-upload-icon.is-spinning {
  animation: platform-video-spin 0.9s linear infinite;
}

.platform-video-drop-title {
  color: #475569;
  font-size: 12px;
  font-weight: 650;
}

.platform-video-file-row {
  display: flex;
  min-width: 0;
  min-height: 36px;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #f8fafc;
  padding: 5px 8px;
}

.platform-video-file-row.is-pending {
  border-color: #bfdbfe;
  background: #eff6ff;
}

.platform-video-file-icon {
  height: 16px;
  width: 16px;
  flex-shrink: 0;
  color: #94a3b8;
}

.platform-video-file-icon.is-pending-icon {
  color: #2563eb;
}

.platform-video-file-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: #334155;
  font-size: 12px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-video-remove-button {
  display: inline-flex;
  height: 28px;
  width: 28px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
}

.platform-video-remove-button:hover,
.platform-video-remove-button:focus-visible {
  background: #fef2f2;
  color: #dc2626;
}

.platform-video-remove-button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.platform-video-remove-icon {
  height: 14px;
  width: 14px;
}

.platform-video-error {
  margin: 6px 0 0;
  color: #dc2626;
  font-size: 12px;
}

@keyframes platform-video-spin {
  to { transform: rotate(360deg); }
}

@media (max-width: 639px) {
  html:not([data-platform-layout="desktop"]) .platform-video-attachment-heading {
    align-items: flex-start;
    flex-direction: column;
    gap: 3px;
  }

  html:not([data-platform-layout="desktop"]) .platform-video-dropzone {
    flex-wrap: wrap;
  }

  html:not([data-platform-layout="desktop"]) .platform-video-file-row {
    flex-wrap: wrap;
  }

  html:not([data-platform-layout="desktop"]) .platform-video-file-name {
    min-width: calc(100% - 32px);
  }
}
</style>
