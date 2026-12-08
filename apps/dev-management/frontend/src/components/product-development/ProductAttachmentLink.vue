<script setup>
import { computed, ref } from "vue";
import { Download, Paperclip } from "@lucide/vue";

import { API_BASE_URL } from "@/config";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import ProductAttachmentPreview from "./ProductAttachmentPreview.vue";
import { materialUploaderName } from "./material-upload-history";
import {
  attachmentDownloadUrl,
  attachmentName,
  attachmentSize,
  downloadAttachmentFile,
  formatAttachmentSize,
} from "./attachment-preview";

const props = defineProps({
  attachment: { type: [Object, Blob], required: true },
  showSize: { type: Boolean, default: false },
  showDownload: { type: Boolean, default: true },
  expired: { type: Boolean, default: false },
  showUploader: { type: Boolean, default: false },
});

const previewOpen = ref(false);
const { notify } = useDevManagementNotifications();
const canDownload = computed(() => Boolean(attachmentDownloadUrl(props.attachment) || props.attachment instanceof Blob || props.attachment?.file instanceof Blob));

function downloadAttachment() {
  try {
    downloadAttachmentFile(props.attachment, API_BASE_URL);
  } catch (error) {
    notify(`附件下载失败：${String(error?.message || "请求失败")}`);
  }
}
</script>

<template>
  <span class="product-attachment-link" :class="{ 'product-attachment-link--expired': expired }">
    <span v-if="expired" class="product-attachment-expired" :aria-label="`已过期附件：${attachmentName(attachment)}`">
      <Paperclip :size="13" />
      <span>{{ attachmentName(attachment) }}</span>
      <small v-if="showSize">{{ formatAttachmentSize(attachmentSize(attachment)) }}</small>
      <em>已过期</em>
    </span>
    <template v-else>
      <button type="button" class="product-attachment-preview-trigger" :title="`预览：${attachmentName(attachment)}`" @click.stop="previewOpen = true">
        <Paperclip :size="13" />
        <span>{{ attachmentName(attachment) }}</span>
        <small v-if="showSize">{{ formatAttachmentSize(attachmentSize(attachment)) }}</small>
      </button>
      <button
        v-if="showDownload && canDownload"
        type="button"
        class="product-attachment-download"
        title="下载附件"
        :aria-label="`下载附件：${attachmentName(attachment)}`"
        @click.stop="downloadAttachment"
      ><Download :size="14" /></button>
      <ProductAttachmentPreview :open="previewOpen" :attachment="attachment" @close="previewOpen = false" @error="notify" />
    </template>
    <small v-if="showUploader" class="product-attachment-uploader" :title="attachment.uploadedBy">上传人：{{ materialUploaderName(attachment) }}</small>
  </span>
</template>

<style scoped>
.product-attachment-link { display: flex; min-width: 0; flex: 1; align-items: center; gap: 5px; }
.product-attachment-uploader { flex: 0 1 auto; max-width: 160px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; color: #64748b; }
.product-attachment-preview-trigger { display: flex; min-width: 0; height: 28px; flex: 1; align-items: center; gap: 6px; overflow: hidden; border: 0; background: transparent; padding: 0; color: #2563eb; font: inherit; text-align: left; cursor: pointer; }
.product-attachment-preview-trigger > svg { flex: 0 0 auto; }
.product-attachment-preview-trigger > span { overflow: hidden; min-width: 0; flex: 1; text-overflow: ellipsis; white-space: nowrap; }
.product-attachment-preview-trigger > small { flex: 0 0 auto; color: #8490a0; font-size: 9px; font-weight: 500; }
.product-attachment-preview-trigger:hover > span { text-decoration: underline; }
.product-attachment-download { display: inline-flex; width: 27px; height: 27px; flex: 0 0 27px; align-items: center; justify-content: center; border: 1px solid #dbe3ee; border-radius: 6px; background: #fff; color: #64748b; cursor: pointer; }
.product-attachment-download:hover { border-color: #93c5fd; background: #eff6ff; color: #2563eb; }
.product-attachment-expired { display: flex; min-width: 0; min-height: 28px; flex: 1; align-items: center; gap: 6px; color: #98a2b3; }
.product-attachment-expired > svg { flex: 0 0 auto; }
.product-attachment-expired > span { overflow: hidden; min-width: 0; flex: 1; text-overflow: ellipsis; white-space: nowrap; }
.product-attachment-expired > small { flex: 0 0 auto; color: #98a2b3; font-size: 9px; font-weight: 500; }
.product-attachment-expired > em { flex: 0 0 auto; border: 1px solid #d0d5dd; border-radius: 4px; background: #f2f4f7; padding: 2px 5px; color: #667085; font-size: 9px; font-style: normal; font-weight: 650; }
</style>
