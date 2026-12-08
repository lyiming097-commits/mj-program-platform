<script setup>
import { ref } from "vue";
import { Download, Paperclip, Trash2, Upload } from "@lucide/vue";

const props = defineProps({
  files: { type: Array, default: () => [] },
  label: { type: String, required: true },
  showLabel: { type: Boolean, default: false },
  editable: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  progress: { type: String, default: "" },
});
const emit = defineEmits(["upload", "remove"]);
const input = ref(null);
function selectFiles(event) {
  const files = Array.from(event.target.files || []);
  event.target.value = "";
  if (files.length && !props.busy) emit("upload", files);
}
function sizeLabel(size) {
  return size >= 1024 * 1024 ? `${(size / (1024 * 1024)).toFixed(1)} MB` : `${Math.ceil((size || 0) / 1024)} KB`;
}
</script>

<template>
  <div class="min-w-0" :data-material-files="label" :aria-busy="busy">
    <h4 v-if="showLabel" class="mb-2 text-sm font-semibold text-slate-700">{{ label }}</h4>
    <div v-if="editable" class="mb-3 flex flex-wrap items-center gap-3">
      <input ref="input" type="file" multiple class="sr-only" :aria-label="`选择${label}附件`" :disabled="busy" @change="selectFiles" />
      <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-50" :disabled="busy" @click="input?.click()">
        <Upload class="h-4 w-4" aria-hidden="true" />{{ busy ? '上传中…' : `上传${label}` }}
      </button>
      <span class="text-xs text-slate-500">支持多选，最多20个附件，单个不超过30MB；保存后生效</span>
    </div>
    <p v-if="progress" role="status" class="mb-2 text-xs text-blue-700">{{ progress }}</p>
    <ul v-if="files.length" class="divide-y divide-slate-100">
      <li v-for="(file, index) in files" :key="file.url" class="flex min-w-0 items-center gap-2 py-2">
        <Paperclip class="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
        <a :href="file.url" :download="file.fileName || label" class="min-w-0 flex-1 break-all text-sm text-blue-700 hover:underline">{{ file.fileName || label }}</a>
        <span class="shrink-0 text-xs tabular-nums text-slate-400">{{ sizeLabel(file.size) }}</span>
        <a :href="file.url" :download="file.fileName || label" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-600 hover:text-blue-700" :aria-label="`下载${file.fileName || label}`"><Download class="h-4 w-4" aria-hidden="true" /></a>
        <button v-if="editable" type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:text-red-600 disabled:opacity-50" :disabled="busy" :aria-label="`移除${file.fileName || label}`" @click="emit('remove', index)"><Trash2 class="h-4 w-4" aria-hidden="true" /></button>
      </li>
    </ul>
    <p v-else class="py-2 text-sm text-slate-400">暂无{{ label }}附件</p>
  </div>
</template>
