<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { Download, FileImage, FileSpreadsheet, FileText, FileVideo, LoaderCircle, Presentation, Trash2, Upload, X } from "@lucide/vue";

const ACCEPTED_EXTENSIONS = new Set([
  ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp",
  ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv",
  ".mp4", ".mov", ".webm",
]);
const VIDEO_EXTENSIONS = new Set([".mp4", ".mov", ".webm"]);
const IMAGE_EXTENSIONS = new Set([".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"]);
const SPREADSHEET_EXTENSIONS = new Set([".xls", ".xlsx", ".csv"]);
const PRESENTATION_EXTENSIONS = new Set([".ppt", ".pptx"]);
const ACCEPT = [...ACCEPTED_EXTENSIONS].join(",");
const MAX_COUNT = 10;
const MAX_TOTAL_SIZE = 500 * 1024 * 1024;

const props = defineProps({
  id: { type: String, default: "reward-material-attachments" },
  modelValue: { type: Array, default: () => [] },
  existingAttachments: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
  uploading: { type: Boolean, default: false },
  error: { type: String, default: "" },
});
const emit = defineEmits(["update:modelValue", "remove-existing", "invalid", "dismiss-error"]);

const inputRef = ref(null);
const dragActive = ref(false);
const pendingVideoUrl = ref("");
let dragDepth = 0;

function extensionOf(value) {
  const name = String(value?.name || value?.originalName || "").trim().toLowerCase();
  const index = name.lastIndexOf(".");
  return index >= 0 ? name.slice(index) : "";
}

function isVideo(value) {
  return value?.attachmentType === "video"
    || String(value?.mimeType || value?.type || "").toLowerCase().startsWith("video/")
    || VIDEO_EXTENSIONS.has(extensionOf(value));
}

function fileIcon(value) {
  const extension = extensionOf(value);
  if (isVideo(value)) return FileVideo;
  if (IMAGE_EXTENSIONS.has(extension)) return FileImage;
  if (SPREADSHEET_EXTENSIONS.has(extension)) return FileSpreadsheet;
  if (PRESENTATION_EXTENSIONS.has(extension)) return Presentation;
  return FileText;
}

function formatSize(value) {
  const bytes = Number(value || 0);
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

const allRows = computed(() => [
  ...props.existingAttachments.map((item) => ({ kind: "existing", item })),
  ...props.modelValue.map((item, index) => ({ kind: "pending", item, index })),
]);
const totalSize = computed(() => allRows.value.reduce((sum, row) => sum + Number(row.item?.size || 0), 0));
const previewVideo = computed(() => {
  const pending = props.modelValue.find(isVideo);
  if (pending) return { name: pending.name, src: pendingVideoUrl.value };
  const existing = props.existingAttachments.find(isVideo);
  return existing ? { name: existing.originalName, src: existing.contentUrl } : null;
});

watch(
  () => props.modelValue.find(isVideo),
  (file) => {
    if (pendingVideoUrl.value) URL.revokeObjectURL(pendingVideoUrl.value);
    pendingVideoUrl.value = file ? URL.createObjectURL(file) : "";
  },
  { immediate: true },
);
onBeforeUnmount(() => {
  if (pendingVideoUrl.value) URL.revokeObjectURL(pendingVideoUrl.value);
});

function chooseFiles() {
  if (!props.disabled && !props.uploading) inputRef.value?.click?.();
}

function addFiles(files) {
  const candidates = Array.from(files || []);
  if (!candidates.length) return;
  const invalid = candidates.find((file) => !ACCEPTED_EXTENSIONS.has(extensionOf(file)));
  if (invalid) {
    emit("invalid", `${invalid.name} 的格式不受支持`);
    return;
  }
  const empty = candidates.find((file) => Number(file.size || 0) <= 0);
  if (empty) {
    emit("invalid", `${empty.name} 是空文件，不能上传`);
    return;
  }
  const next = [...props.modelValue];
  for (const file of candidates) {
    const duplicate = [...props.existingAttachments, ...next].some((row) => (
      String(row.originalName || row.name) === file.name && Number(row.size || 0) === Number(file.size || 0)
    ));
    if (!duplicate) next.push(file);
  }
  if (props.existingAttachments.length + next.length > MAX_COUNT) {
    emit("invalid", `每版材料最多上传 ${MAX_COUNT} 个附件`);
    return;
  }
  if ([...props.existingAttachments, ...next].filter(isVideo).length > 1) {
    emit("invalid", "每版材料最多上传一个视频，请先移除已有视频");
    return;
  }
  const size = [...props.existingAttachments, ...next].reduce((sum, row) => sum + Number(row.size || 0), 0);
  if (size > MAX_TOTAL_SIZE) {
    emit("invalid", "每次提交的附件合计不能超过 500 MiB");
    return;
  }
  emit("dismiss-error");
  emit("update:modelValue", next);
}

function handleInput(event) {
  addFiles(event.currentTarget?.files);
  event.currentTarget.value = "";
}

function enterDrag(event) {
  event.preventDefault();
  if (props.disabled || props.uploading) return;
  dragDepth += 1;
  dragActive.value = true;
}

function leaveDrag(event) {
  event.preventDefault();
  if (props.disabled || props.uploading) return;
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) dragActive.value = false;
}

function dropFiles(event) {
  event.preventDefault();
  dragDepth = 0;
  dragActive.value = false;
  if (!props.disabled && !props.uploading) addFiles(event.dataTransfer?.files);
}
</script>

<template>
  <section class="min-w-0" :aria-labelledby="`${id}-label`">
    <div class="mb-2 flex min-w-0 flex-wrap items-center justify-between gap-2">
      <div class="flex min-w-0 items-center gap-2 text-sm font-semibold text-slate-800">
        <Upload class="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
        <label :id="`${id}-label`" :for="id">材料附件</label>
        <span class="text-xs font-normal text-slate-400">可选</span>
      </div>
      <span class="text-xs text-slate-400">{{ allRows.length }}/10 个 · {{ formatSize(totalSize) }}/500 MiB</span>
    </div>

    <div
      class="rounded-md border border-dashed px-3 py-2.5 transition-colors"
      :class="dragActive ? 'border-blue-500 bg-blue-50' : 'border-blue-200 bg-slate-50'"
      @dragenter="enterDrag"
      @dragover.prevent
      @dragleave="leaveDrag"
      @drop="dropFiles"
    >
      <input
        :id="id"
        ref="inputRef"
        class="sr-only"
        type="file"
        :accept="ACCEPT"
        multiple
        :disabled="disabled || uploading"
        :aria-describedby="`${id}-hint${error ? ` ${id}-error` : ''}`"
        :aria-invalid="error ? 'true' : undefined"
        data-ai-field="reward.material.attachments"
        @change="handleInput"
      />
      <div class="flex flex-wrap items-center justify-between gap-2">
        <p :id="`${id}-hint`" class="text-xs leading-5 text-slate-500">支持办公文档、图片和单个 MP4/MOV/WebM 视频</p>
        <button type="button" class="secondary-button min-h-8" :disabled="disabled || uploading || allRows.length >= 10" data-ai-action="reward.material.attachments.select" @click="chooseFiles">
          <LoaderCircle v-if="uploading" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          <Upload v-else class="h-3.5 w-3.5" aria-hidden="true" />
          {{ uploading ? "正在上传" : "选择附件" }}
        </button>
      </div>
    </div>

    <div v-if="allRows.length" class="mt-2 max-h-36 space-y-1.5 overflow-y-auto" aria-label="已选择的材料附件">
      <div v-for="row in allRows" :key="row.kind === 'existing' ? `existing-${row.item.id}` : `pending-${row.item.name}-${row.item.size}-${row.index}`" class="flex min-w-0 items-center gap-2 rounded-md border border-slate-200 bg-white px-2.5 py-2">
        <component :is="fileIcon(row.item)" class="h-4 w-4 shrink-0" :class="row.kind === 'pending' ? 'text-blue-600' : 'text-slate-400'" aria-hidden="true" />
        <div class="min-w-0 flex-1">
          <p class="truncate text-xs font-semibold text-slate-700" :title="row.item.originalName || row.item.name">{{ row.item.originalName || row.item.name }}</p>
          <p class="mt-0.5 text-[11px] text-slate-400">{{ formatSize(row.item.size) }} · {{ row.kind === "pending" ? "待上传" : "已保留" }}</p>
        </div>
        <a v-if="row.kind === 'existing'" class="icon-button h-7 w-7" :href="`${row.item.contentUrl}?download=1`" :download="row.item.originalName" :aria-label="`下载附件：${row.item.originalName}`" title="下载"><Download class="h-3.5 w-3.5" /></a>
        <button type="button" class="icon-button h-7 w-7 text-red-500 hover:bg-red-50" :disabled="disabled || uploading" :aria-label="`移除附件：${row.item.originalName || row.item.name}`" title="移除" data-ai-action="reward.material.attachments.remove" @click="row.kind === 'existing' ? emit('remove-existing', row.item) : emit('update:modelValue', modelValue.filter((_, index) => index !== row.index))"><Trash2 class="h-3.5 w-3.5" /></button>
      </div>
    </div>

    <video v-if="previewVideo?.src" class="mt-2 max-h-44 w-full rounded-md bg-slate-950" controls preload="metadata" :src="previewVideo.src" :aria-label="`视频预览：${previewVideo.name}`" />

    <div v-if="error" class="mt-1.5 flex items-center justify-between gap-2" role="alert">
      <p :id="`${id}-error`" class="text-xs text-red-600">{{ error }}</p>
      <button type="button" class="icon-button h-7 w-7 text-red-500" aria-label="清除附件错误" title="清除提示" :disabled="disabled || uploading" @click="emit('dismiss-error')"><X class="h-3.5 w-3.5" /></button>
    </div>
  </section>
</template>
