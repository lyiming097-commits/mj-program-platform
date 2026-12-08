<script setup>
import { computed, ref, watch } from "vue";
import { Download, Paperclip, Upload, X } from "@lucide/vue";

const props = defineProps({
  id: { type: String, required: true },
  label: { type: String, required: true },
  modelValue: { type: String, default: "" },
  name: { type: String, default: "attachments" },
  accept: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
});

const emit = defineEmits(["change", "update:modelValue"]);
const fileInput = ref(null);
const localFiles = ref(new Map());

function parseNames(value) {
  return [...new Set(String(value || "").split(/\r?\n/).map((item) => item.trim()).filter(Boolean))];
}

const attachments = computed(() => parseNames(props.modelValue).map((name) => ({
  name,
  file: localFiles.value.get(name) || null,
})));

watch(() => props.modelValue, (value) => {
  const activeNames = new Set(parseNames(value));
  const nextFiles = new Map([...localFiles.value].filter(([name]) => activeNames.has(name)));
  if (nextFiles.size !== localFiles.value.size) localFiles.value = nextFiles;
});

function formatFileSize(value) {
  const bytes = Number(value || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function isDownloadable(attachment) {
  return Boolean(attachment.file || /^(https?:\/\/|\/)/i.test(attachment.name));
}

function updateNames(names) {
  const value = [...new Set(names.map((item) => String(item || "").trim()).filter(Boolean))].join("\n");
  emit("update:modelValue", value);
  emit("change", value);
}

function selectFiles() {
  if (props.disabled) return;
  fileInput.value?.click();
}

function addFiles(event) {
  const incoming = Array.from(event.currentTarget.files || []);
  event.currentTarget.value = "";
  if (!incoming.length) return;

  const nextFiles = new Map(localFiles.value);
  incoming.forEach((file) => nextFiles.set(file.name, file));
  localFiles.value = nextFiles;
  updateNames([...parseNames(props.modelValue), ...incoming.map((file) => file.name)]);
}

function removeFile(attachment) {
  const nextFiles = new Map(localFiles.value);
  nextFiles.delete(attachment.name);
  localFiles.value = nextFiles;
  updateNames(parseNames(props.modelValue).filter((name) => name !== attachment.name));
}

function downloadFile(attachment) {
  if (!isDownloadable(attachment)) return;

  const objectUrl = attachment.file ? window.URL.createObjectURL(attachment.file) : attachment.name;
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = attachment.file?.name || "attachment";
  document.body.appendChild(link);
  link.click();
  link.remove();
  if (attachment.file) window.setTimeout(() => window.URL.revokeObjectURL(objectUrl), 0);
}

function selectedFiles() {
  return [...localFiles.value.values()];
}

function clearSelectedFiles() {
  localFiles.value = new Map();
  if (fileInput.value) fileInput.value.value = "";
  updateNames([]);
}

defineExpose({ clearSelectedFiles, selectedFiles });
</script>

<template>
  <div class="attachment-field" :class="{ 'is-disabled': disabled }" data-ai-component="attachment-upload-field">
    <label class="attachment-label" :for="id">{{ label }}</label>
    <div class="attachment-control">
      <div class="attachment-toolbar">
        <button
          type="button"
          class="attachment-select-button"
          :aria-controls="id"
          :aria-label="`为${label}选择文件`"
          :disabled="disabled"
          @click="selectFiles"
        >
          <Upload aria-hidden="true" />
          选择文件
        </button>
        <span class="attachment-status" aria-live="polite">
          {{ attachments.length ? `已选择 ${attachments.length} 个附件` : "暂无附件" }}
        </span>
        <input
          :id="id"
          ref="fileInput"
          :name="name"
          :accept="accept || undefined"
          type="file"
          multiple
          class="attachment-native-input"
          :disabled="disabled"
          @change="addFiles"
        />
      </div>

      <ul v-if="attachments.length" class="attachment-list" :aria-label="`${label}列表`">
        <li v-for="attachment in attachments" :key="attachment.name" class="attachment-item">
          <Paperclip class="attachment-file-icon" aria-hidden="true" />
          <span class="attachment-name" :title="attachment.name">{{ attachment.name }}</span>
          <span v-if="attachment.file" class="attachment-size">{{ formatFileSize(attachment.file.size) }}</span>
          <button
            type="button"
            class="attachment-icon-button"
            :disabled="!isDownloadable(attachment)"
            :aria-label="`下载附件：${attachment.name}`"
            :title="isDownloadable(attachment) ? `下载附件：${attachment.name}` : '历史附件仅保留文件名，无法下载'"
            @click="downloadFile(attachment)"
          >
            <Download aria-hidden="true" />
          </button>
          <button
            type="button"
            class="attachment-icon-button attachment-remove-button"
            :disabled="disabled"
            :aria-label="`移除附件：${attachment.name}`"
            :title="`移除附件：${attachment.name}`"
            @click="removeFile(attachment)"
          >
            <X aria-hidden="true" />
          </button>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.attachment-field {
  display: grid;
  min-width: 0;
  align-content: start;
  gap: 5px;
}

.attachment-label {
  width: fit-content;
  color: #475569;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.35;
}

.attachment-control {
  overflow: hidden;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #fff;
  transition: border-color 160ms ease, box-shadow 160ms ease;
}

.attachment-control:focus-within {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px #dbeafe;
}

.attachment-toolbar {
  display: flex;
  min-height: 48px;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
}

.attachment-select-button {
  display: inline-flex;
  height: 32px;
  flex: 0 0 auto;
  align-items: center;
  gap: 6px;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  background: #eff6ff;
  color: #1d4ed8;
  padding: 0 10px;
  font: inherit;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}

.attachment-select-button:hover {
  border-color: #93c5fd;
  background: #dbeafe;
}

.attachment-field.is-disabled .attachment-control {
  background: #f8fafc;
  opacity: 0.78;
}

.attachment-field.is-disabled .attachment-select-button,
.attachment-field.is-disabled .attachment-remove-button {
  cursor: not-allowed;
}

.attachment-select-button:focus-visible,
.attachment-icon-button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.attachment-select-button svg,
.attachment-icon-button svg,
.attachment-file-icon {
  width: 14px;
  height: 14px;
  flex: 0 0 14px;
}

.attachment-status {
  min-width: 0;
  color: #94a3b8;
  font-size: 11px;
  font-weight: 600;
}

.attachment-native-input {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
  white-space: nowrap;
}

.attachment-list {
  margin: 0;
  border-top: 1px solid #f3f4f6;
  padding: 0;
  list-style: none;
}

.attachment-item {
  display: flex;
  min-height: 36px;
  align-items: center;
  gap: 7px;
  border-top: 1px solid #f3f4f6;
  padding: 5px 10px;
}

.attachment-item:first-child {
  border-top: 0;
}

.attachment-file-icon {
  color: #94a3b8;
}

.attachment-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: #334155;
  font-size: 11px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.attachment-size {
  flex: 0 0 auto;
  color: #94a3b8;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
}

.attachment-icon-button {
  display: inline-flex;
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #94a3b8;
  padding: 0;
  cursor: pointer;
}

.attachment-icon-button:hover:not(:disabled) {
  background: #eff6ff;
  color: #2563eb;
}

.attachment-icon-button:disabled {
  color: #cbd5e1;
  cursor: not-allowed;
}

.attachment-remove-button:hover:not(:disabled) {
  background: #fef2f2;
  color: #dc2626;
}

@media (max-width: 640px) {
  .attachment-toolbar {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
