<script setup>
import { Download, FileText } from "@lucide/vue";
import { formatSize } from "@/prototypes";
import { canPreviewAttachment } from "@/attachmentPreview";
defineProps({ files: { type: Array, default: () => [] }, maxRows: { type: Number, default: 100 }, downloadingId: { type: [Number, String], default: 0 }, disabled: Boolean });
defineEmits(["download", "preview", "more"]);
</script>

<template>
  <div class="prototype-file-links">
    <span v-if="!files.length" class="prototype-muted">—</span>
    <div v-for="file in files.slice(0, maxRows)" :key="file.id" class="prototype-file-entry">
      <div v-if="canPreviewAttachment(file)" class="prototype-file-preview-desktop">
        <button type="button" class="prototype-file-preview-button" :aria-label="`预览 ${file.name}`" :title="`预览 ${file.name} · ${formatSize(file.size)}`" :disabled="disabled" @click.stop="$emit('preview', file)"><FileText aria-hidden="true" :size="14" /><span>{{ file.name }}</span></button>
        <a class="prototype-file-download-icon" :href="file.downloadUrl" :download="file.name" :aria-label="`下载 ${file.name}`" :aria-disabled="disabled || downloadingId === file.id" :title="`下载 ${file.name}`" @click.prevent.stop="!(disabled || downloadingId === file.id) && $emit('download', file)"><small>{{ downloadingId === file.id ? '下载中…' : formatSize(file.size) }}</small><Download aria-hidden="true" :size="13" /></a>
      </div>
      <a v-if="!canPreviewAttachment(file)" :href="file.downloadUrl" :download="file.name"
      :aria-label="`下载 ${file.name}`" :aria-disabled="disabled || downloadingId === file.id" :title="`${file.name} · ${formatSize(file.size)}`"
      @click.prevent="!(disabled || downloadingId === file.id) && $emit('download', file)">
      <FileText aria-hidden="true" :size="14" /><span>{{ file.name }}</span>
      <small>{{ downloadingId === file.id ? '下载中…' : formatSize(file.size) }}</small><Download aria-hidden="true" :size="13" />
      </a>
    </div>
    <button v-if="files.length > maxRows" type="button" class="prototype-text-button" @click="$emit('more')">查看全部 {{ files.length }} 个附件</button>
  </div>
</template>
