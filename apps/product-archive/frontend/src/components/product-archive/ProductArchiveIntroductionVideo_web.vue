<script setup>
import { computed, ref } from "vue";
import { CirclePlay, Download, Paperclip, Trash2, Upload } from "@lucide/vue";

const props = defineProps({
  video: { type: Object, default: () => ({}) },
  editable: { type: Boolean, default: false },
  uploading: { type: Boolean, default: false },
});
const emit = defineEmits(["upload", "remove"]);
const input = ref(null);
const url = computed(() => String(props.video?.url || "").trim());
const fileName = computed(() => String(props.video?.fileName || "").trim());

function selectFile(event) {
  const file = event.target.files?.[0];
  if (file) emit("upload", file);
  event.target.value = "";
}
</script>

<template>
  <div class="min-w-0 rounded-md border border-slate-100 bg-slate-50/70 p-3">
    <div class="mb-2 text-xs font-semibold text-slate-600">介绍视频</div>
    <div class="flex min-h-[34px] min-w-0 flex-wrap items-center gap-2">
      <Paperclip v-if="url" class="h-4 w-4 shrink-0 text-blue-600" aria-hidden="true" />
      <span class="min-w-0 flex-[1_1_90px] truncate text-sm" :class="url ? 'text-slate-700' : 'text-slate-400'" :title="fileName || undefined">{{ url ? (fileName || '介绍视频') : '暂缺' }}</span>
      <a v-if="url" :href="url" target="_blank" rel="noopener noreferrer" class="inline-flex h-7 shrink-0 items-center gap-1 rounded-md border border-emerald-100 bg-emerald-50 px-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-100" aria-label="打开介绍视频">
        <CirclePlay class="h-3.5 w-3.5" aria-hidden="true" />播放
      </a>
      <a v-if="url" :href="url" :download="fileName || '介绍视频'" class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-600 hover:text-blue-700" title="下载视频" aria-label="下载介绍视频">
        <Download class="h-3.5 w-3.5" aria-hidden="true" />
      </a>
      <template v-if="editable">
        <input ref="input" type="file" accept=".mp4,.webm,video/mp4,video/webm" class="sr-only" aria-label="选择介绍视频附件" @change="selectFile" />
        <button type="button" class="inline-flex h-7 shrink-0 items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2 text-xs font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-50" :disabled="uploading" :title="url ? '替换视频' : '上传视频'" @click="input?.click()">
          <Upload class="h-3.5 w-3.5" aria-hidden="true" />{{ uploading ? '上传中' : (url ? '替换' : '上传') }}
        </button>
        <button v-if="url" type="button" class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-500 hover:text-red-600 disabled:opacity-50" :disabled="uploading" title="移除视频" aria-label="移除介绍视频" @click="emit('remove')">
          <Trash2 class="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </template>
    </div>
  </div>
</template>
