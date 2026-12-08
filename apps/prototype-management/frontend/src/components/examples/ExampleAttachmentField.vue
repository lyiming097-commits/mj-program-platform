<script setup>
import { ref } from "vue";
import { Download, Paperclip, Upload, X } from "@lucide/vue";

const props = defineProps({
  id: { type: String, required: true },
  modelValue: { type: Array, default: () => [] },
  name: { type: String, default: "attachments" },
  dropzone: { type: Boolean, default: false },
  inline: Boolean,
  accept: { type: String, default: "" },
  disabled: Boolean,
  selectionDisabled: Boolean,
  multiple: { type: Boolean, default: true },
  invalid: Boolean,
  describedBy: { type: String, default: "" },
  chooseLabel: { type: String, default: "选择文件" },
  dropHint: { type: String, default: "" },
  listAppearance: { type: String, default: "default" },
  selectedLabel: { type: String, default: "已选附件" },
});

const emit = defineEmits(["change", "update:modelValue"]);
const fileInput = ref(null);
const dragActive = ref(false);
let dragDepth = 0;

function fileKey(file) {
  return `${file.name}:${file.size}:${file.lastModified}`;
}

function formatFileSize(value) {
  const bytes = Number(value || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function selectFiles() {
  if (props.disabled || props.selectionDisabled) return;
  fileInput.value?.click();
}

function mergeFiles(files) {
  if (props.disabled || props.selectionDisabled) return;
  const incoming = Array.from(files || []);
  if (!incoming.length) return;

  const selected = new Map(props.modelValue.map((file) => [fileKey(file), file]));
  incoming.forEach((file) => selected.set(fileKey(file), file));
  emit("update:modelValue", [...selected.values()]);
  emit("change");
}

function addFiles(event) {
  const files = Array.from(event.currentTarget.files || []);
  event.currentTarget.value = "";
  mergeFiles(files);
}

function enterDrag() {
  if (props.disabled || props.selectionDisabled) return;
  dragDepth += 1;
  dragActive.value = true;
}

function leaveDrag() {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) dragActive.value = false;
}

function dropFiles(event) {
  dragDepth = 0;
  dragActive.value = false;
  mergeFiles(event.dataTransfer?.files);
}

function removeFile(file) {
  if (props.disabled) return;
  emit("update:modelValue", props.modelValue.filter((item) => fileKey(item) !== fileKey(file)));
  emit("change");
}

function downloadFile(file) {
  if (props.disabled) return;
  const objectUrl = window.URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = file.name || "attachment";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => window.URL.revokeObjectURL(objectUrl), 0);
}
</script>

<template>
  <div
    class="overflow-hidden rounded-md bg-white transition-colors"
    :class="listAppearance === 'version'
      ? ['prototype-version-attachment-picker', { 'is-drag-active': dragActive }]
      : dropzone
      ? dragActive
        ? 'border-2 border-dashed border-blue-400 bg-blue-50 ring-2 ring-blue-100'
        : 'border-2 border-dashed border-slate-300 bg-slate-50/50 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100'
      : 'border border-gray-200 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100'"
    @dragenter.prevent="enterDrag"
    @dragover.prevent
    @dragleave.prevent="leaveDrag"
    @drop.prevent="dropFiles"
  >
    <button
      v-if="dropzone"
      :id="`${id}-choose`"
      :disabled="disabled || selectionDisabled"
      :aria-label="chooseLabel"
      :aria-invalid="invalid"
      :aria-describedby="describedBy || undefined"
      type="button"
      class="flex min-h-24 w-full flex-col items-center justify-center gap-1.5 px-3 py-3 text-slate-500 transition-colors hover:bg-blue-50 hover:text-blue-700"
      @click="selectFiles"
    >
      <Upload class="h-5 w-5" />
      <span class="text-xs font-semibold">选择文件</span>
      <span v-if="dropHint" class="text-xs text-slate-500">{{ dropHint }}</span>
      <span class="text-[11px] font-medium text-slate-400">
        {{ modelValue.length ? `已选择 ${modelValue.length} 个附件` : "暂无附件" }}
      </span>
    </button>

    <div v-else class="flex min-h-12 flex-wrap items-center gap-3 px-3 py-2">
      <button
        :id="`${id}-choose`"
        :disabled="disabled || selectionDisabled"
        :aria-label="chooseLabel"
        :aria-invalid="invalid"
        :aria-describedby="describedBy || undefined"
        type="button"
        :class="inline ? 'prototype-button' : 'inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100'"
        @click="selectFiles"
      >
        <Upload class="h-3.5 w-3.5" />
        {{ inline ? '上传文件' : '选择文件' }}
      </button>
      <slot name="actions" />
      <span v-if="dropHint" class="text-xs text-slate-500">{{ dropHint }}</span>
      <span v-if="!inline" class="text-xs font-medium text-slate-400">
        {{ modelValue.length ? `已选择 ${modelValue.length} 个附件` : "暂无附件" }}
      </span>
    </div>

    <input
      :id="id"
      ref="fileInput"
      :name="name"
      type="file"
      :accept="accept"
      :disabled="disabled || selectionDisabled"
      :aria-invalid="invalid"
      :aria-describedby="describedBy || undefined"
      :multiple="multiple"
      class="sr-only"
      @change="addFiles"
    />

    <p v-if="listAppearance === 'version' && modelValue.length" class="prototype-version-attachment-list-label">待上传 · {{ modelValue.length }} 个</p>
    <ul v-if="modelValue.length" class="prototype-selected-attachment-list divide-y divide-gray-100 border-t border-gray-100" :aria-label="selectedLabel">
      <li v-for="file in modelValue" :key="fileKey(file)" class="prototype-selected-attachment-row flex min-h-9 items-center gap-2 px-3 py-1.5">
        <Paperclip class="h-3.5 w-3.5 shrink-0 text-slate-400" />
        <span class="prototype-selected-attachment-name min-w-0 flex-1 truncate text-xs font-semibold text-slate-700" :title="file.name">{{ file.name }}</span>
        <span class="prototype-selected-attachment-size shrink-0 text-[11px] text-slate-400">{{ formatFileSize(file.size) }}</span>
        <span v-if="listAppearance === 'version'" class="prototype-version-attachment-status">待上传</span>
        <button
          :disabled="disabled"
          type="button"
          class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-blue-50 hover:text-blue-600"
          :aria-label="`下载附件：${file.name}`"
          :title="`下载附件：${file.name}`"
          @click="downloadFile(file)"
        >
          <Download class="h-3.5 w-3.5" />
        </button>
        <button
          :disabled="disabled"
          type="button"
          class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-red-50 hover:text-red-600"
          :aria-label="`移除附件：${file.name}`"
          :title="`移除附件：${file.name}`"
          @click="removeFile(file)"
        >
          <X class="h-3.5 w-3.5" />
        </button>
      </li>
    </ul>
  </div>
</template>
