<script setup>
import { ref } from "vue";
import { Download, Paperclip, Upload, X } from "@lucide/vue";
const props = defineProps({
  id: { type: String, required: true },
  modelValue: { type: Array, default: () => [] },
  name: { type: String, default: "attachments" },
  dropzone: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  maxFiles: { type: Number, default: Infinity },
  maxFileSize: { type: Number, default: Infinity },
  statusText: { type: String, default: "" },
  canPreview: { type: Function, default: null },
});
const emit = defineEmits(["change", "update:modelValue", "remove-persisted", "error", "preview"]);
const fileInput = ref(null), dragActive = ref(false);
let dragDepth = 0;
const fileKey = file => file.id ? `saved:${file.id}` : `${file.name}:${file.size}:${file.lastModified}`;
function formatFileSize(value) {
  const bytes = Number(value || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
function mergeFiles(files) {
  if (props.disabled) return;
  const incoming = Array.from(files || []);
  if (!incoming.length) return;
  const selected = new Map(props.modelValue.map(file => [fileKey(file), file]));
  incoming.forEach(file => selected.set(fileKey(file), file));
  if (selected.size > props.maxFiles) return emit("error", `每条通知最多添加${props.maxFiles}个附件`);
  if (incoming.some(file => file.size > props.maxFileSize)) return emit("error", `单个附件不能超过${formatFileSize(props.maxFileSize)}`);
  emit("error", "");
  emit("update:modelValue", [...selected.values()]);
  emit("change");
}
function addFiles(event) { const files = Array.from(event.currentTarget.files || []); event.currentTarget.value = ""; mergeFiles(files); }
function enterDrag() { if (!props.disabled) { dragDepth++; dragActive.value = true; } }
function leaveDrag() { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) dragActive.value = false; }
function dropFiles(event) { dragDepth = 0; dragActive.value = false; mergeFiles(event.dataTransfer?.files); }
function removeFile(file) {
  if (props.disabled) return;
  if (file.id) return emit("remove-persisted", file);
  emit("update:modelValue", props.modelValue.filter(item => fileKey(item) !== fileKey(file)));
  emit("change");
}
function downloadFile(file) {
  if (file.url) return;
  const objectUrl = URL.createObjectURL(file), link = document.createElement("a");
  link.href = objectUrl; link.download = file.name || "attachment";
  document.body.appendChild(link); link.click(); link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
}
</script>
<template>
  <div class="platform-attachment-field" :class="{ 'is-dropzone': dropzone, 'is-dragging': dragActive, 'is-disabled': disabled }" @dragenter.prevent="enterDrag" @dragover.prevent @dragleave.prevent="leaveDrag" @drop.prevent="dropFiles">
    <div class="platform-attachment-selector">
      <button type="button" class="platform-attachment-upload" :disabled="disabled" @click="fileInput?.click()"><Upload :size="dropzone ? 20 : 14" aria-hidden="true" /><span>选择文件</span></button>
      <span class="platform-attachment-count">{{ modelValue.length ? `已选择 ${modelValue.length} 个附件` : '暂无附件' }}</span>
    </div>
    <input :id="id" ref="fileInput" :name="name" type="file" multiple class="platform-attachment-input" :disabled="disabled" :aria-label="'选择附件'" @change="addFiles" />
    <ul v-if="modelValue.length" class="platform-attachment-list" aria-label="已选附件">
      <li v-for="file in modelValue" :key="fileKey(file)">
        <Paperclip :size="14" aria-hidden="true" />
        <button v-if="canPreview?.(file)" type="button" class="platform-attachment-name" :title="file.name" :aria-label="`预览附件：${file.name}`" @click="emit('preview', file, $event)">{{ file.name }}</button>
        <a v-else-if="file.url" class="platform-attachment-name" :href="file.url" target="_blank" rel="noopener noreferrer" :title="file.name">{{ file.name }}</a>
        <button v-else type="button" class="platform-attachment-name" :title="file.name" :aria-label="`打开附件：${file.name}`" @click="downloadFile(file)">{{ file.name }}</button>
        <span class="platform-attachment-size">{{ formatFileSize(file.size) }}</span>
        <a v-if="file.url" class="platform-attachment-icon" :href="file.url" target="_blank" rel="noopener noreferrer" :aria-label="`下载附件：${file.name}`"><Download :size="14" /></a>
        <button v-else type="button" class="platform-attachment-icon" :aria-label="`下载附件：${file.name}`" @click="downloadFile(file)"><Download :size="14" /></button>
        <button type="button" class="platform-attachment-icon is-danger" :disabled="disabled" :aria-label="`移除附件：${file.name}`" @click="removeFile(file)"><X :size="14" /></button>
      </li>
    </ul>
    <p v-if="statusText" class="platform-attachment-status" role="status">{{ statusText }}</p>
  </div>
</template>
<style scoped>
.platform-attachment-field{overflow:hidden;border:1px solid #e5e7eb;border-radius:6px;background:#fff;transition:border-color 160ms}
.platform-attachment-field:focus-within{border-color:#60a5fa;box-shadow:0 0 0 2px #dbeafe}
.platform-attachment-selector{display:flex;min-height:48px;flex-wrap:wrap;align-items:center;gap:12px;padding:8px 12px;box-sizing:border-box}
.platform-attachment-upload{display:inline-flex;height:32px;align-items:center;justify-content:center;gap:6px;border:1px solid #bfdbfe;border-radius:6px;background:#eff6ff;padding:0 12px;color:#1d4ed8;font-size:12px;font-weight:600;cursor:pointer}
.platform-attachment-upload:hover{background:#dbeafe}.platform-attachment-count{color:#94a3b8;font-size:12px}
.platform-attachment-input{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap}
.platform-attachment-list{list-style:none;margin:0;padding:0;border-top:1px solid #f3f4f6}
.platform-attachment-list li{display:flex;min-height:36px;align-items:center;gap:8px;border-bottom:1px solid #f3f4f6;padding:6px 12px;box-sizing:border-box}
.platform-attachment-list li:last-child{border:0}.platform-attachment-list li>svg{flex-shrink:0;color:#94a3b8}
.platform-attachment-name{min-width:0;flex:1;overflow:hidden;border:0;background:none;padding:0;color:#334155;font-family:inherit;text-align:left;text-overflow:ellipsis;white-space:nowrap;cursor:pointer;text-decoration:none;font-size:12px;font-weight:600}
.platform-attachment-name:hover{color:#2563eb;text-decoration:underline}.platform-attachment-size{flex-shrink:0;color:#94a3b8;font-size:11px}
.platform-attachment-icon{display:inline-flex;width:28px;height:28px;flex-shrink:0;align-items:center;justify-content:center;border:0;border-radius:6px;background:none;color:#94a3b8;cursor:pointer}
.platform-attachment-icon:hover{background:#eff6ff;color:#2563eb}.platform-attachment-icon.is-danger:hover{background:#fef2f2;color:#dc2626}
.platform-attachment-field.is-dropzone{border:2px dashed #cbd5e1;background:#f8fafc}.is-dropzone .platform-attachment-selector{min-height:96px;flex-direction:column;justify-content:center;gap:6px}.is-dropzone .platform-attachment-upload{height:auto;flex-direction:column;border:0;background:none;padding:0;color:#64748b}
.platform-attachment-field.is-dragging{border-color:#60a5fa;background:#eff6ff;box-shadow:0 0 0 2px #dbeafe}
.platform-attachment-status{margin:0;padding:8px 12px;color:#64748b;font-size:12px}
button:disabled{cursor:not-allowed;opacity:.55}
</style>
