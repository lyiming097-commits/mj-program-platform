<script setup>
import { Upload } from '@lucide/vue';

defineProps({ label: { type: String, default: '选择文件' } });
</script>

<template>
  <span class="pm-attachment-upload">
    <Upload :size="14" aria-hidden="true" />
    <span class="pm-attachment-upload-label" aria-hidden="true">{{ label }}</span>
    <slot />
  </span>
</template>

<style scoped>
/* PlatformAttachmentField's selector appearance, with the business-owned native
   input kept intact so validation, file limits and upload retries stay local. */
.pm-attachment-upload {
  position: relative;
  display: inline-flex;
  width: max-content;
  max-width: 100%;
  height: 32px;
  min-height: 32px;
  flex: none;
  align-self: flex-start;
  align-items: center;
  justify-content: center;
  gap: 6px;
  overflow: hidden;
  margin: 0;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  background: var(--mj-primary-soft);
  padding: 0 12px;
  color: var(--mj-primary-hover);
  font-size: var(--mj-caption-size);
  font-weight: 600;
  line-height: normal;
  vertical-align: middle;
  cursor: pointer;
}
.pm-attachment-upload:hover { background: #dbeafe; }
.pm-attachment-upload:focus-within {
  outline: 2px solid #60a5fa;
  outline-offset: 2px;
}
.pm-attachment-upload:has(input:disabled) { cursor: not-allowed; opacity: .55; }
.pm-attachment-upload:has(input:disabled):hover { background: var(--mj-primary-soft); }
.pm-attachment-upload:has(input[aria-invalid="true"]) { border-color: var(--mj-danger); }
.pm-attachment-upload > svg { flex: none; }
.pm-attachment-upload-label {
  display: inline;
  margin: 0;
  color: inherit;
  font: inherit;
  white-space: nowrap;
}
.pm-attachment-upload.pm-attachment-upload :deep(input[type="file"]) {
  position: absolute;
  inset: 0;
  width: 100%;
  max-width: none;
  height: 100%;
  min-height: 0;
  margin: 0;
  border: 0;
  padding: 0;
  opacity: 0;
  cursor: inherit;
}
.pm-attachment-upload :deep(input[type="file"]::file-selector-button) {
  width: 100%;
  height: 100%;
  cursor: inherit;
}
</style>
